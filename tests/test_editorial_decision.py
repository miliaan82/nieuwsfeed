import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

import requests

from editorial_decision import BATCH_SIZE, SHAPE, editorial_review, editorial_selection
from editorial_profile import load_profile
from newsfeed import Article, NF_NS, SourceStatus, build, candidate_clusters, render_feed, write_atomic

NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)


def article(i, summary="", source="NOS", minutes=0):
    date = NOW + timedelta(minutes=minutes)
    return Article(i, "Onderwerp " + i, "https://example.org/" + i, summary, source,
                   "https://example.org/rss", date, date)


def answers(payload):
    result = {}
    for key, question in payload["questions"].items():
        if question["type"] == "noul":
            result[key] = {"type": "noul", "noul": .9}
        else:
            winner = "p140_nl" if key.endswith("_page") else "report" if key.endswith("_angle") else "both_add"
            result[key] = {"type": "choice", "choice": winner, "confidence": 1,
                           "probabilities": {option: int(option == winner) for option in question["criteria"]}}
    return result


class EditorialDecisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name) / "decision.json"

    def test_batch_includes_singletons_and_related_items_and_reuses_cache(self):
        a = article("a", "Feitelijk bericht met https://example.org/?token=privaat en example@foo.org")
        b, c = article("b"), article("c")
        private = article("d", "Geen inzending", "AI Report")
        with patch("editorial_decision.request_batch", side_effect=lambda payload, key: answers(payload)) as call:
            decisions, relations, status = editorial_review(
                [a, b, c, private], [[a, b]], "dummy", self.cache, NOW, write_atomic,
            )
            self.assertEqual(call.call_count, 1)
            payload = call.call_args.args[0]
            self.assertEqual(len(payload["questions"]), 3 * (len(SHAPE) + 2) + 1)
            for value in ("example@foo.org", "privaat", "Geen inzending", "https://", "dummy"):
                self.assertNotIn(value, json.dumps(payload))
            self.assertEqual(set(decisions), {"a", "b", "c"})
            self.assertIn(("a", "b"), relations)
            self.assertEqual(status["articles_sent"], 3)
            self.assertNotIn("Feitelijk", self.cache.read_text())
            editorial_review([a, b, c, private], [[a, b]], "dummy", self.cache, NOW, write_atomic)
            self.assertEqual(call.call_count, 1)

    def test_budget_and_quota_keep_items(self):
        items = [article(str(i)) for i in range(BATCH_SIZE + 1)]
        with patch("editorial_decision.request_batch", side_effect=lambda payload, key: answers(payload)):
            _, _, status = editorial_review(items, [], "dummy", self.cache, NOW, write_atomic, max_requests=1)
        self.assertEqual(status["requests"], 1)
        self.assertEqual(status["pending_items"], 1)
        self.assertEqual(status["state"], "decision_budget")
        response = requests.Response()
        response.status_code = 429
        with patch("editorial_decision.request_batch", side_effect=requests.HTTPError(response=response)) as call:
            for _ in range(2):
                decisions, relations, status = editorial_review(items, [], "dummy", self.cache, NOW, write_atomic)
                self.assertEqual(status["state"], "quota_cooldown")
                self.assertEqual(len(editorial_selection(items, [], decisions, relations)[0]), len(items))
            self.assertEqual(call.call_count, 1)

    def test_followed_person_and_feedback_share_only_relevant_hint(self):
        data = {"version":1,"people":["Voorbeeld Persoon"],"feedback":[
            {"id":f"{n:064x}","topic":"p110_ai","value":1} for n in range(3)
        ]}
        profile = load_profile(json.dumps(data))
        self.assertEqual(profile.topics, {"p110_ai":1})
        a = article("a", "Een inhoudelijke uitleg over Gemini")
        a.title = "Gesprek over Gemini"
        a.author = "Voorbeeld Persoon"
        b = article("b")
        with patch("editorial_decision.request_batch", side_effect=lambda payload, key: answers(payload)) as call:
            results, _, _ = editorial_review([a,b], [], "dummy", self.cache, NOW, write_atomic, profile=profile)
        payload = call.call_args.args[0]
        self.assertNotIn("Voorbeeld Persoon", payload["input"])
        self.assertNotIn(data["feedback"][0]["id"], payload["input"])
        self.assertEqual(payload["input"].count("mogelijke_gevolgde_gast"), 1)
        self.assertEqual(results["a"]["fit"], .9)
        self.assertNotIn("fit",results["b"])

    def test_headline_can_join_but_source_lens_is_not_article_angle(self):
        a = article("a", source="NOS Teletekst")
        a.content_kind = "headline"
        a.title = "Kamer stemt over stroomnet"
        b = article("b", "De Kamer heeft over uitbreiding van het stroomnet gestemd.", "NOS", minutes=1)
        b.title = "Kamer stemt over uitbreiding stroomnet"
        groups = candidate_clusters([a,b], 36, include_headlines=True)
        self.assertEqual(len(groups),1)
        profile = load_profile('{"version":1,"source_views":{"NOS Teletekst":"regional"}}')
        source_links = {}
        visible, labels, supporting = editorial_selection(
            [a,b],groups,{}, {("a","b"):("duplicate",.98)}, profile=profile, source_context=source_links,
        )
        self.assertEqual((visible[0].article_id,visible[0].source),("a","NOS"))
        self.assertEqual(supporting["a"],[])
        self.assertEqual(source_links["a"],[(a,"regionale gevolgen")])
        xml=render_feed(visible,NOW,"https://example.org", editorial_labels=labels,source_context=source_links)
        text=ElementTree.fromstring(xml).findtext("./channel/item/description")
        self.assertIn("bronprofiel: regionale gevolgen",text)
        self.assertNotIn("Andere invalshoeken",text)

    def test_invalid_answer_fails_open(self):
        a = article("a")
        with patch("editorial_decision.request_batch", return_value={}):
            decisions, relations, status = editorial_review([a], [], "dummy", self.cache, NOW, write_atomic)
        self.assertEqual(status["state"], "failed_exact_only")
        self.assertEqual(editorial_selection([a], [], decisions, relations)[0], [a])

    def test_selection_prefers_summary_keeps_identity_and_adds_source_links(self):
        a = article("a")
        b = article("b", "Feiten met <onveilig>", "Trouw", minutes=1)
        c = article("c", "Context uit een andere bron", "BNR & Co", minutes=2)
        results = {"b": {"noise": .05, "public": .91, "analysis": .2, "practical": .2,
                         "summary": .95, "page": "p140_nl", "uncertain": .95}}
        relations = {("a", "b"): ("right_adds", .99), ("a", "c"): ("right_adds", .93),
                     ("b", "c"): ("both_add", .99)}
        selected, labels, supporting = editorial_selection([a, b, c], [[a, b, c]], results, relations)
        self.assertEqual(len(selected), 1)
        self.assertEqual((selected[0].article_id, selected[0].published, selected[0].link), ("a", a.published, b.link))
        self.assertEqual(supporting["a"], [c])
        xml = render_feed(selected, NOW, "https://example.org", editorial_labels=labels, supporting=supporting)
        root = ElementTree.fromstring(xml)
        item = root.find("./channel/item")
        self.assertEqual(item.findtext(f"{{{NF_NS}}}page"), "p140_nl")
        self.assertEqual(item.findtext(f"{{{NF_NS}}}uncertainty"), "hoog")
        description = item.findtext("description")
        self.assertIn('&lt;onveilig&gt;', description)
        self.assertIn('<a href="https://example.org/c">BNR &amp; Co</a>', description)

    def test_clear_noise_only_and_no_transitive_merges(self):
        a, b, c = article("a"), article("b"), article("c")
        noise = {field: .04 for field in SHAPE}
        noise["noise"] = .99
        visible, _, _ = editorial_selection(
            [a, b, c], [[a, b, c]], {"c": noise},
            {("a", "b"): ("duplicate", .99), ("b", "c"): ("duplicate", .99)},
        )
        self.assertEqual([x.article_id for x in visible], ["a"])
        visible, _, _ = editorial_selection(
            [a, b, c], [[a, b, c]], {"c": {**noise, "public": .93}},
            {("a", "b"): ("duplicate", .99), ("b", "c"): ("duplicate", .99)},
        )
        self.assertEqual({x.article_id for x in visible}, {"a", "c"})

    def test_shadow_build_does_not_call_flash_or_embeddings(self):
        config = self.cache.with_name("sources.json")
        config.write_text(json.dumps({"sources": [{"name": "NOS"}]}))
        old = self.cache.with_name("previous.xml")
        source = self.cache.parent / "public"
        with (
            patch.dict(os.environ, {"NEWSFEED_REVIEW_MODE": "decision_shadow", "GEMINI_API_KEY": "dummy"}),
            patch("newsfeed.DEFAULT_PREVIOUS_FEED_CACHE", old),
            patch("newsfeed.DEFAULT_EDITORIAL_CACHE", self.cache),
            patch("newsfeed.utc_now", return_value=NOW),
            patch("newsfeed.fetch_source", return_value=([article("a")], SourceStatus(
                "NOS", "https://example.org/rss", True, 1, 1, 0, 0,
            ))),
            patch("newsfeed.get_embeddings", side_effect=AssertionError),
            patch("newsfeed.review_with_gemini", side_effect=AssertionError),
            patch("editorial_decision.request_batch", side_effect=lambda payload, key: answers(payload)),
        ):
            status = build(config, source)
        self.assertEqual(status["gemini"]["model"], "gemini-decision-2")
        self.assertEqual(status["review_mode"], "decision_shadow")
        self.assertTrue((source / "feed.xml").is_file())
        self.assertTrue((source / "status.json").is_file())


if __name__ == "__main__":
    unittest.main()

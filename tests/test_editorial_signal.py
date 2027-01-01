import unittest
from xml.etree import ElementTree

from editorial_signal import choose_briefing, routine_fireworks
from newsfeed import render_feed
from test_newsfeed import NOW, article


class EditorialSignalTests(unittest.TestCase):
    def item(self, i, title, source="NOS", summary=""):
        return article(i, title, "https://example.com/" + i, summary, source)

    def test_fireworks_daily_reaction_drops_and_structural_news_stays(self):
        headline = self.item("1", "Van Weel: gemengd beeld na eerste jaarwisseling met vuurwerkverbod")
        structural = self.item("2", "Onderzoek: meerjarig effect van vuurwerk op de luchtkwaliteit",
                               summary="De onderzoekers vergeleken meetgegevens uit meerdere jaren.")
        self.assertTrue(routine_fireworks(headline))
        self.assertFalse(routine_fireworks(structural))
        self.assertEqual(choose_briefing([headline, structural], {}, {}, {}), [structural])

    def test_decision_trend_and_practical_outrank_unreviewed(self):
        a = self.item("a", "Een dagstuk")
        b = self.item("b", "Langjarige verandering")
        c = self.item("c", "Een bruikbare werkwijze")
        d = self.item("d", "Lokale ophef")
        labels = {"b": {"editorial": "Trend"}, "c": {"editorial": "Praktisch"}, "d": {"editorial": "Dagruis"}}
        self.assertEqual(choose_briefing([a, b, c, d], labels, {}, {}, 1), [b, c, a])

    def test_context_contains_bounded_attributed_text_and_no_fake_confirmation(self):
        a = self.item("a", "Hoofdbron")
        b = self.item("b", "Bron met uitleg", "BNR", "De tweede bron schrijft wat de cijfers laten zien. " * 8)
        c = self.item("c", "Bron zonder uitleg", "Trouw")
        xml = render_feed([a], NOW, "https://example.com", related_stories={
            "a": [(b, "Onderbouwing"), (c, "Alleen kop")],
        })
        desc = ElementTree.fromstring(xml).findtext("./channel/item/description")
        self.assertIn("(BNR)<br><span>De tweede bron schrijft", desc)
        self.assertIn("…</span>", desc)
        self.assertIn("(Trouw)</li>", desc)

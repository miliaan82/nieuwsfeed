"""Strict, opt-in preference data. Never load a profile from the public repo."""

import json
import re
import unicodedata
from dataclasses import dataclass, field

TOPICS = frozenset({"p110_ai", "p120_sec", "p130_synth", "p140_nl", "p150_essay", "p160_uit"})
LENSES = {
    "primary": "primaire of officiële bron",
    "regional": "regionale gevolgen",
    "technical": "technische expertise",
    "economic": "economische gevolgen",
    "international": "internationale context",
    "investigative": "onderzoeksjournalistiek",
}
PERSON = re.compile(r"[^\W\d_]+(?:[ '\u2019-][^\W\d_]+){1,5}\Z", re.UNICODE)


@dataclass(frozen=True)
class Profile:
    people: tuple[str, ...] = ()
    topics: dict[str, int] = field(default_factory=dict)
    source_views: dict[str, str] = field(default_factory=dict)


def load_profile(raw: str) -> Profile:
    if not raw:
        return Profile()
    if len(raw) > 64000:
        raise ValueError("Ongeldig voorkeursprofiel")
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) - {"version", "people", "topics", "source_views", "feedback"}:
            raise ValueError
        if type(data.get("version")) is not int or data["version"] != 1:
            raise ValueError
        people = data.get("people", [])
        topics = data.get("topics", {})
        views = data.get("source_views", {})
        feedback = data.get("feedback", [])
        if not isinstance(people, list) or len(people) > 20 or not all(
            isinstance(name, str) and len(name) <= 64 and PERSON.fullmatch(name) for name in people
        ):
            raise ValueError
        if not isinstance(topics, dict) or not all(
            topic in TOPICS and type(weight) is int and weight in {-1, 1} for topic, weight in topics.items()
        ):
            raise ValueError
        if not isinstance(views, dict) or len(views) > 50 or not all(
            isinstance(source, str) and 0 < len(source) <= 100 and not any(c in source for c in "\r\n")
            and isinstance(lens, str) and lens in LENSES
            for source, lens in views.items()
        ):
            raise ValueError
        if not isinstance(feedback, list) or len(feedback) > 300:
            raise ValueError
        votes = {}
        for event in feedback:
            if (
                not isinstance(event, dict) or set(event) != {"id", "topic", "value"}
                or not isinstance(event["id"], str) or not re.fullmatch(r"[a-f0-9]{64}", event["id"])
                or not isinstance(event["topic"], str) or event["topic"] not in TOPICS
                or type(event["value"]) is not int or event["value"] not in {-1, 1}
            ):
                raise ValueError
            votes[event["id"]] = (event["topic"], event["value"])
        totals = {topic: 0 for topic in TOPICS}
        for topic, value in votes.values():
            totals[topic] += value
        # Explicit weights override the derived signal; one click changes nothing.
        topics = {**{k: 1 if v > 0 else -1 for k, v in totals.items() if abs(v) >= 3}, **topics}
    except (ValueError, RecursionError):
        raise ValueError("Ongeldig voorkeursprofiel") from None
    return Profile(tuple(dict.fromkeys(people)), topics, {name.casefold(): lens for name, lens in views.items()})


def source_view(profile, article):
    return profile.source_views.get(article.source.casefold(), "")


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def followed_person(profile, article):
    public_text = normalize(f"{article.title} {article.summary} {article.author}")
    for name in profile.people:
        words = normalize(name).split()
        first = r"(?:stephen|steven)" if words[0] in {"stephen", "steven"} else re.escape(words[0])
        pattern = r"(?<!\w)" + first + r"\s+" + re.escape(" ".join(words[1:])) + r"(?!\w)"
        if re.search(pattern, public_text):
            return True
    return False


def topic_hint(article):
    hint = normalize(f"{article.source} {article.section} {article.title}")
    for topic, pattern in (
        ("p120_sec", r"security|privacy|phishing|ransomware|datalek"),
        ("p130_synth", r"synth|arturia|reaper|audio"),
        ("p110_ai", r"\bai\b|artificial intelligence|deepmind|machine learning|chatgpt|gemini|kunstmatige intelligentie"),
        ("p160_uit", r"workshop|tentoonstelling|festival|wandeling"),
        ("p150_essay", r"onderzoek|wetenschap|science|essay|opinie|verdieping"),
    ):
        if re.search(pattern, hint):
            return topic
    return "p140_nl"

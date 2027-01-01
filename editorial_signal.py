"""Eligibility for the live briefing; rejected headlines stay in private run history."""

import re
from collections import Counter

from story_context import usable_summary

SIGNAL_SOURCES = {
    "Our World in Data": "Achtergrond",
    "Europees Parlement — Pers": "Primaire bron",
    "Simon Willison — Artikelen": "Techniek & tutorials",
}


def routine_fireworks(item):
    title = item.title.casefold()
    if not re.search(r"vuurwerk|jaarwisseling|nieuwjaarsnacht|oud en nieuw", title):
        return False
    # Keep a genuine change to law, or a study of a longer-term effect.
    return not re.search(
        r"\b(?:wetsvoorstel|wet treedt|evaluatierapport|meerjarig|langetermijn|structureel|"
        r"tweede kamer stemt|eerste kamer stemt|wijzigt de wet)\b", title,
    )


def fallback_signal(item):
    if item.source in SIGNAL_SOURCES:
        return "Gevolgde bron"
    text = item.title.casefold()
    if re.search(r"\b(tutorial|handleiding|stappenplan|zo werkt|praktijkgids|uitgelegd)\b", text) and usable_summary(item):
        return "Praktisch"
    if re.search(r"\b(rapport|onderzoek|studie|langetermijn|trend|structureel)\b", text) and usable_summary(item):
        return "Achtergrond"
    if re.search(r"\b(sancties|vredesakkoord|staakt-het-vuren|begroting|netcongestie|wetsvoorstel|"
                 r"veiligheidsraad|europese commissie|eu verplicht|raad van state|verkiezingsuitslag|"
                 r"wet treedt|tweede kamer stemt|eerste kamer stemt|wijzigt de wet)\b", text):
        return "Kernnieuws"
    return ""


def choose_briefing(articles, labels, supporting, related, unreviewed_limit=42):
    """Keep approved analysis, useful practice and major news; bound undecided material."""
    ranked = []
    for item in articles:
        if routine_fireworks(item):
            continue
        current = labels.setdefault(item.article_id, {})
        model = current.get("editorial", "")
        local = fallback_signal(item) or ("Achtergrond" if related.get(item.article_id) else "")
        if model == "Dagruis" and local != "Kernnieuws":
            continue
        if not model or model in {"Twijfel", "Dagruis"}:
            current["editorial"] = local or "Nog niet beoordeeld"
        if item.source in SIGNAL_SOURCES:
            current["sourceView"] = SIGNAL_SOURCES[item.source]
        score = {
            "Kernnieuws": 5, "Trend": 4, "Duiding": 3, "Achtergrond": 3,
            "Praktisch": 3, "Gevolgde bron": 2,
        }.get(current["editorial"], 0)
        quality = usable_summary(item)
        ranked.append((item, score, quality, bool(supporting.get(item.article_id) or related.get(item.article_id))))
    ranked.sort(key=lambda row: (row[1], row[0].published, row[3], row[2]), reverse=True)
    undecided = Counter()
    slow_sources = Counter()
    slow_sources = Counter()
    selected = []
    for item, score, _, _ in ranked:
        if item.source in SIGNAL_SOURCES:
            if slow_sources[item.source] >= 4:
                continue
            slow_sources[item.source] += 1
        if item.source in SIGNAL_SOURCES:
            if slow_sources[item.source] >= 4:
                continue
            slow_sources[item.source] += 1
        if not score:
            key = item.source_group or item.source
            if sum(undecided.values()) >= unreviewed_limit or undecided[key] >= 7:
                continue
            undecided[key] += 1
        selected.append(item)
    return selected

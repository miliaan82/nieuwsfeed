"""Conservative topic briefs and attributable context without generative text."""

import re
from dataclasses import replace
from datetime import timedelta


def _match(pattern, text):
    return re.search(pattern, text, re.I) is not None


def editorial_topic(article):
    title = article.title
    text = f"{title} {article.summary[:520]}"
    if _match(r"vuurwerk|jaarwisseling|\bvan weel\b", title):
        if _match(r"\bvan weel\b", title) and _match(
            r"jaarwisseling|nieuwjaar|vuurwerk|bocht ingezet|veiligere manier", text,
        ):
            return "jaarwisseling", "evaluation"
        if _match(r"jaarwisseling|oud en nieuw|nieuwjaarsnacht", text) and _match(
            r"vuurwerkverbod|minder vuurwerk|vuurwerkslachtoffers|vuurwerkletsel|fijnstof", text,
        ):
            if _match(r"fijnstof|luchtkwaliteit|luchtvervuiling|\brivm\b", title):
                return "jaarwisseling", "air"
            if _match(r"oogletsel|oogschade|oogziekenhuis|vuurwerkslachtoffers|vuurwerkletsel", title):
                return "jaarwisseling", "injury"
            if not _match(r"zaandam|amsterdam|oldenzaal|noodbevel|voor middernacht|aanloop|in beeld|carbid|praat mee", title) and _match(
                r"eerste jaarwisseling|gemengd beeld|dubbel beeld|meer aanhoudingen|minder ongelukken|minder slachtoffers",
                title,
            ):
                return "jaarwisseling", "evaluation"
    if _match(r"\bcuba\w*\b", title):
        if _match(r"drone|inlichtingen", title):
            return "cuba", "assessment" if _match(r"\bcia\b|\bbereik\w*\b|dreig|\bcnn\b", title) else "support"
        if _match(r"veiligheidsraad|internationaal recht", title):
            return "cuba", "diplomacy"
        if _match(r"voedsel|brood|honger|overleven", title):
            return "cuba", "civilian"
        return "cuba", "other"
    return "", ""


LABELS = {
    "evaluation": "Reactie en handhaving", "air": "Luchtkwaliteit en metingen",
    "injury": "Ziekenhuizen en letsel", "assessment": "Inschatting van dreiging",
    "support": "Buitenlandse steun", "diplomacy": "Diplomatie en internationaal recht",
    "civilian": "Gevolgen voor inwoners",
}


def usable_summary(article):
    summary = " ".join(article.summary.split())
    return len(summary) >= 55 and not _match(r"^(in dit liveblog|volg (hier|alle)|lees de oorspronkelijke)", summary)


def topic_groups(articles, initial_groups, window_hours=30, max_size=8):
    """Broaden model candidates without equating a shared topic to a shared event."""
    available = {a.article_id for a in articles}
    groups = []
    for topic, lanes in {
        "jaarwisseling": {"evaluation", "air", "injury"},
        "cuba": {"support", "assessment", "diplomacy", "civilian"},
    }.items():
        rows = [a for a in articles if editorial_topic(a)[0] == topic and editorial_topic(a)[1] in lanes]
        rows.sort(key=lambda a: a.published, reverse=True)
        if not rows:
            continue
        rows = [a for a in rows if rows[0].published-a.published <= timedelta(hours=window_hours)]
        # Compare different angles in one batch; no group may consume the entire request.
        rows.sort(key=lambda a: (usable_summary(a), a.published), reverse=True)
        bundle = []
        for lane in sorted(lanes):
            first = next((a for a in rows if editorial_topic(a)[1] == lane), None)
            if first:
                bundle.append(first)
        bundle.extend([a for a in rows if a not in bundle][:max_size-len(bundle)])
        if len(bundle) > 1:
            groups.append(bundle)
            available.difference_update(a.article_id for a in bundle)
    for group in initial_groups:
        rest = [a for a in group if a.article_id in available]
        if len(rest) > 1:
            groups.append(rest)
            available.difference_update(a.article_id for a in rest)
    return groups


def same_fireworks_reaction(article):
    return (
        editorial_topic(article) == ("jaarwisseling", "evaluation")
        and _match(r"\bvan weel\b", article.title)
        and _match(r"bocht|verandering|gemengd beeld|veiligere manier", article.title + " " + article.summary[:500])
    )


def source_briefs(articles):
    """Only collapse an explicitly repeated reaction; elsewhere attach related links."""
    rows = list(articles)
    related = {}
    cutoff = max((a.published for a in rows), default=None)
    if cutoff is None:
        return rows, related
    groups = {}
    for a in rows:
        topic, lane = editorial_topic(a)
        if topic and lane in LABELS:
            groups.setdefault((topic, lane), []).append(a)
    reaction = [a for a in groups.get(("jaarwisseling", "evaluation"), []) if same_fireworks_reaction(a)]
    if len(reaction) > 1:
        best = max(reaction, key=lambda a: (usable_summary(a), a.source == "NOS", min(len(a.summary), 500)))
        anchor = min(reaction, key=lambda a: (a.published, a.article_id))
        combined = replace(best, article_id=anchor.article_id, published=anchor.published)
        removed = {a.article_id for a in reaction}
        rows = [combined if a.article_id == anchor.article_id else a for a in rows
                if a.article_id == anchor.article_id or a.article_id not in removed]
        related[anchor.article_id] = [
            (a, "Ook over dezelfde reactie") for a in reaction
            if a.link != best.link and a.source != best.source
        ][:3]
        primary = max(groups.get(("jaarwisseling", "evaluation"), []), key=lambda a: a.published)
        groups[("jaarwisseling", "evaluation")] = [combined] if primary in reaction else [primary, combined]
    # A headline-only qualification is useful as a link but not a verified fact.
    for candidate in groups.get(("cuba", "assessment"), []):
        if usable_summary(candidate) or not _match(r"\bcnn\b|\bcia\b", candidate.title):
            continue
        base = [b for b in groups.get(("cuba", "support"), [])
                if usable_summary(b) and abs(b.published-candidate.published) <= timedelta(hours=12)]
        if base:
            best = max(base, key=lambda a: a.published)
            rows = [a for a in rows if a.article_id != candidate.article_id]
            related.setdefault(best.article_id, []).append((candidate, LABELS["assessment"] + " (alleen kop)"))
    cross = {
        ("jaarwisseling", "evaluation"): ["air", "injury"],
        ("cuba", "support"): ["assessment", "diplomacy", "civilian"],
        ("cuba", "assessment"): ["support", "diplomacy", "civilian"],
    }
    for a in rows:
        topic, lane = editorial_topic(a)
        found = related.setdefault(a.article_id, [])
        for other_lane in cross.get((topic, lane), []):
            candidates = [b for b in groups.get((topic, other_lane), [])
                          if b.link != a.link and abs(b.published-a.published) <= timedelta(hours=30)]
            if candidates:
                b = max(candidates, key=lambda b: (usable_summary(b), b.published, b.source))
                if all(other.link != b.link for other, _ in found):
                    found.append((b, LABELS[other_lane] + ("" if usable_summary(b) else " (alleen kop)")))
        if not found:
            related.pop(a.article_id, None)
    return [
        replace(a, title="Wat de Amerikaanse inlichtingen melden over Cubaanse drones")
        if editorial_topic(a) == ("cuba", "support") and usable_summary(a)
        and _match(r"inlichtingen|inlichtingendiensten", a.summary)
        and related.get(a.article_id) else a for a in rows
    ], related


def context_excerpt(article, limit=190):
    title = " ".join(article.title.split())
    if len(title) > limit:
        return title[:limit-1].rsplit(" ", 1)[0] + "…"
    return title


def context_note(article):
    """Short attributed excerpt; never substitute a headline for corroboration."""
    if not usable_summary(article):
        return ""
    words = article.summary.split()
    if len(words) <= 23:
        return " ".join(words)
    return " ".join(words[:23]).rstrip(",;:") + "…"

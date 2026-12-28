"""Leftovers scorer: score(expected, output) -> metrics for one page and its records.

expected {"facts": [{"kind", "quote", "key", "number"}]  the facts taken out of the record (gold.py),
          "held": [texts the record still holds], "page": the page's text, "route": the route's name}
output   {"leftovers": [{"fact", "quote", "route"}]}

found            of the facts taken out, the share some leftover quotes. The quote must hold the
                 fact's own number or words where the page says it, and be a short passage: a
                 quote of the whole page finds nothing. Reported only where facts were taken out.
quotes_verbatim  of the leftovers, the share quoted word for word (code throws the others away)
no_repeats       of the leftovers, the share whose quoted words do not already stand, whole, in
                 a field of the record. Strict on purpose: a repeat in other words is not seen.
others           not a mark, a count: leftovers that are neither a fact taken out nor a repeat.
                 The record may really have missed them, so only reading tells a false alarm.
route_named      not a mark: of the facts found, the share whose leftover names this route or none.

No hard fail: a leftover enters no route record, it is a list for a person.
"""
from __future__ import annotations

import re

from research.stages.extract import same_name, ws

LONG = 300        # characters a quote may have (or half as much again as the fact's own passage)
SHORT_KEY = 25    # a key up to this long must stand whole in the quote
PART = 20         # characters of a long passage that point at it


def _has(key: str, text: str) -> bool:
    return re.search(rf"(?<![\w.,]){re.escape(key)}(?!\d|[.,]\d)", text) is not None      # "260m": the unit may be glued on


def _spans(needle: str, page: str) -> list[tuple[int, int]]:
    out, i = [], page.find(needle)
    while needle and i >= 0:
        out.append((i, i + len(needle)))
        i = page.find(needle, i + 1)
    return out


def _shared(a: str, b: str, page: str) -> int:
    """Most characters two quotes share where they stand on the page."""
    return max((min(x[1], y[1]) - max(x[0], y[0]) for x in _spans(a, page) for y in _spans(b, page)), default=0)


def finds(quote: str, fact: dict, page: str) -> bool:
    if not quote or len(quote) > max(LONG, 1.5 * len(fact["quote"])):
        return False
    if fact["number"]:
        return _has(fact["key"], quote) and _shared(quote, fact["quote"], page) > 0
    if len(fact["key"]) <= SHORT_KEY:
        return fact["key"].lower() in quote.lower()
    return _shared(quote, fact["key"], page) >= min(PART, len(fact["key"]))


def score(expected: dict, output) -> dict:
    left = [(ws(x.get("quote") or ""), x) for x in (output or {}).get("leftovers") or []]
    page, facts = expected["page"], expected["facts"]
    m = {"hard_fail": False}
    hits = [[i for i, (q, _) in enumerate(left) if q in page and finds(q, f, page)] for f in facts]
    if facts:
        m["found"] = sum(1 for h in hits if h) / len(facts)
        named = [any(left[i][1].get("route") is None or same_name(left[i][1]["route"], expected["route"]) for i in h) for h in hits if h]
        if named:
            m["route_named"] = sum(named) / len(named)
    used = {i for h in hits for i in h}
    repeats = [i for i, (q, _) in enumerate(left) if i not in used and any(q.strip(" .,;:") in s for s in expected["held"])]
    if left:
        m["quotes_verbatim"] = sum(1 for q, _ in left if q and q in page) / len(left)
        m["no_repeats"] = 1 - len(repeats) / len(left)
    m["others"] = float(len(left) - len(used) - len(repeats))
    return m

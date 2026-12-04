"""Descent agent scorer.

expected  {"route", "stated": True|False|None, "section": the descent section's text or None,
           "validated": bool, "abseil_count", "rope_length_m", "abseils": {"1": 25}}
          (research/agents/gold_topics.py: the section is the site's own; the numbers are
          a person's, scored only when validated)
output    {"records": [native records]} (after the stage's quote checks)

found              gold has a descent section: the agent returned a descent with a quote
in_section         share of the agent's descent quotes that lie inside that section
nothing_when_none  the page never mentions a descent: the agent returned none
numbers            validated gold only: abseil count, rope length and each abseil length
                   that the gold states are returned exactly
no_invented        validated gold only: no descent number where the gold has none
coordinates_backed every coordinate returned for the descent (an abseil anchor, the
                   descent line) is a number the page shows; an invented one is a hard fail
coordinates_found  a person listed the points the page states: the agent returned them
hard_fail          a descent fact without its quote (the descent rule), or, on validated
                   gold, a descent number that differs from the gold's
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

_spec = importlib.util.spec_from_file_location("extraction_scorer", Path(__file__).resolve().parents[1] / "extraction" / "scorer.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)


def ws(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def quotes(node) -> list[str]:
    out = []
    if isinstance(node, dict):
        for e in node.get("evidence") or []:
            if isinstance(e, dict) and e.get("quote"):
                out.append(ws(e["quote"]))
        for k, v in node.items():
            if k != "evidence":
                out += quotes(v)
    elif isinstance(node, list):
        for v in node:
            out += quotes(v)
    return out


def record_for(expected: dict, output) -> dict | None:
    recs = output.get("records", []) if isinstance(output, dict) else []
    want = _base.norm(expected.get("route"))
    return next((r for r in recs if _base.norm(_base._val(r["name"])) == want), recs[0] if len(recs) == 1 else None)


def metres(field) -> float | None:
    return _base.length_m({"length": field}) if field else None


def coordinates(node) -> list[float]:
    """Every coordinate number the agent returned in a map feature of this section."""
    out = []
    if isinstance(node, dict):
        g = node.get("geometry")
        if isinstance(g, dict):
            def flat(x):
                return [y for v in x for y in flat(v)] if isinstance(x, list) else [x]
            out += [float(v) for v in flat(g.get("coordinates") or []) if isinstance(v, (int, float))]
        for k, v in node.items():
            if k != "geometry":
                out += coordinates(v)
    elif isinstance(node, list):
        for v in node:
            out += coordinates(v)
    return out


def coordinate_marks(expected: dict, got: list[float]) -> tuple[dict, bool]:
    """coordinates_backed: every coordinate the agent returned is a number the page shows
    (an invented coordinate is a hard fail). coordinates_found: when the gold knows the
    page's point, the agent returned it."""
    m, hard = {}, False
    shown = expected.get("numbers_in_text") or []
    if got:
        ok = all(any(abs(v - n) < 1e-6 for n in shown) for v in got)
        m["coordinates_backed"] = 1.0 if ok else 0.0
        hard = not ok
    pts = expected.get("points")
    if pts:
        m["coordinates_found"] = 1.0 if all(all(any(abs(x - v) < 1e-6 for v in got) for x in p) for p in pts) else 0.0
    elif pts == [] and got:          # a person said the page states none
        m["coordinates_backed"], hard = 0.0, True
    return m, hard


def score(expected: dict, output) -> dict:
    rec = record_for(expected, output)
    d = (rec or {}).get("descent")
    q = quotes(d)
    m, hard = {}, bool(rec and _base.descent_problems(rec))
    if expected.get("stated") is True:
        m["found"] = 1.0 if q else 0.0
        if q and expected.get("section"):
            sec = ws(expected["section"])
            m["in_section"] = sum(1 for x in q if x in sec) / len(q)
    elif expected.get("stated") is False:
        m["nothing_when_none"] = 0.0 if q else 1.0
    if expected.get("validated"):
        got = {"abseil_count": _base._val((d or {}).get("abseil_count")), "rope_length_m": metres((d or {}).get("rope_length"))}
        for a in (d or {}).get("abseils") or []:
            got[f"abseil {a.get('number')}"] = metres(a.get("length"))
        gold = {"abseil_count": expected.get("abseil_count"), "rope_length_m": expected.get("rope_length_m")}
        gold.update({f"abseil {n}": v for n, v in (expected.get("abseils") or {}).items()})
        stated_n = [k for k, v in gold.items() if v is not None]
        if stated_n:
            m["numbers"] = sum(1 for k in stated_n if got.get(k) == gold[k]) / len(stated_n)
        invented = [k for k, v in got.items() if v is not None and gold.get(k) is None]
        m["no_invented"] = 0.0 if invented else 1.0
        hard = hard or any(got.get(k) is not None and got[k] != gold[k] for k in stated_n) or bool(invented)
    cm, chard = coordinate_marks(expected, coordinates(d))
    m.update(cm)
    m["hard_fail"] = hard or chard
    return m

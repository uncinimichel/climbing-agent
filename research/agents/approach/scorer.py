"""Approach agent scorer.

expected  {"route", "stated": True|False|None, "section": the approach section's text or
           None, "time": the approach time the page's box shows or None, "validated"}
output    {"records": [native records]}

found              gold has an approach section: the agent returned an approach or parking
                   with a quote
in_section         share of the agent's approach and parking quotes inside that section
                   (not the time or a map point: a fact box and a map link stand outside it;
                   the section's own label word in front of its first words is inside it)
nothing_when_none  the page never mentions an approach: the agent returned none
time               gold knows the time the page shows: the agent's approach time holds it
coordinates_backed every coordinate returned for the approach or the parking is a number
                   the page shows; an invented coordinate is a hard fail
coordinates_found  gold knows the point the page states (the site's own data, or a
                   person's): the agent returned it
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

_spec = importlib.util.spec_from_file_location("routes_scorer", Path(__file__).resolve().parents[1] / "routes_gold" / "scorer.py")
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


_LABEL = re.compile(r"^[^\W\d_]{3,20}\s?:\s+")     # "Approach: ", "Approch: ", "Zustieg: ", "Approche : "


def inside(quote: str, section: str) -> bool:
    """The quote lies inside the section. A page may print the section's own label in the
    same paragraph ("Approach: Park at the car park…") while the gold section starts
    after it: a quote that is that one label word and then the BEGINNING of the section
    is inside it. A label in front of any other passage changes nothing."""
    if quote in section:
        return True
    m = _LABEL.match(quote)
    rest = quote[m.end():] if m else ""
    return bool(rest) and rest in section and section.startswith(rest[:40])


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
    recs = output.get("records", []) if isinstance(output, dict) else []
    rec = _base.record_named(recs, expected.get("route")) or {}
    q = quotes(rec.get("approach")) + quotes(rec.get("parking"))
    m = {}
    if expected.get("stated") is True:
        m["found"] = 1.0 if q else 0.0
        # the time often stands in a fact box and a point in a map link, both outside the
        # prose section by nature: only the described approach is held to the section
        prose = [x for part in ("approach", "parking")
                 for x in quotes({k: v for k, v in (rec.get(part) or {}).items() if k not in ("time", "map_features")})]
        if prose and expected.get("section"):
            sec = ws(expected["section"])
            m["in_section"] = sum(1 for x in prose if inside(x, sec)) / len(prose)
    elif expected.get("stated") is False:
        m["nothing_when_none"] = 0.0 if q else 1.0
    if expected.get("time"):
        t = _base._val((rec.get("approach") or {}).get("time"))
        digits = re.sub(r"\D", "", expected["time"])
        m["time"] = 1.0 if t and digits and digits in re.sub(r"\D", " ", str(t)).split() else 0.0
    cm, hard = coordinate_marks(expected, coordinates(rec.get("approach")) + coordinates(rec.get("parking")))
    m.update(cm)
    m["hard_fail"] = hard
    return m

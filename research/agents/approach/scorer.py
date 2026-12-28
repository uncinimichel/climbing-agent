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
                   person's): the record holds it, and the right way round when code set its
                   order (longitude first; a swapped point is another place)
difficulty         gold has the approach difficulty words the page prints (added 2026-12-12):
                   the record's approach difficulty holds them. Not scored when gold has none
boat_flag          gold has the page's boat statement {"stated": "yes"|"no"}: the record has a
                   boat flag saying the same. A boat flag gold says the page does not state is
                   a hard fail. Not scored when gold has no "boat" key
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from research.stages import extract

_spec = importlib.util.spec_from_file_location("routes_scorer", Path(__file__).resolve().parents[1] / "routes_gold" / "scorer.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)


def ws(s) -> str:
    """One spelling of quote marks, dashes and spaces: the same form the app's own quote check
    uses. A record's quote is stored in that form, so the gold must be read in it too."""
    return extract.ws(str(s or ""))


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


def points(node) -> list[dict]:
    """Every map feature with a Point of two numbers: {"coordinates", "order"}."""
    out = []
    if isinstance(node, dict):
        g = node.get("geometry")
        if isinstance(g, dict) and g.get("type") == "Point" and len(g.get("coordinates") or []) == 2:
            out.append({"coordinates": [float(x) for x in g["coordinates"]], "order": node.get("order")})
        for k, v in node.items():
            if k != "geometry":
                out += points(v)
    elif isinstance(node, list):
        for v in node:
            out += points(v)
    return out


def point_found(gold_point, pts: list[dict]) -> bool:
    """The gold's point (latitude, longitude) is among the record's points. A point code
    stored longitude first must be that way round (a swapped point is another place);
    a point whose order is not known, or an older record's, only has to hold both numbers."""
    lat, lon = gold_point
    same = lambda a, b: abs(a - b) < 1e-6           # noqa: E731
    for p in pts:
        a, b = p["coordinates"]
        if p["order"] == "lon_lat":
            if same(a, lon) and same(b, lat):
                return True
        elif (same(a, lat) and same(b, lon)) or (same(a, lon) and same(b, lat)):
            return True
    return False


def coordinate_marks(expected: dict, got: list[float], pts: list[dict] | None = None) -> tuple[dict, bool]:
    """coordinates_backed: every coordinate the agent returned is a number the page shows
    (an invented coordinate is a hard fail). coordinates_found: when the gold knows the
    page's point, the record holds it, the right way round when code set its order."""
    m, hard = {}, False
    shown = expected.get("numbers_in_text") or []
    if got:
        ok = all(any(abs(v - n) < 1e-6 for n in shown) for v in got)
        m["coordinates_backed"] = 1.0 if ok else 0.0
        hard = not ok
    gold_pts = expected.get("points")
    if gold_pts:
        if pts is not None and all(len(p) == 2 for p in gold_pts):
            m["coordinates_found"] = 1.0 if all(point_found(p, pts) for p in gold_pts) else 0.0
        else:
            m["coordinates_found"] = 1.0 if all(all(any(abs(x - v) < 1e-6 for v in got) for x in p) for p in gold_pts) else 0.0
    elif gold_pts == [] and got:          # a person said the page states none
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
                 for x in quotes({k: v for k, v in (rec.get(part) or {}).items() if k not in ("time", "map_features", "difficulty")})]
        if prose and expected.get("section"):
            sec = ws(expected["section"])
            m["in_section"] = sum(1 for x in prose if inside(x, sec)) / len(prose)
    elif expected.get("stated") is False:
        m["nothing_when_none"] = 0.0 if q else 1.0
    if expected.get("time"):
        a = rec.get("approach") or {}
        # with several approaches the time the page's box shows may stand in any one of them
        times = [_base._val(a.get("time"))] + [_base._val(w.get("time")) for w in a.get("ways") or []]
        digits = re.sub(r"\D", "", expected["time"])
        m["time"] = 1.0 if digits and any(t and digits in re.sub(r"\D", " ", str(t)).split() for t in times) else 0.0
    cm, hard = coordinate_marks(expected, coordinates(rec.get("approach")) + coordinates(rec.get("parking")),
                                points(rec.get("approach")) + points(rec.get("parking")))
    m.update(cm)
    if expected.get("difficulty"):     # scored only when gold has it (added 2026-12-12)
        got = ws(_base._val((rec.get("approach") or {}).get("difficulty"))).lower()
        m["difficulty"] = 1.0 if got and ws(expected["difficulty"]).lower() in got else 0.0
    if "boat" in expected:
        said = {f.get("stated") for f in rec.get("flags") or [] if f.get("flag") == "boat"}
        if expected["boat"] is None:
            hard = hard or bool(said)  # a boat flag the page does not state is invented
            m["boat_flag"] = 0.0 if said else 1.0
        else:
            m["boat_flag"] = 1.0 if said == {expected["boat"]["stated"]} else 0.0
    m["hard_fail"] = hard
    return m

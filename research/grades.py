"""One internal difficulty ladder (spec 7. Normalise). Code, no model.

The ladder is the tracked data file grades_ladder.json, written from public grade
comparison tables. Positions are UIAA-anchored (UIAA I = 1 ... XII = 12, a '+'
or '-' is a third of a grade). Every conversion is approximate.

    position(value, system) -> float | None     free-climbing difficulty only
    aid_position(value) -> float | None         aid (A0..A5, C0..C5) on its own scale
    british_tech_equivalent(position) -> "5a (approx.)" | None

A British adjectival grade (VS, E1 ...) is read when a source states it but is
never produced from a conversion: that part comes only from a source or a human.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

LADDER_PATH = Path(__file__).resolve().parent / "grades_ladder.json"
APPROX = " (approx.)"
_ROMAN = re.compile(r"^(?:XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)[+-]?$")
_AID = re.compile(r"^[AC][0-5]\+?$")
_ADJ = re.compile(r"^(?:M|D|HD|VD|HVD|MS|S|HS|MVS|VS|HVS|E\d{1,2})$")


@lru_cache(maxsize=1)
def ladder() -> dict:
    return json.loads(LADDER_PATH.read_text())


def system_code(system: str | None) -> str | None:
    """Map a source's system tag (french, FS, uiaa, uk_adjectival_tech ...) to a ladder system."""
    if not system:
        return None
    for code, names in ladder()["aliases"].items():
        if system in names or system.lower() in [n.lower() for n in names]:
            return code
    return None


def detect_system(value: str) -> str | None:
    """Only unambiguous forms: Roman numerals, YDS, British adjectival. '5c' is never guessed."""
    toks = _tokens(value)
    if any(_ROMAN.match(t) for t in toks):
        return "uiaa"
    if any(re.match(r"^5\.\d", t) for t in toks):
        return "yds"
    if any(_ADJ.match(t.upper()) and len(t) > 1 for t in toks):
        return "uk_adjectival"
    return None


def _tokens(value: str) -> list[str]:
    v = re.sub(r"\([^)]*\)", " ", value or "").replace("–", "/").replace("—", "/")
    out = []
    for t in re.split(r"[\s/,;]+", v):
        t = t.strip().rstrip(".")
        m = re.match(r"^([IVX]+[+-]?)-([IVX]+[+-]?)$", t) or re.match(r"^(\d[abc]\+?)-(\d[abc]\+?)$", t)
        out += [m.group(1), m.group(2)] if m else ([t] if t else [])
    return out


def position(grade_value: str | None, system: str | None) -> float | None:
    """Ladder position of a free-climbing grade as written; the midpoint of a range
    ("6a+/6b", "V+/6a"); aid parts are ignored. None when nothing can be placed."""
    if not grade_value:
        return None
    code = system_code(system) or detect_system(grade_value)
    if code in (None, "aid"):
        return None
    free = ladder()["free"]
    found, tech, adj = [], [], []
    for t in _tokens(grade_value):
        if _AID.match(t.upper()):
            continue
        if _ROMAN.match(t):
            found.append(free["uiaa"][t])
        elif code == "french":
            t = t.lower().removeprefix("f")
            if t in free["french"]:
                found.append(free["french"][t])
        elif code == "yds":
            if t.lower() in free["yds"]:
                found.append(free["yds"][t.lower()])
        elif code == "ewbank":
            if t in free["ewbank"]:
                found.append(free["ewbank"][t])
        elif code in ("uk_technical", "uk_adjectival"):
            if t.lower() in free["uk_technical"]:
                tech.append(free["uk_technical"][t.lower()])
            elif code == "uk_adjectival" and t.upper() in free["uk_adjectival_typical"]:
                adj.append(free["uk_adjectival_typical"][t.upper()])
    found += tech or adj
    return round(sum(found) / len(found), 2) if found else None


def aid_position(grade_value: str | None) -> float | None:
    """Hardest aid grade in the value, on the separate aid scale (A0 = 0 ... A5 = 5)."""
    aid = ladder()["aid"]
    vals = [aid[t.upper()] for t in _tokens(grade_value or "") if t.upper() in aid]
    return max(vals) if vals else None


def british_tech_equivalent(pos: float | None) -> str | None:
    """Nearest British technical grade, always labelled approximate. Never adjectival."""
    if pos is None:
        return None
    tech = ladder()["free"]["uk_technical"]
    best = min(tech, key=lambda g: (abs(tech[g] - pos), tech[g]))
    return best + APPROX


# --- the parts of a grade, each named for its own scale ---------------------------------
# A grade keeps the passage the source prints ("original") and, beside it, the parts read
# from that passage. Every part has its own key, so two scales that share a symbol never
# collide: "E1" is `exposure` on a Camptocamp line and `british_adjectival` on a British
# one; "D" is `alpine` (Difficile) or `british_adjectival` (Diff); "II" is `commitment` or
# a UIAA free grade. Nothing is converted and no part is filled in from another.
SINGLE_PARTS = ("obligatory", "aid", "alpine", "british_adjectival", "commitment",
                "objective_danger", "equipment", "exposure")
PART_NOTES = {
    "free": "free-climbing grades as printed, each with its system (french, uiaa, yds, uk_technical, ewbank ...)",
    "obligatory": "the hardest free grade that cannot be avoided by pulling on gear (\"6a obl.\", the 6a of \"7a>6a\")",
    "aid": "aid grade (A0 ... A5, C0 ... C5)",
    "alpine": "overall alpine grade (F, PD, AD, D, TD, ED ...)",
    "british_adjectival": "British adjectival grade (M, D, VD, S, HS, VS, HVS, E1 ...)",
    "commitment": "commitment or engagement grade (I ... VI)",
    "objective_danger": "objective danger (X1 ...)",
    "equipment": "quality of the gear in place (P1, P1+, P2 ...)",
    "exposure": "exposure (E1 ... on the Camptocamp scale)",
    "other": "any other grade printed in the passage (ice, mixed, seriousness letters ...)",
}


def empty_parts() -> dict:
    return {"free": [], **{k: None for k in SINGLE_PARTS}, "other": []}


def position_of(grade: dict | None) -> float | None:
    """Ladder position of a grade value ({"value", "system", "parts"?}). With parts, only
    a free grade (else a stated British adjectival grade) is placed: an alpine overall
    grade, a commitment grade or an aid grade never is."""
    if not grade:
        return None
    parts = grade.get("parts")
    if parts is None:
        return position(grade.get("value"), grade.get("system"))
    for f in parts.get("free") or []:
        p = position(f.get("value"), f.get("system"))
        if p is not None:
            return p
    if parts.get("british_adjectival"):
        return position(parts["british_adjectival"], "uk_adjectival")
    return None

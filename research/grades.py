"""One internal difficulty ladder (spec 7. Normalise). Code, no model.

The ladder is the tracked data file grades_ladder.json, written from the published
comparison tables named in its "sources". Positions are UIAA-anchored (UIAA I = 1 ...
XII = 12, a '+' or '-' is a third of a grade). Every conversion is approximate. Systems
stay distinct: a symbol is placed only by its own system's table.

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
    """Only unambiguous forms: YDS, British adjectival. '5c' is never guessed, and neither
    is a roman numeral (decided 2026-12-04): "V+" is UIAA on one site and a French-style
    sport grade on another, so with no system stated it is not placed at all."""
    toks = _tokens(value)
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
            # a roman numeral is placed only as UIAA. Under any other system it is that
            # system's own symbol (a Spanish or French sport "V+"), for which no published
            # table was found: it is not placed, and never read as a figure (V is not 5).
            if code == "uiaa":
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
    return {"free": [], **{k: None for k in SINGLE_PARTS}, "other": [], "unassigned": []}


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


# --- the catalogue: which scales can a printed symbol belong to --------------------------
# Mechanics, no model. A symbol alone is often ambiguous ("E1", "D", "S", "II", "6+"), so
# the catalogue answers "which scales COULD this be", never "which one it is": the reader
# of the page (the agent, from the label or the position on the line) picks among them,
# and the code refuses a pick the catalogue rules out. A symbol the catalogue does not
# know is kept and counted, so new notations surface instead of vanishing.
_R = r"(?:XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)"
SCALES: dict[str, tuple[str, str]] = {
    # free climbing
    "french": (r"[Ff]?[1-9](?:[abcABC]\+?|\+)?", "French sport: 4, 5+, 6a, 7b+"),
    "french_roman": (r"(?:III|II|I|IV|V)[+-]?", "French and Spanish lower grades written in roman: IV+, V-, V, V+ (then 6a)"),
    "uiaa": (_R + r"[+-]?", "UIAA roman: IV+, VI-, VIII"),
    "uiaa_arabic": (r"(?:1[0-2]|[1-9])[+-]?", "UIAA in figures: 6+, 7-"),
    "yds": (r"5\.(?:1[0-5]|\d)(?:[abcd](?:/[abcd])?|[+-])?", "Yosemite Decimal: 5.9, 5.10a, 5.11+"),
    "uk_technical": (r"[1-7][abc]", "British technical: 4c, 5b, 6a"),
    "ewbank": (r"(?:[1-3]\d|[1-9])", "Ewbank (Australia, New Zealand, South Africa): 14, 22"),
    "saxon": (r"(?:XII|XI|X|IX|VIII|VII)[abc]", "Saxon: VIIb, IXa"),
    "nordic": (r"[3-9][+-]", "Norwegian and Swedish: 5-, 6+"),
    "brazilian": (r"(?:" + _R + r"sup|(?:[1-9]|1[0-3])[abc])", "Brazilian: VIsup, 7a"),
    "font": (r"[Ff]?[3-9][ABC]\+?", "Fontainebleau boulder: 6A, 7C+"),
    "v_scale": (r"V(?:B|1[0-7]|\d)[+-]?", "Hueco boulder: V4, V10"),
    # overall and seriousness
    "alpine": (r"(?:F|PD|AD|D|TD|ED|ABO|EX)[+-]?|ED[1-7]", "Alpine overall (IFAS): PD+, AD, TD-, ED2"),
    "alpine_german": (r"(?:L|WS|ZS|S|SS|AS)[+-]?|AS[1-7]", "Alpine overall, German letters: WS+, ZS, SS-"),
    "british_adjectival": (r"(?:M|D|HD|VD|HVD|MS|S|HS|MVS|VS|HVS|XS|E(?:1[0-2]|[1-9]))[+-]?",
                           "British adjectival: VD, HS, VS, HVS, E3"),
    "commitment": (r"(?:VII|VI|V|IV|III|II|I)", "Commitment or engagement: I to VII"),
    "objective_danger": (r"X[1-5]", "Objective danger (Camptocamp): X1 to X5"),
    "equipment": (r"P[1-4]\+?", "Gear in place (Camptocamp): P1, P1+, P2"),
    "exposure": (r"E[1-6]", "Exposure (Camptocamp): E1 to E6"),
    "yds_protection": (r"(?:G|PG|PG-?13|R|X|R/X)", "Protection (North America): PG13, R, X"),
    # other media
    "aid": (r"[AC][0-6][+-]?", "Aid: A0, A2+, C1"),
    "ice": (r"(?:WI|AI)\d{1,2}[+-]?", "Ice: WI4, AI3"),
    "mixed": (r"(?:M|D)\d{1,2}[+-]?", "Mixed and dry tooling: M6, D8"),
    "via_ferrata": (r"K[1-6]", "Via ferrata (Hüsler): K1 to K6"),
    "hiking": (r"T[1-6][+-]?", "Alpine hiking (SAC): T4"),
}
_SCALE_RX = {k: re.compile(rx) for k, (rx, _) in SCALES.items()}
FREE_SCALES = {"french", "french_roman", "uiaa", "uiaa_arabic", "yds", "uk_technical", "ewbank", "saxon", "nordic",
               "brazilian", "font", "v_scale"}
# which scales each grade part may hold; `other` may hold anything
PART_SCALES = {
    "free": FREE_SCALES, "obligatory": FREE_SCALES, "aid": {"aid"},
    "alpine": {"alpine", "alpine_german"}, "british_adjectival": {"british_adjectival"},
    "commitment": {"commitment"}, "objective_danger": {"objective_danger"},
    "equipment": {"equipment"}, "exposure": {"exposure"},
}


def scales_of(symbol: str) -> set[str]:
    """Every scale one printed symbol could belong to; empty when the catalogue does not
    know it. A range or pair ("6a/6a+", "V+/VI-") is known by its ends."""
    s = re.sub("[°ºª]", "", (symbol or "").strip().strip(".,;:()[]"))   # Spanish "5º+", Italian "4°"
    if not s:
        return set()
    hit = {k for k, rx in _SCALE_RX.items() if rx.fullmatch(s)}
    if not hit and re.search(r"[/-]", s):
        ends = [e for e in re.split(r"[/-]", s) if e]
        sets = [scales_of(e) for e in ends] if len(ends) == 2 else []
        if sets and all(sets):
            hit = sets[0] & sets[1]      # both ends on one scale; "II/X2" is two symbols, not a range
    return hit


# parts whose scale is a closed list of symbols: a symbol the catalogue does not know
# cannot be one of them (exposure "E" is the compass direction East, not a grade)
CLOSED_PARTS = ("aid", "commitment", "objective_danger", "equipment", "exposure")


def part_allowed(part: str, symbol: str) -> bool:
    """False when the catalogue knows the symbol and rules this part out (alpine "6a",
    aid "TD", exposure "P2"), or when the part's scale is a closed list and the symbol is
    not on it (exposure "E"). Elsewhere an unknown symbol is allowed, so new notations
    surface instead of vanishing."""
    known = scales_of(symbol)
    if part in CLOSED_PARTS:
        return bool(known & PART_SCALES[part])
    return part not in PART_SCALES or not known or bool(known & PART_SCALES[part])


def looks_like_a_grade(value: str) -> bool:
    """False only for a plain word: letters only, with lower case, four or more long, and
    no symbol the catalogue knows ("Marche", "facile", "easy"). A notation the catalogue
    does not know yet ("MD+", "IV,5") still passes, so it surfaces instead of vanishing."""
    v = (value or "").strip()
    if identify(v):
        return True
    return not (len(v) >= 4 and v.replace(" ", "").isalpha() and any(ch.islower() for ch in v))


def identify(passage: str) -> list[dict]:
    """The grade symbols in a printed passage, each with the scales it could belong to:
    [{"symbol", "scales": [...]}]. Words that are no grade are left out."""
    out = []
    for word in re.split(r"[\s,;>()\[\]]+", passage or ""):
        word = word.strip().strip(".:")
        for t in ([word] if scales_of(word) else re.split(r"[/-]", word)):
            sc = scales_of(t)
            if sc:
                out.append({"symbol": t.strip(".:"), "scales": sorted(sc)})
    return out


def outside_system(written: str | None, system: str | None) -> list[dict]:
    """Free-climbing symbols in a printed grade that are not on the scale the record names:
    [{"symbol", "could_be": [what each possible scale is]}]. "V+ y 6a+" labelled French holds
    V+, which is French written in roman or UIAA: the screen says so instead of showing one
    system's name over both (V is not 5: nothing is decided here, the doubt is only shown).
    Empty when the system's name is not one the ladder knows."""
    code = system_code(system)
    if not code:
        return []
    out, seen = [], set()
    for g in identify(written or ""):
        free = set(g["scales"]) & FREE_SCALES
        if free and code not in g["scales"] and g["symbol"] not in seen:
            seen.add(g["symbol"])
            out.append({"symbol": g["symbol"], "could_be": [SCALES[k][1] for k in sorted(free)]})
    return out


def unassigned(original: str, parts: dict) -> list[str]:
    """Grade symbols printed in the passage that no part holds. Every grade a source
    prints must be listed: one left over here means the reading is incomplete, and the
    record says so instead of silently keeping one grade of several. Bare figures and
    single letters are left out (they are mostly words and counts, not grades)."""
    def norm(x):
        return re.sub("[°ºª]", "", str(x or "")).strip().lower()
    held = {norm(g.get("value")) for g in parts.get("free") or []}
    held |= {norm(parts.get(k)) for k in SINGLE_PARTS if parts.get(k)}
    held |= {norm(v) for v in parts.get("other") or []}
    held |= {e for h in list(held) for e in re.split(r"[/\s-]+", h) if e}
    out = []
    for x in identify(original):
        sym = x["symbol"]
        if len(sym) < 2 or sym.isdigit() or norm(sym) in held or sym in out:
            continue
        out.append(sym)
    return out

"""Stage 5, Extract: one captured page -> native records, one per route, as written.

Actions: extract.run, extract.get.

The extraction agent (research/agents/extraction/) returns a compact draft; this module
checks every quote against the page's cleaned text (whitespace-normalised) and builds
native records from what survives. A field whose quote is not found is dropped and
counted in `repairs`. Descent rule: if any descent fact fails its check, the whole
descent section of that record is rejected (null) and reported.

Keys (under research/<id>/):
    extract/<source>/<capture_id>/<run>/<route-slug>.json   native records
    extract/<source>/<capture_id>/<run>/_summary.json       what happened (marks the capture done)
    extract/_names_only.jsonl                                names only listed on a page (for the roster)
    extract/_leftovers.jsonl                                 facts no field holds (leftovers check)

The model call is the module attribute CALL (None = the `claude` command); tests replace it.
"""
from __future__ import annotations

import json
import re
import unicodedata

from research import conditions as cond
from research import grades
from research.core import agents, gate, ids, lineage, store
from research.core.actions import action
from research.core.schemas import SchemaError, errors, validate

CALL = None                 # call(prompt, model, tools) -> text; None = claude -p
TEXT_SUFFIX = ".clean.txt"  # cleaned text beside the raw page (<raw minus ext>.clean.txt) when the manifest has no text_key
MANIFEST_SUFFIX = ".capture.json"  # capture manifest entry beside the raw page
STAGE = "extract"
NUMBER_WORDS = {  # small on purpose: counts written as words (abseil counts, pitch counts)
    1: "one un una uno un une ein eine eins jeden single seul seule einzige einziger einzigen unico unica", 2: "two dos due deux zwei", 3: "three tres tre trois drei",
    4: "four cuatro quattro quatre vier", 5: "five cinco cinque cinq funf fünf",
    6: "six seis sei sechs", 7: "seven siete sette sept sieben", 8: "eight ocho otto huit acht",
    9: "nine nueve nove neuf neun", 10: "ten diez dieci dix zehn"}
_PUNCT = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                        " ": " ", "­": None})


# --- text checks -----------------------------------------------------------------

def ws(s: str) -> str:
    """Whitespace-normalised form used for every quote check."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "").translate(_PUNCT)).strip()


def loose(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9+]+", " ", s.replace("º", "").replace("°", "").replace("ª", "")).strip()


# A title often joins the route's name to its crag, peak or wall: "Doorpost on Bosigran",
# "Bosigran - Doorpost", "Torre Grande - Voie Miriam", "Via del Diedro: Torre del Barancio".
# One page's agents, and a site's own data, then name the same route with and without the
# place. Two names are the same route when they are equal, or when one is a whole part of
# the other as split at such a joint. Nothing is cut out of a name by this: it only says
# two spellings meet.
_NAME_JOINT = re.compile(r"\s+(?:[-–—|·:]|on)\s+|:\s+")


def name_parts(name) -> set[str]:
    """The name and each part of it between joints, in the loose form."""
    raw = ws(str(name or ""))
    return {x for x in [loose(raw)] + [loose(p) for p in _NAME_JOINT.split(raw)] if x}


def same_name(a, b) -> bool:
    la, lb = loose(ws(str(a or ""))), loose(ws(str(b or "")))
    if not la or not lb:
        return False
    return la == lb or la in name_parts(b) or lb in name_parts(a)


# How a route is protected (a safety section, decided 2026-12-04). Keywords tag a statement
# for filtering only; a tag is never a claim, and nothing here classifies a route.
PROTECTION_PARTS = ("style", "fixed_gear", "belays")
PROTECTION_WORDS = {
    "bolt": ("parabolt", "parabolts", "bolt", "bolts", "bolted", "spit", "spits", "químico", "químicos", "quimico", "quimicos",
             "chapa", "chapas", "bohrhaken", "klebehaken", "fix", "fixe", "goujon", "goujons", "broche", "broches", "resinati"),
    "piton": ("clavo", "clavos", "pitón", "pitones", "piton", "pitons", "peg", "pegs", "chiodo", "chiodi", "haken", "normalhaken"),
    "thread": ("thread", "threads", "sling", "slings", "cordino", "cordinos", "cordini", "cinta", "cintas", "clessidra", "clessidre",
               "sanduhr", "sanduhren", "lunule", "lunules", "baga", "bagas", "puente", "puentes"),
    "chain": ("chain", "chains", "cadena", "cadenas", "catena", "catene", "kette", "ketten", "chaîne", "maillon", "maillons",
              "anilla", "anillas", "ring", "rings", "anello", "anelli"),
    "own_gear": ("friends", "friend", "fisureros", "nuts", "cams", "camalots", "wires", "desequipada", "desequipado", "clean",
                 "trad", "autoprotección", "selbst", "attrezzare", "integrare", "proteggere", "équiper", "coinceurs", "keile"),
}


def protection_tags(words: str) -> list[dict]:
    low = re.findall(r"[^\W\d_]+", str(words).lower())
    out = []
    for tag, keys in PROTECTION_WORDS.items():
        hit = next((w for w in low if w in keys), None)
        if hit:
            out.append({"value": tag, "by": "keyword", "keyword": hit})
    return out


READER = "single"   # which reader extract.run uses unless told otherwise: "single" or "topics"

# Heights and altitudes a page states, each under its own name. None is the route length.
HEIGHT_KEYS = ("elevation_gain", "elevation_loss", "climbing_height", "approach_height",
               "elevation_min", "elevation_max", "climbing_start_elevation")


def grade_token_in(value, passage) -> bool:
    """`value` stands in `passage` as a whole grade token: "5b" is not found in "5b+",
    "D" not in "TD", "E1" not in "E11"."""
    v = loose(value)
    return bool(v) and re.search(rf"(?<![a-z0-9]){re.escape(v)}(?![a-z0-9+])", loose(passage)) is not None


def numbers(s: str) -> list[float]:
    return [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", s or "")]


def number_in(value, quote: str) -> bool:
    return any(abs(n - float(value)) < 1e-6 for n in numbers(quote))


def derived_pitch_count(pitches) -> int | None:
    """A route's pitch count worked out from its listed pitches, or None.

    n only when the listed pitch numbers are exactly 1..n (no gap, no duplicate): a
    partial list ("pitch 4 crux", or 1, 2, 5) is not a count. Pure; never used for
    anything in the descent section (descent is never derived). Shared by the extraction
    scorer and normalise; the extraction agent itself never derives a count."""
    nums = [p.get("number") if isinstance(p, dict) else None for p in pitches or []]
    if not nums or not all(type(n) is int for n in nums):
        return None
    return len(nums) if sorted(nums) == list(range(1, len(nums) + 1)) else None


def count_in(value: int, quote: str) -> bool:
    if number_in(value, quote):
        return True
    words = set(loose(quote).split())
    return bool(words & set(NUMBER_WORDS.get(value, "").split()))


# Coordinates as written: decimal degrees (46.6189, 46,6189°), degrees and decimal minutes
# (46°37.13'N), or degrees, minutes and seconds (46°37'08"N, 46° 37′ 8.2″ N).
_DEG = r"(\d{1,3}(?:[.,]\d+)?)\s*(?:°|º|˚|deg\b)"
_MIN = r"\s*(\d{1,2}(?:[.,]\d+)?)\s*(?:'|′|’|´|min\b)"
_SEC = r"\s*(\d{1,2}(?:[.,]\d+)?)\s*(?:\"|″|”|''|′′|sec\b)"
_COORD = re.compile(_DEG + "(?:" + _MIN + "(?:" + _SEC + ")?)?")
_DECIMAL = re.compile(r"(?<![\d.,])(\d{1,3}[.,]\d+)(?![\d])")


def _f(x: str) -> float:
    return float(x.replace(",", "."))


def _step(x: str | None) -> float:
    """One unit of the last written digit of x (46.62 -> 0.01, 8 -> 1)."""
    if not x:
        return 1.0
    x = x.replace(",", ".")
    return 10 ** -len(x.split(".")[1]) if "." in x else 1.0


def coordinates_in(quote: str) -> list[tuple[float, float, str]]:
    """Every coordinate written in quote as (decimal degrees, tolerance, as written).
    The tolerance is one unit of the last digit written, so a correct conversion of a
    rounded DMS value passes and a different place does not."""
    out, spans = [], []
    for m in _COORD.finditer(quote or ""):
        d, mi, se = m.group(1), m.group(2), m.group(3)
        val = _f(d) + (_f(mi) / 60 if mi else 0) + (_f(se) / 3600 if se else 0)
        tol = _step(se) / 3600 if se else _step(mi) / 60 if mi else _step(d)
        out.append((val, tol, m.group(0).strip()))
        spans.append(m.span())
    for m in _DECIMAL.finditer(quote or ""):
        if any(a <= m.start() < b for a, b in spans):
            continue
        out.append((_f(m.group(1)), _step(m.group(1)), m.group(1)))
    return out


def coordinate_in(value: float, quote: str) -> str | None:
    """The coordinate as written in quote that value (decimal degrees, sign ignored) is,
    or None."""
    v = abs(float(value))
    for val, tol, written in coordinates_in(quote):
        if abs(v - val) <= tol + 1e-9:
            return written
    return None


# --- descent keywords --------------------------------------------------------------
# A descent method tag is attached ONLY when the source's own words contain one of these
# (de, it, en, fr, es, ca, sl). Patterns run on fold()ed text (lower case, ascii, ß -> ss)
# and match whole words. Station phrases are removed first: a sentence saying abseil
# stations exist is not a statement that the descent is by abseil. A negation word
# leaves the words untagged. No keyword: no tag; the words stay as written.

METHOD_KEYWORDS = {
    "abseil": [
        r"abseil(?:s|ing|ed)?", r"rappel(?:s|ling|ing|led|ed)?", r"raps?",            # en (+ fr rappel)
        r"abseilen", r"abseilt", r"abgeseilt", r"abseilend", r"abseilfahrt(?:en)?",   # de
        r"seil(?:en|t|te|ten) (?:[a-z0-9]+ ){0,6}?ab",                                  # de, split verb: "seilen wir uns ... ab"
        r"(?:in|a) (?:corda )?doppia", r"\d+ doppie", r"doppie da", r"calata in doppia",  # it
        r"descente en rappel", r"rappels?",                                         # fr
        r"rapel(?:es|ar|ando|s)?", r"rapelan\w*",                                    # es, ca (ràpel)
        r"po vrvi", r"abzajl\w*", r"spust\w* z vrvjo",                               # sl
    ],
    "walk_off": [
        r"walk(?:ed|ing)? (?:off|down)", r"walk-off", r"on foot",                    # en
        r"zu fuss", r"abwandern", r"gehgelande",                                     # de
        r"a piedi",                                                                 # it
        r"a pied",                                                                  # fr
        r"a pie", r"caminando",                                                     # es
        r"a peu", r"caminant",                                                      # ca
        r"sestop\w* pes", r"pes sestop\w*", r"pes po (?:poti|stezi)",                # sl (peš)
    ],
    "scramble_down": [
        r"scrambl\w*", r"down ?climb\w*", r"climb(?:ing)? down",                    # en
        r"abklettern\w*", r"abgeklettert", r"abkletter\w*",                          # de
        r"disarrampic\w*",                                                          # it
        r"desescalad\w*",                                                           # fr
        r"destrep\w*",                                                              # es
        r"desgrimp\w*",                                                             # ca
        r"plezanj\w* navzdol", r"navzdol plez\w*",                                   # sl
    ],
    "lower_off": [
        r"lower(?:ed|ing)? off", r"lower-off", r"ablassen", r"abgelassen", r"farsi calare",
        r"moulinette",
    ],
    "via_ferrata": [r"via ferrata", r"ferrata", r"ferrate", r"klettersteig\w*", r"ferata", r"zavarovana pot"],
}
STATION_PHRASES = [
    r"abseil ?(?:station|point|anchor|bolt|ring|tat)s?", r"rap (?:station|anchor)s?",          # en
    r"abseil(?:stelle|stellen|haken|stand|stande|stand|ring|ringe|ose|osen|piste|pisten|kette|ketten)",  # de
    r"sost[ae] (?:di|da|per) (?:calata|doppia)", r"ancoragg\w*", r"anelli? di calata",           # it
    r"relais (?:de|pour) rappel", r"points? de rappel", r"anneaux? de rappel",                 # fr
    r"(?:reunion(?:es)?|anclajes?|puntos?) de rapel", r"reunio(?:ns)? de rapel",               # es, ca
    r"sidrisc\w*",                                                                             # sl
]
NEGATIONS = {"not", "no", "nicht", "kein", "keine", "keinen", "non", "ne", "pas", "sans", "sin", "ni",
             "brez", "cap", "senza", "ohne", "without"}
DESCENT_PATH_WORDS = [r"descent", r"abstieg\w*", r"discesa", r"descente", r"descenso", r"baixada", r"sestop\w*",
                      r"way down"]


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower().replace("ß", "ss"))
    s = s.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9-]+", " ", s).strip()


def _first(patterns, text: str) -> str | None:
    for p in patterns:
        m = re.search(rf"(?<![a-z0-9]){p}(?![a-z0-9])", text)
        if m:
            return m.group(0)
    return None


def words_in(value: str, quote: str) -> bool:
    """value occurs in quote as whole words (so "abseil" is not found in "abseilen")."""
    v = fold(value)
    return bool(v) and f" {v} " in f" {fold(quote)} "


def method_tag(words: str) -> dict | None:
    """The keyword tag for a stated way down, or None (no explicit method word)."""
    t = fold(words)
    for p in STATION_PHRASES:
        t = re.sub(rf"(?<![a-z0-9]){p}(?![a-z0-9])", " ", t)
    if set(t.split()) & NEGATIONS:
        return None
    hits = {tag: _first(pats, t) for tag, pats in METHOD_KEYWORDS.items()}
    hits = {k: v for k, v in hits.items() if v}
    if len(hits) != 1:  # none, or two methods in one phrase: leave as written, untagged
        return None
    (tag, kw), = hits.items()
    return {"value": tag, "by": "keyword", "keyword": kw}


def feature_kind(kind: str, words: str) -> str:
    """abseil_anchor / descent_path only when the words say so; else other."""
    t = fold(words)
    if kind == "abseil_anchor":
        return kind if (_first(STATION_PHRASES, t) or _first(METHOD_KEYWORDS["abseil"], t)) else "other"
    if kind == "descent_path":
        return kind if _first(DESCENT_PATH_WORDS, t) else "other"
    return kind


class Checker:
    """Builds native fields from the agent's draft, keeping only what the text supports."""

    def __init__(self, text: str, capture: str, picture_keys=(), captions=None):
        self.text = ws(text)
        self.capture = capture
        self.picture_keys = set(picture_keys)
        self.captions = dict(captions or {})
        self.repairs = 0
        self.notes: list[str] = []

    def fail(self, what: str, why: str) -> None:
        self.repairs += 1
        self.notes.append(f"{what}: {why}")

    def found(self, quote, what: str) -> bool:
        if quote and ws(quote) and ws(quote) in self.text:
            return True
        self.fail(what, f"quote not in text: {str(quote)[:80]!r}")
        return False

    def field(self, value, as_written: str, quote: str) -> dict:
        return {"value": value, "as_written": as_written,
                "evidence": [{"capture": self.capture, "quote": ws(quote)}]}

    def verbatim(self, s, what):
        if s is None:
            return None
        return self.field(s, s, s) if self.found(s, what) else None

    def named(self, f, what):
        if f is None or not self.found(f["quote"], what):
            return None
        if loose(f["value"]) not in loose(f["quote"]):
            self.fail(what, f"{f['value']!r} not in its quote")
            return None
        return self.field(f["value"], f["value"], f["quote"])

    def as_words(self, f, what):
        """A descent fact: the value must be the source's own words, whole words in its quote
        (a category such as "abseil" or "mixed" is not found in "abseilen")."""
        if f is None or not self.found(f["quote"], what):
            return None
        if not words_in(f["value"], f["quote"]):
            self.fail(what, f"{f['value']!r} is not the source's words in its quote")
            return None
        return self.field(f["value"], f["value"], f["quote"])

    def protection(self, p, what):
        """How the route is protected: each statement must be the source's own words in
        its quote. Tags are attached here by code from keywords, never by the agent."""
        if p is None:
            return None
        out = {}
        for part in PROTECTION_PARTS:
            facts = []
            for i, f in enumerate(p.get(part) or [], 1):
                got = self.as_words(f, f"{what} {part} {i}")
                if got is not None:
                    facts.append({**got, "tags": protection_tags(got["value"])})
            out[part] = facts
        return out if any(out.values()) else None

    def conditions(self, c, what, language=None):
        """When the route is good to climb and what threatens it: each statement must be
        the source's own words in its quote. Tags are attached here by code from keywords
        (research/conditions.py), never by the agent."""
        if c is None:
            return None
        out = {}
        for part in cond.PARTS:
            facts = []
            for i, f in enumerate(c.get(part) or [], 1):
                got = self.as_words(f, f"{what} {part} {i}")
                if got is not None:
                    facts.append({**got, "tags": cond.tags(part, got["value"], language)})
            out[part] = facts
        return out if any(out.values()) else None

    def grade(self, f, what):
        """The grade keeps the passage as printed (`original`), then its parts. A part is
        kept only when it is a whole token of that passage; nothing is converted."""
        if f is None or not self.found(f["quote"], what):
            return None
        if loose(f["value"]) not in loose(f["quote"]):
            self.fail(what, f"grade {f['value']!r} not in its quote")
            return None
        if not grades.looks_like_a_grade(f["value"]):     # "Marche", "facile": a word, not a grade
            self.fail(what, f"{f['value']!r} is not a grade in any known notation")
            return None
        original = f.get("original") or f["value"]
        if ws(original) not in self.text or not grade_token_in(f["value"], original):
            self.fail(what, f"grade passage not in text or without the grade: {str(original)[:80]!r}")
            original = f["value"]
        given, parts = f.get("parts") or {}, grades.empty_parts()

        def ok(v, key):
            if not grade_token_in(v, original):
                self.fail(what, f"grade part {key} {v!r} not in the printed grade {original[:60]!r}")
                return False
            if not grades.part_allowed(key, v):   # the catalogue rules this scale out for the symbol
                self.fail(what, f"grade part {key} {v!r} cannot be on that scale "
                                f"(the catalogue reads it as {sorted(grades.scales_of(v))})")
                return False
            return True

        for g in given.get("free") or []:
            if ok(g["value"], "free"):
                parts["free"].append({"value": g["value"], "system": g.get("system")})
        for k in grades.SINGLE_PARTS:
            if given.get(k) and ok(given[k], k):
                parts[k] = given[k]
        parts["other"] = [v for v in given.get("other") or [] if ok(v, "other")]
        # every grade the passage prints must be listed: what no part holds is recorded
        parts["unassigned"] = grades.unassigned(original, parts)
        if parts["unassigned"]:
            self.notes.append(f"{what}: grades printed but not listed in any part: {parts['unassigned']}")
        return self.field({"value": f["value"], "system": f.get("system"), "original": ws(original),
                           "parts": parts}, ws(original), f["quote"])

    def quantity(self, f, what):
        if f is None or not self.found(f["quote"], what):
            return None
        if not number_in(f["value"], f["quote"]) or loose(f["unit"]) not in loose(f["quote"]):
            self.fail(what, f"{f['value']} {f['unit']} not in its quote")
            return None
        return self.field({"value": f["value"], "unit": f["unit"]}, ws(f["quote"]), f["quote"])

    def count(self, f, what):
        if f is None or not self.found(f["quote"], what):
            return None
        if not count_in(f["value"], f["quote"]):
            self.fail(what, f"count {f['value']} not in its quote")
            return None
        return self.field(f["value"], ws(f["quote"]), f["quote"])

    def pictures(self, keys, what) -> list[dict]:
        out = []
        for k in keys or []:
            if k in self.picture_keys:
                out.append({"picture": k, "capture": self.capture, "caption": self.captions.get(k)})
            else:
                self.fail(what, f"unknown picture {k!r}")
        return out

    def steps(self, texts, what) -> list[dict]:
        out = []
        for t in texts or []:
            f = self.verbatim(t, f"{what} step")
            if f:
                out.append({"number": len(out) + 1, "text": f, "pictures": []})
        return out

    def features(self, feats, what, descent=False) -> list[dict]:
        """Map features. Kinds abseil_anchor / descent_path stand only when the words say so.
        Descent features come without a kind: it is decided here from their words."""
        out = []
        for f in feats or []:
            if not self.found(f["quote"], f"{what} {f.get('kind', 'feature')}"):
                continue
            geo = f.get("geometry")
            ev = {"capture": self.capture, "quote": ws(f["quote"])}
            if geo:
                flat = re.findall(r"-?\d+(?:\.\d+)?", str(geo["coordinates"]))
                written = [coordinate_in(float(x), f["quote"]) for x in flat]
                if not flat or not all(written):
                    self.fail(f"{what} {f.get('kind', 'feature')}", "coordinates not in their quote")
                    continue
                if any(w != x.lstrip("-") for w, x in zip(written, flat)):
                    ev["note"] = "coordinates as written: " + ", ".join(sorted(set(written), key=f["quote"].find))
            words = f"{f.get('label') or ''} {f['quote']}"
            if descent:  # no kind from the agent: abseil_anchor, else descent_path, only from the words
                kind = feature_kind("abseil_anchor", words)
                kind = kind if kind != "other" else feature_kind("descent_path", words)
            else:
                kind = feature_kind(f["kind"], words)
            out.append({"kind": kind, "label": f.get("label"), "geometry": geo, "evidence": [ev]})
        return out

    def section(self, s, what):
        if s is None:
            return None
        out = {"text": self.verbatim(s.get("text"), f"{what} text"),
               "time": self.named(s.get("time"), f"{what} time"),
               "steps": self.steps(s.get("steps"), what),
               "pictures": self.pictures(s.get("pictures"), what),
               "map_features": self.features(s.get("map_features"), what)}
        empty = not (out["text"] or out["time"] or out["steps"] or out["pictures"] or out["map_features"])
        return None if empty else out

    def descent(self, d, what="descent"):
        """Zero tolerance: any failed descent fact rejects the whole section.
        Returns (section or None, [problems])."""
        if d is None:
            return None, []
        before = len(self.notes)
        out = {"method": None, "methods": [], "stations": [],
               "text": self.verbatim(d.get("text"), f"{what} text"),
               "steps": self.steps(d.get("steps"), what),
               "abseil_count": self.count(d.get("abseil_count"), f"{what} abseil count"),
               "abseils": [], "rope_length": self.quantity(d.get("rope_length"), f"{what} rope length"),
               "pictures": self.pictures(d.get("pictures"), what),
               "map_features": self.features(d.get("map_features"), what, descent=True)}
        for m in d.get("methods") or []:  # the source's words; a tag only from an explicit keyword
            f = self.as_words(m, f"{what} method")
            if f:
                out["methods"].append({**f, "tag": method_tag(m["value"])})
        for st in d.get("stations") or []:
            f = self.as_words(st, f"{what} station")
            if f:
                out["stations"].append(f)
        seen = set()
        for a in d.get("abseils") or []:
            w = f"{what} abseil {a['number']}"
            if a["number"] in seen:
                self.fail(w, "abseil number repeated")
            seen.add(a["number"])
            if not self.found(a["quote"], w):
                continue
            out["abseils"].append({"number": a["number"], "length": self.quantity(a.get("length"), f"{w} length"),
                                   "anchor": self.verbatim(a.get("anchor"), f"{w} anchor")})
        n = d.get("abseil_count")
        if n is not None and len(d.get("abseils") or []) > n["value"]:
            self.fail(what, f"{len(d['abseils'])} abseils listed but count says {n['value']}")
        problems = self.notes[before:]
        return (None, problems) if problems else (out, [])


def to_native(route: dict, ck: Checker, *, source: str, url: str, language: str):
    """Agent draft route -> (native record or None, descent problems)."""
    name = ck.named(route["name"], "name")
    if name is None:
        return None, []
    rn = route["name"]["value"]
    link = route.get("link_up")
    link_up = None
    if link is not None:
        if not ck.found(link["quote"], f"{rn} link_up"):
            return None, []  # a link-up we cannot show is never kept as a plain route
        link_up = ck.field(link["of"], ws(link["quote"]), link["quote"])
    pitches = [{"number": p["number"],
                "length": ck.quantity(p.get("length"), f"{rn} pitch {p['number']} length"),
                "grade": ck.grade(p.get("grade"), f"{rn} pitch {p['number']} grade"),
                "description": ck.verbatim(p.get("description"), f"{rn} pitch {p['number']} description"),
                "pictures": ck.pictures(p.get("pictures"), f"{rn} pitch {p['number']}")}
               for p in route.get("pitches") or []]
    descent, problems = ck.descent(route.get("descent"), f"{rn} descent")
    rec = {"source": source, "source_url": url, "source_route_id": None, "capture": ck.capture,
           "language": language, "name": name, "link_up": link_up,
           "crag": ck.named(route.get("crag"), f"{rn} crag"),
           "sector": ck.named(route.get("sector"), f"{rn} sector"),
           "grade": ck.grade(route.get("grade"), f"{rn} grade"),
           "length": ck.quantity(route.get("length"), f"{rn} length"),
           "heights": {k: ck.quantity(v, f"{rn} {k}") for k, v in (route.get("heights") or {}).items()
                       if k in HEIGHT_KEYS and v is not None},
           "pitch_count": ck.count(route.get("pitch_count"), f"{rn} pitch count"),
           "pitches": pitches,
           "gear": ck.verbatim(route.get("gear"), f"{rn} gear"),
           "protection": ck.protection(route.get("protection"), f"{rn} protection"),
           "conditions": ck.conditions(route.get("conditions"), f"{rn} conditions", language),
           "approach": ck.section(route.get("approach"), f"{rn} approach"),
           "parking": ck.section(route.get("parking"), f"{rn} parking"),
           "descent": descent,
           "access_text": ck.verbatim(route.get("access_text"), f"{rn} access"),
           "restriction_text": ck.verbatim(route.get("restriction_text"), f"{rn} restriction"),
           "first_ascent": ck.verbatim(route.get("first_ascent"), f"{rn} first ascent"),
           "history": ck.verbatim(route.get("history"), f"{rn} history"),
           "rock_type": ck.named(route.get("rock_type"), f"{rn} rock type"),
           "climbing_type": ck.as_words(route.get("climbing_type"), f"{rn} climbing type"),
           "description": ck.verbatim(route.get("description"), f"{rn} description"),
           "pictures": ck.pictures(route.get("pictures"), rn)}
    validate("native-record", rec)
    return rec, problems


def process(inp: dict, *, source: str, call=None, model: str | None = None) -> dict:
    """Run the extraction agent on one page input and keep what the text supports."""
    out = agents.run_agent("extraction", inp, call=call or CALL, model=model)
    ck = Checker(inp["text"], inp["capture"], [p["picture"] for p in inp["pictures"]],
                 {p["picture"]: p.get("caption") for p in inp["pictures"]})
    lang = out.get("language") or inp.get("language_hint") or "und"
    records, kept, rejected = [], [], []
    for r in out["routes"]:
        try:
            rec, problems = to_native(r, ck, source=source, url=inp["url"], language=lang)
        except SchemaError as err:
            ck.fail(r["name"]["value"], f"record not schema-valid, dropped: {str(err)[:120]}")
            continue
        if rec is None:
            continue
        records.append(rec)
        kept.append(r)
        if problems:
            rejected.append({"route": rec["name"]["value"], "problems": problems})
    names = []
    for n in out["names_only"]:
        if ck.found(n["quote"], f"names_only {n['value']}") and loose(n["value"]) in loose(n["quote"]):
            names.append({"name": n["value"], "quote": ws(n["quote"])})
    return {"records": records, "drafts": kept, "names_only": names, "language": lang,
            "repairs": ck.repairs, "notes": ck.notes, "descent_rejected": rejected}


def run_prompt(agent: str, variant: str, input_doc, *, call=None, model: str | None = None):
    """Run a second prompt kept in an agent folder (<variant>.md with
    <variant>.input/output.schema.json), with the same check-and-retry as run_agent."""
    a = agents.load(agent)
    d = a["dir"]
    in_s = json.loads((d / f"{variant}.input.schema.json").read_text())
    out_s = json.loads((d / f"{variant}.output.schema.json").read_text())
    bad = errors(in_s, input_doc)
    if bad:
        raise SchemaError(f"{agent}/{variant}: invalid input: {'; '.join(bad[:5])}")
    prompt = agents.render((d / f"{variant}.md").read_text(), input_doc, out_s)
    call, model = call or CALL or agents.claude_call, model or a["config"]["model"]
    problem = None
    for attempt in (1, 2):
        p = prompt if attempt == 1 else prompt + f"\n\n## Your previous reply was rejected\n\n{problem}\n\nReply again with valid JSON only."
        try:
            doc = agents.parse(call(p, model, []))
        except (json.JSONDecodeError, IndexError) as e:
            problem = f"Not valid JSON: {e}"
            continue
        bad = errors(out_s, doc)
        if not bad:
            return doc
        problem = "Schema errors: " + "; ".join(bad[:10])
    raise agents.AgentError(f"{agent}/{variant}: invalid output after retry: {problem}")


def check_leftovers(inp: dict, drafts: list[dict], *, call=None) -> tuple[list[dict], int]:
    """The leftovers check. Returns (verified leftovers, unverified count)."""
    out = run_prompt("extraction", "leftovers", {"url": inp["url"], "text": inp["text"], "records": drafts}, call=call)
    text = ws(inp["text"])
    good = [x for x in out["leftovers"] if ws(x["quote"]) and ws(x["quote"]) in text]
    return good, len(out["leftovers"]) - len(good)


def label_picture(path: str, *, alt=None, caption=None, call=None) -> dict:
    """The picture agent on one image file (it reads the file with the Read tool)."""
    return agents.run_agent("picture", {"image_path": str(path), "alt": alt, "caption": caption}, call=call or CALL)


# --- evals -------------------------------------------------------------------------

def evaluate(agent: str, split: str = "test", *, limit: int | None = None, call=None, model=None) -> dict:
    """Run the eval gate for "extraction" or "picture" with its folder's scorer.py.
    Extraction is scored on what this stage keeps after its quote checks.
    `limit` scores only the first n items of the split (a cheap smoke run, never a gate):
    the agent folder is copied to a temp dir with a cut-down split file."""
    import importlib.util
    import shutil
    import tempfile
    from pathlib import Path

    from research.core import evalkit
    a = agents.load(agent)
    spec = importlib.util.spec_from_file_location(f"{agent}_scorer", a["dir"] / "scorer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fn = None
    if agent == "extraction":
        def fn(inp):
            return process(inp, source="gold", call=call, model=model)
    if not limit:
        return evalkit.run_eval(agent, mod.score, split=split, fn=fn, model=model, call=call or CALL)
    items_p, split_p = evalkit._gold_paths(agent, None)
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp) / agent
        shutil.copytree(a["dir"], d)
        cut = json.loads(split_p.read_text())
        cut[split] = cut[split][:limit]
        (Path(tmp) / "split.json").write_text(json.dumps(cut))
        cfg = dict(a["config"], gold={"items": str(items_p), "split": str(Path(tmp) / "split.json")})
        (d / "agent.json").write_text(json.dumps(cfg))
        return evalkit.run_eval(agent, mod.score, split=split, fn=fn, model=model, call=call or CALL,
                                agents_dir=Path(tmp))


# --- captures ----------------------------------------------------------------------

def manifest(rid: str) -> dict[str, dict]:
    """Every capture manifest entry of a research, by capture id
    (capture/<source>/<capture_id>.capture.json, written by the capture stage)."""
    out = {}
    for k in store.list_keys(f"{ids.research_prefix(rid)}/capture"):
        if k.endswith(MANIFEST_SUFFIX):
            d = store.read_json(k)
            if isinstance(d, dict) and {"capture_id", "url", "status", "source"} <= d.keys():
                out[d["capture_id"]] = d
    return out


def _is_image(e: dict) -> bool:
    return (e.get("content_type") or "").startswith("image/")


def waiting(research_id: str, entries: dict) -> list[dict]:
    """Pages Extract has still to read: they have text, are not extracted yet, and are not
    pages the site crawl found with no climbing signal at all (capture.unread_ids)."""
    from research.stages import capture
    unread = capture.unread_ids(research_id)
    return [e for e in entries.values() if _text_key(e) and not _done(research_id, e) and e["capture_id"] not in unread]


def _text_key(e: dict) -> str | None:
    if e.get("status") != "ok" or _is_image(e) or e.get("text_status") in ("not_extracted", "none", "needs_browser"):
        return None
    for k in (e.get("text_key"), e["raw_key"].rsplit(".", 1)[0] + TEXT_SUFFIX if e.get("raw_key") else None):
        if k and store.exists(k):
            return k
    return None


def _prefix(rid, e) -> str:
    return f"{ids.research_prefix(rid)}/extract/{ids.slug(e['source'])}/{e['capture_id']}"


def _done(rid, e) -> bool:
    return any(k.endswith("/_summary.json") for k in store.list_keys(_prefix(rid, e)))


def page_input(rid: str, e: dict, entries: dict[str, dict]) -> dict:
    hint = None
    bk = f"{ids.research_prefix(rid)}/brief.json"
    if store.exists(bk):
        hint = (store.read_json(bk).get("languages") or [None])[0]
    pics = [{"picture": p["raw_key"], "alt": p.get("alt"), "caption": p.get("caption"), "nearby": p.get("nearby")}
            for p in entries.values()
            if p.get("parent") == e["capture_id"] and _is_image(p) and p.get("status") == "ok" and p.get("raw_key")]
    return {"capture": e["raw_key"], "url": e["url"], "language_hint": hint,
            "text": store.read_bytes(_text_key(e)).decode("utf-8", "replace"), "pictures": pics}


@action("extract.run", stage=STAGE, summary="Extract native records from captured pages (every page not yet extracted, or the given capture ids)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"},
                               "captures": {"type": "array", "items": {"type": "string", "pattern": "^[0-9a-f]{16}$"}},
                               "limit": {"type": "integer", "minimum": 1},
                               "leftovers": {"type": "boolean"},
                               "reader": {"enum": ["single", "topics"], "description": "single (default): the one extraction agent. topics: the independent topic agents (description, grades, sizes, descent, approach, protection, conditions), joined by route name"},
                               "topics": {"type": "array", "items": {"enum": ["description", "grades", "sizes", "descent", "approach", "protection", "conditions"]},
                                          "description": "reader=topics only: run just these topic agents (default all)"},
                               "label_pictures": {"type": "boolean"},
                               "ungated": {"type": "boolean", "description": "run although the extraction (or picture) agent has not passed its test-split eval; every record is stamped gate=ungated"}}})
def run(actor, research_id, captures=None, limit=None, leftovers=True, label_pictures=False, ungated=False,
        reader=READER, topics=None):
    from research.stages import topics as topic_agents
    readers = list(topics or topic_agents.TOPICS) if reader == "topics" else ["extraction"]
    g = gate.check_all(readers + (["picture"] if label_pictures else []), ungated)
    p = ids.research_prefix(research_id)
    entries = manifest(research_id)
    browser = sorted(c for c, e in entries.items() if e.get("status") == "ok" and e.get("text_status") == "needs_browser")
    if captures:
        missing = [c for c in captures if c not in entries]
        if missing:
            raise LookupError(f"unknown capture ids: {', '.join(missing)}")
        todo = [entries[c] for c in captures]
    else:
        todo = waiting(research_id, entries)
    todo = [e for e in todo if _text_key(e)]
    skipped = len(todo) - len(todo[:limit]) if limit else 0
    todo = todo[:limit] if limit else todo
    result = {"research_id": research_id, "run": None, "pages": 0, "records": [], "names_only": 0,
              "repairs": 0, "descent_rejected": [], "leftovers": 0, "failed": [], "left_for_later": skipped,
              "needs_browser": [c for c in browser if not captures or c in captures]}
    if not todo:
        return result
    run_id = lineage.start_run(research_id, STAGE, actor, {"captures": [e["capture_id"] for e in todo], "gate": g})
    result["run"] = run_id
    result["gate"] = g
    meta = dict(research_id=research_id, run=run_id, stage=STAGE, actor=actor, gate=g)
    for e in todo:
        try:
            inp = page_input(research_id, e, entries)
            got = (topic_agents.process(inp, source=e["source"], topics=tuple(readers)) if reader == "topics"
                   else process(inp, source=e["source"]))
        except (agents.AgentError, SchemaError) as err:
            result["failed"].append({"capture_id": e["capture_id"], "error": str(err)[:300]})
            continue
        folder = f"{_prefix(research_id, e)}/{run_id}"
        keys, used = [], set()
        for rec in got["records"]:
            base = stem = ids.slug(rec["name"]["value"])
            n = 1
            while stem in used:
                n += 1
                stem = f"{base}-{n}"
            used.add(stem)
            keys.append(lineage.write_json(f"{folder}/{stem}.json", rec, derived_from=[e["raw_key"]], **meta))
        for n in got["names_only"]:
            store.append_jsonl(f"{p}/extract/_names_only.jsonl",
                               {**n, "capture": e["raw_key"], "source": e["source"], "url": e["url"], "run": run_id,
                                **({"gate": g} if g else {})})
        left_n, unverified = 0, 0
        if leftovers:
            try:
                left, unverified = check_leftovers(inp, got["drafts"])
            except (agents.AgentError, SchemaError) as err:
                left = []
                result["failed"].append({"capture_id": e["capture_id"], "error": f"leftovers: {str(err)[:200]}"})
            for x in left:
                store.append_jsonl(f"{p}/extract/_leftovers.jsonl",
                                   {**x, "quote": ws(x["quote"]), "capture": e["raw_key"], "source": e["source"],
                                    "url": e["url"], "run": run_id, **({"gate": g} if g else {})})
            left_n = len(left)
        labels = {}
        if label_pictures:
            for pic in inp["pictures"]:
                try:
                    labels[pic["picture"]] = label_picture(store.root() / pic["picture"], alt=pic.get("alt"),
                                                           caption=pic.get("caption"))
                except (agents.AgentError, SchemaError) as err:
                    labels[pic["picture"]] = {"error": str(err)[:200]}
        lineage.write_json(f"{folder}/_summary.json",
                           {"capture_id": e["capture_id"], "capture": e["raw_key"], "source": e["source"],
                            "url": e["url"], "language": got["language"], "records": keys,
                            "names_only": len(got["names_only"]), "repairs": got["repairs"], "notes": got["notes"],
                            "descent_rejected": got["descent_rejected"], "leftovers": left_n,
                            "leftovers_unverified": unverified, "picture_labels": labels},
                           derived_from=[e["raw_key"]], **meta)
        result["pages"] += 1
        result["records"] += keys
        result["names_only"] += len(got["names_only"])
        result["repairs"] += got["repairs"]
        result["descent_rejected"] += [{"capture_id": e["capture_id"], **d} for d in got["descent_rejected"]]
        result["leftovers"] += left_n
    return result


def _run_number(run_id: str) -> int:
    tail = run_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else -1


def current_summaries(research_id: str, source: str | None = None, capture_id: str | None = None) -> list[str]:
    """THE rule for re-extraction: the latest extraction run per capture is current.
    Returns the _summary.json key of the newest run of every extracted capture."""
    base = f"{ids.research_prefix(research_id)}/extract"
    if source:
        base += f"/{ids.slug(source)}"
    latest: dict[str, tuple[int, str]] = {}  # capture folder -> (run number, summary key)
    for k in store.list_keys(base):
        if not k.endswith("/_summary.json"):
            continue
        folder, run_id = k.rsplit("/", 2)[0], k.rsplit("/", 2)[1]
        if capture_id and not folder.endswith(f"/{capture_id}"):
            continue
        n = _run_number(run_id)
        if folder not in latest or n > latest[folder][0]:
            latest[folder] = (n, k)
    return [k for _, k in sorted(latest.values(), key=lambda x: x[1])]


def current_record_keys(research_id: str, source: str | None = None, capture_id: str | None = None) -> list[str]:
    """Keys of the current native records: those of the latest extraction run of each page
    (older runs are history, never current), plus the records the database scrapers write
    flat (extract/<source>/<id>.json, rewritten in place by each roster run)."""
    keys = []
    for sk in current_summaries(research_id, source, capture_id):
        keys += store.read_json(sk)["records"]
    if not capture_id:
        prefix = f"{ids.research_prefix(research_id)}/extract/"
        for k in store.list_keys(prefix + (ids.slug(source) if source else "").rstrip("/")):
            rest = k[len(prefix):]
            if rest.count("/") == 1 and k.endswith(".json") and not k.endswith(lineage.SIDECAR) \
                    and not rest.split("/")[1].startswith("_"):
                keys.append(k)
    return list(dict.fromkeys(keys))


def current_records(research_id: str, *, valid_only: bool = True) -> dict[str, dict]:
    """key -> native record, current ones only (see current_record_keys). Every consumer of
    native records (match, normalise, review) reads through this."""
    out = {}
    for k in current_record_keys(research_id):
        if not store.exists(k):
            continue
        doc = store.read_json(k)
        if not isinstance(doc, dict) or "source_url" not in doc or "name" not in doc:
            continue
        if valid_only:
            try:
                validate("native-record", doc)
            except SchemaError:
                continue
        out[k] = doc
    return out


@action("extract.get", stage=STAGE, summary="Native records of a research (latest extraction of each page), optionally for one source or capture",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}, "source": {"type": "string"},
                               "capture_id": {"type": "string"}}})
def get(actor, research_id, source=None, capture_id=None):
    pages = [store.read_json(k) for k in current_summaries(research_id, source, capture_id)]
    records = [{"key": k, "record": store.read_json(k)}
               for k in current_record_keys(research_id, source, capture_id) if store.exists(k)]
    return {"research_id": research_id, "pages": pages, "records": records}

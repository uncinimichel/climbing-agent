"""Stage 5, Extract: one captured page -> native records, one per route, as written.

Actions: extract.run, extract.get, extract.label_pictures.

The seven topic agents (research/stages/topics.py) each read the page for one kind of
fact and code joins their answers by route name into one draft per route; this module
checks every quote against the page's cleaned text (whitespace-normalised) and builds
native records from what survives. A field whose quote is not found is dropped and
counted in `repairs`. Descent rule: if any descent fact fails its check, the whole
descent section of that record is rejected (null) and reported.

Keys (under research/<id>/):
    extract/<source>/<capture_id>/<run>/<route-slug>.json   native records
    extract/<source>/<capture_id>/<run>/_summary.json       what happened (marks the capture done)
    extract/_names_only.jsonl                                names only listed on a page (for the roster)
    extract/_leftovers.jsonl                                 facts no field holds (leftovers check)
    extract/_picture_labels.json                             the picture agent's newest label of each picture

The model call is the module attribute CALL (None = the `claude` command); tests replace it.
"""
from __future__ import annotations

import json
import re
import threading
import unicodedata

from research import conditions as cond
from research import grades, height_labels
from research.core import agents, gate, ids, lineage, models, progress, store
from research.core.actions import action
from research.core.schemas import SchemaError, errors, validate, validate_parsed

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
PROTECTION_PARTS = ("style", "fixed_gear", "belays", "own_gear")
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


_UNIT_FORMS = {"m": r"m(?:ts?|[eéè]t\w*)?(?![^\W\d_])", "f": r"f(?:t|eet|oot)(?![^\W\d_])"}


def unit_beside(value, unit: str, quote: str) -> bool:
    """The page prints the unit with this number: "40 m", "40-metre", "2x60m", "30, 20 and 50 m".
    The letter "m" somewhere else in the quote ("due mezze corde da 50") is not a unit."""
    n = f"{float(value):g}".replace(".", "[.,]")
    more = r"(?:\s*(?:[x*/,&+y-]|and|or|und|oder|et|ou|e|o|to|a|bis|o de|e da)?\s*\d+(?:[.,]\d+)?[\s-]{0,2})*"
    return bool(unit) and re.search(rf"(?<![\d.,]){n}(?:[.,]0+)?(?![\d])[\s-]{{0,2}}{more}{_UNIT_FORMS.get(loose(unit)[:1], re.escape(loose(unit)))}",
                                    ws(quote), re.I) is not None


def derived_pitch_count(pitches) -> int | None:
    """A route's pitch count worked out from its listed pitches, or None.

    n only when the listed pitch numbers are exactly 1..n (no gap, no duplicate): a
    partial list ("pitch 4 crux", or 1, 2, 5) is not a count. Pure; never used for
    anything in the descent section (descent is never derived). Shared by the routes
    scorer and normalise; no agent ever derives a count."""
    nums = [p.get("number") if isinstance(p, dict) else None for p in pitches or []]
    if not nums or not all(type(n) is int for n in nums):
        return None
    return len(nums) if sorted(nums) == list(range(1, len(nums) + 1)) else None


# Words that say a number is approximate, as they stand right before it on a page
# (Michel, 2026-12-06: "circa, so it says 7 but it is not sure, so we should keep the circa").
APPROX_WORDS = [r"circa", r"ca\.?", r"c\.", r"about", r"approx\.?", r"approximately", r"roughly", r"around", r"some",
                r"env\.?", r"environ", r"etwa", r"ungef[aä]hr", r"rund", r"unos", r"unas", r"aprox\.?", r"aproximadamente",
                r"casi", r"quasi", r"all'incirca", r"più o meno", r"mas o menos", r"más o menos", r"~", r"≈", r"±"]
_APPROX = re.compile(r"(?<![\w])(?:" + "|".join(APPROX_WORDS) + r")\s{0,2}$", re.I)
APPROX_REACH = 24     # characters of the page looked at before the quote, when the quote starts with the number


def approximate(value, quote: str, text: str = "") -> bool:
    """True when one of APPROX_WORDS stands right before `value` where the page prints it:
    inside the quote, or just before the quote on the page. Pure; nothing is inferred from
    the number itself (a round number is not "approximate")."""
    q = ws(quote or "")
    try:
        num = float(value)
    except (TypeError, ValueError):
        return False
    pos = ws(text).find(q) if text and q else -1
    lead = ws(text)[max(0, pos - APPROX_REACH):pos] if pos > 0 else ""
    for m in re.finditer(r"\d+(?:[.,]\d+)?", q):
        if abs(_f(m.group(0)) - num) < 1e-9 and _APPROX.search((lead + q[:m.start()]) if m.start() < APPROX_REACH else q[:m.start()]):
            return True
    return False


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
_DECIMAL = re.compile(r"(?<![\d.])(\d{1,3}[.,]\d+)(?![\d])")
_BEFORE_SEPARATOR = re.compile(r"\d\.\d+$")     # "68.162493" before the comma of "68.162493,16.590668"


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
        if quote[m.start() - 1:m.start()] == ",":
            # A number right after a comma is read only when the comma separates two
            # numbers written with a point, as a map link writes them ("68.162493,16.590668").
            # Any other comma may be a decimal or thousands comma, and nothing is read.
            if "." not in m.group(1) or not _BEFORE_SEPARATOR.search(quote[:m.start() - 1]):
                continue
        out.append((_f(m.group(1)), _step(m.group(1)), m.group(1)))
    return out


# Which of a point's two numbers is the latitude (decided by Michel, 2026-12-08: "we always
# capture the original and code normalises after"). The page's pair is kept as written, in
# the page's order; code then stores the point longitude first (the GeoJSON order the maps
# and the matcher read), told apart ONLY from the page: a letter beside a number (N, S, E,
# W, O), a word in front of it (lat, lon), a map link whose form is known to put the
# latitude first, or a number above 90, which can only be a longitude. Otherwise the order
# is "not_known": the numbers stay in the page's order and the point is not drawn until a
# person places it. Nothing is guessed from where the crag ought to be.
_LAT_FIRST_LINK = re.compile(r"(?:maps/place/|maps/search/|[?&](?:loc|q|ll|sll|query|center|daddr|saddr|destination|mlat)=|/@|geo:"
                             r"|#map=\d+(?:\.\d+)?/)\s*-?$", re.I)
_LAT_WORD = re.compile(r"(?<![a-z])(?:lat|latitude|latitud|latitudine|breite)\W{0,3}-?$", re.I)
_LON_WORD = re.compile(r"(?<![a-z])(?:lon|lng|long|longitude|longitud|longitudine|lange|länge)\W{0,3}-?$", re.I)


def point_order(geo: dict, written: list[str], quote: str) -> dict:
    """{"geometry": the point longitude first, "coordinates_as_written": [first, second] as
    the page prints them, "order": "lon_lat" | "not_known", "order_from": how it was told}
    for a Point of two numbers; {} for anything else."""
    c = (geo or {}).get("coordinates") or []
    if (geo or {}).get("type") != "Point" or len(c) != 2 or len(written) != 2 or not all(isinstance(x, (int, float)) for x in c):
        return {}
    at = [quote.find(w) for w in written]
    if at[0] < 0 or at[1] < 0 or at[0] == at[1]:
        return {"geometry": geo, "coordinates_as_written": list(written), "order": "not_known"}
    pair = sorted(zip(at, written, c))                      # the page's order
    is_lat, how = [None, None], None

    def say(i, lat, by):
        nonlocal how
        if is_lat[i] is None:
            is_lat[i], how = lat, how or by
    for i, (pos, w, v) in enumerate(pair):
        after, before = quote[pos + len(w):pos + len(w) + 3], quote[max(0, pos - 14):pos]
        m = re.match(r"\s?([NSEWO])(?![A-Za-z])", after) or re.search(r"(?<![A-Za-z])([NSEWO])\s?$", before)
        if m:
            say(i, m.group(1) in "NS", "the letter beside the number")
        elif _LAT_WORD.search(before):
            say(i, True, "the word in front of the number")
        elif _LON_WORD.search(before):
            say(i, False, "the word in front of the number")
        elif abs(v) > 90:
            say(i, False, "a number above 90 can only be a longitude")
    if is_lat == [None, None] and _LAT_FIRST_LINK.search(quote[:pair[0][0]]) and re.fullmatch(r"\s*[,/]\s*-?", quote[pair[0][0] + len(pair[0][1]):pair[1][0]]):
        is_lat, how = [True, False], "the form of the map link"
    if is_lat[0] is None and is_lat[1] is not None:
        is_lat[0] = not is_lat[1]
    if is_lat[1] is None and is_lat[0] is not None:
        is_lat[1] = not is_lat[0]
    as_written = [("-" if quote[pos - 1:pos] in ("-", "−") and pos else "") + w for pos, w, _ in pair]
    lat = [v for (_, _, v), l in zip(pair, is_lat) if l is True]
    lon = [v for (_, _, v), l in zip(pair, is_lat) if l is False]
    if len(lat) != 1 or len(lon) != 1 or abs(lat[0]) > 90:
        return {"geometry": {"type": "Point", "coordinates": [pair[0][2], pair[1][2]]},
                "coordinates_as_written": as_written, "order": "not_known"}
    return {"geometry": {"type": "Point", "coordinates": [lon[0], lat[0]]},
            "coordinates_as_written": as_written, "order": "lon_lat", "order_from": how}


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


# --- a way down keeps its condition ---------------------------------------------------
# "If you are in a hurry extend L5 10m and belay on the chains of Jean Aubert, descend in 4
# raps from there": a reader may copy only the last words, and "from there" then points at
# nothing, or a shortcut reads like the normal way. Code puts the page's own words back
# (2026-12-31). Nothing is judged: a way whose sentence holds no such word is left alone.
# Matched on lower-case words with their accents: "de là" (from there) is not "de la" (of the).
# "si" and "se" are a condition only where a clause begins ("si scende a piedi" has none).
CONDITION_WORDS = re.compile(r"\b(?:if|unless|in case|otherwise|wenn|falls|sofern|s'ils?|au cas où|en cas|qualora|in caso|en caso|če)\b"
                             r"|(?:^|[,;:(]\s*)(?:si|se)\b")
BACK_WORDS = re.compile(r"\b(?:from (?:there|here)|von (?:dort|da|hier)|de là|d'ici|da (?:lì|li|qui)|di lì"
                        r"|desde (?:allí|alli|ahí|ahi|aquí|aqui)|des d'allí|od tam)\b")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[^\W\d_a-z]|\d)|\n")


def sentence_of(words: str, text: str) -> tuple[str, str, str] | None:
    """(before, words, after): the one sentence of the page that holds `words`; None when they
    run over more than one sentence, or stand in two different ones."""
    w = ws(words)
    hits = {x for x in (ws(re.sub(r"^\s*[-*•]\s+", "", x)) for x in _SENTENCE_END.split(text or "")) if w and w in x}
    if len(hits) != 1:
        return None
    sentence = hits.pop()
    i = sentence.index(w)
    return sentence[:i], w, sentence[i + len(w):]


def whole_way(words: str, text: str, others=()) -> str:
    """The words of one way down with the condition or the starting point the page gives in the
    same sentence. `others`: the words of the other ways down, never drawn into this one."""
    low = lambda part: ws(part).lower().replace("\u2019", "'")   # noqa: E731
    parts = sentence_of(words, text)
    if parts is None:
        return words
    before, w, after = parts
    others = [ws(o) for o in others if o and ws(o) != w]
    free = lambda part: not any(o in part or part.strip() in o for o in others)   # noqa: E731
    if ws(before) and free(before) and (CONDITION_WORDS.search(low(before)) or BACK_WORDS.search(low(w))):
        w = before + w
    if ws(after) and free(after) and CONDITION_WORDS.search(low(after)):
        w = w + after
    return ws(w)


# The obligatory grade under Camptocamp's own label, in its five languages. The label says what
# the grade is, so a reader that left the part empty ("5b+", the same as the free grade) is put right.
OBLIGATORY_LABEL = re.compile(r"(?:Rock climbing required rating|Cotation obligatoire|Schwierigkeitsgrad \(obligatorisch\)"
                              r"|Cotación libre obligatoria|Difficoltà obbligatoria)\s*:\s*(\S+)")


class Checker:
    """Builds native fields from the agent's draft, keeping only what the text supports."""

    def __init__(self, text: str, capture: str, picture_keys=(), captions=None):
        self.text = ws(text)
        self.page = text or ""        # with its line breaks: where a sentence ends
        self.kept_apart: list[str] = []     # notes that are not a failed descent fact
        self.height_lines = height_labels.lines(text)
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
        label = OBLIGATORY_LABEL.search(ws(original))
        if label and not parts["obligatory"] and ok(label.group(1), "obligatory"):
            parts["obligatory"] = label.group(1)
        parts["other"] = [v for v in given.get("other") or [] if ok(v, "other")]
        # every grade the passage prints must be listed: what no part holds is recorded
        parts["unassigned"] = grades.unassigned(original, parts)
        if parts["unassigned"]:
            self.notes.append(f"{what}: grades printed but not listed in any part: {parts['unassigned']}")
        value, system, quote = f["value"], f.get("system"), f["quote"]
        # The main grade is the free one when the passage prints one. An answer that gives the overall
        # alpine grade there is put right from its own parts; with several free grades none is picked.
        if parts["alpine"] and loose(value) == loose(parts["alpine"]) and parts["free"]:
            if len(parts["free"]) == 1:
                value, system = parts["free"][0]["value"], parts["free"][0]["system"]
                quote = quote if grade_token_in(value, quote) else original
                self.notes.append(f"{what}: main grade is the free grade {value!r}, not the overall grade {f['value']!r}")
            else:
                self.notes.append(f"{what}: main grade left as the overall grade {value!r}: several free grades printed")
        return self.field({"value": value, "system": system, "original": ws(original),
                           "parts": parts}, ws(original), quote)

    def length_and_heights(self, length, heights, what):
        """The route's length and its heights. A length whose number the page prints only on a
        labelled height line ("Elevation gain: 400 m") is not a length: it goes to the height
        that label names, unless the reader already gave that height."""
        got = self.quantity(length, f"{what} length")
        out = {k: self.quantity(v, f"{what} {k}") for k, v in (heights or {}).items()
               if k in HEIGHT_KEYS and v is not None}
        if got is None:
            return got, out
        amount, unit, quote = float(length["value"]), loose(length["unit"]), ws(length["quote"])
        same = [h for h in self.height_lines if h["value"] == amount and h["unit"] == unit]
        named = [h for h in same if ws(h["line"]) in quote or quote in ws(h["line"])]
        if not named:
            return got, out
        rest = quote        # a quote that also prints the number elsewhere may still be a length
        for h in same:
            rest = rest.replace(ws(h["line"]), " ")
        if ws(rest) == quote:       # a bare "400 m": a height only if the page prints it nowhere else
            rest = self.text
            for h in same:
                rest = rest.replace(ws(h["line"]), " ")
        if number_in(amount, rest):
            return got, out
        kinds = {h["height"] for h in named}
        key = next(iter(kinds)) if len(kinds) == 1 else None
        self.fail(f"{what} length", f"{named[0]['line']!r} is a height, not a length"
                                    + ("" if key else "; which height is not clear"))
        if key and out.get(key) is None:
            line = named[0]["line"]
            out[key] = self.about(self.field(dict(got["value"]), ws(line), line), length["value"], line)
        return None, out

    def quantity(self, f, what):
        if f is None or not self.found(f["quote"], what):
            return None
        if not number_in(f["value"], f["quote"]) or loose(f["unit"]) not in loose(f["quote"]):
            self.fail(what, f"{f['value']} {f['unit']} not in its quote")
            return None
        return self.about(self.field({"value": f["value"], "unit": f["unit"]}, ws(f["quote"]), f["quote"]), f["value"], f["quote"])

    def descent_length(self, f, what):
        """A rope or abseil length of a descent. A number the page prints without any unit
        ("rápel de 2*60 obligado") is not given one: it stays in the page's words and is left
        out of the numbers, and the rest of the descent stands (2026-12-31). A number that is
        not in its quote still rejects the descent."""
        if f is not None and ws(f["quote"]) in self.text and ws(f["quote"]) and number_in(f["value"], f["quote"]) \
                and not unit_beside(f["value"], f["unit"], f["quote"]):
            note = f"{what}: the page prints {f['value']} without a unit: left in the words, not kept as a length"
            self.notes.append(note)
            self.kept_apart.append(note)
            return None
        return self.quantity(f, what)

    def about(self, field: dict, number, quote: str) -> dict:
        """The field, marked approximate when the page says so right beside the number."""
        return {**field, "approximate": True} if approximate(number, quote, self.text) else field

    def count(self, f, what):
        if f is None or not self.found(f["quote"], what):
            return None
        if not count_in(f["value"], f["quote"]):
            self.fail(what, f"count {f['value']} not in its quote")
            return None
        return self.about(self.field(f["value"], ws(f["quote"]), f["quote"]), f["value"], f["quote"])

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
            extra = {}
            ev = {"capture": self.capture, "quote": ws(f["quote"])}
            if geo:
                flat = re.findall(r"-?\d+(?:\.\d+)?", str(geo["coordinates"]))
                written = [coordinate_in(float(x), f["quote"]) for x in flat]
                if not flat or not all(written):
                    self.fail(f"{what} {f.get('kind', 'feature')}", "coordinates not in their quote")
                    continue
                if any(w != x.lstrip("-") for w, x in zip(written, flat)):
                    ev["note"] = "coordinates as written: " + ", ".join(sorted(set(written), key=f["quote"].find))
                extra = point_order(geo, written, f["quote"])
            words = f"{f.get('label') or ''} {f['quote']}"
            if descent:  # no kind from the agent: abseil_anchor, else descent_path, only from the words
                kind = feature_kind("abseil_anchor", words)
                kind = kind if kind != "other" else feature_kind("descent_path", words)
            else:
                kind = feature_kind(f["kind"], words)
            out.append({"kind": kind, "label": f.get("label"), "geometry": extra.pop("geometry", geo) if geo else geo,
                        "evidence": [ev], **(extra if geo else {})})
        return out

    def section(self, s, what):
        if s is None:
            return None
        out = {"text": self.verbatim(s.get("text"), f"{what} text"),
               "time": self.named(s.get("time"), f"{what} time"),
               "steps": self.steps(s.get("steps"), what),
               "pictures": self.pictures(s.get("pictures"), what),
               "map_features": self.features(s.get("map_features"), what)}
        ways = self.ways_in(s.get("ways"), what)
        if ways:
            out["ways"] = ways
            if len(ways) > 1:      # several approaches: no single time is chosen for the section (decided 2026-12-08)
                out["time"] = None
        hard = self.as_words(s.get("difficulty"), f"{what} difficulty") if s.get("difficulty") else None
        if hard:                   # how hard the page says it is, in its words (2026-12-12)
            out["difficulty"] = hard
        empty = not (out["text"] or out["time"] or out["steps"] or out["pictures"] or out["map_features"] or ways or hard)
        return None if empty else out

    def ways_in(self, items, what) -> list[dict]:
        """Every approach the page gives, each in its own words; where it starts from and its
        time stand only when they are the page's words in their own quote."""
        out = []
        for i, x in enumerate(items or [], 1):
            # a way in is often a whole paragraph: it stands when it is on the page word for word,
            # even when the quote given with it is a shorter piece of it
            if x.get("value") and ws(x["value"]) in self.text and (not x.get("quote") or ws(x["quote"]) in self.text):
                f = self.field(x["value"], x["value"], x["value"])
            else:
                f = self.as_words(x, f"{what} way {i}")
            if not f:
                continue
            for k in ("from", "time"):
                got = self.as_words(x.get(k), f"{what} way {i} {k}") if x.get(k) else None
                if got:
                    f[k] = got
            out.append(f)
        return out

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
               "abseils": [], "rope_length": self.descent_length(d.get("rope_length"), f"{what} rope length"),
               "pictures": self.pictures(d.get("pictures"), what),
               "map_features": self.features(d.get("map_features"), what, descent=True)}
        for i, m in enumerate(d.get("methods") or [], 1):  # the source's words; a tag only from an explicit keyword
            f = self.as_words(m, f"{what} method")
            if f:
                whole = whole_way(m["value"], self.page, [x.get("value") for x in d["methods"] if x is not m])
                if whole != ws(m["value"]) and whole in self.text:
                    f = self.field(whole, whole, whole)
                out["methods"].append({**f, "tag": method_tag(m["value"]), **self.way_numbers(m, f"{what} way {i}")})
        ways = d.get("methods") or []
        if len(ways) == 1 and any(ways[0].get(k) for k in ("abseil_count", "rope_length", "abseils")) \
                and (d.get("abseil_count") or d.get("rope_length") or d.get("abseils")):
            self.fail(what, "numbers are given both for the descent and for its one way down: one of the two is not the page's")
        if len(d.get("methods") or []) > 1 and (d.get("abseil_count") or d.get("rope_length") or d.get("abseils")):
            # two or more ways down and a number that belongs to none of them: nobody can say
            # which way it is for, so it is not kept as the descent's number
            self.fail(what, "the page gives more than one way down and a number is not tied to one of them")
        for st in d.get("stations") or []:
            f = self.as_words(st, f"{what} station")
            if f:
                out["stations"].append(f)
        out["abseils"] = self.abseil_list(d, what)
        if d.get("down_route"):       # the abseils go down a neighbouring route: which one, in the page's words
            if len(ways) > 1:
                self.fail(what, "the page gives more than one way down and the other route is not tied to one of them")
            out["down_route"] = self.as_words(d["down_route"], f"{what} other route")
        # a length the page ties to no abseil (a gear list): kept as just that, so it may
        # stand beside several ways down; it is never given a number and never counted
        loose_lengths = [self.descent_length(q, f"{what} abseil length {i}") for i, q in enumerate(d.get("abseil_lengths") or [], 1) if q]
        if loose_lengths:
            out["abseil_lengths"] = [x for x in loose_lengths if x]
        problems = [n for n in self.notes[before:] if n not in self.kept_apart]
        return (None, problems) if problems else (out, [])

    def abseil_list(self, d, what) -> list[dict]:
        """The abseils of a descent or of one way down, one by one. A repeated number, a
        quote that is not on the page or more abseils than the stated count is a failure."""
        seen, out = set(), []
        for a in d.get("abseils") or []:
            w = f"{what} abseil {a['number']}"
            if a["number"] in seen:
                self.fail(w, "abseil number repeated")
            seen.add(a["number"])
            if not self.found(a["quote"], w):
                continue
            out.append({"number": a["number"], "length": self.descent_length(a.get("length"), f"{w} length"),
                        "anchor": self.verbatim(a.get("anchor"), f"{w} anchor")})
        n = d.get("abseil_count")
        if n is not None and len(d.get("abseils") or []) > n["value"]:
            self.fail(what, f"{len(d['abseils'])} abseils listed but count says {n['value']}")
        return out

    def way_numbers(self, m, what) -> dict:
        """The numbers of one way down (decided 2026-12-08: every way keeps its own). Same
        checks as the descent's own numbers; a failure rejects the whole descent section."""
        out = {}
        mine = ws(m.get("quote"))
        for k, q in ([(k, (m.get(k) or {}).get("quote")) for k in ("abseil_count", "rope_length", "time", "down_route")]
                     + [(f"abseil {a.get('number')}", a.get("quote")) for a in m.get("abseils") or []]
                     + [(f"abseil {a.get('number')} length", (a.get("length") or {}).get("quote")) for a in m.get("abseils") or []]):
            # a number belongs to a way only when it is read from that way's own passage: a count
            # quoted from another sentence could be another way's
            if q and ws(q) not in mine and mine not in ws(q):
                self.fail(f"{what} {k}", "its quote is not inside this way's own quote, so it cannot be tied to this way")
        if m.get("abseil_count") is not None:
            out["abseil_count"] = self.count(m["abseil_count"], f"{what} abseil count")
        if m.get("rope_length") is not None:
            out["rope_length"] = self.descent_length(m["rope_length"], f"{what} rope length")
        if m.get("abseils"):
            out["abseils"] = self.abseil_list(m, what)
        if m.get("time") is not None:
            out["time"] = self.as_words(m["time"], f"{what} time")
        if m.get("down_route") is not None:
            out["down_route"] = self.as_words(m["down_route"], f"{what} other route")
        return {k: v for k, v in out.items() if v}

    def flags(self, items, what) -> list[dict]:
        """Yes or no flags the page states in words (Michel 2026-12-12). Each stands only
        when its words are in its quote and the quote holds a catalogue word for the flag
        (research/conditions.py). "No" stands only with a word of negation in the quote; a
        "yes" whose word is negated ("non-tidal") is dropped. Silence is never a flag."""
        out, seen = [], set()
        for i, x in enumerate(items or [], 1):
            w = f"{what} {x.get('flag')} {i}"
            if x.get("flag") not in cond.FLAGS or x.get("stated") not in ("yes", "no"):
                self.fail(w, "not a known flag with yes or no")
                continue
            f = self.as_words(x, w)
            if not f:
                continue
            tag = cond.flag_tag(x["flag"], x["quote"])
            if tag is None:
                self.fail(w, f"its quote holds no word the vocabulary gives for {x['flag']}: kept only as words elsewhere")
                continue
            if x["stated"] == "no" and not cond.says_not(x["quote"]):
                self.fail(w, "a stated no needs a word of negation in its quote")
                continue
            if x["stated"] == "yes" and cond.negated_word(tag["keyword"], x["quote"]):
                self.fail(w, f"stated yes, but its quote says not {tag['keyword']!r}")
                continue
            if (x["flag"], x["stated"], f["value"]) in seen:
                continue
            seen.add((x["flag"], x["stated"], f["value"]))
            out.append({**f, "flag": x["flag"], "stated": x["stated"], "tag": tag})
        return out

    def retreat(self, items, what) -> list[dict]:
        """Where the page says the route can be abandoned, in its own words. Kept apart
        from the descent (decided 2026-12-08): a way to retreat is not the way down."""
        return [f for f in (self.as_words(x, f"{what} {i}") for i, x in enumerate(items or [], 1)) if f]

    def route_abseils(self, items, what) -> list[dict]:
        """Abseils that are part of the climb or of reaching it. The pitch number and every
        number stand only when the quote holds them."""
        out = []
        for i, x in enumerate(items or [], 1):
            f = self.as_words(x, f"{what} {i}")
            if not f:
                continue
            if x.get("pitch") is not None:
                from research.stages import audit     # the pitch must be named outright in the quote ("L7", "pitch 7")
                if x["pitch"] in audit.numbers_named("pitches", x["quote"]):
                    f["pitch"] = x["pitch"]
                else:
                    self.fail(f"{what} {i} pitch", f"the quote does not name pitch {x['pitch']}; the abseil is kept without a pitch")
            length = self.quantity(x.get("length"), f"{what} {i} length") if x.get("length") else None
            if length:
                f["length"] = length
            if x.get("where") in ("approach", "climb"):
                f["where"] = x["where"]
            before = len(self.notes)
            numbers = self.way_numbers({k: x.get(k) for k in ("quote", "abseil_count", "rope_length", "abseils")}, f"{what} {i}")
            if len(self.notes) == before:      # one number that is not in the quote: the words are kept without any
                f.update(numbers)
            out.append(f)
        return out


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
    length, heights = ck.length_and_heights(route.get("length"), route.get("heights"), rn)
    rec = {"source": source, "source_url": url, "source_route_id": None, "capture": ck.capture,
           "language": language, "name": name, "link_up": link_up,
           "crag": ck.named(route.get("crag"), f"{rn} crag"),
           "sector": ck.named(route.get("sector"), f"{rn} sector"),
           "grade": ck.grade(route.get("grade"), f"{rn} grade"),
           "length": length, "heights": heights,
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
    for key, got in (("retreat", ck.retreat(route.get("retreat"), f"{rn} retreat")),
                     ("flags", ck.flags(route.get("flags"), f"{rn} flag")),
                     ("abseils_on_route", ck.route_abseils(route.get("abseils_on_route"), f"{rn} abseil on the route"))):
        if got:
            rec[key] = got
    needed = ropes_needed(rec)
    if needed:
        rec["ropes"] = needed
    found = warning_sentences(rec)
    if found:       # a known warning phrase in any text of the record reaches a person, whatever the agent returned
        c = rec["conditions"] or {part: [] for part in cond.PARTS}
        c["warnings"] = list(c.get("warnings") or []) + found
        rec["conditions"] = c
    for p in pitches:
        mark = crux_mark(p)
        if mark:
            p["crux"] = mark
    status = project_mark(rec)
    if status:      # the printed grade is a guess for an unclimbed line: kept apart, never the route's grade
        rec.update(status=status, proposed_grade=rec["grade"], grade=None)
    validate("native-record", rec)
    return rec, problems


def _texts(rec: dict):
    """Every text of a record that is the page's own words, with its evidence."""
    for k in ("description", "history", "gear", "access_text", "restriction_text"):
        if (rec.get(k) or {}).get("value"):
            yield rec[k]
    for p in rec.get("pitches") or []:
        if (p.get("description") or {}).get("value"):
            yield p["description"]
    for sec in ("approach", "parking", "descent"):
        t = (rec.get(sec) or {}).get("text")
        if (t or {}).get("value"):
            yield t
    for group in ("conditions", "protection"):
        for part, facts in (rec.get(group) or {}).items():
            if part != "warnings":
                yield from (f for f in facts or [] if f.get("value"))


def ropes_needed(rec: dict) -> list[dict]:
    """The sentences of the record that say how many ropes are needed or of what kind
    (research/ropes.py), each word for word with what code read in it. Looked for in the
    quote of the rope length, the descent text and steps, the gear and the protection
    statements. Code only reads the words: nothing is worked out from an abseil length
    (accepted by Michel, 2026-12-07)."""
    from research import ropes
    d = rec.get("descent") or {}
    places = [(e.get("quote"), e.get("capture")) for e in (d.get("rope_length") or {}).get("evidence") or []]
    places += [(e.get("quote"), e.get("capture")) for m in d.get("methods") or []      # a way down's own rope sentence
               for e in (m.get("rope_length") or {}).get("evidence") or []]
    texts = [d.get("text"), rec.get("gear")] + [st.get("text") for st in d.get("steps") or []]
    texts += [f for facts in (rec.get("protection") or {}).values() for f in facts or []]
    for f in texts:
        if (f or {}).get("value"):
            cap = (f.get("evidence") or [{}])[0].get("capture")
            places += [(s, cap) for s in re.split(r"(?<=[.!?;])\s+|\n+", str(f["value"]))]
    out, seen = [], []
    for sentence, cap in places:
        s = ws(sentence or "")
        r = ropes.read(s, rec.get("language")) if s else None
        if not r or any(s in x or x in s for x in seen):
            continue
        seen.append(s)
        out.append({"value": s, "as_written": s, "evidence": [{"capture": cap or rec.get("capture"), "quote": s}],
                    "count": r["count"], "kind": r["kind"], "length_m": r["length_m"],
                    "tag": {"value": ropes.shown(r), "by": "keyword", "keyword": r["keyword"]}})
    return out


def warning_sentences(rec: dict) -> list[dict]:
    """Sentences of the record's own texts that hold a known warning phrase
    (conditions.WARNINGS) and that no returned warning already holds: each as a warnings
    statement, word for word, with the capture it stands in. Code only finds them; whether
    a warning is justified is for a person (accepted by Michel, 2026-12-07)."""
    have = [ws(f.get("value")) for f in (rec.get("conditions") or {}).get("warnings") or []]
    out = []
    for f in _texts(rec):
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", str(f["value"])):
            s = ws(sentence)
            if not s or not cond.warnings_of(s):
                continue
            if any(s in h or h in s for h in have):
                continue
            have.append(s)
            cap = (f.get("evidence") or [{}])[0].get("capture") or rec.get("capture")
            out.append({"value": s, "as_written": s, "evidence": [{"capture": cap, "quote": s}],
                        "tags": cond.tags("warnings", s, rec.get("language"))})
    return out


# The crux: the hardest part of the whole route (accepted by Michel, 2026-12-07: "it says
# crux: it is important to take this on a route ... you can have only one crux for a route
# even when multi-pitch"). Marked by code from the page's own word, in the quote of the
# pitch's grade or in its description. Code never picks: when a page uses the word on two
# pitches both are marked and the safety check asks a person. Words are fold()ed (lower
# case, no accents).
CRUX_WORDS = ("crux", "paso clave", "passo chiave", "schlusselstelle", "pas cle",
              "largo clave", "tiro chiave", "longueur cle", "schlusselseillange", "schlussellange")
_CRUX = re.compile(r"(?<![a-z0-9])(" + "|".join(CRUX_WORDS) + r")(?![a-z0-9])")
# "not the crux", "easier than the crux", "the crux is on pitch 4": the word is there but
# this pitch is not said to be it
_NOT_CRUX = re.compile(r"(?:\b(?:not|no|non|nicht|kein\w*|pas|sin|senza|sans|before|after|below|above|until|than|avant|apres|"
                       r"prima|dopo|antes|despues|vor|nach)\b[a-z0-9 ]{0,24}$)")
_CRUX_ELSEWHERE = re.compile(r"^[a-z0-9 ]{0,20}\b(?:pitch|pitches|p|l|sl|largo|tiro|longueur|seillange)\s?\d")


def crux_mark(pitch: dict) -> dict | None:
    """The crux field of a pitch whose page calls it the crux, else None."""
    places = [(e.get("quote") or "", (pitch.get("grade") or {}).get("evidence")) for e in (pitch.get("grade") or {}).get("evidence") or []]
    d = pitch.get("description") or {}
    if d.get("value"):
        places.append((str(d["value"]), d.get("evidence")))
    for text, evidence in places:
        f = fold(text)
        for m in _CRUX.finditer(f):
            if _NOT_CRUX.search(f[:m.start()]) or _CRUX_ELSEWHERE.search(f[m.end():].lstrip(" -").removeprefix("is ").removeprefix("on ").removeprefix("of ")):
                continue
            return {"value": "crux", "as_written": _as_written(text, m.group(1)), "evidence": evidence}
    return None


def _as_written(text: str, folded_words: str) -> str:
    """The words of text that fold() to folded_words, as the page writes them."""
    toks = list(re.finditer(r"\S+", text))
    want = folded_words.split()
    for i in range(len(toks) - len(want) + 1):
        if [fold(t.group(0)) for t in toks[i:i + len(want)]] == want:
            return text[toks[i].start():toks[i + len(want) - 1].end()].strip("()[]{}.,;:!?\"'«»“”‘’")
    return folded_words


# A route nobody has climbed yet (accepted by Michel, 2026-12-07: "Proyecto is project ...
# someone has created this route but no one has climbed it yet"; and it is a safety
# matter: nobody should set off on a line that has no grade because it was never climbed).
PROJECT_WORDS = ("proyecto", "project", "projet", "progetto", "projekt", "proj.", "projecte")
_PROJECT = re.compile(r"(?<![\w])(" + "|".join(re.escape(w) for w in PROJECT_WORDS) + r")(?![\w])", re.I)
_PROJECT_NAME = re.compile(r"^\W*(" + "|".join(re.escape(w) for w in PROJECT_WORDS) + r")\W*\d{0,3}\W*$", re.I)


def project_mark(rec: dict) -> dict | None:
    """The status field of a record whose page calls the route a project, else None.
    Marked only when the page is plain about it: the route's name IS the word ("Proyecto",
    "Project 2"), or the word stands in the quote of its grade, or in the quote of its
    name outside the name itself. A route merely named "Project X" is not marked."""
    name = rec.get("name") or {}
    nv = str(name.get("value") or "")
    places = []
    if _PROJECT_NAME.match(nv):
        places.append((nv, name))
    g = rec.get("grade") or {}
    for f in (g, name):
        for e in f.get("evidence") or []:
            q = e.get("quote") or ""
            rest = q.replace(nv, " ") if nv else q      # the name itself never counts: "Project X" is a name
            m = _PROJECT.search(rest)
            if m:
                places.append((m.group(1), f))
    if not places:
        return None
    word, src = places[0]
    m = _PROJECT.search(word) or _PROJECT.search(nv)
    return {"value": "project", "as_written": m.group(1) if m else word, "evidence": src["evidence"]}


def check_leftovers(inp: dict, drafts: list[dict], *, call=None) -> tuple[list[dict], int]:
    """The leftovers check (the leftovers agent). Returns (verified leftovers, unverified count)."""
    out = agents.run_agent("leftovers", {"url": inp["url"], "text": inp["text"], "records": drafts}, call=call or CALL)
    text = ws(inp["text"])
    good = [x for x in out["leftovers"] if ws(x["quote"]) and ws(x["quote"]) in text]
    return good, len(out["leftovers"]) - len(good)


# Text on a page that talks to a model instead of to a climber. Tools are off and every
# answer is schema- and quote-checked, so such text cannot make an agent DO anything; this
# only makes the page visible to a person (summary "instruction_like").
INSTRUCTION_LIKE = [r"ignore (?:all |any |the )?(?:previous|prior|above|earlier) (?:instructions|rules|prompts?)",
                    r"disregard (?:all |any |the )?(?:previous|prior|above) (?:instructions|rules)",
                    r"you are (?:now )?(?:an? )?(?:ai|a\.i\.|language model|llm|assistant|chatbot)\b",
                    r"(?:system|developer) prompt", r"as an ai (?:language )?model",
                    r"(?:ai|llm) (?:agents?|assistants?|models?)[,:]? (?:please|must|should|do not)",
                    r"do not (?:tell|reveal|mention) (?:the|your) (?:user|instructions)"]


def instruction_like(text: str) -> list[str]:
    """The phrases of a page's text that address a model (each at most once, as written)."""
    out = []
    for pat in INSTRUCTION_LIKE:
        m = re.search(pat, text or "", re.I)
        if m:
            out.append(ws(text[max(0, m.start() - 40):m.end() + 40]))
    return out


def label_picture(path: str, *, alt=None, caption=None, call=None) -> dict:
    """The picture agent on one image file (it reads the file with the Read tool)."""
    return agents.run_agent("picture", {"image_path": str(path), "alt": alt, "caption": caption}, call=call or CALL)


# --- picture labels: one per captured picture, kept apart from any page's extraction -----
# A page's extraction summary also lists the labels made with it, but a re-extraction
# without label_pictures writes a summary with none: the latest run is current, so those
# labels were lost from view (found 2026-12-12). This file keeps every label by picture.

LABELS_FILE = "extract/_picture_labels.json"
READABLE = {"image/jpeg", "image/png", "image/gif", "image/webp"}   # what the agent's Read tool opens
READABLE_EXT = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}
_LABELS_LOCK = threading.Lock()


def labels_key(research_id: str) -> str:
    return f"{ids.research_prefix(research_id)}/{LABELS_FILE}"


def picture_labels(research_id: str) -> dict:
    """{picture raw key: {"label", "page", "agent_version", "model", "gate", "run", "at"}}:
    the newest label of every picture, whichever run made it."""
    k = labels_key(research_id)
    if not store.exists(k):
        return {}
    doc = store.read_json(k)
    labels = doc.get("labels") if isinstance(doc, dict) else None
    return labels if isinstance(labels, dict) else {}


def save_label(research_id: str, picture: str, label: dict, *, page, version, model, g, run, actor) -> None:
    """Store one picture's label at once (read, change, write under a lock): a run that
    stops halfway keeps every label it made."""
    with _LABELS_LOCK:
        labels = picture_labels(research_id)
        labels[picture] = {"label": label, "page": page, "agent_version": version, "model": model,
                           "gate": g, "run": run, "at": lineage.now()}
        ungated_any = any(v.get("gate") == gate.UNGATED for v in labels.values())
        lineage.write_json(labels_key(research_id), {"research_id": research_id, "labels": labels},
                           research_id=research_id, run=run, stage=STAGE, actor=actor,
                           gate=gate.UNGATED if ungated_any else None)


def _readable(e: dict) -> bool:
    ct = (e.get("content_type") or "").split(";")[0].strip().lower()
    return ct in READABLE or (not ct and READABLE_EXT.get(e["raw_key"].rsplit(".", 1)[-1].lower()) is not None)


def captured_pictures(entries: dict) -> list[dict]:
    """Every picture capture of a research that has its file: those found on a page and
    pictures captured on their own."""
    return sorted((e for e in entries.values() if _is_image(e) and e.get("status") == "ok" and e.get("raw_key")),
                  key=lambda e: e["raw_key"])


def pictures_to_label(research_id: str, entries: dict) -> tuple[list[dict], set, list[str], list[dict]]:
    """(every captured picture, those labelled by the agent as it is now, those it cannot
    open, those still to label)."""
    from research.core import evalkit
    version, done = evalkit.reader_version("picture"), picture_labels(research_id)
    pics = captured_pictures(entries)
    current = {e["raw_key"] for e in pics if (done.get(e["raw_key"]) or {}).get("agent_version") == version}
    return (pics, current, [e["raw_key"] for e in pics if not _readable(e)],
            [e for e in pics if _readable(e) and e["raw_key"] not in current])


@action("extract.label_pictures", stage=STAGE,
        summary="Run the picture agent on every captured picture of a research with no label from the agent as it is now "
                "(kind, legibility, visible text, credit printed on it). Each label is saved as it is made, so a run "
                "stopped by the usage limit is resumed by calling again",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"},
                               "limit": {"type": "integer", "minimum": 1, "description": "label at most this many pictures now"},
                               "ungated": {"type": "boolean", "description": "run although the picture agent has not passed its test-split eval; every label is stamped gate=ungated"}}})
def label_pictures(actor, research_id, limit=None, ungated=False):
    try:
        return _label_pictures(actor, research_id, limit, ungated)
    finally:
        progress.clear(research_id, STAGE)     # what it was doing is shown only while it runs


def _label_pictures(actor, research_id, limit, ungated):
    from research.core import evalkit
    g = gate.check("picture", ungated)
    version = evalkit.reader_version("picture")
    model = models.label(agents.load("picture")["config"]["model"])
    entries = manifest(research_id)
    pics, current, unreadable, todo = pictures_to_label(research_id, entries)
    batch = todo[:limit] if limit else todo
    result = {"research_id": research_id, "run": None, "gate": g, "pictures": len(pics),
              "already_labelled": len(current), "labelled": 0, "failed": [], "not_readable": unreadable,
              "remaining": len(todo), "stopped": None}
    if batch:
        run_id = lineage.start_run(research_id, STAGE, actor, {"label_pictures": len(batch), "gate": g})
        result["run"] = run_id
        for i, e in enumerate(batch):
            parent = entries.get(e.get("parent")) or {}
            progress.say(research_id, STAGE, "Labelling pictures", done=i, total=len(batch), detail=e["raw_key"].rsplit("/", 1)[-1])
            try:
                out = label_picture(store.root() / e["raw_key"], alt=e.get("alt"), caption=e.get("caption"))
            except agents.UsageLimitError as err:   # not the picture's fault: stop, the rest stay to do
                result["stopped"] = f"usage limit: {str(err)[:200]}"
                break
            except (agents.AgentError, SchemaError) as err:
                result["failed"].append({"picture": e["raw_key"], "error": str(err)[:200]})
                continue
            save_label(research_id, e["raw_key"], out, page=parent.get("raw_key"), version=version, model=model,
                       g=g, run=run_id, actor=actor)
            result["labelled"] += 1
            result["remaining"] -= 1
    now = picture_labels(research_id)
    kinds: dict = {}
    for v in now.values():
        k = (v.get("label") or {}).get("kind")
        kinds[k] = kinds.get(k, 0) + 1
    result["kinds"] = kinds
    result["printed_credit"] = sum(1 for v in now.values() if (v.get("label") or {}).get("printed_credit"))
    return result


# --- evals -------------------------------------------------------------------------

def evaluate(agent: str = "picture", split: str = "test", *, call=None, model=None) -> dict:
    """Run the eval gate of the picture agent with its folder's scorer.py. (The topic
    agents that read the routes are evaluated by research.stages.topics.evaluate.)"""
    import importlib.util

    from research.core import evalkit
    if agent != "picture":
        raise LookupError(f"extract.evaluate runs the picture agent only; for a topic agent use topics.evaluate ({agent!r})")
    a = agents.load(agent)
    spec = importlib.util.spec_from_file_location(f"{agent}_scorer", a["dir"] / "scorer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return evalkit.run_eval(agent, mod.score, split=split, model=model, call=call or CALL)


# --- stage ---------------------------------------------------------------------------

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
                               "topics": {"type": "array", "items": {"enum": ["description", "grades", "sizes", "descent", "approach", "protection", "conditions"]},
                                          "description": "keep just these topics (default: all seven, joined by route name)"},
                               "label_pictures": {"type": "boolean"},
                               "ungated": {"type": "boolean", "description": "run although a topic agent (or the picture agent) has not passed its test-split eval; every record is stamped gate=ungated"}}})
def run(actor, research_id, captures=None, limit=None, leftovers=True, label_pictures=False, ungated=False, topics=None):
    try:
        return _run(actor, research_id, captures, limit, leftovers, label_pictures, ungated, topics)
    finally:
        progress.clear(research_id, STAGE)     # what it was doing is shown only while it runs


def _run(actor, research_id, captures, limit, leftovers, label_pictures, ungated, topics):
    from research.stages import topics as topic_agents
    readers = list(topics or topic_agents.TOPICS)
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
    who = f"read by the {', '.join(readers)} reader{'s' if len(readers) > 1 else ''}"
    for i, e in enumerate(todo):
        step = f"Reading page {i + 1} of {len(todo)}"
        progress.say(research_id, STAGE, step, done=i, total=len(todo), detail=f"{e['source']}: {who}")
        try:
            inp = page_input(research_id, e, entries)
            got = topic_agents.process(inp, source=e["source"], call=CALL, topics=tuple(readers))
        except agents.UsageLimitError as err:
            # not a fault of the page: stop here, the page stays waiting (found 2026-12-11:
            # the run went on and marked every remaining page as failed)
            result["stopped"] = f"usage limit: {str(err)[:200]}"
            break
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
            progress.say(research_id, STAGE, f"Checking what the readers left out (page {i + 1} of {len(todo)})",
                         done=i, total=len(todo), detail=e["source"])
            try:
                left, unverified = check_leftovers(inp, got["drafts"])
            except (agents.AgentError, SchemaError) as err:
                left = []
                result["failed"].append({"capture_id": e["capture_id"], "error": f"leftovers: {str(err)[:200]}"})
                if isinstance(err, agents.UsageLimitError):     # this page's records are kept; no further page is started
                    result["stopped"] = f"usage limit: {str(err)[:200]}"
            for x in left:
                store.append_jsonl(f"{p}/extract/_leftovers.jsonl",
                                   {**x, "quote": ws(x["quote"]), "capture": e["raw_key"], "source": e["source"],
                                    "url": e["url"], "run": run_id, **({"gate": g} if g else {})})
            left_n = len(left)
        labels = {}
        if label_pictures:
            from research.core import evalkit
            version, model = evalkit.reader_version("picture"), models.label(agents.load("picture")["config"]["model"])
            progress.say(research_id, STAGE, f"Labelling the pictures of page {i + 1} of {len(todo)}",
                         done=i, total=len(todo), detail=f"{e['source']}: {len(inp['pictures'])} pictures")
            for pic in inp["pictures"]:
                try:
                    labels[pic["picture"]] = label_picture(store.root() / pic["picture"], alt=pic.get("alt"),
                                                           caption=pic.get("caption"))
                except (agents.AgentError, SchemaError) as err:
                    labels[pic["picture"]] = {"error": str(err)[:200]}
                    continue
                save_label(research_id, pic["picture"], labels[pic["picture"]], page=e["raw_key"],
                           version=version, model=model, g=g, run=run_id, actor=actor)
        lineage.write_json(f"{folder}/_summary.json",
                           {"capture_id": e["capture_id"], "capture": e["raw_key"], "source": e["source"],
                            "url": e["url"], "language": got["language"], "records": keys,
                            "names_only": len(got["names_only"]), "repairs": got["repairs"], "notes": got["notes"],
                            "descent_rejected": got["descent_rejected"], "leftovers": left_n,
                            "leftovers_unverified": unverified, "picture_labels": labels,
                            "topics": got.get("topics"), "instruction_like": instruction_like(inp["text"])},
                           derived_from=[e["raw_key"]], **meta)
        result["pages"] += 1
        result["records"] += keys
        result["names_only"] += len(got["names_only"])
        result["repairs"] += got["repairs"]
        result["descent_rejected"] += [{"capture_id": e["capture_id"], **d} for d in got["descent_rejected"]]
        result["leftovers"] += left_n
        if result.get("stopped"):
            break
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
                validate_parsed("native-record", doc)   # just read from JSON: a passed check is remembered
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

"""What an English reading aid must keep of a source text: grades, numbers, lengths, compass
directions. One definition, used twice: by the app (stages/normalise.py throws away the English of
a descent text whose counts, lengths or directions differ from the original) and by the
translation agent's scorer (which judges the agent itself, before the app has thrown anything away).
"""
from __future__ import annotations

import re
from collections import Counter

from research import numwords

# -- grades ---------------------------------------------------------------------------
_GRADE = re.compile(
    r"(?<![\w.])5\.\d{1,2}[a-d]?(?![\w])"                                   # YDS
    r"|(?<![\w])[1-9][abc](?:\+|-)?(?:/[abc]?\+?)?(?![\w])"                    # French / British tech
    r"|(?<![\w])[AC][0-5]\+?(?![\w])"                                       # aid
    r"|(?<![\w])(?:XII|XI|IX|VIII|VII|VI|IV|V|III|II)(?:[+-]|(?![\w]))"    # UIAA (I needs a sign)
    r"|(?<![\w])I[+-]"
    r"|(?<![\w])(?:ABO|ED[1-4]?|TD|AD|PD)[+-]?(?![\w])|(?<![\w])[DF][+-](?![\w])"   # alpine
    r"|(?<![\w])(?:E\d{1,2}|HVS|MVS|HVD|VS|HS|VD)(?![\w])")                  # British
_X_BETWEEN_NUMBERS = re.compile(r"(?<=\d)\s*X\s*(?=\d)")   # "2 X 50": a times sign, not grade X


def grades(text: str) -> Counter:
    t = _X_BETWEEN_NUMBERS.sub(" x ", text or "")
    return Counter(g for g in _GRADE.findall(t) if not re.fullmatch(r"X", g))


def _mask_grades(text: str) -> str:
    t = _X_BETWEEN_NUMBERS.sub(" x ", text or "")
    return _GRADE.sub(" ", t)


# -- numbers --------------------------------------------------------------------------
_NUM = re.compile(r"\d+(?:[.,]\d+)*")

# number words: one definition shared with the pipeline guard (research/numwords.py)
WORDS = numwords.WORDS
_canon = numwords.canon


def digit_tokens(text: str) -> Counter:
    return Counter(_NUM.findall(_mask_grades(text)))


def word_numbers(text: str, lang: str) -> Counter:
    return numwords.word_numbers(text, lang)


def values(text: str, lang: str) -> Counter:
    """Every number the text states, by value (digits and number words)."""
    return Counter(_canon(t) for t in digit_tokens(text).elements()) + word_numbers(text, lang)


# -- units ----------------------------------------------------------------------------
UNITS = [
    ("km", r"km|chilometri|kilometer|kilomètres?|kilómetros?|kilometres?|kilometers?"),
    ("mm", r"mm"), ("cm", r"cm"),
    ("min", r"min(?:uti|uten|utes?|utos?|s)?\.?|'|′"),
    ("h", r"h|hrs?|hours?|ore|ora|std\.?|stunden?|heures?|horas?"),
    ("ft", r"ft|feet|foot|piedi|fuß|fuss|pieds?|pies"),
    ("m", r"höhenmetern?|m|mt|mts|metri|metro|meter|metern|metres?|meters?|mètres?|metros?|hm"),
]
_UNIT_RX = re.compile(r"(\d+(?:[.,]\d+)*)\s*-?\s*(?:vertical\s+)?(" + "|".join(f"(?P<{k}>{v})" for k, v in UNITS) + r")(?![^\W\d_])",
                      re.I)


def with_units(text: str) -> Counter:
    out = Counter()
    for m in _UNIT_RX.finditer(_mask_grades(text)):
        unit = next(k for k, _ in UNITS if m.group(k) is not None)
        out[(_canon(m.group(1)), unit)] += 1
    return out


# -- compass --------------------------------------------------------------------------
_DIR_WORDS = {   # whole words per language; compounds are listed (nordest, Nordwand, south-east)
    "it": {"N": r"nord\w*", "S": r"sud|sudest|sudovest|meridional\w*", "E": r"est|orientale?|orientali",
           "W": r"ovest|occidental\w*"},
    "de": {"N": r"nord\w*|nördlich\w*", "S": r"süd\w*|südlich\w*", "E": r"ost|osten|ost\w*(?:wand|grat|seite|kante|pfeiler|flanke)\w*|östlich\w*|\w+ost",
           "W": r"west\w*|westlich\w*"},
    "fr": {"N": r"nord|nord-est|nord-ouest", "S": r"sud|sud-est|sud-ouest", "E": r"(?<=-)est|est(?=-)|orientale?",
           "W": r"ouest|occidentale?"},
    "es": {"N": r"norte|noreste|noroeste|nordeste", "S": r"sur|sureste|suroeste|sudeste|sudoeste",
           "E": r"este(?=\s*\))|noreste|sureste|nordeste|sudeste|oriental", "W": r"oeste|noroeste|suroeste|sudoeste|occidental"},
    "en": {"N": r"north\w*", "S": r"south\w*", "E": r"east\w*|(?:north|south)-?east\w*", "W": r"west\w*|(?:north|south)-?west\w*"},
}
_ABBR = re.compile(r"(?<![\w])(N|S|E|W|O|NE|NW|NO|SE|SW|SO|NNE|NNW|NNO|ENE|ESE|WNW|WSW|ONO|OSO|SSE|SSW|SSO)(?![\w'’])")
_FACING = (r"(cresta|spigolo|lato|crête|arête|arete|côté|grat|kante|seite|arista|pared|lado|face|versant|parete|wand|cara|vertiente|exp\.?|esposizione|orientation|orientamento|ausrichtung|"
           r"exposición|faces?|facing|aspect|vers|verso|nach|hacia|towards?|l'|l’|al|el|the|to|der|la|le|du|au|leads|heads|head|goes|go)\s*:?\s*$")


_SIDE_LETTER = re.compile(r"(?i:left|right|links|rechts|gauche|droite|sinistra|destra|izquierda|derecha)\s*\(\s*([NSEW])\s*\)")


def compass(text: str, lang: str) -> set[str]:
    """Canonical directions N/S/E/W a text names (compounds counted by their parts).
    Ambiguous words are left out: fr "est" (is) only in compounds, fr "sur" (on) never,
    es "este" (this) only in compounds; lone letters only after a facing word."""
    t = text or ""
    out = set()
    # a page of unknown language is read with every table, as numwords does for numbers
    tables = [_DIR_WORDS[lang]] if lang in _DIR_WORDS else list(_DIR_WORDS.values())
    for d, rx in (x for table in tables for x in table.items()):
        if re.search(rf"(?<![^\W\d_])(?:{rx})(?![^\W\d_])", t, re.I):
            out.add(d)
    if lang in ("fr", "es") and re.search(r"(?:face|versant|côté|arête|pilier|paroi|flanc|cara|vertiente|lado|"
                                          r"arista|pared|hacia el|al|à l'|vers l')\s*-?\s*este?(?![^\W\d_])", t, re.I):
        out.add("E")
    # a compound names both parts
    for both, parts in ((r"nord-?est|nordost|nordöst|noreste|nordeste|north-?east", "NE"), (r"nord-?ovest|nord-?ouest|nordwest|noroeste|north-?west", "NW"),
                        (r"sud-?est|südost|südöst|sureste|sudeste|south-?east", "SE"), (r"sud-?ovest|sud-?ouest|südwest|südwestl|suroeste|sudoeste|south-?west", "SW")):
        if re.search(rf"(?<![^\W\d_])(?:{both})", t, re.I):
            out |= set(parts)
    for m in _ABBR.finditer(t):
        a = m.group(1)
        if len(a) == 1:
            before = t[max(0, m.start() - 14):m.start()].lower()
            after = t[m.end():m.end() + 12].lower()
            if not (re.search(_FACING, before) or re.match(r"[\s-]*(face|facing|wand|flank|ridge|side|slope|wall|aspect)\b", after)):
                continue
        for ch in a:
            out.add("W" if ch == "O" else ch)
    # a lone letter in brackets right after left / right ("links (E)"). O is left out: Ost or ovest
    out |= {m.group(1) for m in _SIDE_LETTER.finditer(t)}
    return out


# -- a descent text ------------------------------------------------------------------

def counts_equal(src: str, eng: str, lang: str) -> list[str]:
    """Descent field: the aid states exactly the source's counts and lengths."""
    problems = []
    vs = Counter({k: v for k, v in values(src, lang).items() if k != "1"})
    ve = Counter({k: v for k, v in values(eng, "en").items() if k != "1"})
    if vs != ve:
        problems.append(f"numbers differ: source {sorted(vs.elements())} aid {sorted(ve.elements())}")
    ls = Counter({k: v for k, v in with_units(src).items() if k[1] in ("m", "ft", "km")})
    le = Counter({k: v for k, v in with_units(eng).items() if k[1] in ("m", "ft", "km")})
    if ls != le:
        problems.append(f"lengths differ: source {sorted(ls.elements())} aid {sorted(le.elements())}")
    return problems


def directions_kept(src: str, eng: str, lang: str) -> list[str]:
    """Descent text: no compass direction in the aid that the source does not name (a changed
    direction shows up as an added one). A direction only dropped is scored by `compass`."""
    added = compass(eng, "en") - compass(src, lang)
    return [f"direction added or changed: aid names {sorted(added)}, source {sorted(compass(src, lang))}"] if added else []


def descent_problems(src: str, eng: str, lang: str) -> list[str]:
    """Why this English must not stand beside a descent text ([] = it may). Nothing is
    corrected: the original is shown alone instead."""
    return counts_equal(src, eng, lang) + directions_kept(src, eng, lang)

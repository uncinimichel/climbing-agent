"""Number words and descent wording, by language: one definition for the pipeline's
translation guard (stages/normalise.py) and the translation agent's scorer.

    word_numbers(text, lang, ones=False) -> Counter of values ("3", "10") a text writes in words
    canon(token) -> a digit token compared by value ("3,5" == "3.5", "07" == "7")
    mentions_descent(text) -> True when the text talks about descending or abseiling

Cardinals start at 2 and ordinals at 2: "un/una/ein/one" and "primo/prima/first" are
articles or other words too often. `ones=True` adds them (the guard uses it on the
English side only, so "1 doppia" -> "one abseil" is kept). Words match in lower case only
("Acht", "Sesto", "Once" are other words when capitalised).
"""
from __future__ import annotations

import re
from collections import Counter

WORDS = {
    "en": {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
           "fifty": 50, "sixty": 60, "dozen": 12, "twice": 2, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
           "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "thrice": 3},
    "it": {"due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9,
           "dieci": 10, "undici": 11, "dodici": 12, "quindici": 15, "venti": 20, "trenta": 30,
           "quaranta": 40, "cinquanta": 50, "sessanta": 60,
           "secondo": 2, "seconda": 2, "terzo": 3, "terza": 3, "quarto": 4, "quarta": 4, "quinto": 5,
           "quinta": 5, "sesto": 6, "sesta": 6, "settimo": 7, "settima": 7, "ottavo": 8, "ottava": 8,
           "decina": 10, "dozzina": 12, "quindicina": 15, "ventina": 20, "trentina": 30},
    "de": {"zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9,
           "zehn": 10, "elf": 11, "zwölf": 12, "fünfzehn": 15, "zwanzig": 20, "dreißig": 30, "vierzig": 40,
           "fünfzig": 50, "sechzig": 60, "zweimal": 2, "dreimal": 3, "viermal": 4, "fünfmal": 5,
           "sechsmal": 6, "zweite": 2, "zweiten": 2, "zweiter": 2, "dritte": 3, "dritten": 3,
           "dritter": 3, "vierte": 4, "vierten": 4, "fünfte": 5, "fünften": 5, "sechste": 6, "sechsten": 6,
           "zweier": 2, "dreier": 3, "Dutzend": 12},
    "fr": {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "dix": 10,
           "onze": 11, "douze": 12, "quinze": 15, "vingt": 20, "trente": 30, "quarante": 40,
           "cinquante": 50, "soixante": 60, "deuxième": 2, "seconde": 2, "second": 2, "troisième": 3,
           "quatrième": 4, "cinquième": 5, "sixième": 6, "septième": 7, "huitième": 8,
           "dizaine": 10, "douzaine": 12, "quinzaine": 15, "vingtaine": 20, "trentaine": 30},
    "es": {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
           "diez": 10, "once": 11, "doce": 12, "quince": 15, "veinte": 20, "treinta": 30, "cuarenta": 40,
           "cincuenta": 50, "sesenta": 60, "segundo": 2, "segunda": 2, "tercer": 3, "tercero": 3,
           "tercera": 3, "cuarto": 4, "cuarta": 4, "quinto": 5, "quinta": 5, "sexto": 6, "sexta": 6,
           "decena": 10, "docena": 12, "quincena": 15, "veintena": 20},
}
ONES = {"en": {"one": 1, "first": 1, "once": 1, "single": 1}, "it": {"uno": 1, "una": 1, "primo": 1, "prima": 1},
        "de": {"ein": 1, "eine": 1, "einmal": 1, "erste": 1, "ersten": 1}, "fr": {"un": 1, "une": 1, "premier": 1, "première": 1},
        "es": {"uno": 1, "una": 1, "primer": 1, "primero": 1, "primera": 1}}
# "secondo me / secondo la guida" = according to
_NOT_ORDINAL = re.compile(r"\b(secondo|seconda)\s+(me|te|lui|lei|noi|voi|loro|la|il|lo|le|i|gli|quanto|"
                          r"alcuni|molti)\b", re.I)


def canon(tok: str) -> str:
    """A digit token compared by value: separators unified, leading zeros dropped."""
    parts = tok.replace(",", ".").split(".")
    return ".".join([parts[0].lstrip("0") or "0"] + parts[1:])


def word_numbers(text: str, lang: str | None, ones: bool = False) -> Counter:
    """Values a text writes in words. lang None: every table (a source of unknown language)."""
    langs = [lang] if lang in WORDS else list(WORDS)
    table = {}
    for lg in langs:
        table.update(WORDS[lg])
        if ones:
            table.update(ONES.get(lg, {}))
    t = _NOT_ORDINAL.sub(" ", text or "")
    return Counter(str(table[w]) for w in re.findall(r"[^\W\d_]+", t) if w in table)


def word_spans(text: str, lang: str | None) -> dict[str, str]:
    """value -> the first word that writes it (to name a missing word number)."""
    langs = [lang] if lang in WORDS else list(WORDS)
    table = {k: v for lg in langs for k, v in WORDS[lg].items()}
    out = {}
    for w in re.findall(r"[^\W\d_]+", _NOT_ORDINAL.sub(" ", text or "")):
        if w in table:
            out.setdefault(str(table[w]), w)
    return out


# -- descent wording --------------------------------------------------------------------
# Word starts, per language; a text that contains one talks about getting down. Broad on
# purpose: a false hit only keeps the original as the value (safe), a miss lets a
# translation become the value.
DESCENT_WORDS = {
    "it": ["discesa", "discese", "scend", "calata", "calate", "calarsi", "calars", "doppia", "doppie",
           "corda doppia", "in doppia", "sosta di calata", "ancoraggio di calata", "disarrampic"],
    "de": ["abstieg", "absteig", "abseil", "abgeseilt", "abklett", "abwärts", "abstiegs"],
    "fr": ["descente", "descend", "redescend", "rappel", "désescalad", "desescalad"],
    "es": ["descenso", "descend", "rápel", "rapel", "rappel", "destrep", "bajada", "bajar"],
    "en": ["descent", "descend", "abseil", "rappel", "lower off", "lower-off", "downclimb", "down-climb",
           "walk off", "walk-off", "walk down", "scramble down", "rap station"],
}
_DESCENT = re.compile(r"(?<![^\W\d_])(?:" + "|".join(
    sorted({re.escape(w) for ws in DESCENT_WORDS.values() for w in ws}, key=len, reverse=True)) + ")", re.I)


def mentions_descent(text: str) -> bool:
    """True when the text talks about descending or abseiling, in any of the five languages
    (all lists at once: sources mix languages)."""
    return bool(_DESCENT.search(text or ""))


def descent_hits(text: str) -> list[str]:
    return [m.group(0) for m in _DESCENT.finditer(text or "")]

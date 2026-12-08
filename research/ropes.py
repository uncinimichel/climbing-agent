"""How many ropes a route needs and of what kind, as the page says it. Mechanics, no model.

Accepted by Michel on 2026-12-07 ("yes 50 but also you have to have 2, climbing with half
rope"). "50" alone does not say whether the page asks for one single rope of 50 m or two
half ropes of 50 m, which are very different things to carry and to abseil on. This
catalogue reads the number of ropes and their kind out of a sentence of the page, only
from the words that stand there:

    read(sentence, language)   {"count": 2, "kind": "half", "length_m": 50.0, "keyword": "2 mezze corde"} or None

Nothing is worked out: not the count from an abseil length, not the kind from the grade
or the area, and a length is taken only when the sentence gives exactly one. A sentence
that names neither a number of ropes nor a kind gives None. Kinds are the three a rope is
sold as: single, half (used as a pair, also called double ropes), twin.
"""
from __future__ import annotations

import re
import unicodedata

KINDS: dict[str, tuple[str, ...]] = {
    "half": ("half rope", "half ropes", "double rope", "double ropes", "doubles", "mezza corda", "mezze corde",
             "corde a double", "cordes a double", "corde de rappel", "halbseil", "halbseile", "halbseilen", "doppelseil",
             "doppelseile", "cuerda doble", "cuerdas dobles", "doble cuerda"),
    "twin": ("twin rope", "twin ropes", "corda gemella", "corde gemelle", "corde jumelee", "cordes jumelees",
             "zwillingsseil", "zwillingsseile", "cuerda gemela", "cuerdas gemelas"),
    "single": ("single rope", "single ropes", "corda singola", "corda intera", "corde a simple", "corde simple",
               "einfachseil", "einfachseile", "cuerda simple", "cuerda unica"),
}
ROPE_WORDS = ("rope", "ropes", "corde", "cordes", "corda", "seil", "seile", "seilen", "cuerda", "cuerdas")
# "corda doppia" and "en rappel" are abseiling, not a kind of rope
NOT_A_KIND = ("corda doppia", "corde doppie", "in doppia", "a doppia", "en rappel", "in rappel")
NUMBER_WORDS = {"one": 1, "a": 1, "une": 1, "una": 1, "ein": 1, "eine": 1, "un": 1,
                "two": 2, "deux": 2, "due": 2, "zwei": 2, "dos": 2, "pair": 2, "paio": 2, "par": 2,
                "three": 3, "trois": 3, "tre": 3, "drei": 3, "tres": 3}
# "a", "un", "ein" before a rope word are articles as often as numbers: they count as one
# only in front of a kind ("a single rope"), never in front of a bare rope word
ARTICLES = ("a", "un", "une", "una", "ein", "eine")


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9.,]+", " ", s).strip()


_ALL_KINDS = sorted(((fold(w), k) for k, ws in KINDS.items() for w in ws), key=lambda x: -len(x[0]))
_ROPE = r"(?:" + "|".join(sorted(ROPE_WORDS, key=len, reverse=True)) + r")"
_M = r"(?:m|mt|mts|meter|metre|metres|meters|metri|metros)"
_NUM = r"(?:\d{1,2}|" + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True)) + r")"


def _number(tok: str) -> int | None:
    return int(tok) if tok.isdigit() else NUMBER_WORDS.get(tok)


def read(sentence, language: str | None = None) -> dict | None:
    """The ropes one sentence asks for, or None when it names neither how many nor which kind."""
    full = f" {fold(sentence)} "
    for p in NOT_A_KIND:
        full = full.replace(f" {p} ", " ")
    # the words without their lengths, so "a single 70 m rope" reads as "a single rope"
    t = re.sub(rf"(?<![a-z0-9.,])\d{{2,3}} ?{_M}(?![a-z0-9])", " ", full)
    t = f" {' '.join(t.split())} "
    has_rope = bool(re.search(rf"(?<![a-z0-9]){_ROPE}(?![a-z0-9])", t))
    kind = kw = None
    count = None
    for words, k in _ALL_KINDS:
        m = re.search(rf"(?<![a-z0-9])({re.escape(words)})(?![a-z0-9])", t)
        if m:
            kind, kw = k, words
            n = re.search(rf"(?<![a-z0-9])({_NUM})(?: of| di| de)? $", t[:m.start()])
            # the number right in front of the kind: "2 mezze corde", "two half ropes". An article counts
            # as one only in front of a single rope ("a single rope"): "ein Doppelseil" is not one half rope
            if n and (n.group(1) not in ARTICLES or k == "single"):
                count, kw = _number(n.group(1)), f"{n.group(1)} {kw}"
            break
    times = re.search(rf"(?<![a-z0-9.,])(\d) ?x ?\d{{2,3}} ?{_M}(?![a-z0-9])", full)       # "2 x 50 m", "2x60m"
    if count is None and times and (kind or has_rope):
        count, kw = int(times.group(1)), (kw + ", " if kw else "") + times.group(0).strip()
    if count is None:   # "two ropes", "2 ropes", "a pair of ropes"; a bare article is not a number
        m = re.search(rf"(?<![a-z0-9.,])({_NUM})(?: of| di| de)? {_ROPE}(?![a-z0-9])", t)
        if m and m.group(1) not in ARTICLES:
            count, kw = _number(m.group(1)), (kw + ", " if kw else "") + m.group(0).strip()
    if kind is None and count is None:
        return None
    lengths = {float(x) for x in re.findall(rf"(?<![a-wyz0-9.,])(\d{{2,3}}) ?{_M}(?![a-z0-9])", full)}
    a_range = re.search(rf"\d{{2,3}} \d{{2,3}} ?{_M}(?![a-z0-9])", full)       # "55-60 m": no one length is chosen
    return {"count": count, "kind": kind, "length_m": lengths.pop() if len(lengths) == 1 and not a_range else None,
            "keyword": kw}


def shown(r: dict) -> str:
    """One line for a screen: "2 half ropes of 50 m", "single rope", "2 ropes of 60 m"."""
    n, k, m = r.get("count"), r.get("kind"), r.get("length_m")
    many = (n or 0) > 1 or (n is None and k in ("half", "twin"))     # half and twin ropes come as a pair
    words = " ".join(x for x in (str(n) if n else None, k, "ropes" if many else "rope") if x)
    return words + (f" of {m:g} m" if m else "")

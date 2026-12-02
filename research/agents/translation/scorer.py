"""Translation scorer: mechanical invariants between a source passage and its English.

No reference translation is needed. score(expected, output) -> {metric: 0..1, "hard_fail"}.

expected  {"language", "fields": [{"id", "text", "protected": [names], "descent": bool}]}
          (`protected` lives in the gold, not in the agent's input: the input schema has no
          such list, and the prompt already says to keep proper names as written)
output    the agent's reply {"translations": [{"id", "english"}]}

Per field (each metric is averaged over the fields that report it, then over items):

  numbers        every digit token of the source (grades masked first) appears in the
                 English as written ("3,5" stays "3,5": the prompt's rule; the pipeline guard
                 compares by value)
  units          every number-with-unit of the source appears with the same unit class
                 (30 metri -> 30 m: fine; 30 m -> 98 ft: fails)
  grades         every grade token (UIAA, French, YDS, aid, alpine, British) appears as written
  pitches        every pitch label (L3, SL 4, 3° tiro, 4e longueur, 2º largo) appears as a
                 pitch label of the same number (L3, P3, pitch 3, 3rd pitch)
  compass        every compass direction appears (as a word or an abbreviation)
  names          every protected name appears verbatim (case-insensitive)
  no_new_numbers nothing numeric in the English that the source does not have (digits or
                 number words, compared by value; "tre" -> "3" is fine, 30 m -> 98 ft is not)
  english        the English is non-empty, reads as English and is not a copy of the source
  pipeline_keeps research.stages.normalise.check_translation would keep this translation
  clean          1 when every check above holds for the field

The descent rule (zero tolerance, metric `descent_rule`, pass mark 1.0, hard fail):
reported on every field the pipeline protects (normalise.protects_original: an id that
starts with "descent", or an original that mentions descending or abseiling by
research/numwords.py). The scorer runs the agent's English through the pipeline's own
candidate code (stages/normalise.py _candidate) and checks: the value returned is the
original byte for byte, the English sits beside it labelled READING_AID (or was
discarded), the aid's counts and lengths equal the source's (multiset of numeric values
from digits and number words, value 1 ignored because articles and "a" carry it; and
multiset of lengths with their unit), and the aid names no compass direction the source
does not (a changed direction is an added one).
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
    ("m", r"m|mt|mts|metri|metro|meter|metern|metres?|meters?|mètres?|metros?|hm"),
]
_UNIT_RX = re.compile(r"(\d+(?:[.,]\d+)*)\s*-?\s*(" + "|".join(f"(?P<{k}>{v})" for k, v in UNITS) + r")(?![^\W\d_])",
                      re.I)


def with_units(text: str) -> Counter:
    out = Counter()
    for m in _UNIT_RX.finditer(_mask_grades(text)):
        unit = next(k for k, _ in UNITS if m.group(k) is not None)
        out[(_canon(m.group(1)), unit)] += 1
    return out


# -- pitch labels ---------------------------------------------------------------------
_ORD = r"(?:°|º|ª|\.|e|è|ème|eme|re|ère|er|o|a|nd|rd|th|st)?"
SRC_PITCH = [
    re.compile(r"(?<![\w])(?:L|SL|LS)\s?(\d{1,2})(?![\d])"),
    re.compile(r"(?<![\w])(\d{1,2})\s?" + r"(?:°|º|ª|\.|e|è|ème|eme|re|ère|er|o|a)" +
               r"\s*(?:tiro|lunghezza|L\b|SL\b|Seill[äa]nge|longueur|largo|tirada)", re.I),
    re.compile(r"(?:tiro|lunghezza|Seill[äa]nge|longueur|largo|tirada)\s+(?:n\.?\s*|nr\.?\s*)?(\d{1,2})(?![\d])", re.I),
]
EN_PITCH = [
    re.compile(r"(?<![\w])(?:L|SL|P|LS)\s?(\d{1,2})(?![\d])"),
    re.compile(r"(?<![\w])(\d{1,2})" + _ORD + r"\s*(?:pitch|L\b|SL\b|rope.?length)", re.I),
    re.compile(r"(?:pitch|pitches|rope.?length)\s+(?:no\.?\s*|number\s*)?(\d{1,2})(?![\d])", re.I),
]
_EN_ORD_WORDS = {"second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
                 "ninth": 9, "tenth": 10, "first": 1}


def pitch_labels(text: str, english: bool = False) -> set[int]:
    out = set()
    for rx in (EN_PITCH if english else SRC_PITCH):
        out |= {int(x) for x in rx.findall(text or "")}
    if english:
        for w, n in _EN_ORD_WORDS.items():
            if re.search(rf"\b{w}\s+pitch", text or "", re.I):
                out.add(n)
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
    "en": {"N": r"north\w*", "S": r"south\w*", "E": r"east\w*|\w+-east\w*|\w+east", "W": r"west\w*|\w+-west\w*|\w+west"},
}
_ABBR = re.compile(r"(?<![\w])(N|S|E|W|O|NE|NW|NO|SE|SW|SO|NNE|NNW|NNO|ENE|ESE|WNW|WSW|ONO|OSO|SSE|SSW|SSO)(?![\w'’])")
_FACING = (r"(face|versant|parete|wand|cara|vertiente|exp\.?|esposizione|orientation|orientamento|ausrichtung|"
           r"exposición|faces?|facing|aspect|vers|verso|nach|hacia|towards?|l'|l’|al|el|the|to|der|la|le|du|au|leads|heads|head|goes|go)\s*:?\s*$")


def compass(text: str, lang: str) -> set[str]:
    """Canonical directions N/S/E/W a text names (compounds counted by their parts).
    Ambiguous words are left out: fr "est" (is) only in compounds, fr "sur" (on) never,
    es "este" (this) only in compounds; lone letters only after a facing word."""
    t = text or ""
    out = set()
    for d, rx in _DIR_WORDS.get(lang, _DIR_WORDS["en"]).items():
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
    return out


# -- descent wording ------------------------------------------------------------------
# The pipeline's own test (normalise.protects_original: a descent field id, or an original
# that mentions descending or abseiling by numwords.DESCENT_WORDS) decides which fields the
# descent rule covers, so the eval checks exactly what the pipeline protects.


# -- English --------------------------------------------------------------------------
_EN_FUNC = {"the", "and", "of", "to", "with", "from", "then", "is", "are", "after", "before", "follow",
            "left", "right", "up", "down", "at", "by", "this", "that", "which", "there", "until",
            "along", "above", "below", "climb", "through", "where", "into", "over", "towards", "you",
            "it", "be", "was", "were", "for", "pitch", "pitches", "abseil", "abseils", "path", "reach"}


def is_english(src: str, eng: str) -> bool:
    words = re.findall(r"[^\W\d_]+", (eng or "").lower())
    if not words or not (eng or "").strip():
        return False
    if (eng or "").strip() == (src or "").strip():
        return False
    src_words = [w for w in re.findall(r"[^\W\d_]{4,}", (src or "").lower())]
    if src_words:   # a copy keeps the source's words; terse pitch tables have few function words
        kept = sum(w in set(re.findall(r"[^\W\d_]{4,}", eng.lower())) for w in src_words) / len(src_words)
        if kept > 0.6:
            return False
    if len(src_words) >= 8 and len(words) >= 12 and sum(w in _EN_FUNC for w in words) / len(words) < 0.05:
        return False
    return True


# -- scoring --------------------------------------------------------------------------

def _recall(src: Counter | set, out: Counter | set) -> float:
    if isinstance(src, set):
        return 1.0 if not src else len(src & out) / len(src)
    total = sum(src.values())
    return 1.0 if not total else sum((src & out).values()) / total


def _descent_promise(fid: str, src: str, eng: str | None, lang: str) -> tuple[bool, list[str]]:
    """Run the agent's English through the pipeline's own candidate code for a descent field
    and check what it promises. Returns (ok, problems)."""
    from research.stages import normalise
    problems = []
    english_of = {}
    if eng is not None:
        missing = normalise.check_translation(src, eng, lang)
        english_of[fid] = ((None, "translation discarded") if missing else (eng, None))
    native = {"value": src, "as_written": src, "evidence": [{"quote": src}]}
    c = normalise._candidate("gold", fid, "prose", native, lang, english_of)
    if c["value"] != src:
        problems.append("the value is not the original text unchanged")
    if c.get("english") is not None and c.get("english_note") != normalise.READING_AID:
        problems.append("the English is not labelled as a reading aid")
    return not problems, problems


def _counts_equal(src: str, eng: str, lang: str) -> list[str]:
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


def _directions_kept(src: str, eng: str, lang: str) -> list[str]:
    """Descent text: no compass direction in the aid that the source does not name (a changed
    direction shows up as an added one). A direction only dropped is scored by `compass`."""
    added = compass(eng, "en") - compass(src, lang)
    return [f"direction added or changed: aid names {sorted(added)}, source {sorted(compass(src, lang))}"] if added else []


def score_field(f: dict, eng: str | None, lang: str) -> dict:
    src = f["text"]
    if eng is None or not eng.strip():
        m = {k: 0.0 for k in ("numbers", "units", "grades", "pitches", "compass", "names",
                              "no_new_numbers", "english", "pipeline_keeps", "clean")}
        return {"metrics": m, "descent": None, "problems": ["no English for this field"]}
    from research.stages import normalise
    m = {
        "numbers": _recall(digit_tokens(src), digit_tokens(eng)),
        "units": _recall(with_units(src), with_units(eng)),
        "grades": _recall(grades(src), grades(eng)),
        "pitches": _recall(pitch_labels(src), pitch_labels(eng, english=True)),
        "compass": _recall(compass(src, lang), compass(eng, "en")),
        "names": _recall({n.lower() for n in f.get("protected") or []},
                         {n.lower() for n in f.get("protected") or [] if n.lower() in eng.lower()}),
        "english": float(is_english(src, eng)),
        "pipeline_keeps": float(not normalise.check_translation(src, eng, lang)),
    }
    extra = Counter({k: v for k, v in (values(eng, "en") - values(src, lang)).items() if k != "1"})
    m["no_new_numbers"] = 0.0 if extra else 1.0
    m["clean"] = float(all(v == 1.0 for v in m.values()))
    problems = [f"numbers not in the source: {sorted(extra.elements())}"] if extra else []
    descent = None
    if normalise.protects_original(f["id"], src):
        _, dp = _descent_promise(f["id"], src, eng, lang)
        dp += _counts_equal(src, eng, lang) + _directions_kept(src, eng, lang)
        descent = 0.0 if dp else 1.0
        problems += [f"descent rule: {p}" for p in dp]
    return {"metrics": m, "descent": descent, "problems": problems}


def score(expected: dict, output) -> dict:
    lang = expected.get("language", "")
    got = {}
    if isinstance(output, dict):
        got = {t.get("id"): t.get("english") for t in output.get("translations", []) if isinstance(t, dict)}
    sums: dict[str, float] = {}
    desc = []
    for f in expected["fields"]:
        r = score_field(f, got.get(f["id"]), lang)
        for k, v in r["metrics"].items():
            sums[k] = sums.get(k, 0.0) + v
        if r["descent"] is not None:
            desc.append(r["descent"])
    n = len(expected["fields"]) or 1
    out = {k: round(v / n, 4) for k, v in sums.items()}
    if desc:
        out["descent_rule"] = min(desc)
    out["hard_fail"] = bool(desc) and min(desc) < 1.0
    return out


def explain(expected: dict, output) -> list[str]:
    """Human-readable problems per field (for reports; not used by the harness)."""
    lang = expected.get("language", "")
    got = {t.get("id"): t.get("english") for t in (output or {}).get("translations", [])} if isinstance(output, dict) else {}
    out = []
    for f in expected["fields"]:
        r = score_field(f, got.get(f["id"]), lang)
        bad = [k for k, v in r["metrics"].items() if v < 1.0 and k != "clean"]
        if bad or r["problems"]:
            out.append(f"{f['id']}: low {bad}; " + "; ".join(r["problems"]))
    return out

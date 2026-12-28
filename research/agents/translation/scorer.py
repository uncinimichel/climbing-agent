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

WORDS = numwords.WORDS     # one definition, shared with the pipeline guard (research/numwords.py)
# grades, numbers, units, compass and the descent comparison: shared with the app's own guard
from research.aidcheck import (_mask_grades, compass, counts_equal, digit_tokens, directions_kept, grades,  # noqa: E402,F401
                               values, with_units, word_numbers)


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
        dp += counts_equal(src, eng, lang) + directions_kept(src, eng, lang)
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

"""Stage 7, Normalise: confirmed match groups -> drafts. Code plus one translation call.

Actions: normalise.run, draft.get.

For each confirmed or manual group, and each single-source route with no candidate,
writes research/<id>/draft/<crag>/<route>.json (schema `draft`). Per field, every
source's native value is kept side by side with its evidence, plus normalised forms:
metres, ladder position, approximate British technical grade, English translation.

Translation: the module attribute TRANSLATE(language, [{id, text}]) -> {id: english}
(tests replace it; default runs the `translation` agent on haiku). Every number and
grade token of the original must appear unchanged in the translation, or that field's
translation is discarded and the reason noted (grades as written, numbers by value in
digits or number words: research/numwords.py).

The descent rule: for descent fields no value is ever suggested (best is always null),
the value is the original text, and a translation is only a reading aid. Any other text
whose original mentions descending or abseiling (numwords.mentions_descent) is kept the
same way: the original is the value, the English a labelled reading aid.

Crag names: a crag group (match kind "crag") that a HUMAN CONFIRMED makes its names one
crag. The draft goes under the group's main name (the name most records use; mixed case
before ALL CAPS, then the shortest) and lists the others in `crag_alternates`, with
`crag_group` pointing at the group. Proposed or rejected crag groups change nothing.
When a draft's folder changes (a crag group was confirmed after review started), the
draft is MOVED: its review files (<route>.decisions.json, .decisions-v<n>.json,
.suggestions.jsonl) go with it, the decisions file's `draft` points at the new key and its
history gets a "move" entry, and the move is logged in draft/_moves.jsonl. A move never
overwrites review files already at the target: the draft then stays where it was and the
conflict is reported.

Pictures: every picture a source links to the route, a pitch, the approach, the parking or
the descent (or one of their steps) is listed in the draft's `pictures`, per source, with
its capture, caption and place. Not a field: nothing to decide, nothing chosen. Publish
sorts them by rights.
"""
from __future__ import annotations

import re
from collections import Counter

from research import aidcheck, grades, numwords, sources
from research.core import agents, gate, ids, lineage, progress, store
from research.core.actions import action
from research.core.schemas import validate
from research.stages import extract, match

READING_AID = "reading aid only: the original (shown first) is the source; check it"
UNKNOWN_CRAG = "unknown-crag"   # no source states the crag: a person places the route (placing.py)
# Grade tokens must survive as written. Each is bounded: not inside a word or a number
# ("1baumschlinge" holds no 1b, "4cm" no 4c); a French grade may run into an aid grade
# ("5cA0"). Numbers are compared by value, digits or words (research/numwords.py).
_GRADE = (
    r"(?<![\w.])5\.\d{1,2}[a-d]?(?![\w])"                                   # YDS
    r"|(?<![A-Za-z0-9])\d[abc]\+?(?:(?![A-Za-z])|(?=[AC][0-5]))"              # French / British technical
    r"|(?:(?<![A-Za-z0-9])|(?<=\d[abc])|(?<=\d[abc]\+))[AC][0-5]\+?(?![A-Za-z0-9])"   # aid
    r"|(?<![A-Za-z0-9])(?:XII|XI|IX|X|VIII|VII|VI|IV|V|III|II)[+-]?(?![A-Za-z])"
    r"|(?<![A-Za-z0-9])I[+-]"                                                 # UIAA
    r"|(?<![A-Za-z0-9])E\d{1,2}(?![A-Za-z0-9])")                              # British E grades
_NUMBER = r"\d+(?:[.,]\d+)*"
_TOKEN = re.compile(_GRADE + "|" + _NUMBER)
_GRADE_RX = re.compile(_GRADE)


def tokens(text: str) -> Counter:
    return Counter(_TOKEN.findall(text or ""))


def _split(text: str) -> tuple[Counter, Counter]:
    """(grade tokens as written, digit tokens) of a text; a digit inside a grade is not a number."""
    grades_, nums = Counter(), Counter()
    for t in _TOKEN.findall(text or ""):
        (grades_ if _GRADE_RX.fullmatch(t) else nums)[t] += 1
    return grades_, nums


def check_translation(original: str, english: str, language: str | None = None) -> list[str]:
    """Grade tokens and numbers of the original missing from the translation ([] = ok).
    Grades must appear as written. Numbers compare by value, written in digits or in words
    of the original's language (all five tables when `language` is None) and of English:
    "tre doppie" -> "three abseils" or "3 abseils" is kept, "two abseils" is not."""
    g_src, n_src = _split(original)
    g_en, n_en = _split(english)
    missing = list((g_src - g_en).elements())
    lang = language or None
    src_vals = Counter(numwords.canon(t) for t in n_src.elements()) + numwords.word_numbers(original, lang)
    en_vals = (Counter(numwords.canon(t) for t in n_en.elements())
               + numwords.word_numbers(english, "en", ones=True))
    shown = {numwords.canon(t): t for t in n_src}
    shown.update({v: w for v, w in numwords.word_spans(original, lang).items() if v not in shown})
    missing += [shown.get(v, v) for v in (src_vals - en_vals).elements()]
    return sorted(missing)


def _agent_translate(language, fields, model=None):
    out = agents.run_agent("translation", {"language": language, "fields": fields}, model=model)
    return {t["id"]: t["english"] for t in out["translations"]}


TRANSLATE = _agent_translate


# ---------------------------------------------------------------- reading native records

def _fields(rec: dict) -> dict:
    """field id -> (kind, native field). kind: name|text|prose|grade|length|int|enum."""
    out = {"name": ("name", rec.get("name")), "crag": ("name", rec.get("crag")),
           "sector": ("name", rec.get("sector")), "grade": ("grade", rec.get("grade")),
           "length": ("length", rec.get("length")), "pitch_count": ("int", rec.get("pitch_count")),
           "gear": ("prose", rec.get("gear")), "first_ascent": ("text", rec.get("first_ascent")),
           "history": ("prose", rec.get("history")), "rock_type": ("text", rec.get("rock_type")),
           "climbing_type": ("text", rec.get("climbing_type")),
           "description": ("prose", rec.get("description")), "access_text": ("prose", rec.get("access_text")),
           "restriction_text": ("prose", rec.get("restriction_text")),
           "status": ("text", rec.get("status")), "proposed_grade": ("grade", rec.get("proposed_grade"))}
    for sec in ("approach", "parking"):
        s = rec.get(sec) or {}
        out[f"{sec}.text"] = ("prose", s.get("text"))
        out[f"{sec}.time"] = ("prose", s.get("time"))
        for st in s.get("steps", []):
            out[f"{sec}.step.{st['number']}"] = ("prose", st.get("text"))
        if s.get("map_features"):
            out[f"{sec}.map_features"] = ("features", {"map_features": s["map_features"]})
        for i, w in enumerate(s.get("ways") or [], 1):   # every approach the source gives: stated per source, none chosen
            out[f"{sec}.ways.{i}"] = ("stated", w)
        if s.get("difficulty"):   # how hard the source says it is, in its words: stated per source, never merged
            out[f"{sec}.difficulty.1"] = ("stated", s["difficulty"])
    d = rec.get("descent") or {}
    # stated ways down and station facts: one field each, per source, never merged (see build)
    for i, m in enumerate(d.get("methods") or [], 1):
        out[f"descent.methods.{i}"] = ("stated", m)
    for i, st in enumerate(d.get("stations") or [], 1):
        out[f"descent.stations.{i}"] = ("stated", st)
    out.update({"descent.method": ("legacy", d.get("method")), "descent.text": ("prose", d.get("text")),
                "descent.abseil_count": ("int", d.get("abseil_count")),
                "descent.rope_length": ("length", d.get("rope_length"))})
    if d.get("down_route"):   # the neighbouring route the abseils go down: stated per source, never merged
        out["descent.down_route.1"] = ("stated", d["down_route"])
    for i, q in enumerate(d.get("abseil_lengths") or [], 1):   # tied to no abseil by the source: never numbered
        out[f"descent.abseil_lengths.{i}"] = ("stated", q)
    for i, f in enumerate(rec.get("retreat") or [], 1):   # where the route can be abandoned: stated per source, never the way down
        out[f"retreat.{i}"] = ("stated", f)
    for i, f in enumerate(rec.get("abseils_on_route") or [], 1):   # an abseil that is part of the climb, never the way down
        out[f"abseils_on_route.{i}"] = ("stated", f)
    for i, f in enumerate(rec.get("ropes") or [], 1):   # how many ropes and of what kind: stated per source, never merged
        out[f"ropes.{i}"] = ("stated", f)
    for part, facts in (rec.get("protection") or {}).items():   # stated per source, never merged
        for i, f in enumerate(facts or [], 1):
            out[f"protection.{part}.{i}"] = ("stated", f)
    for part, facts in (rec.get("conditions") or {}).items():   # stated per source, never merged
        for i, f in enumerate(facts or [], 1):
            out[f"conditions.{part}.{i}"] = ("stated", f)
    for i, f in enumerate(rec.get("flags") or [], 1):   # a yes or no stated in words: per source, never merged
        out[f"flags.{i}"] = ("stated", f)
    for st in d.get("steps", []):
        out[f"descent.step.{st['number']}"] = ("prose", st.get("text"))
    if d.get("map_features"):
        out["descent.map_features"] = ("features", {"map_features": d["map_features"]})
    for ab in d.get("abseils", []):
        out[f"descent.abseil.{ab['number']}.length"] = ("length", ab.get("length"))
        out[f"descent.abseil.{ab['number']}.anchor"] = ("prose", ab.get("anchor"))
    alts = rec.get("alternate_names") or []
    if alts:   # other names the source gives (route or crag): listed per source, never a best value
        out["alternate_names"] = ("names", {
            "value": [{"of": a["of"], "value": a["value"], "language": a.get("language")} for a in alts],
            "as_written": "; ".join(a["as_written"] for a in alts),
            "evidence": [ev for a in alts for ev in a["evidence"]]})
    return {k: v for k, v in out.items() if v[1]}


def _pitch_fields(rec: dict) -> dict:
    """pitch number -> {field id -> (kind, native field)}"""
    out = {}
    for p in rec.get("pitches", []):
        f = {"length": ("length", p.get("length")), "grade": ("grade", p.get("grade")),
             "description": ("prose", p.get("description")), "crux": ("text", p.get("crux"))}
        out[p["number"]] = {k: v for k, v in f.items() if v[1]}
    return out


PICTURE_SECTIONS = ("approach", "parking", "descent")


def picture_links(key: str, rec: dict) -> list[dict]:
    """Every picture one native record links to the route, a pitch, a section or a section
    step, with its place exactly as the record states it. One source's own list: never
    merged with another source's, never chosen between, never dropped. `target` is the
    place in publish's terms: "pictures", "p<n>:pictures", "<section>.pictures",
    "<section>.step.<n>"."""
    out, seen = [], set()

    def add(refs, place, target, pitch=None, step=None):
        for p in refs or []:
            if not isinstance(p, dict) or not p.get("picture") or (p["picture"], target) in seen:
                continue
            seen.add((p["picture"], target))
            out.append({"picture": p["picture"], "capture": p.get("capture") or rec.get("capture"),
                        "caption": p.get("caption"), "record": key, "place": place,
                        "pitch": pitch, "step": step, "target": target})
    add(rec.get("pictures"), "route", "pictures")
    for p in rec.get("pitches") or []:
        add(p.get("pictures"), "pitch", f"p{p['number']}:pictures", pitch=p["number"])
    for sec in PICTURE_SECTIONS:
        s = rec.get(sec) or {}
        add(s.get("pictures"), sec, f"{sec}.pictures")
        for st in s.get("steps") or []:
            add(st.get("pictures"), sec, f"{sec}.step.{st['number']}", step=st["number"])
    return out


def is_descent(field_id: str) -> bool:
    return field_id.startswith("descent")


def protects_original(field_id: str, original_text) -> bool:
    """A descent field, or any text whose original talks about descending or abseiling
    (research/numwords.py DESCENT_WORDS): the original stays the value and the English is
    only a labelled reading aid."""
    return is_descent(field_id) or (isinstance(original_text, str) and numwords.mentions_descent(original_text))


# ---------------------------------------------------------------- one candidate

LEGACY_NOTE = "category assigned by an earlier extraction, not the source's words"
STATED = ("descent.methods.", "descent.stations.", "descent.down_route.", "descent.abseil_lengths.")
WHERE = {"approach": "on the approach, to reach the start", "climb": "during the climb"}


def way_numbers(native: dict) -> list[dict]:
    """The numbers one stated way down carries (or one abseil on the route), as plain rows
    for a person: what it is, the number, the quote. Read from the record, never worked out."""
    def q(f):
        return next((e.get("quote") for e in (f or {}).get("evidence") or [] if e.get("quote")), None)

    def row(what, f, value, unit=None):
        return {"what": what, "value": value, "unit": unit, "quote": q(f), **({"approximate": True} if f.get("approximate") else {})}
    rows = []
    if native.get("from"):
        rows.append(row("starts from", native["from"], native["from"]["value"]))
    if native.get("pitch") is not None:
        rows.append({"what": "pitch", "value": native["pitch"], "unit": None, "quote": q(native)})
    if native.get("where"):
        rows.append({"what": "where", "value": WHERE[native["where"]], "unit": None, "quote": q(native)})
    if native.get("down_route"):
        rows.append(row("down another route", native["down_route"], native["down_route"]["value"]))
    if native.get("length"):
        v = native["length"]["value"]
        rows.append(row("length", native["length"], v.get("value"), v.get("unit")))
    if native.get("abseil_count"):
        rows.append(row("number of abseils", native["abseil_count"], native["abseil_count"]["value"]))
    if native.get("rope_length"):
        v = native["rope_length"]["value"]
        rows.append(row("rope length", native["rope_length"], v.get("value"), v.get("unit")))
    for a in native.get("abseils") or []:
        if a.get("length"):
            v = a["length"]["value"]
            rows.append(row(f"abseil {a['number']}", a["length"], v.get("value"), v.get("unit")))
        if a.get("anchor"):
            rows.append(row(f"abseil {a['number']} anchor", a["anchor"], a["anchor"]["value"]))
    if native.get("time"):
        rows.append(row("time", native["time"], native["time"]["value"]))
    return rows


def is_stated(field_id: str) -> bool:
    """descent.methods.<n> / descent.stations.<n>: one stated fact of one source."""
    return field_id.startswith(STATED)


def is_legacy(field_id: str) -> bool:
    """descent.method: the old interpreted category. Never a source statement."""
    return field_id == "descent.method"


def tag_view(tag: dict | None) -> dict | None:
    """A keyword tag, marked as code-assigned: it travels only with its matched word."""
    if not tag or not tag.get("keyword"):
        return None
    return {"value": tag["value"], "by": "keyword", "keyword": tag["keyword"],
            "note": f"assigned by code from the keyword {tag['keyword']!r} in the source's words; "
                    "not a category the source states"}


def flag_view(native: dict) -> dict:
    """The flag of one stated flag fact: its code, yes or no, and the catalogue word found
    in the quote (`proposed` when that word still waits for a person)."""
    t = native.get("tag") or {}
    return {"code": native["flag"], "stated": native["stated"], "keyword": t.get("keyword"),
            "proposed": bool(t.get("proposed"))}


def is_features(field_id: str) -> bool:
    """<section>.map_features: the section's stated map features, reviewed feature by feature
    (keep, move, delete), never as one value."""
    return field_id.endswith(".map_features")


def _candidate(key, fid, kind, native, lang, english_of) -> dict:
    c = {"record": key, "value": native.get("value"), "original": native, "english": None,
         "ladder": None, "approx_uk_tech": None, "english_note": None}
    if kind in ("features", "names"):
        return c
    if kind == "legacy":   # an old record's category: shown, never treated as the source's words
        c.update(legacy=True, legacy_note=LEGACY_NOTE)
        return c
    if kind == "stated":   # the source's own words; a keyword tag travels as a tag, marked
        c["tag"] = tag_view(native.get("tag"))
        numbers = way_numbers(native)
        if numbers:   # this way's own numbers travel with it, never merged with another way's
            c["numbers"] = numbers
        if native.get("flag"):   # the yes or no the source states travels with its words
            c["flag"] = flag_view(native)
        kind = "length" if isinstance(native["value"], dict) else "prose"
    v = native["value"]
    if kind == "grade":
        c["ladder"] = grades.position_of(v)
        c["approx_uk_tech"] = grades.british_tech_equivalent(c["ladder"])
    elif kind == "length":
        m = match.metres(v)
        c["value"] = m if m is not None else v
    elif kind == "prose":
        if lang == "en":
            c["english"] = v
        else:
            eng, note = english_of.get(fid, (None, "not translated"))
            c["english"], c["english_note"] = eng, note
            if eng is not None and not protects_original(fid, v):
                c["value"] = eng
        if protects_original(fid, v):
            c["value"] = v  # the original, always
            if c["english"] is not None and lang != "en":
                c["english_note"] = READING_AID
    return c


def _same(kind, a, b) -> bool:
    if kind in ("stated", "legacy", "names"):
        return False   # each stated fact stands alone; never merged with another source's
    if kind == "grade":
        if a["ladder"] is not None and b["ladder"] is not None:
            return abs(a["ladder"] - b["ladder"]) < 0.17
        return a["original"]["value"]["value"].strip().lower() == b["original"]["value"]["value"].strip().lower()
    if kind == "length" and isinstance(a["value"], (int, float)) and isinstance(b["value"], (int, float)):
        return abs(a["value"] - b["value"]) <= 0.05 * max(a["value"], b["value"])
    if kind in ("name", "text", "prose"):
        return match.fold(str(a["value"])) == match.fold(str(b["value"]))
    return a["value"] == b["value"]


def draft_field(fid, kind, cands) -> dict:
    clusters: list[list[int]] = []
    for i, c in enumerate(cands):
        for cl in clusters:
            if _same(kind, cands[cl[0]], c):
                cl.append(i)
                break
        else:
            clusters.append([i])
    sizes = sorted((len(c) for c in clusters), reverse=True)
    agree = sizes[0] if sizes else 0
    unique_top = len(sizes) == 1 or sizes[0] > sizes[1]
    best = None
    if cands and unique_top and not is_descent(fid) and not is_features(fid) and fid != "alternate_names":  # the descent rule: never a suggestion
        best = max(clusters, key=len)[0]
    return {"candidates": cands, "best": best, "agree": agree, "disputed": len(clusters) > 1}


# ---------------------------------------------------------------- building a draft

def _translations(recs: dict, model=None, budget: dict | None = None, say=None) -> dict:
    """(record key, field id) -> (english | None, note | None). `budget` {"left": n} caps the
    translation calls of a whole run; past it a field is left untranslated with a note.
    `say(language)`, when given, is told before each call to the translation agent."""
    out = {}
    for key, rec in recs.items():
        lang = rec.get("language", "en")
        if lang == "en":
            continue
        texts = {fid: f["value"] for fid, (kind, f) in _fields(rec).items()
                 if kind in ("prose", "stated") and isinstance(f["value"], str) and f["value"]}
        for n, pf in _pitch_fields(rec).items():
            for fid, (kind, f) in pf.items():
                if kind == "prose" and f["value"]:
                    texts[f"pitch.{n}.{fid}"] = f["value"]
        if not texts:
            continue
        if budget is not None and budget["left"] <= 0:
            out.update({(key, fid): (None, "not translated: call cap") for fid in texts})
            continue
        if budget is not None:
            budget["left"] -= 1
            budget["used"] = budget.get("used", 0) + 1
        if say:
            say(lang)
        try:
            got = TRANSLATE(lang, [{"id": k, "text": v} for k, v in texts.items()])
        except Exception as e:  # no translation is better than a wrong one
            got, err = {}, f"translation failed: {type(e).__name__}"
        else:
            err = "translation missing"
        for fid, orig in texts.items():
            eng = got.get(fid)
            if eng is None:
                out[(key, fid)] = (None, err)
                continue
            missing = check_translation(orig, eng, lang)
            out[(key, fid)] = ((None, f"translation discarded: numbers or grades changed (missing {', '.join(missing)})")
                               if missing else (eng, None))
            # descent text: the English must state exactly the original's counts, lengths and
            # directions, with nothing added; otherwise the original is shown alone
            wrong = [] if missing or not protects_original(fid, orig) else aidcheck.descent_problems(orig, eng, lang)
            if wrong:
                out[(key, fid)] = (None, "translation discarded: descent " + "; ".join(wrong))
    return out


def derived_pitch_count_candidate(key: str, rec: dict) -> dict | None:
    """A `pitch_count` candidate counted in code from the record's listed pitches, when the
    source states no total and lists exactly pitches 1..n (extract.derived_pitch_count).
    Marked `derived`; its evidence is the listed pitches' own evidence. Never descent."""
    if rec.get("pitch_count"):
        return None
    n = extract.derived_pitch_count(rec.get("pitches"))
    if n is None:
        return None
    ev = []
    for p in sorted(rec["pitches"], key=lambda p: p["number"]):
        for f in ("grade", "length", "description"):
            if p.get(f) and p[f].get("evidence"):
                ev.append(p[f]["evidence"][0])
                break
    return {"record": key, "value": n, "original": {"value": n, "pitches": list(range(1, n + 1)), "evidence": ev},
            "english": None, "ladder": None, "approx_uk_tech": None, "english_note": None,
            "derived": True,
            "derived_note": f"counted from the {n} pitches the source lists; the source states no total"}


def _pick(values) -> str | None:
    vals = [v for v in values if v]
    return Counter(vals).most_common(1)[0][0] if vals else None


def labels(members: dict) -> dict:
    """What code can say about a route for filtering, from its sources' own words. Never a
    source statement: every entry carries the record and the words it came from, and
    `how` says whether it names a word of the source ("words"), a database's coded value
    ("site value") or is worked out by a rule ("derived")."""
    from research import climbtypes
    from research import terrain
    out = {"kinds": [], "forms": [], "rocks": [], "protection_style": [], "aspects": [], "hazards": [], "terrain": [],
           "warnings": [],
           "length_m": None, "pitches": None}
    lengths, counts = [], []

    def add(family, code, key, how, words):
        if not any(x["code"] == code and x["record"] == key for x in out[family]):
            out[family].append({"code": code, "record": key, "how": how, "words": words})
    for key, rec in members.items():
        site = rec.get("source")
        ct = (rec.get("climbing_type") or {}).get("value")
        if ct:
            coded = climbtypes.from_site(site, "climbing_outdoor_type", ct)
            for code in coded:
                add("forms" if climbtypes.is_form(code) else "kinds", code, key, "site value", [str(ct)])
            if not coded:
                for code in climbtypes.kinds_of(ct):
                    add("kinds", code, key, "words", [str(ct)])
                for code in climbtypes.forms_of(ct):
                    add("forms", code, key, "words", [str(ct)])
        rt = (rec.get("rock_type") or {}).get("value")
        for code in climbtypes.rocks_of(rt) if rt else []:
            add("rocks", code, key, "words", [str(rt)])
        prot = rec.get("protection") or {}
        said = " . ".join(str(f.get("value")) for part in ("style", "fixed_gear", "belays") for f in prot.get(part) or [])
        style = climbtypes.protection_style((rec.get("gear") or {}).get("value") or "", said)
        if style:
            words = style["rack_words"] + style["fixed_words"] + style.get("partly_words", [])
            add("protection_style", style["value"], key, "derived", words)
            k = climbtypes.kind_from_protection(style)
            if k and not any(x["code"] == "trad" and x["record"] == key for x in out["kinds"]):
                add("kinds", "trad", key, "derived", k["derived_from"])
        for part, family in (("aspect", "aspects"), ("hazards", "hazards"), ("seepage", "hazards"), ("tide", "hazards")):
            for f in (rec.get("conditions") or {}).get(part) or []:
                for t in f.get("tags") or []:
                    add(family, t["value"], key, "words", [t["keyword"]])
        for f in (rec.get("conditions") or {}).get("warnings") or []:     # a mark on the route wherever it is listed
            out["warnings"].append({"code": "warning", "record": key, "how": "words", "words": [str(f.get("value"))[:200]]})
        # the shape of the rock, from the words of the route's and each pitch's description
        for where, d in [(None, rec.get("description"))] + [(p.get("number"), p.get("description")) for p in rec.get("pitches") or []]:
            for t in terrain.tags((d or {}).get("value"), rec.get("language")):
                if not any(x["code"] == t["value"] and x["record"] == key and x.get("pitch") == where for x in out["terrain"]):
                    out["terrain"].append({"code": t["value"], "record": key, "how": "words", "words": [t["keyword"]],
                                           **({"pitch": where} if where is not None else {}),
                                           **({"proposed": True} if t.get("proposed") else {})})
        m = match.metres((rec.get("length") or {}).get("value"))
        if m is not None:
            lengths.append(m)
        n = (rec.get("pitch_count") or {}).get("value")
        n = n if n is not None else extract_derived_count(rec)
        if n is not None:
            counts.append(n)
    out["length_m"] = max(lengths) if lengths else None
    out["pitches"] = max(counts) if counts else None
    return out


def extract_derived_count(rec: dict):
    from research.stages.extract import derived_pitch_count
    return derived_pitch_count(rec.get("pitches"))


def build(rid: str, group: dict, recs: dict, model=None, crag_map: dict | None = None,
          budget: dict | None = None, marker=None, placed: str | None = None, say=None) -> dict:
    """`placed`: the crag a person picked for this route when no source states one
    (review.place_crag). A crag a source states always comes first. `say`: see _translations."""
    members = {k: recs[k] for k in group["records"] if k in recs}
    tr = _translations(members, model, budget, say)
    by_field: dict[str, tuple[str, list]] = {}
    by_pitch: dict[int, dict[str, tuple[str, list]]] = {}
    for key, rec in members.items():
        lang = rec.get("language", "en")
        english_of = {fid: v for (k, fid), v in tr.items() if k == key}
        for fid, (kind, native) in _fields(rec).items():
            cand = _candidate(key, fid, kind, native, lang, english_of)
            if kind == "stated":   # renumber across the draft: one field per source statement
                head = fid.rsplit(".", 1)[0]
                fid = f"{head}.{1 + sum(1 for f in by_field if f.startswith(head + '.'))}"
            by_field.setdefault(fid, (kind, []))[1].append(cand)
        counted = derived_pitch_count_candidate(key, rec)
        if counted:   # no stated total: a count worked out in code, marked derived
            by_field.setdefault("pitch_count", ("int", []))[1].append(counted)
        for n, pf in _pitch_fields(rec).items():
            pe = {fid[len(f"pitch.{n}."):]: v for fid, v in english_of.items() if fid.startswith(f"pitch.{n}.")}
            for fid, (kind, native) in pf.items():
                by_pitch.setdefault(n, {}).setdefault(fid, (kind, []))[1].append(
                    _candidate(key, fid, kind, native, lang, pe))
    # what was known about each value's source when the draft was written (research/sources.py);
    # informational only: it changes no suggestion and nothing in the descent section
    marker = marker or sources.Marker(rid)
    for _kind, cands in [*by_field.values(), *(v for pf in by_pitch.values() for v in pf.values())]:
        for c in cands:
            c["source_check"] = marker.for_record(c["record"], members.get(c["record"]))
    fields = {fid: draft_field(fid, kind, cands) for fid, (kind, cands) in by_field.items()}
    pitches = [{"number": n, "fields": {fid: draft_field(fid, kind, c) for fid, (kind, c) in pf.items()}}
               for n, pf in sorted(by_pitch.items())]
    names = crag_names(rid) if crag_map is None else crag_map
    crag = _pick(names.get(c, (c,))[0] for c in (match._v(r.get("crag")) for r in members.values()) if c) \
        or (names.get(placed, (placed,))[0] if placed else None) or UNKNOWN_CRAG
    route = _pick(match._v(r.get("name")) for r in members.values()) or "unknown-route"
    doc = {"research_id": rid, "crag": crag, "route": route,
           "match_group": match._gkey(rid, group["id"]), "fields": fields, "pitches": pitches,
           "labels": labels(members),
           # every source's linked pictures, per source and place: no decision, never a best one
           "pictures": [p for key, rec in members.items() for p in picture_links(key, rec)]}
    if crag in names:
        doc["crag_group"], doc["crag_alternates"] = names[crag][2], list(names[crag][1])
    return doc


def _main_name(names: list[str], counts: Counter) -> str:
    """The name most records use; mixed case before ALL CAPS; then the shortest."""
    return sorted(names, key=lambda n: (-counts[n], n.isupper(), len(n), n))[0]


def crag_names(rid: str, recs: dict | None = None) -> dict:
    """{crag name: (main name, (other names...), crag group key)} for every name in a
    crag group a human CONFIRMED. Proposed and rejected crag groups are ignored. A group
    whose main name a person picked (`main`, review.same_crag) comes last, so it wins."""
    out = {}
    groups = [(k, store.read_json(k)) for k in match._crag_current(rid)]
    groups.sort(key=lambda kg: (bool(kg[1].get("main")), kg[1].get("decided_at") or ""))
    for k, g in groups:
        if g.get("kind") != "crag" or g.get("state") != "confirmed":
            continue
        if g.get("main") in g["crags"]:
            main = g["main"]
        else:
            recs = extract.current_records(rid) if recs is None else recs
            counts = Counter(match._v(recs[r].get("crag")) for r in g["records"] if r in recs)
            main = _main_name(list(g["crags"]), counts)
        alts = tuple(sorted(n for n in g["crags"] if n != main))
        for n in g["crags"]:
            out[n] = (main, alts, k)
    return out


def _draft_key(rid, crag, route) -> str:
    return f"{ids.research_prefix(rid)}/draft/{ids.slug(crag)}/{ids.slug(route)}.json"


def is_draft_key(key: str) -> bool:
    """A draft is draft/<crag>/<route>.json. Beside it sit review files that are not drafts:
    <route>.decisions.json, <route>.decisions-v<n>.json, <route>.suggestions.jsonl, sidecars."""
    parts = key.split("/draft/", 1)
    if len(parts) != 2 or parts[1].count("/") != 1 or not key.endswith(".json"):
        return False
    name = parts[1].split("/")[1][:-5]
    return "." not in name


def draft_keys(research_id: str) -> list[str]:
    """Every draft of a research (never decisions, frozen decisions or suggestions)."""
    return [k for k in store.list_keys(f"{ids.research_prefix(research_id)}/draft") if is_draft_key(k)]


def _needs_translation(rec: dict) -> bool:
    if rec.get("language", "en") == "en":
        return False
    if any(kind in ("prose", "stated") and isinstance(f["value"], str) and f["value"] for kind, f in _fields(rec).values()):
        return True
    return any(kind == "prose" and f["value"] for pf in _pitch_fields(rec).values() for kind, f in pf.values())


@action("normalise.run", stage="normalise", summary="Write a draft for every confirmed or hand-mapped group and every single-source route",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}, "model": {"type": "string"},
                               "ungated": {"type": "boolean", "description": "translate although the translation agent has not passed its test-split eval; drafts with translations are stamped gate=ungated"},
                               "max_translation_calls": {"type": "integer", "minimum": 0, "description": "cap on translation agent calls this run; past it fields stay untranslated with a note"}}})
def run(actor, research_id, model=None, ungated=False, max_translation_calls=None):
    try:
        return _run(actor, research_id, model, ungated, max_translation_calls)
    finally:
        progress.clear(research_id, "normalise")     # what it was doing is shown only while it runs


# the languages the run card names in words; any other shows its code
LANGUAGE_NAMES = {"it": "Italian", "de": "German", "fr": "French", "es": "Spanish", "ca": "Catalan",
                  "pt": "Portuguese", "sl": "Slovenian", "hr": "Croatian", "cs": "Czech", "pl": "Polish",
                  "nl": "Dutch", "el": "Greek", "ga": "Irish", "en": "English"}


def _run(actor, research_id, model, ungated, max_translation_calls):
    rid = research_id
    progress.say(rid, "normalise", "Starting: following groups to the latest reading of each page")
    remapped = match.remap(rid, actor)     # groups follow re-extracted pages before drafts are built
    progress.say(rid, "normalise", "Loading the records")
    recs = extract.current_records(rid)   # the latest extraction of each page only
    budget = None if max_translation_calls is None else {"left": max_translation_calls, "used": 0}
    groups = [store.read_json(k) for k in match._current(rid)]
    groups = [g for g in groups if g["state"] in ("confirmed", "manual", "single")]
    translating = [g for g in groups if any(_needs_translation(recs[k]) for k in g["records"] if k in recs)]
    g_ = gate.check("translation", ungated) if translating else None
    run_id = lineage.start_run(rid, "normalise", actor, {"groups": len(groups), "gate": g_})
    names = crag_names(rid, recs)
    marker = sources.Marker(rid)
    before = {}  # match group key -> draft keys already written for it
    for k in draft_keys(rid):
        before.setdefault(store.read_json(k).get("match_group"), []).append(k)
    written, taken, moved, conflicts = [], {}, [], []
    for i, g in enumerate(groups):
        name = next((match._v(recs[k].get("name")) for k in g["records"] if k in recs), None)
        progress.say(rid, "normalise", "Writing drafts", done=i, total=len(groups), detail=name)

        def say(lang, i=i, name=name):
            progress.say(rid, "normalise", "Translating", done=i, total=len(groups),
                         detail=f"{name}: {LANGUAGE_NAMES.get(lang, lang)} into English")
        doc = build(rid, g, recs, model, crag_map=names, budget=budget, marker=marker,
                    placed=placed_crag(before.get(match._gkey(rid, g["id"]), [])), say=say)
        progress.say(rid, "normalise", "Writing drafts", done=i, total=len(groups), detail=doc["route"])
        key = _draft_key(rid, doc["crag"], doc["route"])
        if key in taken and taken[key] != g["id"]:  # same name, other route: keep both
            key = key[:-5] + f"-{g['id'][2:8]}.json"
        old = [k for k in before.get(match._gkey(rid, g["id"]), []) if k != key and k not in taken]
        if old and _review_files(old[0]):
            clash = _review_files(key)
            if clash:  # never overwrite review work at the target: stay put and report
                conflicts.append({"draft": old[0], "target": key, "existing": clash})
                key = old[0]
                old = []
        taken[key] = g["id"]
        validate("draft", doc)
        derived = [match._gkey(rid, g["id"])] + sorted(k for k in g["records"] if k in recs)
        if doc.get("crag_group"):
            derived.append(doc["crag_group"])
        lineage.write_json(key, doc, research_id=rid, run=run_id, stage="normalise", actor=actor,
                           derived_from=derived, gate=g_ if g in translating else None)
        for o in old:
            moved.append(_move_review(rid, o, key, run_id, actor, doc.get("crag_group")))
        written.append(key)
    progress.say(rid, "normalise", "Finishing: counting discarded translations and asking sites for labels")
    flagged = sum(1 for k in written for f in store.read_json(k)["fields"].values()
                  for c in f["candidates"] if (c.get("english_note") or "").startswith("translation discarded"))
    from research.stages import labels   # rule 2: ask for labels from big unmeasured sites (asks only)
    asked = labels.check(rid, actor, table=marker.table, counts=labels.domain_counts(rid))
    return {"research_id": rid, "run": run_id, "gate": g_, "drafts": written, "translations_discarded": flagged,
            "remap": remapped, "translation_calls": budget["used"] if budget else None,
            "moved": moved, "move_conflicts": conflicts, "label_requests": asked["created"]}


def placed_crag(draft_keys_: list[str]) -> str | None:
    """The crag a person picked for a route no source places (decisions `crag_placement`)."""
    for k in draft_keys_:
        dk = k[:-5] + ".decisions.json"
        p = store.read_json(dk).get("crag_placement") if store.exists(dk) else None
        if p and p.get("choice") == "picked" and p.get("crag"):
            return p["crag"]
    return None


def move_draft(rid: str, old_key: str, crag: str, actor: dict, run_id: str, *, crag_group: str | None = None,
               alternates: list[str] | None = None) -> dict:
    """Move one draft to the folder of `crag` (a person's answer: placing.py), the way a
    confirmed crag group moves it: the draft is written there with its own lineage, its
    review files go with it (_move_review), and so does its safety check (it is checked by
    content). A name already taken in that folder gets the match group's id on the end."""
    doc = store.read_json(old_key)
    doc["crag"] = crag
    if crag_group:
        doc["crag_group"] = crag_group
        doc["crag_alternates"] = sorted(alternates or [])
        env = doc.get("lineage") or {}
        if crag_group not in env.get("derived_from", []):
            env["derived_from"] = [*env.get("derived_from", []), crag_group]
    route = old_key.rsplit("/", 1)[1][:-5]
    key = _draft_key(rid, crag, route)
    if key == old_key:
        store.write_json(key, doc)
        return {"from": old_key, "to": key, "files": []}
    if store.exists(key) or _review_files(key):
        gid = (doc.get("match_group") or "").rsplit("/", 1)[-1].removesuffix(".json")
        key = key[:-5] + f"-{gid[2:8] or 'moved'}.json"
        if store.exists(key) or _review_files(key):
            raise FileExistsError(f"a draft already sits at {key}: nothing moved")
    validate("draft", doc)
    store.write_json(key, doc, overwrite=False)
    entry = _move_review(rid, old_key, key, run_id, actor, crag_group)
    vbase = f"{ids.research_prefix(rid)}/verify/"
    for suffix in (".json", ".decisions.json"):   # the safety check goes with the draft
        a, b = old_key.replace("/draft/", "/verify/", 1)[:-5] + suffix, key.replace("/draft/", "/verify/", 1)[:-5] + suffix
        if a.startswith(vbase) and store.exists(a) and not store.exists(b):
            store.write_bytes(b, store.read_bytes(a), overwrite=False)
            store.delete(a)
    return entry


def _review_files(draft_key: str) -> list[str]:
    """The review files beside one draft: decisions, frozen decisions, suggestions."""
    base = draft_key[:-5]
    folder, stem = base.rsplit("/", 1)
    return [k for k in store.list_keys(folder)
            if k.startswith(base + ".") and not k.endswith(lineage.SIDECAR)
            and re.fullmatch(re.escape(stem) + r"\.(decisions(-v\d+)?\.json|suggestions\.jsonl)", k.rsplit("/", 1)[1])]


def _move_review(rid, old_key, new_key, run_id, actor, crag_group) -> dict:
    """Move one draft's review files to its new folder and remove the old draft."""
    files = []
    for k in _review_files(old_key):
        target = new_key[:-5] + k[len(old_key) - 5:]
        if k.endswith(".decisions.json"):
            dec = store.read_json(k)
            dec["draft"] = new_key
            dec.setdefault("history", []).append({"at": lineage.now(), "actor": actor, "op": "move",
                                                  "target": f"{old_key} -> {new_key}"})
            store.write_json(target, dec, overwrite=False)   # keeps its own lineage envelope
        else:
            store.write_bytes(target, store.read_bytes(k), overwrite=False)
        if store.exists(k + lineage.SIDECAR):
            store.write_bytes(target + lineage.SIDECAR, store.read_bytes(k + lineage.SIDECAR), overwrite=False)
            store.delete(k + lineage.SIDECAR)
        store.delete(k)
        files.append({"from": k, "to": target})
    store.delete(old_key)
    entry = {"at": lineage.now(), "run": run_id, "actor": actor, "from": old_key, "to": new_key,
             "crag_group": crag_group, "files": files}
    store.append_jsonl(f"{ids.research_prefix(rid)}/draft/_moves.jsonl", entry)
    return entry


@action("draft.get", stage="normalise", summary="Read one draft by key, or list the drafts",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}, "key": {"type": "string"}}})
def get(actor, research_id, key=None):
    prefix = f"{ids.research_prefix(research_id)}/draft/"
    if key is None:
        return {"research_id": research_id, "drafts": draft_keys(research_id)}
    if not key.startswith(prefix):
        key = prefix + key
    return {"research_id": research_id, "key": key, "draft": store.read_json(key)}

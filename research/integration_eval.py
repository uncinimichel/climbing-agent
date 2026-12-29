"""The scored end-to-end check (spec: "Evals: a hard gate", end-to-end gold).

    python -m research.integration_eval <climb-id> [<climb-id> ...] [--actor-kind agent]
        [--place QUERY ...] [--alt-name NAME ...] [--score-only RESEARCH_ID] [--gold-only]

For each climb of the owner's hand-written site data (a trusted record, read from
$MULTIPITCH_CLIMBS_DIR, default ~/dev/multi-pitch/website/data/climbs/<id>.json):

1. Gold. The trusted record becomes checkable facts (name, crag, grade + system, length,
   pitch count, per-pitch length and grade where the pitch titles state them, approach
   time, descent facts, first ascensionists if stated). Each fact keeps the sentence or
   field it came from. The gold is written ONLY to the git-ignored data root:
   _gold/integration/<id>.json. Nothing from a trusted record is kept in tracked files.
2. Pipeline, as an agent actor through `dispatch` only: brief.open (3 km), roster.build
   (default sources, legacy off so the climb's own curated record cannot answer),
   survey.run (agent search backend; SerpAPI is disabled for the whole run), leads
   (multi-pitch.com leads rejected; allowed, relevant leads approved), capture.run
   (single pages, no searches, pictures off so every request is a page),
   extract.run page by page, match.run, normalise.run. Closed gates run ungated=true.
   Limits per climb are LIMITS; a stage that hits one stops and scoring goes on.
3. Score, without human decisions: source coverage of each gold fact
   (agreed / same value, system not stated / conflict / missing), descent in its own table (only exact numbers are
   judged; wording is left to a human), extras, pipeline health.
4. Report: _evals/integration/<id>-<date>.md (+ .json), and summary-<date>.md.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
from pathlib import Path

from research import grades
from research.core import agents, gate, ids, store
from research.core.actions import dispatch

LIMITS = {"page_fetches": 25, "pages_per_site": 5, "extract_calls": 80, "match_calls": 20,
          "translate_calls": 20, "max_leads": 25}
RADIUS_KM = 3
EXCLUDED_DOMAINS = ("multi-pitch.com",)
SURVEY_LENSES = ["crags", "forums"]
SURVEY_NUM = 8
ACTOR = {"kind": "agent", "name": "integration-eval"}
GOLD_PREFIX = "_gold/integration"
EVAL_PREFIX = "_evals/integration"
APPROVE_KINDS = ("website", "search_result")


COPY = "_gold/multi-pitch-site/website/data/climbs"     # the online app has no checkout of the site: a copy in the store


def records_dir() -> Path:
    own = Path(os.environ.get("MULTIPITCH_CLIMBS_DIR")
                or Path.home() / "dev" / "multi-pitch" / "website" / "data" / "climbs")
    copy = store.root() / COPY
    return copy if not own.is_dir() and copy.is_dir() else own


def _match():
    from research.stages import match
    return match


# ================================================================== gold

def strip_html(s: str | None) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s or "", flags=re.I)
    s = re.sub(r"</(p|strong|div|li|h\d)>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return "\n".join(re.sub(r"[ \t ]+", " ", ln).strip() for ln in s.splitlines()).strip()


def sentences(text: str) -> list[str]:
    out = []
    for para in (text or "").split("\n"):
        out += [x.strip() for x in re.split(r"(?<=[.!?])\s+", para) if x.strip()]
    return out


_PITCH = re.compile(r"^Pitch\s+(\d+)(?:\s*\((\d+)\s+of\s+[^)]*\))?\s*[–—-]\s*(?:(\d+(?:\.\d+)?)\s*m)?\s*"
                    r"((?:[IVX]+[+-]?)|(?:\d[abc]\+?))?\s*$", re.I)


def parse_pitches(pitch_html: str, grade_system: str | None) -> list[dict]:
    """Pitch titles (<strong class="pitch-title">) as {number, alt_number, length_m, grade,
    quote}. Only what a title states plainly; anything else is skipped."""
    out = []
    for raw in re.findall(r'<strong[^>]*class="[^"]*pitch-title[^"]*"[^>]*>(.*?)</strong>', pitch_html or "", re.S | re.I):
        title = re.sub(r"\s+", " ", strip_html(raw)).strip()
        m = _PITCH.match(title)
        if not m:
            continue
        out.append({"number": int(m.group(1)), "alt_number": int(m.group(2)) if m.group(2) else None,
                    "length_m": float(m.group(3)) if m.group(3) else None,
                    "grade": m.group(4) or None, "system": grade_system if m.group(4) else None,
                    "quote": title})
    return out


DESCENT_RE = re.compile(r"abseil|rappel|\bdescen|\bwalk(?:ing)?'? off|'walk' off|down ?climb|scrambl\w* off", re.I)
_COUNT_RANGE = [re.compile(r"between\s+(\d+)\s+and\s+(\d+)\s+abseils", re.I),
                re.compile(r"as few as\s+(\d+)\s+abseils?\s+or as many as\s+(\d+)", re.I)]
_COUNT_ONE = re.compile(r"(?<![\d.])(\d+)\s+(or more\s+)?abseils\b", re.I)
_ABSEIL_LEN = re.compile(r"(\d+)\s?m\s+abseil", re.I)
_ROPE = re.compile(r"(\d+)\s?m(?:\s+or more)?\s+ropes?\b", re.I)


def parse_descent(cd: dict) -> list[dict]:
    """Descent facts stated in the record: methods, abseil counts, abseil and rope lengths,
    and the descent sentences. Conservative: numbers written as words are not read."""
    sents = []
    for field in ("intro", "approach", "pitchInfo"):
        for s in sentences(strip_html(cd.get(field))):
            if DESCENT_RE.search(s):
                sents.append((field, s))
    facts = []
    methods = {}
    if cd.get("abseil") in (True, 1, "1", "true"):
        methods.setdefault("abseil", "climbData.abseil = true")
    for f, s in sents:
        low = s.lower()
        if re.search(r"abseil|rappel", low):
            methods.setdefault("abseil", s)
        if re.search(r"walk(?:ing)?'? off|'walk' off|walk back|hike back", low):
            methods.setdefault("walk_off", s)
        if re.search(r"scrambl\w* off|down ?climb", low):
            methods.setdefault("scramble", s)
    if methods:
        facts.append({"id": "descent.method", "kind": "method", "value": sorted(methods),
                      "quote": " | ".join(dict.fromkeys(methods.values()))})
    counts, lens, ropes = {}, {}, {}
    for f, s in sents:
        spans = []
        for rx in _COUNT_RANGE:
            for m in rx.finditer(s):
                counts.setdefault((int(m.group(1)), int(m.group(2))), s)
                spans.append(m.span())
        for m in _COUNT_ONE.finditer(s):
            if any(a <= m.start() < b for a, b in spans):
                continue
            n = int(m.group(1))
            counts.setdefault((n, None) if m.group(2) else (n, n), s)
        for m in _ABSEIL_LEN.finditer(s):
            lens.setdefault(float(m.group(1)), s)
        for m in _ROPE.finditer(s):
            ropes.setdefault(float(m.group(1)), s)
    for (lo, hi), s in counts.items():
        facts.append({"id": f"descent.abseil_count.{lo}-{hi if hi else 'more'}", "kind": "abseil_count",
                      "value": {"min": lo, "max": hi}, "quote": s})
    for v, s in lens.items():
        facts.append({"id": f"descent.abseil_length.{v:g}", "kind": "abseil_length", "value": v, "quote": s})
    for v, s in ropes.items():
        facts.append({"id": f"descent.rope_length.{v:g}", "kind": "rope_length", "value": v, "quote": s})
    if sents:
        facts.append({"id": "descent.text", "kind": "text", "value": [s for _, s in sents],
                      "quote": " | ".join(s for _, s in sents)})
    return facts


_FA = re.compile(r"first (?:ascen[dt]\w*|climbed)[^.]*?\bby\s+([^.;(]+)", re.I)


def build_gold(record: dict, alt_names=()) -> dict:
    """Trusted record (the site JSON) -> gold facts. Pure."""
    cd = record.get("climbData", record)
    facts = []

    def add(fid, kind, value, quote, **extra):
        if value not in (None, "", [], 0):
            facts.append({"id": fid, "kind": kind, "value": value, "quote": quote, **extra})

    names = [cd.get("routeName")] + [n for n in alt_names if n]
    title = ((record.get("topoData") or {}).get("title") or "")
    m = re.match(r"^[^>]*>\s*(.+?)\s*\|", title)
    if m and m.group(1) not in names:
        names.append(m.group(1))
    names = [n for n in dict.fromkeys(names) if n]
    add("route_name", "name", names, f"climbData.routeName = {cd.get('routeName')!r}")
    add("crag", "crag", cd.get("cliff"), f"climbData.cliff = {cd.get('cliff')!r}")
    if cd.get("originalGrade"):
        add("grade", "grade", {"value": str(cd["originalGrade"]), "system": cd.get("gradeSys")},
            f"climbData.originalGrade = {cd['originalGrade']!r}, gradeSys = {cd.get('gradeSys')!r}")
    if isinstance(cd.get("length"), (int, float)):
        add("length", "length_m", float(cd["length"]), f"climbData.length = {cd['length']}")
    if isinstance(cd.get("pitches"), int):
        add("pitch_count", "int", cd["pitches"], f"climbData.pitches = {cd['pitches']}")
    pitches = parse_pitches(cd.get("pitchInfo") or "", cd.get("gradeSys"))
    for p in pitches:
        add(f"pitch.{p['number']}.length", "pitch_length", p["length_m"], p["quote"],
            pitch=p["number"], alt_pitch=p["alt_number"])
        if p["grade"]:
            add(f"pitch.{p['number']}.grade", "pitch_grade", {"value": p["grade"], "system": p["system"]},
                p["quote"], pitch=p["number"], alt_pitch=p["alt_number"])
    if isinstance(cd.get("approachTime"), (int, float)) and cd["approachTime"] > 0:
        add("approach_time", "minutes", float(cd["approachTime"]),
            f"climbData.approachTime = {cd['approachTime']} (minutes)")
    for field in ("intro", "pitchInfo", "approach"):
        for s in sentences(strip_html(cd.get(field))):
            fm = _FA.search(s)
            if fm:
                add("first_ascent", "first_ascent", fm.group(1).strip(), s)
                break
    lat = lon = None
    try:
        lat, lon = (float(x) for x in str(cd.get("geoLocation") or "").split(","))
    except ValueError:
        pass
    return {"climb_id": cd.get("id"), "route": cd.get("routeName"), "crag": cd.get("cliff"),
            "names": names, "point": [lat, lon] if lat is not None else None,
            "county": cd.get("county"), "facts": facts, "descent": parse_descent(cd),
            "pitch_alt_numbering": any(p["alt_number"] for p in pitches)}


def load_trusted(climb_id) -> dict:
    p = records_dir() / f"{climb_id}.json"
    return json.loads(p.read_text())


# ================================================================== value helpers

def _v(f):
    return f.get("value") if isinstance(f, dict) else None


def _methods(d: dict) -> list[dict]:
    """A record's ways down: the list the reader fills (descent.methods), or the single
    category older records hold (descent.method)."""
    return [m for m in d.get("methods") or [] if isinstance(m, dict)] or ([d["method"]] if d.get("method") else [])


def _method_name(m: dict):
    """The category when an explicit keyword tagged the words, else the page's words."""
    tag = m.get("tag")
    return (tag.get("value") if isinstance(tag, dict) else tag) or _v(m)


def _ev(f) -> tuple[str | None, str | None]:
    ev = ((f or {}).get("evidence") or [{}])[0]
    return ev.get("quote"), ev.get("capture")


CRAG_SYN = {"towers": "tower", "torri": "tower", "torre": "tower", "turm": "tower", "turme": "tower",
            "tuerme": "tower", "tours": "tower", "tour": "tower", "torres": "tower"}
CRAG_GENERIC = {"tower", "cima", "punta", "monte", "mount", "sass", "piz", "gruppo", "group", "massif"}


def crag_tokens(name) -> set[str]:
    m = _match()
    return {CRAG_SYN.get(t, t) for t in m.name_tokens(name)} - CRAG_GENERIC


def same_crag(a, b) -> bool:
    m = _match()
    ta, tb = crag_tokens(a), crag_tokens(b)
    return bool(ta & tb) or m.name_similarity(a, b) >= 0.85


def name_hit(names, name) -> float:
    m = _match()
    return max((m.name_similarity(n, name) for n in names), default=0.0)


_HOURS = r"(?:h|hrs?|hours?|ore|ora|std\.?|stunden?|heures?)\b"
_MINS = r"(?:min\.?|mins|minutes?|minuti|minuten|')"


def minutes_ranges(text: str | None) -> list[tuple[float, float]]:
    """Durations written in text as minute ranges [(lo, hi)]. Unparsed text gives []."""
    t = (text or "").lower().replace(",", ".")
    out, spans = [], []

    def take(rx, fn):
        for m in re.finditer(rx, t):
            if any(a < m.end() and m.start() < b for a, b in spans):
                continue
            spans.append(m.span())
            out.append(fn(m))
    take(r"(\d+)\s*(?::|h)\s*(\d{2})\b(?:\s*" + _MINS + r"|\s*" + _HOURS + r")?",
         lambda m: (int(m.group(1)) * 60 + int(m.group(2)),) * 2)
    take(r"(\d+(?:\.\d+)?)\s*(?:-|–|to|bis|a|/)\s*(\d+(?:\.\d+)?)\s*" + _HOURS,
         lambda m: (float(m.group(1)) * 60, float(m.group(2)) * 60))
    take(r"(\d+(?:\.\d+)?)\s*(?:-|–|to|bis|a|/)\s*(\d+(?:\.\d+)?)\s*" + _MINS,
         lambda m: (float(m.group(1)), float(m.group(2))))
    take(r"(\d+(?:\.\d+)?)\s*" + _HOURS, lambda m: (float(m.group(1)) * 60,) * 2)
    take(r"(\d+(?:\.\d+)?)\s*" + _MINS, lambda m: (float(m.group(1)),) * 2)
    return out


# ================================================================== scoring

def _cand(key, rec, field, display, **extra) -> dict:
    q, cap = _ev(field)
    return {"record": key, "source": rec.get("source"), "url": rec.get("source_url"), "value": display,
            "quote": q, "capture": cap, **extra}


def _grade_display(g) -> str:
    return f"{g.get('value')} ({g.get('system') or 'no system'})" if isinstance(g, dict) else str(g)


def _grade_same(gold, src) -> tuple[bool, float | None]:
    gp = grades.position_of(gold)
    sp = grades.position_of(src) if isinstance(src, dict) else None
    return (gp is not None and sp is not None and abs(gp - sp) < 0.17), sp


UNSTATED = "same value, system not stated"
VERDICTS = ("agreed", UNSTATED, "conflict", "missing")


def _grade_unstated(gold, src) -> bool:
    """The source prints the very grade of the trusted record and names no system for it
    (Michel, accepted 2026-12-07). Nothing is inferred: "4+" is not "IV+", and a grade
    whose system the source does name is never excused by this."""
    if not isinstance(gold, dict) or not isinstance(src, dict) or src.get("system"):
        return False
    norm = lambda v: re.sub(r"\s+", "", str(v or "")).casefold()
    return bool(norm(gold.get("value"))) and norm(gold.get("value")) == norm(src.get("value"))


# Differences between the trusted record and the sources that a person has judged on the
# decisions screen: {climb id: (proposal id, the facts it covers)}. The verdict stays as it
# is; the row is marked, and no agent is tuned towards it.
JUDGED = {26: ("e2e-26-differences", ("pitch.3.length", "pitch.5.length", "length"))}


def judged_marks(climb_id) -> dict[str, str]:
    """{fact id: what the person decided} for this climb, from the decisions screen."""
    from research import proposals
    try:
        pid, facts = JUDGED[int(climb_id)]
    except (KeyError, TypeError, ValueError):
        return {}
    d = next((c["decision"] for c in proposals.changes()["changes"] if c["id"] == pid), None) or {}
    word = {"accept": "the sources are right; the trusted record is to be corrected by its owner",
            "reject": "the trusted record stands; a known difference"}.get(d.get("decision"))
    who = (d.get("actor") or {}).get("name") or "a person"
    return {f: f"judged by {who} on {str(d.get('at'))[:10]}: {word}" for f in facts} if word else {}


def _source_pitches(rec, fact):
    want = {fact.get("pitch"), fact.get("alt_pitch")} - {None}
    for p in rec.get("pitches") or []:
        if p.get("number") in want:
            via = "alt numbering" if p["number"] == fact.get("alt_pitch") and p["number"] != fact.get("pitch") else None
            yield p, via


def score_fact(fact: dict, recs: dict) -> dict:
    """One gold fact against the records -> verdict agreed | conflict | missing."""
    m = _match()
    k = fact["kind"]
    agree, other, unstated = [], [], []
    for key, rec in recs.items():
        if k == "name":
            f = rec.get("name")
            if _v(f):
                sim = name_hit(fact["value"], _v(f))
                (agree if sim >= 0.85 else other).append(_cand(key, rec, f, _v(f), similarity=sim))
        elif k == "crag":
            f = rec.get("crag")
            if _v(f):
                (agree if same_crag(fact["value"], _v(f)) else other).append(_cand(key, rec, f, _v(f)))
        elif k == "grade":
            f = rec.get("grade")
            if _v(f):
                ok, pos = _grade_same(fact["value"], _v(f))
                bucket = agree if ok else unstated if _grade_unstated(fact["value"], _v(f)) else other
                bucket.append(_cand(key, rec, f, _grade_display(_v(f)), ladder=pos))
        elif k == "length_m":
            f = rec.get("length")
            if _v(f):
                mv = m.metres(_v(f))
                c = _cand(key, rec, f, f"{mv:g} m" if mv is not None else str(_v(f)))
                if mv is not None and abs(mv - fact["value"]) <= 0.5:
                    agree.append(c)
                else:
                    c["near"] = mv is not None and abs(mv - fact["value"]) <= 0.1 * fact["value"]
                    other.append(c)
        elif k == "int":
            f = rec.get("pitch_count")
            if _v(f) is not None:
                (agree if _v(f) == fact["value"] else other).append(_cand(key, rec, f, _v(f)))
        elif k == "pitch_length":
            for p, via in _source_pitches(rec, fact):
                f = p.get("length")
                if _v(f):
                    mv = m.metres(_v(f))
                    c = _cand(key, rec, f, f"P{p['number']}: {mv:g} m" if mv is not None else str(_v(f)), via=via)
                    (agree if mv is not None and abs(mv - fact["value"]) <= 0.5 else other).append(c)
        elif k == "pitch_grade":
            for p, via in _source_pitches(rec, fact):
                f = p.get("grade")
                if _v(f):
                    ok, pos = _grade_same(fact["value"], _v(f))
                    c = _cand(key, rec, f, f"P{p['number']}: {_grade_display(_v(f))}", via=via, ladder=pos)
                    (agree if ok else unstated if _grade_unstated(fact["value"], _v(f)) else other).append(c)
        elif k == "minutes":
            f = (rec.get("approach") or {}).get("time")
            if _v(f):
                rng = minutes_ranges(_v(f))
                c = _cand(key, rec, f, _v(f), minutes=rng)
                if any(lo <= fact["value"] <= hi for lo, hi in rng):
                    c["range"] = any(lo != hi for lo, hi in rng)
                    agree.append(c)
                else:
                    other.append(c)
            # Several approaches (decided 2026-12-08): the trusted record gives one time and does
            # not say from where, so a way's time counts only when it is that time. A different
            # time is from another start, or may be: it is never called a conflict.
            for w in (rec.get("approach") or {}).get("ways") or []:
                if _v(w.get("time")):
                    rng = minutes_ranges(_v(w["time"]))
                    if any(lo <= fact["value"] <= hi for lo, hi in rng):
                        c = _cand(key, rec, w["time"], f"{_v(w['time'])} (from {_v(w.get('from')) or 'a start the page does not name'})", minutes=rng)
                        c["range"] = any(lo != hi for lo, hi in rng)
                        agree.append(c)
        elif k == "first_ascent":
            f = rec.get("first_ascent")
            if _v(f):
                (agree if m.name_similarity(fact["value"], _v(f)) >= 0.6 else other).append(_cand(key, rec, f, _v(f)))
    if k == "int" and not agree and not other:
        # No source states the number of pitches: the count code works out from a source's
        # own list of pitches 1..n is used, marked as derived (accepted 2026-12-07). Never
        # for anything in the descent.
        from research.stages import normalise
        for key, rec in recs.items():
            d = normalise.derived_pitch_count_candidate(key, rec)
            if d:
                ev = (d["original"].get("evidence") or [{}])[0]
                c = {"record": key, "source": rec.get("source"), "url": rec.get("source_url"),
                     "value": f"{d['value']} (derived from the pitch list)", "quote": ev.get("quote"),
                     "capture": ev.get("capture"), "derived": True}
                (agree if d["value"] == fact["value"] else other).append(c)
    verdict = "agreed" if agree else UNSTATED if unstated else "conflict" if other else "missing"
    return {"id": fact["id"], "kind": k, "gold": fact["value"], "gold_quote": fact["quote"],
            "verdict": verdict, "agreeing": agree, "unstated": unstated, "others": other}


def score_descent(dfacts: list[dict], recs: dict) -> list[dict]:
    """Descent rows: gold value, every source's statement. Only exact numbers are judged."""
    rows = []
    for fact in dfacts:
        k = fact["kind"]
        srcs = []
        exact = False
        for key, rec in recs.items():
            d = rec.get("descent") or {}
            if not d:
                continue
            if k == "method":
                for m in _methods(d):
                    srcs.append(_cand(key, rec, m, _method_name(m)))
            elif k == "abseil_count" and (d.get("abseil_count") or any(m.get("abseil_count") for m in _methods(d))):
                for holder in [d] + _methods(d):          # the descent's own count, then each way's own
                    if holder.get("abseil_count"):
                        n = _v(holder["abseil_count"])
                        srcs.append(_cand(key, rec, holder["abseil_count"], n))
                        exact |= fact["value"]["min"] == fact["value"]["max"] == n
            elif k == "abseil_length":
                for ab in (d.get("abseils") or []) + [a for m in _methods(d) for a in m.get("abseils") or []]:
                    if ab.get("length"):
                        mv = _match().metres(_v(ab["length"]))
                        srcs.append(_cand(key, rec, ab["length"], f"abseil {ab['number']}: {mv:g} m"))
                        exact |= mv is not None and abs(mv - fact["value"]) < 0.01
            elif k == "rope_length" and (d.get("rope_length") or any(m.get("rope_length") for m in _methods(d))):
                for holder in [d] + _methods(d):
                    if holder.get("rope_length"):
                        mv = _match().metres(_v(holder["rope_length"]))
                        srcs.append(_cand(key, rec, holder["rope_length"], f"{mv:g} m" if mv is not None else "?"))
                        exact |= mv is not None and abs(mv - fact["value"]) < 0.01
            elif k == "text":
                if d.get("text"):
                    srcs.append(_cand(key, rec, d["text"], "text"))
                for st in d.get("steps") or []:
                    srcs.append(_cand(key, rec, st["text"], f"step {st['number']}"))
        verdict = "agreed (exact number)" if exact else ("for a human" if srcs else "missing")
        rows.append({"id": fact["id"], "kind": k, "gold": fact["value"], "gold_quote": fact["quote"],
                     "verdict": verdict, "sources": srcs})
    return rows


def extras(gold: dict, recs: dict) -> list[dict]:
    """Facts the sources state that the trusted record lacks."""
    have = {f["kind"] for f in gold["facts"]}
    gold_methods = set(next((f["value"] for f in gold["descent"] if f["kind"] == "method"), []))
    gold_pitches = next((f["value"] for f in gold["facts"] if f["id"] == "pitch_count"), None)
    out = []
    for key, rec in recs.items():
        def add(what, field, display):
            out.append({"what": what, **_cand(key, rec, field, display)})
        if "first_ascent" not in have and _v(rec.get("first_ascent")):
            add("first ascent", rec["first_ascent"], _v(rec["first_ascent"]))
        for f in ("gear", "sector", "restriction_text", "access_text"):
            if _v(rec.get(f)):
                add(f, rec[f], _v(rec[f])[:120])
        d = rec.get("descent") or {}
        for m in _methods(d):
            if _method_name(m) not in gold_methods:
                add("descent method not in the trusted record", m, _method_name(m))
        for holder in [d] + _methods(d):
            if holder.get("abseil_count") and not any(f["kind"] == "abseil_count" for f in gold["descent"]):
                add("abseil count (trusted record states none as a number)", holder["abseil_count"], _v(holder["abseil_count"]))
        for p in rec.get("pitches") or []:
            if gold_pitches and p["number"] > gold_pitches:
                f = p.get("grade") or p.get("length") or p.get("description")
                if f:
                    add(f"pitch {p['number']} beyond the trusted pitch count", f, str(_v(f))[:80])
        if "minutes" not in have and _v((rec.get("approach") or {}).get("time")):
            add("approach time", rec["approach"]["time"], _v(rec["approach"]["time"]))
    return out


def _title_of(rec: dict) -> str:
    cap = rec.get("capture") or ""
    k = cap.rsplit(".", 1)[0] + ".clean.txt" if "." in cap.rsplit("/", 1)[-1] else None
    if k and store.exists(k):
        first = store.read_bytes(k)[:400].decode("utf-8", "replace").split("\n", 1)[0]
        if first.startswith("Title: "):
            return first[7:].strip()
    return ""


def resolve(gold: dict, recs: dict, groups: list[dict]) -> dict:
    """The pipeline's records for the gold route: by name (within the crag when the name
    is generic), then every member of a multi-record match group touching those."""
    m = _match()
    generic = all(m.is_generic(n) for n in gold["names"])
    by_name = []
    for k, r in recs.items():
        if name_hit(gold["names"], _v(r.get("name"))) < 0.85:
            continue
        if generic and not (_v(r.get("crag")) and same_crag(gold["crag"], _v(r.get("crag")))):
            continue
        by_name.append(k)
    group_of = {}
    for g in groups:
        for k in g["records"]:
            group_of.setdefault(k, []).append(g)
    touching = {g["id"]: g for k in by_name for g in group_of.get(k, [])}
    multi = [g for g in touching.values() if len(g["records"]) > 1]
    via_group = sorted({k for g in multi for k in g["records"]} - set(by_name))
    homes = {tuple(sorted(x["id"] for x in group_of.get(k, []))) or ("none", k) for k in by_name}
    return {"by_name": sorted(by_name), "via_group": via_group, "name_is_generic": generic,
            "groups": [{"id": g["id"], "state": g["state"], "records": g["records"], "score": g.get("score")}
                       for g in touching.values()],
            "split": len(homes) > 1, "homes": len(homes)}


def wrong_route_risks(gold: dict, keys: list[str], recs: dict, other_names: list[str]) -> list[dict]:
    m = _match()
    names = [n for n in dict.fromkeys(other_names)
             if n and not m.is_generic(n) and len(m.fold(n)) >= 5 and name_hit(gold["names"], n) < 0.6]
    out = []
    for k in keys:
        r = recs[k]
        title = _title_of(r)
        hay = f" {m.fold(title)} {m._slug_text(r.get('source_url', ''))} {m.fold(_v(r.get('name')))} "
        hits = sorted({n for n in names if f" {m.fold(n)} " in hay})
        if hits:
            out.append({"record": k, "title": title, "url": r.get("source_url"), "names_other_routes": hits[:6]})
    return out


def score(gold: dict, recs: dict, groups: list[dict], other_names=()) -> dict:
    """Pure: gold + current native records + live match groups -> the scored result."""
    res = resolve(gold, recs, groups)
    keys = res["by_name"] + res["via_group"]
    sub = {k: recs[k] for k in keys}
    facts = [score_fact(f, sub) for f in gold["facts"]]
    marks = judged_marks(gold.get("climb_id"))
    for f in facts:
        if f["id"] in marks and f["verdict"] == "conflict":
            f["judged"] = marks[f["id"]]
    counts = {v: sum(1 for f in facts if f["verdict"] == v) for v in VERDICTS}
    counts["conflict judged"] = sum(1 for f in facts if f.get("judged"))
    return {"resolution": res, "records": [{"key": k, "source": recs[k].get("source"), "url": recs[k].get("source_url"),
                                           "name": _v(recs[k].get("name")), "crag": _v(recs[k].get("crag")),
                                           "how": "name" if k in res["by_name"] else "group"} for k in keys],
            "facts": facts, "counts": counts, "descent": score_descent(gold["descent"], sub),
            "extras": extras(gold, sub),
            "wrong_route_risks": wrong_route_risks(gold, keys, recs, list(other_names))}


def load_research(rid: str) -> tuple[dict, list[dict], list[str]]:
    from research.stages import extract, match
    recs = extract.current_records(rid)
    groups = [store.read_json(k) for k in match._current(rid) if store.exists(k)]
    others = [_v(r.get("name")) for r in recs.values()]
    rk = f"{ids.research_prefix(rid)}/roster.json"
    if store.exists(rk):
        for c in store.read_json(rk)["crags"]:
            others += [r["name"] for r in c.get("routes", [])] + [n for r in c.get("routes", []) for n in r.get("other_names", [])]
    return recs, groups, [o for o in others if o]


# ================================================================== pipeline

class CallCap:
    """Counts model calls; past `limit` it raises AgentError instead of calling."""

    def __init__(self, inner, limit, name):
        self.inner, self.limit, self.name, self.n, self.refused = inner, limit, name, 0, 0

    def __call__(self, *a, **kw):
        if self.limit is not None and self.n >= self.limit:
            self.refused += 1
            raise agents.AgentError(f"{self.name} call cap of {self.limit} reached")
        self.n += 1
        return self.inner(*a, **kw)


def _no_serpapi(*a, **kw):
    raise RuntimeError("SerpAPI is disabled during the integration eval")


def _domain(url: str) -> str:
    from research import search
    return search.domain_of(url) if url else ""


def stems(gold: dict) -> list[str]:
    """Folded distinctive name tokens of the route, plus 6-letter stems of long ones
    (a German compound like 'Nordkante' style names then finds the bare tower name)."""
    m = _match()
    out = []
    for n in gold["names"]:
        for t in m.fold(n).split():
            if t in m.STOP or m.SYN.get(t, t) in m.GENERIC or len(t) < 4:
                continue
            out.append(t)
            if len(t) >= 8:
                out.append(t[:6])
    return list(dict.fromkeys(out))


def relevance(gold: dict, text: str) -> int:
    m = _match()
    hay = " " + m.fold(text) + " "
    route = sum(hay.count(s) for s in stems(gold))
    crag = sum(hay.count(" " + t + " ") for t in crag_tokens(gold["crag"]))
    return route * 3 + min(crag, 3)


def select_leads(gold: dict, leads: list[dict]) -> tuple[list[str], list[str], list[dict]]:
    """(lead ids to reject as excluded, lead ids to approve, skipped with reasons).
    Approved: allowed, non-database, non-social, relevant; at most LIMITS per site and total."""
    reject, cands, skipped = [], [], []
    for lead in leads:
        dom = _domain(lead.get("url") or "")
        if dom in EXCLUDED_DOMAINS or any(dom.endswith("." + d) for d in EXCLUDED_DOMAINS):
            if lead["state"] != "rejected":
                reject.append(lead["id"])
            continue
        if lead["state"] != "found" or not lead.get("url"):
            continue
        if lead["kind"] not in APPROVE_KINDS:
            skipped.append({"lead": lead["id"], "why": f"kind {lead['kind']}"})
            continue
        if lead["permission"]["status"] != "allowed":
            skipped.append({"lead": lead["id"], "why": f"permission {lead['permission']['status']}"})
            continue
        rel = relevance(gold, f"{lead.get('title', '')} {lead['url']} {lead.get('notes', '')}")
        if rel <= 0:
            skipped.append({"lead": lead["id"], "why": "not relevant (no route or crag name)"})
            continue
        cands.append((rel, lead))
    cands.sort(key=lambda x: -x[0])
    per, approve = {}, []
    for rel, lead in cands:
        dom = _domain(lead["url"])
        if per.get(dom, 0) >= LIMITS["pages_per_site"] or len(approve) >= LIMITS["max_leads"]:
            skipped.append({"lead": lead["id"], "why": "page limit"})
            continue
        per[dom] = per.get(dom, 0) + 1
        approve.append(lead["id"])
    return reject, approve, skipped


def _log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def _haversine(a, b) -> float:
    from research.stages.roster import _haversine_km
    return _haversine_km(a[0], a[1], b[0], b[1])


def run_pipeline(gold: dict, actor: dict, places=()) -> dict:
    from research import search
    from research.stages import brief, capture, extract, match, normalise, survey
    info = {"steps": {}, "errors": [], "calls": {}, "limits_hit": []}
    caps = {"search": CallCap(search.AGENT_CALL, None, "web search"),
            "survey": CallCap(survey.AGENT_CALL or agents.claude_call, None, "survey"),
            "extract": CallCap(extract.CALL or agents.claude_call, LIMITS["extract_calls"], "extract"),
            "match": CallCap(match.CALL or agents.claude_call, None, "matching"),
            "translate": CallCap(normalise.TRANSLATE, LIMITS["translate_calls"], "translation")}
    saved = {"search": search.AGENT_CALL, "serp": search.BACKENDS["serpapi"], "survey": survey.AGENT_CALL,
             "extract": extract.CALL, "match": match.CALL, "translate": normalise.TRANSLATE,
             "images": capture.MAX_IMAGES}
    search.AGENT_CALL, survey.AGENT_CALL = caps["search"], caps["survey"]
    search.BACKENDS["serpapi"] = _no_serpapi
    extract.CALL, match.CALL, normalise.TRANSLATE = caps["extract"], caps["match"], caps["translate"]
    capture.MAX_IMAGES = 0   # pictures off: every request is a page, so the fetch cap counts pages
    from research.stages import topics
    gates = {a: gate.status(a)["open"] for a in ("survey", "matching", "translation")}
    gates["extract"] = all(gate.status(t)["open"] for t in topics.TOPICS)   # the readers of the Extract stage
    info["gates"] = gates

    def step(name, fn):
        _log(f"{name} ...")
        try:
            out = fn()
            info["steps"][name] = out
            return out
        except Exception as e:
            info["errors"].append(f"{name}: {type(e).__name__}: {str(e)[:400]}")
            _log(f"{name} FAILED: {e}")
            return None
    try:
        # brief: first place query whose geocode lies within the radius of the climb
        queries = list(places) + [gold["crag"]]
        chosen = None
        for q in dict.fromkeys(queries):
            hit = brief.GEOCODER(q)
            d = _haversine(gold["point"], (hit["lat"], hit["lon"])) if hit and gold.get("point") else None
            info.setdefault("geocode", []).append({"query": q, "found": bool(hit), "km_from_climb": d and round(d, 2)})
            if hit and (d is None or d <= RADIUS_KM):
                chosen = q
                break
        if chosen is None:
            raise RuntimeError(f"no place query geocodes within {RADIUS_KM} km of the climb: {info['geocode']}")
        b = dispatch("brief.open", actor, place=chosen, radius_km=RADIUS_KM)
        rid = info["research_id"] = b["research_id"]
        _log(f"research {rid}")
        step("roster.build", lambda: dispatch("roster.build", actor, research_id=rid, legacy=False))
        step("survey.run", lambda: dispatch("survey.run", actor, research_id=rid, backend="agent",
                                            lenses=SURVEY_LENSES, num=SURVEY_NUM,
                                            **({} if gates["survey"] else {"ungated": True})))
        leads = dispatch("leads.list", actor, research_id=rid)["leads"]
        reject, approve, skipped = select_leads(gold, leads)
        for lid in reject:
            dispatch("leads.reject", actor, research_id=rid, lead_id=lid,
                     reason="integration eval: the owner's own site is excluded as a source")
        approved = []
        for lid in approve:
            try:
                dispatch("leads.approve", actor, research_id=rid, lead_id=lid)
                approved.append(lid)
            except Exception as e:
                skipped.append({"lead": lid, "why": f"approve refused: {e}"})
        info["leads"] = {"found": len(leads), "rejected_excluded": len(reject), "approved": len(approved),
                         "skipped": skipped}
        cap = step("capture.run", lambda: dispatch("capture.run", actor, research_id=rid, search=False,
                                                   site_pages=1,   # the lead's own page only: no site crawl
                                                   max_fetches=LIMITS["page_fetches"]))
        if cap and "cap" in str(cap.get("stopped")):
            info["limits_hit"].append(f"capture: {cap['stopped']}")
        # extraction, most relevant pages first, one page per call
        entries = extract.manifest(rid)
        todo = []
        for e in entries.values():
            tk = extract._text_key(e)
            if tk and not extract._done(rid, e):
                todo.append((relevance(gold, store.read_bytes(tk).decode("utf-8", "replace")), e["capture_id"]))
        todo.sort(key=lambda x: -x[0])
        info["extract_plan"] = {"pages_with_text": len(todo), "mention_route_or_crag": sum(1 for r, _ in todo if r > 0)}
        ex = {"pages": 0, "records": 0, "repairs": 0, "descent_rejected": [], "failed": [], "not_extracted": 0}
        for rel, cid in todo:
            if rel <= 0:
                ex["not_extracted"] += 1
                continue
            if caps["extract"].n >= LIMITS["extract_calls"]:
                ex["not_extracted"] += 1
                if f"extract call cap {LIMITS['extract_calls']}" not in info["limits_hit"]:
                    info["limits_hit"].append(f"extract call cap {LIMITS['extract_calls']}")
                continue
            r = step(f"extract.run {cid}", lambda: dispatch("extract.run", actor, research_id=rid, captures=[cid],
                                                            leftovers=False,
                                                            **({} if gates["extract"] else {"ungated": True})))
            info["steps"].pop(f"extract.run {cid}", None)
            if r:
                ex["pages"] += r["pages"]
                ex["records"] += len(r["records"])
                ex["repairs"] += r["repairs"]
                ex["descent_rejected"] += r["descent_rejected"]
                ex["failed"] += r["failed"]
        info["steps"]["extract.run"] = ex
        m = step("match.run", lambda: dispatch("match.run", actor, research_id=rid, max_calls=LIMITS["match_calls"],
                                               **({} if gates["matching"] else {"ungated": True})))
        if m and m.get("not_checked_call_cap"):
            info["limits_hit"].append(f"matching call cap {LIMITS['match_calls']}")
        n = step("normalise.run", lambda: dispatch("normalise.run", actor, research_id=rid,
                                                   **({} if gates["translation"] else {"ungated": True})))
        if n is not None:
            info["steps"]["normalise.run"] = {"drafts": len(n.get("drafts", [])),
                                              "translations_discarded": n.get("translations_discarded")}
    finally:
        search.AGENT_CALL, search.BACKENDS["serpapi"], survey.AGENT_CALL = saved["search"], saved["serp"], saved["survey"]
        extract.CALL, match.CALL, normalise.TRANSLATE = saved["extract"], saved["match"], saved["translate"]
        capture.MAX_IMAGES = saved["images"]
        info["calls"] = {k: {"made": c.n, "refused_at_cap": c.refused} for k, c in caps.items()}
    return info


def pages_per_site(rid: str) -> dict:
    from research.stages import extract
    per = {}
    for e in extract.manifest(rid).values():
        if e["source"] in ("search", "camptocamp", "osm", "openbeta", "legacy", "upload") or e.get("parent"):
            continue   # database payloads, search replies and pictures are not pages
        per.setdefault(_domain(e["url"]), {"ok": 0, "failed": 0})
        per[_domain(e["url"])]["ok" if e["status"] == "ok" else "failed"] += 1
    return per


# ================================================================== report

def _q(s, n=160) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip().replace("|", "/")
    return s if len(s) <= n else s[:n - 1] + "…"


def _gold_disp(v) -> str:
    if isinstance(v, dict) and "min" in v:
        return f"{v['min']}–{v['max']}" if v["max"] != v["min"] else str(v["min"])
    if isinstance(v, dict):
        return _grade_display(v)
    if isinstance(v, list):
        return "; ".join(_q(x, 60) for x in v)
    return f"{v:g}" if isinstance(v, float) else str(v)


def report_md(gold: dict, result: dict, info: dict, date: str) -> str:
    L = [f"# Integration eval: climb {gold['climb_id']} ({gold['route']}, {gold['crag']}) {date}", ""]
    rid = info.get("research_id")
    L += [f"- research: `{rid}`", f"- gold: `{GOLD_PREFIX}/{gold['climb_id']}.json` (git-ignored)",
          f"- excluded: {', '.join(EXCLUDED_DOMAINS)} leads rejected; roster legacy source off; SerpAPI disabled",
          f"- limits: {json.dumps(LIMITS)}", f"- gates open: {json.dumps(info.get('gates', {}))}",
          f"- limits hit: {', '.join(info.get('limits_hit') or []) or 'none'}", ""]
    c = result["counts"]
    L += ["## Coverage", "", f"**agreed {c['agreed']} · {UNSTATED} {c.get(UNSTATED, 0)} · conflict {c['conflict']}"
          f"{' (' + str(c['conflict judged']) + ' judged by a person)' if c.get('conflict judged') else ''} · missing {c['missing']}** "
          f"of {len(result['facts'])} gold facts (descent separate).", "",
          "| fact | gold | verdict | sources (value: quote: capture) |", "|---|---|---|---|"]
    for f in result["facts"]:
        cs = f["agreeing"] or f.get("unstated") or f["others"]
        cell = "<br>".join(f"{_q(x['value'], 50)}{' (near)' if x.get('near') else ''}"
                           f"{' (range)' if x.get('range') else ''}{' ['+x['via']+']' if x.get('via') else ''}"
                           f": “{_q(x['quote'], 90)}” `{x['capture']}`" for x in cs[:6])
        verdict = f"{f['verdict']} ({f['judged']})" if f.get("judged") else f["verdict"]
        L.append(f"| {f['id']} | {_q(_gold_disp(f['gold']), 60)} | {verdict} | {cell or '—'} |")
    L += ["", "## Notable conflicts", ""]
    conf = [f for f in result["facts"] if f["verdict"] == "conflict"]
    for f in conf:
        vals = sorted({str(x["value"]) for x in f["others"]})
        L.append(f"- **{f['id']}**: gold {_q(_gold_disp(f['gold']), 60)}; sources say {', '.join(_q(v, 40) for v in vals[:8])}"
                 f"{' — ' + f['judged'] if f.get('judged') else ''}")
    if not conf:
        L.append("- none")
    L += ["", "## Descent (never auto-judged beyond exact numbers)", "",
          "| gold fact | gold value | gold sentence | source: value: quote: capture | verdict |", "|---|---|---|---|---|"]
    for d in result["descent"]:
        cell = "<br>".join(f"{x['source']}: {_q(x['value'], 30)}: “{_q(x['quote'], 120)}” `{x['capture']}`"
                           for x in d["sources"])
        L.append(f"| {d['id']} | {_q(_gold_disp(d['gold']), 50)} | {_q(d['gold_quote'], 160)} | {cell or '—'} | {d['verdict']} |")
    if not result["descent"]:
        L.append("| (no descent facts in the trusted record) | | | | |")
    L += ["", "## Extras (sources state, trusted record lacks)", ""]
    for x in result["extras"][:40]:
        L.append(f"- {x['what']}: {_q(x['value'], 80)} ({x['source']}): “{_q(x['quote'], 100)}” `{x['capture']}`")
    if not result["extras"]:
        L.append("- none")
    res = result["resolution"]
    L += ["", "## How the route was resolved", "",
          f"- by name{' within the crag (generic name)' if res['name_is_generic'] else ''}: {len(res['by_name'])} record(s); "
          f"added through match groups: {len(res['via_group'])}",
          f"- match groups touching the route: {len(res['groups'])} "
          f"({', '.join(g['id'] + ':' + g['state'] + ':' + str(len(g['records'])) for g in res['groups']) or 'none'})",
          f"- split across unmerged groups: **{'yes' if res['split'] else 'no'}** ({res['homes']} home(s) for the name-matched records)",
          "", "| record | source | name | crag | how |", "|---|---|---|---|---|"]
    for r in result["records"]:
        L.append(f"| `{r['key']}` | {r['source']} | {_q(r['name'], 60)} | {_q(r['crag'], 40)} | {r['how']} |")
    L += ["", "## Wrong-route risks", ""]
    for w in result["wrong_route_risks"]:
        L.append(f"- `{w['record']}`: title “{_q(w['title'], 80)}”, {w['url']} names {', '.join(w['names_other_routes'])}")
    if not result["wrong_route_risks"]:
        L.append("- none")
    st = info.get("steps", {})
    lead = info.get("leads", {})
    cap = st.get("capture.run") or {}
    ex = st.get("extract.run") or {}
    m = st.get("match.run") or {}
    L += ["", "## Pipeline health", "",
          f"- roster: {_q(json.dumps({k: v for k, v in (st.get('roster.build') or {}).items() if k in ('crags', 'routes', 'search')}), 200)}",
          f"- survey: searches {(st.get('survey.run') or {}).get('searches')}, new leads {(st.get('survey.run') or {}).get('new')}, "
          f"errors {len((st.get('survey.run') or {}).get('errors') or [])}",
          f"- leads: found {lead.get('found')}, excluded-site rejected {lead.get('rejected_excluded')}, approved {lead.get('approved')}",
          f"- capture: pages ok {cap.get('pages')}, leads fetched {cap.get('fetched_leads')}, leads failed {cap.get('failed_leads')}, "
          f"requests {cap.get('requests')}, stopped: {cap.get('stopped')}",
          f"- pages per site: {json.dumps(info.get('pages_per_site', {}))}",
          f"- extraction: plan {json.dumps(info.get('extract_plan'))}; pages {ex.get('pages')}, records {ex.get('records')}, "
          f"repairs {ex.get('repairs')}, descent rejections {len(ex.get('descent_rejected') or [])}, failed {len(ex.get('failed') or [])}, "
          f"not extracted {ex.get('not_extracted')}",
          f"- match: {_q(json.dumps({k: m.get(k) for k in ('records', 'candidate_pairs', 'proposed', 'needs_mapping', 'single', 'agent_calls', 'not_checked_call_cap')}), 300)}",
          f"- normalise: {json.dumps(st.get('normalise.run'))}",
          f"- wrong-route risks: {len(result['wrong_route_risks'])}",
          f"- model calls: {json.dumps(info.get('calls'))}", ""]
    for d in ex.get("descent_rejected") or []:
        L.append(f"- descent rejected: {d.get('route')}: {_q('; '.join(d.get('problems', [])), 200)}")
    if info.get("errors"):
        L += ["", "## Errors", ""] + [f"- {_q(e, 400)}" for e in info["errors"]]
    return "\n".join(L) + "\n"


def summary_md(results: list[dict], date: str) -> str:
    L = [f"# Integration eval summary {date}", "",
         "| climb | agreed | system not stated | conflict | missing | descent rows (agreed / human / missing) | approved | pages | records | split | wrong-route | calls ex/match |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        c, d, i = r["result"]["counts"], r["result"]["descent"], r["info"]
        dv = [x["verdict"] for x in d]
        ex = (i.get("steps") or {}).get("extract.run") or {}
        L.append(f"| {r['gold']['climb_id']} {r['gold']['route']} | {c['agreed']} | {c.get(UNSTATED, 0)} | {c['conflict']} | {c['missing']} | "
                 f"{sum(v.startswith('agreed') for v in dv)} / {dv.count('for a human')} / {dv.count('missing')} | "
                 f"{(i.get('leads') or {}).get('approved')} | {((i.get('steps') or {}).get('capture.run') or {}).get('pages')} | "
                 f"{ex.get('records')} | {'yes' if r['result']['resolution']['split'] else 'no'} | "
                 f"{len(r['result']['wrong_route_risks'])} | {(i.get('calls') or {}).get('extract', {}).get('made')}/"
                 f"{(i.get('calls') or {}).get('match', {}).get('made')} |")
    return "\n".join(L) + "\n"


def write_outputs(gold, result, info, date) -> str:
    cid = gold["climb_id"]
    key = f"{EVAL_PREFIX}/{cid}-{date}.md"
    store.write_bytes(key, report_md(gold, result, info, date).encode())
    store.write_json(f"{EVAL_PREFIX}/{cid}-{date}.json", {"gold": gold, "result": result, "info": info})
    rows = [store.read_json(k) for k in store.list_keys(EVAL_PREFIX)
            if k.endswith(f"-{date}.json") and not k.rsplit("/", 1)[1].startswith("summary")]
    store.write_bytes(f"{EVAL_PREFIX}/summary-{date}.md", summary_md(rows, date).encode())
    return key


# ================================================================== CLI

def evaluate(climb_id, *, actor, places=(), alt_names=(), score_only=None, gold_only=False) -> dict:
    gold = build_gold(load_trusted(climb_id), alt_names)
    store.write_json(f"{GOLD_PREFIX}/{climb_id}.json", gold)
    if gold_only:
        return {"gold": gold}
    if score_only:   # keep what the pipeline run recorded (health, calls) when re-scoring it
        info = {"research_id": score_only, "steps": {}, "errors": []}
        for k in sorted(store.list_keys(EVAL_PREFIX), reverse=True):
            if re.search(rf"/{re.escape(str(climb_id))}-\d{{4}}-\d{{2}}-\d{{2}}\.json$", k):
                old = store.read_json(k).get("info") or {}
                if old.get("research_id") == score_only:
                    info = old
                    break
    else:
        info = run_pipeline(gold, actor, places)
    rid = info.get("research_id")
    if not rid:
        result = score(gold, {}, [], [])
    else:
        recs, groups, others = load_research(rid)
        result = score(gold, recs, groups, others)
        info["pages_per_site"] = pages_per_site(rid)
    date = dt.date.today().isoformat()
    key = write_outputs(gold, result, info, date)
    return {"gold": gold, "result": result, "info": info, "report": key}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m research.integration_eval", description=__doc__.split("\n\n")[0])
    ap.add_argument("climb_ids", nargs="+")
    ap.add_argument("--actor-kind", default="agent", choices=["agent"], help="always agent: no human decisions")
    ap.add_argument("--actor-name", default=ACTOR["name"])
    ap.add_argument("--place", action="append", default=[], help="place query to try before the crag name")
    ap.add_argument("--alt-name", action="append", default=[], help="another name of the route (gold)")
    ap.add_argument("--score-only", help="score an existing research id instead of running the pipeline")
    ap.add_argument("--gold-only", action="store_true")
    a = ap.parse_args(argv)
    actor = {"kind": a.actor_kind, "name": a.actor_name}
    for cid in a.climb_ids:
        out = evaluate(cid, actor=actor, places=a.place, alt_names=a.alt_name,
                       score_only=a.score_only, gold_only=a.gold_only)
        if a.gold_only:
            g = out["gold"]
            print(f"{cid}: {len(g['facts'])} facts, {len(g['descent'])} descent facts -> {GOLD_PREFIX}/{cid}.json")
            continue
        c = out["result"]["counts"]
        print(f"{cid}: agreed {c['agreed']} conflict {c['conflict']} missing {c['missing']} -> {out['report']}")


if __name__ == "__main__":
    main()

"""Extraction gold from multi-pitch.com climb pages (our own site). HOLD-OUT source.

Every item is test-only: set "multi-pitch" in agent.json "holdout_sources". Builder
debugging looked at five items only (see DEBUGGED); nobody reads the others by hand.

Each climb page is captured as real HTML through the app's polite page reader and cleaned
with capture.clean_html exactly as a research run would (no selector: the default
cleaning reads this site well). The site's own structured data is the owner's climb
record ($MULTIPITCH_CLIMBS_DIR, the same records research/integration_eval.py reads):

    main route    name = climbData.routeName; grade = originalGrade as written
                  ("HS 4b", "VI+ (f6b)", "5.8", "N6-"); length_m = length; pitches =
                  pitches (the page's "Pitches 3" box); pitch grades = topoData.pitches
                  (also the page's "Pitch 1 – 27m 4a" titles). Each value only when the
                  cleaned text shows it.
    alternatives  topoData.alternatives: the other routes the page describes
                  ("Ledge Climb | HVD 3c - 63m"): name, grade, length as written.
    nearby        NOT expected (a record for one counts as a spurious route): the "Listed Nearby Climbs" cards ("[Pegasus on Chair Ladder] 70m climb
                  graded HS 4b."): name = that climb's routeName, grade and length.

Nothing about descent is ever expected. A page is left out when its gold would be
arguable: alternative pitch numbering ("Pitch 3 (2 of ...)"), pitch titles that
disagree with the topo data, a stated pitch count or length that disagrees, pitch
grades in prose that disagree, an alternative route's prose giving pitch grades, the
climbs kept for the integration check (26, 43) and Tre Cime / Vajolet / Sella / Pordoi.

    agent/.venv/bin/python research/agents/routes_gold/gold_multipitch.py [--offline]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from bs4 import BeautifulSoup  # noqa: E402

from research.agents.routes_gold import gold_web as W  # noqa: E402
from research.agents.routes_gold.gold_c2c import (  # noqa: E402
    COUNT, LENGTH_WORD, PITCH_REF, PROSE_GRADE, TOTAL_COUNT, _NUM_WORDS)
from research.integration_eval import parse_pitches, records_dir, strip_html  # noqa: E402
from research.stages.capture import clean_html  # noqa: E402
from research.stages.extract import ws  # noqa: E402

SITE = "multi-pitch"
HOLDOUT = True
BASE = "https://www.multi-pitch.com/climbs/"
INTEGRATION_IDS = {"26", "43"}       # used by research/integration_eval.py: never here
# the only items read by hand while debugging this builder (hold-out rule: at most five)
DEBUGGED = ("mp-2", "mp-1", "mp-15", "mp-17", "mp-24")
_UK_TECH = r"[1-7][abc]"
ANY_GRADE = re.compile(rf"(?<![\w/+-])(?:{_UK_TECH}|[4-9][abc][+-]?|(?:VIII|VII|VI|IV|V|III)[+-]?)(?![\w+])")


# "graded HVS", "graded at least 5+", "graded UIAA IV-": a grade the prose gives
GRADED = re.compile(r"\b[Gg]raded\s+(?:at\s+(?:least\s+)?|as\s+)?((?:UIAA\s+)?(?:[A-Za-z]{0,2}\d[\w+/.-]*|"
                    r"(?:E\d|HVS|MVS|VS|HS|HVD|VD|VDiff|Diff|Severe|Hard Severe|Mod|M|D|S|PD|AD|TD|ED)\b(?:\s+\d[abc])?))")


def local_records() -> dict[str, dict]:
    out = {}
    for p in sorted(records_dir().glob("*.json")):
        if p.stem.isdigit():
            out[p.stem] = json.loads(p.read_text())
    return out


def local_slugs() -> list[str]:
    d = records_dir().parents[1] / "climbs"
    return sorted(x.name for x in d.iterdir() if x.is_dir()) if d.is_dir() else []


def climb_id(raw: bytes) -> str | None:
    m = re.search(rb"ID = (\d+) \|", raw)
    return m.group(1).decode() if m else None


def _len_m(v) -> int | None:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*m?\s*", str(v or ""))
    if not m:
        return None
    f = float(m.group(1))
    return int(f) if f.is_integer() else f


def _sentences(text: str) -> list[str]:
    return [ws(s) for s in re.split(r"(?<=[.!?;])\s+|\n", text) if s.strip()]


def nearby(soup: BeautifulSoup, by_label: dict[str, dict], text: str) -> list[dict]:
    """'Listed Nearby Climbs' cards as expected routes (the site's own data for that climb)."""
    out = []
    for a in soup.select("a[href*='/climbs/']"):
        label = ws(a.get_text(" ", strip=True))
        rec = by_label.get(label.lower())
        if rec is None:
            continue
        box = a.find_parent(["div", "li", "article", "section"])
        btxt = ws(box.get_text(" ", strip=True)) if box is not None else ""
        m = re.search(r"(\d+(?:\.\d+)?)m climb graded ([^.]+)\.", btxt)
        if not m:
            continue
        cd = rec["climbData"]
        grade = ws(m.group(2))
        length = _len_m(m.group(1))
        out.append(W.route_expected(cd["routeName"],
                                    grade if grade == ws(str(cd.get("originalGrade") or "")) and W.in_text(grade, text) else None,
                                    length if length == _len_m(cd.get("length")) and W.number_m_in(length, text) else None))
    return out


def build_item(url: str, raw: bytes, rec: dict, by_label: dict[str, dict]) -> tuple[dict | None, list[str]]:
    cd, topo = rec["climbData"], rec.get("topoData") or {}
    cid = str(cd.get("id"))
    if cid in INTEGRATION_IDS:
        return None, ["used by the integration check"]
    if W.excluded_text(cd.get("routeName"), cd.get("cliff")):
        return None, ["excluded area (integration check)"]
    if cd.get("status") != "publish":
        return None, [f"status {cd.get('status')}"]
    text = clean_html(raw, url, mode="minimal")
    soup = BeautifulSoup(raw, "html.parser")
    why, tags = [], []

    name = ws(cd["routeName"])
    # the grade the page shows (its "Grade" box): the original grade, or for routes in
    # other systems the site's British equivalent (tradGrade + techGrade); as written
    gbox = soup.select_one("#grade, #grades, .info-ring .grade.amount")
    grade = ws(gbox.get_text(" ", strip=True)) if gbox is not None else None
    known = {ws(str(cd.get("originalGrade") or "")), ws(f"{cd.get('tradGrade') or ''} {cd.get('techGrade') or ''}")}
    if grade and grade not in known:
        why.append(f"grade box {grade!r} is not the record's grade {sorted(known)}")
    if grade and grade != ws(str(cd.get("originalGrade") or "")):
        tags.append("grade_shown_in_another_system")
    length = _len_m(cd.get("length"))
    pitches = int(cd["pitches"]) if str(cd.get("pitches") or "").isdigit() else None
    if not W.in_text(name, text):
        why.append("route name not in text")
    if grade and not W.in_text(grade, text):
        why.append(f"grade {grade!r} not in text")
    if length is not None and not W.number_m_in(length, text):
        length = None
    box = soup.select_one("#pitches")
    if pitches is not None and not (box and ws(box.get_text()) == str(pitches) and
                                    re.search(rf"(?m)^Pitches\s*\n+\s*{pitches}\s*$", text)):
        why.append("pitch count box not in text")

    # pitch grades: the printed pitch titles ("Pitch 1 – 27m 4a"); the topo picture's
    # labels are not in the text and often differ, so they are not used
    titles = parse_pitches(cd.get("pitchInfo") or "", cd.get("gradeSys"))
    if any(t["alt_number"] for t in titles):
        why.append("alternative pitch numbering in the titles")
    nums = [t["number"] for t in titles]
    if titles and nums != list(range(1, len(titles) + 1)):
        why.append(f"pitch titles are not 1..n: {nums}")
    if pitches is not None and len(titles) > pitches:
        why.append(f"{len(titles)} pitch titles for {pitches} pitches")
    if titles and pitches is not None and len(titles) < pitches:
        tags.append("partial_pitch_titles")
    pitch_grades: dict[int, str | None] = {t["number"]: (ws(t["grade"]) if t["grade"] else None) for t in titles}
    for t in titles:
        if not W.in_text(t["quote"], text):
            why.append(f"pitch title {t['quote']!r} not in text")
    if pitch_grades and all(g is None for g in pitch_grades.values()):
        tags.append("pitch_lengths_no_grades")
    if not titles:
        tags.append("no_pitch_list")

    # the prose must not state another count, length or pitch grade
    prose = "\n".join(strip_html(cd.get(k)) for k in ("intro", "pitchInfo") if cd.get(k))
    title_quotes = {ws(t["quote"]) for t in titles}
    for m in TOTAL_COUNT.finditer(prose):
        w = m.group(1).lower()
        if (int(w) if w.isdigit() else _NUM_WORDS[w]) != pitches:
            why.append(f"prose states {m.group(0)!r} (page {pitches})")
    for m in re.finditer(r"\b(\d{1,2})(?:\s*(?:-|–|to)\s*(\d{1,2}))?[ -]pitch(?:es)?\b", prose, re.I):
        if m.group(2) or int(m.group(1)) != pitches:
            why.append(f"prose states {m.group(0)!r} (page {pitches})")
            break
    shown = set((grade or "").split())
    for m in GRADED.finditer(prose):
        if ws(m.group(1)) not in ws(grade or "") and ws(m.group(1)).replace("UIAA ", "") not in ws(grade or ""):
            why.append(f"prose states another grade {m.group(0)!r}")
            break
    if grade and grade != ws(str(cd.get("originalGrade") or "")):
        for tok in re.split(r"[\s()]+", str(cd.get("originalGrade") or "")):
            if tok and tok not in shown and re.search(rf"(?<![\w.+-]){re.escape(tok)}(?![\w+])", text):
                why.append(f"the page shows {grade!r} and also the original grade {tok!r}")
                break
    for m in LENGTH_WORD.finditer(prose):
        if length is None or int(m.group(1)) != length:
            why.append(f"prose states a length {m.group(0)!r}")
    for s in _sentences(prose):
        if s in title_quotes or any(s.startswith(q) for q in title_quotes):
            continue
        refs = [int(a or b) for a, b in re.findall(r"(?i)\bpitch\s+(\d{1,2})\b|\bP(\d{1,2})\b", s)]
        g = ANY_GRADE.search(s)
        if refs and g and any(pitch_grades.get(n) != g.group(0) for n in refs):
            why.append(f"prose names a pitch grade: {s[:80]!r}")
            break

    routes = [W.route_expected(name, grade, length, pitches, pitch_grades)]
    # grade parts from the owner's record, never from our catalogue: a British (BAS) grade
    # shown as recorded is "adjectival [technical]" ("HS 4b", "VD")
    if cd.get("gradeSys") == "BAS" and grade and grade == ws(str(cd.get("originalGrade") or "")):
        toks = grade.split()
        if len(toks) in (1, 2):
            routes[0]["grade_parts"] = {"british_adjectival": toks[0], **({"free": toks[1]} if len(toks) == 2 else {})}
    for alt in topo.get("alternatives") or []:
        an = ws(alt.get("routeName") or "")
        if not an or not W.in_text(an, text):
            continue
        ag = ws(alt.get("grade") or "") or None
        al = _len_m(alt.get("length"))
        desc = alt.get("description") or ""
        ap = None
        stated = {int(m.group(1)) if m.group(1).isdigit() else _NUM_WORDS[m.group(1).lower()]
                  for m in TOTAL_COUNT.finditer(desc)}
        if len(stated) == 1:
            ap = next(iter(stated))
        elif len(stated) > 1:
            why.append(f"alternative {an}: two pitch counts")
        if any(PITCH_REF.search(s) and (PROSE_GRADE.search(s) or ANY_GRADE.search(s)) for s in _sentences(desc)):
            why.append(f"alternative {an}: pitch grades in its prose")
        if any(True for _ in COUNT.finditer(desc)) and ap is None:
            tags.append("alt_partial_count_phrase")
        if re.search(r"(?i)\bpitch", desc):
            tags.append("alt_route_pitch_prose")
        routes.append(W.route_expected(an, ag if ag and W.in_text(ag, text) else None,
                                       al if al is not None and W.number_m_in(al, text) else None, ap))
        tags.append("alternative_route")
    near = nearby(soup, by_label, text)
    if near:
        tags.append("nearby_card")
    # nearby cards point at other climbs' own pages: clutter, never routes of this page
    # (decided 2026-12-04: routes come only from our own route finders)
    if len(routes) > 1:
        tags.append("multi_route_page")
    if why:
        return None, why
    return W.make_item(SITE, f"mp-{cid}", url, text, routes, tags=tags,
                       meta={"site": "multi-pitch.com", "climb_id": cid, "grade_system": cd.get("gradeSys"),
                             "rights": "own"}), []


def build(*, offline: bool = False, max_requests: int = 80, log=print) -> dict:
    recs = local_records()
    by_label = {f"{r['climbData']['routeName']} on {r['climbData']['cliff']}".lower(): r for r in recs.values()}
    cache = W.PageCache(SITE, max_requests=max_requests, offline=offline)
    items, skipped, blocked = [], {}, None
    try:
        for slug in local_slugs():
            url = f"{BASE}{slug}/"
            raw = cache.get(url)
            if raw is None:
                skipped[slug] = ["page not available"]
                continue
            cid = climb_id(raw)
            if cid is None or cid not in recs:
                skipped[slug] = ["no climb record for this page"]
                continue
            item, why = build_item(url, raw, recs[cid], by_label)
            if item is None:
                skipped[f"mp-{cid}"] = why
            else:
                items.append(item)
    except W.Blocked as e:
        blocked = str(e)
        log(f"multi-pitch.com refused a request, stopping: {e}")
    split = W.write_outputs(SITE, items, skipped, lambda i: i["meta"]["climb_id"], holdout=HOLDOUT)
    summary = {"site": SITE, "holdout": HOLDOUT, "items": len(items), "test": len(split["test"]),
               "skipped": len(skipped), "requests": cache.fetched, "blocked": blocked,
               "grade_systems": sorted({i["meta"]["grade_system"] for i in items})}
    log(json.dumps(summary))
    return {"items": items, "split": split, "summary": summary, "skipped": skipped}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="cache only, no network")
    ap.add_argument("--max-requests", type=int, default=80)
    a = ap.parse_args()
    build(offline=a.offline, max_requests=a.max_requests)

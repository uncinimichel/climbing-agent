"""Extraction gold from UKClimbing logbook route pages (permission held; raw stays private).

UKC's crag page embeds its own structured route table (`table_data = [...]`: id, name,
slug, techgrade, height in metres, pitches, desc), but renders the visible route list with
script, so a captured crag page carries no routes: the app reads the ROUTE pages instead,
which are server-rendered. Each item is one route page as the app's page reader gets it:

    input     the raw route page through capture.clean_html (selector "body": by default
              the cleaning picks UKC's #main, which leaves out the route's name and grade
              in the page header). The text keeps the site's clutter: access notices,
              logged ascents and user beta, guidebook cards, a "Route of Interest" card
              for some other route.
    expected  name = the page heading; grade = the heading's grade as written ("HVS 5a",
              checked against table_data's techgrade); length_m and pitches = table_data
              height and pitches, only when the page's "115m, 4 pitches." line states
              them; pitch grades = the description's own pitch lines ("P1 - 4c",
              "1. 25m 4c") when they cover pitches 1..n exactly. The "Route of Interest"
              card promotes some other route: it is clutter and never expected, so a
              record for it counts as a spurious route. Nothing about descent.

A page is left out (reasons in ukc-skipped.json) when its gold would be arguable: pitch
grades written in the description in some other form, a partial pitch list, a stated
pitch count that disagrees, user beta naming a pitch grade the description does not give,
the heading grade not matching table_data, or a Tre Cime / Vajolet / Sella route.

Crags come from a fixed list of crag pages (no search, no API: UKC's crag_search needs a
browser). Split: stable hash of the UKC route id.

    agent/.venv/bin/python research/agents/routes_gold/gold_ukc.py [--offline] [--max-requests N]
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from bs4 import BeautifulSoup  # noqa: E402

from research.agents.routes_gold import gold_web as W  # noqa: E402
from research.agents.routes_gold.gold_c2c import COUNT, PITCH_REF, TOTAL_COUNT, _NUM_WORDS  # noqa: E402
from research.stages.capture import clean_html  # noqa: E402
from research.stages.extract import ws  # noqa: E402

SITE = "ukc"
BASE = "https://www.ukclimbing.com/logbook/crags/"
# Crag pages already known to the project (ingest runs, corpus). UK and Ireland first,
# then a few European multi-pitch venues. Never Tre Cime, Sella, Vajolet or Pordoi.
CRAGS = [
    "cir_mhor-13421", "the_needles-2342", "culver_cliff-11584", "scafell-17131", "scafell_crag-680",
    "tryfan-491", "cwm_cneifion-2157", "bosigran-199", "slieve_lamagan-1168", "slieve_beg-1155",
    "slieve_bearnagh-1151", "ben_crom-1162", "eagle_mountain-1152", "hen_mountain-1160",
    "lower_cove-1156", "pigeon_rock-1161", "fair_head-17029", "aiguille_dibona-3086",
    "brenta_group-3414", "triglav-10692", "stetind-4024", "freyr-2018", "bruckler-10269",
    "cinque_torri-2131", "aiguille_de_blaitiere-2881", "meteora-22008", "wadi_rum-2776",
]
PER_CRAG = 3
WANT = 62

_TECH = r"[1-7][abc]"
_ADJ = r"(?:E\d{1,2}|XS|HVS|MVS|VS|HS|MS|S|HVD|VD|HD|D|M)"
UK_GRADE = re.compile(rf"(?<![\w/]){_ADJ}\s+{_TECH}(?![\w])|(?<![\w/]){_TECH}(?![\w+])")
# any grade token a description may use: UK tech, French, UIAA roman or arabic with +/-
_ANY = rf"(?:{_TECH}[+]?|[4-9][abc][+-]?|(?:XI|X|IX|VIII|VII|VI|V|IV|III|II)[+-]?)"
ANY_GRADE = re.compile(rf"(?<![\w/+-]){_ANY}(?![\w+])")
# a description line giving one pitch's grade: "P1 - 4c", "P2 25m 4b", "1. 4c", "Pitch 3: 5a"
PITCH_LINE = re.compile(rf"^\s*(?:P|p|Pitch\s*|pitch\s*)?(\d{{1,2}})\s*(?:[-–:.)]\s*)?(?:(\d{{1,3}})\s*m\.?,?\s*)?"
                        rf"(?:[-–:]\s*)?({_TECH})(?![\w+])")
# any line that starts like a numbered pitch ("#1.", "1)", "P2 -", "Pitch 3:", "L4")
PITCH_START = re.compile(r"^\s*(?:#|P|p|L|Pitch\s*|pitch\s*)?\d{1,2}\s*(?:[-–:.)]|\s+\d|\s+[1-7][abc]|$)")
# a desc that is only a list of grades: "5c, 5b", "6a,6a,5b"
GRADE_LIST = re.compile(rf"^\s*({_ANY})(?:\s*,\s*{_ANY})+\s*\.?\s*$")


# UKC's own (`gradetype`, `gradesystem`) of a route row: British trad and French sport.
# Trad rows in another system (UIAA, Norwegian ...) and every other type are not scored.
BRITISH_TRAD, FRENCH_SPORT = (2, 2), (3, 6)


def grade_parts(row: dict, grade: str | None) -> dict | None:
    """The heading grade's parts from the site's own fields, never from our catalogue:
    a trad row's `techgrade` is the British technical grade and the rest of the heading
    is the adjectival grade ("HVS 5a"); a sport row's heading is one free grade. Any
    other grade type (winter, alpine, UIAA, aid, boulder) gives None: not scored."""
    g = ws(grade or "")
    tech = ws(str(row.get("techgrade") or ""))
    if not g:
        return None
    kind = (row.get("gradetype"), row.get("gradesystem"))
    if kind == BRITISH_TRAD:
        if tech and not g.endswith(tech):
            return None
        adj = ws(g[:-len(tech)]) if tech else g
        if not adj or " " in adj:
            return None
        return {"british_adjectival": adj, **({"free": tech} if tech else {})}
    if kind == FRENCH_SPORT and " " not in g:
        return {"free": g}
    return None


def table_data(html: str) -> list[dict]:
    """The crag page's own `table_data = [...]` route array."""
    i = html.find("table_data = [")
    if i < 0:
        return []
    doc, _ = json.JSONDecoder().raw_decode(html[i + len("table_data = "):])
    return doc


def _desc_text(desc_html: str | None) -> str:
    return BeautifulSoup(desc_html or "", "html.parser").get_text("\n")


def desc_pitch_grades(desc: str) -> tuple[dict[int, str], list[str], set[str]]:
    """(pitch grades the description states mechanically, problems, grade tokens it uses
    outside those). Mechanical: one line per pitch in a plain form ("P1 - 4c"), or the
    whole description a grade list ("5c, 5b": pitch 1, 2 by position)."""
    found: dict[int, str] = {}
    problems: list[str] = []
    other: set[str] = set()
    lines = [x for x in desc.splitlines() if x.strip()]
    if len(lines) == 1 and GRADE_LIST.match(lines[0]):
        return {n + 1: g for n, g in enumerate(ANY_GRADE.findall(lines[0]))}, [], set()
    for line in lines:
        m = PITCH_LINE.match(line)
        rest = line[m.end():] if m else line
        if m:
            n = int(m.group(1))
            if n in found:
                problems.append(f"pitch {n} listed twice")
            found[n] = m.group(3)
            if ANY_GRADE.search(rest):
                problems.append(f"pitch line names a second grade: {ws(line)[:80]!r}")
            continue
        if PITCH_START.match(line) and ANY_GRADE.search(line):
            problems.append(f"pitch line in another form: {ws(line)[:80]!r}")
            continue
        for sentence in re.split(r"(?<=[.;!?])\s+", line):
            if PITCH_REF.search(sentence) and ANY_GRADE.search(sentence):
                problems.append(f"pitch grade in prose: {ws(sentence)[:80]!r}")
        other.update(ANY_GRADE.findall(line))
    return found, problems, other


def stated_counts(text: str) -> set[int]:
    out = set()
    for m in TOTAL_COUNT.finditer(text):
        w = m.group(1).lower()
        out.add(int(w) if w.isdigit() else _NUM_WORDS[w])
    return out


def route_header(soup: BeautifulSoup) -> tuple[str | None, str | None]:
    """(name, grade as written) from the page heading `<h1>Name <small>HVS <span>5a</span></small></h1>`."""
    for h in soup.select("#breadcrumb-container h1, .nav-tabs-header h1"):
        small = h.find("small")
        if small is None:
            continue
        grade = ws(small.get_text(" ", strip=True))
        small.extract()
        name = re.sub(r"\s*\*+$", "", ws(h.get_text(" ", strip=True)))  # the star rating
        return name or None, grade or None
    return None, None


def route_of_interest(soup: BeautifulSoup) -> dict | None:
    for hdr in soup.select(".card-header"):
        if "Route of Interest" not in hdr.get_text():
            continue
        card = hdr.find_parent(class_="card")
        a = card.select_one("h5 a") if card else None
        p = card.find(string=re.compile(r"Grade:")) if card else None
        if not a or not p:
            return None
        g = re.match(r"\s*Grade:\s*(.+?)\s*\**\s*$", str(p))
        return {"name": ws(a.get_text(" ", strip=True)), "grade": ws(g.group(1)) if g else None}
    return None


def build_item(crag_slug: str, row: dict, raw: bytes) -> tuple[dict | None, list[str]]:
    """One route page -> (item, []) or (None, [reasons])."""
    url = f"{BASE}{crag_slug}/{row['slug']}"
    why: list[str] = []
    text = clean_html(raw, url, mode="minimal")
    soup = BeautifulSoup(raw, "html.parser")
    name, grade = route_header(soup)
    if not name:
        return None, ["no route heading"]
    if W.excluded_text(name, crag_slug):
        return None, ["excluded area (integration check)"]
    if ws(name) != ws(row["name"]):
        why.append(f"heading {name!r} != table_data name {row['name']!r}")
    tech = row.get("techgrade")
    if not grade or not re.search(r"[0-9A-Za-z]", grade):
        why.append(f"no grade in the heading ({grade!r})")
    elif tech and not grade.endswith(tech):
        why.append(f"heading grade {grade!r} disagrees with techgrade {tech!r}")
    tags = []

    # "115m, 4 pitches." as the page states it
    info = re.search(r"(?m)^(?:(\d+)m)?(?:,\s*)?(?:(\d+)\s+pitches)?\.\s*$", text)
    info_len = int(info.group(1)) if info and info.group(1) else None
    info_p = int(info.group(2)) if info and info.group(2) else None
    height = row.get("height") or None
    length = height if height and info_len == height else None
    if height and info_len is not None and info_len != height:
        why.append(f"page length {info_len} != table_data height {height}")
    pitches = int(row["pitches"]) if row.get("pitches") and info_p == int(row["pitches"]) else None
    if row.get("pitches") and info_p is not None and info_p != int(row["pitches"]):
        why.append(f"page pitch count {info_p} != table_data pitches {row['pitches']}")
    if pitches is None:
        why.append("no stated pitch count")

    desc = _desc_text(row.get("desc"))
    grades, problems, other = desc_pitch_grades(desc)
    why += problems
    pitch_grades: dict[int, str | None] = {}
    if grades:
        if pitches is None or sorted(grades) != list(range(1, pitches + 1)):
            why.append(f"description lists pitches {sorted(grades)} for a route of {pitches}")
        else:
            pitch_grades = grades
            tags.append("pitch_grades_in_description")
            if len([x for x in desc.splitlines() if x.strip()]) == 1 and GRADE_LIST.match(desc.strip()):
                tags.append("pitch_grade_list")
    heading_parts = set((grade or "").split())
    for m in re.finditer(r"\bgraded?\b\s*(?:is\s*|of\s*|at\s*)?[:=]?\s*((?-i:[A-Z0-9])[^\s,.;()]*)", desc, re.I):
        if m.group(1) not in heading_parts and ws(m.group(1)) != ws(grade or ""):
            why.append(f"the description states a grade {m.group(0)!r} beside the heading {grade!r}")
            break
    if other - heading_parts:
        why.append(f"the description names other grades {sorted(other - heading_parts)}")
    for m in COUNT.finditer(desc):
        w = m.group(1).lower()
        c = int(w) if w.isdigit() else _NUM_WORDS[w]
        if c != pitches:
            why.append(f"the description says {m.group(0)!r}, the page {pitches} pitches")
            break
    if stated_counts(desc):
        tags.append("stated_count_in_description")
    # a length the description states must be the route's
    for m in re.finditer(r"(?<![\d.,])(\d{1,4})\s?(?:m|metres|meters)\b", desc):
        v = int(m.group(1))
        if length is None or (v > 60 and v != length):
            why.append(f"the description states a length {m.group(0)!r} (route length {length})")
            break

    # user beta and other text must not give a pitch grade the description does not
    desc_lines = {ws(x) for x in desc.splitlines() if x.strip()}
    for sentence in re.split(r"(?<=[.;!?])\s+|\n", text):
        s = ws(sentence)
        if not s or s in desc_lines:
            continue
        if PITCH_REF.search(s) and ANY_GRADE.search(s):
            why.append(f"other text names a grade beside a pitch: {s[:80]!r}")
            break

    routes = [W.route_expected(name, grade, length, pitches, pitch_grades)]
    parts = grade_parts(row, grade)
    if parts is not None:
        routes[0]["grade_parts"] = parts
    roi = route_of_interest(soup)
    if roi and roi["name"] and W.in_text(roi["name"], text):
        if W.excluded_text(roi["name"]):
            why.append("route of interest is an excluded route")
        elif ws(roi["name"]) != ws(name):
            # a card promoting some other route is clutter, never a route of this page
            # (decided 2026-12-04: routes come only from our own route finders)
            tags.append("promo_card")
    for r in routes:
        if r["grade"] and not W.in_text(r["grade"], text):
            why.append(f"grade {r['grade']!r} not in text")
        if not W.in_text(r["name"], text):
            why.append(f"name {r['name']!r} not in text")
    if length is None and height:
        why.append("length not stated on the page")
    if "Show βeta" in text:
        tags.append("user_beta")
    if why:
        return None, why
    item_id = f"ukc-{row['id']}"
    return W.make_item(SITE, item_id, url, text, routes, tags=tags,
                       meta={"site": "ukclimbing.com", "crag": crag_slug, "route_id": row["id"],
                             "rights": "permission_held"}), []


def _pick(rows: list[dict]) -> list[dict]:
    ok = [r for r in rows if (r.get("pitches") or 0) >= 2 and r.get("gradetype") != 1 and r.get("slug")]
    return sorted(ok, key=lambda r: hashlib.sha256(f"ukc:{r['id']}".encode()).hexdigest())


def build(*, offline: bool = False, max_requests: int = 200, crags=CRAGS, want: int = WANT,
          per_crag: int = PER_CRAG, log=print) -> dict:
    cache = W.PageCache(SITE, max_requests=max_requests, offline=offline)
    items, skipped = [], {}
    blocked = None
    try:
        for slug in crags:
            if len(items) >= want:
                break
            raw = cache.get(f"{BASE}{slug}/")
            if raw is None:
                skipped[f"crag:{slug}"] = ["crag page not available"]
                continue
            rows = table_data(raw.decode("utf-8", "replace"))
            got = 0
            for row in _pick(rows):
                if got >= per_crag or len(items) >= want:
                    break
                rraw = cache.get(f"{BASE}{slug}/{row['slug']}")
                if rraw is None:
                    skipped[f"ukc-{row['id']}"] = ["route page not available"]
                    continue
                item, why = build_item(slug, row, rraw)
                if item is None:
                    skipped[f"ukc-{row['id']}"] = why
                    continue
                items.append(item)
                got += 1
    except W.Blocked as e:
        blocked = str(e)
        log(f"UKC refused a request, stopping: {e}")
    split = W.write_outputs(SITE, items, skipped, lambda i: str(i["meta"]["route_id"]))
    summary = {"site": SITE, "items": len(items), "dev": len(split["dev"]), "test": len(split["test"]),
               "skipped": len(skipped), "requests": cache.fetched, "blocked": blocked,
               "by_crag": {c: sum(1 for i in items if i["meta"]["crag"] == c) for c in crags}}
    log(json.dumps(summary))
    return {"items": items, "split": split, "summary": summary, "skipped": skipped}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="cache only, no network")
    ap.add_argument("--max-requests", type=int, default=200)
    a = ap.parse_args()
    build(offline=a.offline, max_requests=a.max_requests)

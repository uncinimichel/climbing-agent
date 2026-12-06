"""Extraction gold from theCrag (permission held on condition raw stays private).

Two kinds of page, both server-rendered and captured as real HTML through the app's
polite page reader:

    crag pages   a leaf area listing MANY routes, each with its grade, length, a pitch
                 table (grade and length per pitch, or length only) and the route's own
                 description (German, Italian, Spanish, French, English...);
    route pages  one route: heading, "Length: 280m", "Pitches: 6", the pitch table,
                 description, grade citations, tags, guidebook and photo clutter.

    input     the raw page through capture.clean_html with selector "body". Two facts
              about the app's cleaning, found building this set: by default
              main_element() picks a tiny `.content` div on theCrag (the text is a
              map link and nothing else), and the route list sits inside theCrag's tick
              <form>, which the cleaning drops as a form. The builder therefore renames
              that one form to a div before cleaning; nothing else is changed.
    expected  from the page's own markup (data-route-tick JSON, span.primary-node-name,
              the grade span, the length attribute, the .pitches table, the "Length:" and
              "Pitches:" info), each kept only when it is in the cleaned text, as
              written. Grades keep theCrag's display ("6+", "E1 5b", "5.10a", "6a+"); the
              "{UIAA}" marker theCrag puts before a grade set in a non-default system is
              not part of the grade. Pitch count = the stated "Pitches: n" on a route
              page; on a crag page the count shown is a bare number beside an icon, so
              the count is the pitch table's 1..n (or a count the description states),
              else null. Another route shown with a grade beside it (nearby icons, photo
              captions) is expected too, name and grade only. Never descent.

A page is left out (reasons in thecrag-skipped.json) when its gold would be arguable:
pitch grades in a description in a free format, a description stating another pitch
count, length or grade, a partial pitch table, two lengths (title vs info), lengths in
feet, a grade-citation list that disagrees with the pitch table, or Tre Cime / Vajolet /
Sella. Discovery walks the area tree from country pages by link (never guessed URLs).
Split: stable hash of the leaf area id, so a crag page and its route pages share a side.

    agent/.venv/bin/python research/agents/routes_gold/gold_thecrag.py [--offline] [--max-requests N]
"""
from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from bs4 import BeautifulSoup  # noqa: E402

from research.agents.routes_gold import gold_web as W  # noqa: E402
from research.agents.routes_gold.gold_c2c import (  # noqa: E402
    COUNT, GRADE_WORD, LENGTH_WORD, PITCH_REF, PROSE_GRADE, PROSE_PITCH_LIST, TOTAL_COUNT, _NUM_WORDS)
from research.stages.capture import clean_html  # noqa: E402
from research.stages.extract import ws  # noqa: E402

SITE = "thecrag"
HOST = "https://www.thecrag.com"
ROOT = HOST + "/en/climbing/"
# (country page, child names to follow): starting areas for the walk; names are matched
# against the links the pages show, never turned into URLs.
STARTS = [
    ("austria", ["Wilder Kaiser"]),
    ("italy", ["Valle del Sarca"]),
    ("spain", ["Aragon"]),
    ("spain", ["Cantabria"]),
    ("france", ["Vallouise"]),
    ("france", ["Les Calanques"]),
    ("switzerland", ["Alpen"]),
    ("united-kingdom", ["Wales", "North Wales"]),
    ("united-kingdom", ["Scotland"]),
    ("united-states", ["Red Rock"]),
    ("united-states", ["Yosemite National Park"]),
    ("italy", ["Trentino-Alto Adige", "Südtirol"]),
]
AREA_FETCHES_PER_START = 10
CRAG_PAGES_PER_START = 3
ROUTE_PAGES_PER_START = 3
MIN_ROUTES, MAX_ROUTES = 2, 15

SYSTEM_MARKER = re.compile(r"^\{[^}]*\}\s*")
LEN = re.compile(r"(\d+(?:\.\d+)?)\s*(m|ft)\b")
GRADE_LIST_TEXT = re.compile(r"(?m)^\s*([^\s,|]+(?:,[^\s,|]+){2,})\s*\|?\s*$")


# --- reading the markup ---------------------------------------------------------------

def page_text(raw: bytes, url: str) -> str:
    soup = BeautifulSoup(raw, "html.parser")
    for f in soup.select("form.logascentflow"):
        f.name = "div"  # the route list lives in theCrag's tick form, which cleaning drops
    return clean_html(str(soup).encode(), url, "body", mode="trimmed")


def grade_of(el) -> str | None:
    if el is None:
        return None
    g = SYSTEM_MARKER.sub("", ws(el.get_text(" ", strip=True)))
    return g or None


def pitch_table(container) -> tuple[list[dict], list[str]]:
    """Rows of a `.pitches` block: [{number, grade, length}], problems."""
    rows, problems = [], []
    block = container.select_one(".pitches") if container is not None else None
    if block is None:
        return rows, problems
    for div in block.find_all("div", recursive=False):
        num = div.select_one(".pitches__number")
        if num is None:
            continue
        try:
            n = int(ws(num.get_text()))
        except ValueError:
            problems.append(f"pitch label {num.get_text()!r}")
            continue
        g = div.select_one("[class*=grd]")
        grade = grade_of(g)
        rest = ws(div.get_text(" ", strip=True))
        rest = rest[len(ws(num.get_text())):].strip()
        if grade and rest.startswith(grade):
            rest = rest[len(grade):].strip()
        lm = LEN.fullmatch(rest) if rest else None
        if rest and not lm:
            problems.append(f"pitch {n}: cell not a plain length {rest!r}")
        if lm and lm.group(2) == "ft":
            problems.append("pitch lengths in feet")
        rows.append({"number": n, "grade": grade, "length": rest or None})
    nums = [r["number"] for r in rows]
    if nums and nums != list(range(1, len(nums) + 1)):
        problems.append(f"pitch table is not 1..n: {nums}")
    return rows, problems


def desc_checks(desc: str, pitches: int | None, length: int | None, grade: str | None,
                has_table: bool) -> tuple[int | None, list[str], list[str]]:
    """(pitches after a stated count, problems, tags) for one route's description."""
    why, tags = [], []
    stated = set()
    for m in TOTAL_COUNT.finditer(desc):
        w = m.group(1).lower()
        stated.add(int(w) if w.isdigit() else _NUM_WORDS[w])
    if stated:
        tags.append("stated_count")
        if len(stated) > 1:
            why.append(f"two pitch counts stated {sorted(stated)}")
        elif pitches is not None and stated != {pitches}:
            why.append(f"stated count {stated} != {pitches}")
        elif pitches is None and not has_table:
            pitches = next(iter(stated))
    for m in COUNT.finditer(desc):
        w = m.group(1).lower()
        c = int(w) if w.isdigit() else _NUM_WORDS[w]
        if pitches is None or c != pitches:
            why.append(f"a pitch-count phrase {m.group(0)!r} (route {pitches})")
            break
    if len(PROSE_PITCH_LIST.findall(desc)) >= 2:
        why.append(f"a pitch list written in prose: {PROSE_PITCH_LIST.search(desc).group(0)!r}")
    for sentence in re.split(r"[.\n;]", desc):
        if PITCH_REF.search(sentence) and PROSE_GRADE.search(sentence):
            why.append(f"pitch grade in prose: {ws(sentence)[:80]!r}")
            break
    for m in GRADE_WORD.finditer(desc):
        if ws(m.group(1)).lower() != ws(grade or "").lower():
            why.append(f"description states a grade {m.group(0)!r} != {grade}")
            break
    for m in LENGTH_WORD.finditer(desc):
        if length is None or int(m.group(1)) != length:
            why.append(f"description states a length {m.group(0)!r} != {length}")
            break
    return pitches, why, tags


def route_from_tick(div, text: str) -> tuple[dict | None, list[str], list[str]]:
    """One route of a crag page -> (expected route, problems, tags)."""
    why, tags = [], []
    try:
        tick = json.loads(html_lib.unescape(div["data-route-tick"]))
    except (KeyError, json.JSONDecodeError):
        return None, ["unreadable route data"], tags
    name_el = div.select_one(".title .name .primary-node-name") or div.select_one(".primary-node-name")
    name = ws(name_el.get_text(" ", strip=True)) if name_el else ws(tick.get("name") or "")
    if not name:
        return None, ["route without a name"], tags
    grade = grade_of(div.select_one(".title .r-grade"))
    if grade and grade != ws(str((tick.get("gradeAtom") or {}).get("grade") or grade)) and \
            not SYSTEM_MARKER.match(ws(div.select_one(".title .r-grade").get_text(" ", strip=True))):
        tags.append("display_grade_differs_from_data")
    attr = div.select_one(".flags .attr")
    length = None
    h = tick.get("displayHeight")
    if isinstance(h, list) and len(h) == 2 and h[0]:
        if h[1] != "m":
            why.append(f"length in {h[1]}")
        elif attr is not None and re.search(rf"(?<![\d.]){int(h[0])}m\b", attr.get_text(" ", strip=True)):
            length = int(h[0])
    rows, problems = pitch_table(div)
    why += problems
    pitches = len(rows) if rows and not problems else None
    if tick.get("pitches") and rows and str(len(rows)) != str(tick["pitches"]):
        tags.append("pitch_table_shorter_than_count")
        why.append(f"pitch table of {len(rows)} for a route of {tick['pitches']} pitches")
    if tick.get("pitches") and not rows:
        tags.append("bare_pitch_number")
    if rows and all(r["grade"] is None for r in rows):
        tags.append("pitch_lengths_no_grades")
    desc_el = div.select_one(".markdown")
    desc = desc_el.get_text("\n") if desc_el else ""
    pitches, dwhy, dtags = desc_checks(desc, pitches, length, grade, bool(rows))
    why += dwhy
    tags += dtags
    route = W.route_expected(name, grade, length, pitches, {r["number"]: r["grade"] for r in rows})
    for g in {r["grade"] for r in rows if r["grade"]} | ({grade} if grade else set()):
        if not W.in_text(g, text):
            why.append(f"grade {g!r} not in text")
    if not W.in_text(name, text):
        why.append(f"name {name!r} not in text")
    return {"id": str(tick.get("id")), "route": route, "tick": tick}, why, tags


def other_routes(soup, skip_ids: set[str], text: str) -> tuple[list[dict], list[str]]:
    """Routes other than the page's own shown with a grade beside them (nearby icons,
    photo captions). Names alone (next/previous links) are not routes."""
    out, why, seen = [], [], set()
    for a in soup.select("a[href*='/route/']"):
        m = re.search(r"/route/(\d+)(?:$|[/?#])", a.get("href", ""))
        if not m:
            continue
        rid = m.group(1)
        box = a.find_parent(["tr", "p", "li"])
        g = None
        if box is not None and len(ws(box.get_text(" "))) < 200:
            for sp in box.select("span[class*=gb], td"):
                cand = grade_of(sp)
                if cand and (PROSE_GRADE.fullmatch(cand) or re.fullmatch(r"[0-9IVX][0-9a-zA-Z+/.-]{0,6}(?: [0-9][abc])?", cand)):
                    g = cand
                    break
        name = ws(re.sub(r"[★☆]", "", a.get_text(" ", strip=True)))
        if rid in skip_ids:
            continue
        if g is None or not name or rid in seen:
            continue
        seen.add(rid)
        if W.excluded_text(name):
            why.append(f"another route on the page is excluded: {name}")
        if W.in_text(name, text) and W.in_text(g, text):
            out.append(W.route_expected(name, g))
    return out, why


def area_id(url: str) -> str:
    m = re.search(r"/area/(\d+)", url)
    return m.group(1) if m else hashlib.sha1(url.encode()).hexdigest()[:12]


def page_point(raw: bytes):
    vals = dict(re.findall(rb'place:location:(latitude|longitude)"\s+content="(-?[\d.]+)"', raw))
    try:
        return float(vals[b"latitude"]), float(vals[b"longitude"])
    except (KeyError, ValueError):
        return None, None


def build_crag_item(url: str, raw: bytes, split_key: str) -> tuple[dict | None, list[str]]:
    soup = BeautifulSoup(raw, "html.parser")
    text = page_text(raw, url)
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    if W.excluded_text(title, url) or W.excluded_point(*page_point(raw)):
        return None, ["excluded area (integration check)"]
    divs = [d for d in soup.select("div.route[data-route-tick]")]
    if not (MIN_ROUTES <= len(divs) <= MAX_ROUTES):
        return None, [f"{len(divs)} routes on the page"]
    why, tags, routes, ids = [], ["multi_route_page"], [], set()
    for d in divs:
        r, rwhy, rtags = route_from_tick(d, text)
        if r is None:
            why += rwhy
            continue
        if W.excluded_text(r["route"]["name"]):
            why.append("excluded route")
        why += [f"{r['route']['name']}: {x}" for x in rwhy]
        tags += rtags
        routes.append(r["route"])
        ids.add(r["id"])
    names = [ws(r["name"]).lower() for r in routes]
    if len(names) != len(set(names)):
        why.append("two routes with the same name")
    extra, ewhy = other_routes(soup, ids, text)
    extra = [e for e in extra if ws(e["name"]).lower() not in names]
    why += ewhy
    if extra:
        tags.append("sidebar_route")
    if sum(1 for r in routes if (r["pitches"] or 0) >= 2) < 1:
        why.append("no multi-pitch route with a stated pitch count or table")
    if why:
        return None, why
    aid = area_id(url)
    return W.make_item(SITE, f"thecrag-a{aid}", url, text, routes + extra, tags=tags,
                       meta={"site": "thecrag.com", "kind": "crag_page", "area_id": aid,
                             "split_key": split_key, "routes": len(routes), "rights": "permission_held"}), []


def build_route_item(url: str, raw: bytes, split_key: str, tick: dict | None = None) -> tuple[dict | None, list[str]]:
    soup = BeautifulSoup(raw, "html.parser")
    text = page_text(raw, url)
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    why, tags = [], ["route_page"]
    if W.excluded_text(title) or W.excluded_point(*page_point(raw)):
        return None, ["excluded area (integration check)"]
    h1 = soup.find("h1")
    name_el = h1.select_one("[itemprop=name]") if h1 else None
    if name_el is None:
        return None, ["no route heading"]
    name = ws(name_el.get_text(" ", strip=True))
    grade_el = h1.select_one(".grade")
    grade = grade_of(grade_el)
    if grade_el is not None and SYSTEM_MARKER.match(ws(grade_el.get_text(" ", strip=True))):
        tags.append("grade_system_marker")
    lm = re.search(r"(?m)^- Length: (\d+)\s*(m|ft)\s*$", text)
    pm = re.search(r"(?m)^- Pitches: (\d+)\s*$", text)
    length = None
    if lm:
        if lm.group(2) != "m":
            why.append("length in feet")
        else:
            length = int(lm.group(1))
    tl = re.search(r",\s*(\d+)\s*(m|ft)\b", title)
    if tl and (length is None or int(tl.group(1)) != length):
        why.append(f"the title states {tl.group(0).strip(', ')} beside Length {length}")
    pitches = int(pm.group(1)) if pm else None
    if tick:
        h = tick.get("displayHeight")
        if length is not None and isinstance(h, list) and h and int(h[0]) != length:
            why.append(f"length {length} != crag data {h}")
        if pitches is not None and tick.get("pitches") and int(tick["pitches"]) != pitches:
            why.append(f"pitches {pitches} != crag data {tick['pitches']}")
    content = soup.select_one(".regions__content") or soup
    rows, problems = pitch_table(content)
    why += problems
    if rows:
        if pitches is not None and len(rows) != pitches:
            why.append(f"pitch table of {len(rows)} for Pitches: {pitches}")
        if pitches is None:
            pitches = len(rows)
        if all(r["grade"] is None for r in rows):
            tags.append("pitch_lengths_no_grades")
    else:
        tags.append("no_pitch_list")
    # grade citations ("4+,4+,4,5 |"): a grade list read by position must match the table
    seq = [r["grade"] for r in rows]
    for m in GRADE_LIST_TEXT.finditer(text):
        lst = m.group(1).split(",")
        if all(re.fullmatch(r"[0-9IVXA-Za-z+/.-]{1,6}", x) for x in lst) and any(re.search(r"\d", x) for x in lst):
            if lst != seq:
                why.append(f"a grade list {m.group(1)!r} that is not the pitch table")
                break
            tags.append("grade_citation_list")
    desc_el = content.select_one(".markdown")
    desc = desc_el.get_text("\n") if desc_el else ""
    pitches, dwhy, dtags = desc_checks(desc, pitches, length, grade, bool(rows))
    why += dwhy
    tags += dtags
    route = W.route_expected(name, grade, length, pitches, {r["number"]: r["grade"] for r in rows})
    for g in {r["grade"] for r in rows if r["grade"]} | ({grade} if grade else set()):
        if not W.in_text(g, text):
            why.append(f"grade {g!r} not in text")
    if not W.in_text(name, text):
        why.append("name not in text")
    rid = re.search(r"/route/(\d+)", url).group(1)
    extra, ewhy = other_routes(soup, {rid}, text)
    extra = [e for e in extra if ws(e["name"]).lower() != name.lower()]
    why += ewhy
    if extra:
        tags.append("sidebar_route")
    if why:
        return None, why
    return W.make_item(SITE, f"thecrag-r{rid}", url, text, [route] + extra, tags=tags,
                       meta={"site": "thecrag.com", "kind": "route_page", "route_id": rid,
                             "split_key": split_key, "rights": "permission_held"}), []


# --- discovery ----------------------------------------------------------------------

def children(raw: bytes, url: str) -> list[dict]:
    from ingest.sources import thecrag as T  # the ingest adapter's own child-area reader
    return T._area_from_soup(BeautifulSoup(raw, "html.parser"), url)["children"]


def _follow(cache: W.PageCache, url: str, names: list[str], log) -> str | None:
    for nm in names:
        raw = cache.get(url)
        if raw is None:
            return None
        kids = children(raw, url)
        hit = next((k for k in kids if ws(k["name"]).lower() == nm.lower()), None) or \
            next((k for k in kids if nm.lower() in ws(k["name"]).lower()), None)
        if hit is None:
            log(f"theCrag: no child {nm!r} under {url}")
            return None
        url = hit["url"]
    return url


def build(*, offline: bool = False, max_requests: int = 320, starts=STARTS, log=print) -> dict:
    cache = W.PageCache(SITE, max_requests=max_requests, offline=offline)
    items, skipped, blocked = [], {}, None
    try:
        for country, path in starts:
            start = _follow(cache, ROOT + country, path, log)
            if start is None:
                skipped[f"start:{country}/{'/'.join(path)}"] = ["start area not reached"]
                continue
            queue, fetched, crag_n, route_n, seen = [start], 0, 0, 0, set()
            while queue and fetched < AREA_FETCHES_PER_START and (crag_n < CRAG_PAGES_PER_START
                                                                  or route_n < ROUTE_PAGES_PER_START):
                url = queue.pop(0)
                if url in seen:
                    continue
                seen.add(url)
                raw = cache.get(url)
                fetched += 1
                if raw is None:
                    continue
                soup = BeautifulSoup(raw, "html.parser")
                divs = soup.select("div.route[data-route-tick]")
                if not divs:
                    kids = children(raw, url)
                    queue += [k["url"] for k in kids if not W.excluded_text(k["name"])]
                    continue
                key = area_id(url)
                if crag_n < CRAG_PAGES_PER_START:
                    item, why = build_crag_item(url, raw, key)
                    if item:
                        items.append(item)
                        crag_n += 1
                    else:
                        skipped[f"thecrag-a{key}"] = why
                if route_n >= ROUTE_PAGES_PER_START:
                    continue
                ticks = []
                for d in divs:
                    try:
                        t = json.loads(html_lib.unescape(d["data-route-tick"]))
                    except (KeyError, json.JSONDecodeError):
                        continue
                    a = d.select_one("a[href*='/route/']")
                    if a and str(t.get("pitches") or "").isdigit() and int(t["pitches"]) >= 2:
                        ticks.append((HOST + a["href"].split("#")[0], t))
                ticks.sort(key=lambda x: hashlib.sha256(x[0].encode()).hexdigest())
                for rurl, t in ticks[:1]:
                    rraw = cache.get(rurl)
                    if rraw is None:
                        continue
                    item, why = build_route_item(rurl, rraw, key, t)
                    if item:
                        items.append(item)
                        route_n += 1
                    else:
                        skipped[f"thecrag-r{re.search(r'/route/(\d+)', rurl).group(1)}"] = why
    except W.Blocked as e:
        blocked = str(e)
        log(f"theCrag refused a request, stopping: {e}")
    # every page already in the cache (an earlier walk, or a walk cut short by a refusal)
    from research.core import store
    built = {i["id"] for i in items} | set(skipped)
    for mk in store.list_keys(cache.prefix):
        if not mk.endswith(".json"):
            continue
        meta = store.read_json(mk)
        url = meta.get("url") or ""
        if not meta.get("ok"):
            continue
        raw = store.read_bytes(mk[:-5] + ".html")
        if "/route/" in url:
            rid = re.search(r"/route/(\d+)", url).group(1)
            if f"thecrag-r{rid}" in built:
                continue
            item, why = build_route_item(url, raw, f"route-{rid}")
            key = f"thecrag-r{rid}"
        elif b"data-route-tick" in raw:
            key = f"thecrag-a{area_id(url)}"
            if key in built:
                continue
            item, why = build_crag_item(url, raw, area_id(url))
        else:
            continue
        if item:
            items.append(item)
        else:
            skipped[key] = why
    uniq = {i["id"]: i for i in items}
    items = list(uniq.values())
    split = W.write_outputs(SITE, items, skipped, lambda i: i["meta"]["split_key"])
    summary = {"site": SITE, "items": len(items), "crag_pages": sum(1 for i in items if i["meta"]["kind"] == "crag_page"),
               "route_pages": sum(1 for i in items if i["meta"]["kind"] == "route_page"),
               "dev": len(split["dev"]), "test": len(split["test"]), "skipped": len(skipped),
               "requests": cache.fetched, "blocked": blocked}
    log(json.dumps(summary))
    return {"items": items, "split": split, "summary": summary, "skipped": skipped}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="cache only, no network")
    ap.add_argument("--max-requests", type=int, default=320)
    a = ap.parse_args()
    build(offline=a.offline, max_requests=a.max_requests)

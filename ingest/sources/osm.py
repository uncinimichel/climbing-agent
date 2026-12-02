"""OpenStreetMap — climbing objects in a bbox via the Overpass API.

Licence: OpenStreetMap data, (c) OpenStreetMap contributors, available under
the Open Database License (ODbL 1.0). Attribution is REQUIRED wherever this
data (or anything derived from it) is shown; derived databases that are
published must stay under ODbL (share-alike).

Tagging scheme: https://wiki.openstreetmap.org/wiki/Climbing
  - crags: `climbing=crag` / `climbing=area` (usually `type=site` relations,
    sometimes nodes/ways), plus `sport=climbing` natural features
    (natural=cliff/peak/rock/... with no route-level `climbing=*` tag)
  - routes: `climbing=route` (a way, bottom->top) or `climbing=route_bottom`
    (a node). `climbing=route_top` nodes are route ends, not routes.
  - grades under `climbing:grade:<system>`; plus `climbing:length`,
    `climbing:pitches`, `climbing:bolts`, `climbing:rock`, style flags
    `climbing:sport|trad|multipitch|toprope|...=yes`, `author` (first ascent).

Discovery is native bbox: ONE Overpass request per run (plan() returns a single
item; fetch() makes the call; parse() maps the whole answer). The verbatim
Overpass JSON is the raw payload, so every tag survives even when the mapper
can't place it in the shared schema.

Mapping rules (mechanical, never guessed):
  - route -> crag: relation membership first (a `climbing=crag` relation beats
    a `climbing=area` one), else the nearest named crag within 300 m (crag
    candidates before areas). Routes with neither go into ONE synthetic,
    clearly-labelled bucket crag (no coords, `source_id` "unattached") rather
    than inventing a crag name; their own coords stay in raw.
  - a `route_bottom` node that is the end of a `climbing=route` way is the
    same route, so it is not emitted twice.
  - unnamed crags/routes are skipped (name is the identity downstream); they
    remain in raw.
  - grade: first tagged system in GRADE_PREFERENCE, value verbatim; an
    unrecognised system is kept as `osm:<suffix>` rather than dropped/renamed.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import geo, schema

SOURCE_ID = "osm"
NEEDS_BROWSER = False
DELAY_S = 1.0

DEFAULT_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
UA = "climbing-agent-ingest/0.1 (bbox reader for OSM climbing tags; low volume)"
TIMEOUT_S = 90            # HTTP socket timeout; the query itself asks for 60s server-side
MAX_ATTEMPTS = 4          # total across ALL mirrors — never hammer
RETRIES_PER_MIRROR = 2    # on 429/502/504 only, with backoff
BACKOFF_S = 5.0
RETRY_CODES = {429, 502, 504}
ATTACH_RADIUS_M = 300

CRAG_VALUES = {"crag", "area"}
ROUTE_VALUES = {"route", "route_bottom"}

# OSM `climbing:grade:<suffix>` -> system tag, aligned with the tags the other
# adapters already emit ("french", "yds", "vscale", "uk_adjectival_tech") and
# with corpus/record/grades.json codes (UIAA, SX, N, Font, WI...) otherwise.
GRADE_SYSTEMS = {
    "uiaa": "uiaa",
    "french": "french",
    "yds_class": "yds",
    "yds": "yds",
    "saxon": "saxon",
    "nordic": "nordic",
    "font": "font",
    "fb": "font",
    "vermin": "vscale",
    "hueco": "vscale",
    "british_adjectival": "uk_adjectival",
    "british_technical": "uk_technical",
    "ewbank": "ewbank",
    "wi": "wi",
}
GRADE_PREFERENCE = ("uiaa", "french", "british_adjectival", "yds_class", "yds",
                    "saxon", "nordic", "ewbank", "font", "fb", "vermin", "hueco",
                    "british_technical", "wi")

FLAG_DISCIPLINES = {  # climbing:<flag>=yes -> taxonomy discipline code
    "sport": "sport", "trad": "trad", "multipitch": "multi-pitch",
    "toprope": "tr", "boulder": "bouldering", "ice": "ice", "mixed": "mixed",
    "aid": "aid", "deepwater": "deepwatersolo",
}

_NUM = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:m)?\s*$")
_INT = re.compile(r"^\s*(\d+)\s*$")


def overpass_urls() -> list[str]:
    env = os.environ.get("OVERPASS_URLS", "").strip()
    if env:
        return [u.strip() for u in env.split(",") if u.strip()]
    return list(DEFAULT_URLS)


def build_query(bbox: geo.Bbox) -> str:
    s, w, n, e = bbox
    b = f"{s},{w},{n},{e}"   # Overpass bbox order == ours: south,west,north,east
    return (
        "[out:json][timeout:60];\n"
        "(\n"
        f'  nwr["sport"="climbing"]({b});\n'
        f'  nwr["climbing"~"^(crag|area|route|route_bottom|route_top)$"]({b});\n'
        ")->.c;\n"
        "node.c; out;\n"               # body: tags + lat/lon
        "way.c; out center;\n"         # center + tags + node refs (route ends)
        "rel.c; out center;\n"         # center + tags + members (route membership)
    )


# --- transport -------------------------------------------------------------

def _post(url: str, query: str) -> dict:
    data = urllib.parse.urlencode({"data": query}).encode()
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.load(r)


def _run_query(query: str, urls: list[str] | None = None, sleep=time.sleep) -> dict:
    """Try mirrors in order. Per mirror: up to RETRIES_PER_MIRROR retries with
    backoff, only on 429/502/504; any other failure moves to the next mirror.
    Hard cap MAX_ATTEMPTS requests in total."""
    urls = urls if urls is not None else overpass_urls()
    attempts, errors = 0, []
    for url in urls:
        for retry in range(RETRIES_PER_MIRROR + 1):
            if attempts >= MAX_ATTEMPTS:
                break
            attempts += 1
            try:
                payload = _post(url, query)
                remark = payload.get("remark") or ""
                if "runtime error" in remark.lower():  # 200 with a server-side abort
                    errors.append(f"{url}: {remark[:160]}")
                    break
                payload["_endpoint"] = url
                return payload
            except urllib.error.HTTPError as e:
                errors.append(f"{url}: HTTP {e.code}")
                if e.code in RETRY_CODES and retry < RETRIES_PER_MIRROR and attempts < MAX_ATTEMPTS:
                    sleep(BACKOFF_S * (retry + 1))
                    continue
                break
            except (TimeoutError, OSError, ValueError) as e:  # URLError is an OSError
                errors.append(f"{url}: {type(e).__name__}: {e}")
                break
        if attempts >= MAX_ATTEMPTS:
            break
    raise RuntimeError(f"Overpass unavailable after {attempts} attempt(s): " + "; ".join(errors))


# --- contract --------------------------------------------------------------

def plan(bbox: geo.Bbox, session=None, root=None) -> list[dict]:
    s, w, n, e = bbox
    return [{"kind": "overpass_bbox", "id": f"{s},{w},{n},{e}",
             "name": f"overpass bbox {s},{w},{n},{e}"}]


def fetch(item: dict, session=None) -> dict:
    bbox = tuple(float(x) for x in item["id"].split(","))
    query = build_query(bbox)
    payload = _run_query(query)
    payload["_query"] = query
    return payload


def parse(item: dict, payload: dict, bbox: geo.Bbox) -> dict:
    elements = payload.get("elements") or []
    by_ref = {(el["type"], el["id"]): el for el in elements}

    crags_meta = []   # (el, lat, lon, kind)  kind: "crag" | "area"
    for el in elements:
        t = el.get("tags") or {}
        kind = _crag_kind(t)
        if not kind or not t.get("name"):
            continue
        lat, lon = _coords(el)
        if not geo.contains(bbox, lat, lon):
            continue
        crags_meta.append((el, lat, lon, kind))
    crag_keys = {(el["type"], el["id"]): kind for el, _, _, kind in crags_meta}

    # membership: route ref -> crag ref (crag relation beats area relation)
    member_of: dict[tuple, tuple] = {}
    for el, _, _, kind in sorted(crags_meta, key=lambda m: m[3] == "crag"):
        for m in el.get("members") or []:
            member_of[(m["type"], m["ref"])] = (el["type"], el["id"])

    # route_bottom nodes that end a climbing=route way are that route
    way_ends = set()
    for el in elements:
        if el["type"] == "way" and (el.get("tags") or {}).get("climbing") == "route":
            for nd in el.get("nodes") or []:
                way_ends.add(nd)

    routes_by_crag: dict[tuple, list] = {k: [] for k in crag_keys}
    unattached = []
    for el in elements:
        t = el.get("tags") or {}
        if t.get("climbing") not in ROUTE_VALUES or not t.get("name"):
            continue
        if el["type"] == "node" and t.get("climbing") == "route_bottom" and el["id"] in way_ends:
            continue
        lat, lon = _coords(el)
        if not geo.contains(bbox, lat, lon):
            continue
        r = _route(el)
        ref = (el["type"], el["id"])
        target = member_of.get(ref)
        if target is None:
            target = _nearest(lat, lon, crags_meta)
        if target is None:
            unattached.append(r)
        else:
            routes_by_crag[target].append(r)

    out = []
    for el, lat, lon, _ in crags_meta:
        t = el["tags"]
        rock = (t.get("climbing:rock") or "").strip().lower()
        out.append(schema.crag(
            SOURCE_ID, f"{el['type']}/{el['id']}", t["name"],
            lat=lat, lon=lon, url=_url(el),
            rock_type=rock if rock in schema.ROCK_TYPES else None,
            aspect=t.get("climbing:orientation") or None,
            description=t.get("description") or "",
            routes=routes_by_crag[(el["type"], el["id"])],
        ))
    if unattached:
        out.append(schema.crag(
            SOURCE_ID, "unattached", "Unattached OSM routes",
            description=(f"Synthetic container, not a place: OSM routes with no crag "
                         f"relation and no named crag within {ATTACH_RADIUS_M} m. "
                         "Each route's own coordinates are in the raw Overpass payload."),
            routes=unattached,
        ))
    return {"crags": out, "next": []}


# --- mapping helpers -------------------------------------------------------

def _crag_kind(t: dict) -> str | None:
    c = t.get("climbing")
    if c in CRAG_VALUES:
        return c
    if c is None and t.get("sport") == "climbing" and t.get("natural"):
        return "crag"
    return None


def _coords(el: dict) -> tuple[float | None, float | None]:
    if "lat" in el and "lon" in el:
        return el["lat"], el["lon"]
    c = el.get("center") or {}
    return c.get("lat"), c.get("lon")


def _url(el: dict) -> str:
    return f"https://www.openstreetmap.org/{el['type']}/{el['id']}"


def _nearest(lat, lon, crags_meta) -> tuple | None:
    for want in ("crag", "area"):
        best, best_d = None, None
        for el, clat, clon, kind in crags_meta:
            if kind != want:
                continue
            d = geo._haversine_m(lat, lon, clat, clon)
            if d <= ATTACH_RADIUS_M and (best_d is None or d < best_d):
                best, best_d = (el["type"], el["id"]), d
        if best:
            return best
    return None


def _grade(t: dict) -> tuple[str | None, str | None]:
    tagged = {k[len("climbing:grade:"):]: v.strip() for k, v in t.items()
              if k.startswith("climbing:grade:") and v and v.strip()}
    # plain `climbing:grade:<system>` only — sub-keys (`:min`, `:max`, `:mean`) stay in raw
    tagged = {k: v for k, v in tagged.items() if ":" not in k}
    for suffix in GRADE_PREFERENCE:
        if suffix in tagged:
            return tagged[suffix], GRADE_SYSTEMS[suffix]
    for suffix in sorted(tagged):
        return tagged[suffix], f"osm:{suffix}"
    return None, None


def _num(v) -> float | None:
    m = _NUM.match(v or "")
    if not m:
        return None
    x = float(m.group(1))
    return int(x) if x.is_integer() else x


def _int(v) -> int | None:
    m = _INT.match(v or "")
    return int(m.group(1)) if m else None


def _route(el: dict) -> dict:
    t = el.get("tags") or {}
    value, system = _grade(t)
    disciplines = [code for flag, code in FLAG_DISCIPLINES.items()
                   if (t.get(f"climbing:{flag}") or "").strip().lower() == "yes"]
    return schema.route(
        f"{el['type']}/{el['id']}", t["name"],
        grade_value=value, grade_system=system,
        length_m=_num(t.get("climbing:length")),
        pitches=_int(t.get("climbing:pitches")),
        bolts_count=_int(t.get("climbing:bolts")),
        disciplines=disciplines,
        fa=t.get("author") or None,
        url=_url(el),
        description=t.get("description") or "",
    )

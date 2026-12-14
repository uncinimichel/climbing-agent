"""Stage 1, Brief: place name -> point, radius, box, languages, research id.

Actions: brief.open, brief.get, brief.update, research.list, research.status.
The geocoder is the module attribute GEOCODER (tests replace it):
GEOCODER(query) -> {"name", "display_name", "lat", "lon", "country",
"country_code", "region", "osm"} or None when nothing is found.
"""
from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request

from research.core import ids, lineage, store
from research.core.actions import action
from research.core.schemas import validate

NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "climbing-research-app/0.1 (route research; low volume)"
_last_request = 0.0

# Local languages per country code (English is always added). Small on purpose:
# the human edits the brief's languages when this is wrong.
LANGUAGES = {
    "it": ["it"], "fr": ["fr"], "es": ["es"], "pt": ["pt"], "de": ["de"], "at": ["de"],
    "ch": ["de", "fr", "it"], "li": ["de"], "si": ["sl"], "hr": ["hr"], "ba": ["bs"],
    "me": ["sr"], "rs": ["sr"], "gr": ["el"], "bg": ["bg"], "ro": ["ro"], "cz": ["cs"],
    "sk": ["sk"], "pl": ["pl"], "be": ["nl", "fr"], "nl": ["nl"], "lu": ["fr", "de"],
    "ad": ["ca", "es", "fr"], "no": ["no"], "se": ["sv"], "fi": ["fi"], "dk": ["da"],
    "is": ["is"], "ie": ["ga"], "gb": [], "us": [], "ca": ["fr"], "au": [], "nz": [],
    "tr": ["tr"], "ma": ["ar", "fr"], "jo": ["ar"], "mx": ["es"], "ar": ["es"], "cl": ["es"],
    "jp": ["ja"], "cn": ["zh"], "hk": ["zh"], "th": ["th"], "vn": ["vi"],
}
# Regions whose local language differs from the country default, matched on the
# slug of any address part.
REGION_LANGUAGES = {"south-tyrol": ["it", "de"], "sudtirol": ["it", "de"], "alto-adige": ["it", "de"],
                    "catalonia": ["ca", "es"], "cataluna": ["ca", "es"], "basque-country": ["eu", "es"],
                    "wales": ["cy"], "aosta-valley": ["it", "fr"]}


def _hit(h: dict, query: str) -> dict:
    a = h.get("address", {})
    region = (a.get("state") or a.get("region") or a.get("province") or a.get("county")
              or a.get("state_district") or a.get("country") or "unknown")
    out = {"name": h.get("name") or query, "display_name": h.get("display_name", ""),
           "lat": float(h["lat"]), "lon": float(h["lon"]),
           "country": a.get("country") or "unknown", "country_code": (a.get("country_code") or "xx").lower(),
           "region": region, "address_parts": [v for v in a.values() if isinstance(v, str)],
           "kind": h.get("type") or h.get("category") or "", "category": h.get("category") or "",
           "osm": {"type": h.get("osm_type"), "id": h.get("osm_id")}}
    bb = h.get("boundingbox")
    if bb and len(bb) == 4:
        try:
            s_, n_, w_, e_ = (float(x) for x in bb)
            out["box_km"] = [round((n_ - s_) * 111.32, 1),
                             round((e_ - w_) * 111.32 * max(math.cos(math.radians(out["lat"])), 0.01), 1)]
        except ValueError:
            pass
    return out


def _search(query: str, limit: int) -> list[dict]:
    """One Nominatim search, at most one request per second."""
    global _last_request
    wait = 1.0 - (time.monotonic() - _last_request)
    if wait > 0:
        time.sleep(wait)
    qs = urllib.parse.urlencode({"q": query, "format": "jsonv2", "addressdetails": 1,
                                 "limit": limit, "accept-language": "en"})
    req = urllib.request.Request(f"{NOMINATIM}?{qs}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            hits = json.loads(r.read())
    finally:
        _last_request = time.monotonic()
    return [_hit(h, query) for h in hits]


def nominatim(query: str) -> dict | None:
    hits = _search(query, 1)
    return hits[0] if hits else None


def nominatim_many(query: str, limit: int = 5) -> list[dict]:
    return _search(query, limit)


GEOCODER = nominatim
LOOKUP = nominatim_many   # LOOKUP(query, limit) -> list of geocoder dicts, in the geocoder's order


def bbox(lat: float, lon: float, radius_km: float) -> list[float]:
    """[south, west, north, east] around the point (the ingest --bbox order)."""
    dlat = radius_km / 111.32
    dlon = radius_km / (111.32 * max(math.cos(math.radians(lat)), 0.01))
    return [round(lat - dlat, 5), round(lon - dlon, 5), round(lat + dlat, 5), round(lon + dlon, 5)]


def default_languages(country_code: str, address_parts=()) -> list[str]:
    langs = None
    for part in address_parts:
        for s in {ids.slug(x) for x in str(part).split("/")} | {ids.slug(part)}:
            if s in REGION_LANGUAGES:
                langs = REGION_LANGUAGES[s]
    langs = list(langs if langs is not None else LANGUAGES.get(country_code, []))
    return langs + (["en"] if "en" not in langs else [])


def _brief_key(rid: str) -> str:
    return f"{ids.research_prefix(rid)}/brief.json"


@action("brief.open", stage="brief", summary="Look up a place, set a radius in km, mint the research id and write brief.json",
        params={"type": "object", "additionalProperties": False, "required": ["place", "radius_km"],
                "properties": {"place": {"type": "string", "minLength": 1},
                               "radius_km": {"type": "number", "exclusiveMinimum": 0, "maximum": 500},
                               "languages": {"type": "array", "items": {"type": "string", "pattern": "^[a-z]{2,3}$"}},
                               "min_pitches": {"type": "integer", "minimum": 1},
                               "lat": {"type": "number", "minimum": -90, "maximum": 90},
                               "lon": {"type": "number", "minimum": -180, "maximum": 180},
                               "display_name": {"type": "string"}, "country_code": {"type": "string", "pattern": "^[A-Za-z]{2}$"},
                               "country": {"type": "string"}, "region": {"type": "string"}}})
def open_brief(actor, place, radius_km, languages=None, min_pitches=2, lat=None, lon=None,
               display_name=None, country_code=None, country=None, region=None):
    if (lat is None) != (lon is None):
        raise ValueError("give lat and lon together, or neither")
    if lat is not None:
        # The person chose this candidate from brief.lookup: honour it, do not ask the geocoder.
        hit = {"name": place, "display_name": display_name or place, "lat": lat, "lon": lon,
               "country": country or "unknown", "country_code": (country_code or "xx").lower(),
               "region": region or country or "unknown", "osm": None}
    else:
        hit = GEOCODER(place)
    if not hit:
        raise LookupError(f"place not found: {place!r}")
    while True:
        rid = ids.research_id(hit["country"], hit["region"], place)
        if not store.exists(_brief_key(rid)):
            break
    langs = list(dict.fromkeys(languages)) if languages else default_languages(
        hit["country_code"], hit.get("address_parts") or [hit["region"]])
    if "en" not in langs:
        langs.append("en")
    doc = {"research_id": rid,
           "place": {"query": place, "name": hit["name"], "display_name": hit.get("display_name", ""),
                     "lat": hit["lat"], "lon": hit["lon"], "country": hit["country"],
                     "country_code": hit["country_code"], "region": hit["region"],
                     "geocoder": "nominatim", "osm": hit.get("osm")},
           "radius_km": radius_km, "bbox": bbox(hit["lat"], hit["lon"], radius_km),
           "languages": langs, "route_filter": {"min_pitches": min_pitches}}
    run = lineage.start_run(rid, "brief", actor, {"place": place, "radius_km": radius_km})
    doc["lineage"] = lineage.envelope(research_id=rid, run=run, stage="brief", actor=actor)
    validate("brief", doc)
    store.write_json(_brief_key(rid), doc, overwrite=False)
    return {"research_id": rid, "run": run, "key": _brief_key(rid), "brief": doc}


@action("brief.lookup", stage="brief",
        summary="List the places the geocoder finds for a name (read-only), so a person can choose before brief.open",
        params={"type": "object", "additionalProperties": False, "required": ["place"],
                "properties": {"place": {"type": "string", "minLength": 1},
                               "limit": {"type": "integer", "minimum": 1, "maximum": 8}}})
def lookup_brief(actor, place, limit=5):
    out = []
    for hit in (LOOKUP(place, limit) or [])[:limit]:
        out.append({"name": hit["name"], "display_name": hit.get("display_name", ""),
                    "country": hit["country"], "country_code": hit["country_code"], "region": hit["region"],
                    "lat": hit["lat"], "lon": hit["lon"], "kind": hit.get("kind") or "",
                    "box_km": hit.get("box_km"),
                    "languages": default_languages(hit["country_code"], hit.get("address_parts") or [hit["region"]])})
    return {"place": place, "candidates": out}


@action("brief.get", stage="brief", summary="Read a research's brief",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def get_brief(actor, research_id):
    return {"research_id": research_id, "brief": store.read_json(_brief_key(research_id))}


@action("brief.update", stage="brief",
        summary="Change languages, radius_km or route_filter of a brief (same research id); recomputes the box",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"},
                               "radius_km": {"type": "number", "exclusiveMinimum": 0, "maximum": 500},
                               "languages": {"type": "array", "minItems": 1,
                                             "items": {"type": "string", "pattern": "^[a-z]{2,3}$"}},
                               "route_filter": {"type": "object", "additionalProperties": False,
                                                "properties": {"min_pitches": {"type": "integer", "minimum": 1},
                                                               "min_length_m": {"type": "number", "minimum": 0}}}}})
def update_brief(actor, research_id, radius_km=None, languages=None, route_filter=None):
    key = _brief_key(research_id)
    if not store.exists(key):
        raise LookupError(f"no research {research_id!r}")
    doc = store.read_json(key)
    new = dict(doc)
    if radius_km is not None:
        new["radius_km"] = radius_km
        new["bbox"] = bbox(doc["place"]["lat"], doc["place"]["lon"], radius_km)
    if languages is not None:
        langs = list(dict.fromkeys(languages))
        new["languages"] = langs + (["en"] if "en" not in langs else [])
    if route_filter is not None:
        new["route_filter"] = dict(route_filter)
    changed = {k: {"from": doc.get(k), "to": new[k]}
               for k in ("radius_km", "bbox", "languages", "route_filter") if new.get(k) != doc.get(k)}
    if not changed:
        return {"research_id": research_id, "run": None, "changed": {}, "brief": doc}
    run = lineage.start_run(research_id, "brief", actor, {"update": changed})
    new["lineage"] = lineage.envelope(research_id=research_id, run=run, stage="brief", actor=actor,
                                      derived_from=[])
    validate("brief", new)
    store.write_json(key, new)
    return {"research_id": research_id, "run": run, "changed": changed, "brief": new}


@action("research.list", stage="brief", summary="List every research with its place and radius (archived ones only when asked)",
        params={"type": "object", "additionalProperties": False, "properties": {"include_archived": {"type": "boolean"}}})
def list_research(actor, include_archived=False):
    out, archived = [], 0
    # a brief sits three folders down (country/region/place): no need to walk every capture
    for k in store.list_keys("research", max_depth=3):
        if k.endswith("/brief.json"):
            b = store.read_json(k)
            a = _archived(b["research_id"])
            if a:
                archived += 1
                if not include_archived:
                    continue
            out.append({"research_id": b["research_id"], "place": b["place"]["name"],
                        "lat": b["place"].get("lat"), "lon": b["place"].get("lon"),
                        "radius_km": b["radius_km"], "created_at": (b.get("lineage") or {}).get("created_at"),
                        **({"archived": a} if a else {})})
    return {"research": out, "archived": archived}


def _archive_key(rid: str) -> str:
    return f"{ids.research_prefix(rid)}/archived.json"


def _archived(rid: str) -> dict | None:
    k = _archive_key(rid)
    return store.read_json(k) if store.exists(k) else None


@action("research.archive", stage="brief", summary="Take a research out of the list (opened by mistake, a test). Nothing is deleted; research.restore brings it back",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "reason"],
                "properties": {"research_id": {"type": "string"}, "reason": {"type": "string", "minLength": 3}}})
def archive(actor, research_id, reason):
    if not store.exists(_brief_key(research_id)):
        raise LookupError(f"no such research: {research_id}")
    doc = {"research_id": research_id, "reason": reason, "by": actor, "at": lineage.now()}
    store.write_json(_archive_key(research_id), doc)
    return doc


@action("research.restore", stage="brief", summary="Bring an archived research back into the list",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def restore(actor, research_id):
    k = _archive_key(research_id)
    if not store.exists(k):
        raise LookupError(f"not archived: {research_id}")
    was = store.read_json(k)
    store.write_json(f"{ids.research_prefix(research_id)}/archived-history.json",
                     [*(store.read_json(f"{ids.research_prefix(research_id)}/archived-history.json") if store.exists(f"{ids.research_prefix(research_id)}/archived-history.json") else []),
                      {**was, "restored_by": actor, "restored_at": lineage.now()}])
    store.delete(k)
    return {"research_id": research_id, "restored": True}


def _count(prefix: str) -> dict:
    """Artefact files per first sub-folder (sources), sidecars excluded."""
    per: dict[str, int] = {}
    for k in store.list_keys(prefix):
        if k.endswith(lineage.SIDECAR):
            continue
        rest = k[len(prefix) + 1:]
        sub = rest.split("/", 1)[0] if "/" in rest else "."
        per[sub] = per.get(sub, 0) + 1
    return per


@action("research.status", stage="brief", summary="Per-stage counts and states for one research",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def status(actor, research_id):
    p = ids.research_prefix(research_id)
    if not store.exists(f"{p}/brief.json"):
        raise LookupError(f"no research {research_id!r}")
    st: dict = {"brief": {"state": "done"}}

    leads = store.read_json(f"{p}/leads.json")["leads"] if store.exists(f"{p}/leads.json") else None
    if leads is None:
        st["survey"] = {"state": "not started"}
    else:
        by_state, by_kind = {}, {}
        for lead in leads:
            by_state[lead.get("state")] = by_state.get(lead.get("state"), 0) + 1
            by_kind[lead.get("kind")] = by_kind.get(lead.get("kind"), 0) + 1
        st["survey"] = {"state": "done", "leads": len(leads), "by_state": by_state, "by_kind": by_kind}

    if store.exists(f"{p}/roster.json"):
        crags = store.read_json(f"{p}/roster.json")["crags"]
        routes = [r for c in crags for r in c.get("routes", [])]
        st["roster"] = {"state": "done", "crags": len(crags), "routes": len(routes),
                        "ticked": sum(1 for r in routes if r.get("ticked"))}
    else:
        st["roster"] = {"state": "not started"}

    for stage in ("capture", "extract", "match", "draft"):
        per = _count(f"{p}/{stage}")
        st[stage] = ({"state": "has output", "files": sum(per.values()), "by_folder": per}
                     if per else {"state": "not started"})
    if per:
        from research.stages.normalise import draft_keys
        st["draft"]["drafts"] = len(draft_keys(research_id))

    runs: dict[str, list[str]] = {}
    for k in store.list_keys(f"{p}/runs"):
        run = k.rsplit("/", 1)[1].removesuffix(".json")
        runs.setdefault(run.rsplit("-", 1)[0], []).append(run)
    # counted, not parsed: the log gains a line on every call, reads included
    log = store.read_bytes(f"{p}/log.jsonl") if store.exists(f"{p}/log.jsonl") else b""
    from research.core import progress
    return {"research_id": research_id, "stages": st, "now": progress.get(research_id),
            "runs": {s: sorted(r, key=lambda x: int(x.rsplit("-", 1)[1])) for s, r in runs.items()},
            "log_entries": sum(1 for line in log.splitlines() if line.strip())}

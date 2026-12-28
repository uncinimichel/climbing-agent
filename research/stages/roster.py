"""Stage 3, Roster: every known crag and route name for the research's place.

Actions: roster.build, roster.get, roster.tick.

roster.build runs the deterministic database scrapers of `ingest/` over the
brief's box (default camptocamp, osm, openbeta; ukc and thecrag only when asked,
always capped), then for every raw payload the scrapers stored writes

    capture/<source>/<capture_id>.json           the stored payload, verbatim bytes
    capture/<source>/<capture_id>.capture.json   its capture manifest entry
    extract/<source>/<capture_id>-<route>.json   one native record per route

and merges every crag and route name into roster.json. Curated routes in the
local corpus/record/ tree that fall inside the radius enter as source "legacy".

Evidence for structured databases: the native record is not re-written from the
ingest mapping. Each value is looked up in the stored payload and only kept if
it is there; the evidence quote is the verbatim value and the note names its
path in the payload ("json-path: $.payload.routes[3].locales[0].title").
A value not found in the payload is left null. Nothing about descent is
filled from a database; legacy descent text is copied verbatim when present.

Merging: crags and routes are merged only on exact normalised name (ids.slug)
within the same crag. Real cross-source matching is the Match stage's job.
INGEST(bbox, sources, caps) -> ingest run id is a module attribute tests replace.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import re
import sys
import threading
import unicodedata
from pathlib import Path

from research import grades
from research.core import ids, lineage, progress, store
from research.core.actions import action, require_human
from research.core.schemas import validate

DEFAULT_SOURCES = ["camptocamp", "osm", "openbeta"]
BROWSER_SOURCES = {"ukc", "thecrag"}
BROWSER_CAPS = {"max_crags": 5, "max_pages": 40}
DEFAULT_FILTER = {"min_pitches": 2, "min_length_m": 60}
RIGHTS = {"camptocamp": "open_licence", "osm": "open_licence", "openbeta": "open_licence",
          "ukc": "permission_held", "thecrag": "permission_held", "legacy": "own"}
MULTI_FACT = "multi-pitch"   # source states multi-pitch structure without a pitch count
LEGACY_DIR = Path(__file__).resolve().parents[2] / "corpus" / "record"

_NUM = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:m)?\s*$")   # "550", "30 m"; not "about 40"


# ---------------------------------------------------------------- ingest --

_LISTEN = threading.local()     # the build in this thread says what each database line says (run card)


def run_ingest(bbox, sources, caps) -> str:
    """Run the ingest scrapers in-process (their log goes to stderr)."""
    from ingest.runner import work_run
    from ingest.runstore import Run
    run = Run.create(tuple(bbox), list(sources), caps, {})
    run.on_log = getattr(_LISTEN, "cb", None)
    with contextlib.redirect_stdout(sys.stderr):
        work_run(run)
    return run.run_id


INGEST = run_ingest


def _capture_url(source: str, item: dict, key: str) -> str:
    if source == "camptocamp":
        return f"https://api.camptocamp.org/waypoints/{item['id']}"
    if source == "openbeta":
        return f"https://openbeta.io/areas/{item['id']}"
    if source == "osm":
        return f"https://overpass-api.de/api/interpreter?bbox={item.get('id')}"
    return item.get("url") or f"ingest://{source}/{key}"


# -------------------------------------------------------------- evidence --
#
# Structured evidence = {capture, path, key, quote}. `path` points into the captured
# JSON and pins every object on the way by its own id, e.g.
#   $.payload.routes[document_id=54558].height_diff_difficulties
#   $.payload.elements[type=way,id=101]["climbing:length"]
# `[k=v,...]` on a list picks the element whose keys equal those values; on an object it
# asserts them. `quote` is the value as written (strings verbatim, else JSON).

_SEG = re.compile(r'\.([A-Za-z_][A-Za-z0-9_]*)|\["((?:[^"\\]|\\.)*)"\]|\[(\d+)\]|\[([^\]]+)\]')


def key_seg(k: str) -> str:
    return f".{k}" if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k) else "[" + json.dumps(k) + "]"


def sel(**kv) -> str:
    return "[" + ",".join(f"{k}={v}" for k, v in kv.items()) + "]"


def _segments(path: str):
    if not path.startswith("$"):
        raise ValueError(f"path must start with $: {path!r}")
    i, out = 1, []
    while i < len(path):
        m = _SEG.match(path, i)
        if not m:
            raise ValueError(f"bad path {path!r} at {i}")
        name, quoted, index, selector = m.groups()
        if name is not None:
            out.append(("key", name))
        elif quoted is not None:
            out.append(("key", json.loads('"' + quoted + '"')))
        elif index is not None:
            out.append(("index", int(index)))
        else:
            out.append(("sel", dict(x.split("=", 1) for x in selector.split(","))))
        i = m.end()
    return out


def _step(node, seg):
    kind, arg = seg
    if kind == "key":
        if not isinstance(node, dict) or arg not in node:
            raise KeyError(arg)
        return node[arg]
    if kind == "index":
        if not isinstance(node, list) or arg >= len(node):
            raise KeyError(arg)
        return node[arg]
    ok = lambda o: isinstance(o, dict) and all(str(o.get(k)) == v for k, v in arg.items())
    if isinstance(node, dict):
        if not ok(node):
            raise KeyError(arg)
        return node
    hits = [o for o in node or [] if ok(o)] if isinstance(node, list) else []
    if len(hits) != 1:
        raise KeyError(f"{arg}: {len(hits)} matches")
    return hits[0]


def resolve(doc, path: str):
    """The value at path in doc. Raises KeyError when it does not resolve to exactly one value."""
    node = doc
    for seg in _segments(path):
        node = _step(node, seg)
    return node


def route_object(doc, path: str):
    """The object pinned by the path's first id selector (the route's own JSON object)."""
    node = doc
    for seg in _segments(path):
        node = _step(node, seg)
        if seg[0] == "sel":
            return node
    return doc


def written(v) -> str:
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)


def _ev(capture, path, key, raw):
    return {"capture": capture, "path": path, "key": key, "quote": written(raw)}


def _fld(capture, base, key, raw, value=None):
    return {"value": raw if value is None else value, "as_written": written(raw),
            "evidence": [_ev(capture, base + key_seg(key), key, raw)]}


def _other(capture, base, key, raw, label=None):
    o = {"key": key, "value": raw, "as_written": written(raw),
         "evidence": [_ev(capture, base + key_seg(key), key, raw)]}
    if label:
        o["label"] = label
    return o


def _ev_ok(ev, docs) -> bool:
    if "path" not in ev:
        return True
    doc = docs(ev["capture"])
    try:
        return doc is not None and written(resolve(doc, ev["path"])) == ev.get("quote")
    except (KeyError, ValueError):
        return False


def check_record(rec: dict, docs=None) -> tuple[dict | None, int]:
    """Resolve every evidence path in its capture; drop the fields that do not resolve to
    their quote. Returns (record or None when the name itself fails, fields dropped)."""
    cache = {}

    def load(key):
        if key not in cache:
            try:
                cache[key] = json.loads(store.read_bytes(key))
            except (KeyError, ValueError):
                cache[key] = None
        return cache[key]
    docs = docs or load
    dropped = 0

    def bad(o):
        evs = o.get("evidence")
        evs = evs if isinstance(evs, list) else [evs] if isinstance(evs, dict) else []
        return any(not _ev_ok(e, docs) for e in evs)

    def walk(o):
        nonlocal dropped
        if isinstance(o, dict):
            for k, v in list(o.items()):
                if k in ("lineage", "evidence"):
                    continue
                if isinstance(v, dict) and "evidence" in v and bad(v):
                    o[k] = None
                    dropped += 1
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in list(o):
                if isinstance(v, dict) and "evidence" in v and bad(v):
                    o.remove(v)
                    dropped += 1
                else:
                    walk(v)
    walk(rec)
    if rec.get("name") is None:
        return None, dropped
    if rec.get("descent") and rec["descent"].get("text") is None and rec["descent"].get("method") is None:
        rec["descent"] = None
    return rec, dropped


def _empty_record(source, url, sid, capture, language, name_field):
    return {"source": source, "source_url": url, "source_route_id": sid, "capture": capture,
            "language": language, "name": name_field, "crag": None, "sector": None, "grade": None,
            "length": None, "pitch_count": None, "pitches": [], "gear": None, "approach": None,
            "parking": None, "descent": None, "access_text": None, "restriction_text": None,
            "first_ascent": None, "description": None, "pictures": []}


def _alt(capture, base, key, raw, lang, of):
    return {"of": of, "value": raw, "language": lang, "as_written": raw,
            "evidence": [_ev(capture, base + key_seg(key), key, raw)]}


def _c2c_alts(capture, base, obj, chosen, of):
    """Titles of the same document in other languages: alternate names."""
    return [_alt(capture, f"{base}.locales{sel(lang=l['lang'])}", "title", l["title"], l["lang"], of)
            for l in obj.get("locales") or []
            if l.get("title") and l.get("lang") and l["title"] != chosen]


DURATION_LABEL = "duration code as given by the source (meaning not verified)"


def _title(capture, base, obj, want):
    """(field, lang) for the locale whose title is `want`."""
    for loc in obj.get("locales") or []:
        if loc.get("title") == want and loc.get("lang"):
            lb = f"{base}.locales{sel(lang=loc['lang'])}"
            return _fld(capture, lb, "title", want), loc["lang"]
    return None, None


# Camptocamp route keys. Mapped: title -> name, rock_free_rating -> grade (french; else
# global_rating -> grade (alpine)), summary -> description. No Camptocamp key means the
# climbing length: height_diff_difficulties is the VERTICAL height of the climbing section
# (a traversing route is longer), so it is kept under other_stated with a label, like
# everything else that is stated; route length stays empty.
SECTION_KEY, SECTION_LABEL = "height_diff_difficulties", "height of the climbing section (vertical)"
C2C_OTHER = ("global_rating", "rock_required_rating", "aid_rating", "engagement_rating", "risk_rating",
             "equipment_rating", "exposition_rock_rating", "height_diff_up", "height_diff_down",
             "height_diff_access", "difficulties_height", "elevation_min", "elevation_max", "route_length",
             "durations", "calculated_duration", "orientations", "climbing_outdoor_type", "configuration",
             "rock_types", "glacier_gear", "lift_access")


C2C_HEIGHTS = {"height_diff_up": "elevation_gain", "height_diff_down": "elevation_loss",
               "height_diff_difficulties": "climbing_height", "height_diff_access": "approach_height",
               "elevation_min": "elevation_min", "elevation_max": "elevation_max",
               "difficulties_height": "climbing_start_elevation"}
C2C_PARTS = {"global_rating": "alpine", "rock_required_rating": "obligatory", "aid_rating": "aid",
             "engagement_rating": "commitment", "risk_rating": "objective_danger",
             "equipment_rating": "equipment", "exposition_rock_rating": "exposure"}


def _c2c(raw, capture, crag, route):
    pay = raw.get("payload") or {}
    sid = str(route["source_id"])
    obj = next((d for d in pay.get("routes") or [] if str(d.get("document_id")) == sid), None)
    if obj is None:
        return None
    base = f"$.payload.routes{sel(document_id=sid)}"
    name, lang = _title(capture, base, obj, route["name"])
    if not name:
        return None
    rec = _empty_record("camptocamp", route.get("url") or "", sid, capture, lang, name)
    other = []
    if obj.get("rock_free_rating"):
        rec["grade"] = _fld(capture, base, "rock_free_rating", obj["rock_free_rating"],
                            {"value": obj["rock_free_rating"], "system": "french"})
    elif obj.get("global_rating"):
        rec["grade"] = _fld(capture, base, "global_rating", obj["global_rating"],
                            {"value": obj["global_rating"], "system": "alpine"})
    if obj.get("height_diff_difficulties") not in (None, ""):
        other.append(_other(capture, base, "height_diff_difficulties", obj["height_diff_difficulties"],
                            SECTION_LABEL))
    for loc in obj.get("locales") or []:
        if loc.get("summary") and loc.get("lang"):
            lb = f"{base}.locales{sel(lang=loc['lang'])}"
            if loc["lang"] == lang:
                rec["description"] = _fld(capture, lb, "summary", loc["summary"])
            else:   # another language than the record's: kept, not mixed into description
                other.append(_other(capture, lb, "summary", loc["summary"]))
    for k in C2C_OTHER:
        v = obj.get(k)
        if v in (None, "", []) or (rec["grade"] and rec["grade"]["evidence"][0]["key"] == k):
            continue
        other.append(_other(capture, base, k, v, DURATION_LABEL if k == "durations" else None))
    alts = _c2c_alts(capture, base, obj, route["name"], "route")
    if obj.get("climbing_outdoor_type") == "multi":
        rec["leftovers"] = [{"fact": MULTI_FACT,
                             "evidence": _ev(capture, base + ".climbing_outdoor_type", "climbing_outdoor_type", "multi")}]
    wp = pay.get("waypoint") or {}
    if str(wp.get("document_id")) == str(crag["source_id"]):
        wb = f"$.payload.waypoint{sel(document_id=wp['document_id'])}"
        rec["crag"], _ = _title(capture, wb, wp, crag["name"])
        alts += _c2c_alts(capture, wb, wp, crag["name"], "crag")
        linked = any(str(d.get("document_id")) == sid
                     for d in ((wp.get("associations") or {}).get("all_routes") or {}).get("documents") or [])
        if rec["crag"] and linked:   # why this route belongs to this summit: the summit lists it
            link = _ev(capture, f"{wb}.associations.all_routes.documents{sel(document_id=sid)}.document_id",
                       "document_id", int(sid) if sid.isdigit() else sid)
            link["note"] = "route-to-summit link: the summit's associated routes list this route"
            rec["crag"]["evidence"].append(link)
    # the same facts under their universal names (heights; grade parts), beside other_stated
    rec["heights"] = {name: _fld(capture, base, k, obj[k], {"value": obj[k], "unit": "m"})
                      for k, name in C2C_HEIGHTS.items() if isinstance(obj.get(k), (int, float))}
    if rec["grade"]:
        parts = grades.empty_parts()
        if obj.get("rock_free_rating"):
            parts["free"] = [{"value": obj["rock_free_rating"], "system": "french"}]
        for k, name in C2C_PARTS.items():
            if obj.get(k):
                parts[name] = str(obj[k])
        g = rec["grade"]["value"]
        g["original"], g["parts"] = g["value"], parts   # a data field, not a printed line
    # the site's own fields for the rock and the kind of route, under their universal names
    if obj.get("rock_types"):
        rec["rock_type"] = _fld(capture, base, "rock_types", obj["rock_types"], ", ".join(obj["rock_types"]))
    if obj.get("climbing_outdoor_type"):
        rec["climbing_type"] = _fld(capture, base, "climbing_outdoor_type", obj["climbing_outdoor_type"])
    rec["other_stated"] = other
    rec["alternate_names"] = alts
    return rec


# OSM route tags. Mapped: name, climbing:grade:<system> (the one ingest chose) -> grade,
# climbing:length (a plain number, optionally "m") -> length, climbing:pitches (an
# integer) -> pitch_count, description. `author` is not a defined climbing tag for the
# first ascent, so it goes to other_stated like every other tag.
OSM_SKIP = {"name", "sport", "climbing", "description"}
# Element bookkeeping, not climbing facts: never stored as other_stated.
OSM_META = {"type", "site", "website", "url", "created_by", "wikidata", "wikipedia", "image", "fixme",
            "FIXME", "note", "contact:website"}
OSM_META_PREFIX = ("wikimedia_commons", "source", "check_date", "image:")
# Alternate names: name:<lang> (language from the key), int_name, alt_name, old_name, loc_name.
OSM_ALT = {"int_name": None, "alt_name": None, "old_name": None, "loc_name": None}


def _osm_meta(k: str) -> bool:
    return k in OSM_META or k.startswith(OSM_META_PREFIX)


def _osm_alts(capture, base, tags, of):
    out = []
    for k, v in tags.items():
        lang = k[5:] if k.startswith("name:") and re.fullmatch(r"[a-z]{2,3}", k[5:]) else None
        if (lang or k in OSM_ALT) and isinstance(v, str) and v.strip() and v != tags.get("name"):
            out.append(_alt(capture, base, k, v, lang, of))
    return out


def _osm(raw, capture, crag, route):
    els = (raw.get("payload") or {}).get("elements") or []
    typ, _, oid = str(route["source_id"]).partition("/")
    el = next((e for e in els if e.get("type") == typ and str(e.get("id")) == oid), None)
    if el is None or not (el.get("tags") or {}).get("name"):
        return None
    t = el["tags"]
    base = f"$.payload.elements{sel(type=typ, id=oid)}.tags"
    rec = _empty_record("osm", route.get("url") or "", str(route["source_id"]), capture, "und",
                        _fld(capture, base, "name", t["name"]))
    used = set(OSM_SKIP)
    g = route.get("grade") or {}
    gk = next((k for k, v in t.items() if k.startswith("climbing:grade:") and ":" not in k[15:]
               and isinstance(v, str) and v.strip() == g.get("value")), None)
    if gk:
        rec["grade"] = _fld(capture, base, gk, t[gk], {"value": t[gk].strip(), "system": g.get("system")})
        used.add(gk)
    m = _NUM.match(t.get("climbing:length") or "")
    if m:
        x = float(m.group(1))
        rec["length"] = _fld(capture, base, "climbing:length", t["climbing:length"],
                             {"value": int(x) if x.is_integer() else x, "unit": "m"})
        used.add("climbing:length")
    if re.fullmatch(r"\s*\d+\s*", t.get("climbing:pitches") or ""):
        rec["pitch_count"] = _fld(capture, base, "climbing:pitches", t["climbing:pitches"], int(t["climbing:pitches"]))
        used.add("climbing:pitches")
    if t.get("description"):
        rec["description"] = _fld(capture, base, "description", t["description"])
    if (t.get("climbing:multipitch") or "").strip().lower() == "yes" and not rec["pitch_count"]:
        rec["leftovers"] = [{"fact": MULTI_FACT, "evidence": _ev(capture, base + key_seg("climbing:multipitch"),
                                                                 "climbing:multipitch", t["climbing:multipitch"])}]
    alts = _osm_alts(capture, base, t, "route")
    taken = used | {a["evidence"][0]["key"] for a in alts}
    rec["other_stated"] = [_other(capture, base, k, v) for k, v in t.items() if k not in taken and not _osm_meta(k)]
    ctyp, _, cid = str(crag["source_id"]).partition("/")
    cel = next((e for e in els if e.get("type") == ctyp and str(e.get("id")) == cid), None)
    if cel and (cel.get("tags") or {}).get("name") == crag["name"]:
        cb = f"$.payload.elements{sel(type=ctyp, id=cid)}.tags"
        rec["crag"] = _fld(capture, cb, "name", crag["name"])
        alts += _osm_alts(capture, cb, cel["tags"], "crag")
    rec["alternate_names"] = alts
    return rec


# OpenBeta climb keys: name, grades.<system key ingest chose> -> grade, length (> 0;
# -1 means unknown) -> length, pitches (the list of pitch objects) -> pitch_count,
# fa -> first_ascent, content.description -> description.
def _openbeta(raw, capture, crag, route):
    pay = raw.get("payload") or {}
    sid = str(route["source_id"])
    c = next((x for x in pay.get("climbs") or [] if str(x.get("uuid")) == sid), None)
    if c is None or c.get("name") != route["name"]:
        return None
    base = f"$.payload{sel(uuid=pay.get('uuid'))}.climbs{sel(uuid=sid)}"
    rec = _empty_record("openbeta", route.get("url") or "", sid, capture, "und", _fld(capture, base, "name", c["name"]))
    g = route.get("grade") or {}
    gk = next((k for k, v in (c.get("grades") or {}).items() if v and v == g.get("value")), None)
    if gk:
        rec["grade"] = _fld(capture, base + ".grades", gk, c["grades"][gk], {"value": c["grades"][gk], "system": g.get("system")})
    if isinstance(c.get("length"), (int, float)) and c["length"] > 0:
        rec["length"] = _fld(capture, base, "length", c["length"], {"value": c["length"], "unit": "m"})
    if c.get("pitches"):
        rec["pitch_count"] = _fld(capture, base, "pitches", c["pitches"], len(c["pitches"]))
    if c.get("fa"):
        rec["first_ascent"] = _fld(capture, base, "fa", c["fa"])
    if (c.get("content") or {}).get("description"):
        rec["description"] = _fld(capture, base + ".content", "description", c["content"]["description"])
    if pay.get("areaName") == crag["name"]:
        rec["crag"] = _fld(capture, f"$.payload{sel(uuid=pay.get('uuid'))}", "areaName", crag["name"])
    return rec


# UKClimbing route keys (the reader stores the crag page's own table row, corpus/tools/ukc_client.py):
# name, adjectival_grade + tech_grade -> grade (joined with a space, as UKC prints "E1 5b"),
# length_m -> length, pitches -> pitch_count, description, sector_name -> sector,
# discipline_label -> climbing_type, stars -> other_stated. The grade system is set only by the
# rule the legacy importer already used for UKC (corpus/tools/route_mapping.py writes UKC trad
# routes as BAS): BAS when UKC labels the route Trad and the grade has the British shape
# (the old Curation Studio used the same BAS pattern). Anything else (a Font "f6A" on a boulder problem, a
# sport grade) keeps its text and no system: nothing is converted.
UKC_BAS = re.compile(r"^(M|D|VD|HVD|MS|S|HS|MVS|VS|HVS|E\d{1,2})(\s\d[abc])?$")
UKC_LENGTH_NOTE = "UKC's own table names this number height; the reader stores it as length_m"


def _ukc(raw, capture, crag, route):
    pay = raw.get("payload") or {}
    sid = str(route["source_id"])
    obj = next((r for r in pay.get("routes") or [] if str(r.get("id")) == sid), None)
    if obj is None or not obj.get("name") or obj["name"] != route["name"]:
        return None
    base = f"$.payload.routes{sel(id=sid)}"
    rec = _empty_record("ukc", obj.get("url") or route.get("url") or "", sid, capture, "en",
                        _fld(capture, base, "name", obj["name"]))
    keys = [k for k in ("adjectival_grade", "tech_grade") if isinstance(obj.get(k), str) and obj[k].strip()]
    if keys:
        text = " ".join(obj[k].strip() for k in keys)
        trad = (obj.get("discipline_label") or "").strip().lower() == "trad"
        rec["grade"] = {"value": {"value": text, "system": "BAS" if trad and UKC_BAS.match(text) else None,
                                  "original": text},
                        "as_written": text, "evidence": [_ev(capture, base + key_seg(k), k, obj[k]) for k in keys]}
    if isinstance(obj.get("length_m"), (int, float)) and not isinstance(obj["length_m"], bool) and obj["length_m"] > 0:
        rec["length"] = _fld(capture, base, "length_m", obj["length_m"], {"value": obj["length_m"], "unit": "m"})
        rec["length"]["evidence"][0]["note"] = UKC_LENGTH_NOTE
    if isinstance(obj.get("pitches"), int) and not isinstance(obj["pitches"], bool) and obj["pitches"] > 0:
        rec["pitch_count"] = _fld(capture, base, "pitches", obj["pitches"])
    if isinstance(obj.get("description"), str) and obj["description"].strip():
        rec["description"] = _fld(capture, base, "description", obj["description"])
    if isinstance(obj.get("sector_name"), str) and obj["sector_name"].strip():
        rec["sector"] = _fld(capture, base, "sector_name", obj["sector_name"])
    if isinstance(obj.get("discipline_label"), str) and obj["discipline_label"].strip():
        rec["climbing_type"] = _fld(capture, base, "discipline_label", obj["discipline_label"])
    rec["other_stated"] = [_other(capture, base, "stars", obj["stars"], "stars as given by UKClimbing")] \
        if obj.get("stars") not in (None, "") else []
    item = raw.get("item") or {}
    if item.get("name") and item["name"] == crag["name"]:
        rec["crag"] = _fld(capture, "$.item", "name", item["name"])
    return rec


def _text_only(source, raw, capture, crag, route):
    """Sources without a converter (HTML pages): the name only, as a verbatim quote."""
    page = raw.get("payload")
    if not isinstance(page, str) or route["name"] not in page:
        return None
    return _empty_record(source, route.get("url") or "", str(route["source_id"]), capture, "und",
                         {"value": route["name"], "as_written": route["name"],
                          "evidence": [{"capture": capture, "quote": route["name"]}]})


def native_from_payload(source, raw, capture, crag, route) -> dict | None:
    """A native record for one ingest route, mapped from the stored payload by key
    (CONVERTERS is defined below the wiki line parser, which the wiki converter uses)."""
    return CONVERTERS.get(source, lambda *a: _text_only(source, *a))(raw, capture, crag, route)


# ---------------------------------------------------------------- legacy --

def _haversine_km(a_lat, a_lon, b_lat, b_lon) -> float:
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def legacy_routes(brief) -> list[dict]:
    """Curated routes within the radius: [{rel, raw_bytes, doc, area, area_index}]. [] if no tree."""
    root = Path(LEGACY_DIR)
    if not root.is_dir():
        return []
    try:
        areas = json.loads((root / "areas.json").read_text())["areas"]
    except (OSError, ValueError, KeyError):
        areas = []
    by_id = {a.get("id"): (i, a) for i, a in enumerate(areas)}
    lat0, lon0, rad = brief["place"]["lat"], brief["place"]["lon"], brief["radius_km"]
    out = []
    for p in sorted(root.glob("*/*/*/*.json")):
        try:
            data = p.read_bytes()
            doc = json.loads(data)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or not doc.get("name"):
            continue
        ai, area = by_id.get(doc.get("area_id"), (None, None))
        lat, lon = ((area or {}).get("lat"), (area or {}).get("lon"))
        if lat is None or lon is None:
            lat, lon = doc.get("lat"), doc.get("lon")
        own = lat is not None and lon is not None
        up, seen = area, set()
        while (lat is None or lon is None) and up and up.get("parent_id") not in seen:
            # a sector without a point of its own is where its crag is; a region is too wide to say
            seen.add(up.get("parent_id"))
            up = by_id.get(up.get("parent_id"), (None, None))[1]
            if up and up.get("kind") in ("crag", "sector"):
                lat, lon = up.get("lat"), up.get("lon")
        if lat is None or lon is None or _haversine_km(lat0, lon0, lat, lon) > rad:
            continue
        out.append({"rel": p.relative_to(root).as_posix(), "raw": data, "doc": doc, "area": area,
                    "area_index": ai,
                    # the crag's point only says "inside the radius"; it is never given as the sector's own
                    "lat": lat if own else None, "lon": lon if own else None, "near": (lat, lon)})
    return out


# Legacy record keys: name, original_grade (+ grade_system_code) -> grade, length_m -> length,
# pitches_count -> pitch_count, intro_html -> description, descent_notes -> descent text
# (verbatim; nothing else about descent is filled); the area's name -> crag.
# An old route is often on the list already, under the crag as another source names it ("Fairhead",
# not "Rathlin Wall"). Michel, 2026-12-28: join them when the name and the grade or the length
# agree, and show him the rest. Nothing is converted: the grades agree when the old record's own
# words ("E2", "5c") are both printed in the other one. Both records stay, so no value is lost.
JOIN_KM = 2.0
JOIN_M = 1.0


def _grade_words(grade) -> list[str]:
    text = str((grade or {}).get("original") or (grade or {}).get("value") or "")
    return re.findall(r"[A-Za-z0-9+-]+", text)


def agrees(entry: dict, rec: dict) -> bool:
    a, b = (rec.get("grade") or {}).get("value"), entry.get("grade")
    ours, theirs = _grade_words(a), _grade_words(b)
    if len(ours) >= 2 and theirs and ours[0] == theirs[0] and set(ours) <= set(theirs):
        return True
    m = ((rec.get("length") or {}).get("value") or {}).get("value")
    return m is not None and entry.get("length_m") is not None and abs(m - entry["length_m"]) <= JOIN_M


def _bare(name: str) -> str:
    return " ".join(_fold(name).split())


def same_named(roster, item, points: dict) -> list[dict]:
    """The entries of the same name within JOIN_KM of the old route. A crag with no point says
    nothing about where it is, so it never takes part unless an old record gave its place."""
    lat, lon = item["near"]
    out = []
    for c in roster.crags.values():
        at = (c["lat"], c["lon"]) if c.get("lat") is not None else points.get(c["id"])
        if at and _haversine_km(lat, lon, *at) <= JOIN_KM:
            out += [r for r in c["routes"] if _bare(r["name"]) == _bare(item["doc"]["name"])]
    return out


def native_from_legacy(item, capture, areas_capture) -> dict:
    d = item["doc"]
    base = f"${sel(id=d.get('id'))}"
    rec = _empty_record("legacy", f"corpus/record/{item['rel']}", str(d.get("id")), capture, "en",
                        _fld(capture, base, "name", d["name"]))
    if d.get("original_grade"):
        rec["grade"] = _fld(capture, base, "original_grade", d["original_grade"],
                            {"value": str(d["original_grade"]), "system": d.get("grade_system_code")})
    if isinstance(d.get("length_m"), (int, float)) and d["length_m"] > 0:
        rec["length"] = _fld(capture, base, "length_m", d["length_m"], {"value": d["length_m"], "unit": "m"})
    if isinstance(d.get("pitches_count"), int) and d["pitches_count"] > 0:
        rec["pitch_count"] = _fld(capture, base, "pitches_count", d["pitches_count"])
    if d.get("intro_html"):
        rec["description"] = _fld(capture, base, "intro_html", d["intro_html"])
    if d.get("descent_notes"):
        rec["descent"] = {"method": None, "text": _fld(capture, base, "descent_notes", d["descent_notes"]),
                          "steps": [], "abseil_count": None, "abseils": [], "rope_length": None,
                          "pictures": [], "map_features": []}
    if item["area"] and item["area"].get("name") and areas_capture:
        rec["crag"] = _fld(areas_capture, f"$.areas{sel(id=item['area']['id'])}", "name", item["area"]["name"])
    return rec


# ------------------------------------------------------------ wiki lines --
#
# The Irish climbing wiki lists a route as one line: "239. Girona  47m VS (4c, 4c)". The parser
# below fires only on that whole shape (guidebook number, name, length in m, grade, optionally
# bracketed pitch grades). Anything else is left exactly as it is. The grade is kept as printed
# (no system is guessed); a pitch count is given only when two or more grades are in brackets.

_TECH = r"\d[abc]\+?(?:/(?:\d?[abc]))?"
_GRADE_HEAD = r"(?:Mod|Diff|VDiff|VD|HVD|MS|HS|HVS|VS|XS|[MDS]|E\d{1,2})(?:/\d{1,2})?[+-]?"
_GRADE = (rf"{_GRADE_HEAD}(?:\s*\(\s*{_TECH}(?:\s*,\s*{_TECH})*\s*\)"
          rf"|\s+{_TECH}(?:\s*,\s*{_TECH})*)?")
_WIKI_LINE = re.compile(
    rf"^\s*(?:\d+[a-z]?(?:\.\d+)?\.|\d+[a-z]|\d+\.\d+)\s+(?P<name>\S.*?)\s+"
    rf"(?:(?P<len>\d+(?:\.\d+)?)\s*m\.?\s+)?(?P<grade>{_GRADE})\s*$")   # the length is often not printed
_BRACKET = re.compile(r"\(([^()]*)\)\s*$")
_NOT_ROUTE = re.compile(rf"^\s*(?:note\b.*|variations?(?:\s+(?:finish|start))?:?|direct\s+(?:finish|start):?"
                        rf"|\([a-z]\)\s+{_GRADE})\s*$", re.I)


def is_not_route_line(name: str) -> bool:
    """A wiki line that is a note, a variation heading or a bare "(a) E2 (5b/c)", not a route."""
    return bool(_NOT_ROUTE.match(name or ""))


def parse_wiki_line(name: str) -> dict | None:
    """{name, length_m, grade, pitches} for a line of the shape "<number> <name> <n>m <grade> [(pitch
    grades)]", else None. grade is the text as printed. pitches is the number of grades inside the
    brackets when there are two or more, else None (never guessed)."""
    m = _WIKI_LINE.match(name or "")
    if not m:
        return None
    grade = m.group("grade").strip()
    b = _BRACKET.search(grade)
    n = len([g for g in b.group(1).split(",") if g.strip()]) if b else 0
    x = float(m.group("len")) if m.group("len") else None
    return {"name": m.group("name").strip(), "length_m": None if x is None else int(x) if x.is_integer() else x,
            "grade": grade, "pitches": n if n >= 2 else None}


def _fold(name: str) -> str:
    """Case and accents removed: "Línea Mágica" and "linea magica" fold alike (spacing is kept)."""
    d = unicodedata.normalize("NFKD", name or "")
    return "".join(c for c in d if not unicodedata.combining(c)).casefold()


def same_name(a: str, b: str) -> bool:
    """Equal apart from case or accents: not a different name."""
    return _fold(a) == _fold(b)


def _add_other(target: dict, name: str) -> None:
    if name and not same_name(name, target["name"]) and not any(same_name(name, o) for o in target["other_names"]):
        target["other_names"].append(name)


IRISH_WIKI = "irishwiki"


# Irish climbing wiki: the stored payload is the page's HTML (MediaWiki parse API). A route is
# the bold the reader took as one (ingest/sources/irishwiki.py route_bolds; source id
# "<page>#n" is the n-th). Only a line of the whole shape is read: either the bold holds it
# ("239. Girona * 47m VS (4c, 4c)", parse_wiki_line) or the bold is the name and the text after
# it on the same line is "<n>m <grade>" ("Tapiola  10m VD"). The grade is kept as printed with
# no system (as the roster's wiki rule); a pitch count only from two or more bracketed pitch
# grades. Each value's evidence is its verbatim text in the page HTML, checked to be there; HTML
# has no per-value path, so the note names the payload path and the line as printed.
WIKI_HTML_PATH = '$.payload.parse.text["*"]'
_WIKI_TAIL = re.compile(rf"^\s*\**\s*(?:(?P<len>\d+(?:\.\d+)?)\s*m\.?(?:\s+|$))?(?P<grade>{_GRADE})?\s*$")
_WIKI_LEN = re.compile(r"\d+(?:\.\d+)?\s*m")


def _wiki_tail(bold) -> str:
    """The text after the bold up to the end of its line (a tag or a line break)."""
    out = []
    for s in bold.next_siblings:
        if not isinstance(s, str):
            break
        out.append(s.split("\n", 1)[0])
        if "\n" in s:
            break
    return "".join(out)


def _irishwiki(raw, capture, crag, route):
    from ingest.sources.irishwiki import route_bolds
    pay = raw.get("payload") or {}
    html = ((pay.get("parse") or {}).get("text") or {}).get("*")
    sid = str(route["source_id"])
    n = sid.rsplit("#", 1)[-1]
    if not isinstance(html, str) or not n.isdigit():
        return None
    found, _ = route_bolds(pay)
    if not 0 < int(n) <= len(found) or found[int(n) - 1]["name"] != route["name"]:
        return None
    b = found[int(n) - 1]
    whole = _WIKI_LINE.match(b["name"])
    if whole:
        line, m = b["raw_name"], whole
        name = m.group("name").strip()
        text = b["name"]
    else:
        tail = _wiki_tail(b["bold"])
        m = _WIKI_TAIL.match(tail)
        if m and not (m.group("len") or m.group("grade")):
            m = None
        line, name, text = re.sub(r"\s+", " ", f"{b['raw_name']} {tail}").strip(), b["name"], tail

    def fld(value, quote):
        if quote not in html:
            return None
        return {"value": value, "as_written": quote,
                "evidence": [{"capture": capture, "quote": quote,
                              "note": f'in the page HTML at {WIKI_HTML_PATH}, on the line "{line}"'}]}
    nf = fld(name, name)
    if nf is None:
        return None
    rec = _empty_record(IRISH_WIKI, route.get("url") or "", sid, capture, "en", nf)
    if m and m.group("grade"):
        g = m.group("grade").strip()
        rec["grade"] = fld({"value": g, "system": None, "original": g}, g)
        br = _BRACKET.search(g)
        grades_in = [x for x in br.group(1).split(",") if x.strip()] if br else []
        if len(grades_in) >= 2:
            rec["pitch_count"] = fld(len(grades_in), br.group(0))
            if rec["pitch_count"]:
                rec["pitch_count"]["evidence"][0]["note"] += " (one pitch grade each, in brackets)"
    if m and m.group("len"):
        x = float(m.group("len"))
        rec["length"] = fld({"value": int(x) if x.is_integer() else x, "unit": "m"},
                            _WIKI_LEN.match(text, m.start("len")).group(0))
    title = pay["parse"].get("title")
    if title and title.replace("_", " ") == crag["name"]:
        rec["crag"] = _fld(capture, "$.payload.parse", "title", title, crag["name"])
    return rec


CONVERTERS = {"camptocamp": _c2c, "osm": _osm, "openbeta": _openbeta, "ukc": _ukc, IRISH_WIKI: _irishwiki}


def source_warnings(country_code, used, known, region=None) -> list[str]:
    """Sentences about sources the roster cannot know it lacks (not the defaults, a hint only)."""
    from research.stages import survey
    out = []
    wiki = next((d for d in survey._defaults() if d["source"] == IRISH_WIKI), None)
    if wiki and survey.covers(wiki, country_code, region) and IRISH_WIKI in known and IRISH_WIKI not in used:
        out.append("The Irish climbing wiki was not read, and it is the main route list for Ireland and "
                   "Northern Ireland: build the route list again and tick it.")
    return out


def build_warnings(counts, brief, routes, no_position, searched, used, known) -> list[str]:
    """Plain sentences for the build result: failed sources, an empty search, crags the radius could not judge."""
    out = [f"{s} did not answer: its crags and routes are missing from this list"
           for s, n in counts.items() if n.get("status") == "failed"]
    flt = brief.get("route_filter") or {}
    if searched == 0 and routes > 0:
        out.append(f"no route in the list has {flt.get('min_pitches', DEFAULT_FILTER['min_pitches'])} "
                   "pitches or more: nothing will be searched")
    if no_position:
        k = len(no_position)
        out.append("1 crag has no position, so the radius was not applied to it" if k == 1 else
                   f"{k} crags have no position, so the radius was not applied to them")
    return out + [w for w in source_warnings(brief["place"].get("country_code"), used, known, brief["place"].get("region"))
                  if not any("Irish climbing wiki" in x for x in out)]


LIMITS = {"max_crags": {"default": BROWSER_CAPS["max_crags"], "min": 1, "max": 500},
          "max_pages": {"default": BROWSER_CAPS["max_pages"], "min": 1, "max": 5000}}


def databases(research_id: str) -> list[dict]:
    """Every database a roster build can read for this place. `always`: read by every build;
    the others only when the build names them. `approved`: its lead on the Leads screen is
    approved (no lead yet counts as not approved). `slow`: read in a browser, under the
    limits. `read`: the last build asked it."""
    from ingest.sources import REGISTRY
    from research.stages import survey
    p = _p(research_id)
    brief = store.read_json(f"{p}/brief.json")
    leads = store.read_json(f"{p}/leads.json")["leads"] if store.exists(f"{p}/leads.json") else []
    runs = sorted((k for k in store.list_keys(f"{p}/runs") if re.search(r"/roster-\d+\.json$", k)),
                  key=lambda k: int(k.rsplit("-", 1)[1].split(".")[0]))
    last = set((store.read_json(runs[-1]).get("params") or {}).get("sources") or []) if runs else set()
    out = []
    for d in survey._defaults():
        if d["source"] not in REGISTRY or not survey.covers(d, brief["place"].get("country_code"), brief["place"].get("region")):
            continue
        site = survey._site(d["url"])
        lead = next((l for l in leads if l.get("default_database") and l.get("url") and survey._site(l["url"]) == site), None)
        out.append({"source": d["source"], "title": d["title"], "always": d["source"] in DEFAULT_SOURCES,
                    "slow": d["source"] in BROWSER_SOURCES, "lead_state": lead["state"] if lead else None,
                    "approved": bool(lead and lead["state"] == "approved"), "read": d["source"] in last})
    return out


def notes(research_id: str, routes: int) -> list[str]:
    """What a person must know about a route list before trusting it is complete: approved
    databases the last build did not read, and a list with no route in it."""
    out = [f"{d['title']} is approved but was not read for this route list: build the route list again and tick it."
           for d in databases(research_id) if d["approved"] and not d["always"] and not d["read"]]
    if routes == 0:
        out.append("The databases returned no route for this place. Tick the other approved databases and build "
                   "again, or widen the radius: the place may be bigger than the circle.")
    return out


# ---------------------------------------------------------------- roster --

def _p(rid: str) -> str:
    return ids.research_prefix(rid)


def _record_facts(route: dict) -> tuple[bool, float | None]:
    """(source states multi-pitch, tallest stated climbing-section height) from the route's records."""
    multi, section = False, None
    for src in route["sources"]:
        k = src.get("record")
        if not (k and store.exists(k)):
            continue
        rec = store.read_json(k)
        multi = multi or any(x.get("fact") == MULTI_FACT for x in rec.get("leftovers", []))
        for o in rec.get("other_stated", []):
            v = o.get("value")
            if o.get("key") == SECTION_KEY and isinstance(v, (int, float)) and not isinstance(v, bool):
                section = max(section or 0, v)
    return multi, section


def search_reason(route: dict, flt: dict) -> str | None:
    """Why a route gets a per-route search, or None. The climbing-section height (vertical)
    is used only here, as a lower bound on length; it is never copied into a length field."""
    mp, ml = flt.get("min_pitches", DEFAULT_FILTER["min_pitches"]), flt.get("min_length_m", DEFAULT_FILTER["min_length_m"])
    if route.get("ticked"):
        return "ticked by hand"
    if route.get("old_draft"):
        return None             # nobody reviewed it: a person ticks it before searches are spent on it
    if route.get("pitches") is not None and route["pitches"] >= mp:
        return f"{route['pitches']} pitches >= {mp}"
    if route.get("length_m") is not None and route["length_m"] >= ml:
        return f"length {route['length_m']:g} m >= {ml:g} m"
    multi, section = _record_facts(route)
    if multi and mp <= 2:
        return "source states multi-pitch"
    if section is not None and section >= ml:
        return f"flagged from climbing-section height ({section:g} m vertical >= {ml:g} m)"
    return None


def record_kinds(route: dict) -> tuple[list[str], list[str]]:
    """(kinds, forms) the route's databases state with their own coded values, or name in
    their own words (research/climbtypes.py). For listing and filtering only: it never
    decides which routes are searched, and a route no database names a kind for has none."""
    from research import climbtypes
    kinds, forms = [], []

    def add(codes):
        for c in codes:
            into = forms if climbtypes.is_form(c) else kinds
            if c not in into:
                into.append(c)
    for src in route["sources"]:
        k = src.get("record")
        if not (k and store.exists(k)):
            continue
        rec = store.read_json(k)
        site = rec.get("source")
        ct = (rec.get("climbing_type") or {}).get("value")
        if ct:
            coded = climbtypes.from_site(site, "climbing_outdoor_type", ct)
            add(coded or climbtypes.kinds_of(ct) + climbtypes.forms_of(ct))
        for o in rec.get("other_stated", []):
            add(climbtypes.from_site(site, o.get("key"), o.get("value")))
    return kinds, forms


def _flag(route: dict, flt: dict) -> None:
    route["kinds"], route["forms"] = record_kinds(route)
    why = search_reason(route, flt)
    route["search"] = why is not None
    if why:
        route["search_reason"] = why
    else:
        route.pop("search_reason", None)


def _write_capture(rid, run, actor, source, url, data: bytes, fetched_at) -> str:
    cid = ids.capture_id(url)
    key = f"{_p(rid)}/capture/{source}/{cid}.json"
    common = dict(research_id=rid, run=run, stage="capture", actor=actor)
    lineage.write_bytes(key, data, **common)
    entry = {"capture_id": cid, "source": source, "url": url, "lead_id": None, "source_plan": None,
             "status": "ok", "reason": None, "fetched_at": fetched_at, "http_status": None,
             "content_type": "application/json", "bytes": len(data),
             "sha256": hashlib.sha256(data).hexdigest(), "raw_key": key, "text_key": None,
             "rights": RIGHTS.get(source, "copyrighted"), "parent": None}
    validate("capture", {**entry, "lineage": lineage.envelope(**common)})
    lineage.write_json(f"{_p(rid)}/capture/{source}/{cid}.capture.json", entry, **common)
    return key


def _write_native(rid, run, actor, source, capture, rec, counts=None) -> str | None:
    rec, dropped = check_record(rec)
    if counts is not None:
        counts["dropped_fields"] = counts.get("dropped_fields", 0) + dropped
    if rec is None:
        return None
    key = f"{_p(rid)}/extract/{source}/{ids.slug(rec['source_route_id'] or rec['name']['value'])}.json"
    validate("native-record", {**rec, "lineage": lineage.envelope(research_id=rid, run=run, stage="extract",
                                                                    actor=actor, derived_from=[capture])})
    lineage.write_json(key, rec, research_id=rid, run=run, stage="extract", actor=actor, derived_from=[capture])
    return key


OUTSIDE_LIMIT = 30


def outside_list(found, limit=OUTSIDE_LIMIT) -> list[dict]:
    """The crags the build trimmed for lying beyond the radius, nearest first, at most `limit`.
    One entry per (source, name); distance rounded to 0.1 km."""
    seen = {}
    for c in found:
        seen.setdefault((c["source"], c["name"]), c)
    rows = [{"name": c["name"], "source": c["source"], "distance_km": round(c["distance_km"], 1),
             "routes": int(c["routes"])} for c in seen.values()]
    rows.sort(key=lambda c: (c["distance_km"], c["name"], c["source"]))
    return rows[:limit]


def widen_suggestion(outside, step=5) -> dict | None:
    """Smallest radius (a multiple of `step` km) that takes in the nearest outside crag that has
    routes, with the outside crags and routes inside that radius. Arithmetic only."""
    withr = [c for c in outside if c["routes"] > 0]
    if not withr:
        return None
    radius = math.ceil(min(c["distance_km"] for c in withr) / step) * step
    if radius <= 0:
        radius = step
    inside = [c for c in outside if c["distance_km"] <= radius]
    return {"radius_km": radius, "crags": len(inside), "routes": sum(c["routes"] for c in inside)}


class _Roster:
    def __init__(self, brief):
        self.brief = brief
        self.crags = {}

    def crag(self, name, lat, lon, ref):
        cid = ids.slug(name)
        c = self.crags.get(cid)
        if c is None:
            c = self.crags[cid] = {"id": cid, "name": name, "other_names": [], "lat": lat, "lon": lon,
                                   "distance_km": None, "sources": [], "routes": []}
        if c.get("lat") is None and lat is not None:
            c["lat"], c["lon"] = lat, lon
        if c.get("lat") is not None:
            c["distance_km"] = round(_haversine_km(self.brief["place"]["lat"], self.brief["place"]["lon"],
                                                   c["lat"], c["lon"]), 2)
        _add_other(c, name)
        if ref not in c["sources"]:
            c["sources"].append(ref)
        return c

    def route(self, crag, name, ref, grade, pitches, length_m, also=()):
        """One entry per (source, source_id). Same-named records merge only across sources."""
        key = (ref["source"], ref.get("source_id"))
        r = next((x for x in crag["routes"]
                  if any((s["source"], s.get("source_id")) == key for s in x["sources"])), None)
        if r is None:
            base = f"{crag['id']}/{ids.slug(name)}"
            r = next((x for x in crag["routes"] if x["id"] == base
                      and all(s["source"] != ref["source"] for s in x["sources"])), None)
            if r is None:
                rid = base
                if any(x["id"] == base for x in crag["routes"]):
                    rid = f"{base}-{ids.slug(str(ref.get('source_id')))}"
                r = {"id": rid, "name": name, "other_names": [], "grade": None, "pitches": None,
                     "length_m": None, "sources": [], "ticked": False, "search": False}
                crag["routes"].append(r)
        for a in also:
            if a != crag["id"] and a not in r.setdefault("also_listed_under", []):
                r["also_listed_under"].append(a)
        _add_other(r, name)
        if ref not in r["sources"]:
            r["sources"].append(ref)
        r["grade"] = r.get("grade") or grade
        r["pitches"] = r.get("pitches") if r.get("pitches") is not None else pitches
        r["length_m"] = r.get("length_m") if r.get("length_m") is not None else length_m
        return r

    def doc(self, rid):
        flt = self.brief.get("route_filter") or {}
        crags = sorted(self.crags.values(), key=lambda c: (c.get("distance_km") is None, c.get("distance_km") or 0, c["name"]))
        for c in crags:
            c["routes"].sort(key=lambda r: r["name"].lower())
            for r in c["routes"]:
                _flag(r, flt)
        return {"research_id": rid, "crags": crags}


def _carry_over(roster, old, rebuilt):
    """Keep ticks (matched by route id or by any (source, source_id)) and routes
    from sources this build did not re-run. Stale rebuilt routes go unless ticked."""
    by_ref, by_id = {}, {}
    for c in roster.crags.values():
        for r in c["routes"]:
            by_id[r["id"]] = r
            for s in r["sources"]:
                by_ref[(s["source"], s.get("source_id"))] = r
    for oc in old.get("crags", []):
        for orr in oc["routes"]:
            hit = by_id.get(orr["id"]) or next(
                (by_ref[(s["source"], s.get("source_id"))] for s in orr["sources"]
                 if (s["source"], s.get("source_id")) in by_ref), None)
            if hit is not None:
                hit["ticked"] = hit["ticked"] or orr.get("ticked", False)
                continue
            keep = [s for s in orr["sources"] if s["source"] not in rebuilt]
            if not keep and not orr.get("ticked"):
                continue
            if is_not_route_line(orr["name"]) and not orr.get("ticked"):
                continue
            c = roster.crag(oc["name"], oc.get("lat"), oc.get("lon"), oc["sources"][0]) if oc["sources"] else \
                roster.crags.setdefault(oc["id"], {**oc, "routes": []})
            for s in keep or orr["sources"]:
                line = parse_wiki_line(orr["name"])   # a raw wiki line from an earlier build
                r = roster.route(c, line["name"] if line else orr["name"], s,
                                 orr.get("grade") or (line and {"value": line["grade"], "system": None,
                                                                "original": line["grade"]}) or None,
                                 orr.get("pitches") if orr.get("pitches") is not None else line and line["pitches"],
                                 orr.get("length_m") if orr.get("length_m") is not None else line and line["length_m"],
                                 orr.get("also_listed_under", []))
                if line:
                    _add_other(r, orr["name"])
                r["ticked"] = r["ticked"] or orr.get("ticked", False)
                by_id[orr["id"]] = r


@action("roster.build", stage="roster",
        summary="Run the database scrapers over the brief's box, write captures and native records, merge roster.json",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"},
                               "sources": {"type": "array", "items": {"type": "string"}},
                               "max_crags": {"type": "integer", "minimum": 1, "maximum": 500},
                               "max_pages": {"type": "integer", "minimum": 1, "maximum": 5000},
                               "ingest_run": {"type": "string", "description": "reuse a finished ingest run"},
                               "legacy": {"type": "boolean"}}})
def build(actor, research_id, sources=None, max_crags=None, max_pages=None, ingest_run=None, legacy=True):
    from ingest.runstore import Run
    from ingest.sources import REGISTRY
    p = _p(research_id)
    brief = store.read_json(f"{p}/brief.json")
    srcs = list(dict.fromkeys(DEFAULT_SOURCES + list(sources or [])))
    unknown = [s for s in srcs if s not in REGISTRY]
    if unknown:
        raise ValueError(f"unknown source(s) {unknown}; have {sorted(REGISTRY)}")
    caps = {"max_crags": max_crags, "max_pages": max_pages}
    if BROWSER_SOURCES & set(srcs):
        caps = {k: caps[k] or v for k, v in BROWSER_CAPS.items()}
    bbox = tuple(brief["bbox"])
    try:
        return _build(actor, research_id, srcs, caps, bbox, ingest_run, legacy, brief, p)
    finally:
        progress.clear(research_id, "roster")     # what it was doing is shown only while it runs


def _build(actor, research_id, srcs, caps, bbox, ingest_run, legacy, brief, p):
    from ingest.runstore import Run
    from ingest.sources import REGISTRY
    if ingest_run is None:
        progress.say(research_id, "roster", f"Asking the databases for crags and routes: {', '.join(srcs)}",
                     detail="the slow part; a database read in a browser can take minutes")
        first = f"Asking the databases for crags and routes: {', '.join(srcs)}"
        _LISTEN.cb = lambda msg: progress.say(research_id, "roster", first, detail=re.sub(r"\s+", " ", msg)[:200])
        try:
            ingest_run = INGEST(bbox, srcs, caps)
        finally:
            _LISTEN.cb = None
    irun = Run.load(ingest_run)
    srcs = list(irun.manifest["sources"])     # a build from an earlier read says what that read asked
    status = irun.manifest.get("status", {})
    run = lineage.start_run(research_id, "roster", actor,
                            {"sources": srcs, "caps": caps, "ingest_run": ingest_run})

    old = store.read_json(f"{p}/roster.json") if store.exists(f"{p}/roster.json") else {"crags": []}
    roster = _Roster(brief)
    lat0, lon0, rad = brief["place"]["lat"], brief["place"]["lon"], brief["radius_km"]
    natives, counts = [], {}
    not_routes = 0   # wiki lines that are notes or variation headings, not routes
    outside = []   # crags trimmed for lying beyond the radius: name, source, distance, routes listed
    for source in irun.manifest["sources"]:
        n = counts.setdefault(source, {"status": status.get(source), "captures": 0, "crags": 0,
                                       "routes": 0, "records": 0, "trimmed_crags": 0, "unparsed": 0,
                                       "also_listed": 0})
        listings = {}   # route source_id -> [(crag route count, order, raw, capture, crag, route)]
        raw_dir = irun.dir / "raw" / source
        progress.say(research_id, "roster", f"Reading what {source} returned", done=list(irun.manifest["sources"]).index(source),
                     total=len(irun.manifest["sources"]), detail=f"{len(roster.crags)} crags so far")
        for f in sorted(raw_dir.glob("*.json")) if raw_dir.is_dir() else []:
            data = f.read_bytes()
            raw = json.loads(data)
            item = raw.get("item") or {}
            capture = _write_capture(research_id, run, actor, source, _capture_url(source, item, f.stem),
                                     data, raw.get("fetched_at") or lineage.now())
            n["captures"] += 1
            try:
                parsed = REGISTRY[source].parse(item, raw.get("payload"), bbox)["crags"]
            except Exception:
                n["unparsed"] += 1
                continue
            for crag in parsed:
                lat, lon = crag.get("lat"), crag.get("lon")
                if lat is not None and lon is not None and _haversine_km(lat0, lon0, lat, lon) > rad:
                    n["trimmed_crags"] += 1
                    outside.append({"name": crag["name"], "source": source,
                                    "distance_km": _haversine_km(lat0, lon0, lat, lon),
                                    "routes": len(crag["routes"])})
                    continue
                roster.crag(crag["name"], lat, lon, {"source": source, "source_id": str(crag["source_id"]),
                                                     "url": crag.get("url"), "capture": capture})
                n["crags"] += 1
                for route in crag["routes"]:
                    listings.setdefault(str(route["source_id"]), []).append(
                        (len(crag["routes"]), len(listings), raw, capture, crag, route))
        # one source id -> one record, under the most specific crag (the one listing fewest routes)
        for sid, found in listings.items():
            found.sort(key=lambda x: (x[0], x[1]))
            _, _, raw, capture, crag, route = found[0]
            if is_not_route_line(route["name"]):
                not_routes += 1
                continue
            line = parse_wiki_line(route["name"])
            also = list(dict.fromkeys(ids.slug(x[4]["name"]) for x in found[1:]))
            n["routes"] += 1
            n["also_listed"] += 1 if also else 0
            rec = native_from_payload(source, raw, capture, crag, route)
            key = _write_native(research_id, run, actor, source, capture, rec, n) if rec else None
            if key:
                natives.append(key)
                n["records"] += 1
            rc = roster.crags[ids.slug(crag["name"])]
            entry = roster.route(rc, line["name"] if line else route["name"],
                         {"source": source, "source_id": sid, "url": route.get("url"),
                          "capture": capture, "record": key},
                         ((rec or {}).get("grade") and rec["grade"]["value"])
                         or (line and {"value": line["grade"], "system": None, "original": line["grade"]}) or None,
                         ((rec or {}).get("pitch_count") and rec["pitch_count"]["value"])
                         or (line and line["pitches"]) or None,
                         ((rec or {}).get("length") and rec["length"]["value"]["value"])
                         or (line and line["length_m"]) or None, also)
            # the line as printed is not another name (the searches would then look for
            # "239. Girona  47m VS (4c, 4c)"): it stays in the source's own record
            for alt in (rec or {}).get("alternate_names", []):
                target = entry if alt["of"] == "route" else rc
                _add_other(target, alt["value"])

    progress.say(research_id, "roster", "Adding the routes already curated, then saving", detail=f"{len(roster.crags)} crags so far")
    items = legacy_routes(brief) if legacy else []
    joined, to_check, drafts, decided = [], [], set(), join_decisions(research_id)
    if items:
        n = counts.setdefault("legacy", {"status": "done", "captures": 0, "crags": 0, "routes": 0, "records": 0})
        areas_capture, points = None, {}
        areas_path = Path(LEGACY_DIR) / "areas.json"
        if areas_path.is_file():
            areas_capture = _write_capture(research_id, run, actor, "legacy", "corpus/record/areas.json",
                                           areas_path.read_bytes(), lineage.now())
            n["captures"] += 1
        for it in items:
            capture = _write_capture(research_id, run, actor, "legacy", f"corpus/record/{it['rel']}",
                                     it["raw"], lineage.now())
            n["captures"] += 1
            rec = native_from_legacy(it, capture, areas_capture)
            key = _write_native(research_id, run, actor, "legacy", capture, rec, n)
            if key:
                natives.append(key)
                n["records"] += 1
            n["routes"] += 1
            ref = {"source": "legacy", "source_id": str(it["doc"].get("id")), "url": None,
                   "capture": capture, "record": key}
            same = same_named(roster, it, points)
            said = decided.get(ref["source_id"]) or {}      # a person's decision comes before the rule
            hit = [r for r in same if r["id"] == said.get("route")] if said.get("decision") == "join" else \
                [] if said else [r for r in same if agrees(r, rec)]
            if len(hit) == 1:
                hit[0]["sources"].append(ref)
                _add_other(hit[0], it["doc"]["name"])
                joined.append({"old": ref["source_id"], "name": it["doc"]["name"], "route": hit[0]["id"]})
                continue
            crag_name = (it["area"] or {}).get("name") or it["rel"].split("/")[2]
            rc = roster.crag(crag_name, it["lat"], it["lon"],
                             {"source": "legacy", "source_id": str((it["area"] or {}).get("id")), "url": None,
                              "capture": areas_capture})
            points.setdefault(rc["id"], it["near"])
            entry = roster.route(rc, it["doc"]["name"], ref,
                         rec["grade"] and rec["grade"]["value"],
                         rec["pitch_count"] and rec["pitch_count"]["value"],
                         rec["length"] and rec["length"]["value"]["value"])
            if it["doc"].get("status") == "draft":
                drafts.add(entry["id"])
            if same and said.get("decision") != "separate":
                to_check.append({"old": ref["source_id"], "name": it["doc"]["name"], "route": entry["id"],
                                 "same_name": [r["id"] for r in same if r is not entry]})

    _carry_over(roster, old, set(irun.manifest["sources"]) | ({"legacy"} if legacy else set()))
    for c in roster.crags.values():
        for r in c["routes"]:
            if r["id"] in drafts and all(x["source"] == "legacy" for x in r["sources"]):
                r["old_draft"] = True
    doc = roster.doc(research_id)
    from research.stages import names   # other names a person accepted survive a rebuild
    names.add_to(doc["crags"], names.accepted_names(research_id))
    names.add_routes(doc["crags"], names._decisions(research_id), brief.get("route_filter") or {})
    doc["lineage"] = lineage.envelope(research_id=research_id, run=run, stage="roster", actor=actor,
                                      derived_from=sorted(set(natives)))
    validate("roster", doc)
    store.write_json(f"{p}/roster.json", doc)
    every = outside_list(outside, limit=None)   # counts and the suggestion come from all of them, the list keeps the nearest
    lineage.write_json(f"{p}/roster-outside.json", {"research_id": research_id, "radius_km": rad,
                                                    "crags_outside": len(every), "routes_outside": sum(c["routes"] for c in every),
                                                    "suggestion": widen_suggestion(every), "outside": every[:OUTSIDE_LIMIT]},
                       research_id=research_id, run=run, stage="roster", actor=actor)
    if joined or to_check or store.exists(f"{p}/roster-joins.json"):
        lineage.write_json(f"{p}/roster-joins.json", {"research_id": research_id, "joined": joined, "to_check": to_check},
                           research_id=research_id, run=run, stage="roster", actor=actor)
    routes = [r for c in doc["crags"] for r in c["routes"]]
    searched = sum(1 for r in routes if r["search"])
    no_position = [c["name"] for c in doc["crags"] if c.get("lat") is None or c.get("lon") is None]
    return {"research_id": research_id, "run": run, "ingest_run": ingest_run, "sources": counts,
            "crags": len(doc["crags"]), "routes": len(routes),
            "search": searched, "ticked": sum(1 for r in routes if r["ticked"]),
            "lines_not_routes": not_routes, "old_routes_joined": len(joined), "same_name_to_check": to_check, "crags_without_position": no_position,
            "warnings": build_warnings(counts, brief, len(routes), no_position, searched, srcs, set(REGISTRY))
            + notes(research_id, len(routes))}


def join_decisions(rid: str) -> dict:
    key = f"{_p(rid)}/roster-join-decisions.json"
    return store.read_json(key)["decisions"] if store.exists(key) else {}


def same_name_waiting(rid: str, doc: dict) -> list[dict]:
    """Old routes that share a name with a listed one but did not join by the rule, and that
    no person has decided: each with what both sides state."""
    key = f"{_p(rid)}/roster-joins.json"
    if not store.exists(key):
        return []
    done, by_id = join_decisions(rid), {r["id"]: (c, r) for c in doc["crags"] for r in c["routes"]}

    def said(i):
        c, r = by_id[i]
        return {"id": i, "name": r["name"], "crag": c["name"], **{k: r.get(k) for k in ("grade", "length_m", "pitches")},
                "sources": [s["source"] for s in r["sources"]]}
    return [{"old": x["old"], "name": x["name"], "route": said(x["route"]), "same_name": [said(i) for i in x["same_name"] if i in by_id]}
            for x in store.read_json(key)["to_check"]
            if x["old"] not in done and x["route"] in by_id and any(i in by_id for i in x["same_name"])]


@action("roster.join", stage="roster",
        summary="Decide whether an old route and a listed route of the same name are one route (person only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "old", "decision"],
                "properties": {"research_id": {"type": "string"},
                               "old": {"type": "string", "description": "the old route's number, as roster.get's same_name gives it"},
                               "decision": {"enum": ["join", "separate"]},
                               "route": {"type": "string", "description": "the listed route to join; needed to join"},
                               "note": {"type": "string"}}})
def join(actor, research_id, old, decision, route=None, note=None):
    require_human(actor, "deciding whether two routes are one")
    p = _p(research_id)
    doc = store.read_json(f"{p}/roster.json")
    x = next((x for x in same_name_waiting(research_id, doc) if x["old"] == old), None)
    if x is None:
        raise LookupError(f"no old route {old!r} waits for a decision")
    if decision == "join" and route not in [s["id"] for s in x["same_name"]]:
        raise LookupError(f"{route!r} is not one of the routes of the same name as old route {old}")
    dec = join_decisions(research_id)
    by_id = {r["id"]: (c, r) for c in doc["crags"] for r in c["routes"]}
    crag, mine = by_id[x["route"]["id"]]
    # other old records already joined to this one go with it, now and at every rebuild
    moved = [s for s in mine["sources"] if s["source"] == "legacy"] if decision == "join" else []
    for sid in {old, *(s.get("source_id") for s in moved)}:
        dec[sid] = {"decision": decision, "route": route if decision == "join" else None, "name": x["name"],
                    "note": (note or "").strip() or None, "by": actor.get("name"), "at": lineage.now()}
    run = lineage.start_run(research_id, "roster", actor, {"join": old, "decision": decision, "route": route})
    lineage.write_json(f"{p}/roster-join-decisions.json", {"research_id": research_id, "decisions": dec},
                       research_id=research_id, run=run, stage="roster", actor=actor)
    if decision == "join":      # the list now, and every later build the same way (_build)
        flt = store.read_json(f"{p}/brief.json").get("route_filter") or {}
        target = by_id[route][1]
        mine["sources"] = [s for s in mine["sources"] if s not in moved]
        target["sources"] += moved
        _add_other(target, x["name"])
        if not mine["sources"]:
            target["ticked"] = target["ticked"] or mine["ticked"]
            crag["routes"].remove(mine)
            if not crag["routes"] and all(s["source"] == "legacy" for s in crag["sources"]):
                doc["crags"].remove(crag)
        _flag(target, flt)
        doc["lineage"] = lineage.envelope(research_id=research_id, run=run, stage="roster", actor=actor,
                                          derived_from=(doc.get("lineage") or {}).get("derived_from", []))
        validate("roster", doc)
        store.write_json(f"{p}/roster.json", doc)
    return {"research_id": research_id, "run": run, "old": old, "decision": decision, "route": dec[old]["route"]}


@action("roster.get", stage="roster", summary="Read a research's roster (roster null and no notes before the first build)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def get(actor, research_id):
    if not store.exists(f"{_p(research_id)}/brief.json"):
        raise LookupError(f"no research {research_id!r}")
    if not store.exists(f"{_p(research_id)}/roster.json"):     # not built yet: an empty answer, as roster.outside gives
        return {"research_id": research_id, "roster": None, "notes": []}
    doc = store.read_json(f"{_p(research_id)}/roster.json")
    said = notes(research_id, sum(len(c.get("routes", [])) for c in doc.get("crags", [])))
    for c in doc.get("crags", []):          # a roster built before 2026-12-05: shown with its kinds, not rewritten
        for r in c.get("routes", []):
            if "kinds" not in r:
                r["kinds"], r["forms"] = record_kinds(r)
    return {"research_id": research_id, "roster": doc, "notes": said, "same_name": same_name_waiting(research_id, doc)}


@action("roster.databases", stage="roster",
        summary="The databases a roster build can read for this place: which are always read, which only when asked, whether each is approved and was read by the last build, and the limits of a slow one (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def list_databases(actor, research_id):
    return {"research_id": research_id, "databases": databases(research_id), "limits": LIMITS}


@action("roster.outside", stage="roster",
        summary="Crags the last build left out for lying beyond the radius, and the arithmetic of widening it",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def outside(actor, research_id):
    key = f"{_p(research_id)}/roster-outside.json"
    doc = store.read_json(key) if store.exists(key) else {"radius_km": None, "outside": []}
    rows = doc.get("outside", [])
    return {"research_id": research_id, "radius_km": doc.get("radius_km"), "outside": rows,
            "crags_outside": doc.get("crags_outside", len(rows)),
            "routes_outside": doc.get("routes_outside", sum(c["routes"] for c in rows)),
            "suggestion": doc["suggestion"] if "suggestion" in doc else widen_suggestion(rows)}


@action("roster.tick", stage="roster", summary="Tick (or untick) roster routes by hand for per-route search",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "route_ids"],
                "properties": {"research_id": {"type": "string"},
                               "route_ids": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                               "ticked": {"type": "boolean"}}})
def tick(actor, research_id, route_ids, ticked=True):
    p = _p(research_id)
    doc = store.read_json(f"{p}/roster.json")
    brief = store.read_json(f"{p}/brief.json")
    want, done = set(route_ids), []
    flt = brief.get("route_filter") or {}
    for c in doc["crags"]:
        for r in c["routes"]:
            if r["id"] in want:
                r["ticked"] = bool(ticked)
                _flag(r, flt)
                done.append(r["id"])
    missing = sorted(want - set(done))
    if missing:
        raise LookupError(f"no such roster route(s): {missing}")
    run = lineage.start_run(research_id, "roster", actor, {"tick": sorted(want), "ticked": bool(ticked)})
    env = doc.get("lineage") or {}
    doc["lineage"] = lineage.envelope(research_id=research_id, run=run, stage="roster", actor=actor,
                                      derived_from=env.get("derived_from", []))
    validate("roster", doc)
    store.write_json(f"{p}/roster.json", doc)
    return {"research_id": research_id, "run": run, "ticked": bool(ticked), "routes": done}

"""One curated record -> the multi-pitch.com climb shape (card fields and climb page fields).

An export view only: the stored record is never changed. Safety rules, not style:
- nothing is inferred, converted or guessed; a fact the record does not hold is None
  (the page shows "not stated");
- grades keep their own system, exactly as recorded (no converted grade, no grade ladder);
- descent, abseils, ropes, approach time and protection are the record's own words;
- a value marked approximate keeps the mark; a project keeps its mark;
- only pictures the record lists as publishable fill the website shape; private evidence
  sits apart under `private`, for the local app, marked as such;
- a picture is a topo only when its picture agent label, caption or alt text says so;
- every value carries where it came from (site name and quote), never a link.
"""
from __future__ import annotations

import re

FREE_RIGHTS = ("own", "open_licence", "permission_held")
FORMAT = "multi-pitch.com climb, export view v1"

# multi-pitch.com fields the curated record has no place for: always left empty
NO_PLACE = {
    "dataGrade": "a number on multi-pitch.com's own grade ladder: a conversion, never made here",
    "tradGrade": "British adjectival grade split out of the grade: the grade is shown whole, as recorded",
    "techGrade": "British technical grade split out of the grade: the grade is shown whole, as recorded",
    "approachDifficulty": "an easy / moderate / involved rating: the record has no such field",
    "incline": "the record has no field for the angle of the face",
    "face": "a compass code (N, SE...): the record holds facing as words, shown under Facing",
    "abseil": "a yes or no flag: the record holds the descent as stated, shown under Descent",
    "traverse": "the record has no traverse flag",
    "boat": "the record has no boat flag",
    "tidal": "the record has no tidal flag",
    "polished": "the record has no polish flag",
    "loose": "the record has no loose rock flag",
    "seepage": "a yes or no flag: the record holds seepage as words, shown under Conditions",
    "grassLegdes": "the record has no grassy ledges flag",
    "weatherData": "monthly weather is not part of the record",
    "timeZone": "not part of the record",
    "mapImg": "a drawn location map is not part of the record",
    "topoData": "a drawn topo line with belay points is not part of the record",
    "guideBooks": "guidebook details are not part of the record",
    "references": "links to outside pages are hidden: the sources are named without links",
}

# record field family -> (section, label). Sections: approach, descent, more.
FAMILIES = [
    (r"approach\.text", "approach", "Approach"),
    (r"approach\.time", "approach", "Approach time"),
    (r"approach\.step\.\d+", "approach", "Approach step"),
    (r"approach\.ways\.\d+", "approach", "Approach, one way of several (none is chosen)"),
    (r"parking\.text", "approach", "Parking"),
    (r"parking\.time", "approach", "Parking time"),
    (r"parking\.step\.\d+", "approach", "Parking step"),
    (r"parking\.ways\.\d+", "approach", "Parking, one way of several (none is chosen)"),
    (r"access_text", "approach", "Access"),
    (r"restriction_text", "approach", "Restrictions"),
    (r"descent\.text", "descent", "Descent"),
    (r"descent\.methods\.\d+", "descent", "Way down"),
    (r"descent\.stations\.\d+", "descent", "Abseil stations"),
    (r"descent\.abseil_count", "descent", "Number of abseils"),
    (r"descent\.rope_length", "descent", "Rope length"),
    (r"descent\.abseil\.\d+\.length", "descent", "Abseil length"),
    (r"descent\.abseil\.\d+\.anchor", "descent", "Abseil anchor"),
    (r"descent\.step\.\d+", "descent", "Descent step"),
    (r"descent\.method", "descent", "Descent category (older extraction)"),
    (r"retreat\.\d+", "descent", "Retreat (where the route can be abandoned, not the way down)"),
    (r"abseils_on_route\.\d+", "descent", "Abseil on the route (part of the climb, not the way down)"),
    (r"ropes\.\d+", "descent", "Ropes"),
    (r"sector", "more", "Sector"),
    (r"alternate_names", "more", "Other names"),
    (r"climbing_type", "more", "Kind of climbing"),
    (r"proposed_grade", "more", "Proposed grade (a guess for a project, not the grade)"),
    (r"first_ascent", "more", "First ascent"),
    (r"history", "more", "History"),
    (r"gear", "more", "Gear"),
    (r"protection\.style\.\d+", "more", "Protection"),
    (r"protection\.fixed_gear\.\d+", "more", "Fixed gear"),
    (r"protection\.belays\.\d+", "more", "Belays"),
    (r"protection\.own_gear\.\d+", "more", "Gear to place"),
    (r"protection\.\w+\.\d+", "more", "Protection"),
    (r"conditions\.aspect\.\d+", "more", "Facing"),
    (r"conditions\.sun\.\d+", "more", "Sun"),
    (r"conditions\.seepage\.\d+", "more", "Seepage"),
    (r"conditions\.hazards\.\d+", "more", "Hazards"),
    (r"conditions\.warnings\.\d+", "more", "Warnings"),
    (r"conditions\.\w+\.\d+", "more", "Conditions"),
]
# fields that fill a multi-pitch place of their own
OWN_PLACE = {"name", "crag", "grade", "length", "pitch_count", "rock_type", "description", "status", "pictures"}
LENGTHS = re.compile(r"(^|\.)length$|rope_length$")


def _source(attr: dict) -> dict:
    """Where a value came from, as a name and a quote. Never a link."""
    attr = attr or {}
    quote = next((e.get("quote") for e in attr.get("evidence") or [] if e.get("quote")), None)
    if attr.get("kind") == "curator":
        who = (attr.get("actor") or {}).get("name")
        return {"kind": "curator", "label": f"entered by {who}" if who else "entered by a curator",
                "record": None, "quote": quote}
    rec = attr.get("record") or ""
    site = (attr.get("source_check") or {}).get("domain")
    if not site:
        m = re.search(r"/extract/([^/]+)/", rec)
        site = m.group(1) if m else None
    return {"kind": "source", "label": site or "a source", "record": rec or None, "quote": quote}


def _grade(v) -> dict:
    """A grade exactly as recorded: its words, its own system, its printed parts. No conversion."""
    if not isinstance(v, dict):
        return {"as_written": None if v is None else str(v), "system": None, "parts": {}}
    parts = {}
    for k, x in (v.get("parts") or {}).items():
        if x in (None, [], ""):
            continue
        parts[k] = x
    return {"as_written": v.get("original") or v.get("value"), "system": v.get("system"), "parts": parts}


def _text(field: str, value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else str(value)
    if isinstance(value, list):
        return "; ".join(t for t in (_text(field, x) for x in value) if t)
    if isinstance(value, dict):
        if "original" in value and "system" in value:
            return _grade(value)["as_written"]
        if "value" in value and "unit" in value:
            return f"{_text(field, value['value'])} {value['unit']}"
        if "value" in value:
            return _text(field, value["value"])
        if "text" in value:
            return _text(field, value["text"])
    return str(value)


def fact(field: str, cf: dict | None) -> dict | None:
    """A curated field as shown: each value with its exact text, its wording on the page,
    its approximate mark and its source. None when the record does not hold it."""
    if not cf or not cf.get("values"):
        return None
    out = []
    for v in cf["values"]:
        raw = v.get("value")
        item = {"value": raw, "text": _text(field, raw), "as_written": v.get("original"),
                "approximate": bool(v.get("approximate")), "source": _source(v.get("attribution")),
                "numbers": [{**n, "approximate": bool(n.get("approximate"))} for n in v.get("numbers") or []]}
        if field.endswith("grade") and isinstance(raw, dict):
            item["grade"] = _grade(raw)
            item["text"] = item["grade"]["as_written"]
        if LENGTHS.search(field) and isinstance(raw, (int, float)) and not isinstance(raw, bool):
            item["unit"] = "m"
        out.append(item)
    return {"field": field, "values": out, "decision": cf.get("decision")}


def _family(field: str) -> tuple[str, str]:
    for rx, section, label in FAMILIES:
        if re.fullmatch(rx, field):
            return section, label
    return "more", field.replace("_", " ").replace(".", " ").capitalize()


TOPO_KINDS = ("topo_line", "topo_diagram")      # the picture agent's kinds that are a topo
TOPO_WORDS = re.compile(r"\btop[oó]s?\b|\bcroquis\b|\btopogra(?:f|ph)\w*", re.I)
PRIVATE_NOTE = "Kept private. Rights not held. Not for the website."


def picture_place(target: str | None) -> tuple[str, int | None]:
    """(place, pitch) of a picture from its target as publish wrote it. Read, never guessed:
    an unknown target is the route's."""
    t = target or "pictures"
    m = re.match(r"p(\d+):", t)
    if m:
        return "pitch", int(m.group(1))
    head = re.split(r"[.\[]", t, maxsplit=1)[0]
    return (head, None) if head in ("approach", "parking", "descent") else ("route", None)


def topo_statement(caption: str | None, alt: str | None, label: dict | None) -> str | None:
    """Why a picture is called a topo, or None. Only a statement counts: the picture
    agent's label, or the caption or alt text saying so in words."""
    if isinstance(label, dict) and label.get("kind") in TOPO_KINDS:
        return f"the picture agent labels it a {label['kind'].replace('_', ' ')}"
    for what, words in (("caption", caption), ("alt text", alt)):
        if isinstance(words, str) and TOPO_WORDS.search(words):
            return f"its {what} says so: “{words[:120]}”"
    return None


def _site_of(capture: str | None) -> str | None:
    m = re.search(r"/capture/([^/]+)/", capture or "")
    return m.group(1) if m else None


def _picture(p: dict, info: dict) -> dict:
    i = info.get(p.get("picture")) or {}
    label = i.get("label") if isinstance(i.get("label"), dict) and not i["label"].get("error") else None
    place, pitch = picture_place(p.get("target"))
    why = topo_statement(p.get("caption"), i.get("alt"), label)
    return {"picture": p.get("picture"), "capture": p.get("capture"), "caption": p.get("caption"),
            "rights": p.get("rights"), "target": p.get("target"), "place": place, "pitch": pitch,
            "site": i.get("site") or _site_of(p.get("capture")),
            "label": (label or {}).get("kind"), "topo": why is not None, "topo_by": why}


def pictures(rec: dict, info: dict | None = None) -> list[dict]:
    """Pictures the record lists as publishable, each with its place. Private evidence is never read."""
    return [_picture(p, info or {}) for p in rec.get("pictures") or []
            if isinstance(p, dict) and p.get("rights") in FREE_RIGHTS]


def private_pictures(rec: dict, info: dict | None = None) -> list[dict]:
    """Pictures whose rights are not held (private evidence, and any listed picture without
    free rights). For the local app only: never part of the website shape."""
    out = [_picture(p, info or {}) for p in rec.get("private_evidence") or [] if isinstance(p, dict)]
    out += [_picture(p, info or {}) for p in rec.get("pictures") or []
            if isinstance(p, dict) and p.get("rights") not in FREE_RIGHTS]
    for p in out:
        p["private"] = True
    return out


def _first(pics: list, place: str = "route"):
    return next((p for p in pics if p["place"] == place), None) or (pics[0] if pics else None)


def _slugs(key: str) -> tuple[str | None, str | None, str | None, str | None]:
    m = re.fullmatch(r"record/([a-z0-9-]+)/([a-z0-9-]+)/([a-z0-9-]+)/([a-z0-9-]+)\.json", key or "")
    return m.groups() if m else (None, None, None, None)


def _place(slug: str | None) -> dict | None:
    """The research area's country or region, from the record's own key: a storage fact, not a route fact."""
    if not slug:
        return None
    return {"text": " ".join(w.capitalize() for w in slug.split("-")), "slug": slug, "from": "research area"}


def convert(rec: dict, *, crag_position: dict | None = None, picture_info: dict | None = None) -> dict:
    """The multi-pitch.com climb shape of one curated record.

    crag_position: {"lat", "lon", "from"} of the crag, when the research's roster has one.
    It is the crag's point, not the start of the route, and it is never worked out here.
    picture_info: {picture key: {"label", "alt", "site"}} from the captures, when known. A
    picture fills the topo place only when its label, caption or alt text says it is a topo.
    Pictures whose rights are not held go under `private`, outside the website shape."""
    fields = rec.get("fields") or {}
    country, region, crag_slug, route_slug = _slugs(rec.get("key"))
    f = {k: fact(k, cf) for k, cf in fields.items()}
    project = f.get("status") if any(v.get("value") == "project" for v in (f.get("status") or {}).get("values", [])) else None
    pics = pictures(rec, picture_info)
    priv = private_pictures(rec, picture_info)
    # stated topos; one the picture agent labels a topo comes before one only its words call so
    topos = sorted((p for p in pics if p["topo"]), key=lambda p: p["label"] not in TOPO_KINDS)
    tile = _first(pics)
    geo = None
    if crag_position and crag_position.get("lat") is not None and crag_position.get("lon") is not None:
        geo = {"lat": crag_position["lat"], "lon": crag_position["lon"],
               "from": crag_position.get("from") or "roster", "of": "crag"}

    pitches = []
    for p in sorted(rec.get("pitches") or [], key=lambda p: p.get("number", 0)):
        pf = p.get("fields") or {}
        pitches.append({"number": p.get("number"),
                        "grade": fact("grade", pf.get("grade")), "length": fact("length", pf.get("length")),
                        "description": fact("description", pf.get("description")),
                        "crux": fact("crux", pf.get("crux")),
                        "pictures": [x for x in pics if x["place"] == "pitch" and x["pitch"] == p.get("number")],
                        "other": [x for k, cf in pf.items() if k not in ("grade", "length", "description", "crux")
                                  if (x := fact(k, cf))]})

    sections = {"approach": [], "descent": [], "more": []}
    for k in fields:
        if k in OWN_PLACE or f.get(k) is None:
            continue
        section, label = _family(k)
        sections[section].append({**f[k], "label": label})

    card = {"cliff": f.get("crag"), "routeName": f.get("name"), "grade": f.get("grade"),
            "country": _place(country), "county": _place(region), "geoLocation": geo,
            "length": f.get("length"), "pitches": f.get("pitch_count"), "approachTime": f.get("approach.time"),
            "approachDifficulty": None, "tileImage": tile, "project": project}
    climb = {**card, "rock": f.get("rock_type"), "intro": f.get("description"),
             "approach": sections["approach"], "descent": sections["descent"], "pitchInfo": pitches,
             "topo": _first(topos), "pictures": pics,
             "approachPictures": [x for x in pics if x["place"] in ("approach", "parking")],
             "descentPictures": [x for x in pics if x["place"] == "descent"],
             "proposedGrade": f.get("proposed_grade"),
             **{k: None for k in NO_PLACE}}
    sources = {}
    for x in [*f.values(), *(y for p in pitches for y in (p["grade"], p["length"], p["description"], p["crux"], *p["other"]))]:
        for v in (x or {}).get("values", []):
            s = v["source"]
            sources.setdefault(s["label"], {"label": s["label"], "kind": s["kind"], "values": 0})["values"] += 1
    not_stated = [k for k in ("cliff", "routeName", "grade", "length", "pitches", "approachTime", "rock", "intro",
                              "geoLocation", "tileImage") if not climb.get(k)]
    if not sections["descent"]:
        not_stated.append("descent")
    return {"format": FORMAT, "key": rec.get("key"), "version": rec.get("version"),
            "crag_slug": crag_slug, "route_slug": route_slug,
            "published_at": rec.get("published_at"), "published_by": (rec.get("published_by") or {}).get("name"),
            "card": card, "climbData": climb, "more": sections["more"],
            "sources": sorted(sources.values(), key=lambda s: -s["values"]),
            "empty": {"not_stated": not_stated, "no_place": NO_PLACE},
            # the local app only: pictures whose rights are not held, never for the website
            "private": {"note": PRIVATE_NOTE, "pictures": priv, "tile": None if tile else _first(priv)}}

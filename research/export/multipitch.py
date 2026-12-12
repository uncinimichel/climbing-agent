"""One curated record -> the multi-pitch.com climb shape (card fields and climb page fields).

An export view only: the stored record is never changed. Safety rules, not style:
- nothing is inferred, converted or guessed; a fact the record does not hold is None
  (the page shows "not stated");
- grades keep their own system, exactly as recorded (no converted grade, no grade ladder);
- descent, abseils, ropes, approach time and protection are the record's own words;
- a value marked approximate keeps the mark; a project keeps its mark;
- every picture of the record (both its lists) fills its multi-pitch.com place, each with
  its rights, its credit (source site, any credit its caption or alt text states, and any
  credit the picture agent read printed on the picture) and a `free` flag, so the website
  can later choose what to show. A printed credit that does not name the page's site is
  said in plain words; the recorded rights are never changed here;
- a picture is a topo only when its picture agent label, caption or alt text says so;
- every value carries where it came from (site name and quote), never a link;
- a descent value in a copyrighted page's own words is a quotation: it carries `quote`
  with the site it is quoted from, and the page shows it as a quote.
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
                "numbers": [{**n, "approximate": bool(n.get("approximate"))} for n in v.get("numbers") or []],
                # the page's own words, published as a quotation with its source named (never a link)
                "quote": {"site": v["quoted_from"].get("site")} if v.get("quoted_from") else None}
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
RIGHTS_WORDS = {"own": "own", "open_licence": "open licence", "permission_held": "permission held",
                "copyrighted": "copyrighted"}
# credit words a caption states itself, kept exactly as written; nothing else counts
CREDIT_WORDS = re.compile(
    r"(?:©|\(c\)|\bcopyright\s*(?::|©|by\b|(?=\d{4}))|\b(?:photo|foto|picture|image|imagen|immagine|credits?|cr[eé]ditos?|autor|author)"
    r"(?:\s*:|\s+(?:by|por)\b)|\b(?:courtesy|cortes[ií]a)(?:\s+(?:of|de))?\b)\s*(?:[^.;|\n—–]|\.(?=\S)|(?<=\b[A-Z])\.){1,80}", re.I)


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


def stated_credit(caption: str | None) -> str | None:
    """The caption's own credit words (for example "Foto: A. Name"), or None. Never guessed."""
    m = CREDIT_WORDS.search(caption or "") if isinstance(caption, str) else None
    return m.group(0).strip(" ,:-") if m else None


def _stated(caption: str | None, alt: str | None) -> str | None:
    """The credit words of the caption and of the alt text, each once."""
    got = [c for c in (stated_credit(caption), stated_credit(alt)) if c]
    return " · ".join(dict.fromkeys(got)) or None


# hosting and address words that never name a site's owner
_HOST_WORDS = {"www", "com", "net", "org", "es", "it", "fr", "de", "uk", "co", "eu", "info", "cat",
               "blogspot", "wordpress", "blogger", "wixsite", "github", "io"}


def _fold(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def printed_names_site(printed: str | None, site: str | None) -> bool:
    """True when the printed credit contains a name word of the page's site address (for
    example "enlavertical" in "Croquis: Enlavertical" for en.enlavertical.com). A plain text
    test: anything else, a person's name included, counts as not naming the site."""
    words = [w for w in re.split(r"[.\-]", (site or "").lower()) if len(w) >= 4 and w not in _HOST_WORDS]
    folded = _fold(printed or "")
    return bool(folded) and any(_fold(w) in folded for w in words)


PRINTED_DIFFERS = "printed credit does not name the page's site"


def picture_tag(rights: str | None, site: str | None, stated: str | None,
                printed: str | None = None, attached_by: str | None = None) -> str:
    """The short tag every picture carries on screen: credit, then rights as recorded (always last)."""
    words = RIGHTS_WORDS.get(rights) or (str(rights).replace("_", " ") if rights else "rights not recorded")
    who = " · ".join(x for x in (site or "site not recorded", stated,
                                 f"printed on the picture: {printed}" if printed else None,
                                 PRINTED_DIFFERS if printed and not printed_names_site(printed, site) else None,
                                 f"attached by {attached_by}" if attached_by else None) if x)
    return f"{'© ' if rights == 'copyrighted' else ''}{who} · {words}"


def _picture(p: dict, info: dict) -> dict:
    i = info.get(p.get("picture")) or {}
    label = i.get("label") if isinstance(i.get("label"), dict) and not i["label"].get("error") else None
    place, pitch = picture_place(p.get("target"))
    why = topo_statement(p.get("caption"), i.get("alt"), label)
    site = i.get("site") or _site_of(p.get("capture"))
    stated = _stated(p.get("caption"), i.get("alt"))
    printed = (label or {}).get("printed_credit") or None
    by = (p.get("attached_by") or {}).get("name") if isinstance(p.get("attached_by"), dict) else None
    return {"picture": p.get("picture"), "capture": p.get("capture"), "caption": p.get("caption"),
            "rights": p.get("rights"), "free": p.get("rights") in FREE_RIGHTS,
            "credit": {"site": site, "stated": stated, "printed": printed,
                       "printed_differs": bool(printed) and not printed_names_site(printed, site)},
            "tag": picture_tag(p.get("rights"), site, stated, printed, by),
            "target": p.get("target"), "place": place, "pitch": pitch, "site": site,
            "label": (label or {}).get("kind"), "topo": why is not None, "topo_by": why,
            "attached_by": by}


def pictures(rec: dict, info: dict | None = None) -> list[dict]:
    """Every picture of the record, each with its place, rights and credit: the attached list
    first, then the private evidence, each in its own order (the only tie break)."""
    out, seen = [], set()
    for p in [*(rec.get("pictures") or []), *(rec.get("private_evidence") or [])]:
        if isinstance(p, dict) and (p.get("picture"), p.get("target")) not in seen:
            seen.add((p.get("picture"), p.get("target")))
            out.append(_picture(p, info or {}))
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
    Every picture fills its place whatever its rights, tagged with rights, credit and `free`."""
    fields = rec.get("fields") or {}
    country, region, crag_slug, route_slug = _slugs(rec.get("key"))
    f = {k: fact(k, cf) for k, cf in fields.items()}
    project = f.get("status") if any(v.get("value") == "project" for v in (f.get("status") or {}).get("values", [])) else None
    pics = pictures(rec, picture_info)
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
            "empty": {"not_stated": not_stated, "no_place": NO_PLACE}}

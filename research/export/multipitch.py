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
- a descent, protection, gear, approach or parking value in a copyrighted page's own words
  is a quotation: it carries `quote` with the site it is quoted from, and the page shows it
  as a quote (also in the approach difficulty the website field reads from it);
- the website's own fields (Michel 2026-12-12, "Everything, you fill the rest"): a yes or no
  flag only from a page's words or a person's entry, never "no" from silence; the compass
  face and the approach difficulty only through the explicit tables of printed words below
  (FACE_WORDS, APPROACH_WORDS), anything else stays as words; the British trad and tech
  grades only when the grade is printed with both parts; guidebooks only from the research's
  own guidebook list or a person's entry; references only from the pages the values came
  from. A person's own entry (site.<field>, review) comes before what the pages state.
"""
from __future__ import annotations

import re
import unicodedata

FREE_RIGHTS = ("own", "open_licence", "permission_held")
FORMAT = "multi-pitch.com climb, export view v1"

# multi-pitch.com fields the curated record has no place for: always left empty
NO_PLACE = {
    "dataGrade": "a number on multi-pitch.com's own ladder across grade systems: a conversion between systems, never made here",
    "incline": "no page states the angle of the face as a fact the record keeps",
    "weatherData": "monthly weather belongs to the website, not to the record",
    "timeZone": "belongs to the website, not to the record",
    "mapImg": "a drawn location map belongs to the website",
    "topoData": "a drawn topo line with belay points belongs to the website",
}

# the website's yes or no flags, in its own spelling; the record's flag code for each
SITE_FLAGS = {"tidal": "tidal", "seepage": "seepage", "polished": "polished", "loose": "loose",
              "grassLegdes": "grassLedges", "traverse": "traverse", "boat": "boat", "abseil": None}
FACES = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

# Printed compass words -> the website's face code, per language, folded (lower case, no
# accents, punctuation as spaces). Data a person extends: only what pages actually print.
# A word that two languages read differently ("no": north-west in Spanish, north-east in
# German) counts only when the language of the page is known.
FACE_WORDS: dict[str, dict[str, str]] = {
    "en": {"n": "N", "north": "N", "north facing": "N", "ne": "NE", "northeast": "NE", "north east": "NE",
           "north east facing": "NE", "e": "E", "east": "E", "east facing": "E", "se": "SE", "southeast": "SE",
           "south east": "SE", "south east facing": "SE", "s": "S", "south": "S", "south facing": "S", "sw": "SW",
           "southwest": "SW", "south west": "SW", "south west facing": "SW", "w": "W", "west": "W",
           "west facing": "W", "nw": "NW", "northwest": "NW", "north west": "NW", "north west facing": "NW"},
    "es": {"n": "N", "norte": "N", "ne": "NE", "noreste": "NE", "nordeste": "NE", "e": "E", "este": "E", "se": "SE",
           "sureste": "SE", "sudeste": "SE", "s": "S", "sur": "S", "so": "SW", "suroeste": "SW", "sudoeste": "SW",
           "o": "W", "oeste": "W", "no": "NW", "noroeste": "NW"},
    "fr": {"n": "N", "nord": "N", "ne": "NE", "nord est": "NE", "e": "E", "est": "E", "se": "SE", "sud est": "SE",
           "s": "S", "sud": "S", "so": "SW", "sud ouest": "SW", "o": "W", "ouest": "W", "no": "NW", "nord ouest": "NW"},
    "it": {"n": "N", "nord": "N", "ne": "NE", "nord est": "NE", "nordest": "NE", "e": "E", "est": "E", "se": "SE",
           "sud est": "SE", "sudest": "SE", "s": "S", "sud": "S", "so": "SW", "sud ovest": "SW", "sudovest": "SW",
           "o": "W", "ovest": "W", "no": "NW", "nord ovest": "NW", "nordovest": "NW"},
    "de": {"n": "N", "nord": "N", "no": "NE", "nordost": "NE", "o": "E", "ost": "E", "so": "SE", "sudost": "SE",
           "s": "S", "sud": "S", "sw": "SW", "sudwest": "SW", "w": "W", "west": "W", "nw": "NW", "nordwest": "NW"},
    "ca": {"n": "N", "nord": "N", "ne": "NE", "nord est": "NE", "e": "E", "est": "E", "se": "SE", "sud est": "SE",
           "s": "S", "sud": "S", "so": "SW", "sud oest": "SW", "o": "W", "oest": "W", "no": "NW", "nord oest": "NW"},
}

# Printed approach difficulty words -> the website's approachDifficulty (1 easy, 2 moderate,
# 3 involved), folded. Data a person extends: the website's own three words and their plain
# translations only. Any other wording stays as words and the number stays empty.
APPROACH_WORDS: dict[str, dict[str, int]] = {
    "en": {"easy": 1, "moderate": 2, "involved": 3},
    "es": {"facil": 1, "moderada": 2, "moderado": 2},
    "fr": {"facile": 1, "moderee": 2, "modere": 2},
    "it": {"facile": 1, "moderata": 2, "moderato": 2},
    "de": {"einfach": 1, "leicht": 1},
    "ca": {"facil": 1, "moderada": 2, "moderat": 2},
}
APPROACH_LEVELS = {1: "easy", 2: "moderate", 3: "involved"}
_LEVEL_OF = {w: n for n, w in APPROACH_LEVELS.items()}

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
    (r"descent\.abseil_lengths\.\d+", "descent", "Abseil length (which abseil is not stated)"),
    (r"descent\.down_route\.\d+", "descent", "The abseils go down another route"),
    (r"descent\.step\.\d+", "descent", "Descent step"),
    (r"descent\.method", "descent", "Descent category (older extraction)"),
    (r"retreat\.\d+", "descent", "Retreat (where the route can be abandoned, not the way down)"),
    (r"abseils_on_route\.\d+", "descent", "Abseil on the way in or on the route (not the way down)"),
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
    (r"approach\.difficulty\.\d+", "approach", "Approach difficulty, as the page says it"),
    (r"flags\.\d+", "more", "Stated yes or no"),
]
# fields that fill a multi-pitch place of their own
OWN_PLACE = {"name", "crag", "grade", "length", "pitch_count", "rock_type", "description", "status", "pictures"}
LENGTHS = re.compile(r"(^|\.)length$|rope_length$|abseil_lengths\.\d+$")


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
                "quote": _quote(v)}
        if v.get("flag"):         # a yes or no a page states, with the catalogue word in its quote
            item["flag"] = v["flag"]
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


# -- the website's own fields (Michel 2026-12-12) ------------------------------------------

def fold_words(s) -> str:
    """Lower case, accents taken off, punctuation as single spaces."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def table_word(table: dict, words, language: str | None):
    """(code, language of the table) for printed words that a table holds whole, else None.
    With the language unknown, every language that holds the words must agree."""
    w = fold_words(words)
    if not w:
        return None
    if language in table:
        return (table[language][w], language) if w in table[language] else None
    hits = {lang: t[w] for lang, t in table.items() if w in t}
    codes = set(hits.values())
    return (codes.pop(), "/".join(sorted(hits))) if len(codes) == 1 else None


def _printed(v: dict, language: str | None) -> str | None:
    """The words as the page printed them: the original, or the value of an English page."""
    if isinstance(v.get("original"), str) and v["original"].strip():
        return v["original"]
    return v["value"] if language == "en" and isinstance(v.get("value"), str) else None


def _lang(v: dict, pages: dict) -> str | None:
    return (pages.get((v.get("attribution") or {}).get("record")) or {}).get("language")


def _curator(fields: dict, name: str) -> list[dict]:
    """A person's own values for a website field (site.<name>), newest decision only."""
    return [v for v in (fields.get(f"site.{name}") or {}).get("values") or [] if v.get("value") not in (None, "")]


def _quote(v: dict) -> dict | None:
    """The site a value is quoted from, when publish marked it a quotation."""
    return {"site": v["quoted_from"].get("site")} if v.get("quoted_from") else None


def _site_value(field: str, value, text: str, v: dict, **more) -> dict:
    return {"value": value, "text": text, "as_written": v.get("original"), "approximate": False,
            "source": _source(v.get("attribution")), "numbers": [], "quote": _quote(v), **more}


def _by_hand(field: str, vals: list[dict], read) -> dict | None:
    if not vals:
        return None
    out = [_site_value(field, read(v["value"]), str(v["value"]), v) for v in vals]
    got = {x["value"] for x in out}
    return {"field": field, "value": got.pop() if len(got) == 1 else None, "values": out,
            "by": "entered by a person",
            "note": None if len({x["value"] for x in out}) == 1 else "the entries differ: none is chosen"}


def _settle(field: str, out: list[dict], how: str, unmapped: list[str]) -> dict | None:
    """One website value from the stated ones: only when every stated value maps through the
    table and they all agree. Otherwise empty, with the words shown and the reason."""
    if not out and not unmapped:
        return None
    codes = {x["value"] for x in out if x["value"] is not None}
    note = None
    if unmapped:
        note = "words not in the table: " + "; ".join(f"“{w}”" for w in unmapped)
    elif len(codes) > 1:
        note = "the pages differ: " + ", ".join(str(c) for c in sorted(codes, key=str))
    value = codes.pop() if len(codes) == 1 and not note else None
    return {"field": field, "value": value, "values": out, "by": how, "note": note}


def face_of(fields: dict, pages: dict) -> dict | None:
    """The website's compass face: a person's entry, else the stated facings mapped through
    FACE_WORDS. None when nothing is stated."""
    hand = _by_hand("face", _curator(fields, "face"), lambda x: x if x in FACES else None)
    if hand:
        return hand
    out, unmapped = [], []
    for k, cf in fields.items():
        if not re.fullmatch(r"conditions\.aspect\.\d+", k):
            continue
        for v in cf.get("values") or []:
            if (v.get("attribution") or {}).get("kind") == "curator":
                unmapped.append(_text(k, v.get("value")) or "")
                continue
            lang = _lang(v, pages)
            words = _printed(v, lang)
            hit = table_word(FACE_WORDS, words, lang) if words else None
            if hit is None:
                unmapped.append(words or _text(k, v.get("value")) or "")
            out.append(_site_value("face", hit[0] if hit else None, words or _text(k, v.get("value")), v,
                                   table=f"{hit[1]}: “{fold_words(words)}”" if hit else None))
    return _settle("face", out, "the face table (printed words)", unmapped)


def approach_difficulty_of(fields: dict, pages: dict) -> dict | None:
    """The website's approachDifficulty (1, 2, 3): a person's entry, else the stated
    difficulty words mapped through APPROACH_WORDS. None when nothing is stated."""
    hand = _by_hand("approachDifficulty", _curator(fields, "approachDifficulty"), lambda x: _LEVEL_OF.get(x))
    if hand:
        return hand
    out, unmapped = [], []
    for k, cf in fields.items():
        if not re.fullmatch(r"approach\.difficulty\.\d+", k):
            continue
        for v in cf.get("values") or []:
            lang = _lang(v, pages)
            words = _printed(v, lang) if (v.get("attribution") or {}).get("kind") != "curator" else None
            hit = table_word(APPROACH_WORDS, words, lang) if words else None
            if hit is None:
                unmapped.append(words or _text(k, v.get("value")) or "")
            out.append(_site_value("approachDifficulty", hit[0] if hit else None, words or _text(k, v.get("value")), v,
                                   level=APPROACH_LEVELS.get(hit[0]) if hit else None,
                                   table=f"{hit[1]}: “{fold_words(words)}”" if hit else None))
    return _settle("approachDifficulty", out, "the approach words table (printed words)", unmapped)


def _abseil_stated(fields: dict) -> list[dict]:
    """Abseils the record already states: a count above nought on the way down, an abseil's
    length, an abseil on the route, a way down with its own abseils. Read, never worked out."""
    out = []
    for k, cf in fields.items():
        for v in cf.get("values") or []:
            raw = v.get("value")
            yes = (k == "descent.abseil_count" and isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0) \
                or re.fullmatch(r"descent\.abseil\.\d+\.length", k) is not None \
                or re.fullmatch(r"abseils_on_route\.\d+", k) is not None \
                or (re.fullmatch(r"descent\.methods\.\d+", k) is not None
                    and any(n.get("what") in ("number of abseils", "abseil count") and isinstance(n.get("value"), (int, float))
                            and n["value"] > 0 for n in v.get("numbers") or []))
            if yes:
                out.append(_site_value("abseil", True, f"{_family(k)[1]}: {_text(k, raw)}", v, from_field=k))
    return out


def flag_of(fields: dict, site: str) -> dict | None:
    """One yes or no flag of the website: a person's entry, else what pages state in words
    (flags.<n>, and for abseil the descent the record already holds). Never "no" from silence."""
    hand = _by_hand(site, _curator(fields, site), lambda x: {"yes": True, "no": False}.get(x))
    if hand:
        return hand
    if site == "abseil":
        got = _abseil_stated(fields)
        return {"field": site, "value": True, "values": got, "by": "the descent the record states", "note": None} if got else None
    code, out, waiting = SITE_FLAGS[site], [], []
    for k, cf in fields.items():
        if not re.fullmatch(r"flags\.\d+", k):
            continue
        for v in cf.get("values") or []:
            fl = v.get("flag") or {}
            if fl.get("code") != code:
                continue
            ok = fl.get("keyword") and not fl.get("proposed")
            if not ok:
                waiting.append(_text(k, v.get("value")) or "")
            out.append(_site_value(site, (fl.get("stated") == "yes") if ok else None, _text(k, v.get("value")), v,
                                   stated=fl.get("stated"), keyword=fl.get("keyword")))
    if not out:
        return None
    got = {x["value"] for x in out if x["value"] is not None}
    note = ("the word waits for a person on the words queue: " + "; ".join(f"“{w}”" for w in waiting)) if waiting and not got \
        else ("the pages differ: one says yes, one says no" if len(got) > 1 else None)
    return {"field": site, "value": got.pop() if len(got) == 1 else None, "values": out,
            "by": "stated in words by the page", "note": note}


def british_split(fields: dict) -> tuple[dict | None, dict | None]:
    """(tradGrade, techGrade): a person's entries, else the parts of a grade printed as a
    British trad grade with both parts ("HVS 5a") as the route's own grade. Never from
    another grade system, and never from a site's line of the same grade in many systems."""
    trad_hand = _by_hand("tradGrade", _curator(fields, "tradGrade"), str)
    tech_hand = _by_hand("techGrade", _curator(fields, "techGrade"), str)
    if trad_hand or tech_hand:
        return trad_hand, tech_hand
    trad, tech = [], []
    for v in (fields.get("grade") or {}).get("values") or []:
        g = v.get("value") if isinstance(v.get("value"), dict) else {}
        parts, printed = g.get("parts") or {}, str(g.get("original") or "")
        adj = parts.get("british_adjectival")
        techs = [x.get("value") for x in parts.get("free") or [] if isinstance(x, dict) and x.get("system") == "uk_technical"]
        # the route's own grade is the British pair as printed ("HVS 5a"): a British pair
        # printed beside the grade in other systems (a site's conversion line) is not taken
        main = str(g.get("value") or "").split()
        if adj and len(techs) == 1 and main == [adj, techs[0]] and f"{adj} {techs[0]}" in " ".join(printed.split()):
            trad.append(_site_value("tradGrade", adj, adj, v))
            tech.append(_site_value("techGrade", techs[0], techs[0], v))
        else:
            return None, None          # one grade not printed that way: neither part is filled

    def one(field, xs):
        got = {x["value"] for x in xs}
        return {"field": field, "value": got.pop(), "values": xs, "by": "printed as a British grade with both parts",
                "note": None} if len(got) == 1 else None
    return (one("tradGrade", trad), one("techGrade", tech)) if trad else (None, None)


def guide_books_of(fields: dict, books: list[dict] | None) -> list[dict]:
    """Guidebooks: a person's entries, then the research's own guidebook list, each only with
    what is recorded. No shop link, nothing looked up."""
    out = []
    for v in _curator(fields, "guideBooks"):
        b = v["value"] if isinstance(v["value"], dict) else {"title": str(v["value"])}
        out.append({**{k: b.get(k) for k in ("title", "author", "publisher", "year", "page", "isbn")},
                    "from": _source(v.get("attribution"))["label"]})
    for b in books or []:
        if b.get("title"):
            out.append({"title": b["title"], "author": None, "publisher": None, "year": None, "page": None,
                        "isbn": b.get("isbn") or None, "lead": b.get("lead"),
                        "from": "the research's guidebook list (not checked to cover this route; the page in it is not recorded)"})
    return out


def references_of(fields: dict, pitches: list, pages: dict) -> list[dict]:
    """References: the pages the published values came from (site and page address, as the
    record and its source pages hold them), then a person's entries."""
    seen: dict[str, dict] = {}
    for cf in [*fields.values(), *(cf for p in pitches for cf in (p.get("fields") or {}).values())]:
        for v in (cf or {}).get("values") or []:
            a = v.get("attribution") or {}
            if a.get("kind") != "source" or not a.get("record"):
                continue
            r = seen.setdefault(a["record"], {"site": _source(a)["label"], "url": (pages.get(a["record"]) or {}).get("url"),
                                              "record": a["record"], "values": 0, "from": "the pages the values came from"})
            r["values"] += 1
    out = sorted(seen.values(), key=lambda r: (-r["values"], r["site"] or ""))
    for v in _curator(fields, "references"):
        b = v["value"] if isinstance(v["value"], dict) else {"site": str(v["value"])}
        out.append({"site": b.get("site"), "url": b.get("url"), "record": None, "values": 0,
                    "from": _source(v.get("attribution"))["label"]})
    return out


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


def convert(rec: dict, *, crag_position: dict | None = None, picture_info: dict | None = None,
            pages: dict | None = None, guide_books: list[dict] | None = None, currency: dict | None = None) -> dict:
    """The multi-pitch.com climb shape of one curated record.

    crag_position: {"lat", "lon", "from"} of the crag, when the research's roster has one.
    It is the crag's point, not the start of the route, and it is never worked out here.
    picture_info: {picture key: {"label", "alt", "site"}} from the captures, when known. A
    picture fills the topo place only when its label, caption or alt text says it is a topo.
    Every picture fills its place whatever its rights, tagged with rights, credit and `free`.
    pages: {native record key: {"url", "language"}} of the pages the values came from, when
    known: the references' addresses and the language the face and approach tables read in.
    guide_books: the research's own guidebook list [{"title", "isbn", "lead"}], as recorded."""
    pages = pages or {}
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
        if k in OWN_PLACE or k.startswith("site.") or f.get(k) is None:
            continue
        section, label = _family(k)
        sections[section].append({**f[k], "label": label})

    trad, tech = british_split(fields)
    site = {"face": face_of(fields, pages), "approachDifficulty": approach_difficulty_of(fields, pages),
            "tradGrade": trad, "techGrade": tech, **{k: flag_of(fields, k) for k in SITE_FLAGS}}
    card = {"cliff": f.get("crag"), "routeName": f.get("name"), "grade": f.get("grade"),
            "country": _place(country), "county": _place(region), "geoLocation": geo,
            "length": f.get("length"), "pitches": f.get("pitch_count"), "approachTime": f.get("approach.time"),
            "approachDifficulty": site["approachDifficulty"], "tileImage": tile, "project": project,
            # the card's filter flags, as multi-pitch.com sets them on its card
            **{k: site[k] for k in ("abseil", "traverse", "loose", "tidal", "seepage", "polished")}}
    climb = {**card, **site, "rock": f.get("rock_type"), "intro": f.get("description"),
             "guideBooks": guide_books_of(fields, guide_books), "references": references_of(fields, rec.get("pitches") or [], pages),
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
            # current, out of date, left behind or not known: a website may refuse all but current
            "currency": currency if currency is not None else currency_of(rec),
            "crag_slug": crag_slug, "route_slug": route_slug,
            "published_at": rec.get("published_at"), "published_by": (rec.get("published_by") or {}).get("name"),
            "card": card, "climbData": climb, "more": sections["more"],
            "sources": sorted(sources.values(), key=lambda s: -s["values"]),
            "empty": {"not_stated": not_stated, "no_place": NO_PLACE,
                      # the website's own fields: why each one is empty (a flag absent is "not stated", never "no")
                      "website": {k: (x or {}).get("note") or "not stated" for k, x in site.items()
                                  if x is None or x.get("value") is None}
                      | ({} if climb["guideBooks"] else {"guideBooks": "no guidebook in the research's list or entered by a person"})
                      | ({} if climb["references"] else {"references": "no value came from a page"})}}


BOOK_KINDS = ("book_owned", "book_to_buy")
BOOK_LEFT_OUT = ("rejected", "parked")       # a person set these aside: never listed


def research_books(research_id: str) -> list[dict]:
    """The research's own guidebook list (leads of kind book_owned or book_to_buy that no
    person rejected or parked), each with its title and ISBN as recorded. No shop link."""
    from research.core import ids, store
    k = f"{ids.research_prefix(research_id)}/leads.json"
    if not store.exists(k):
        return []
    return [{"title": x.get("title"), "isbn": x.get("isbn") or None, "lead": x.get("id")}
            for x in store.read_json(k).get("leads") or []
            if x.get("kind") in BOOK_KINDS and x.get("state") not in BOOK_LEFT_OUT and x.get("title")]


def source_pages(rec: dict, cache: dict | None = None) -> dict:
    """{native record key: {"url", "language"}} for every page a value of the record came
    from, read from the native records. A record that cannot be read is left out. `cache`
    is shared by the records of one screen: a page is read once."""
    cache = {} if cache is None else cache
    from research.core import store
    keys = {(v.get("attribution") or {}).get("record")
            for cf in [*(rec.get("fields") or {}).values(),
                       *(cf for p in rec.get("pitches") or [] for cf in (p.get("fields") or {}).values())]
            for v in (cf or {}).get("values") or []} - {None}
    out = {}
    for k in sorted(keys):
        if k not in cache:
            try:
                n = store.read_json(k) if store.exists(k) else None
            except Exception:      # an unreadable record gives no address, never a guessed one
                n = None
            cache[k] = {"url": n.get("source_url"), "language": n.get("language")} if isinstance(n, dict) else None
        if cache[k]:
            out[k] = cache[k]
    return out


def currency_of(rec: dict) -> dict:
    """Whether a curated record is still what publishing now would produce (stages/outofdate.py),
    in the form the climb carries. Not known when it cannot be worked out here."""
    from research.stages import outofdate
    key, rid = rec.get("key"), rec.get("research_id")
    try:
        state = outofdate.record_state(key, outofdate.Context(rid)) if key and rid else None
    except Exception:    # no research to compare with (a record read on its own): never shown as current
        state = None
    if state and state.get("version") != rec.get("version"):
        state = {"state": "out_of_date", "changes": [{"text": "A newer version of this route was published."}]}
    return outofdate.for_export(state)

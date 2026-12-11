"""The kinds of climbing and the kinds of rock, as sites name them. Mechanics, no model.

A page or a database says what kind of climbing a route is in its own words ("deportiva",
"terrain d'aventure", "Mehrseillängen", "psicobloc"). The record keeps those words. This
catalogue says which KIND such words name, so records from different sites and languages
can be compared and filtered. The names are kept narrow on purpose: a word that also
has an everyday meaning on a climbing page ("clean" rock, "dry" weather, a "bloc coincé",
an "alpine" hut, "in winter") is not a name here, so a kind is missed sooner than made
up. Like the grade catalogue it only recognises words that are
there: it never decides a kind from a grade, a rating, the gear or the area, and a route
whose source names no kind has none.

Written 2026-12-05 from three open sources (Michel: "there are more than trad and sport,
find them out"):
  - Wikipedia, "Climbing": its rock-based and mountain-based types;
  - OpenStreetMap's climbing tagging (climbing:sport, :trad, :boulder, :toprope, :ice,
    :mixed, :deepwater, :aid, :multipitch ...);
  - Camptocamp's own published field lists (activities, climbing_outdoor_types,
    rock_types, route configuration and climbing styles), from its open-source code.
theCrag and UKC refuse automated reads of their help pages; they were not read.

    kinds_of(words)      the kinds the words name: ["sport"]
    forms_of(words)      one pitch or several: ["multi-pitch"]
    rocks_of(words)      the rocks the words name: ["limestone"]
    protection_style(gear, statements)   gear | bolted | mixed, DERIVED from the words
    from_site(site, field, value)   a database's own coded value -> kind and form codes
"""
from __future__ import annotations

import functools
import re
import unicodedata

# The codes are the project's own data dictionary (knowledge/data/taxonomy.md, family
# `discipline`, live values in knowledge/data/taxonomy-values.json), which already followed
# OpenBeta's ClimbType and OpenStreetMap's climbing tags. Michel's split (2026-12-05): the
# KIND of climbing is how a route is climbed and protected (trad, sport, bouldering ...);
# one pitch or several is a PROPERTY of the route (its form), not a kind.
#
# code -> (what it is, words that name it in English, French, Italian, German, Spanish)
KINDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "trad": ("the leader places and removes the protection",
             ("trad", "traditional", "adventure climbing", "terrain d'aventure", "terrain d aventure",
              "tradizionale", "clean climbing", "klassisch", "clasica", "clásica", "autoproteccion", "autoprotección",
              "a proteggere", "da proteggere")),
    "sport": ("protected by bolts already in place",
              ("sport", "sport climbing", "bolted", "sportive", "sportiva", "deportiva", "sportklettern", "sportkletterei",
               "equipada", "équipée", "attrezzata", "spittata", "plaisir")),
    "bouldering": ("short problems climbed without a rope, above pads",
                   ("boulder", "bouldering", "escalade de bloc", "búlder", "bulder", "sassismo")),
    "aid": ("progress by pulling or standing on gear",
            ("aid", "aid climbing", "artificial", "artificielle", "artif", "artificiale", "technisch", "technische kletterei",
             "escalada artificial")),
    "tr": ("top rope: climbed with the rope already through an anchor above",
           ("top rope", "top-rope", "toprope", "moulinette", "in moulinette", "top roping")),
    "deepwatersolo": ("climbed without a rope above deep water",
                      ("deep water solo", "deep water soloing", "dws", "psicobloc", "psicobloque")),
    "alpine": ("a mountain route over rock, snow or ice, where reaching the top and getting down are part of it",
               ("alpine climbing", "alpine route", "alpinism", "alpinisme", "alpinismo", "alpinklettern", "hochtour",
                "rocher haute montagne", "roccia alta montagna", "roca alta montaña", "mountaineering")),
    "ice": ("frozen waterfalls and ice",
            ("ice climbing", "ice route", "icefall", "cascade de glace", "eisklettern", "eisfall", "cascata di ghiaccio",
             "escalada en hielo")),
    "mixed": ("rock and ice together, climbed with ice tools",
              ("mixed climbing", "mixed route", "escalade mixte", "terrain mixte", "misto", "mixedklettern")),
    "snow": ("snow climbing", ("snow climbing", "snow route", "course de neige", "via di neve", "schneetour", "firnflanke")),
    "via-ferrata": ("a route fixed with cables, rungs and ladders",
                    ("via ferrata", "ferrata", "klettersteig", "vía ferrata", "via ferrada")),
    "scrambling": ("easy climbing where the hands are used, usually without a rope",
                   ("scramble", "scrambling", "grimpée", "kraxeln", "trepada", "facile arrampicata")),
    # accepted by Michel on the Agents screen, 2026-12-06, and added to the dictionary
    "free-solo": ("climbed alone without a rope or protection", ("free solo", "free soloing", "solo intégral", "solo integral")),
    "winter": ("a rock or mixed route climbed in winter conditions",
               ("winter climbing", "winter route", "scottish winter", "hivernale", "invernale", "winterbegehung")),
}

# A property of the route, not a kind: how long it is in rope lengths.
FORMS: dict[str, tuple[str, tuple[str, ...]]] = {
    "single-pitch": ("one rope length",
                     ("single pitch", "single-pitch", "couenne", "monotiro", "einseillänge", "einseillängen", "una longitud",
                      "un largo")),
    "multi-pitch": ("several rope lengths",
                    ("multi-pitch", "multi pitch", "multipitch", "grande voie", "grandes voies", "via lunga", "vie lunghe",
                     "mehrseillängen", "mehrseillänge", "mehrseillängenroute", "varios largos", "ruta de varios largos",
                     "via de varios largos", "vía larga")),
    "big-wall": ("a long route that normally takes more than a day on the wall",
                 ("big wall", "bigwall", "grande parete", "gran pared")),
}

# Recognised, but NOT yet in the data dictionary: proposed additions for a person to accept.
PROPOSED: dict[str, tuple[str, tuple[str, ...]]] = {
    # proposed again on 2026-12-06 with Michel's own meaning (he rejected the first, thinner one)
    "dry-tooling": ("climbing with ice axes and crampons where there is no ice: outdoors mostly on rock walls and in "
                    "large caves, indoors on walls with special holds",
                    ("dry tooling", "drytooling", "dry-tooling")),
}
# A proposal put to the person again after this date: an earlier decision on it no longer
# settles it (research/vocabulary.py), because what is proposed has changed.
REPROPOSED = {"kind:dry-tooling": "2026-12-06T12:00:00Z"}

# --- how a route is protected: the dictionary's `protectionStyle` ---------------------------
# gear | bolted | mixed (| none). Unlike a kind, this is DERIVED, by Michel's rule of
# 2026-12-05: "websites and guides will tell you if you need to bring nuts and cams; in that
# case I consider it trad climbing, with some protection already there". So:
#   the gear to carry names leader protection (nuts, cams ...)      -> gear is needed
#   the page describes protection in place (bolts, pitons ...)       -> some is fixed
#   both -> "mixed"; gear only -> "gear"; fixed only -> "bolted"; neither -> not stated
# A derived value always travels with the words it was derived from, and is never shown as
# something the source states.
RACK_WORDS = ("nuts", "nut", "wires", "stoppers", "hexes", "cams", "cam", "camalots", "camalot", "friends", "friend",
              "fisureros", "fisurero", "empotradores", "coinceurs", "coinceur", "câblés", "cables", "dadi", "nut e friend",
              "klemmkeile", "keile", "klemmgeräte", "rack", "trad rack", "aliens", "totems", "tricams", "micros")
FIXED_WORDS = ("bolt", "bolts", "bolted", "parabolt", "parabolts", "spit", "spits", "químico", "químicos", "quimicos",
               "chapa", "chapas", "bohrhaken", "klebehaken", "goujon", "goujons", "broche", "broches", "piton", "pitons",
               "pitón", "pitones", "peg", "pegs", "clavo", "clavos", "chiodo", "chiodi", "haken", "normalhaken", "fix", "fixe",
               "equipada", "équipée", "équipé", "attrezzata", "eingerichtet", "resinati")


# words by which a page itself says "partly equipped": some gear in place, some to place
PARTLY_WORDS = ("mixed trad", "partly bolted", "partially bolted", "partly equipped", "semiequipada", "semi-equipada",
                "semi equipada", "semiequipado", "partiellement équipé", "partiellement équipée", "parzialmente attrezzata",
                "teilweise eingerichtet", "da integrare", "à compléter", "a completar")


def _words_in(text, names) -> list[str]:
    t = f" {fold(text)} "
    return [n for n in names if f" {fold(n)} " in t]


def protection_style(gear_to_carry, protection_statements="") -> dict | None:
    """The dictionary's protectionStyle, derived from the words of the page:
    {"value": "gear"|"bolted"|"mixed", "rack_words": [...], "fixed_words": [...]}, or None
    when the page names neither leader protection to bring nor protection in place."""
    rack = _words_in(gear_to_carry, RACK_WORDS)
    both = f"{protection_statements} {gear_to_carry}"
    fixed, partly = _words_in(both, FIXED_WORDS), _words_in(both, PARTLY_WORDS)
    if not rack and not fixed and not partly:
        return None
    value = "mixed" if partly or (rack and fixed) else "gear" if rack else "bolted"
    return {"value": value, "rack_words": rack, "fixed_words": fixed, **({"partly_words": partly} if partly else {})}


def kind_from_protection(style: dict | None) -> dict | None:
    """Michel's rule: a route you bring nuts and cams for is trad, with or without some
    protection already in place. Returns {"kind": "trad", "derived_from": ...} or None; a
    fully bolted route gets no kind from this rule."""
    if not style or style["value"] not in ("gear", "mixed"):
        return None
    if not style["rack_words"]:        # "partly equipped" alone does not say you bring a rack
        return None
    return {"kind": "trad", "derived_from": style["rack_words"],
            "note": "derived: the page says to bring " + ", ".join(style["rack_words"])
                    + (" and describes protection in place (" + ", ".join(style["fixed_words"]) + ")" if style["value"] == "mixed" else "")}


# rock code (the data dictionary's `rock` family) -> words that name it
ROCKS: dict[str, tuple[str, ...]] = {
    "limestone": ("limestone", "calcaire", "calcare", "kalk", "kalkstein", "caliza", "calcari"),
    "dolomite": ("dolomite", "dolomie", "dolomia", "dolomit", "dolomía"),
    "granite": ("granite", "granit", "granito"),
    "gneiss": ("gneiss", "gneis"),
    "sandstone": ("sandstone", "grès", "gres", "arenaria", "sandstein", "arenisca"),
    "gritstone": ("gritstone", "grit"),
    "conglomerate": ("conglomerate", "conglomerat", "conglomérat", "conglomerato", "konglomerat", "conglomerado",
                     "pouding", "poudingue", "puddingstone"),
    "quartzite": ("quartzite", "quartzit", "cuarcita", "quarzite"),
    "schist": ("schist", "schiste", "scisto", "schiefer", "esquisto"),
    "slate": ("slate", "ardoise", "pizarra", "ardesia"),
    "basalt": ("basalt", "basalte", "basalto"),
    "rhyolite": ("rhyolite", "riolite", "rhyolith", "riolita"),
    "dolerite": ("dolerite", "dolérite", "dolerit"),
    "gabbro": ("gabbro", "gabro"),
    "andesite": ("andesite", "andesit", "andesita"),
    "phonolite": ("phonolite", "phonolith", "fonolite"),
    "chalk": ("chalk", "craie", "kreide", "creta"),
    "volcanic": ("volcanic", "volcanique", "vulcanico", "vulkanisch", "volcánica", "tuff", "tufo"),
    # accepted by Michel on the Agents screen, 2026-12-06, and added to the dictionary
    "trachyte": ("trachyte", "trachite", "trachyt", "traquita"),
    "migmatite": ("migmatite", "migmatit"),
    "molasse": ("molasse", "mollasse", "mollasse calcaire", "mollasse_calcaire"),
}
# named by Camptocamp's own rock list but not in the data dictionary: proposed additions
PROPOSED_ROCKS: dict[str, tuple[str, ...]] = {}
# "artificial" was proposed (Camptocamp lists it as a rock) and rejected by Michel on
# 2026-12-06: it describes a climbing wall, not a rock. It is not recognised as a rock.

# a database's own coded values (never the agent's reading): site -> field -> value -> kinds
SITE_VALUES = {
    "camptocamp": {"climbing_outdoor_type": {"single": ["single-pitch"], "multi": ["multi-pitch"], "bloc": ["bouldering"],
                                             "psicobloc": ["deepwatersolo"]},
                   "activities": {"rock_climbing": [], "mountain_climbing": ["alpine"], "ice_climbing": ["ice"],
                                  "snow_ice_mixed": ["mixed"], "via_ferrata": ["via-ferrata"]}},
    "osm": {"climbing:sport": {"yes": ["sport"]}, "climbing:trad": {"yes": ["trad"]}, "climbing:boulder": {"yes": ["bouldering"]},
            "climbing:toprope": {"yes": ["tr"]}, "climbing:ice": {"yes": ["ice"]}, "climbing:mixed": {"yes": ["mixed"]},
            "climbing:deepwater": {"yes": ["deepwatersolo"]}, "climbing:aid": {"yes": ["aid"]},
            "climbing:multipitch": {"yes": ["multi-pitch"]}, "climbing:dry": {"yes": ["dry-tooling"]}},
    # UKC's grade types, only the two confirmed against its own pages (2026-12-04)
    "ukc": {"gradetype+gradesystem": {"2+2": ["trad"], "3+6": ["sport"]}},
}


def fold(s) -> str:
    return _fold(str(s or ""))


@functools.lru_cache(maxsize=8192)
def _fold(s: str) -> str:
    # pure; remembered because the same word lists are folded for every record (match.list, 2026-12-11)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9']+", " ", s).strip()


def _find(words: str, table: dict) -> list[str]:
    text = f" {fold(words)} "
    out = []
    for key, value in table.items():
        names = value[1] if len(value) == 2 and isinstance(value[1], tuple) else value
        if any(f" {fold(n)} " in text for n in names):
            out.append(key)
    return out


def kinds_of(words, proposed: bool = True) -> list[str]:
    """The kinds of climbing the words name (how it is climbed and protected), dictionary
    codes first, then the proposed ones. Never a form (one pitch or several)."""
    found = _find(words, KINDS) + (_find(words, PROPOSED) if proposed else [])
    text = f" {fold(words)} "
    if "aid" in found and re.search(r"\bfirst aid\b", text):
        found.remove("aid")
    if "deepwatersolo" in found and "free-solo" in found and " free solo" not in text:
        found.remove("free-solo")
    return found


def forms_of(words) -> list[str]:
    """The form the words name: single-pitch, multi-pitch, big-wall. A property, not a kind."""
    return _find(words, FORMS)


def rocks_of(words, proposed: bool = True) -> list[str]:
    return _find(words, ROCKS) + (_find(words, PROPOSED_ROCKS) if proposed else [])


def is_form(code: str) -> bool:
    return code in FORMS


def from_site(site: str, field: str, value) -> list[str]:
    """Kinds a database states with its own coded value; [] when it is not a known value."""
    table = (SITE_VALUES.get(site) or {}).get(field) or {}
    vals = value if isinstance(value, (list, tuple)) else [value]
    out = []
    for v in vals:
        for k in table.get(str(v), []):
            if k not in out:
                out.append(k)
    return out

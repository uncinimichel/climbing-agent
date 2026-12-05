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

    kinds_of(words)      the kinds the words name: ["sport", "multi_pitch"]
    rocks_of(words)      the rocks the words name: ["limestone"]
    from_site(site, field, value)   a database's own coded value -> kinds
"""
from __future__ import annotations

import re
import unicodedata

# kind -> (what it is, words that name it in English, French, Italian, German, Spanish)
KINDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "trad": ("the leader places and removes the protection",
             ("trad", "traditional", "adventure climbing", "terrain d'aventure", "terrain d aventure",
              "tradizionale", "clean climbing", "klassisch", "clasica", "clásica", "autoproteccion", "autoprotección",
              "a proteggere", "da proteggere")),
    "sport": ("protected by bolts already in place",
              ("sport", "sport climbing", "bolted", "sportive", "sportiva", "deportiva", "sportklettern", "sportkletterei",
               "equipada", "équipée", "attrezzata", "spittata", "plaisir")),
    "mixed_trad": ("partly bolted: some gear in place, some to place",
                   ("mixed trad", "partly bolted", "partially bolted", "partly equipped", "semiequipada", "semi-equipada",
                    "semi equipada", "partiellement équipé", "partiellement équipée", "parzialmente attrezzata",
                    "teilweise eingerichtet", "da integrare", "à compléter")),
    "aid": ("progress by pulling or standing on gear",
            ("aid", "aid climbing", "artificial", "artificielle", "artif", "artificiale", "technisch", "technische kletterei",
             "escalada artificial")),
    "top_rope": ("climbed with the rope already through an anchor above",
                 ("top rope", "top-rope", "toprope", "moulinette", "in moulinette", "top roping")),
    "boulder": ("short problems climbed without a rope, above pads",
                ("boulder", "bouldering", "escalade de bloc", "búlder", "bulder", "sassismo")),
    "deep_water_solo": ("climbed without a rope above deep water",
                        ("deep water solo", "deep water soloing", "dws", "psicobloc", "psicobloque")),
    "free_solo": ("climbed alone without a rope or protection", ("free solo", "free soloing", "solo intégral", "solo integral")),
    "big_wall": ("a long route that normally takes more than a day on the wall",
                 ("big wall", "bigwall", "grande parete", "gran pared")),
    "alpine": ("a mountain route over rock, snow or ice, where reaching the top and getting down are part of it",
               ("alpine climbing", "alpine route", "alpinism", "alpinisme", "alpinismo", "alpinklettern", "hochtour",
                "rocher haute montagne", "roccia alta montagna", "roca alta montaña", "mountaineering")),
    "ice": ("frozen waterfalls and ice",
            ("ice climbing", "ice route", "icefall", "cascade de glace", "eisklettern", "eisfall", "cascata di ghiaccio",
             "escalada en hielo")),
    "mixed": ("rock and ice together, climbed with ice tools",
              ("mixed climbing", "mixed route", "escalade mixte", "terrain mixte", "misto", "mixedklettern")),
    "dry_tooling": ("bare rock climbed with ice tools", ("dry tooling", "drytooling", "dry-tooling")),
    "via_ferrata": ("a route fixed with cables, rungs and ladders",
                    ("via ferrata", "ferrata", "klettersteig", "vía ferrata", "via ferrada")),
    "scrambling": ("easy climbing where the hands are used, usually without a rope",
                   ("scramble", "scrambling", "grimpée", "kraxeln", "trepada", "facile arrampicata")),
    "winter": ("a rock or mixed route climbed in winter conditions",
               ("winter climbing", "winter route", "scottish winter", "hivernale", "invernale", "winterbegehung")),
    "single_pitch": ("one rope length",
                     ("single pitch", "single-pitch", "couenne", "monotiro", "einseillänge", "einseillängen", "una longitud",
                      "un largo")),
    "multi_pitch": ("several rope lengths",
                    ("multi-pitch", "multi pitch", "multipitch", "grande voie", "grandes voies", "via lunga", "vie lunghe",
                     "mehrseillängen", "mehrseillänge", "mehrseillängenroute", "varios largos", "ruta de varios largos",
                     "via de varios largos", "vía larga")),
}

# rock -> words that name it (Camptocamp's own rock list, plus the rocks of the areas worked on)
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
    "schist": ("schist", "schiste", "scisto", "schiefer", "esquisto", "slate", "ardoise", "pizarra"),
    "basalt": ("basalt", "basalte", "basalto"),
    "rhyolite": ("rhyolite", "riolite", "rhyolith", "riolita"),
    "trachyte": ("trachyte", "trachite", "trachyt", "traquita"),
    "dolerite": ("dolerite", "dolérite", "dolerit"),
    "gabbro": ("gabbro", "gabro"),
    "migmatite": ("migmatite", "migmatit"),
    "molasse": ("molasse", "mollasse", "mollasse calcaire", "mollasse_calcaire"),
    "chalk": ("chalk", "craie", "kreide", "creta"),
    "volcanic": ("volcanic", "volcanique", "vulcanico", "vulkanisch", "volcánica", "tuff", "tufo", "andesite", "andesit"),
    "artificial": ("artificial", "artificiel", "artificiale", "künstlich"),
}

# a database's own coded values (never the agent's reading): site -> field -> value -> kinds
SITE_VALUES = {
    "camptocamp": {"climbing_outdoor_type": {"single": ["single_pitch"], "multi": ["multi_pitch"], "bloc": ["boulder"],
                                             "psicobloc": ["deep_water_solo"]},
                   "activities": {"rock_climbing": [], "mountain_climbing": ["alpine"], "ice_climbing": ["ice"],
                                  "snow_ice_mixed": ["mixed"], "via_ferrata": ["via_ferrata"]}},
    "osm": {"climbing:sport": {"yes": ["sport"]}, "climbing:trad": {"yes": ["trad"]}, "climbing:boulder": {"yes": ["boulder"]},
            "climbing:toprope": {"yes": ["top_rope"]}, "climbing:ice": {"yes": ["ice"]}, "climbing:mixed": {"yes": ["mixed"]},
            "climbing:deepwater": {"yes": ["deep_water_solo"]}, "climbing:aid": {"yes": ["aid"]},
            "climbing:multipitch": {"yes": ["multi_pitch"]}, "climbing:dry": {"yes": ["dry_tooling"]}},
    # UKC's grade types, only the two confirmed against its own pages (2026-12-04)
    "ukc": {"gradetype+gradesystem": {"2+2": ["trad"], "3+6": ["sport"]}},
}


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9']+", " ", s).strip()


def _find(words: str, table: dict) -> list[str]:
    text = f" {fold(words)} "
    out = []
    for key, value in table.items():
        names = value[1] if isinstance(value[0], str) and isinstance(value[-1], tuple) and len(value) == 2 else value
        if any(f" {fold(n)} " in text for n in names) and key not in out:
            out.append(key)
    return out


def kinds_of(words) -> list[str]:
    """The kinds of climbing the words name, in catalogue order. A longer name wins over a
    shorter one inside it: "mixed trad" is mixed_trad, not mixed and trad; "deep water solo"
    is not free_solo; "escalada artificial" is aid."""
    found = _find(words, KINDS)
    text = f" {fold(words)} "
    if "mixed_trad" in found:
        rest = text
        for n in KINDS["mixed_trad"][1]:
            rest = rest.replace(f" {fold(n)} ", " ")
        found = [k for k in found if k not in ("mixed", "trad", "sport") or any(f" {fold(n)} " in rest for n in KINDS[k][1])]
    if "aid" in found and re.search(r"\bfirst aid\b", text):
        found.remove("aid")
    return found


def rocks_of(words) -> list[str]:
    return _find(words, ROCKS)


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

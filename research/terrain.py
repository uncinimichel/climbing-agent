"""The shape of the rock a route or a pitch climbs, as its description says it. Mechanics,
no model.

Accepted by Michel on 2026-12-07 ("leggermente inclinato, that means more slab, which is a
nice thing to capture ... slab, overhanging and what else"). A description is kept in the
page's own words; this catalogue only attaches TAGS to it by keyword, so routes can be
filtered ("has a chimney", "slab climbing"). A tag is a filter, never a claim: words the
catalogue does not know stay untagged, and nothing is worked out from a grade, an area or
a rock type.

    terrain_of(words, language)     the codes the words name: ["slab", "crack"]
    tags(words, language)           [{"value": code, "family": "feature", "by": "keyword", "keyword": the word}]

Codes are the data dictionary's `feature` family (knowledge/data/taxonomy-values.json); a
test fails when a code here is not in the dictionary. Words are English, French, Italian,
German and Spanish, accents folded, matched as whole words, and kept narrow: a word that
is also an everyday word or a place name part ("face" in "north face", "wall" in "Bow
Wall", "ridge" in "Stanage Ridge") is read only where it describes the climbing.
"""
from __future__ import annotations

import re
import unicodedata

# dictionary `feature` code -> words that name it
TERRAIN: dict[str, tuple[str, ...]] = {
    "slab": ("slab", "slabs", "slabby", "dalle", "dalles", "placca", "placche", "placca inclinata", "platte", "platten",
             "reibungsplatte", "placa", "placas", "placa tumbada", "tumbado", "tumbada"),
    "face": ("face climbing", "wall climbing", "open wall", "steep wall", "vertical wall", "blank wall", "compact wall",
             "mur", "mur raide", "mur vertical", "muro", "muro verticale", "parete verticale", "wandkletterei",
             "steilwand", "muro vertical", "pared vertical"),
    "crack": ("crack", "cracks", "hand crack", "finger crack", "fissure", "fissures", "fessura", "fessure", "riss", "risse",
              "handriss", "fingerriss", "fisura", "fisuras", "grieta"),
    "offwidth": ("offwidth", "off width", "off-width", "fissure large", "fessura larga", "fuori misura", "schulterriss",
                 "fisura ancha"),
    "chimney": ("chimney", "chimneys", "cheminee", "cheminees", "camino", "camini", "caminetto", "kamin", "kamine",
                "chimenea", "chimeneas"),
    "corner": ("corner", "corners", "dihedral", "open book", "diedre", "diedres", "diedro", "diedri", "verschneidung",
               "verschneidungen", "diedros"),
    "groove": ("groove", "grooves", "cannelure", "cannelures", "goulotte", "canale", "rinne", "canalizo", "canaleta"),
    "arête": ("arete", "aretes", "spigolo", "spigoli", "kante", "kanten", "arista", "aristas", "espolon"),
    "ridge": ("ridge climbing", "along the ridge", "ridge crest", "on the ridge", "crete", "cresta", "creste", "grat",
              "grate", "cresteria", "cresterio"),
    "roof": ("roof", "roofs", "toit", "toits", "tetto", "tetti", "dach", "dacher", "techo", "techos"),
    "bulge": ("bulge", "bulges", "bombe", "bombement", "pancia", "strapiombino", "wulst", "panza", "bombo"),
    "flake": ("flake", "flakes", "ecaille", "ecailles", "lama", "lame", "scaglia", "schuppe", "schuppen", "laja", "lajas"),
    "pillar": ("pillar", "pillars", "pilier", "piliers", "pilastro", "pilastri", "pfeiler", "pilar", "pilares"),
    "gully": ("gully", "gullies", "couloir", "couloirs", "canalone", "canaloni", "schlucht", "canal", "corredor"),
    "ramp": ("ramp", "ramps", "rampe", "rampes", "rampa", "rampe inclinee"),
    "tufa": ("tufa", "tufas", "colonnette", "colonnettes", "canna", "canne", "sinter", "sintersaule", "chorrera",
             "chorreras"),
    "pockets": ("pocket", "pockets", "trou", "trous", "buco", "buchi", "loch", "locher", "agujero", "agujeros",
                "gotas de agua"),
}


# Steepness words. Not in the data dictionary's exported families (knowledge/data/
# taxonomy-values.json is written by the Curation Studio, never by hand here). Michel,
# 2026-12-08: "we capture everything and as we go along we build our dictionary; it is a
# human decision whether to add terms in there or not". His decision of 2026-12-09 on the
# words queue: "overhanging" is accepted, "vertical" is rejected and no longer tagged.
STEEPNESS: dict[str, tuple[str, tuple[str, ...]]] = {
    "overhanging": ("rock steeper than vertical, as the page describes a pitch or a wall",
                    ("overhanging", "overhang", "overhangs", "steeply overhanging", "gently overhanging", "deversant",
                     "deversante", "devers", "surplomb", "surplombant", "strapiombante", "strapiombo", "strapiombi",
                     "uberhangend", "uberhangende", "uberhangender", "uberhangendes", "uberhangenden", "uberhang", "desplomado", "desplomada", "desplome", "extraplomo",
                     "extraplomado", "extraplomada")),
}
# Steepness words still waiting for a person on the words queue; their tags carry "proposed": true.
PROPOSED: dict[str, tuple[str, tuple[str, ...]]] = {}

# Words that mean something else in another language ("camino" is a chimney in Italian and
# a path in Spanish, "loch" a pocket in German and a lake in Scotland, "grate" and "lame"
# are English words): read only when the record's language is one of these.
ONLY_IN = {"camino": ("it",), "canal": ("es", "ca"), "canale": ("it",), "mur": ("fr",), "dach": ("de",), "loch": ("de",),
           "grate": ("de",), "lame": ("it", "fr"), "lama": ("it",), "canne": ("it",), "canna": ("it",), "rampe": ("fr", "de"),
           "trou": ("fr",), "trous": ("fr",), "placa": ("es", "ca"), "placas": ("es", "ca"), "platte": ("de",),
           "platten": ("de",), "muro": ("it", "es"), "sinter": ("de",), "kante": ("de",), "kanten": ("de",)}


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


_FOLDED = {code: sorted({fold(n) for n in names}, key=len, reverse=True) for code, names in TERRAIN.items()}
_FOLDED_PROPOSED = {code: sorted({fold(n) for n in names}, key=len, reverse=True) for code, (_, names) in PROPOSED.items()}
_FOLDED_STEEPNESS = {code: sorted({fold(n) for n in names}, key=len, reverse=True) for code, (_, names) in STEEPNESS.items()}


def _hits(words, language: str | None = None) -> list[tuple[str, str]]:
    text = f" {fold(words)} "
    out = []
    for code, names in _FOLDED.items():
        hit = next((n for n in names if f" {n} " in text and (n not in ONLY_IN or language in ONLY_IN[n])), None)
        if hit:
            out.append((code, hit))
    return out


def _word_hits(words, table) -> list[tuple[str, str]]:
    text = f" {fold(words)} "
    out = []
    for code, names in table.items():
        hit = next((n for n in names if f" {n} " in text), None)
        if hit:
            out.append((code, hit))
    return out


def terrain_of(words, language: str | None = None, proposed: bool = False) -> list[str]:
    """Feature codes, then the accepted steepness words; proposed words only when asked."""
    return ([c for c, _ in _hits(words, language)] + [c for c, _ in _word_hits(words, _FOLDED_STEEPNESS)]
            + ([c for c, _ in _word_hits(words, _FOLDED_PROPOSED)] if proposed else []))


def tags(words, language: str | None = None) -> list[dict]:
    """Dictionary codes first; then steepness: accepted words, and proposed ones marked as proposed."""
    return ([{"value": c, "family": "feature", "by": "keyword", "keyword": k} for c, k in _hits(words, language)]
            + [{"value": c, "family": "steepness", "by": "keyword", "keyword": k} for c, k in _word_hits(words, _FOLDED_STEEPNESS)]
            + [{"value": c, "family": "steepness", "by": "keyword", "keyword": k, "proposed": True}
               for c, k in _word_hits(words, _FOLDED_PROPOSED)])

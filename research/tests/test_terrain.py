"""Terrain: tags by keyword only, codes from the project's dictionary, everyday words and
place names never read as terrain."""
import json
from pathlib import Path

import pytest

from research import terrain as T
from research.stages import normalise

DICTIONARY = json.loads((Path(__file__).resolve().parents[2] / "knowledge" / "data" / "taxonomy-values.json").read_text())["families"]


def test_codes_are_the_dictionarys_own():
    assert set(T.TERRAIN) == {v["code"] for v in DICTIONARY["feature"]}        # none invented, none forgotten


CASES = [
    ("placca leggermente inclinata", None, ["slab"]), ("dalle compacte", None, ["slab"]), ("overhanging crack", None, ["crack"]),
    ("Kamin, dann Verschneidung", None, ["chimney", "corner"]), ("Diedro y luego una placa tumbada", "es", ["corner", "slab"]),
    ("un dièdre puis le toit", None, ["corner", "roof"]), ("Spigolo aereo", None, ["arête"]),
    ("fessura larga fuori misura", None, ["crack", "offwidth"]),
    ("Riss zum Pfeiler", None, ["crack", "pillar"]), ("steep wall climbing on pockets", None, ["face", "pockets"]),
    ("Sinter und Löcher", "de", ["tufa", "pockets"]), ("follow the flake to a groove", None, ["flake", "groove"]),
    # a word of two languages is read only in the language where it is terrain
    ("salire il camino", "it", ["chimney"]), ("seguir el camino hasta la base", "es", []), ("salire il camino", None, []),
    ("walk past the loch", "en", []), ("ein Loch in der Platte", "de", ["pockets", "slab"]),
    # never guessed: place names, everyday words, parts of other words
    ("The north face of the Eiger", None, []), ("Bow Wall area", None, []), ("Stanage Ridge is popular", None, []),
    ("crackers for lunch", None, []), ("la parete nord", "it", []), ("un bel tiro", "it", []), ("", None, []), (None, None, []),
]


@pytest.mark.parametrize("words,lang,want", CASES)
def test_terrain_words(words, lang, want):
    assert sorted(T.terrain_of(words, lang)) == sorted(want)


def test_tags_name_the_word_they_came_from():
    assert set(T.ONLY_IN) <= {T.fold(n) for names in T.TERRAIN.values() for n in names}
    assert T.tags("Die Schlüsselstelle im Kamin") == [{"value": "chimney", "family": "feature", "by": "keyword", "keyword": "kamin"}]


def test_labels_carry_terrain_of_the_route_and_of_each_pitch():
    f = lambda v: {"value": v, "as_written": v, "evidence": [{"capture": "c", "quote": v}]}
    rec = {"source": "s", "description": f("A fine slab route."),
           "pitches": [{"number": 1, "description": f("Up the chimney.")}, {"number": 2, "description": f("Easy ground.")},
                       {"number": 3, "description": None}]}
    got = normalise.labels({"k": rec})["terrain"]
    assert {"code": "slab", "record": "k", "how": "words", "words": ["slab"]} in got
    assert {"code": "chimney", "record": "k", "how": "words", "words": ["chimney"], "pitch": 1} in got
    assert len(got) == 2


def test_steepness_words_are_captured_as_proposed_until_a_person_adds_them_to_the_dictionary():
    """Michel, 2026-12-08: "we capture everything ... it is a human decision whether to add terms"."""
    assert not set(T.PROPOSED) & {v["code"] for v in DICTIONARY["feature"]}
    got = T.tags("leicht überhängender Riss")
    assert {"value": "crack", "family": "feature", "by": "keyword", "keyword": "riss"} in got
    assert {"value": "overhanging", "family": "steepness", "by": "keyword", "keyword": "uberhangender", "proposed": True} in got
    assert T.terrain_of("overhanging crack", proposed=True) == ["crack", "overhanging"]
    assert T.terrain_of("overhanging crack") == ["crack"]
    assert sorted(T.terrain_of("muro desplomado y luego vertical", "es", proposed=True)) == ["face", "overhanging", "vertical"]
    assert T.tags("strapiombante")[0]["proposed"] is True

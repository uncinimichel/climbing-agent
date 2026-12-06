"""Kinds of climbing, forms, rocks and the derived protection style: the project's own
dictionary codes, recognised from the words sites use in five languages, never made up."""
import json
from pathlib import Path

import pytest

from research import climbtypes as C

DICTIONARY = json.loads((Path(__file__).resolve().parents[2] / "knowledge" / "data" / "taxonomy-values.json").read_text())["families"]


def codes(family):
    return {v["code"] if isinstance(v, dict) else v for v in DICTIONARY[family]}


def test_codes_are_the_projects_own_data_dictionary():
    assert set(C.KINDS) | set(C.FORMS) == codes("discipline")          # nothing invented, nothing left out
    assert set(C.ROCKS) == codes("rock")
    assert not (set(C.PROPOSED) & codes("discipline")) and not (set(C.PROPOSED_ROCKS) & codes("rock"))
    assert set(C.FORMS) == {"single-pitch", "multi-pitch", "big-wall"}  # a property of the route, not a kind


KIND_SAMPLES = [
    ("vía deportiva equipada con parabolts", ["sport"]), ("Sport", ["sport"]), ("Trad", ["trad"]),
    ("terrain d'aventure", ["trad"]), ("Escalada artificial A2", ["aid"]),
    ("Cascade de glace", ["ice"]), ("Eisklettern", ["ice"]), ("ice climbing", ["ice"]),
    ("Klettersteig K4", ["via-ferrata"]), ("via ferrata", ["via-ferrata"]),
    ("psicobloc", ["deepwatersolo"]), ("Deep water solo above the sea", ["deepwatersolo"]),
    ("escalade de bloc", ["bouldering"]), ("Bouldering", ["bouldering"]),
    ("top rope only", ["tr"]), ("moulinette", ["tr"]), ("A grade 3 scramble", ["scrambling"]),
    ("course de neige", ["snow"]), ("Alpinklettern", ["alpine"]),
    ("M6 mixed route with dry tooling", ["mixed", "dry-tooling"]), ("Scottish winter route", ["winter"]), ("free solo", ["free-solo"]),
]


@pytest.mark.parametrize("words,kinds", KIND_SAMPLES, ids=[s[0] for s in KIND_SAMPLES])
def test_kinds_are_recognised_from_the_words_sites_use(words, kinds):
    assert C.kinds_of(words) == kinds


def test_one_pitch_or_several_is_a_form_never_a_kind():
    for words, form in (("Type de voie: grande voie", "multi-pitch"), ("Tipo di via: via lunga", "multi-pitch"),
                        ("Tipo de ruta: ruta de varios largos", "multi-pitch"), ("Mehrseillängen", "multi-pitch"),
                        ("couenne", "single-pitch"), ("single pitch", "single-pitch"), ("big wall", "big-wall")):
        assert C.forms_of(words) == [form] and C.kinds_of(words) == [], words
    assert C.kinds_of("single pitch sport") == ["sport"] and C.forms_of("single pitch sport") == ["single-pitch"]
    assert C.is_form("multi-pitch") and not C.is_form("trad")


def test_a_kind_is_never_decided_without_its_word():
    for words in ("6a+ 200 m", "TD 6b>6a A0", "P1", "12 quickdraws", "bolts every two metres", "E2 5b", "Vía Arad", "first aid kit",
                  "clean rock all the way", "the rock stays dry", "un bloc coincé", "the alpine hut", "in winter the approach is long",
                  "mixed feelings", "carry an ice axe", "the crag faces south", "", None):
        assert C.kinds_of(words) == [], words


def test_protection_style_is_derived_from_what_to_bring_and_what_is_in_place():
    """Michel's rule: if the guide says to bring nuts and cams it is trad, with or without
    some protection already there."""
    gear_only = C.protection_style("a set of nuts and cams to size 3")
    assert gear_only["value"] == "gear" and gear_only["rack_words"] == ["nuts", "cams"] and gear_only["fixed_words"] == []
    mixed = C.protection_style("juego de friends y fisureros, 12 cintas", "reuniones con parabolts y cadena")
    assert mixed["value"] == "mixed" and mixed["rack_words"] == ["friends", "fisureros"] and mixed["fixed_words"] == ["parabolts"]
    bolted = C.protection_style("12 quickdraws", "fully bolted, bolts every 3 m")
    assert bolted["value"] == "bolted" and bolted["rack_words"] == []
    assert C.protection_style("12 quickdraws, 60 m rope") is None                      # neither named: not stated, never "trad"
    assert C.protection_style("", "vía semiequipada")["value"] == "mixed"              # the page's own word for partly equipped
    assert C.kind_from_protection(gear_only)["kind"] == "trad"
    k = C.kind_from_protection(mixed)
    assert k["kind"] == "trad" and "friends" in k["note"] and "parabolts" in k["note"]  # trad, with some protection in place
    assert C.kind_from_protection(bolted) is None and C.kind_from_protection(None) is None
    assert C.kind_from_protection(C.protection_style("", "semiequipada")) is None       # no rack named: no kind derived


def test_rocks_in_five_languages():
    for words, rock in (("calcaire", "limestone"), ("Kalk", "limestone"), ("caliza", "limestone"), ("calcare", "limestone"),
                        ("granit", "granite"), ("Dolomia", "dolomite"), ("grès", "sandstone"), ("gneiss", "gneiss"),
                        ("pouding", "conglomerate"), ("Schiefer", "schist"), ("gritstone", "gritstone"), ("ardoise", "slate")):
        assert C.rocks_of(words) == [rock], words
    assert C.rocks_of("calcaire, gneiss") == ["limestone", "gneiss"] and C.rocks_of("good rock") == []
    assert C.rocks_of("trachyte") == ["trachyte"] == C.rocks_of("trachyte", proposed=False)     # accepted 2026-12-06


def test_a_databases_own_coded_value_gives_its_code():
    assert C.from_site("camptocamp", "climbing_outdoor_type", "multi") == ["multi-pitch"]
    assert C.from_site("camptocamp", "climbing_outdoor_type", "psicobloc") == ["deepwatersolo"]
    assert C.from_site("camptocamp", "activities", ["rock_climbing", "mountain_climbing"]) == ["alpine"]
    assert C.from_site("osm", "climbing:trad", "yes") == ["trad"] and C.from_site("osm", "climbing:trad", "no") == []
    assert C.from_site("ukc", "gradetype+gradesystem", "2+2") == ["trad"] and C.from_site("ukc", "gradetype+gradesystem", "12+17") == []
    assert C.from_site("nowhere", "x", "y") == []

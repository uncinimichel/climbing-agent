"""The catalogue of kinds of climbing and kinds of rock: recognises the words sites use,
in five languages, and never decides a kind that is not named."""
import pytest

from research import climbtypes as C

SAMPLES = [
    ("Type de voie: grande voie", ["multi_pitch"]),
    ("Tipo di via: via lunga", ["multi_pitch"]),
    ("Tipo de ruta: ruta de varios largos", ["multi_pitch"]),
    ("Mehrseillängen im Alpinklettern", ["alpine", "multi_pitch"]),
    ("vía deportiva equipada con parabolts", ["sport"]),
    ("Semiequipada, llevar friends", ["mixed_trad"]),
    ("terrain d'aventure", ["trad"]),
    ("Trad", ["trad"]), ("Sport", ["sport"]), ("mixed trad", ["mixed_trad"]),
    ("Escalada artificial A2", ["aid"]),
    ("Cascade de glace", ["ice"]), ("Eisklettern", ["ice"]), ("ice climbing", ["ice"]),
    ("M6 mixed route with dry tooling", ["mixed", "dry_tooling"]),
    ("Klettersteig K4", ["via_ferrata"]), ("via ferrata", ["via_ferrata"]),
    ("psicobloc", ["deep_water_solo"]), ("Deep water solo above the sea", ["deep_water_solo"]),
    ("escalade de bloc", ["boulder"]), ("Bouldering", ["boulder"]),
    ("top rope only", ["top_rope"]), ("moulinette", ["top_rope"]),
    ("A grade 3 scramble", ["scrambling"]),
    ("Scottish winter route", ["winter"]),
    ("big wall", ["big_wall"]),
    ("single pitch sport", ["sport", "single_pitch"]),
    ("couenne", ["single_pitch"]),
]


@pytest.mark.parametrize("words,kinds", SAMPLES, ids=[s[0] for s in SAMPLES])
def test_kinds_are_recognised_from_the_words_sites_use(words, kinds):
    assert C.kinds_of(words) == kinds


def test_a_kind_is_never_decided_without_its_word():
    for words in ("6a+ 200 m", "TD 6b>6a A0", "P1", "12 quickdraws", "bolts every two metres", "E2 5b", "Vía Arad", "first aid kit"):
        assert C.kinds_of(words) == [], words            # a grade, a rating or gear names no kind
    for words in ("clean rock all the way", "the rock stays dry", "un bloc coincé", "the alpine hut", "in winter the approach is long",
                  "mixed feelings", "carry an ice axe", "the crag faces south"):
        assert C.kinds_of(words) == [], words            # everyday words on a climbing page name no kind
    assert C.kinds_of("") == [] and C.kinds_of(None) == []


def test_rocks_in_five_languages():
    for words, rock in (("calcaire", "limestone"), ("Kalk", "limestone"), ("caliza", "limestone"), ("calcare", "limestone"),
                        ("granit", "granite"), ("Dolomia", "dolomite"), ("grès", "sandstone"), ("gneiss", "gneiss"),
                        ("pouding", "conglomerate"), ("Schiefer", "schist"), ("gritstone", "gritstone"), ("quartzite", "quartzite")):
        assert C.rocks_of(words) == [rock], words
    assert C.rocks_of("calcaire, gneiss") == ["limestone", "gneiss"] and C.rocks_of("good rock") == []


def test_a_databases_own_coded_value_gives_its_kind():
    assert C.from_site("camptocamp", "climbing_outdoor_type", "multi") == ["multi_pitch"]
    assert C.from_site("camptocamp", "climbing_outdoor_type", "psicobloc") == ["deep_water_solo"]
    assert C.from_site("camptocamp", "activities", ["rock_climbing", "mountain_climbing"]) == ["alpine"]
    assert C.from_site("osm", "climbing:trad", "yes") == ["trad"] and C.from_site("osm", "climbing:trad", "no") == []
    assert C.from_site("ukc", "gradetype+gradesystem", "2+2") == ["trad"] and C.from_site("ukc", "gradetype+gradesystem", "12+17") == []
    assert C.from_site("nowhere", "x", "y") == []


def test_every_kind_has_a_meaning_and_names():
    assert len(C.KINDS) >= 18 and all(m and names for m, names in C.KINDS.values())
    assert {"trad", "sport", "mixed_trad", "aid", "top_rope", "boulder", "deep_water_solo", "alpine", "ice", "mixed",
            "dry_tooling", "via_ferrata", "scrambling", "winter", "single_pitch", "multi_pitch", "big_wall", "free_solo"} <= set(C.KINDS)

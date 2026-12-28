"""Conditions and hazards: tags by keyword only, codes from the project's dictionary,
ambiguous words never guessed; the checker keeps only the page's own words."""
import json
from pathlib import Path

import pytest

from research import conditions as K
from research.stages import extract

DICTIONARY = json.loads((Path(__file__).resolve().parents[2] / "knowledge" / "data" / "taxonomy-values.json").read_text())["families"]


def codes(family):
    return {v["code"] if isinstance(v, dict) else v for v in DICTIONARY[family]}


def test_codes_are_the_dictionarys_own():
    assert set(K.SUN) == codes("sun_window")
    assert set(K.HAZARDS) | set(K.NOT_FROM_WORDS) == codes("hazard")       # none invented, none forgotten
    assert set(K.ASPECTS) == {"N", "NE", "E", "SE", "S", "SW", "W", "NW"}
    assert set(K.TAG_FAMILY) <= set(K.PARTS)


ASPECT = [
    ("Orientations: SE, S", None, ["SE", "S"]), ("Orientaciones: W", "es", ["W"]), ("Esposizione: Sud", "it", ["S"]),
    ("south-facing wall", "en", ["S"]), ("cara norte", "es", ["N"]), ("Nordwand", "de", ["N"]),
    ("versant sud-est", "fr", ["SE"]), ("parete nord-ovest", "it", ["NW"]), ("Südwestwand, Südwest", "de", ["SW"]),
    ("face est", "fr", ["E"]), ("cara este", "es", ["E"]), ("cara sur", "es", ["S"]), ("plein est", "fr", ["E"]),
    # never guessed
    ("la voie est belle", "fr", []), ("este largo es duro", "es", []), ("sur la dalle", "fr", []),
    ("E1 5b", "en", []), ("Orientation: SO", None, []),                      # O: west or east? not read without a language
    ("Orientation: SO", "fr", ["SW"]), ("Ausrichtung: SO", "de", ["SE"]), ("Exposition O", "fr", ["W"]),
    ("N 46.5123", "en", []),
]


@pytest.mark.parametrize("words,lang,want", ASPECT)
def test_aspects(words, lang, want):
    assert sorted(K.aspects_of(words, lang)) == sorted(want)


def test_sun_and_hazards_by_keyword():
    assert K.suns_of("sol de mañana") == ["morning"] and K.suns_of("à l'ombre l'après-midi") == ["shade"]
    assert K.suns_of("a sunny place") == []
    assert K.hazards_of("roca descompuesta en el L4") == ["loose"]
    assert K.hazards_of("Steinschlag im Einstieg") == ["rockfall"]
    assert sorted(K.hazards_of("polished and loose rock, tidal")) == ["loose", "polished", "tidal"]
    assert K.hazards_of("a serious route") == []
    assert K.tags("wind", "exposed to the north wind") == []                 # a question without a tag family
    assert K.tags("aspect", "Orientations: SE") == [{"value": "SE", "family": "aspect", "by": "keyword", "keyword": "SE"}]


TEXT = "Via Uno 6b+\nOrientaciones: W\nRoca descompuesta en el L4. Sol de tarde."


def test_the_checker_keeps_only_the_pages_own_words_and_tags_them():
    ck = extract.Checker(TEXT, "cap", [], {})
    c = {p: [] for p in K.PARTS}
    c["aspect"] = [{"value": "Orientaciones: W", "quote": "Orientaciones: W"}, {"value": "west", "quote": "Orientaciones: W"}]
    c["hazards"] = [{"value": "Roca descompuesta en el L4", "quote": "Roca descompuesta en el L4."},
                    {"value": "loose rock", "quote": "not on the page"}]
    c["sun"] = [{"value": "Sol de tarde", "quote": "Sol de tarde."}]
    out = ck.conditions(c, "Via Uno conditions", "es")
    assert [f["value"] for f in out["aspect"]] == ["Orientaciones: W"]       # "west" is a translation: refused
    assert out["aspect"][0]["tags"][0]["value"] == "W"
    assert [f["value"] for f in out["hazards"]] == ["Roca descompuesta en el L4"]
    assert out["hazards"][0]["tags"][0]["value"] == "loose"
    assert out["sun"][0]["tags"][0]["value"] == "afternoon" and out["wind"] == []
    assert ck.conditions({p: [] for p in K.PARTS}, "x") is None and ck.conditions(None, "x") is None


def test_scorer_and_gold_row():
    import importlib.util
    d = Path(__file__).resolve().parents[1] / "agents" / "conditions"
    mods = {}
    for n in ("scorer", "gold"):
        spec = importlib.util.spec_from_file_location(f"conditions_{n}", d / f"{n}.py")
        mods[n] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mods[n])
    assert mods["gold"].aspect_of("x\nOrientaciones: SE, S\ny") == (["SE", "S"], "Orientaciones: SE, S")
    assert mods["gold"].aspect_of("no row") is None and mods["gold"].aspect_of("Orientations: all") is None
    rec = lambda tags: {"name": {"value": "Via Uno"}, "conditions": {"aspect": [{"tags": [{"value": t, "family": "aspect"} for t in tags]}]}}
    exp = {"route": "Via Uno", "aspect": ["SE", "S"]}
    assert mods["scorer"].score(exp, {"records": [rec(["S", "SE"])]}) == {"hard_fail": False, "aspect_found": 1.0, "aspect_right": 1.0}
    assert mods["scorer"].score(exp, {"records": [rec(["S"])]})["aspect_right"] == 0.0
    assert mods["scorer"].score(exp, {"records": [rec(["S", "SE", "SW"])]})["aspect_right"] == 1.0   # the prose may add one
    assert mods["scorer"].score(exp, {"records": [{"name": {"value": "Via Uno"}, "conditions": None}]})["aspect_found"] == 0.0


def test_roster_routes_carry_the_kind_their_databases_state(tmp_path, monkeypatch):
    from research.core import store
    from research.stages import roster
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    store.write_json("r/a.json", {"source": "camptocamp", "climbing_type": {"value": "multi"}, "other_stated": []})
    store.write_json("r/b.json", {"source": "osm", "climbing_type": None,
                                  "other_stated": [{"key": "climbing:trad", "value": "yes"}, {"key": "climbing:rock", "value": "granite"}]})
    route = {"sources": [{"source": "camptocamp", "record": "r/a.json"}, {"source": "osm", "record": "r/b.json"}, {"source": "ukc"}]}
    assert roster.record_kinds(route) == (["trad"], ["multi-pitch"])
    assert roster.record_kinds({"sources": [{"source": "ukc"}]}) == ([], [])      # not stated is not a kind


def test_tide_and_hazard_statements_are_safety_facts_in_verify():
    from research.stages import audit, verify
    assert verify.is_safety("conditions.tide.1") and verify.is_safety("conditions.hazards.2")
    assert not verify.is_safety("conditions.aspect.1") and not verify.is_safety("conditions.season.1")
    path = verify.path_for_meaning("conditions.hazards.2", None, "")
    assert path == "conditions.hazards[1]" and verify.OWN_WORDS.match(path)      # must be the source's own words
    assert not verify.OWN_WORDS.match("conditions.aspect[0]")
    claim, skip = audit.meaning(path, {"value": "roca descompuesta"})
    assert not skip and "danger" in claim
    claim, skip = audit.meaning("conditions.tide[0]", {"value": "low tide only"})
    assert not skip and "tide" in claim


def test_a_warning_about_the_whole_route_is_tagged_from_a_fixed_list_of_phrases():
    for words in ("Strongly recommend not to climb this route.", "Itinéraire déconseillé depuis l'éboulement.",
                  "Via pericolosa, roccia marcia.", "Nicht zu empfehlen: lebensgefährlich.", "Vía no recomendable."):
        assert K.tags("warnings", words) and K.tags("warnings", words)[0]["family"] == "warning", words
    for words in ("A recommended classic.", "Loose on pitch 4.", "La voie est belle.", "Die Route ist empfehlenswert."):
        assert K.tags("warnings", words) == [], words


def _rec(description=None, pitch=None, warnings=None):
    f = lambda v: {"value": v, "as_written": v, "evidence": [{"capture": "cap", "quote": v}]}
    conditions = {p: [] for p in K.PARTS} | {"warnings": [{**f(w), "tags": []} for w in warnings]} if warnings else None
    return {"capture": "cap", "language": "en", "description": f(description) if description else None,
            "pitches": [{"number": 1, "description": f(pitch)}] if pitch else [], "conditions": conditions}


def test_code_finds_a_warning_sentence_in_any_text_of_the_record():
    """Accepted by Michel 2026-12-07: a warning must not be missed. Code only finds the
    sentence, word for word; it never judges it and never repeats one the agent returned."""
    got = extract.warning_sentences(_rec(description="A long ridge. Strongly recommend not to climb this route. Fine views."))
    assert [w["value"] for w in got] == ["Strongly recommend not to climb this route."]
    assert got[0]["evidence"] == [{"capture": "cap", "quote": "Strongly recommend not to climb this route."}]
    assert got[0]["tags"][0]["family"] == "warning"
    assert [w["value"] for w in extract.warning_sentences(_rec(pitch="Pitch 1 is best avoided after rain."))] == ["Pitch 1 is best avoided after rain."]
    assert extract.warning_sentences(_rec(description="A recommended classic on good rock.")) == []
    same = _rec(description="Strongly recommend not to climb this route.", warnings=["Strongly recommend not to climb this route."])
    assert extract.warning_sentences(same) == []                                   # the agent already returned it


def test_a_bare_spanish_orientation_field_is_read_and_a_sentence_is_not():
    from research import conditions as c
    assert c.aspects_of("Orientación: Sur") == ["S"] and c.aspects_of("Este · sol hasta mediodía") == ["E"]
    assert c.aspects_of("Nordeste") == ["NE"]
    assert c.aspects_of("este largo es duro") == [] and c.aspects_of("un relais sur un arbre") == []

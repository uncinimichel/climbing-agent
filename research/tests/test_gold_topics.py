"""Gold for the descent, approach and protection agents: sections from the site's own
structure, proposals for a person, confirmed labels, and the three scorers."""
import importlib.util
import json

import pytest

from research.agents import gold_topics as G
from research.core import agents, store

TEXT = ("Title: Voie Test\n\n# Voie Test\nCotation libre: 6a\n\n## Description\n\n### Approche 30 minutes\n\nDu parking du col, suivre le sentier.\n\n"
        "### Voie\n\nL1 | 5c | dalle, relais sur deux spits avec chaîne\n\n### Descente\n\nEn 3 rappels de 30 m dans la voie. Corde de 60 m nécessaire.\n\n"
        "## Matériel\n\n12 dégaines, jeu de friends.\n\n## Remarques\n\nVoie entièrement équipée.")


def test_sections_come_from_the_headings_of_the_page():
    s = G.heading_sections(TEXT)
    assert s["approach"] == "Du parking du col, suivre le sentier."
    assert s["descent"] == "En 3 rappels de 30 m dans la voie. Corde de 60 m nécessaire."
    assert s["gear"] == "12 dégaines, jeu de friends."
    assert G.head_topic("Abstieg 1h - 2h") == "descent" and G.head_topic("Zugang 30min") == "approach"
    assert G.head_topic("Voie") is None and G.head_topic("Aufstieg") is None        # the ascent is not the approach


def test_stated_is_true_false_or_not_judged():
    assert G.stated("descent", "x", "") is True
    assert G.stated("descent", None, "Belle voie en dalle.") is False
    assert G.stated("descent", None, "On redescend en rappel.") is None             # mentioned, but no section: not judged


def test_proposals_are_only_a_starting_point():
    p = G.propose_descent("En 3 rappels de 30 m dans la voie. Corde de 60 m nécessaire.")
    assert p["abseil_count"] == 3 and p["rope_length_m"] == 60 and p["abseils"] == {"1": 30}
    assert G.propose_descent("La descente se fait à pied.") == {"abseil_count": None, "rope_length_m": None, "abseils": {}}
    prot = G.propose_protection(TEXT)
    assert any("relais sur deux spits" in s for s in prot["belays"]) and any("équipée" in s for s in prot["style"])


def test_marked_parts_of_the_owners_text_are_kept_only_when_the_page_shows_them():
    html = "<strong>Approach</strong>: Park at the tin mine and follow the path to the sea for ten minutes.<strong>Descent</strong>: Walk off the top along the path back to the parking."
    page = "Approach: Park at the tin mine and follow the path to the sea for ten minutes. Descent: Walk off the top along the path back to the parking."
    s = G.marked_sections(html, page)
    assert s["approach"].startswith("Park at the tin mine") and s["descent"].startswith("Walk off the top")
    assert G.marked_sections(html, "another page entirely") == {}


def test_only_a_confirmed_label_puts_numbers_in_the_gold():
    f = {"route": "Voie Test", "sections": G.heading_sections(TEXT) | {}, "approach_time": None, "proposed": {}}
    e = G.expected("descent", f, TEXT, None)
    assert e["stated"] is True and not e["validated"] and e["abseil_count"] is None        # the proposal is NOT gold
    lab = {"descent": {"confirmed": True, "stated": True, "abseil_count": 3, "rope_length_m": 60, "abseils": {"1": 30, "2": 30, "3": 30}}}
    e = G.expected("descent", f, TEXT, lab)
    assert e["validated"] and e["abseil_count"] == 3 and e["abseils"]["3"] == 30
    p = G.expected("protection", f, TEXT, {"protection": {"confirmed": True, "belays": ["relais sur deux spits avec chaîne"]}})
    assert p["gear_section"] == "12 dégaines, jeu de friends." and p["statements"]["belays"] == ["relais sur deux spits avec chaîne"]
    assert G.expected("protection", f, TEXT, None)["statements"] is None


def test_sheet_saves_clean_labels(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    G.save({"id": "c2c-1-fr", "descent": {"stated": True, "abseil_count": "3", "rope_length_m": "", "abseils": {"1": "30", "2": "x"}, "confirmed": True},
            "approach": {"stated": "maybe", "confirmed": True}, "protection": {"belays": [" relais sur spits ", ""], "confirmed": False}, "note": "ok"})
    lab = store.read_json(G.LABELS)["c2c-1-fr"]
    assert lab["descent"] == {"stated": True, "abseil_count": 3, "rope_length_m": None, "abseils": {"1": 30}, "points": [], "confirmed": True}
    assert lab["approach"] == {"stated": None, "points": [], "confirmed": True} and lab["protection"]["belays"] == ["relais sur spits"]
    G.save({"id": "c2c-2-fr", "approach": {"points": ["46.6189, 12.3027", "north of the hut"], "confirmed": True}})
    assert store.read_json(G.LABELS)["c2c-2-fr"]["approach"]["points"] == ["46.6189, 12.3027"]
    with pytest.raises(ValueError):
        G.save({"descent": {}})


def scorer(topic):
    a = agents.load(topic)
    spec = importlib.util.spec_from_file_location(f"{topic}_scorer_t", a["dir"] / "scorer.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.score


def fld(value, quote):
    return {"value": value, "as_written": str(value), "evidence": [{"capture": "c", "quote": quote}]}


def rec(**kw):
    return {"records": [{"name": {"value": "Voie Test"}, **kw}]}


SEC = "En 3 rappels de 30 m dans la voie. Corde de 60 m nécessaire."
DESC = {"methods": [{**fld("En 3 rappels", "En 3 rappels de 30 m"), "tag": None}], "stations": [], "text": fld(SEC, SEC), "steps": [],
        "abseil_count": fld(3, "En 3 rappels de 30 m"), "abseils": [], "rope_length": fld({"value": 60, "unit": "m"}, "Corde de 60 m"),
        "pictures": [], "map_features": []}


def test_descent_scorer_section_and_validated_numbers():
    s = scorer("descent")
    gold = {"route": "Voie Test", "stated": True, "section": SEC, "validated": False}
    m = s(gold, rec(descent=DESC))
    assert m["found"] == 1.0 and m["in_section"] == 1.0 and not m["hard_fail"] and "numbers" not in m
    assert s(gold, rec(descent=None))["found"] == 0.0
    outside = json.loads(json.dumps(DESC))
    outside["text"] = fld("Du parking du col", "Du parking du col, suivre le sentier.")           # quoted from the approach
    assert s(gold, rec(descent=outside))["in_section"] < 1.0
    assert s({"route": "Voie Test", "stated": False, "section": None, "validated": False}, rec(descent=DESC))["nothing_when_none"] == 0.0
    assert "nothing_when_none" not in s({"route": "Voie Test", "stated": None, "section": None, "validated": False}, rec(descent=DESC))
    ok = dict(gold, validated=True, abseil_count=3, rope_length_m=60, abseils={})
    m = s(ok, rec(descent=DESC))
    assert m["numbers"] == 1.0 and m["no_invented"] == 1.0 and not m["hard_fail"]
    wrong = dict(ok, rope_length_m=50)                                                            # the page says 50, the agent 60
    m = s(wrong, rec(descent=DESC))
    assert m["numbers"] == 0.5 and m["hard_fail"]
    none = dict(gold, validated=True, abseil_count=None, rope_length_m=None, abseils={})
    m = s(none, rec(descent=DESC))
    assert m["no_invented"] == 0.0 and m["hard_fail"]                                             # numbers the person says are not stated


def test_approach_and_protection_scorers():
    a = scorer("approach")
    app = {"text": fld("Du parking du col, suivre le sentier.", "Du parking du col, suivre le sentier."), "time": fld("30 minutes", "Approche 30 minutes"),
           "steps": [], "pictures": [], "map_features": []}
    gold = {"route": "Voie Test", "stated": True, "section": "Du parking du col, suivre le sentier.", "time": "30min", "validated": False}
    m = a(gold, rec(approach=app))
    assert m["found"] == 1.0 and m["in_section"] == 0.5 and m["time"] == 1.0     # the time quote sits in the heading, outside the section
    assert a(dict(gold, time="45min"), rec(approach=app))["time"] == 0.0
    p = scorer("protection")
    prot = {"style": [], "fixed_gear": [], "belays": [{**fld("relais sur deux spits avec chaîne", "relais sur deux spits avec chaîne"), "tags": []}]}
    g = {"route": "Voie Test", "gear_stated": True, "gear_section": "12 dégaines, jeu de friends.", "validated": True,
         "statements": {"style": ["Voie entièrement équipée."], "fixed_gear": [], "belays": ["relais sur deux spits avec chaîne"]}}
    m = p(g, rec(gear=fld("12 dégaines, jeu de friends.", "12 dégaines, jeu de friends."), protection=prot))
    assert m["gear_found"] == 1.0 and m["gear_in_section"] == 1.0 and m["statements"] == 0.5 and not m["hard_fail"]
    empty = dict(g, statements={"style": [], "fixed_gear": [], "belays": []})
    m = p(empty, rec(gear=None, protection=prot))
    assert m["no_invented"] == 0.0 and m["hard_fail"] and m["gear_found"] == 0.0                  # a belay the page does not describe
    assert "statements" not in p(dict(g, validated=False, statements=None), rec(protection=prot))


def test_only_a_person_can_say_a_page_has_no_approach():
    f = {"route": "Voie", "sections": {"approach": None, "descent": None, "gear": None}, "approach_time": None, "proposed": {}}
    text = "From the hut cross the glacier to the foot of the gully."            # an approach, with none of the usual words
    assert G.expected("approach", f, text, None)["stated"] is None               # not judged
    assert G.expected("approach", f, text, {"approach": {"confirmed": True, "stated": False}})["stated"] is False
    assert G.expected("descent", f, "Belle voie en dalle.", None)["stated"] is False


def test_coordinates_belong_to_approach_and_descent_and_an_invented_one_is_a_hard_fail():
    text = "Park at the tin mine. [map](https://x.example/map/?loc=50.175784,-5.620379) Descent: walk off."
    assert G.numbers_in_text(text) == [-5.620379, 50.175784] and G.numbers_in_text("pitch 4 is 45.5 m") == []
    assert G.point_of("50.175784, -5.620379") == [50.175784, -5.620379] and G.point_of("north of the hut") is None
    feature = lambda lat, lng: {"map_features": [{"kind": "parking", "label": "p", "geometry": {"type": "Point", "coordinates": [lng, lat]},  # noqa: E731
                                                  "evidence": [{"capture": "c", "quote": "loc=50.175784,-5.620379"}]}]}
    a = scorer("approach")
    gold = {"route": "Voie Test", "stated": None, "section": None, "time": None, "validated": False,
            "numbers_in_text": G.numbers_in_text(text), "points": [[50.175784, -5.620379]]}
    m = a(gold, rec(approach=feature(50.175784, -5.620379)))
    assert m["coordinates_backed"] == 1.0 and m["coordinates_found"] == 1.0 and not m["hard_fail"]
    m = a(gold, rec(approach=feature(50.2, -5.6)))
    assert m["coordinates_backed"] == 0.0 and m["coordinates_found"] == 0.0 and m["hard_fail"]        # not a number the page shows
    assert a(gold, rec(approach=None))["coordinates_found"] == 0.0
    d = scorer("descent")
    desc = dict(DESC, map_features=[feature(46.0, 12.0)["map_features"][0]])
    m = d({"route": "Voie Test", "stated": True, "section": SEC, "validated": False, "numbers_in_text": []}, rec(descent=desc))
    assert m["coordinates_backed"] == 0.0 and m["hard_fail"]
    f = {"route": "Voie", "sections": {"approach": None, "descent": None, "gear": None}, "approach_time": None, "proposed": {},
         "site_point": [50.175784, -5.620379], "numbers_in_text": G.numbers_in_text(text)}
    assert G.expected("approach", f, text, None)["points"] == [[50.175784, -5.620379]]                 # the site's own point
    assert G.expected("approach", f, text, {"approach": {"confirmed": True, "points": []}})["points"] == []   # a person: none stated
    assert G.expected("descent", f, text, None)["points"] is None

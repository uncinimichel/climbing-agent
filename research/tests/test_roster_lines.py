"""Roster: wiki lines, same-name variants, build warnings. Pure helpers on made-up data, no network."""
import pytest

from research.stages import roster

REAL = [
    ("239. Girona  47m VS (4c, 4c)", "Girona", 47, "VS (4c, 4c)", 2),
    ("108.1 Njold's Saga Direct      45m      E3 6a", "Njold's Saga Direct", 45, "E3 6a", None),
    ("100a The Dark Side   55m  E8 (6c)", "The Dark Side", 55, "E8 (6c)", None),
    ("1. Backwoods Jellyroll  18m VS (4c)", "Backwoods Jellyroll", 18, "VS (4c)", None),
    ("106. Leaning to Fly  55m E5 (6a, 5c)", "Leaning to Fly", 55, "E5 (6a, 5c)", 2),
    ("166. Walk on the Wild Side  75m E1 (5a, 5b, 5a)", "Walk on the Wild Side", 75, "E1 (5a, 5b, 5a)", 3),
    ("158. Samhna  100m HS", "Samhna", 100, "HS", None),
    ("204b Tír na nÓg  35m. E6 6a", "Tír na nÓg", 35, "E6 6a", None),
    ("27. Plan 9 from Outer Space  14m HVS (5b)", "Plan 9 from Outer Space", 14, "HVS (5b)", None),
    ("279a Marconi Arête  36m         E4/5 (6a)", "Marconi Arête", 36, "E4/5 (6a)", None),
    ("210. The Hustler  58m E3 (5c, 5c/6a)", "The Hustler", 58, "E3 (5c, 5c/6a)", 2),
    ("248b Cruthin  15m S", "Cruthin", 15, "S", None),
]


@pytest.mark.parametrize("line,name,length,grade,pitches", REAL)
def test_wiki_line_parsed(line, name, length, grade, pitches):
    assert roster.parse_wiki_line(line) == {"name": name, "length_m": length, "grade": grade, "pitches": pitches}


@pytest.mark.parametrize("name", ["Diedro UBSA", "Línea Mágica", "Vía Pany", "Costa Blanca", "Los Lunes al Sol",
                                  "Top Pitch Variation  30m E5 (6a)", "Direct Start  36m E5 (6b)",
                                  "Note:", "9 Lives 20m VS", "Route 66m of fun", ""])
def test_other_names_stay_unchanged(name):
    assert roster.parse_wiki_line(name) is None


@pytest.mark.parametrize("name", ["Note:", "Note: closed in spring", "Variation", "Variation finish",
                                  "Direct finish", "Direct Finish", "(a) E2 (5b/c)", "(b) E2/3 (5c)"])
def test_not_route_lines(name):
    assert roster.is_not_route_line(name)


@pytest.mark.parametrize("name", ["Girona", "239. Girona  47m VS (4c, 4c)", "Direct Finish   HVS (5a)", "Variation 3rd pitch E1 (5b)"])
def test_routes_are_not_dropped(name):
    assert not roster.is_not_route_line(name)


def _crag():
    return {"id": "x", "name": "X", "other_names": [], "lat": 1.0, "lon": 1.0, "distance_km": None,
            "sources": [], "routes": []}


def _ref(source, sid):
    return {"source": source, "source_id": sid}


def _roster():
    return roster._Roster({"place": {"lat": 1.0, "lon": 1.0}})


def test_route_id_from_clean_name_and_fields_fill_only_when_empty():
    r = _roster()
    c = r.crag("Fairhead", 1.0, 1.0, _ref("irishwiki", "c"))
    p = roster.parse_wiki_line("239. Girona  47m VS (4c, 4c)")
    g = {"value": p["grade"], "system": None, "original": p["grade"]}
    e = r.route(c, p["name"], _ref("irishwiki", "1"), g, p["pitches"], p["length_m"])
    assert e["id"] == "fairhead/girona" and e["name"] == "Girona"
    assert (e["grade"]["value"], e["pitches"], e["length_m"]) == ("VS (4c, 4c)", 2, 47)
    e2 = r.route(c, "Girona", _ref("legacy", "9"), {"value": "VS 4c", "system": "uk"}, 1, 60)
    assert e2 is e and e["grade"]["value"] == "VS (4c, 4c)" and e["pitches"] == 2 and e["length_m"] == 47


def test_case_and_accent_variants_are_not_other_names():
    r = _roster()
    c = r.crag("Ifach", 1.0, 1.0, _ref("a", "1"))
    e = r.route(c, "Línea Mágica", _ref("a", "1"), None, None, None)
    r.route(c, "linea magica", _ref("b", "2"), None, None, None)
    r.route(c, "Diedro UBSA", _ref("a", "3"), None, None, None)
    d = r.route(c, "Diedro UBSA", _ref("b", "4"), None, None, None)
    roster._add_other(d, "Diedre UBSA")
    roster._add_other(d, "diedre ubsa")
    roster._add_other(e, "LINEA MAGICA")
    assert e["other_names"] == [] and d["other_names"] == ["Diedre UBSA"]


def test_warnings_failed_source_empty_search_no_position():
    brief = {"place": {"country_code": "es"}, "route_filter": {"min_pitches": 2}}
    w = roster.build_warnings({"osm": {"status": "failed"}, "camptocamp": {"status": "done"}}, brief, 5, ["A", "B"],
                              0, ["osm"], {"osm"})
    assert "osm did not answer: its crags and routes are missing from this list" in w
    assert "no route in the list has 2 pitches or more: nothing will be searched" in w
    assert "2 crags have no position, so the radius was not applied to them" in w
    assert len(w) == 3
    assert roster.build_warnings({"osm": {"status": "done"}}, brief, 0, [], 0, ["osm"], {"osm"}) == []
    assert roster.build_warnings({}, brief, 3, ["A"], 1, [], set()) == \
        ["1 crag has no position, so the radius was not applied to it"]


def test_irish_wiki_hint_only_where_it_covers():
    """The Irish climbing wiki covers Ireland and Northern Ireland, not England, Scotland or
    Wales (2026-12-14: it was a standard database of a Peak District research)."""
    known = {"osm", "irishwiki"}
    (w,) = roster.source_warnings("ie", ["osm"], known)
    assert "Irish climbing wiki" in w and "sources=" not in w and "tick" in w
    (w,) = roster.source_warnings("gb", ["osm"], known, region="Northern Ireland")
    assert "Irish climbing wiki" in w
    assert roster.source_warnings("gb", ["osm"], known, region="England") == []
    assert roster.source_warnings("gb", ["osm"], known) == []
    assert roster.source_warnings("es", ["osm"], known) == []
    assert roster.source_warnings("ie", ["osm", "irishwiki"], known) == []

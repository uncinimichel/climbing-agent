"""Names: other names and missing routes are proposals; only names written on the page cited
survive; a person decides; an accepted name reaches the route list and the searches."""
import pytest

from research.core.actions import PermissionDenied
from research.stages import names

AGENT = {"kind": "agent", "name": "claude"}
HUMAN = {"kind": "human", "name": "michel"}

CRAGS = [{"id": "prima-torre", "name": "Prima Torre del Sella", "routes": [
    {"id": "prima-torre/voie-delenda", "name": "Face SSW - Voie Delenda Carthago (Bruno Bertoldi)", "other_names": []},
    {"id": "prima-torre/via-steger", "name": "Spigolo Steger", "other_names": ["Steger"]}]},
    {"id": "piz-ciavazes", "name": "Piz Ciavazes", "routes": [
        {"id": "piz-ciavazes/via-micheluzzi", "name": "Via Micheluzzi", "other_names": []}]}]
PAGES = [
    {"url": "https://a.example/delenda", "title": "Delenda Carthago, Prima Torre del Sella", "snippet": "6b, 180 m"},
    {"url": "https://b.example/dc", "title": "Sellatürme: Delenda Carthago", "snippet": ""},
    {"url": "https://c.example/x", "title": "First Sella Tower", "snippet": "a fine day out"},
    {"url": "https://d.example/steger", "title": "Steger", "snippet": "Prima Torre"},
    {"url": "https://e.example/buhl", "title": "Diedro Buhl al Piz Ciavazes", "snippet": ""},
    {"url": "https://f.example/mich", "title": "Kleine Micheluzzi", "snippet": "Piz Ciavazes"},
]
SAID = {
    "https://a.example/delenda": {"route": "Face SSW - Voie Delenda Carthago (Bruno Bertoldi)", "crag": "Prima Torre del Sella", "name": "Delenda Carthago"},
    "https://b.example/dc": {"route": "Face SSW - Voie Delenda Carthago (Bruno Bertoldi)", "crag": "Prima Torre del Sella", "name": "Delenda Carthago"},
    # a name the page does not write: dropped
    "https://c.example/x": {"route": "Spigolo Steger", "crag": "Prima Torre del Sella", "name": "Steger Kante"},
    # a name the route already has: nothing to propose
    "https://d.example/steger": {"route": "Spigolo Steger", "crag": "Prima Torre del Sella", "name": "Steger"},
    "https://e.example/buhl": {"route": None, "crag": "Piz Ciavazes", "name": "Diedro Buhl"},
    "https://f.example/mich": {"route": None, "crag": "Piz Ciavazes", "name": "Kleine Micheluzzi"},
}


def test_only_names_written_on_the_cited_page_become_proposals():
    props = names.proposals_from(CRAGS, PAGES, SAID)
    got = {(p["kind"], p["name"]) for p in props}
    assert got == {("other_name", "Delenda Carthago"), ("new_route", "Diedro Buhl"), ("new_route", "Kleine Micheluzzi")}
    dc = next(p for p in props if p["name"] == "Delenda Carthago")
    assert dc["route_id"] == "prima-torre/voie-delenda" and dc["sites"] == ["a.example", "b.example"] and len(dc["evidence"]) == 2


def test_a_proposed_name_that_also_names_another_route_says_so():
    said = {**SAID, "https://f.example/mich": {"route": None, "crag": "Piz Ciavazes", "name": "Steger"}}
    pages = [*PAGES[:-1], {"url": "https://f.example/mich", "title": "Steger, Piz Ciavazes", "snippet": ""}]
    p = next(x for x in names.proposals_from(CRAGS, pages, said) if x["name"] == "Steger")
    assert p["kind"] == "new_route" and p["also_names"] == ["Prima Torre del Sella: Spigolo Steger"]


def test_fold_and_written_on():
    assert names.fold("Diedros Mágicos — Vía") == "diedros magicos via"
    assert names.written_on("Gelbe Kante", {"title": "Kleine Zinne: Gelbe-Kante (VI)", "snippet": ""})
    assert not names.written_on("Kante", {"title": "Bekannte Touren", "snippet": ""})


def test_accepted_names_are_added_and_only_a_person_decides(monkeypatch):
    crags = [{"id": "c", "name": "C", "routes": [{"id": "c/r", "name": "R", "other_names": []}]}]
    assert names.add_to(crags, {"c/r": ["Other", "R"]}) is True
    assert crags[0]["routes"][0]["other_names"] == ["Other"]
    assert names.add_to(crags, {"c/r": ["Other"]}) is False
    with pytest.raises(PermissionDenied):
        names.decide(AGENT, "italy/veneto/tre-cime-di-lavaredo-2e80", "N-x", "accept")


def test_the_same_name_written_with_and_without_the_word_for_route_is_one_proposal():
    pages = [{"url": "https://a.example/1", "title": "Via Tissi", "snippet": ""}, {"url": "https://b.example/2", "title": "Tissi, Prima Torre", "snippet": ""},
             {"url": "https://c.example/3", "title": "via messner", "snippet": ""}]
    crags = [{"id": "t", "name": "Prima Torre", "routes": [{"id": "t/a", "name": "Face SSW - Voie Tissi", "other_names": []},
                                                              {"id": "t/b", "name": "Voie Messner", "other_names": []}]}]
    said = {"https://a.example/1": {"route": "Face SSW - Voie Tissi", "crag": "Prima Torre", "name": "Via Tissi"},
            "https://b.example/2": {"route": "Face SSW - Voie Tissi", "crag": "Prima Torre", "name": "Tissi"},
            "https://c.example/3": {"route": "Voie Messner", "crag": "Prima Torre", "name": "via messner"}}
    props = names.proposals_from(crags, pages, said)
    assert [(p["name"], p["written_as"], len(p["sites"])) for p in props] == [("Via Tissi", ["Via Tissi", "Tissi"], 2)]


def test_an_accepted_missing_route_is_added_with_its_name_only_and_a_later_reject_removes_it():
    crags = [{"id": "c", "name": "C", "routes": []}]
    dec = {"N-1": {"decision": "accept", "kind": "new_route", "crag_id": "c", "route_id": None, "name": "Diedro Buhl", "evidence": ["https://e.example/buhl"]}}
    assert names.add_routes(crags, dec, {"min_pitches": 2}) is True
    r = crags[0]["routes"][0]
    assert (r["id"], r["name"], r["grade"], r["pitches"], r["ticked"], r["search"]) == ("c/diedro-buhl", "Diedro Buhl", None, None, True, True)
    assert r["sources"] == [{"source": "named_on_pages", "source_id": "N-1", "url": "https://e.example/buhl"}]
    assert names.add_routes(crags, dec, {}) is False
    dec["N-1"]["decision"] = "reject"
    assert names.add_routes(crags, dec, {}) is True and crags[0]["routes"] == []


def test_closeness_real_examples():
    c = names.closeness
    assert c("Vía Valencianos", "Via Valenciana") == "ending"
    assert c("El Navegante", "El Navigante") == "spelling"
    assert c("Orange Blossom", "101. Orange Blossom Special 65m E1") == "this_is_part_of_listed"
    assert c("Orange Blossom Special", "Orange Blossom") == "listed_is_part_of_this"
    assert c("Hell's Kitchen", "Hell's Kitchen Arete") == "this_is_part_of_listed"
    assert c("Via Tissi", "Tissi") == "same_words"
    assert c("Zulu", "Kraken") is None and c("Girona", "Garrotte") is None
    assert c("Same", "Sam") is None   # short names are not guessed at


def test_close_to_flags_never_merges():
    crag = {"id": "x", "name": "X", "routes": [{"id": "x/a", "name": "Via Valenciana", "other_names": []},
                                               {"id": "x/b", "name": "101. Orange Blossom Special 65m E1", "other_names": []},
                                               {"id": "x/c", "name": "Hell's Kitchen Arete", "other_names": []}]}
    assert names.close_to("Vía Valencianos", crag) == [{"route_id": "x/a", "name": "Via Valenciana", "how": "ending"}]
    assert [d["route_id"] for d in names.close_to("Orange Blossom", crag)] == ["x/b"]
    assert names.close_to("Hell's Kitchen", crag)[0]["how"] == "this_is_part_of_listed"
    assert names.close_to("Via Valenciana", crag, own_id="x/a") == []


def test_a_misspelt_listed_route_gets_the_page_spelling_as_other_name_and_close_to_is_empty():
    crags = [{"id": "p", "name": "Peñón de Ifach", "routes": [{"id": "p/nav", "name": "El Navigante", "other_names": []}]}]
    pages = [{"url": "https://a.example/n", "title": "El navegante, Peñón de Ifach - Blogger", "snippet": ""}]
    said = {"https://a.example/n": {"route": "El Navigante", "crag": "Peñón de Ifach", "name": "El Navegante"}}
    p, = names.proposals_from(crags, pages, said)
    assert (p["kind"], p["route_id"], p["name"], p["close_to"]) == ("other_name", "p/nav", "El Navegante", [])
    assert p["evidence"][0]["match"] == "El navegante, Peñón de Ifach - Blogger"


def test_a_missing_route_close_to_a_listed_one_carries_the_warning_and_the_same_id():
    crags = [{"id": "p", "name": "Peñón de Ifach", "routes": [{"id": "p/v", "name": "Via Valenciana", "other_names": []}]}]
    pages = [{"url": "https://a.example/v", "title": "Vía Valencianos, Peñón de Ifach", "snippet": ""}]
    said = {"https://a.example/v": {"route": None, "crag": "Peñón de Ifach", "name": "Vía Valencianos"}}
    p, = names.proposals_from(crags, pages, said)
    assert p["kind"] == "new_route" and p["close_to"][0]["route_id"] == "p/v"
    assert p["id"] == names._pid("new_route", None, "p", "Vía Valencianos")   # the id is not built from the new fields


def test_a_missing_route_is_dropped_when_the_page_does_not_show_the_place():
    crags = [{"id": "fairhead", "name": "Fairhead", "routes": [{"id": "fairhead/ob", "name": "Orange Blossom Special", "other_names": []}]}]
    pages = [{"url": "https://colmcille-climbers.com/culdaff", "title": "Culdaff - Dunmore Head, HS 4b, 15m", "snippet": "Orange Blossom, Donegal"},
             {"url": "https://t.example/spindle", "title": "Spindle 8A, Fair Head Boulders", "snippet": "boulder problem"}]
    said = {pages[0]["url"]: {"route": None, "crag": "Fairhead", "name": "Orange Blossom"},
            pages[1]["url"]: {"route": None, "crag": "Fairhead", "name": "Spindle", "kind_on_page": "boulder problem"}}
    dropped = []
    props = names.proposals_from(crags, pages, said, ["Fair Head", "Fair Head, Northern Ireland"], dropped)
    assert [(p["name"], p["kind_on_page"]) for p in props] == [("Spindle", "boulder problem")]   # "Fair Head" matches the crag "Fairhead" spelling
    assert [d["name"] for d in dropped] == ["Orange Blossom"] and dropped[0]["pages"][0]["url"].startswith("https://colmcille")


def test_match_text_is_about_eighty_characters_around_the_name():
    t = "x" * 100 + " Big Daddy " + "y" * 100
    m = names.match_text("Big Daddy", {"title": "", "snippet": t})
    assert "Big Daddy" in m and 80 <= len(m.strip("…")) <= 90 and m.startswith("…") and m.endswith("…")
    assert names.match_text("Big Daddy", {"title": "Farrangandoo", "snippet": "A comprehensive guidebook"}) == ""


def test_place_words_in_another_order_still_show_the_crag():
    assert names.at_this_place({"title": "Gorropu (Gole di), Costas Mammaluccas", "snippet": "", "url": "https://x.it/a"}, ["Gole di Gorropu"])
    assert not names.at_this_place({"title": "Culdaff - Dunmore Head", "snippet": "", "url": "https://c.com/x"}, ["Fairhead", "Fair Head"])


def test_a_page_that_writes_the_crag_slightly_differently_is_still_at_this_place():
    page = {"title": "Hotel Supramonte", "snippet": "Region: Sardinien, Gola di Gorropu", "url": "https://x.example/hotel"}
    assert names.at_this_place(page, ["Gole di Gorropu"])
    assert not names.at_this_place({"title": "Orange Blossom", "snippet": "Culdaff - Dunmore Head, HS 4b", "url": "https://c.example/a"}, ["Fairhead", "Fair Head"])

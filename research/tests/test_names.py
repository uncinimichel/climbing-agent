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

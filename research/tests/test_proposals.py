"""Proposed changes to the route record and corrections made on a live research: listed
with their context, settled by a person only, and a typed right value on a test answer."""
import json

import pytest

from research import evaldisputes as D
from research import proposals as P
from research import training
from research.core import actions, evalkit, store
from research.core.actions import ActionError, PermissionDenied
from research.tests.conftest import AGENT, HUMAN
from research.tests.test_evaldisputes import runs  # noqa: F401  (the fixture)


def test_each_proposed_change_says_what_the_page_shows_and_what_would_be_built():
    L = actions.dispatch("changes.list", AGENT)
    assert [c["id"] for c in L["changes"]] == [c["id"] for c in P.CHANGES] == L["waiting"]
    assert L["waiting"][:4] == ["project", "approximate", "descent-options", "terrain"]
    for c in L["changes"]:
        assert all(c[k] for k in ("title", "asked", "page", "today", "then", "touches")) and c["decision"] is None
    assert {c["id"] for c in L["changes"] if c["safety"]} >= {"project", "approximate", "descent-options", "abseil-purpose", "ropes-needed", "route-warning"}


def test_only_a_person_decides_a_change_and_saying_no_needs_a_reason():
    with pytest.raises(PermissionDenied):
        actions.dispatch("changes.decide", AGENT, id="project", decision="accept")
    for d in ("reject", "more_context"):
        with pytest.raises(ActionError, match="why"):
            actions.dispatch("changes.decide", HUMAN, id="project", decision=d)
    with pytest.raises(ActionError, match="no proposed change"):
        actions.dispatch("changes.decide", HUMAN, id="nope", decision="accept")
    r = actions.dispatch("changes.decide", HUMAN, id="project", decision="accept")
    assert r["waiting"] == [c["id"] for c in P.CHANGES if c["id"] != "project"]
    assert P.changes()["accepted"] == ["project"]
    c = training.counts()["changes"]
    assert (c["waiting"], c["done"], c["all"]) == (len(P.CHANGES) - 1, 1, len(P.CHANGES))


def _draft(rid="it/x/place-0000"):
    base = f"research/{rid}/draft/crag-a/via-uno"
    ev = {"evidence": [{"capture": "c1", "quote": "circa 7 tiri"}]}
    store.write_json(f"{base}.json", {"research_id": rid, "crag": "Crag A", "route": "Via Uno", "pitches": [],
                                      "fields": {"pitch_count": {"candidates": [
                                          {"record": f"research/{rid}/extract/camptocamp/1.json", "value": 7, "original": {"value": 7, **ev}}]}}})
    typed = {"value": 8, "candidate": None, "record": None, "original": None, "evidence": [], "entered_by_curator": True}
    picked = {"value": 7, "candidate": 0, "record": "r", "original": None, "evidence": []}
    store.write_json(f"{base}.decisions.json", {"research_id": rid, "draft": f"{base}.json", "version": 2, "features": {}, "history": [],
                                                "fields": {"pitch_count": {"field": "pitch_count", "pitch": None, "choice": "type", "values": [typed],
                                                                           "note": "the topo shows 8", "actor": HUMAN, "at": "2026-12-06T10:00:00Z"},
                                                           "length": {"field": "length", "pitch": None, "choice": "pick", "values": [picked],
                                                                      "actor": HUMAN, "at": "2026-12-06T10:01:00Z"}}})
    return f"{base}.decisions.json|pitch_count"


def test_a_value_typed_over_the_sources_is_offered_as_a_lesson_and_only_a_person_confirms_it():
    key = _draft()
    L = actions.dispatch("corrections.list", AGENT)
    assert [c["key"] for c in L["corrections"]] == [key] == L["waiting"]            # the picked candidate is not a correction
    c = L["corrections"][0]
    assert (c["route"], c["field"], c["yours"], c["note"]) == ("Via Uno", "pitch_count", [8], "the topo shows 8")
    assert c["candidates"] == [{"value": 7, "source": "camptocamp", "record": "research/it/x/place-0000/extract/camptocamp/1.json", "quote": "circa 7 tiri"}]
    with pytest.raises(PermissionDenied):
        actions.dispatch("corrections.decide", AGENT, key=key, use="tuning")
    with pytest.raises(ActionError, match="no such correction"):
        actions.dispatch("corrections.decide", HUMAN, key=key + "x", use="tuning")
    assert P.tuning_cases() == []
    actions.dispatch("corrections.decide", HUMAN, key=key, use="tuning", note="count the topo's belays")
    case = P.tuning_cases()[0]
    assert case["yours"] == [8] and case["candidates"][0]["value"] == 7 and case["by"] == "tester"
    assert P.corrections()["waiting"] == [] and training.counts()["corrections"]["done"] == 1
    actions.dispatch("corrections.decide", HUMAN, key=key, use="not_a_lesson")
    assert P.tuning_cases() == []                                                   # changed your mind: no longer a lesson
    assert not any(k.startswith("_gold/") and "items" in k for k in store.list_keys("_gold"))   # never written into any gold


def test_neither_is_right_the_gold_takes_the_value_a_person_types(runs):  # noqa: F811
    """Michel, 2026-12-06: "V+/6a not just V+". The gold takes the typed value and the
    agent's own answer is then a wrong value, not an invented one."""
    with pytest.raises(ActionError, match="type the value"):
        actions.dispatch("disputes.decide", HUMAN, key=runs["pitch"], verdict="corrected")
    with pytest.raises(ActionError, match="number"):
        actions.dispatch("disputes.decide", HUMAN, key=runs["abseils"], verdict="corrected", value="three")
    r = actions.dispatch("disputes.decide", HUMAN, key=runs["pitch"], verdict="corrected", value="III+/IV")
    assert r["value"] == "III+/IV" and r["verdict"] == "corrected"
    gold = evalkit._load("grades", "test", None)[0]["expected"]["routes"][0]
    assert gold["pitch_grades"]["3"] == "III+/IV"
    rows = store.read_jsonl(D.latest("grades", "test"))
    m = D.scorer("grades").score({"routes": [gold]}, rows[0]["output"])
    assert m["no_invented"] == 1.0 and m["pitch_grade"] == pytest.approx(2 / 3)        # the agent's III+ is now simply wrong
    actions.dispatch("disputes.decide", HUMAN, key=runs["abseils"], verdict="corrected", value="2")
    assert evalkit._load("descent", "test", None)[0]["expected"]["abseil_count"] == 2

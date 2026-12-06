"""Disputed test answers: a value the gold does not hold is listed with the page's words,
only a person judges it, the verdict changes the gold and a stored run is scored again."""
import json

import pytest

from research import evaldisputes as D
from research.core import actions, evalkit, store
from research.core.actions import ActionError, PermissionDenied
from research.tests.conftest import AGENT, HUMAN

TEXT = "Voie Test, 6a. L1 5c. L2 6a. La longueur suivante en III+ puis le sommet. Descente en 3 rappels (30 m, 20 m, puis 50 m)."


def _pitch(n, grade, quote):
    return {"number": n, "grade": {"value": {"value": grade, "system": None}, "evidence": [{"quote": quote}]}}


RECORD = {"name": {"value": "Voie Test"}, "grade": {"value": {"value": "6a", "original": "6a"}, "evidence": [{"quote": "Voie Test, 6a"}]},
          "pitches": [_pitch(1, "5c", "L1 5c"), _pitch(2, "6a", "L2 6a"), _pitch(3, "III+", "La longueur suivante en III+")],
          "descent": {"abseil_count": {"value": 3, "evidence": [{"quote": "Descente en 3 rappels"}]}}}


@pytest.fixture
def runs():
    item = {"id": "p-1", "source": "site", "kind": "database", "domain": "site.org",
            "input": {"url": "https://site.org/p-1", "text": TEXT}}
    ext = {**item, "expected": {"routes": [{"name": "Voie Test", "grade": "6a", "length_m": None, "pitches": None,
                                            "pitch_grades": {"1": "5c", "2": "6a"}}]}}
    des = {**item, "expected": {"route": "Voie Test", "stated": True, "section": "Descente en 3 rappels (30 m, 20 m, puis 50 m).",
                                "validated": True, "abseil_count": None, "rope_length_m": None, "abseils": {}}}
    for fam, it in (("extraction", ext), ("descent", des)):
        store.write_bytes(f"_gold/{fam}/items.jsonl", (json.dumps(it) + "\n").encode())
        store.write_json(f"_gold/{fam}/split.json", {"dev": [], "test": ["p-1"]})
    for agent, it in (("grades", ext), ("sizes", ext), ("descent", des)):
        row = {"id": "p-1", "expected": it["expected"], "output": {"records": [RECORD]}, "metrics": {}, "hard_fail": False, "error": None}
        store.write_bytes(f"_evals/{agent}/2026-01-02-haiku-test.items.jsonl", (json.dumps(row) + "\n").encode())
    return {"pitch": "extraction|p-1|voie test|pitch_grade:3", "abseils": "descent|p-1|voie test|abseil_count"}


def test_a_value_the_gold_lacks_is_listed_with_the_words_around_it(runs):
    hidden = actions.dispatch("disputes.list", AGENT)
    assert hidden["waiting"] == 2 and len(hidden["cases"]) == 2           # held-back pages: an agent gets the counts only
    assert all(set(c) == {"agent", "split", "source", "run", "decided", "hidden"} for c in hidden["cases"])
    assert "III+" not in json.dumps(hidden) and "Voie Test" not in json.dumps(hidden)
    L = actions.dispatch("disputes.list", HUMAN)
    by = {c["key"]: c for c in L["cases"]}
    assert set(by) == set(runs.values()) and L["waiting"] == 2
    assert L["by_agent"] == {"grades": {"waiting": 1, "decided": 0}, "sizes": {"waiting": 0, "decided": 0},
                             "descent": {"waiting": 1, "decided": 0}}
    c = by[runs["pitch"]]
    assert (c["agent"], c["split"], c["what"], c["gold"], c["got"]) == ("grades", "test", "grade of pitch 3", None, "iii+")
    assert c["passage"]["quote"] == "La longueur suivante en III+" and c["passage"]["before"].endswith("L2 6a. ")
    assert c["url"] == "https://site.org/p-1" and c["decision"] is None
    d = by[runs["abseils"]]
    assert (d["what"], d["gold"], d["got"]) == ("number of abseils", None, 3) and d["section"].startswith("Descente en 3 rappels")


def test_only_a_person_judges_and_leaving_out_needs_a_reason(runs):
    with pytest.raises(PermissionDenied):
        actions.dispatch("disputes.decide", AGENT, key=runs["pitch"], verdict="agent_right")
    with pytest.raises(ActionError, match="arguable"):
        actions.dispatch("disputes.decide", HUMAN, key=runs["pitch"], verdict="leave_out")
    with pytest.raises(ActionError, match="no such case"):
        actions.dispatch("disputes.decide", HUMAN, key="extraction|p-1|voie test|pitch_grade:9", verdict="gold_right")
    assert len(D.waiting()) == 2 and not store.exists(D.STORE)


def test_until_judged_a_case_fails_and_a_verdict_changes_the_gold(runs):
    before = D.rescore(("test",))
    assert before["grades test"]["status"] == "fail" and before["descent test"]["status"] == "fail"
    assert any("no_invented" in r for r in before["grades test"]["reasons"])
    assert any("hard fail" in r for r in before["descent test"]["reasons"])

    r = actions.dispatch("disputes.decide", HUMAN, key=runs["pitch"], verdict="agent_right")
    assert r["waiting"] == 1 and r["by"] == "tester" and r["got"] == "iii+"
    gold = evalkit._load("grades", "test", None)[0]["expected"]["routes"][0]
    assert gold["pitch_grades"] == {"1": "5c", "2": "6a", "3": "iii+"}           # a miss in the gold is now a standing check
    assert evalkit._load("grades", "test", None, amend=False)[0]["expected"]["routes"][0]["pitch_grades"] == {"1": "5c", "2": "6a"}
    score = D.scorer("grades").score
    assert score({"routes": [gold]}, {"records": [RECORD]})["no_invented"] == 1.0
    without = {**RECORD, "pitches": RECORD["pitches"][:2]}
    assert score({"routes": [gold]}, {"records": [without]})["pitch_grade"] == pytest.approx(2 / 3)   # a later agent must find it

    actions.dispatch("disputes.decide", HUMAN, key=runs["abseils"], verdict="gold_right", note="the three abseils are another route's")
    after = actions.dispatch("disputes.rescore", AGENT)
    assert not any("no_invented" in r for r in after["grades test"]["reasons"])
    assert any("hard fail" in r for r in after["descent test"]["reasons"])       # the gold stood: still a failure
    L = D.listing()
    assert L["waiting"] == 0 and {c["decision"]["verdict"] for c in L["cases"]} == {"agent_right", "gold_right"}   # kept, with who decided
    assert all(c["decision"]["by"] == "tester" for c in L["cases"])


def test_an_arguable_fact_is_left_out_of_the_scoring(runs):
    actions.dispatch("disputes.decide", HUMAN, key=runs["abseils"], verdict="leave_out", note="two ways down are described")
    gold = evalkit._load("descent", "test", None)[0]["expected"]
    assert gold["unscored"] == ["abseil_count"]
    m = D.scorer("descent").score(gold, {"records": [RECORD]})
    assert m["no_invented"] == 1.0 and not m["hard_fail"]
    assert [c["decision"]["verdict"] for c in D.find("descent")] == ["leave_out"] and D.waiting() == [runs["pitch"]]


def test_the_inbox_flags_the_cases_and_the_rules_screen_holds_them(runs):
    from research import rulebook
    assert rulebook.build()["disputes"]["waiting"] == 2
    from research.stages import brief
    brief.GEOCODER = lambda q: {"name": "Testplace", "display_name": "Testplace", "lat": 46.6, "lon": 12.3, "country": "Italy",
                                "country_code": "it", "region": "Veneto", "address_parts": ["Veneto"], "osm": None}
    rid = actions.dispatch("brief.open", HUMAN, place="Testplace", radius_km=5)["research_id"]
    box = actions.dispatch("inbox.list", AGENT, research_id=rid)
    item = next(i for i in box["waiting_for_human"] if i["kind"] == "test_answers_to_judge")
    assert "Voie" not in json.dumps(item) and "voie" not in json.dumps(item)
    assert item["action"] == "disputes.decide" and item["blocks"] is False and item["count"] == 2


def test_a_descent_the_gold_says_is_not_there_is_shown_in_full(runs):
    """Michel, 2026-12-06: "I don't understand what the agent returned". The card lists it."""
    d = D.scorer("descent")
    gold = {"route": "Voie Test", "stated": False, "validated": False}
    desc = {"methods": [{"value": "3 rappels", "evidence": [{"quote": "Descente en 3 rappels"}]}],
            "abseil_count": {"value": 3, "evidence": [{"quote": "Descente en 3 rappels"}]},
            "rope_length": {"value": {"value": 60, "unit": "m"}, "evidence": [{"quote": "corde de 60 m"}]}}
    case = d.disputes(gold, {"records": [{"name": {"value": "Voie Test"}, "descent": desc}]})[0]
    assert case["fact"] == "stated" and case["returned"] == ["way down: \u201c3 rappels\u201d", "number of abseils: 3", "rope length: 60 m"]

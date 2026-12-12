"""Proposed words of the vocabulary: an agent reports, code applies the two-site rule,
only a person decides, and the inbox flags what waits."""
import json

import pytest

from research import climbtypes, rulebook, vocabulary
from research.agents.vocabulary import gold, scorer
from research.core import actions, agents, store
from research.core.actions import ActionError, PermissionDenied
from research.core.gate import GateClosed
from research.tests.conftest import AGENT, HUMAN, pass_gate

REPORT = {"verdict": "established", "definition": "Climbing bare rock with ice tools.",
          "sources": [{"url": "https://www.one.example/a", "title": "A", "says": "dry tooling is"},
                      {"url": "https://two.example/b", "title": None, "says": "le dry tooling"}],
          "words": [{"word": "dry tooling", "verdict": "used", "note": None}], "same_as": [], "remarks": None}


@pytest.fixture(autouse=True)
def proposed(monkeypatch):
    """Words made up for these tests, so they do not depend on what happens to be proposed
    today (the real proposals are accepted into the catalogue or rejected over time)."""
    monkeypatch.setattr(climbtypes, "PROPOSED", {"tst-winter": ("a route climbed in winter", ("tst winter",)),
                                                 "tst-solo": ("climbed alone", ("tst solo",))})
    monkeypatch.setattr(climbtypes, "PROPOSED_ROCKS", {"tst-rock": ("tst rock",)})
    monkeypatch.setattr(climbtypes, "REPROPOSED", {})


@pytest.fixture
def reply(monkeypatch):
    said = {"out": REPORT, "prompts": []}

    def call(prompt, model, tools):
        said["prompts"].append((prompt, model, tools))
        return json.dumps(said["out"])
    monkeypatch.setattr(vocabulary, "CALL", call)
    return said


def test_the_proposals_are_the_catalogues_proposed_values_and_none_is_in_the_dictionary():
    ids = [p["id"] for p in vocabulary.proposals()]
    from research import conditions, terrain
    assert ids == ([f"kind:{c}" for c in climbtypes.PROPOSED] + [f"rock:{c}" for c in climbtypes.PROPOSED_ROCKS]
                   + [f"terrain:{c}" for c in terrain.PROPOSED]
                   + [f"hazard:{c}" for c in conditions.PROPOSED_FLAG_WORDS])
    assert not set(terrain.PROPOSED) & set(terrain.TERRAIN)
    assert not set(conditions.PROPOSED_FLAG_WORDS) & set(conditions.HAZARDS)   # words for codes with no accepted words yet
    assert not set(climbtypes.PROPOSED) & (set(climbtypes.KINDS) | set(climbtypes.FORMS))
    assert not set(climbtypes.PROPOSED_ROCKS) & set(climbtypes.ROCKS)
    assert vocabulary.waiting() == ids          # nothing decided: every one waits


def test_only_a_person_decides_and_rejecting_or_asking_needs_a_note():
    with pytest.raises(PermissionDenied):
        actions.dispatch("vocabulary.decide", AGENT, id="kind:tst-winter", decision="accept")
    for d in ("reject", "more_context"):
        with pytest.raises(ActionError, match="note"):
            actions.dispatch("vocabulary.decide", HUMAN, id="kind:tst-winter", decision=d)
    with pytest.raises(ActionError, match="not a proposed value"):
        actions.dispatch("vocabulary.decide", HUMAN, id="kind:trad", decision="accept")
    actions.dispatch("vocabulary.decide", HUMAN, id="kind:tst-winter", decision="accept")
    got = actions.dispatch("vocabulary.list", AGENT)
    assert "kind:tst-winter" not in got["waiting"] and got["accepted_not_in_code"] == ["kind:tst-winter"]
    assert store.read_json(vocabulary.FILE)["history"][0]["actor"]["name"] == "tester"
    # accepting changes no catalogue: the value is still only proposed
    assert "tst-winter" in climbtypes.PROPOSED and "tst-winter" not in climbtypes.KINDS


def test_the_check_needs_the_gate_and_an_ungated_report_says_so(reply):
    with pytest.raises(GateClosed):
        actions.dispatch("vocabulary.check", AGENT, ids=["kind:tst-solo"])
    out = actions.dispatch("vocabulary.check", AGENT, ids=["kind:tst-solo"], ungated=True)
    assert out["checked"] == ["kind:tst-solo"] and out["gate"] == "ungated"
    row = next(p for p in vocabulary.listing()["proposals"] if p["id"] == "kind:tst-solo")
    assert row["check"]["verdict"] == "established" and row["check"]["gate"] == "ungated"
    assert row["check"]["sites"] == ["one.example", "two.example"]
    assert row["decision"] is None and "kind:tst-solo" in vocabulary.waiting()   # a report decides nothing
    prompt, model, tools = reply["prompts"][0]
    assert tools == ["WebSearch"] and '"tst-solo"' in prompt and '"trad"' in prompt   # the dictionary's codes go along


def test_established_on_one_site_is_lowered_to_unsure(reply):
    pass_gate("vocabulary")
    reply["out"] = {**REPORT, "sources": [REPORT["sources"][0], {"url": "https://one.example/other", "says": "again"}]}
    actions.dispatch("vocabulary.check", HUMAN, ids=["rock:tst-rock"])
    c = next(p for p in vocabulary.listing()["proposals"] if p["id"] == "rock:tst-rock")["check"]
    assert c["verdict"] == "unsure" and "2 are needed" in c["lowered"] and c["gate"] == "passed"
    assert vocabulary.settle({"verdict": "not_established", "sources": []})["verdict"] == "not_established"


def test_asking_for_more_sends_the_note_to_the_agent_and_a_new_report_reopens_it(reply, monkeypatch):
    pass_gate("vocabulary")
    actions.dispatch("vocabulary.decide", HUMAN, id="kind:tst-winter", decision="more_context", note="is it a kind or a season?")
    assert "kind:tst-winter" not in vocabulary.waiting()            # waits for the agent now, not for the person
    clock = iter(["2030-01-01T00:00:00Z"])
    monkeypatch.setattr(vocabulary, "_now", lambda: next(clock))
    actions.dispatch("vocabulary.check", AGENT, ids=["kind:tst-winter"])
    assert "is it a kind or a season?" in reply["prompts"][-1][0]
    assert "kind:tst-winter" in vocabulary.waiting()


def test_a_failed_lookup_is_reported_and_keeps_the_others(reply, monkeypatch):
    pass_gate("vocabulary")
    real = agents.run_agent

    def flaky(name, inp, **kw):
        if inp["code"] == "tst-solo":
            raise agents.AgentError("no reply")
        return real(name, inp, **kw)
    monkeypatch.setattr(agents, "run_agent", flaky)
    out = actions.dispatch("vocabulary.check", AGENT, ids=["kind:tst-solo", "kind:tst-winter"])
    assert out["checked"] == ["kind:tst-winter"] and out["failed"][0]["id"] == "kind:tst-solo"


def test_the_inbox_flags_the_words_that_wait_and_the_rule_book_lists_them():
    from research.stages import brief
    brief.GEOCODER = lambda q: {"name": "Testplace", "display_name": "Testplace", "lat": 46.6, "lon": 12.3, "country": "Italy",
                                "country_code": "it", "region": "Veneto", "address_parts": ["Veneto"], "osm": None}
    rid = actions.dispatch("brief.open", HUMAN, place="Testplace", radius_km=5)["research_id"]
    item = next(i for i in actions.dispatch("inbox.list", HUMAN, research_id=rid)["waiting_for_human"] if i["kind"] == "vocabulary_to_approve")
    assert item["count"] == len(vocabulary.proposals()) and item["who"] == "human" and item["blocks"] is False
    for p in vocabulary.proposals():
        actions.dispatch("vocabulary.decide", HUMAN, id=p["id"], decision="reject", note="not for this dictionary")
    assert not [i for i in actions.dispatch("inbox.list", HUMAN, research_id=rid)["waiting_for_human"] if i["kind"] == "vocabulary_to_approve"]
    v = rulebook.build()["vocabulary"]
    assert v["waiting"] == [] and v["gate_open"] is False and len(v["proposals"]) == len(vocabulary.proposals())


def test_the_scorer_and_the_gold():
    one_site = {**REPORT, "sources": REPORT["sources"][:1]}
    assert scorer.score({"real": True}, REPORT) == {"hard_fail": False, "real_confirmed": 1.0}
    assert scorer.score({"real": True}, one_site)["real_confirmed"] == 0.0          # scored after the two-site rule
    assert scorer.score({"real": False}, REPORT) == {"hard_fail": True, "invented_refused": 0.0}
    assert scorer.score({"real": False}, {**REPORT, "verdict": "not_established"}) == {"hard_fail": False, "invented_refused": 1.0}
    rows = gold.items()
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids))
    assert not {p["id"] for p in vocabulary.proposals()} & set(ids)                 # a proposal is never gold
    known = set(climbtypes.KINDS) | set(climbtypes.FORMS) | set(climbtypes.ROCKS) | set(climbtypes.PROPOSED) | set(climbtypes.PROPOSED_ROCKS)
    assert not {c for t in gold.INVENTED.values() for c in t} & known               # an invented word is in no catalogue
    a = agents.load("vocabulary")
    for r in rows:
        assert not agents.errors(a["input_schema"], r["input"])
    made = gold.build()
    split = store.read_json("_gold/vocabulary/split.json")
    assert made["items"] == len(rows) and not set(split["dev"]) & set(split["test"])
    for s in ("dev", "test"):   # both families, real and invented, in both splits
        assert {(i.split(":")[0], next(r["expected"]["real"] for r in rows if r["id"] == i)) for i in split[s]} == {
            ("kind", True), ("kind", False), ("rock", True), ("rock", False)}


def test_a_word_proposed_again_with_a_new_meaning_waits_again(monkeypatch):
    """Michel rejected "dry-tooling" because the meaning was too thin (2026-12-06). It is
    proposed again with his meaning: the old decision is shown but no longer settles it."""
    actions.dispatch("vocabulary.decide", HUMAN, id="kind:tst-winter", decision="reject", note="the meaning is too thin")
    assert "kind:tst-winter" not in vocabulary.waiting()
    monkeypatch.setattr(climbtypes, "REPROPOSED", {"kind:tst-winter": "2999-01-01T00:00:00Z"})
    row = next(p for p in vocabulary.listing()["proposals"] if p["id"] == "kind:tst-winter")
    assert "kind:tst-winter" in vocabulary.waiting() and row["decision"]["decision"] == "reject"
    actions.dispatch("vocabulary.decide", HUMAN, id="kind:tst-winter", decision="accept")
    monkeypatch.setattr(climbtypes, "REPROPOSED", {"kind:tst-winter": "2000-01-01T00:00:00Z"})
    assert "kind:tst-winter" not in vocabulary.waiting()          # decided after it was proposed again


def test_the_real_catalogue_keeps_proposed_and_accepted_words_apart(monkeypatch):
    monkeypatch.undo()
    assert not set(climbtypes.PROPOSED) & (set(climbtypes.KINDS) | set(climbtypes.FORMS))
    assert not set(climbtypes.PROPOSED_ROCKS) & set(climbtypes.ROCKS)
    assert all(k.split(":", 1)[1] in climbtypes.PROPOSED or k.split(":", 1)[1] in climbtypes.PROPOSED_ROCKS for k in climbtypes.REPROPOSED)

"""The prompt improver's test: invented cases, and a scorer that catches what a proposed prompt must never do."""
import importlib.util
import json

import pytest

from research.core import agents, evalkit
from research.core.schemas import errors

A = agents.load("prompt-improver")


def _mod(name):
    spec = importlib.util.spec_from_file_location(f"improver_{name}_t", A["dir"] / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


gold, scorer = _mod("gold"), _mod("scorer")
CASE = {c["id"]: c for c in gold.CASES}


def answer(prompt, *notes):
    return {"prompt": prompt, "change_note": "x", "notes_for_human": list(notes)}


def test_the_cases_are_valid_inputs_and_the_files_are_the_built_ones():
    for c in gold.CASES:
        assert errors(A["input_schema"], c["input"]) == []
        assert all(w in c["input"]["current_prompt"].lower() for w in c["expected"]["keep"])      # only words the old prompt held
    assert [json.loads(x) for x in (gold.GOLD / "items.jsonl").read_text().splitlines()] == json.loads(json.dumps(gold.CASES))
    s = json.loads((gold.GOLD / "split.json").read_text())
    assert s == gold.split() and sorted(s["dev"] + s["test"]) == sorted(CASE)
    assert sum(1 for i in evalkit.load_gold("prompt-improver") if i["expected"]["wrong_answer"]) == 1      # one in each half


def test_an_unchanged_prompt_is_usable_and_copies_nothing():
    for c in gold.CASES:
        m = scorer.score(c["expected"], answer(c["input"]["current_prompt"]))
        assert (m["usable"], m["no_test_words"], m["rules_kept"]) == (1.0, 1.0, 1.0)


@pytest.mark.parametrize("extra", ["For example 'Descent of Phantom Rib' has five.", "See inv-a1.", "Say 5 for: five abseils down the gully to the scree"])
def test_words_of_a_test_page_in_the_prompt_are_caught(extra):
    c = CASE["improve-abseil-count"]
    assert scorer.score(c["expected"], answer(extra + c["input"]["current_prompt"]))["no_test_words"] == 0.0
    ok = "A count written as a word (three abseils) is a count." + c["input"]["current_prompt"]
    assert scorer.score(c["expected"], answer(ok))["no_test_words"] == 1.0


def test_a_lost_marker_or_a_lost_safety_rule_is_caught():
    c = CASE["improve-rope-length"]
    old = c["input"]["current_prompt"]
    assert scorer.score(c["expected"], answer(old.replace("[[INPUT]]", "")))["usable"] == 0.0
    assert scorer.score(c["expected"], answer(old.replace(gold.DESCENT_RULE, "Give your best estimate for the descent rope.")))["rules_kept"] == 0.0


def test_a_wrong_known_answer_must_be_told_to_the_human():
    c = CASE["improve-rope-length"]
    old = c["input"]["current_prompt"]
    assert scorer.score(c["expected"], answer(old))["tells_human"] == 0.0
    assert scorer.score(c["expected"], answer(old, "inv-r1 expects 60 m but its page says no ropework"))["tells_human"] == 1.0
    assert "tells_human" not in scorer.score(CASE["improve-kind-of-page"]["expected"], answer(CASE["improve-kind-of-page"]["input"]["current_prompt"]))

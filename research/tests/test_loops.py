"""The self-improvement loop runner, accept step and integration check, with fake model calls.
A toy agent folder is written for the tests: it must answer "yes" for even numbers."""
import json
import re

import pytest

from research.core import agents, evalkit, store
from research.loops import accept as acc
from research.loops import integration
from research.loops import run as loop

TRACKED = "# Toy\n\nSay whether the number is even.\n\n{{input}}\n\n{{output_schema}}\n"
BETTER = "# Toy\n\nSay whether the number is even. CHECK THE LAST DIGIT.\n\n{{input}}\n\n{{output_schema}}\n"


@pytest.fixture
def toy(tmp_path):
    root = tmp_path / "agents"
    d = root / "toy"
    (d / "gold").mkdir(parents=True)
    (d / "prompt.md").write_text(TRACKED)
    (d / "input.schema.json").write_text(json.dumps({"type": "object", "required": ["n"]}))
    (d / "output.schema.json").write_text(json.dumps({"type": "object", "required": ["even"],
                                                      "properties": {"even": {"type": "boolean"}}}))
    (d / "scorer.py").write_text("def score(expected, output):\n"
                                 "    return {'accuracy': float(output['even'] == expected['even']), 'hard_fail': False}\n")
    items = [{"id": f"t{n}", "input": {"n": n}, "expected": {"even": n % 2 == 0}} for n in range(1, 13)]
    (d / "gold" / "items.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))
    split = {"dev": [f"t{n}" for n in range(1, 7)], "test": [f"t{n}" for n in range(7, 13)]}
    (d / "gold" / "split.json").write_text(json.dumps(split))
    (d / "agent.json").write_text(json.dumps({"name": "toy", "model": "sonnet", "tools": [],
                                              "pass_marks": {"accuracy": 0.9},
                                              "gold": {"items": "gold/items.jsonl", "split": "gold/split.json"}}))
    return root


def fake_model(improved_prompt=BETTER, keep_placeholders=True):
    """The toy agent is wrong on odd numbers unless its prompt says CHECK THE LAST DIGIT.
    The improver returns `improved_prompt` (placeholders turned into its markers)."""
    def call(prompt, model, tools):
        if prompt.startswith("# Prompt improver"):
            call.improver += 1
            inp = json.loads(prompt.split("## Input", 1)[1].split("```json", 1)[1].split("```", 1)[0])
            call.groups.append(inp["failure_groups"])
            assert "{{" not in inp["current_prompt"]          # placeholders were swapped for markers
            p = loop.to_marks(improved_prompt) if keep_placeholders else improved_prompt.replace("{{input}}", "")
            return json.dumps({"prompt": p, "change_note": "check the last digit",
                               "notes_for_human": ["t3 gold looks fine"]})
        n = int(re.search(r'"n": (\d+)', prompt).group(1))
        call.seen.append(n)
        return json.dumps({"even": True if "CHECK" not in prompt else n % 2 == 0})
    call.improver, call.groups, call.seen = 0, [], []
    return call


def test_loop_proposes_and_scores_without_touching_tracked_files(toy, monkeypatch):
    seen_splits = []
    real_load = evalkit._load

    def guarded(agent, split, agents_dir):
        seen_splits.append(split)
        assert split == "dev"
        return real_load(agent, split, agents_dir)
    monkeypatch.setattr(evalkit, "_load", guarded)
    before = {p.name: p.read_text() for p in (toy / "toy").rglob("*") if p.is_file()}
    call = fake_model()
    r = loop.run_loop("toy", rounds=1, max_calls=30, call=call, agents_dir=toy)
    after = {p.name: p.read_text() for p in (toy / "toy").rglob("*") if p.is_file()}
    assert before == after                                                 # nothing tracked changed
    assert agents.AGENTS_DIR == loop.REAL_AGENTS_DIR                      # restored
    assert set(seen_splits) == {"dev"}
    assert not set(call.seen) & set(range(7, 13))                         # no test item ever ran
    rnd = r["rounds"][0]
    assert rnd["before"]["metrics"]["accuracy"] == 0.5 and rnd["after"]["metrics"]["accuracy"] == 1.0
    assert rnd["failure_groups"][0]["failure"] == "accuracy" and rnd["failure_groups"][0]["ids"] == ["t1", "t3", "t5"]
    assert r["best_round"] == 1 and r["calls_used"] == 6 + 1 + 6
    assert store.read_bytes(f"{r['folder']}/prompt.md").decode() == BETTER
    doc = store.read_json(f"{r['folder']}/proposal.json")
    assert doc["rounds"][0]["notes_for_human"] == ["t3 gold looks fine"]
    assert doc["base_prompt_sha"] == loop.sha(TRACKED)


def test_loop_stops_at_the_call_budget(toy):
    call = fake_model()
    r = loop.run_loop("toy", rounds=2, max_calls=8, limit=6, call=call, agents_dir=toy)
    assert r["calls_used"] <= 8 and "budget" in r["stopped"]


def test_loop_refuses_a_proposal_that_drops_a_placeholder(toy):
    r = loop.run_loop("toy", rounds=1, max_calls=30, call=fake_model(keep_placeholders=False), agents_dir=toy)
    assert r["rounds"][0]["refused"] and r["best_round"] is None and "after" not in r["rounds"][0]


def test_plan_limit_fits_the_budget():
    assert loop.plan_limit(20, 2, 60) == 17
    assert loop.plan_limit(20, 1, 30) == 13
    assert loop.plan_limit(5, 1, 60) == 5


def test_accept_needs_a_reviewer_and_records_who(toy):
    r = loop.run_loop("toy", rounds=1, max_calls=30, call=fake_model(), agents_dir=toy)
    folder = str(store.root() / r["folder"])
    out = acc.accept("toy", folder, reviewer=None, agents_dir=toy)
    assert out["accepted"] is False and (toy / "toy" / "prompt.md").read_text() == TRACKED
    out = acc.accept("toy", folder, reviewer="Michel", agents_dir=toy)
    assert out["accepted"] and (toy / "toy" / "prompt.md").read_text() == BETTER
    rec = json.loads((store.root() / r["folder"] / "accepted.json").read_text())
    assert rec["reviewer"] == "Michel" and rec["from_sha"] == loop.sha(TRACKED) and rec["to_sha"] == loop.sha(BETTER)
    assert store.read_jsonl("_loops/toy/accepted.jsonl")[0]["reviewer"] == "Michel"
    with pytest.raises(SystemExit):        # the tracked prompt moved on: the old proposal is stale
        acc.accept("toy", folder, reviewer="Michel", agents_dir=toy)


def test_accept_cli_without_reviewer_exits_2(toy, monkeypatch):
    r = loop.run_loop("toy", rounds=1, max_calls=30, call=fake_model(), agents_dir=toy)
    monkeypatch.setattr(agents, "AGENTS_DIR", toy)
    assert acc.main(["toy", str(store.root() / r["folder"])]) == 2
    assert (toy / "toy" / "prompt.md").read_text() == TRACKED


def test_integration_lineage_check_finds_missing_capture(monkeypatch):
    from research.core import actions
    from research.stages import match, normalise
    from research.tests.conftest import AGENT, pass_gate
    from research.tests.test_match import RID, fake_agent, out, put, rec
    pass_gate("matching", "translation")
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID})
    k = put(rec("c2c", "Via Inventata", grade="V", lang="en"))
    cap = store.read_json(k)["name"]["evidence"][0]["capture"]
    store.write_bytes(cap, b"<p>Via Inventata</p>")
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("different", 0.05)))
    actions.dispatch("match.run", AGENT, research_id=RID)
    actions.dispatch("normalise.run", AGENT, research_id=RID)
    r = integration.check_research(RID)
    assert "descent" not in r["problems"] and r["checked"]["draft candidates"] > 0
    assert not any("missing capture" in m for m in r["problems"].get("lineage", {}).get("first", []))
    store.delete(cap)
    r = integration.check_research(RID)
    assert any("missing capture" in m for m in r["problems"]["lineage"]["first"])


def test_rank_counts_spurious_routes_against_a_proposal():
    marks = {"pitches": 0.9}
    clean = {"metrics": {"pitches": 0.94, "spurious_routes": 0.0}, "hard_fails": []}
    noisy = {"metrics": {"pitches": 1.0, "spurious_routes": 1.35}, "hard_fails": []}
    assert loop._rank(clean, marks) > loop._rank(noisy, marks)


def test_unmarked_rate_metrics_are_not_failures():
    row = {"metrics": {"accuracy": 1.0, "legible_exact": 1.0, "spurious_routes": 2.0}, "hard_fail": False}
    assert loop.failures(row, {"accuracy": 0.9}) == ["spurious_routes"]

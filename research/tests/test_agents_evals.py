import json
import json
from pathlib import Path

import pytest

from research.core import agents, evalkit, store
from research.core.schemas import SchemaError


@pytest.fixture
def agent_dir(tmp_path):
    root = tmp_path / "agents"
    d = root / "echo"
    d.mkdir(parents=True)
    (d / "prompt.md").write_text("Double the number.\n\n{{input}}\n\nSchema: {{output_schema}}\n")
    (d / "input.schema.json").write_text(json.dumps(
        {"type": "object", "required": ["n"], "properties": {"n": {"type": "integer"}}}))
    (d / "output.schema.json").write_text(json.dumps(
        {"type": "object", "required": ["double"], "properties": {"double": {"type": "integer"}}}))
    gold = tmp_path / "private-gold"
    gold.mkdir()
    (gold / "echo.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"id": "a", "input": {"n": 1}, "expected": {"double": 2}},
        {"id": "b", "input": {"n": 2}, "expected": {"double": 4}},
        {"id": "c", "input": {"n": 3}, "expected": {"double": 6}}]))
    (gold / "split.json").write_text(json.dumps({"dev": ["a"], "test": ["b", "c"]}))
    (d / "agent.json").write_text(json.dumps({
        "name": "echo", "model": "fake-model", "tools": [],
        "pass_marks": {"exact": 0.9},
        # harness mechanics only: per-source rules off (they have their own tests)
        "min_source_items": 1, "max_source_share": 1.0, "min_kind_sources": 0,
        "gold": {"items": str(gold / "echo.jsonl"), "split": str(gold / "split.json")}}))
    return root


def fake(replies):
    calls = []

    def call(prompt, model, tools):
        calls.append((prompt, model, tools))
        return replies[min(len(calls) - 1, len(replies) - 1)]
    call.calls = calls
    return call


def test_run_agent_ok(agent_dir):
    call = fake(['```json\n{"double": 4}\n```'])
    assert agents.run_agent("echo", {"n": 2}, call=call, agents_dir=agent_dir) == {"double": 4}
    prompt, model, _ = call.calls[0]
    assert '"n": 2' in prompt and '"double"' in prompt and model == "fake-model"


def test_run_agent_retries_once(agent_dir):
    call = fake(['{"double": "four"}', '{"double": 4}'])
    assert agents.run_agent("echo", {"n": 2}, call=call, agents_dir=agent_dir) == {"double": 4}
    assert len(call.calls) == 2 and "previous reply was rejected" in call.calls[1][0]


def test_run_agent_fails_after_retry(agent_dir):
    call = fake(["not json", "still not"])
    with pytest.raises(agents.AgentError, match="after retry"):
        agents.run_agent("echo", {"n": 2}, call=call, agents_dir=agent_dir)
    assert len(call.calls) == 2


def test_run_agent_rejects_bad_input(agent_dir):
    with pytest.raises(SchemaError):
        agents.run_agent("echo", {"n": "x"}, call=fake(["{}"]), agents_dir=agent_dir)


def test_real_agent_folders_load():
    for name in ("survey", "description", "picture", "matching"):
        a = agents.load(name)
        assert a["config"]["model"] and "pass_marks" in a["config"]


def exact(expected, output):
    return {"exact": 1.0 if expected == output else 0.0}


def test_eval_pass_and_report(agent_dir):
    r = evalkit.run_eval("echo", exact, fn=lambda i: {"double": i["n"] * 2}, agents_dir=agent_dir)
    assert r["status"] == "pass" and r["passed"] and r["n"] == 2
    assert r["report"].startswith("_evals/echo/") and r["report"].endswith("-fake-model-test.md")
    assert "**pass**" in store.read_bytes(r["report"]).decode()
    r2 = evalkit.run_eval("echo", exact, fn=lambda i: {"double": i["n"] * 2}, agents_dir=agent_dir)
    assert r2["report"].endswith("-test-2.md")


def test_eval_saves_per_item_results(agent_dir):
    def fn(i):
        if i["n"] == 3:
            raise RuntimeError("down")
        return {"double": i["n"] * 2}
    r = evalkit.run_eval("echo", exact, fn=fn, agents_dir=agent_dir)
    assert r["items_file"] == r["report"][:-3] + ".items.jsonl"
    rows = store.read_jsonl(r["items_file"])
    assert [x["id"] for x in rows] == ["b", "c"]
    assert rows[0] == {"id": "b", "source": "unknown", "kind": "unknown", "domain": None, "expected": {"double": 4}, "output": {"double": 4},
                       "metrics": {"exact": 1.0}, "hard_fail": False, "error": None}
    assert rows[1]["output"] is None and "down" in rows[1]["error"] and rows[1]["metrics"] == {"exact": 0.0}


def test_eval_fail_on_score_and_on_hard_fail(agent_dir):
    r = evalkit.run_eval("echo", exact, fn=lambda i: {"double": 4}, agents_dir=agent_dir)
    assert r["status"] == "fail" and r["metrics"]["exact"] == 0.5

    def strict(expected, output):
        return {"exact": 1.0, "hard_fail": True}  # e.g. an invented abseil
    r = evalkit.run_eval("echo", strict, fn=lambda i: {}, agents_dir=agent_dir)
    assert r["status"] == "fail" and r["hard_fails"] == ["b", "c"]


def test_eval_through_agent_with_fake_call(agent_dir):
    r = evalkit.run_eval("echo", exact, agents_dir=agent_dir, call=fake(['{"double": 4}']))
    assert r["metrics"]["exact"] == 0.5


def test_crash_scores_zero(agent_dir):
    def boom(i):
        raise RuntimeError("down")
    r = evalkit.run_eval("echo", exact, fn=boom, agents_dir=agent_dir)
    assert r["status"] == "fail" and len(r["errors"]) == 2


def test_no_gold_yet(agent_dir):
    """An agent whose gold files do not exist (yet): the harness says so and does not pass."""
    cfg = json.loads((agent_dir / "echo" / "agent.json").read_text())
    cfg["gold"] = {"items": "data:_gold/echo/items.jsonl", "split": "data:_gold/echo/split.json"}
    (agent_dir / "echo" / "agent.json").write_text(json.dumps(cfg))
    r = evalkit.run_eval("echo", exact, fn=lambda i: i, agents_dir=agent_dir)
    assert r["status"] == evalkit.NO_GOLD and not r["passed"] and r["n"] == 0
    cfg["gold"] = {"items": None, "split": None}
    (agent_dir / "echo" / "agent.json").write_text(json.dumps(cfg))
    assert evalkit.run_eval("echo", exact, fn=lambda i: i, agents_dir=agent_dir)["status"] == evalkit.NO_GOLD


def test_gold_paths_follow_the_data_root(data_dir):
    """agent.json gold paths resolve under RESEARCH_DATA_DIR wherever it is set, both the
    "data:" form and the older ../../../research-data/ form."""
    for name in ("picture", "survey", "matching"):
        gold = agents.load(name)["config"]["gold"]
        for k in ("items", "split"):
            assert Path(gold[k]).is_relative_to(data_dir), (name, k, gold[k])
            assert Path(gold[k]).is_relative_to(Path(data_dir) / "_gold" / name)


def test_only_harness_reads_test_split(agent_dir):
    assert [i["id"] for i in evalkit.load_gold("echo", agents_dir=agent_dir)] == ["a"]
    with pytest.raises(PermissionError):
        evalkit.load_gold("echo", "test", agents_dir=agent_dir)


def test_usage_limit_is_not_scored_and_writes_no_report(tmp_path, monkeypatch):
    """A usage-limit reply must stop the eval: no report, so the gate keeps its last verdict."""
    from research.core import agents as _agents
    assert _agents._limit_message("You've hit your 5-hour limit · resets 10:40pm")
    assert _agents._limit_message('{"routes": []}') is None
    assert _agents._limit_message("The route has a 30 m pitch; the guidebook resets nothing.") is None

    class P:
        returncode, stderr = 0, ""
        stdout = json.dumps({"is_error": False, "result": "You have hit your 5-hour limit, resets 10:40pm (Europe/London)"})
    monkeypatch.setattr(_agents, "_run", lambda *a, **k: P())
    with pytest.raises(_agents.UsageLimitError):
        _agents.claude_call("x", "sonnet", [])


def test_agent_calls_never_inherit_standard_input(monkeypatch):
    """`claude -p` reads standard input as more prompt: a run started from a piped script
    leaked that script into every call (2026-12-03, two extraction runs lost)."""
    import subprocess
    from research.core import agents
    seen = {}

    class Done:
        returncode, stdout, stderr = 0, '{"result": "ok"}', ""

    def fake_run(argv, on_line, **kw):
        seen.update(kw)
        return Done()
    monkeypatch.setattr(agents, "_run", fake_run)
    assert agents.claude_call("p", "sonnet", []) == "ok" and seen["stdin"] is subprocess.DEVNULL


def test_a_reply_with_a_remark_after_its_json_still_parses():
    from research.core import agents
    assert agents.parse('{"verdict": "supported", "reason": "x"}\n\nNote: checked twice.') == {"verdict": "supported", "reason": "x"}
    assert agents.parse('Here it is:\n{"a": [1, 2]} trailing') == {"a": [1, 2]}
    assert agents.parse('```json\n{"a": 1}\n```') == {"a": 1}
    import json as _j
    import pytest as _p
    with _p.raises(_j.JSONDecodeError):
        agents.parse("no json here")


def test_an_agent_without_tools_gets_none(monkeypatch):
    """`claude -p` keeps its default tools unless told otherwise: an agent whose agent.json
    lists no tools must not be able to open files (2026-12-06: two topic agents quoted the
    raw page file). --tools names every built-in tool it has; "" is none."""
    import subprocess
    seen = []

    class Done:
        returncode, stdout, stderr = 0, '{"result": "ok"}', ""
    monkeypatch.setattr(agents, "_run", lambda argv, on_line, **kw: seen.append(argv) or Done())
    agents.claude_call("p", "haiku", [])
    agents.claude_call("p", "haiku", ["Read"])
    assert seen[0][seen[0].index("--tools") + 1] == "" and "--allowedTools" not in seen[0]
    assert seen[1][seen[1].index("--tools") + 1] == "Read" and seen[1][seen[1].index("--allowedTools") + 1] == "Read"


def test_gate_closes_when_the_prompt_or_the_judging_changes_after_the_test(agent_dir, monkeypatch):
    """A report opens the gate only for the agent as it was tested: its reader version
    (prompt, schemas, model) and judge version (scorer, gold, pass marks) are written into
    the report and compared with today's."""
    from research.core import gate
    monkeypatch.setattr(agents, "AGENTS_DIR", agent_dir)
    r = evalkit.run_eval("echo", exact, fn=lambda i: {"double": i["n"] * 2}, agents_dir=agent_dir)
    assert r["status"] == "pass" and set(evalkit.report_versions(r["report"]).values()) == set(r["versions"].values())
    st = gate.status("echo")
    assert st["open"] and "versions" not in st
    prompt = agent_dir / "echo" / "prompt.md"
    old = prompt.read_text()
    prompt.write_text(old + "\nAlso be brief.\n")
    assert not gate.status("echo")["open"] and "prompt" in gate.status("echo")["reason"]
    prompt.write_text(old)
    assert gate.status("echo")["open"]
    cfg = json.loads((agent_dir / "echo" / "agent.json").read_text())
    (agent_dir / "echo" / "agent.json").write_text(json.dumps({**cfg, "pass_marks": {"exact": 0.5}}))
    assert not gate.status("echo")["open"] and "score the stored run again" in gate.status("echo")["reason"]
    again = evalkit.rescore("echo", r["items_file"], agents_dir=agent_dir)       # no agent call
    assert again["versions"]["reader"] == r["versions"]["reader"] and again["versions"]["judge"] != r["versions"]["judge"]
    assert gate.status("echo")["open"]
    # a report from before versions were recorded still opens the gate, and says so
    store.write_bytes("_evals/echo/2099-01-01-fake-model-test.md", b"# Eval\n\n- status: **pass**\n")
    assert gate.status("echo")["open"] and "not recorded" in gate.status("echo")["versions"]


def test_rescoring_fails_when_pages_were_added_to_the_half_after_the_run(agent_dir):
    r = evalkit.run_eval("echo", exact, fn=lambda i: {"double": i["n"] * 2}, agents_dir=agent_dir)
    split = Path(json.loads((agent_dir / "echo" / "agent.json").read_text())["gold"]["split"])
    items = split.parent / "echo.jsonl"
    items.write_text(items.read_text() + "\n" + json.dumps({"id": "d", "input": {"n": 4}, "expected": {"double": 8}}))
    split.write_text(json.dumps({"dev": ["a"], "test": ["b", "c", "d"]}))
    again = evalkit.rescore("echo", r["items_file"], agents_dir=agent_dir, scorer=exact)
    assert again["status"] == "fail" and any("no stored answer" in x for x in again["reasons"])


def test_agent_calls_start_bare_outside_the_repo(monkeypatch):
    """Each `claude -p` from inside the repo carried ~7,000 tokens of Claude Code's own
    instructions and the project's files (measured 2026-12-16: 7,250 tokens for a one-word
    call, ~600 bare), paid 8 times per page at extract. An agent gets a plain system prompt
    and runs from a folder with no project files, so it sees only its own prompt."""
    import subprocess
    from pathlib import Path
    from research.core import agents
    seen = {}

    class Done:
        returncode, stdout, stderr = 0, '{"result": "ok"}', ""

    def fake_run(argv, on_line, **kw):
        seen["argv"], seen["kw"] = argv, kw
        return Done()
    monkeypatch.setattr(agents, "_run", fake_run)
    agents.claude_call("p", "sonnet", [])
    argv, cwd = seen["argv"], Path(seen["kw"]["cwd"]).resolve()
    assert argv[argv.index("--system-prompt") + 1] == agents.SYSTEM_PROMPT
    # no MCP servers: the account's connectors (mail, drive, calendar...) put ~83,000 tokens of tool
    # definitions into every call (measured 2026-12-17: 86,206 tokens for a one-word reply, 594 without)
    assert "--strict-mcp-config" in argv and "--mcp-config" not in argv
    repo = Path(agents.__file__).resolve().parents[2]
    assert repo not in cwd.parents and cwd != repo
    assert not any((p / "CLAUDE.md").exists() for p in [cwd, *cwd.parents])

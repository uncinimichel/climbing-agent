"""The Debug panel's records and the supervisor: every call is kept with its reasoning, a
held-back test keeps none, and the supervisor can read and never change anything."""
import json
import sys

import pytest

from research import mcp_server, perf, supervisor
from research.core import actions, agents, evalkit, models, store, trace
from research.tests import uidata
from research.tests.test_models import NS, on_aws, reply, text

HUMAN, AGENT = {"kind": "human", "name": "t"}, {"kind": "agent", "name": "a"}
CHAT = "0123456789ab"


def lines(*docs):
    return "\n".join(json.dumps(d) for d in docs)


STREAM = [{"type": "system", "subtype": "init"},
          {"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "I weigh it"}, {"type": "tool_use", "name": "WebSearch", "input": {"query": "q"}}]}},
          {"type": "user", "message": {"content": [{"type": "tool_result", "content": [{"type": "text", "text": "found"}]}]}},
          {"type": "assistant", "message": {"content": [{"type": "text", "text": "done"}]}},
          {"type": "result", "is_error": False, "result": "done", "usage": {"input_tokens": 5, "output_tokens": 7}}]


def fake_claude(monkeypatch, *docs, code=0, seen=None):
    def run(argv, on_line, **kw):
        if seen is not None:
            seen.append(argv)
        for d in docs:
            on_line(json.dumps(d) + "\n")
        return NS(returncode=code, stdout=lines(*docs), stderr="")
    monkeypatch.setattr(agents, "_run", run)


def test_a_subscription_call_is_kept_with_its_reasoning(monkeypatch):
    fake_claude(monkeypatch, *STREAM)
    with trace.about(agents=["descent"], page="https://x"):
        assert agents.claude_call("the prompt", "sonnet", ["WebSearch"]) == "done"
    c, = actions.dispatch("debug.calls", AGENT)["calls"]
    assert (c["agents"], c["page"], c["state"], c["tokens"]["output"]) == (["descent"], "https://x", "ok", 7) and "steps" not in c
    full = actions.dispatch("debug.call", AGENT, id=c["id"], with_prompt=True)["call"]
    assert [(s["kind"], s.get("name")) for s in full["steps"]] == [("reasoning", None), ("tool", "WebSearch"), ("result", None), ("answer", None)]
    assert full["steps"][0]["text"] == "I weigh it" and full["prompt"] == "the prompt"
    assert "prompt" not in actions.dispatch("debug.call", AGENT, id=c["id"])["call"]


def test_the_real_reader_hands_over_lines_and_errors():
    got = []
    p = agents._run([sys.executable, "-c", "import sys; print('a'); print('b'); sys.stderr.write('bad'); sys.exit(3)"], got.append, timeout=20)
    assert got == ["a\n", "b\n"] and (p.returncode, p.stdout, p.stderr) == (3, "a\nb\n", "bad")
    import subprocess
    with pytest.raises(subprocess.TimeoutExpired):
        agents._run([sys.executable, "-c", "import time; time.sleep(30)"], got.append, timeout=0.3)


def test_a_bedrock_call_asks_for_and_keeps_the_reasoning(monkeypatch):
    f = on_aws(monkeypatch, reply([NS(type="thinking", thinking="hm", signature="s"), text("ok")]))
    assert agents.claude_call("p", "sonnet", []) == "ok"
    assert f.sent[0]["thinking"] == {"type": "adaptive", "display": "summarized"}
    c = trace.get(trace.calls(1)[0]["id"])
    assert [s["text"] for s in c["steps"]] == ["hm", "ok"] and c["usd"] > 0 and c["backend"] == "bedrock"


def test_a_failed_call_says_why_and_a_broken_record_never_fails_a_call(monkeypatch):
    fake_claude(monkeypatch, {"type": "result", "is_error": True, "result": "broken"})
    with pytest.raises(agents.AgentError):
        agents.claude_call("p", "sonnet", [])
    assert "broken" in trace.calls(1, state="failed")[0]["error"]
    fake_claude(monkeypatch, *STREAM)
    monkeypatch.setattr(trace.store, "append_jsonl", lambda *a: 1 / 0)
    assert agents.claude_call("p", "sonnet", []) == "done"


def test_a_held_back_test_keeps_no_content(monkeypatch, tmp_path):
    fake_claude(monkeypatch, *STREAM)
    monkeypatch.setattr(evalkit, "_load", lambda *a, **k: [{"id": str(i), "input": {"url": "https://secret"}, "expected": 1} for i in range(3)])
    monkeypatch.setattr(evalkit, "WORKERS", 2)
    monkeypatch.setattr(evalkit, "_judge_cfg", lambda *a: {"status": "fail"})
    for split, kept in (("test", False), ("dev", True)):
        evalkit.run_eval("descent", lambda e, o: {}, split=split, fn=lambda i: agents.claude_call("secret " + i["url"], "sonnet", []))
        for c in trace.calls(3):
            assert bool(trace.get(c["id"])["steps"]) is kept and "test of descent" in c["action"]
            assert ("https://secret" in json.dumps(trace.get(c["id"]))) is kept
    assert not trace._sealed


def test_only_the_newest_calls_are_kept_and_a_dead_one_is_not_running(monkeypatch):
    monkeypatch.setattr(trace, "KEEP", 3)
    for i in range(5):
        with trace.call(str(i), "m", "subscription", []) as c:
            c.step("answer", "x")
    assert len(trace.calls(50)) == 3 and len(store.list_keys("_trace")) == 9
    c = trace.Call("p", "m", "subscription", [])
    assert trace.calls(1)[0]["state"] == "running"
    trace._open.clear()                      # the app was restarted
    assert trace.calls(1)[0]["state"] == "stopped" and trace.calls(1, state="failed")
    with pytest.raises(actions.ActionError):
        actions.dispatch("debug.call", AGENT, id="../../_settings/human-key")


@pytest.fixture
def research(tmp_path_factory, monkeypatch):
    data, info = uidata.built(tmp_path_factory)
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(data))
    store.set_backend(perf.ReadOnly(store.DiskBackend()))
    return info


def test_no_tool_of_the_supervisor_can_write(research):
    from research.stages import publish
    rid = research["rid"]
    known = {"research_id": rid, "crag": research["crag"], "route": research["route"], "stage": "extract.run", "name": "descent",
             "key": publish.record_key(rid, *research["published"][0]), "field": "name", "words": "grade", "agent": "descent", "id": "x"}
    ran = 0
    for t in supervisor.tools().values():
        need = t["params"].get("required", [])
        args = {k: known.get(k, "x") for k in need}
        if t["name"] == "training.agent":
            args = {"name": "descent"}
        try:
            perf.call_read(t["name"], args)
            ran += 1
        except PermissionError as e:
            pytest.fail(f"{t['name']} writes: {e}")
        except Exception as e:      # the made-up research lacks some things; looking for them wrote nothing
            print(t["name"], type(e).__name__, e)
    assert ran >= 35
    perms = actions.permissions()
    assert set(supervisor.READ_TOOLS) == {t["name"] for t in supervisor.tools().values()} and "supervisor.ask" not in supervisor.READ_TOOLS
    assert all("agent" in perms[n] for n in supervisor.READ_TOOLS)


def test_the_supervisors_server_offers_reading_only(monkeypatch):
    monkeypatch.setenv(supervisor.ENV_ONLY, "1")
    names = {t["name"] for t in mcp_server.tools_list()}
    assert "research_list" in names and not names & {"capture_run", "leads_approve", "brief_update", "supervisor_ask"}
    with pytest.raises(mcp_server.RpcError):
        mcp_server.call_tool("leads_approve", {})
    monkeypatch.setattr(supervisor, "RESULT_MAX", 10)
    assert "CUT" in mcp_server.call_tool("research_list", {})["content"][0]["text"]


def test_a_chat_on_bedrock_reads_with_its_tools_and_remembers(monkeypatch):
    use = NS(type="tool_use", id="1", name="research_list", input={})
    bad = NS(type="tool_use", id="2", name="brief_update", input={})
    f = on_aws(monkeypatch, reply([use, bad], stop="tool_use"), reply([text("none yet")]), reply([text("again")]))
    c = actions.dispatch("supervisor.ask", HUMAN, chat_id=CHAT, text="What is there?", screen="#/")["chat"]
    assert [m["role"] for m in c["messages"]] == ["person", "supervisor"] and c["messages"][1]["text"] == "none yet" and not c["answering"]
    good, refused = f.sent[1]["messages"][-1]["content"]
    assert '"research":[]' in good["content"] and refused["is_error"]
    assert trace.get(c["messages"][1]["call"])["agents"] == ["supervisor"]
    actions.dispatch("supervisor.ask", HUMAN, chat_id=CHAT, text="And now?")
    sent = json.dumps(f.sent[2]["messages"])
    assert "none yet" in sent and "What is there?" in sent
    assert actions.dispatch("supervisor.list", HUMAN)["chats"][0]["title"] == "What is there?"


def test_a_chat_on_the_subscription_gets_only_its_own_server(monkeypatch):
    seen = []
    fake_claude(monkeypatch, *STREAM, seen=seen)
    actions.dispatch("supervisor.ask", HUMAN, chat_id=CHAT, text="hi")
    argv = seen[0]
    conf = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]
    assert argv[argv.index("--tools") + 1] == "" and argv[argv.index("--allowedTools") + 1] == "mcp__research"
    assert conf["research"]["env"][supervisor.ENV_ONLY] == "1" and "--strict-mcp-config" in argv


def test_a_question_is_kept_when_the_answer_fails(monkeypatch):
    monkeypatch.setattr(supervisor, "_ask", lambda p: (_ for _ in ()).throw(agents.UsageLimitError("limit")))
    c = actions.dispatch("supervisor.ask", HUMAN, chat_id=CHAT, text="hi")["chat"]
    assert [m["role"] for m in c["messages"]] == ["person", "failed"] and not supervisor._busy
    with pytest.raises(actions.ActionError):
        actions.dispatch("supervisor.ask", HUMAN, chat_id=CHAT, text="   ")


def test_facts_searches_the_newest_reading_of_every_page():
    rid = "italy/veneto/x-0000"
    for n, v in ((1, "ca. 50 m"), (2, "ca. 60 m")):
        store.write_json(f"research/{rid}/extract/site/abc/extract-{n}/r.json", {
            "name": {"value": "R", "as_written": "R"}, "source_url": "https://p", "descent": {"abseils": [{"length": {"value": 1, "as_written": v}}]}})
    r = actions.dispatch("debug.facts", AGENT, research_id=rid, words="Abseil length")
    assert (r["records_searched"], r["facts_found"], r["facts"][0]["as_written"]) == (1, 1, "ca. 60 m")

import io
import json

import pytest

from research import mcp_server
from research.core import actions, store
from research.tests.test_review import CRAG, P, RID, ROUTE, ROUTE_ARGS, make_fixture


def run(*msgs, env_name=None, monkeypatch=None):
    if env_name and monkeypatch:
        monkeypatch.setenv("RESEARCH_AGENT_NAME", env_name)
    out = io.StringIO()
    mcp_server.serve(io.StringIO("".join(json.dumps(m) + "\n" for m in msgs)), out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def call(i, name, args):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}


@pytest.fixture(autouse=True)
def fixture():
    make_fixture()


def test_handshake_ping_and_notifications():
    out = run({"jsonrpc": "2.0", "id": 1, "method": "initialize",
               "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}},
              {"jsonrpc": "2.0", "method": "notifications/initialized"},
              {"jsonrpc": "2.0", "id": 2, "method": "ping"},
              {"jsonrpc": "2.0", "id": 3, "method": "nope"})
    assert [m["id"] for m in out] == [1, 2, 3]  # no reply to the notification
    assert out[0]["result"]["protocolVersion"] == "2025-06-18" and "tools" in out[0]["result"]["capabilities"]
    assert out[1]["result"] == {} and out[2]["error"]["code"] == -32601


def test_tool_list_is_exactly_the_agent_allowed_set():
    tools = run({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[0]["result"]["tools"]
    names = {t["name"] for t in tools}
    perms = actions.permissions()
    expected = {n.replace(".", "_") for n in actions.REGISTRY if "agent" in perms.get(n, [])}
    assert names == expected
    human_only = {n.replace(".", "_") for n, k in perms.items() if "agent" not in k}
    assert not names & human_only and "publish_route" not in names and "review_decide" not in names
    assert {"review_get", "review_suggest", "lineage_trace", "research_status"} <= names
    get = next(t for t in tools if t["name"] == "review_get")
    assert get["inputSchema"] == actions.REGISTRY["review.get"].params


def test_human_only_tools_are_refused():
    out = run(call(1, "publish_route", ROUTE_ARGS), call(2, "review_decide", {**ROUTE_ARGS, "op": "descent_not_stated"}),
              call(3, "publish.route", ROUTE_ARGS))
    assert all(m["error"]["code"] == -32602 for m in out)
    assert not store.list_keys("record")
    assert not store.exists(f"{P}/draft/{CRAG}/{ROUTE}.decisions.json")


def test_actor_is_always_the_agent(monkeypatch):
    out = run(call(1, "review_suggest", {**ROUTE_ARGS, "field": "length", "choice": "pick", "candidate": 1,
                                         "reasons": "r", "actor": {"kind": "human", "name": "michel"}}),
              call(2, "review_suggest", {**ROUTE_ARGS, "field": "length", "choice": "pick", "candidate": 1,
                                         "reasons": "newer source"}),
              call(3, "review_suggest", {**ROUTE_ARGS, "field": "descent", "choice": "pick", "candidate": 0,
                                         "reasons": "r"}),
              env_name="survey-bot", monkeypatch=monkeypatch)
    assert out[0]["result"]["isError"]  # extra "actor" param is invalid, never an identity
    ok = json.loads(out[1]["result"]["content"][0]["text"])
    assert ok["suggestion"]["by"] == {"kind": "agent", "name": "survey-bot"}
    err = json.loads(out[2]["result"]["content"][0]["text"])
    assert out[2]["result"]["isError"] and err["error"] == "PermissionDenied"
    log = store.read_jsonl(f"{P}/log.jsonl")
    assert {e["actor"]["kind"] for e in log} == {"agent"}


def test_status_through_mcp():
    out = run(call(1, "research_status", {"research_id": RID}))
    assert not out[0]["result"]["isError"]
    assert json.loads(out[0]["result"]["content"][0]["text"])["stages"]["draft"]["state"] == "has output"

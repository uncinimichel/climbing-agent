import json

import pytest

from research.core import actions, store
from research.tests.conftest import AGENT, HUMAN

RID = "italy/veneto/tre-cime-ab12"


@pytest.fixture
def reg(tmp_path, monkeypatch):
    perms = tmp_path / "permissions.json"
    perms.write_text(json.dumps({"t.open": ["human", "agent"], "t.decide": ["human"],
                                 "t.descent": ["human", "agent"]}))
    monkeypatch.setattr(actions, "PERMISSIONS_PATH", perms)
    schema = {"type": "object", "required": ["research_id"],
              "properties": {"research_id": {"type": "string"}, "n": {"type": "integer"}}}

    @actions.action("t.open", stage="test", summary="open", params=schema)
    def t_open(actor, research_id, n=0):
        return {"research_id": research_id, "n": n, "by": actor["name"]}

    @actions.action("t.decide", stage="test", summary="decide", params=schema)
    def t_decide(actor, research_id):
        return {"ok": True}

    @actions.action("t.descent", stage="test", summary="edit descent", params=schema)
    def t_descent(actor, research_id):
        actions.require_human(actor, "editing the descent section")
        return {"ok": True}

    @actions.action("t.unlisted", stage="test", summary="not in permissions")
    def t_unlisted(actor):
        return {}

    yield
    for n in ("t.open", "t.decide", "t.descent", "t.unlisted"):
        actions.REGISTRY.pop(n, None)


def log():
    return store.read_jsonl(f"research/{RID}/log.jsonl")


def test_dispatch_ok_and_logged(reg):
    assert actions.dispatch("t.open", AGENT, research_id=RID, n=3) == {"research_id": RID, "n": 3, "by": "bot"}
    (entry,) = log()
    assert entry["actor"] == AGENT and entry["action"] == "t.open"
    assert entry["params"] == {"research_id": RID, "n": 3} and entry["outcome"] == "ok"


def test_agent_denied_human_only_and_logged(reg):
    with pytest.raises(actions.PermissionDenied, match="agent 'bot' may not call 't.decide'"):
        actions.dispatch("t.decide", AGENT, research_id=RID)
    assert actions.dispatch("t.decide", HUMAN, research_id=RID) == {"ok": True}
    assert [e["outcome"] for e in log()] == ["denied", "ok"]


def test_field_level_human_only(reg):
    with pytest.raises(actions.PermissionDenied, match="descent"):
        actions.dispatch("t.descent", AGENT, research_id=RID)
    assert log()[-1]["outcome"] == "denied"


def test_not_in_table_is_denied(reg):
    with pytest.raises(actions.PermissionDenied, match="not in permissions.json"):
        actions.dispatch("t.unlisted", HUMAN)
    assert store.read_jsonl(actions.GLOBAL_LOG)[-1]["outcome"] == "denied"


def test_bad_params_actor_and_unknown(reg):
    with pytest.raises(actions.ActionError, match="invalid params"):
        actions.dispatch("t.open", HUMAN, research_id=RID, n="three")
    with pytest.raises(actions.ActionError, match="actor"):
        actions.dispatch("t.open", {"kind": "robot", "name": "x"}, research_id=RID)
    with pytest.raises(actions.ActionError, match="unknown action"):
        actions.dispatch("t.nope", HUMAN)


def test_list_actions_by_kind(reg):
    names = {a["name"] for a in actions.list_actions("agent")}
    assert "t.open" in names and "t.decide" not in names


def test_real_permission_table_covers_spec():
    perms = json.loads(actions.PERMISSIONS_PATH.read_text())
    human_only = {"match.confirm", "match.reject", "match.map",
                  "review.decide", "publish.route", "publish.same_name", "review.place_crag", "review.same_crag", "verify.decide", "verify.report", "rules.set", "rules.reset", "models.choose",
                  "vocabulary.decide", "disputes.decide", "changes.decide", "sources.check_judge", "corrections.decide", "names.decide", "roster.join", "sitelabels.save", "sitelabels.save_many",
                  "training.facts_save", "training.pages_save", "training.grades_save", "training.prose_save",
                  "training.prose_approve", "training.test_start", "training.test_stop",
                  "review.attach_picture"}
    assert {n for n, who in perms.items() if who == ["human"]} == human_only
    assert all(set(who) <= {"human", "agent"} and "human" in who for who in perms.values())
    actions.load_stages()
    for name in actions.REGISTRY:
        if not name.startswith("t."):
            assert name in perms, f"{name} registered but not in permissions.json"

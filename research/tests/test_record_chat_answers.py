"""Answers given in a chat session are recorded only by the person, with their key."""
import json

from research import humankey, proposals, record_chat_answers as R
from research.core import store


def _write(lines):
    p = store.root() / R.FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")


def test_nothing_is_recorded_without_the_persons_key(monkeypatch, capsys):
    humankey.set_key("a long invented passphrase")
    _write([{"action": "changes.decide", "params": {"id": "terrain", "decision": "accept"}}])
    monkeypatch.delenv("RESEARCH_HUMAN_KEY", raising=False)
    assert R.main() == 2 and not proposals.changes()["accepted"]
    monkeypatch.setenv("RESEARCH_HUMAN_KEY", "a wrong guess")
    assert R.main() == 2 and not proposals.changes()["accepted"]


def test_with_the_key_each_answer_goes_through_the_screens_own_action_once(monkeypatch, capsys):
    humankey.set_key("a long invented passphrase")
    monkeypatch.setenv("RESEARCH_HUMAN_KEY", "a long invented passphrase")
    monkeypatch.setenv("RESEARCH_ACTOR_NAME", "Tester")
    _write([{"action": "changes.decide", "params": {"id": "terrain", "decision": "accept", "note": "said in chat"}},
            {"action": "changes.decide", "params": {"id": "project", "decision": "reject"}}])      # refused: a no needs a note
    assert R.main() == 1
    d = {c["id"]: c["decision"] for c in proposals.changes()["changes"]}
    assert d["terrain"]["decision"] == "accept" and d["terrain"]["actor"] == {"kind": "human", "name": "Tester"}
    assert d["project"] is None
    history = len(store.read_json(proposals.CHANGES_FILE)["history"])
    assert R.main() == 1 and len(store.read_json(proposals.CHANGES_FILE)["history"]) == history     # not recorded twice

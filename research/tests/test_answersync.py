"""Decisions made online and on this computer are joined entry by entry, and none is lost."""
import json
import tarfile

from research import answersync as S
from research.core import store

D = "_gold/disputes.json"


def v(verdict, at="2026-01-01"):
    return {"verdict": verdict, "at": at}


def test_each_side_keeps_what_only_it_changed_and_a_conflict_is_named():
    base = {"a": v("x"), "b": v("x"), "c": v("x"), "gone": v("x")}
    mine = {**base, "a": v("mine"), "c": v("mine", "2026-01-02"), "new": v("n")}
    theirs = {"a": v("x"), "b": v("theirs"), "c": v("theirs", "2026-01-03"), "online": v("o")}
    out, taken, conflicts = S.merge_entries(base, mine, theirs)
    assert out == {"a": v("mine"), "b": v("theirs"), "c": v("theirs", "2026-01-03"), "new": v("n"), "online": v("o")}
    assert set(taken) == {"b", "c", "gone", "online"} and conflicts == ["c"]
    out, taken, conflicts = S.merge_entries(base, {**base, "c": v("mine", "2026-01-04")}, theirs)
    assert out["c"]["verdict"] == "mine" and conflicts == ["c"] and "c" not in taken


def test_a_log_keeps_both_sides_lines_once():
    line = lambda i: {"id": i, "at": i}                                    # noqa: E731
    name = "_proposals/changes.json"
    out, _, _ = S.merge_doc(name, {}, {"decisions": {"a": 1}, "history": [line("1"), line("3")]}, {"decisions": {"b": 2}, "history": [line("1"), line("2")]})
    assert out == {"decisions": {"a": 1, "b": 2}, "history": [line("1"), line("2"), line("3")]}


def test_a_full_exchange(tmp_path):
    store.write_json(D, {"a": v("x")})
    store.write_bytes("_evals/grades/r.md", b"x")
    store.write_bytes("_gold/c2c-cache/big.json", b"{}")
    S.bundle(tmp_path / "1.tgz")
    S.settle()
    names = tarfile.open(tmp_path / "1.tgz").getnames()
    assert D in names and "_evals/grades/r.md" in names and not any("cache" in n for n in names)
    online = tmp_path / "online" / D
    online.parent.mkdir(parents=True)
    online.write_text(json.dumps({"a": v("x"), "b": v("online")}))
    store.write_json(D, {"a": v("here")})                                   # decided here meanwhile
    report = S.merge(tmp_path / "online")
    assert store.read_json(D) == {"a": v("here"), "b": v("online")} and report[D] == {"from online": ["b"], "decided on both": []}
    S.merge(tmp_path / "online")                                             # again: nothing changes
    assert store.read_json(D) == {"a": v("here"), "b": v("online")}

"""Speed of the read actions behind the screens, and the store's read cache.

The second, cheaper layer under test_ui_speed.py: each read action a screen change uses is
called on a made-up research of realistic size (research/tests/uidata.py) and must stay
under a wall-time budget (generous: several times the time measured on 2026-12-11, best of
three) and under a bound on how many files it asks the store for, the stable signal.

The cache tests: a cached value is never served once the file changed on disk, whoever
changed it and however. Run the tracking script for numbers: python -m research.perf
"""
import json
import os
import re
import time
from pathlib import Path

import pytest

from research import perf
from research.core import store
from research.core.schemas import SchemaError, validate_parsed
from research.tests import uidata

WEB = Path(__file__).resolve().parents[1] / "web"

# action: (budget ms, most store reads, most exists checks). Measured 2026-12-11 on the made-up
# research: inbox.list 69 ms / 841 reads, match.list 79 / 443, web.drafts 18 / 152.
BUDGET = {
    "research.list": (150, 10, 10), "research.status": (150, 10, 20), "brief.get": (100, 2, 2),
    "inbox.list": (500, 1300, 1500), "inbox.stamp": (200, 0, 0), "web.overview": (100, 2, 100),
    "web.gates": (150, 20, 40), "web.usage": (100, 2, 2), "roster.get": (100, 6, 6), "leads.list": (100, 4, 4), "leads.unread": (100, 10, 10),
    "names.list": (100, 4, 4), "routesearch.list": (150, 10, 150), "sitelabels.list": (200, 30, 40),
    "capture.plan": (100, 12, 12), "capture.status": (150, 160, 6), "roster.outside": (100, 3, 3), "roster.databases": (100, 6, 6),
    "match.list": (500, 700, 400), "web.drafts": (250, 250, 1000), "web.audit": (150, 100, 6),
    "web.published_map": (150, 100, 10), "review.get": (150, 20, 50), "verify.get": (200, 600, 320),
}


@pytest.fixture
def research(tmp_path_factory, monkeypatch):
    data, info = uidata.built(tmp_path_factory)
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(data))
    from research import search
    monkeypatch.setattr(search, "ROBOTS_FETCH", lambda url: (404, ""))   # no network
    store.set_backend(store.DiskBackend())
    return info


def test_read_actions_stay_fast_and_read_few_files(research):
    rid, crag, route = research["rid"], research["crag"], research["route"]
    store.set_backend(perf.ReadOnly(store.get_backend()))    # a write here is a failure
    params = dict(perf.read_actions(rid, crag, route))
    params["inbox.stamp"] = {"research_id": rid}
    rows, slow = [], []
    for name, (ms, reads, exists) in BUDGET.items():
        with perf.Counter() as c:
            perf.call_read(name, params[name])
        best = min(_timed(name, params[name]) for _ in range(3))
        rows.append(f"{name:20s} {best:6.1f} ms  reads {c.n['reads']:4d}  exists {c.n['exists']:4d}")
        assert c.n["reads"] <= reads, f"{name} asked for {c.n['reads']} files, the bound is {reads}"
        assert c.n["exists"] <= exists, f"{name} made {c.n['exists']} exists checks, the bound is {exists}"
        if best > ms:
            slow.append(f"{name}: {best:.0f} ms, budget {ms} ms")
    print("\n" + "\n".join(rows))
    assert not slow, slow


def _timed(name, params):
    t = time.perf_counter()
    perf.call_read(name, params)
    return (time.perf_counter() - t) * 1000


def test_home_counts_every_research_in_one_call(research):
    from research.core import actions
    a = {"kind": "human", "name": "tester"}
    one = actions.dispatch("inbox.list", a, research_id=research["rid"])
    got = actions.dispatch("inbox.counts", a)["counts"][research["rid"]]
    assert got["kinds_here"] == sum(1 for i in one["waiting_for_human"] if i["scope"] != "all researches")
    assert got["kinds_blocking"] == sum(1 for i in one["waiting_for_human"] if i.get("blocks") is not False)
    assert got["waiting_here"] == one["waiting_here"]


def test_actions_the_browser_treats_as_reads_never_write(research):
    """api.js lists the actions that cannot change the shell's counts; each one is called
    with a store that refuses writes. A write found here would show old counts as fresh."""
    reads = set(re.findall(r"'([a-z_]+\.[a-z_]+)'", (WEB / "js/api.js").read_text().split("const READS")[1].split("]);")[0]))
    rid, crag, route = research["rid"], research["crag"], research["route"]
    r, cr = {"research_id": rid}, {"research_id": rid, "crag": crag, "route": route}
    known = dict(perf.read_actions(rid, crag, route))
    store.set_backend(perf.ReadOnly(store.get_backend()))
    from research.stages import publish
    pub_key = publish.record_key(rid, *research["published"][0])
    cap = next(k for k in store.list_keys(f"research/{rid}/capture") if k.endswith(".html"))
    extra = {"inbox.counts": {}, "inbox.stamp": r, "web.records": r, "web.published": cr, "web.stage_runs": r,
             "web.stage_plan": {**r, "stage": "extract.run"}, "web.capture": {**r, "key": cap},
             "web.pictures": {**r, "key": cap}, "lineage.trace": {"key": pub_key, "field": "name"},
             "routesearch.plan": r, "training.agent": {"name": "descent"}, "training.facts_list": {},
             "training.pages_list": {}, "training.grades_list": {}, "training.prose_list": {}, "disputes.list": {},
             "vocabulary.list": {}, "changes.list": {}, "corrections.list": {}, "models.status": {}, "debug.calls": {}, "debug.log": r,
             "supervisor.list": {}, "supervisor.get": {"chat_id": "0123456789ab"}}
    # these reach outside (a geocoder, the network) or need a file the made-up research lacks
    skip = {"brief.lookup", "web.geocode", "web.picture", "routesearch.get", "disputes.picture", "debug.call"}
    unchecked = reads - skip - set(known) - set(extra)
    assert not unchecked, f"add params for {sorted(unchecked)}"
    for name in sorted(reads - skip):
        try:
            perf.call_read(name, known.get(name, extra.get(name)))
        except PermissionError as e:
            pytest.fail(f"{name} is listed as a read in api.js but writes: {e}")
    # publish.route only reads with check=true (api.js treats it so)
    perf.call_read("publish.route", {**cr, "check": True})


# -- the store's read cache ---------------------------------------------------------------

def _age(path, seconds=60):
    """Make a file look written a while ago (its mtime): its ctime stays now."""
    t = time.time() - seconds
    os.utime(path, (t, t))


def test_cached_json_follows_every_change_on_disk(data_dir, monkeypatch):
    monkeypatch.setattr(store, "SETTLED_S", 0.0)   # cache at once, to test what invalidates it
    key = "x/doc.json"
    store.write_json(key, {"v": 1})
    path = store.root() / key
    assert store.read_json(key) == {"v": 1}
    d0 = store.counts["disk"]
    assert store.read_json(key) == {"v": 1} and store.counts["disk"] == d0      # served from memory
    store.write_json(key, {"v": 2})                                              # tmp + rename: a new inode
    assert store.read_json(key) == {"v": 2}
    path.write_text(json.dumps({"v": 3}))                                        # in place, by another program
    assert store.read_json(key) == {"v": 3}
    st = path.stat()
    path.write_text(json.dumps({"v": 4}))                                        # same size, mtime put back
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert store.read_json(key) == {"v": 4}                                      # ctime still moved
    path.unlink()
    with pytest.raises(KeyError):
        store.read_json(key)


def test_cached_json_is_a_private_copy(data_dir, monkeypatch):
    monkeypatch.setattr(store, "SETTLED_S", 0.0)
    store.write_json("x/a.json", {"list": [1], "d": {"k": "v"}})
    a = store.read_json("x/a.json")
    a["list"].append(2)
    a["d"]["k"] = "changed"
    assert store.read_json("x/a.json") == {"list": [1], "d": {"k": "v"}}


def test_a_file_still_changing_is_never_cached(data_dir):
    store.write_json("x/new.json", {"v": 1})       # written now: not settled
    store.read_json("x/new.json")
    d0 = store.counts["disk"]
    store.read_json("x/new.json")
    assert store.counts["disk"] == d0 + 1           # read from disk again


def test_derived_values_follow_the_file(data_dir, monkeypatch):
    monkeypatch.setattr(store, "SETTLED_S", 0.0)
    from research.core import lineage
    store.write_json("x/r.json", {"lineage": {"gate": "ungated", "derived_from": []}})
    assert lineage.read("x/r.json")["gate"] == "ungated"
    store.write_json("x/r.json", {"lineage": {"derived_from": []}})
    assert "gate" not in lineage.read("x/r.json")


def test_tree_stamp_changes_with_a_new_or_replaced_file(data_dir):
    store.write_json("research/a/b/c-1/brief.json", {"v": 1})
    s0 = store.tree_stamp(["research/a/b/c-1"])
    store.write_json("research/a/b/c-1/leads.json", {"leads": []})
    s1 = store.tree_stamp(["research/a/b/c-1"])
    assert s1 != s0
    time.sleep(0.01)
    store.write_json("research/a/b/c-1/leads.json", {"leads": [1]})          # replaced: the folder changes
    assert store.tree_stamp(["research/a/b/c-1"]) != s1
    store.append_jsonl("research/a/b/c-1/log.jsonl", {"read": 1})            # a new file: seen
    s3 = store.tree_stamp(["research/a/b/c-1"])
    store.append_jsonl("research/a/b/c-1/log.jsonl", {"read": 2})            # the action log growing: left out
    assert store.tree_stamp(["research/a/b/c-1"]) == s3
    store.append_jsonl("research/a/b/c-1/names.jsonl", {"n": 1})
    s4 = store.tree_stamp(["research/a/b/c-1"])
    store.append_jsonl("research/a/b/c-1/names.jsonl", {"n": 2})             # any other .jsonl growing: seen
    assert store.tree_stamp(["research/a/b/c-1"]) != s4


def test_list_keys_with_a_depth(data_dir):
    for k in ("research/a/b/c-1/brief.json", "research/a/b/c-1/capture/s/x.json", "research/top.json"):
        store.write_json(k, {})
    assert store.list_keys("research", max_depth=3) == ["research/a/b/c-1/brief.json", "research/top.json"]
    assert store.list_keys("research") == sorted(["research/a/b/c-1/brief.json", "research/a/b/c-1/capture/s/x.json", "research/top.json"])


def test_a_passed_schema_check_is_remembered_a_failure_never(data_dir):
    from research.core.schemas import schema
    kind = "brief"
    bad = {"not": "a brief"}
    for _ in range(2):
        with pytest.raises(SchemaError):
            validate_parsed(kind, bad)
    assert schema(kind)    # the schema is read from its file each time: a changed schema is a new key

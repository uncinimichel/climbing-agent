"""Per-source rules of the eval harness: per-source reporting, gate on the worst source,
share cap, held-out sources (research/core/evalkit.py)."""
import json

import pytest

from research.core import evalkit, store


def rows(source, n, score, metric="acc", hard=False, kind="database"):
    return [{"id": f"{source}-{i}", "source": source, "kind": kind, "metrics": {metric: score}, "hard_fail": hard}
            for i in range(n)]


def test_passes_on_average_but_fails_on_one_source_is_a_fail():
    # 60 easy items at 1.0 + 20 hard ones at 0.5: overall 0.875 >= 0.85, but "b" fails
    r = evalkit.judge(rows("a", 60, 1.0) + rows("b", 20, 0.5) + rows("c", 20, 1.0), {"acc": 0.85})
    assert r["metrics"]["acc"] >= 0.85
    assert r["status"] == "fail" and not r["passed"]
    assert r["by_source"]["b"]["verdict"] == "fail" and r["by_source"]["a"]["verdict"] == "pass"
    assert any("acc on source b" in x for x in r["reasons"])


def test_single_source_set_cannot_open_a_gate():
    r = evalkit.judge(rows("camptocamp", 100, 1.0), {"acc": 0.9})
    assert r["dominated_by"] == "camptocamp" and r["status"] == "fail"
    # zero-tolerance marks only: still one site, still closed
    r = evalkit.judge(rows("camptocamp", 100, 1.0, "rule"), {"rule": 1.0})
    assert r["status"] == "fail" and r["dominated_by"] == "camptocamp"


def test_dominated_set_passes_when_two_sources_pass_on_their_own():
    r = evalkit.judge(rows("a", 60, 1.0) + rows("b", 20, 0.95) + rows("tiny", 5, 0.0), {"acc": 0.9})
    assert r["dominated_by"] == "a"
    assert r["by_source"]["tiny"]["verdict"] == evalkit.TOO_FEW
    assert r["status"] == "pass", r["reasons"]
    # the second source too small to judge: only one source passes -> closed
    r = evalkit.judge(rows("a", 60, 1.0) + rows("b", 10, 1.0), {"acc": 0.9})
    assert r["status"] == "fail" and r["by_source"]["b"]["verdict"] == evalkit.TOO_FEW


def test_balanced_sources_without_domination():
    r = evalkit.judge(rows("a", 20, 1.0) + rows("b", 20, 1.0) + rows("c", 20, 0.9), {"acc": 0.9})
    assert r["dominated_by"] is None and r["status"] == "pass"


def test_zero_tolerance_applies_to_every_item_regardless_of_size():
    base = rows("a", 20, 1.0, "rule") + rows("b", 20, 1.0, "rule")
    r = evalkit.judge(base + rows("tiny", 1, 0.0, "rule"), {"rule": 1.0})
    assert r["status"] == "fail"
    r = evalkit.judge(base + rows("tiny", 1, 1.0, "rule", hard=True), {"rule": 1.0})
    assert r["status"] == "fail" and r["hard_fails"] == ["tiny-0"]
    assert evalkit.judge(base + rows("tiny", 1, 1.0, "rule"), {"rule": 1.0})["status"] == "pass"


def test_a_mark_no_source_can_judge_is_not_met_and_n_is_configurable():
    few = rows("a", 5, 1.0) + rows("b", 5, 1.0)
    r = evalkit.judge(few, {"acc": 0.9})
    assert r["status"] == "fail" and any("no source" in x for x in r["reasons"])
    assert evalkit.judge(few, {"acc": 0.9}, min_items=5)["status"] == "pass"


def test_missing_source_is_unknown():
    assert evalkit.source_of({"id": "x"}) == "unknown"
    assert evalkit.source_of({"id": "x", "source": {"site": "c2c"}}) == "unknown"
    assert evalkit.source_of({"id": "x", "source": "thecrag"}) == "thecrag"


def test_kind_failing_fails_even_when_every_source_passes():
    # each source passes, but its blog pages are bad and together reach N
    r = evalkit.judge(rows("a", 30, 1.0) + rows("b", 30, 1.0) + rows("a2", 10, 0.5, kind="blog")
                      + rows("b2", 10, 0.5, kind="blog") + rows("c", 30, 1.0), {"acc": 0.9}, min_items=15)
    assert r["by_kind"]["blog"]["verdict"] == "fail" and r["status"] == "fail"
    assert any("acc on kind blog" in x for x in r["reasons"])


def test_one_site_kind_is_not_covered_and_cannot_open_alone():
    r = evalkit.judge(rows("a", 30, 1.0, kind="database") + rows("b", 30, 1.0, kind="blog")
                      + rows("c", 30, 1.0, kind="guidebook"), {"acc": 0.9})
    assert all(not b["covered"] and b["note"] == evalkit.ONE_SITE for b in r["by_kind"].values())
    assert r["dominated_by"] is None and r["status"] == "fail"
    assert any("no kind is covered" in x for x in r["reasons"])
    r = evalkit.judge(rows("a", 30, 1.0) + rows("b", 30, 1.0) + rows("c", 30, 1.0, kind="blog"), {"acc": 0.9})
    assert r["by_kind"]["database"]["covered"] and r["status"] == "pass"
    # "unknown" is never a covered kind
    r = evalkit.judge(rows("a", 30, 1.0, kind="unknown") + rows("b", 30, 1.0, kind="unknown"), {"acc": 0.9})
    assert r["status"] == "fail" and not r["by_kind"]["unknown"]["covered"]


def test_held_out_source_is_named_per_kind():
    r = evalkit.judge(rows("a", 30, 1.0) + rows("b", 30, 1.0), {"acc": 0.9}, holdout=["b"])
    assert r["by_kind"]["database"]["held_out"] == ["b"]


def test_labels_and_domains(tmp_path):
    assert evalkit.labels({"id": "x"}) == {"source": "unknown", "kind": "unknown", "domain": None}
    assert evalkit.labels({"id": "x", "kind": "novel"})["kind"] == "unknown"
    assert evalkit.registrable_domain("https://www.camptocamp.org/routes/1/fr") == "camptocamp.org"
    assert evalkit.registrable_domain("https://pacobonati.blogspot.com/2019/x.html") == "blogspot.com"
    assert evalkit.registrable_domain("https://www.mountain-journeys.co.uk/a") == "mountain-journeys.co.uk"
    assert evalkit.registrable_domain(None) is None and evalkit.registrable_domain("/local/path.jpg") is None
    assert evalkit.domain_kind("camptocamp.org") == "unknown"   # no table yet
    store.write_json(evalkit.DOMAIN_KINDS, {"domains": {"camptocamp.org": "database", "blogspot.com": "blog"}})
    assert evalkit.domain_kind("camptocamp.org") == "database"
    assert evalkit.domain_kind("blogspot.com") == "blog"
    assert evalkit.domain_kind("elsewhere.net") == "unknown"


# -- through run_eval: report file, returned dict, holdout ----------------------------------

@pytest.fixture
def agent_dir(tmp_path):
    root = tmp_path / "agents"
    d = root / "echo"
    d.mkdir(parents=True)
    (d / "prompt.md").write_text("{{input}} {{output_schema}}")
    (d / "input.schema.json").write_text("{}")
    (d / "output.schema.json").write_text("{}")
    items = []
    for src, n in (("big", 40), ("mid", 20), ("small", 3), (None, 2)):
        for i in range(n):
            it = {"id": f"{src}-{i}", "input": {"n": i, "src": src}, "expected": i}
            if src:
                it.update(source=src, kind="database", domain=f"{src}.org")
            items.append(it)
    for i in (1, 2):
        items.append({"id": f"held-{i}", "input": {"n": i, "src": "held"}, "expected": i, "source": "held",
                      "kind": "blog", "domain": "held.blogspot.com"})
    (tmp_path / "i.jsonl").write_text("".join(json.dumps(x) + "\n" for x in items))
    ids = [x["id"] for x in items]
    # the split file puts held-1 in dev: the holdout must override it
    (tmp_path / "s.json").write_text(json.dumps({"dev": ["held-1", "big-0"],
                                                 "test": [i for i in ids if i not in ("held-1", "big-0")]}))
    (d / "agent.json").write_text(json.dumps({"name": "echo", "model": "m", "pass_marks": {"ok": 0.9},
                                              "holdout_sources": ["held"],
                                              "gold": {"items": str(tmp_path / "i.jsonl"),
                                                       "split": str(tmp_path / "s.json")}}))
    return root


def test_run_eval_reports_every_source(agent_dir):
    def score(e, o):
        return {"ok": 1.0 if o != "wrong" else 0.0}
    r = evalkit.run_eval("echo", score, fn=lambda i: "wrong" if i["src"] == "small" else i["n"],
                         agents_dir=agent_dir)
    bs = r["by_source"]
    assert {s: b["n"] for s, b in bs.items()} == {"big": 39, "mid": 20, "small": 3, "unknown": 2, "held": 2}
    assert bs["small"]["metrics"] == {"ok": 0.0} and bs["small"]["verdict"] == evalkit.TOO_FEW
    assert r["dominated_by"] == "big" and r["status"] == "pass", r["reasons"]
    text = store.read_bytes(r["report"]).decode()
    assert "WARNING: one source dominates: big" in text and "| small | 3 |" in text
    assert "too few items to judge" in text and "**pass**" in text
    assert r["by_kind"]["database"]["covered"] and r["by_kind"]["blog"]["held_out"] == ["held"]
    assert r["by_kind"]["blog"]["note"] == evalkit.ONE_SITE and "| blog | 2 | held | one site only" in text
    assert {x["source"] for x in store.read_jsonl(r["items_file"])} == set(bs)
    # rescoring the stored results gives the same verdict without calling anything
    rs = evalkit.rescore("echo", r["items_file"], agents_dir=agent_dir)
    assert rs["status"] == "pass" and rs["by_source"]["big"]["n"] == 39 and rs["rescored_from"] == r["items_file"]
    assert "rescored from" in store.read_bytes(rs["report"]).decode()


def test_held_out_source_never_appears_in_dev(agent_dir):
    dev = evalkit.load_gold("echo", agents_dir=agent_dir)
    assert [x["id"] for x in dev] == ["big-0"]
    assert all(evalkit.source_of(x) != "held" for x in dev)
    seen = []
    evalkit.run_eval("echo", lambda e, o: {"ok": 1.0}, split="dev",
                     fn=lambda i: seen.append(i["src"]) or i["n"], agents_dir=agent_dir)
    assert "held" not in seen
    seen.clear()
    evalkit.run_eval("echo", lambda e, o: {"ok": 1.0}, fn=lambda i: seen.append(i["src"]) or i["n"],
                     agents_dir=agent_dir)
    assert seen.count("held") == 2


def test_measured_reads_the_latest_test_report(agent_dir):
    assert evalkit.measured("echo", agents_dir=agent_dir) == {"domains": {}, "kinds": {}}
    evalkit.run_eval("echo", lambda e, o: {"ok": 1.0 if o != "wrong" else 0.0},
                     fn=lambda i: "wrong" if i["src"] == "mid" and i["n"] < 5 else i["n"], agents_dir=agent_dir)
    m = evalkit.measured("echo", agents_dir=agent_dir)
    assert m["domains"]["big.org"] == {"n": 39, "kind": "database", "measured": True, "passed": True}
    assert m["domains"]["mid.org"] == {"n": 20, "kind": "database", "measured": True, "passed": False}
    assert m["domains"]["small.org"]["measured"] is False and m["domains"]["small.org"]["passed"] is False
    assert None not in m["domains"]                       # items without a domain are not listed
    assert m["kinds"]["database"] == {"n": 62, "sources": ["big", "mid", "small"], "covered": True, "passed": True}  # 57/62
    assert m["kinds"]["blog"]["covered"] is False
    assert evalkit.measured("echo", agents_dir=agent_dir) is m   # cached per report


def test_held_out_pages_already_read_are_tuning_pages(agent_dir):
    """A held-out page somebody has read is no longer unseen: agent.json "holdout_seen"
    makes it a tuning item and keeps it out of the test, whatever the split file says."""
    cfg_p = agent_dir / "echo" / "agent.json"
    cfg = json.loads(cfg_p.read_text())
    assert "held-2" not in {i["id"] for i in evalkit.load_gold("echo", agents_dir=agent_dir)}
    cfg_p.write_text(json.dumps({**cfg, "holdout_seen": ["held-2"]}))
    dev = {i["id"] for i in evalkit.load_gold("echo", agents_dir=agent_dir)}
    test = {i["id"] for i in evalkit._load("echo", "test", agent_dir)}
    assert "held-2" in dev and "held-2" not in test
    assert "held-1" in test and "held-1" not in dev        # the unread held-out page stays test-only


def test_only_the_builders_debugging_pages_are_marked_as_read():
    """Nobody widens the list quietly: an agent's "holdout_seen" holds only the pages the
    multi-pitch.com gold builder was debugged on."""
    from research.agents.extraction import gold_multipitch as MP
    from research.core import agents
    for name in ("extraction", "description", "grades", "sizes", "descent", "approach", "protection"):
        cfg = agents.load(name)["config"]
        assert "multi-pitch" in cfg["holdout_sources"]
        assert set(cfg["holdout_seen"]) == set(MP.DEBUGGED)


def test_a_no_mistake_mark_nobody_reported_fails_unless_it_only_judges_what_was_returned():
    """Michel, 2026-12-06: "coordinates backed" is met when the agent returned no
    coordinates; any other no-mistake mark that was never measured stays not met."""
    marks = {"acc": 0.9, "coordinates_backed": 1.0, "no_invented": 1.0}
    rs = [{"id": f"{s}-{i}", "source": s, "kind": "database", "metrics": {"acc": 1.0}, "hard_fail": False}
          for s in ("a", "b") for i in range(30)]
    plain = evalkit.judge(rs, marks, max_share=0.6)
    assert any("coordinates_backed" in r for r in plain["reasons"]) and any("no_invented" in r for r in plain["reasons"])
    eased = evalkit.judge(rs, marks, max_share=0.6, met_when_unreported=["coordinates_backed"])
    assert not any("coordinates_backed" in r for r in eased["reasons"]) and any("no_invented" in r for r in eased["reasons"])
    rs[0]["metrics"]["coordinates_backed"] = 0.0             # one coordinate returned that the page does not print
    assert any("coordinates_backed" in r for r in evalkit.judge(rs, marks, max_share=0.6, met_when_unreported=["coordinates_backed"])["reasons"])

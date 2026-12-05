"""Citation audit: the gold set, the scorer and audit.run with a fake agent. Invented text only."""
import json

import pytest

from research.core import actions, agents, evalkit, lineage, store
from research.core.schemas import errors
from research.stages import audit
from research.tests.conftest import AGENT, pass_gate

RID = "italy/veneto/fake-tower-cd34"
TEXT = ("Title: Fake Tower\n\nThe Spigolo Inventato (V+, 320 m, 9 pitches) follows the arete. "
        "Pitch 4 is 40 m of VI-. Descent: abseil 4 times (25 m, 30 m, 30 m, 20 m) to the Forcella Nulla. "
        "Link-up: Spigolo Inventato + Diedro Fasullo, 600 m.\n")


def _gold():
    a = agents.load("audit")
    items = [json.loads(x) for x in (a["dir"] / "gold/items.jsonl").read_text().splitlines() if x.strip()]
    split = json.loads((a["dir"] / "gold/split.json").read_text())
    return a, items, split


def test_gold_set_shape():
    a, items, split = _gold()
    assert len(items) >= 24 and len({i["id"] for i in items}) == len(items)
    assert not set(split["dev"]) & set(split["test"]) and set(split["dev"]) | set(split["test"]) == {i["id"] for i in items}
    for half in ("dev", "test"):
        got = {i["expected"]["verdict"] for i in items if i["id"] in split[half]}
        assert got == {"supported", "wrong_route", "wrong_field", "not_supported"}, half
        assert any(i["expected"]["descent"] for i in items if i["id"] in split[half])
    for i in items:
        assert not errors(a["input_schema"], i["input"]), i["id"]
        assert i["expected"]["descent"] == i["input"]["descent"]
    assert "provisional" in a["config"]["pass_marks_status"]


def test_scorer():
    from importlib import util
    spec = util.spec_from_file_location("audit_scorer", agents.load("audit")["dir"] / "scorer.py")
    mod = util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.score({"verdict": "wrong_field", "descent": False}, {"verdict": "wrong_field"}) == \
        {"accuracy": 1.0, "flag_recall": 1.0, "hard_fail": False}
    assert mod.score({"verdict": "wrong_route", "descent": False}, {"verdict": "not_supported"})["flag_recall"] == 1.0
    m = mod.score({"verdict": "not_supported", "descent": True}, {"verdict": "supported"})
    assert m["hard_fail"] and m["accuracy"] == 0.0
    assert "flag_recall" not in mod.score({"verdict": "supported", "descent": True}, {"verdict": "supported"})


def test_eval_harness_runs_on_the_tracked_gold():
    def call(prompt, model, tools):
        return json.dumps({"verdict": "supported", "reason": "fake"})
    from importlib import util
    spec = util.spec_from_file_location("audit_scorer", agents.load("audit")["dir"] / "scorer.py")
    mod = util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    r = evalkit.run_eval("audit", mod.score, split="dev", call=call)
    assert r["n"] == len(_gold()[2]["dev"]) and r["status"] == "fail" and r["hard_fails"]


def _research():
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID})
    run = lineage.start_run(RID, "capture", AGENT)
    kw = dict(research_id=RID, run=run, stage="capture", actor=AGENT)
    raw = lineage.write_bytes(f"research/{RID}/capture/x/aaaaaaaaaaaaaaaa.html", b"<p>raw</p>", **kw)
    tk = lineage.write_bytes(f"research/{RID}/capture/x/aaaaaaaaaaaaaaaa.clean.txt", TEXT.encode(), derived_from=[raw], **kw)
    store.write_json(f"research/{RID}/capture/x/aaaaaaaaaaaaaaaa.capture.json",
                     {"capture_id": "aaaaaaaaaaaaaaaa", "source": "x", "url": "https://x.example/", "status": "ok",
                      "content_type": "text/html", "raw_key": raw, "text_key": tk, "text_status": "extracted"})

    def F(v, q):
        return {"value": v, "as_written": q, "evidence": [{"capture": raw, "quote": q}]}
    from research.core.schemas import validate
    from research.tests.test_match import rec as base
    rec = base("x", "Spigolo Inventato", crag="Fake Tower", lang="en")
    rec.update(source_url="https://x.example/", capture=raw,
               name=F("Spigolo Inventato", "The Spigolo Inventato"), crag=F("Fake Tower", "Fake Tower"),
               grade=F({"value": "V+", "system": None}, "The Spigolo Inventato (V+, 320 m, 9 pitches)"),
               length=F({"value": 600, "unit": "m"}, "Spigolo Inventato + Diedro Fasullo, 600 m"),
               pitch_count=F(9, "The Spigolo Inventato (V+, 320 m, 9 pitches)"),
               descent={"method": F("abseil", "abseil 4 times"), "text": None, "steps": [],
                        "abseil_count": F(4, "abseil 4 times (25 m, 30 m, 30 m, 20 m)"), "abseils": [],
                        "rope_length": None, "pictures": [], "map_features": []})
    validate("native-record", rec)
    key = store.write_json(f"research/{RID}/extract/x/spigolo-inventato.json", rec)
    return key, rec


def fake_auditor():
    def call(prompt, model, tools):
        inp = json.loads(prompt.split("## Input", 1)[1].split("```json", 1)[1].split("```", 1)[0])
        call.seen.append(inp)
        v = "wrong_route" if "600" in inp["value"] else "supported"
        return json.dumps({"verdict": v, "reason": "fake reason"})
    call.seen = []
    return call


def test_audit_run_samples_descent_writes_results_and_changes_nothing(monkeypatch):
    key, rec = _research()
    before = store.read_bytes(key)
    monkeypatch.setattr(audit, "CALL", fake_auditor())
    with pytest.raises(Exception):  # gated: the audit agent has no passing test-split eval here
        actions.dispatch("audit.run", AGENT, research_id=RID, n=3)
    r = actions.dispatch("audit.run", AGENT, research_id=RID, n=3, ungated=True)
    seen = audit.CALL.seen
    assert r["agent_calls"] == 3 and len(seen) == 3
    assert {s["field"] for s in seen} >= {"descent: method", "descent: abseil_count"}   # descent always audited
    assert all(s["descent"] == s["field"].startswith("descent") for s in seen)
    assert all("Forcella Nulla" in s["window"] or "Spigolo" in s["window"] for s in seen)
    doc = store.read_json(r["key"])
    assert doc["lineage"]["gate"] == "ungated" and key in doc["lineage"]["derived_from"]
    assert doc["lineage"]["actor"] == AGENT
    assert store.read_bytes(key) == before                                           # records untouched
    # same seed, same sample
    monkeypatch.setattr(audit, "CALL", fake_auditor())
    actions.dispatch("audit.run", AGENT, research_id=RID, n=3, ungated=True)
    assert [s["field"] for s in audit.CALL.seen] == [s["field"] for s in seen]


def test_findings_are_the_latest_runs_non_supported_items(monkeypatch):
    _research()
    pass_gate("audit")
    monkeypatch.setattr(audit, "CALL", fake_auditor())
    r = actions.dispatch("audit.run", AGENT, research_id=RID, n=10)
    f = audit.findings(RID)
    assert [x["field"] for x in f] == ["length"] and f[0]["verdict"] == "wrong_route"
    assert r["findings"] == 1 and r["gate"] is None


def test_window_centres_a_repeated_quote_on_the_route():
    text = "Route A grade 6b+ and more text here. " + "x " * 400 + "Route B grade 6b+ end."
    w = audit.window(text, "6b+", size=30, near="Route B")
    assert "Route B" in w and "Route A" not in w
    assert "Route A" in audit.window(text, "6b+", size=30)


def test_inbox_counts_open_audit_findings(monkeypatch):
    _research()
    pass_gate("audit")
    monkeypatch.setattr(audit, "CALL", fake_auditor())
    actions.dispatch("audit.run", AGENT, research_id=RID, n=10)
    items = actions.dispatch("inbox.list", AGENT, research_id=RID)["waiting_for_human"]
    a = [i for i in items if i["kind"] == "audit_findings"]
    assert a and a[0]["count"] == 1 and a[0]["verdicts"] == {"wrong_route": 1} and a[0]["who"] == "human"


def test_every_field_has_a_meaning_or_is_skipped():
    m, skip = audit.meaning("pitches[3].grade", {})
    assert "that one pitch" in m and skip is None
    assert audit.meaning("descent.stations[0]", {})[0].startswith("the source says abseil stations")
    m = audit.meaning("descent.methods[1]", {"tag": {"value": "abseil", "by": "keyword", "keyword": "doppia"}})[0]
    assert "keyword 'doppia'" in m and "not negated" in m
    m = audit.meaning("other_stated[2]", {"key": "elevation_max"})[0]
    assert "`elevation_max`" in m and "altitude" in m
    assert audit.meaning("other_stated[0]", {"key": "type"}) == (None, "metadata")
    assert audit.meaning("other_stated[0]", {"key": "wikimedia_commons:2:path"}) == (None, "metadata")
    assert audit.meaning("other_stated[0]", {"key": "mystery_key"}) == (None, "no_meaning")
    assert audit.meaning("other_stated[0]", {"key": "mystery_key", "label": "a stated thing"})[0]
    assert audit.meaning("brand_new_field", {}) == (None, "no_meaning")


def test_unknown_fields_are_never_sent(monkeypatch):
    key, rec = _research()
    rec = store.read_json(key)
    rec["other_stated"] = [
        {"key": "type", "value": "site", "as_written": "site",
         "evidence": [{"capture": rec["capture"], "quote": "Fake Tower"}]},
        {"key": "mystery_key", "value": "x", "as_written": "x",
         "evidence": [{"capture": rec["capture"], "quote": "Fake Tower"}]}]
    store.write_json(key, rec)
    monkeypatch.setattr(audit, "CALL", fake_auditor())
    r = actions.dispatch("audit.run", AGENT, research_id=RID, n=40, ungated=True)
    assert r["skipped"] == {"no_meaning": 1, "metadata": 1}
    assert all(s["meaning"] for s in audit.CALL.seen)
    assert not any(s["field"].startswith("other_stated") for s in audit.CALL.seen)
    doc = store.read_json(r["key"])
    assert doc["no_meaning_fields"] == ["other_stated[] key=mystery_key"]


def test_planted_wrong_safety_numbers_are_in_the_gold_and_a_miss_is_a_hard_fail():
    import importlib.util
    from pathlib import Path
    d = Path(audit.__file__).resolve().parents[1] / "agents" / "audit"
    spec = importlib.util.spec_from_file_location("planted", d / "planted.py")
    planted = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(planted)
    items = planted.build()
    assert len(items) == 50 and sum(i["expected"]["planted"] for i in items) == 30
    assert all(i["input"]["quote"] in i["input"]["window"] and i["input"]["meaning"] for i in items)
    # every planted value is a number that really is in its quote: code's own check cannot catch it
    assert all(i["input"]["value"].split()[0] in i["input"]["quote"] for i in items)
    gold = {json.loads(x)["id"] for x in (d / "gold" / "items.jsonl").read_text().splitlines() if x.strip()}
    assert {i["id"] for i in items} <= gold
    spec = importlib.util.spec_from_file_location("audit_scorer", d / "scorer.py")
    sc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sc)
    miss = sc.score(items[4]["expected"], {"verdict": "supported", "reason": "x"})
    assert miss["planted_caught"] == 0.0 and miss["hard_fail"]
    caught = sc.score(items[4]["expected"], {"verdict": "not_supported", "reason": "x"})
    assert caught["planted_caught"] == 1.0 and not caught["hard_fail"] and caught["accuracy"] == 0.0
    assert "planted_caught" not in sc.score(items[0]["expected"], {"verdict": "supported", "reason": "x"})


def test_a_quote_that_names_another_pitch_or_abseil_is_caught_by_code():
    oc = audit.ordinal_clash
    assert "names abseil 3" in oc("descent.abseils[2].length", "Abseil 3: 30 m")
    assert oc("descent.abseils[3].length", "Abseil 3: 30 m") is None
    assert "names abseil 3" in oc("descent.abseils[2].length", "Dritte Abseilstelle 35 m")
    assert "names abseil 3" in oc("descent.abseils[2].length", "Tercer rápel 45 m")
    assert "names abseil 3" in oc("descent.abseils[1].length", "Terza doppia 20 m")
    assert "names pitch 4" in oc("pitches[2].length", "4. Seillänge 50 m") and "names pitch 4" in oc("pitches[2].length", "L4 : 35 m")
    assert oc("pitches[4].length", "pitch 4 is 30 m") is None and "names pitch 4" in oc("pitches[3].length", "pitch 4 is 30 m")
    assert oc("pitches[2].length", "a long pitch of 40 m") is None           # the quote names no number: left to the verifier
    assert oc("descent.rope_length", "Abseil 3: 30 m") is None and oc("descent.abseils[2].length", "3 abseils of 30 m") is None
    assert audit.plain_field("descent.abseils[2].length") == "descent: abseil number 2: length"
    assert audit.plain_field("pitches[4].grade") == "pitch number 4: grade" and audit.plain_field("descent.rope_length") == "descent: rope_length"

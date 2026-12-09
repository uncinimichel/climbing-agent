"""integration_eval: gold parsing, scoring, lead selection and reports on an invented climb.
No network, no model, no trusted record: every text here is made up."""
import json

import pytest

from research import integration_eval as ie
from research.core import agents, lineage, store

RID = "testland/hills/fake-crag-0a0a"
CAP = f"research/{RID}/capture/example-org/1111111111111111.html"

RECORD = {"climbData": {
    "id": 999, "routeName": "Gamma Ridge Zetakante", "cliff": "Zeta towers", "originalGrade": "V-",
    "gradeSys": "UIAA", "length": 120, "pitches": 3, "approachTime": 90, "abseil": True,
    "geoLocation": "45.0,10.0",
    "intro": "An invented ridge. Descent requires between 3 and 4 abseils depending on rope length. "
             "First ascent in 1901 by Anna Example and Bert Sample.",
    "approach": "<strong>Approach:</strong> Walk up the valley.<br><strong>Descent:</strong> "
                "With a pair of 60m ropes make a 30m abseil to the notch.",
    "pitchInfo": 'Intro text. <strong class="pitch-title">Pitch 1 –<span class="length">40m</span> '
                 '<span class="pitchGrade uiaa">IV</span></strong><br>Up the crack.'
                 '<strong class="pitch-title">Pitch 2 (1 of Main) –<span class="length">35m</span> '
                 '<span class="pitchGrade uiaa"></span></strong><br>Traverse.'
                 '<strong class="pitch-title">Pitch three is long</strong><br>Skipped: not a plain title.'},
    "topoData": {"title": "Zeta towers > Gamma Ridge Zetakante | VS 4c - 120m"}}


def field(value, quote, cap=CAP):
    return {"value": value, "as_written": str(quote), "evidence": [{"capture": cap, "quote": quote}]}


def rec(source, name, *, crag=None, grade=None, length=None, pitches=None, pitch_list=(), descent=None,
        approach_time=None, fa=None, url="https://example.org/r"):
    return {"source": source, "source_url": url, "source_route_id": None, "capture": CAP, "language": "en",
            "name": field(name, name), "crag": field(crag, crag) if crag else None, "sector": None,
            "grade": field(grade, grade["value"]) if grade else None,
            "length": field({"value": length, "unit": "m"}, f"{length} m") if length else None,
            "pitch_count": field(pitches, f"{pitches} pitches") if pitches else None,
            "pitches": list(pitch_list), "gear": None,
            "approach": ({"text": None, "time": field(approach_time, approach_time), "steps": [], "pictures": [],
                          "map_features": []} if approach_time else None),
            "parking": None, "descent": descent, "access_text": None, "restriction_text": None,
            "first_ascent": field(fa, fa) if fa else None, "description": None, "pictures": []}


def pitch(n, length=None, grade=None):
    return {"number": n, "length": field({"value": length, "unit": "m"}, f"{length}m") if length else None,
            "grade": field({"value": grade, "system": "UIAA"}, grade) if grade else None,
            "description": None, "pictures": []}


def descent(method="abseil", count=None, abseil_len=None, text="Abseil down the gully."):
    return {"method": field(method, text), "text": field(text, text), "steps": [],
            "abseil_count": field(count, f"{count} abseils") if count else None,
            "abseils": [{"number": 1, "length": field({"value": abseil_len, "unit": "m"}, f"{abseil_len} m"),
                         "anchor": None}] if abseil_len else [],
            "rope_length": None, "pictures": [], "map_features": []}


@pytest.fixture
def gold():
    return ie.build_gold(RECORD, alt_names=["Spigolo Gamma"])


def test_gold_facts_are_conservative(gold):
    by = {f["id"]: f for f in gold["facts"]}
    assert gold["names"] == ["Gamma Ridge Zetakante", "Spigolo Gamma"]
    assert by["grade"]["value"] == {"value": "V-", "system": "UIAA"}
    assert by["length"]["value"] == 120.0 and by["pitch_count"]["value"] == 3
    assert by["pitch.1.length"]["value"] == 40.0 and by["pitch.1.grade"]["value"]["value"] == "IV"
    assert by["pitch.2.length"]["alt_pitch"] == 1 and "pitch.2.grade" not in by   # no grade stated
    assert not any(k.startswith("pitch.3") for k in by)                              # not a plain title
    assert by["approach_time"]["value"] == 90.0
    assert by["first_ascent"]["value"].startswith("Anna Example")
    d = {f["id"]: f for f in gold["descent"]}
    assert d["descent.abseil_count.3-4"]["value"] == {"min": 3, "max": 4}
    assert d["descent.abseil_length.30"]["value"] == 30.0 and d["descent.rope_length.60"]["value"] == 60.0
    assert "abseil" in d["descent.method"]["value"]
    assert all(f["quote"] for f in gold["facts"] + gold["descent"])                  # every fact keeps its sentence


def test_minutes_ranges():
    assert ie.minutes_ranges("1,5-2 ore") == [(90.0, 120.0)]
    assert ie.minutes_ranges("1h30") == [(90, 90)]
    assert ie.minutes_ranges("gut 20 Minuten") == [(20.0, 20.0)]
    assert ie.minutes_ranges("a long way") == []


def test_score_verdicts_resolution_and_descent(gold):
    recs = {
        "a": rec("site-a", "Spigolo Gamma", crag="Torri Zeta", grade={"value": "V-", "system": "UIAA"},
                 length=120, pitches=4, pitch_list=[pitch(1, 40, "IV"), pitch(5, None, "V")],
                 descent=descent(count=3, abseil_len=30), approach_time="1h30"),
        "b": rec("site-b", "Gamma Ridge", crag="Other Hill", grade={"value": "5c", "system": "french"},
                 length=115, descent=descent(method="walk_off", text="Walk off to the east.")),
        "c": rec("site-c", "Delta Crack", crag="Zeta towers", url="https://example.org/gamma-ridge-and-delta-crack"),
        "d": rec("site-d", "Delta Crack", crag="Zeta towers"),
    }
    groups = [{"id": "g-1", "state": "proposed", "records": ["a", "c"], "score": 0.9},
              {"id": "g-2", "state": "single", "records": ["b"]},
              {"id": "g-3", "state": "single", "records": ["d"]}]
    out = ie.score(gold, recs, groups, other_names=["Delta Crack"])
    res = out["resolution"]
    assert res["by_name"] == ["a", "b"] and res["via_group"] == ["c"] and res["split"] is True
    v = {f["id"]: f for f in out["facts"]}
    assert v["route_name"]["verdict"] == "agreed"
    assert v["crag"]["verdict"] == "agreed"                       # Torri Zeta ~ Zeta towers
    assert v["grade"]["verdict"] == "agreed"
    assert v["length"]["verdict"] == "agreed"
    assert v["pitch_count"]["verdict"] == "conflict" and v["pitch_count"]["others"][0]["value"] == 4
    assert v["pitch.1.grade"]["verdict"] == "agreed"
    assert v["pitch.3.length"] if "pitch.3.length" in v else True
    assert v["approach_time"]["verdict"] == "agreed"
    assert v["first_ascent"]["verdict"] == "missing"
    near = [c for c in v["length"]["others"] if c["record"] == "b"]
    assert near and near[0]["near"] is True                       # 115 vs 120: conflict, but near
    d = {r["id"]: r for r in out["descent"]}
    assert d["descent.abseil_length.30"]["verdict"] == "agreed (exact number)"
    assert d["descent.abseil_count.3-4"]["verdict"] == "for a human"   # a range is never auto-judged
    assert d["descent.method"]["verdict"] == "for a human"
    assert d["descent.rope_length.60"]["verdict"] == "missing"
    assert any(x["what"].startswith("descent method not in") and x["value"] == "walk_off" for x in out["extras"])
    assert any(x["what"].startswith("pitch 5 beyond") for x in out["extras"])
    risks = {w["record"]: w for w in out["wrong_route_risks"]}
    assert "c" in risks and risks["c"]["names_other_routes"] == ["Delta Crack"]


def test_a_grade_printed_without_its_system_is_not_called_a_conflict(gold):
    """Accepted by Michel 2026-12-07: the same printed value with no system named is its own
    verdict. Nothing is inferred: another spelling stays a conflict, and so does a named system."""
    def verdict(grade):
        out = ie.score(gold, {"a": rec("site-a", "Gamma Ridge Zetakante", crag="Zeta towers", grade=grade)},
                       [{"id": "g", "state": "single", "records": ["a"]}])
        return next(f for f in out["facts"] if f["id"] == "grade"), out["counts"]
    f, counts = verdict({"value": "V-", "system": None})
    assert f["verdict"] == ie.UNSTATED and f["unstated"][0]["value"] == "V- (no system)" and not f["others"]
    assert counts[ie.UNSTATED] == 1 and counts["conflict"] == 0
    assert verdict({"value": "v -", "system": None})[0]["verdict"] == ie.UNSTATED        # spacing and case only
    assert verdict({"value": "5-", "system": None})[0]["verdict"] == "conflict"          # V is not 5
    assert verdict({"value": "V-", "system": "french"})[0]["verdict"] == "conflict"      # a named system is never excused
    assert verdict({"value": "V-", "system": "UIAA"})[0]["verdict"] == "agreed"


def test_pitch_count_is_counted_from_the_list_only_when_no_source_states_it(gold):
    def verdict(**kw):
        out = ie.score(gold, {"a": rec("site-a", "Gamma Ridge Zetakante", crag="Zeta towers", **kw)},
                       [{"id": "g", "state": "single", "records": ["a"]}])
        return next(f for f in out["facts"] if f["id"] == "pitch_count")
    f = verdict(pitch_list=[pitch(1, 40, "IV"), pitch(2, 35, "IV"), pitch(3, 45, "V")])
    assert f["verdict"] == "agreed" and f["agreeing"][0]["derived"] and "derived from the pitch list" in f["agreeing"][0]["value"]
    assert verdict(pitch_list=[pitch(1, 40, "IV"), pitch(2, 35, "IV")])["verdict"] == "conflict"     # lists 2, the record says 3
    assert verdict(pitch_list=[pitch(1, 40, "IV"), pitch(3, 45, "V")])["verdict"] == "missing"        # not 1..n: nothing derived
    stated = verdict(pitches=4, pitch_list=[pitch(1, 40, "IV"), pitch(2, 35, "IV"), pitch(3, 45, "V")])
    assert stated["verdict"] == "conflict" and stated["others"][0]["value"] == 4                      # a stated number wins


def test_a_difference_a_person_judged_is_marked_and_stays_a_conflict(gold, monkeypatch):
    from research import proposals
    monkeypatch.setitem(ie.JUDGED, 999, ("e2e-26-differences", ("length",)))
    recs = {"a": rec("site-a", "Gamma Ridge Zetakante", crag="Zeta towers", length=100)}
    groups = [{"id": "g", "state": "single", "records": ["a"]}]
    f = next(f for f in ie.score(gold, recs, groups)["facts"] if f["id"] == "length")
    assert f["verdict"] == "conflict" and "judged" not in f                                # nobody has decided yet
    proposals.decide_change({"kind": "human", "name": "tester"}, "e2e-26-differences", "accept")
    out = ie.score(gold, recs, groups)
    f = next(f for f in out["facts"] if f["id"] == "length")
    assert f["verdict"] == "conflict" and f["judged"].startswith("judged by tester") and out["counts"]["conflict judged"] == 1
    assert "judged by tester" in ie.report_md(gold, out, {}, "2026-01-01")


def test_missing_everything(gold):
    out = ie.score(gold, {}, [], [])
    assert out["counts"]["agreed"] == 0 and out["counts"]["missing"] == len(gold["facts"])
    assert all(r["verdict"] == "missing" for r in out["descent"])


def _lead(lid, url, title, kind="website", status="allowed", state="found"):
    return {"id": lid, "kind": kind, "title": title, "url": url, "notes": "",
            "permission": {"status": status}, "state": state}


def test_select_leads_excludes_own_site_and_limits(gold, monkeypatch):
    monkeypatch.setitem(ie.LIMITS, "pages_per_site", 2)
    leads = [_lead("own", "https://www.multi-pitch.com/climbs/x", "Gamma Ridge"),
             _lead("db", "https://db.example/", "Database", kind="database"),
             _lead("ask", "https://ask.example/gamma", "Spigolo Gamma", status="ask_first"),
             _lead("off", "https://news.example/", "Weather today"),
             _lead("s1", "https://blog.example/a", "Spigolo Gamma report"),
             _lead("s2", "https://blog.example/b", "Zetakante"),
             _lead("s3", "https://blog.example/c", "Zeta towers"),
             _lead("x1", "https://other.example/zeta", "Zeta towers climbing")]
    reject, approve, skipped = ie.select_leads(gold, leads)
    assert reject == ["own"]
    assert set(approve[:2]) == {"s1", "s2"} and "x1" in approve and "s3" not in approve   # per-site cap of 2
    why = {s["lead"]: s["why"] for s in skipped}
    assert why["ask"].startswith("permission") and why["db"].startswith("kind") and why["off"].startswith("not relevant")


def test_call_cap_refuses_past_limit():
    calls = []
    cap = ie.CallCap(lambda p, m, t: calls.append(p) or "{}", 2, "x")
    cap("a", "m", []), cap("b", "m", [])
    with pytest.raises(agents.AgentError):
        cap("c", "m", [])
    assert cap.n == 2 and cap.refused == 1 and calls == ["a", "b"]


def test_load_research_report_and_summary(gold):
    actor = {"kind": "agent", "name": "t"}
    run = "extract-1"
    r = rec("site-a", "Spigolo Gamma", crag="Zeta towers", length=120, descent=descent(count=3))
    lineage.write_json(f"research/{RID}/extract/site-a/one.json", r, research_id=RID, run=run, stage="extract",
                       actor=actor)
    g = {"id": "g-1", "state": "single", "records": [f"research/{RID}/extract/site-a/one.json"]}
    store.write_json(f"research/{RID}/match/groups/g-1.json", g)
    store.write_json(f"research/{RID}/match/current.json", {"research_id": RID,
                                                            "groups": [f"research/{RID}/match/groups/g-1.json"]})
    recs, groups, others = ie.load_research(RID)
    assert list(recs) == [f"research/{RID}/extract/site-a/one.json"] and groups == [g]
    result = ie.score(gold, recs, groups, others)
    info = {"research_id": RID, "steps": {"extract.run": {"records": 1}}, "leads": {"approved": 1},
            "calls": {"extract": {"made": 1}, "match": {"made": 0}}, "errors": ["x: boom"]}
    key = ie.write_outputs(gold, result, info, "2026-01-01")
    md = store.read_bytes(key).decode()
    assert "## Coverage" in md and "## Descent" in md and "descent.abseil_count.3-4" in md and "boom" in md
    summ = store.read_bytes(f"{ie.EVAL_PREFIX}/summary-2026-01-01.md").decode()
    assert "999 Gamma Ridge Zetakante" in summ
    assert json.loads(store.read_bytes(f"{ie.EVAL_PREFIX}/999-2026-01-01.json"))["result"]["counts"]


def test_tracked_code_holds_no_trusted_prose():
    """The module must not embed text from the owner's records (spot check of distinctive words)."""
    src = (ie.__file__ and open(ie.__file__).read()).lower()
    for word in ("delago", "vajolet", "steger", "sella", "fermeda", "pordoi"):
        assert word not in src


def test_an_approach_time_is_compared_only_with_a_way_that_gives_that_time(gold):
    """Decided by Michel 2026-12-08: every approach is kept with its own start and time. The
    trusted record's one time (90 minutes) does not say from where, so a way with another
    time is not a conflict, and a way with that time agrees."""
    def verdict(times):
        r = rec("site-a", "Gamma Ridge Zetakante", crag="Zeta towers")
        r["approach"] = {"text": None, "time": None, "steps": [], "pictures": [], "map_features": [],
                         "ways": [{**field(f"way {i}", f"way {i}"), "from": field(start, start), "time": field(t, t)}
                                  for i, (start, t) in enumerate(times)]}
        out = ie.score(gold, {"a": r}, [{"id": "g", "state": "single", "records": ["a"]}])
        return next(f for f in out["facts"] if f["id"] == "approach_time")
    f = verdict([("the valley", "3 h 30"), ("the hut", "1h30")])
    assert f["verdict"] == "agreed" and "from the hut" in f["agreeing"][0]["value"] and not f["others"]
    assert verdict([("the valley", "3 h 30"), ("the hut", "15 min")])["verdict"] == "missing"     # no way gives 90 minutes: not a conflict

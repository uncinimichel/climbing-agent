"""Stage Verify: the safety sheet of one route, the verifier, source comparison, alarms,
a person's clearings, reports from the rock, and the publish gate."""
import json

import pytest

from research.core import actions, store
from research.core.actions import ActionError, PermissionDenied
from research.stages import audit, verify
from research.tests.conftest import AGENT, HUMAN
from research.tests.test_review import AGENT as _A  # noqa: F401  (same actors)
from research.tests.test_review import CRAG, P, RID, ROUTE, ROUTE_ARGS, cand, dfield, fld

CAP_A, CAP_B = f"{P}/capture/a.html", f"{P}/capture/b.html"
NAT_A, NAT_B = f"{P}/extract/a.json", f"{P}/extract/b.json"
TEXT_A = "Via Test. Descent: abseil the route. Abseil 3 is 50 m from two bolts with chain. Rope 60 m. Pitch 4 is 45 m."
TEXTS = {}


def m(v):
    return {"value": v, "unit": "m"}


def make(abseil_b=60):
    TEXTS.update({CAP_A: (TEXT_A, "ta"), CAP_B: (f"Via Test. Abseil 3: {abseil_b} m. Use a 60 m rope. Pitch 4 45 m.", "tb")})
    store.write_json(NAT_A, {"source": "blog-a", "source_url": "https://a.example/t", "capture": CAP_A})
    store.write_json(NAT_B, {"source": "guide-b", "source_url": "https://b.example/t", "capture": CAP_B})
    fields = {
        "length": dfield([cand(NAT_A, m(300), fld(m(300), "300 m", CAP_A))]),
        "descent.methods.1": dfield([cand(NAT_A, "abseil the route", fld("abseil the route", "abseil the route", CAP_A))], best=None),
        "descent.rope_length": dfield([cand(NAT_A, m(60), fld(m(60), "Rope 60 m", CAP_A)),
                                       cand(NAT_B, m(60), fld(m(60), "60 m rope", CAP_B))], best=None),
        "descent.abseil.3.length": dfield([cand(NAT_A, m(50), fld(m(50), "Abseil 3 is 50 m", CAP_A)),
                                           cand(NAT_B, m(abseil_b), fld(m(abseil_b), f"Abseil 3: {abseil_b} m", CAP_B))],
                                          best=None, disputed=abseil_b != 50),
        "descent.abseil.3.anchor": dfield([cand(NAT_A, "two bolts with chain", fld("two bolts with chain", "two bolts with chain", CAP_A))], best=None),
    }
    draft = {"research_id": RID, "crag": CRAG, "route": ROUTE, "match_group": f"{P}/match/g.json", "fields": fields,
             "pitches": [{"number": 4, "fields": {"length": dfield([cand(NAT_A, m(45), fld(m(45), "Pitch 4 is 45 m", CAP_A)),
                                                                     cand(NAT_B, m(45), fld(m(45), "Pitch 4 45 m", CAP_B))])}}],
             "lineage": {"research_id": RID, "run": "normalise-1", "stage": "normalise", "created_at": "t",
                         "actor": AGENT, "derived_from": [NAT_A, NAT_B]}}
    store.write_json(f"{P}/draft/{CRAG}/{ROUTE}.json", draft)
    store.write_json(f"{P}/brief.json", {"research_id": RID})
    return draft


@pytest.fixture(autouse=True)
def pages(monkeypatch):
    monkeypatch.setattr(audit, "_texts", lambda rid: dict(TEXTS))


def verifier(differs=()):
    """A fake verifier: supports every claim except those whose value is listed."""
    def call(prompt, model, tools):
        call.seen.append(prompt)
        bad = next((d for d in differs if f'"value": "{d}"' in prompt), None)
        return json.dumps({"verdict": "not_supported" if bad else "supported",
                           "reason": "the page gives another number" if bad else "the page says this"})
    call.seen = []
    return call


def run(monkeypatch, **kw):
    monkeypatch.setattr(verify, "CALL", verifier(**kw))
    return actions.dispatch("verify.run", AGENT, **ROUTE_ARGS, ungated=True)


def rows():
    return {r["id"]: r for r in actions.dispatch("verify.get", HUMAN, **ROUTE_ARGS)["rows"]}


def test_safety_list_is_the_descent_section_and_pitch_lengths():
    assert verify.is_safety("descent.rope_length") and verify.is_safety("descent.abseil.3.anchor") and verify.is_safety("descent")
    assert verify.is_safety("length", pitch=4) and not verify.is_safety("grade", pitch=4)
    assert not verify.is_safety("length") and not verify.is_safety("grade") and not verify.is_safety("approach.text")


def test_sheet_statuses_sources_compared_and_alarm_raised(monkeypatch):
    make()
    r = run(monkeypatch)
    assert r["gate"] == "ungated" and r["agent_calls"] == 8          # every source of every safety fact is asked
    got = rows()
    assert got["descent.rope_length"]["shown_status"] == "ready" and got["descent.rope_length"]["agreement"] == "agree"
    assert got["p4:length"]["shown_status"] == "ready"
    assert got["descent.abseil.3.length"]["shown_status"] == "sources_disagree"      # 50 m and 60 m: never resolved by the app
    assert sorted(v["number"] for v in got["descent.abseil.3.length"]["values"]) == [50.0, 60.0]
    assert got["descent.abseil.3.anchor"]["shown_status"] == "one_source" and not got["descent.abseil.3.anchor"]["open"]
    assert got["descent.methods.1"]["shown_status"] == "one_source"
    alarm = [x for x in got.values() if x["status"] == "alarm"]
    assert len(alarm) == 2 and all("longer than half the stated rope (60 m)" in a["text"] for a in alarm) and all(a["open"] for a in alarm)
    assert "length" not in got                                         # the route length is not on the safety list
    assert r["need_a_person"] == 3
    # the verifier saw only the claim and the page text
    assert '"meaning"' in verify.CALL.seen[0] and '"window"' in verify.CALL.seen[0]


def test_a_verifier_that_reads_the_page_differently_makes_the_row_red(monkeypatch):
    make(abseil_b=50)
    run(monkeypatch, differs=["45 m"])
    got = rows()
    assert got["p4:length"]["shown_status"] == "verifier_differs" and got["p4:length"]["open"]
    assert got["descent.abseil.3.length"]["shown_status"] == "ready"     # both say 50 m and the verifier agrees


def test_a_quote_that_is_not_in_the_stored_page_is_red_and_never_sent_to_the_verifier(monkeypatch):
    d = make(abseil_b=50)
    d["fields"]["descent.rope_length"]["candidates"][0]["original"]["evidence"][0]["quote"] = "Rope 70 m"
    store.write_json(f"{P}/draft/{CRAG}/{ROUTE}.json", d)
    r = run(monkeypatch)
    assert rows()["descent.rope_length"]["shown_status"] == "quote_missing" and r["agent_calls"] == 7


def test_only_a_person_clears_a_red_row_with_a_reason_and_the_clearing_dies_when_the_row_changes(monkeypatch):
    make()
    run(monkeypatch)
    with pytest.raises(PermissionDenied):
        actions.dispatch("verify.decide", AGENT, **ROUTE_ARGS, row="descent.abseil.3.length", reason="looks fine to me")
    with pytest.raises(ActionError, match="reason"):
        actions.dispatch("verify.decide", HUMAN, **ROUTE_ARGS, row="descent.abseil.3.length", reason="ok")
    with pytest.raises(ActionError, match="not red"):
        actions.dispatch("verify.decide", HUMAN, **ROUTE_ARGS, row="descent.rope_length", reason="nothing to clear here")
    actions.dispatch("verify.decide", HUMAN, **ROUTE_ARGS, row="descent.abseil.3.length",
                     reason="guide-b is the newer topo; I typed 60 m at Review")
    got = rows()["descent.abseil.3.length"]
    assert got["shown_status"] == "cleared" and not got["open"] and got["cleared"]["actor"] == HUMAN
    # the verifier now reads one source differently: the row changed, so the clearing no longer holds
    run(monkeypatch, differs=["50 m"])
    got = rows()["descent.abseil.3.length"]
    assert got["shown_status"] == "verifier_differs" and got["open"] and got["cleared"] is None
    actions.dispatch("verify.decide", HUMAN, **ROUTE_ARGS, row="descent.abseil.3.length", reason="checked the page again by hand")
    actions.dispatch("verify.decide", HUMAN, **ROUTE_ARGS, row="descent.abseil.3.length", undo=True)
    assert rows()["descent.abseil.3.length"]["open"]


def test_a_report_from_the_rock_outranks_the_sources(monkeypatch):
    make(abseil_b=50)
    run(monkeypatch)
    with pytest.raises(PermissionDenied):
        actions.dispatch("verify.report", AGENT, **ROUTE_ARGS, row="descent.abseil.3.length", value="50 m", climbed_on="2026-05-12")
    actions.dispatch("verify.report", HUMAN, **ROUTE_ARGS, row="descent.rope_length", value="60 m", climbed_on="2026-05-12")
    assert rows()["descent.rope_length"]["shown_status"] == "checked_on_rock"
    # both sources say 50 m; on the rock it was 60 m: the row turns red until a person deals with it
    actions.dispatch("verify.report", HUMAN, **ROUTE_ARGS, row="descent.abseil.3.length", value="60 m",
                     climbed_on="2026-05-12", note="needed both ropes")
    got = rows()["descent.abseil.3.length"]
    assert got["shown_status"] == "rock_differs" and got["open"] and got["rock_reports"][0]["number"] == 60.0


def test_publish_is_blocked_until_the_check_ran_is_current_and_every_red_row_is_cleared(monkeypatch):
    make()
    assert [p["target"] for p in verify.blockers(RID, CRAG, ROUTE)] == ["safety"]            # not run
    run(monkeypatch)
    open_rows = [p["target"] for p in verify.blockers(RID, CRAG, ROUTE)]
    assert len(open_rows) == 3 and "safety:descent.abseil.3.length" in open_rows
    for r in rows().values():
        if r["open"]:
            actions.dispatch("verify.decide", HUMAN, **ROUTE_ARGS, row=r["id"], reason="checked against both pages by hand")
    assert verify.blockers(RID, CRAG, ROUTE) == [] and actions.dispatch("verify.get", HUMAN, **ROUTE_ARGS)["ready"]
    summary = {s["fact"]: s for s in verify.summary(RID, CRAG, ROUTE)}
    assert summary["Descent abseil 3 length"]["status"] == "cleared" and summary["Descent abseil 3 length"]["values"] == ["50 m", "60 m"]
    assert summary["Descent abseil 3 anchor"]["status"] == "one_source" and summary["Descent abseil 3 anchor"]["sources"] == 1
    # a safety fact changes after the check: the check is out of date and blocks again
    d = store.read_json(f"{P}/draft/{CRAG}/{ROUTE}.json")
    d["fields"]["descent.rope_length"]["candidates"][0]["original"]["value"] = m(70)
    d["fields"]["descent.rope_length"]["candidates"][0]["original"]["evidence"][0]["quote"] = "Rope 70 m"
    store.write_json(f"{P}/draft/{CRAG}/{ROUTE}.json", d)
    assert "out of date" in verify.blockers(RID, CRAG, ROUTE)[0]["problem"]
    assert actions.dispatch("verify.get", HUMAN, **ROUTE_ARGS)["out_of_date"]


def test_a_route_with_no_safety_facts_needs_no_check():
    d = make()
    d["fields"] = {"length": d["fields"]["length"]}
    d["pitches"] = []
    store.write_json(f"{P}/draft/{CRAG}/{ROUTE}.json", d)
    assert verify.blockers(RID, CRAG, ROUTE) == []
    got = actions.dispatch("verify.get", HUMAN, **ROUTE_ARGS)
    assert got["ready"] and not got["has_safety_facts"]


def test_pitch_lengths_that_do_not_add_up_and_a_wrong_abseil_count_raise_alarms():
    def row(i, n, pitch=None, field=None):
        return {"id": i, "label": i, "pitch": pitch, "field": field, "values": [{"number": n, "record": "r"}]}
    draft = {"pitches": [{"number": 1}, {"number": 2}],
             "fields": {"length": {"candidates": [{"value": {"value": 200, "unit": "m"}}]}}}
    texts = [a["text"] for a in verify.alarms([row("p1:length", 40, 1, "length"), row("p2:length", 45, 2, "length"),
                                                row("descent.abseil_count", 3), row("descent.abseil.1.length", 25),
                                                row("descent.abseil.2.length", 25)], draft)]
    assert any("add up to 85 m" in t and "200 m" in t for t in texts)
    assert any("abseil count (3) differs from the abseils listed (2)" in t for t in texts)
    assert verify.number_of({"value": 100, "unit": "ft"}) == 30.5 and verify.number_of("two bolts") is None


def test_a_translated_way_down_is_refused_by_code_whatever_the_verifier_says(monkeypatch):
    d = make(abseil_b=50)
    d["fields"]["descent.methods.1"]["candidates"][0]["original"] = fld("walk down the route", "abseil the route", CAP_A)
    d["fields"]["descent.methods.1"]["candidates"][0]["value"] = "walk down the route"
    store.write_json(f"{P}/draft/{CRAG}/{ROUTE}.json", d)
    r = run(monkeypatch)                                   # the fake verifier supports everything
    row = rows()["descent.methods.1"]
    assert row["shown_status"] == "verifier_differs" and "own words" in row["values"][0]["reason"]
    assert r["agent_calls"] == 7                           # that claim never reached the model


def test_a_project_raises_an_alarm_only_a_person_can_clear():
    from research.stages import verify as V
    draft = {"pitches": [], "fields": {"status": {"candidates": [
        {"value": "project", "record": "r", "original": {"value": "project", "as_written": "Proyecto", "evidence": [{"capture": "c", "quote": "12. Proyecto 8a?"}]}}]}}}
    got = V.alarms([], draft)
    assert len(got) == 1 and "Proyecto" in got[0]["text"] and "nobody has climbed it" in got[0]["text"]
    assert V.alarms([], {"pitches": [], "fields": {}}) == []


def test_two_pitches_called_the_crux_raise_an_alarm_and_one_does_not():
    from research.stages import verify as V
    crux = {"fields": {"crux": {"candidates": [{"value": "crux", "record": "r"}]}}}
    one = {"fields": {}, "pitches": [{"number": 1, "fields": {}}, {"number": 2, **crux}]}
    assert V.alarms([], one) == []
    two = {"fields": {}, "pitches": [{"number": 2, **crux}, {"number": 6, **crux}]}
    got = V.alarms([], two)
    assert len(got) == 1 and "pitches 2, 6" in got[0]["text"] and "one crux" in got[0]["text"]


def test_a_warning_about_the_route_is_a_red_alarm_for_a_person():
    from research.stages import verify as V
    assert V.is_safety("conditions.warnings.1") and V.OWN_WORDS.match("conditions.warnings[0]")
    w = {"value": "Strongly recommend not to climb this route.", "record": "r",
         "original": {"value": "Strongly recommend not to climb this route.", "as_written": "x", "evidence": [{"capture": "c", "quote": "x"}]}}
    got = V.alarms([], {"pitches": [], "fields": {"conditions.warnings.1": {"candidates": [w]}}})
    assert len(got) == 1 and "Strongly recommend not to climb this route." in got[0]["text"] and "decide whether" in got[0]["text"]

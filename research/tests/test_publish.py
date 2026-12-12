import pytest

from research.core import actions, lineage, store
from research.core.actions import PermissionDenied
from research.core.schemas import validate
from research.stages import publish
from research.tests.conftest import AGENT, HUMAN, clear_safety
from research.tests.test_review import (CAP_A, CAP_B, CRAG, DESCENT_QUOTE, NAT_A, NAT_B, P, PIC_CLOSED, PIC_OPEN, PROSE, RID,
                                        ROUTE, ROUTE_ARGS, decide, make_fixture)

KEY = f"record/italy/veneto/{CRAG}/{ROUTE}.json"


def pub(actor=HUMAN, safety=True, **kw):
    if safety and actor is HUMAN:
        clear_safety(**ROUTE_ARGS)      # the safety check is run and its red rows cleared (test_verify covers it)
    return actions.dispatch("publish.route", actor, **ROUTE_ARGS, **kw)


def descent_feature_id():
    v = actions.dispatch("review.get", HUMAN, **ROUTE_ARGS)
    return v["sections"]["descent"]["map_features"][0]["id"]


def decide_everything():
    decide(op="field", field="length", choice="several", values=[{"candidate": 0}, {"candidate": 1}])
    decide(op="field", field="grade", pitch=1, choice="pick", candidate=0)
    decide(op="field", field="descent", choice="type", cite=0,
           value={"method": "abseil", "abseil_count": 4, "text": "Four 25 m abseils from bolts into the gully."})
    decide(op="keep_feature", feature_id=descent_feature_id())
    decide(op="field", field="description", choice="type",
           value="Cracks and chimneys on the north face lead to the summit ridge.")


@pytest.fixture(autouse=True)
def fixture():
    make_fixture()


def test_not_ready_lists_every_problem_and_writes_nothing():
    r = pub(check=True)
    assert not r["ready"]
    targets = {p["target"] for p in r["problems"]}
    assert {"length", "p1:grade", "descent", "description", descent_feature_id()} <= targets
    flag = next(p for p in r["problems"] if p["target"] == "description")
    assert "verbatim" in flag["problem"] and flag["records"] == [NAT_A]
    with pytest.raises(publish.NotReady):
        pub()
    assert store.list_keys("record") == []


def test_publish_is_human_only():
    decide_everything()
    with pytest.raises(PermissionDenied):
        pub(AGENT)
    with pytest.raises(PermissionDenied):
        publish.publish_route(AGENT, **ROUTE_ARGS)
    assert store.list_keys("record") == []


def test_publish_builds_versioned_record_with_provenance_and_rights(data_dir):
    decide_everything()
    r = pub()
    assert r["key"] == KEY and r["version"] == 1
    assert (data_dir / KEY).is_file()  # inside the research data root, not corpus/record
    rec = store.read_json(KEY)
    validate("curated-record", rec)
    assert rec["published_by"] == HUMAN and rec["previous_version"] is None
    length = rec["fields"]["length"]
    assert length["decision"] == "several"
    assert [(v["value"]["value"], v["attribution"]["record"]) for v in length["values"]] == [(300, NAT_A), (350, NAT_B)]
    assert length["values"][0]["attribution"]["evidence"][0]["capture"] == CAP_A
    desc = rec["fields"]["description"]["values"][0]
    assert desc["attribution"]["kind"] == "curator" and desc["attribution"]["actor"] == HUMAN
    assert rec["fields"]["name"]["decision"] == "accepted" and rec["fields"]["name"]["decided_by"] == HUMAN
    assert rec["pitches"][1]["fields"]["length"]["decision"] == "accepted"
    assert set(rec["derived_from"]) >= {NAT_A, NAT_B} and any(".decisions-v" in k for k in rec["derived_from"])
    # rights: open-licence picture attached, copyrighted one only a private link
    assert [p["picture"] for p in rec["pictures"]] == [PIC_OPEN]
    assert [(p["picture"], p["rights"]) for p in rec["private_evidence"]] == [(PIC_CLOSED, "copyrighted")]
    assert "pictures" not in rec["fields"]["approach"]["values"][0]["value"]
    kinds = {(f["kind"], f["origin"]) for f in rec["map_features"]}
    assert kinds == {("parking", "from_source"), ("abseil_anchor", "from_source")}
    # republish: version 2, both versions kept
    r2 = pub()
    assert r2["version"] == 2 and store.read_json(KEY)["previous_version"] == 1
    assert store.list_keys(f"record/italy/veneto/{CRAG}/versions") == [
        f"record/italy/veneto/{CRAG}/versions/{ROUTE}-1.json", f"record/italy/veneto/{CRAG}/versions/{ROUTE}-2.json"]
    assert store.read_json(f"record/italy/veneto/{CRAG}/versions/{ROUTE}-1.json")["version"] == 1


def test_descent_not_stated_needs_human_mark():
    make_fixture(descent=False)
    decide(op="field", field="length", choice="pick", candidate=0)
    decide(op="field", field="grade", pitch=1, choice="pick", candidate=1)
    decide(op="field", field="description", choice="type", value="Cracks and chimneys to the ridge.")
    assert [p["target"] for p in pub(check=True)["problems"]] == ["descent"]
    with pytest.raises(PermissionDenied):
        actions.dispatch("review.decide", AGENT, **ROUTE_ARGS, op="descent_not_stated")
    decide(op="descent_not_stated", note="checked all four sources")
    assert pub()["version"] == 1
    assert "descent" not in store.read_json(KEY)["fields"]


def test_descent_in_the_pages_words_is_published_as_a_credited_quote():
    # Michel 2026-12-12, "Quote with credit": the descent may keep a copyrighted page's words
    decide_everything()
    decide(op="field", field="descent", choice="pick", candidate=0)  # the source's descent prose, word for word
    assert pub(check=True)["ready"]
    pub()
    v = store.read_json(KEY)["fields"]["descent"]["values"][0]
    assert v["quoted_from"] == {"site": "ukc.example", "url": "https://ukc.example/comici"}
    assert v["attribution"]["kind"] == "source" and v["attribution"]["record"] == NAT_A
    assert v["attribution"]["evidence"] and "quoted_from" not in store.read_json(KEY)["fields"]["length"]["values"][0]
    validate("curated-record", store.read_json(KEY))


def test_a_typed_descent_that_copies_the_page_is_still_refused():
    decide_everything()
    decide(op="field", field="descent", choice="type", cite=0, value={"text": DESCENT_QUOTE})
    assert [p["target"] for p in pub(check=True)["problems"]] == ["descent"]


def test_descent_rewrite_keeps_source_evidence():
    decide_everything()
    decide(op="field", field="descent", choice="type", cite=0, value={"text": "Four 25 m abseils from bolts."})
    pub()
    v = store.read_json(KEY)["fields"]["descent"]["values"][0]
    assert v["attribution"]["kind"] == "curator" and v["attribution"]["evidence"][0]["capture"] == CAP_A


def test_verbatim_copy_flagged_even_when_typed():
    decide_everything()
    decide(op="field", field="description", choice="type", value="Route notes: " + PROSE.lower() + ".")
    problems = pub(check=True)["problems"]
    assert [p["target"] for p in problems] == ["description"]
    # a short phrase is fine
    decide(op="field", field="description", choice="type", value="Follows cracks and chimneys to the summit.")
    assert pub(check=True)["ready"]


def test_lineage_trace_from_field_to_capture():
    decide_everything()
    pub()
    t = actions.dispatch("lineage.trace", AGENT, key=KEY, field="length")
    levels = [s["level"] for s in t["trace"]]
    assert levels[:3] == ["curated", "decision", "draft"]
    natives = [s for s in t["trace"] if s["level"] == "native"]
    assert [s["key"] for s in natives] == [NAT_A, NAT_B]
    caps = [s for s in t["trace"] if s["level"] == "capture"]
    assert [(c["key"], c["rights"]) for c in caps] == [(CAP_A, "copyrighted"), (CAP_B, "open_licence")]
    assert caps[0]["url"] == "https://ukc.example/comici" and caps[0]["quote"] == "300 m"
    assert t["trace"][1]["decision"]["choice"] == "several"
    assert f"{P}/draft/{CRAG}/{ROUTE}.json" in t["ancestors"]
    t = actions.dispatch("lineage.trace", HUMAN, key=KEY, field="description")
    assert t["trace"][-1]["level"] == "curator"
    t = actions.dispatch("lineage.trace", HUMAN, key=KEY, field="grade", pitch=1)
    assert t["target"] == "p1:grade" and t["trace"][-1]["key"] == CAP_A
    assert lineage.read(KEY)["stage"] == "publish"

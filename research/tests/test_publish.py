import pytest

from research.core import actions, lineage, store
from research.core.actions import PermissionDenied
from research.core.schemas import validate
from research.stages import publish
from research.tests.conftest import AGENT, HUMAN, clear_safety
from research.tests.test_review import (CAP_A, CAP_B, CRAG, DESCENT_QUOTE, NAT_A, NAT_B, P, PIC_CLOSED, PIC_OPEN, PROSE, RID,
                                        ROUTE, ROUTE_ARGS, cand, decide, dfield, fld, make_fixture)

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


# Michel 2026-12-12, second round, "Protection and approach": made-up sentences of the copyrighted page
SAFETY_WORDS = {
    "protection.own_gear.1": "Bring a full rack of cams up to size four for the wide crack",
    "gear": "Twelve quickdraws and two long slings are enough for every pitch here",
    "approach.step.1": "Follow the marked path past the old hut to the foot of the gully",
    "parking.text": "Park in the large gravel area just after the third hairpin bend",
}
PROSE_WORDS = {
    "conditions.hazards.1": "Loose blocks fall from the upper ledges after every heavy autumn storm",
    "access_text": "The landowner asks climbers to keep dogs on a lead through the farm",
}
PITCH_WORDS = "Climb the leaning crack past three old pegs to a hanging belay"


def add_copied_fields(fields, pitch=False):
    """Copyrighted page (NAT_A) values, word for word, put into the draft."""
    draft = store.read_json(f"{P}/draft/{CRAG}/{ROUTE}.json")
    for f, text in fields.items():
        draft["fields"][f] = dfield([cand(NAT_A, text, fld(text, text, CAP_A))])
    if pitch:
        draft["pitches"][0]["fields"]["description"] = dfield([cand(NAT_A, PITCH_WORDS, fld(PITCH_WORDS, PITCH_WORDS, CAP_A))])
    store.write_json(f"{P}/draft/{CRAG}/{ROUTE}.json", draft)


def test_protection_gear_approach_and_parking_in_the_pages_words_are_credited_quotes():
    add_copied_fields(SAFETY_WORDS)
    decide_everything()
    for f in SAFETY_WORDS:
        decide(op="field", field=f, choice="pick", candidate=0)
    assert pub(check=True)["ready"]
    pub()
    rec = store.read_json(KEY)
    for f, text in SAFETY_WORDS.items():
        v = rec["fields"][f]["values"][0]
        assert v["value"] == text and v["attribution"]["record"] == NAT_A
        assert v["quoted_from"] == {"site": "ukc.example", "url": "https://ukc.example/comici"}, f
    validate("curated-record", rec)


def test_copied_description_conditions_access_and_pitch_text_are_still_refused():
    add_copied_fields(PROSE_WORDS, pitch=True)
    decide_everything()
    decide(op="field", field="description", choice="pick", candidate=0)
    for f in PROSE_WORDS:
        decide(op="field", field=f, choice="pick", candidate=0)
    decide(op="field", field="description", pitch=1, choice="pick", candidate=0)
    problems = pub(check=True)["problems"]
    assert {p["target"] for p in problems} == {"description", *PROSE_WORDS, "p1:description"}
    assert all("verbatim" in p["problem"] and p["records"] == [NAT_A] for p in problems)


def test_a_typed_approach_that_copies_the_page_is_still_refused():
    add_copied_fields({"approach.step.1": SAFETY_WORDS["approach.step.1"]})
    decide_everything()
    decide(op="field", field="approach.step.1", choice="type", value="Note: " + SAFETY_WORDS["approach.step.1"])
    problems = pub(check=True)["problems"]
    assert [p["target"] for p in problems] == ["approach.step.1"] and "verbatim" in problems[0]["problem"]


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

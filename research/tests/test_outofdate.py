"""Marks when what a decision or a published route rests on changed (Michel 2026-12-12,
"Mark both"). Made-up records only. Nothing here may be rewritten by the check itself."""
import copy

import pytest

from research.core import actions, store
from research.core.actions import ActionError
from research.export import multipitch
from research.stages import outofdate, review
from research.tests.conftest import HUMAN

RID = "italy/veneto/made-up-ab12"
P = f"research/{RID}"
CRAG, ROUTE = "cima-finta", "via-finta"
ARGS = {"research_id": RID, "crag": CRAG, "route": ROUTE}
DRAFT = f"{P}/draft/{CRAG}/{ROUTE}.json"
GROUP = f"{P}/match/groups/g-000000000001.json"
CID_A, CID_B = "aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb"


def rec(site, cid, run=1):
    return f"{P}/extract/{site}/{cid}/extract-{run}/{ROUTE}.json"


def cap(site, cid, n=""):
    return f"{P}/capture/{site}/{cid}{n}.html"


def cand(site, cid, value, quote, run=1, n=""):
    return {"record": rec(site, cid, run), "value": value,
            "original": {"value": value, "as_written": quote, "evidence": [{"capture": cap(site, cid, n), "quote": quote}]},
            "source_check": {"state": "by scraper", "at": f"run {run}"}}


def field(*cands, disputed=False):
    return {"candidates": list(cands), "best": 0, "agree": 1 if disputed else len(cands), "disputed": disputed}


def feature(coords):
    return {"kind": "parking", "label": "the made-up hut", "geometry": {"type": "Point", "coordinates": coords},
            "evidence": [{"capture": cap("site-b", CID_B), "quote": "park at the hut"}]}


def make_draft(run=1, n="", length_a=300, desc=True, descent=True, park=(11.0, 46.0), extra_desc=False):
    a = lambda v, q: cand("site-a", CID_A, v, q, run, n)    # noqa: E731
    b = lambda v, q: cand("site-b", CID_B, v, q, run, n)    # noqa: E731
    parking = b({"text": "Park at the hut"}, "park at the hut")
    parking["original"]["map_features"] = [feature(list(park))]
    fields = {"name": field(a("Via Finta", "Via Finta"), b("Via Finta", "Via Finta")),
              "length": field(a(length_a, f"{length_a} m"), b(350, "350 m"), disputed=True),
              "parking.ways.1": field(parking)}
    if desc:
        fields["description"] = field(a("A made-up line up a made-up wall", "made-up line"),
                                      *([b("Another made-up line", "another line")] if extra_desc else []))
    if descent:
        fields["descent.text"] = field(a("Walk off to the east", "walk off east"))
    return {"research_id": RID, "crag": "Cima Finta", "route": "Via Finta", "match_group": GROUP, "fields": fields,
            "pitches": [{"number": 1, "fields": {"length": field(a(40, "40 m"))}}], "pictures": []}


def setup(**kw):
    store.write_json(f"{P}/brief.json", {"research_id": RID, "place": {"name": "Made up", "lat": 46, "lon": 11}})
    store.write_json(DRAFT, make_draft(**kw))
    store.write_json(GROUP, {"id": "g-000000000001", "state": "confirmed",
                             "records": [rec("site-a", CID_A), rec("site-b", CID_B)]})
    store.write_json(f"{P}/match/current.json", {"research_id": RID, "groups": [GROUP]})


def rebuild(**kw):
    """normalise writing the draft again: a new extraction run, new capture keys."""
    store.write_json(DRAFT, make_draft(**kw))


def decide(**kw):
    return actions.dispatch("review.decide", HUMAN, **ARGS, **kw)


def marks():
    return outofdate.review_marks(RID, DRAFT, review.load_decisions(RID, CRAG, ROUTE))


def idx(target):
    return next(i for i, c in enumerate(review.draft_field(store.read_json(DRAFT), *target)["candidates"])
                if "/site-a/" in c["record"])


# -- review decisions ------------------------------------------------------------------

def decide_all():
    decide(op="field", field="name", choice="accept")
    decide(op="field", field="length", choice="pick", candidate=0)
    decide(op="field", field="description", choice="type", value="A line written by the curator")
    decide(op="field", field="length", pitch=1, choice="several", values=[{"candidate": 0}, {"value": 41}])
    decide(op="field", field="descent.text", choice="pick", candidate=0)
    decide(op="keep_feature", feature_id="src:parking.ways.1:0:0")


def test_fresh_decisions_are_current_and_a_rebuild_that_changes_nothing_marks_nothing():
    setup()
    decide_all()
    m = marks()
    assert m["state"] == "current" and m["needs_a_look"] == 0 and set(m["counts"]) == {"current"}
    before = store.read_bytes(f"{P}/draft/{CRAG}/{ROUTE}.decisions.json")
    rebuild(run=2, n="-2")       # new record and capture keys, same words
    m = marks()
    assert m["state"] == "current" and m["needs_a_look"] == 0, m
    assert all(x["basis_known"] for x in m["targets"].values())
    assert store.read_bytes(f"{P}/draft/{CRAG}/{ROUTE}.decisions.json") == before   # the check writes nothing


def test_a_picked_value_whose_source_changed_is_out_of_date_and_confirming_again_clears_it():
    setup()
    decide(op="field", field="length", choice="pick", candidate=0)
    rebuild(run=2, length_a=320)
    m = marks()["targets"]["length"]
    assert m["state"] == "out_of_date"
    ch = m["changes"][0]
    assert (ch["what"], ch["old"], ch["new"], ch["source"]) == ("value_changed", 300, 320, "site-a")
    v = actions.dispatch("review.get", HUMAN, **ARGS)
    assert v["out_of_date"]["targets"]["length"]["state"] == "out_of_date"
    decide(op="reconfirm", field="length")
    d = review.load_decisions(RID, CRAG, ROUTE)["fields"]["length"]
    assert d["values"][0]["value"] == 320 and d["choice"] == "pick"
    assert marks()["targets"]["length"]["state"] == "current"


def test_a_value_whose_source_is_gone_is_orphaned_and_cannot_be_confirmed_again():
    setup()
    decide(op="field", field="length", choice="pick", candidate=0)
    decide(op="field", field="description", choice="pick", candidate=0)
    d = make_draft(run=2, desc=False)
    d["fields"]["length"]["candidates"] = d["fields"]["length"]["candidates"][1:]   # site-a no longer states it
    store.write_json(DRAFT, d)
    m = marks()["targets"]
    assert m["length"]["state"] == "orphaned" and m["length"]["changes"][0]["what"] == "source_gone"
    assert m["description"]["state"] == "orphaned" and m["description"]["changes"][0]["what"] == "field_gone"
    with pytest.raises(ActionError, match="no longer states it"):
        decide(op="reconfirm", field="length")
    with pytest.raises(ActionError, match="no longer in the draft"):
        decide(op="reconfirm", field="description")


def test_a_new_source_is_new_information():
    setup()
    decide(op="field", field="description", choice="pick", candidate=0)
    rebuild(extra_desc=True)
    m = marks()["targets"]["description"]
    assert m["state"] == "new_information" and m["changes"][0]["what"] == "source_added"
    assert m["changes"][0]["new"] == "Another made-up line"
    decide(op="reconfirm", field="description")
    assert marks()["targets"]["description"]["state"] == "current"


def test_an_accepted_value_is_out_of_date_when_a_source_beside_it_changes():
    setup()
    decide(op="field", field="name", choice="accept")
    d = make_draft()
    d["fields"]["name"]["candidates"][1]["value"] = "Via Finta Diretta"
    store.write_json(DRAFT, d)
    m = marks()["targets"]["name"]
    assert m["state"] == "out_of_date" and m["changes"][0]["what"] == "source_changed" and m["changes"][0]["source"] == "site-b"


def test_a_curator_value_is_out_of_date_only_when_its_sources_change():
    setup()
    decide(op="field", field="length", choice="type", value=310)
    rebuild(run=2, n="-2")
    assert marks()["targets"]["length"]["state"] == "current"
    rebuild(length_a=305)
    m = marks()["targets"]["length"]
    assert m["state"] == "out_of_date" and m["changes"][0]["text"].startswith("Sources changed since you entered this")
    decide(op="reconfirm", field="length")
    d = review.load_decisions(RID, CRAG, ROUTE)["fields"]["length"]
    assert d["values"][0]["value"] == 310 and d["values"][0]["entered_by_curator"]   # the person's value stays
    assert marks()["targets"]["length"]["state"] == "current"


def test_a_decision_saved_before_the_check_still_compares_its_snapshot():
    setup()
    decide(op="field", field="length", choice="pick", candidate=0)
    decide(op="field", field="description", choice="type", value="mine")
    k = f"{P}/draft/{CRAG}/{ROUTE}.decisions.json"
    dec = store.read_json(k)
    for d in dec["fields"].values():
        d.pop("basis")
    store.write_json(k, dec)
    rebuild(extra_desc=True)
    m = marks()["targets"]
    assert m["description"] == {"state": "current", "changes": [], "basis_known": False}   # added sources cannot be known
    rebuild(length_a=330)
    assert marks()["targets"]["length"]["state"] == "out_of_date" and not marks()["targets"]["length"]["basis_known"]


def test_descent_not_stated_has_new_information_when_a_source_states_it():
    setup(descent=False)
    decide(op="descent_not_stated", note="checked both pages")
    assert marks()["descent"] is None
    rebuild()
    m = marks()["descent"]
    assert m["state"] == "new_information" and m["changes"][0]["fields"] == ["descent.text"]
    decide(op="field", field="descent.text", choice="pick", candidate=0)
    assert marks()["descent"] is None


def test_a_map_feature_decision_follows_its_source_feature():
    setup()
    fid = "src:parking.ways.1:0:0"
    decide(op="keep_feature", feature_id=fid)
    assert marks()["features"][fid]["state"] == "current"
    rebuild(park=(11.5, 46.5))
    assert marks()["features"][fid]["state"] == "out_of_date"
    decide(op="reconfirm", feature_id=fid)
    assert marks()["features"][fid]["state"] == "current"
    d = make_draft(park=(11.5, 46.5))
    d["fields"]["parking.ways.1"]["candidates"][0]["original"]["map_features"] = []
    store.write_json(DRAFT, d)
    assert marks()["features"][fid]["state"] == "orphaned"
    decide(op="clear", feature_id=fid)
    assert fid not in marks()["features"]


def _write_dec(**kw):
    k = f"{P}/draft/{CRAG}/{ROUTE}.decisions.json"
    dec = review.load_decisions(RID, CRAG, ROUTE)
    dec.update(kw)
    store.write_json(k, dec)


def test_crag_placement_same_name_and_pictures():
    setup()
    other = f"record/italy/veneto/{CRAG}/altra.json"
    store.write_json(other, {"version": 1, "research_id": RID})
    _write_dec(crag_placement={"choice": "picked", "crag": "Somewhere Else", "actor": HUMAN, "at": "t"},
               same_name={other: {"answer": "different_route", "note": "a different line", "actor": HUMAN, "at": "t",
                                  "basis": {"version": 1}}},
               pictures={"p|pictures": {"picture": f"{P}/capture/site-a/{CID_A}-1.jpg", "capture": cap("site-a", CID_A),
                                        "target": "pictures", "actor": HUMAN, "at": "t"},
                         "q|pictures": {"picture": f"{P}/capture/site-c/cccccccccccccccc-1.jpg",
                                        "capture": cap("site-c", "cccccccccccccccc"), "target": "pictures", "actor": HUMAN, "at": "t"}})
    m = marks()
    assert m["crag"]["state"] == "new_information"
    assert m["same_name"][other]["state"] == "current"
    assert m["pictures"]["p|pictures"]["state"] == "current" and m["pictures"]["q|pictures"]["state"] == "orphaned"
    store.write_json(other, {"version": 2, "research_id": RID})
    assert marks()["same_name"][other]["state"] == "out_of_date"
    decide(op="reconfirm", field=f"same_name:{other}")
    assert marks()["same_name"][other]["state"] == "current"
    store.delete(other)
    assert marks()["same_name"][other]["state"] == "orphaned"
    decide(op="clear", field="crag_placement")
    assert marks()["crag"] is None


def test_upstream_changes_mark_the_draft():
    setup()
    store.write_json(f"{P}/capture/site-a/{CID_A}.capture.json", {"capture_id": CID_A, "lead_id": "L-1"})
    store.write_json(f"{P}/leads.json", {"leads": [{"id": "L-1", "state": "captured", "route": "cima-finta/via-finta"}]})
    store.write_json(f"{P}/roster.json", {"crags": [{"id": "cima-finta", "routes": [{"id": "cima-finta/via-finta"}]}]})
    assert marks()["upstream"] == []
    store.write_json(f"{P}/leads.json", {"leads": [{"id": "L-1", "state": "rejected", "route": "cima-finta/via-finta"}]})
    store.write_json(f"{P}/roster.json", {"crags": [{"id": "cima-finta", "routes": []}]})
    assert {n["what"] for n in marks()["upstream"]} == {"lead_rejected", "route_left_roster"}
    store.write_json(GROUP, {"id": "g-000000000001", "state": "rejected", "records": [rec("site-a", CID_A), rec("site-b", CID_B)]})
    assert "match_rejected" in {n["what"] for n in marks()["upstream"]}
    store.write_json(GROUP, {"id": "g-000000000001", "state": "confirmed", "records": [rec("site-a", CID_A)]})
    assert "match_changed" in {n["what"] for n in marks()["upstream"]}


# -- published records -------------------------------------------------------------------

RECORD = f"record/italy/veneto/{CRAG}/{ROUTE}.json"


def publish_by_hand(version=1, fingerprint=True):
    """A record as publish writes it, without the whole publish check (test_integration has that)."""
    dec = review.load_decisions(RID, CRAG, ROUTE)
    snap = f"{P}/draft/{CRAG}/{ROUTE}.decisions-v{dec['version']}.json"
    store.write_json(snap, dec)
    r = {"key": RECORD, "version": version, "research_id": RID, "fields": {}, "pitches": [], "map_features": [],
         "derived_from": [rec("site-a", CID_A), rec("site-b", CID_B), snap], "published_by": HUMAN, "published_at": "t"}
    if fingerprint:
        r["built_from"] = outofdate.built_from(RID, CRAG, ROUTE, store.read_json(DRAFT), dec)
    store.write_json(RECORD, r)
    return r


def state():
    return outofdate.record_state(RECORD, outofdate.Context(RID))


def test_a_published_record_is_current_until_what_it_was_built_from_changes():
    setup()
    decide_all()
    publish_by_hand()
    assert state()["state"] == "current"
    rebuild(run=2, n="-2")
    assert state()["state"] == "current"      # a rebuild that changes nothing
    before = store.read_bytes(RECORD)
    rebuild(run=3, length_a=320)
    s = state()
    assert s["state"] == "out_of_date"
    f = next(c for c in s["changes"] if c["what"] == "fields")
    assert f["targets"] == ["length"] and "site-a" in f["sources"]
    assert "length" in next(c for c in s["changes"] if c["what"] == "decisions_out_of_date")["targets"]
    assert store.read_bytes(RECORD) == before
    decide(op="reconfirm", field="length")
    s = state()
    assert s["state"] == "out_of_date" and next(c for c in s["changes"] if c["what"] == "decisions")["targets"] == ["length"]
    publish_by_hand(version=2)
    assert state()["state"] == "current"


def test_a_rejected_match_or_changed_decision_marks_the_record():
    setup()
    decide_all()
    publish_by_hand()
    store.write_json(GROUP, {"id": "g-000000000001", "state": "rejected", "records": [rec("site-a", CID_A), rec("site-b", CID_B)]})
    s = state()
    assert s["state"] == "out_of_date" and "match_rejected" in {c["what"] for c in s["changes"]}
    setup()
    decide_all()
    publish_by_hand()
    decide(op="field", field="name", choice="pick", candidate=1)
    assert {c["what"] for c in state()["changes"]} == {"decisions"}


def test_an_old_record_reads_not_known_and_a_moved_draft_leaves_it_behind():
    setup()
    publish_by_hand(fingerprint=False)
    s = state()
    assert s["state"] == "not_known" and s["text"].startswith("Not known")
    assert multipitch.convert(store.read_json(RECORD))["currency"]["state"] == "not_known"
    # the draft moved to another crag: the record under the old crag is left behind
    new = f"{P}/draft/altra-cima/{ROUTE}.json"
    store.write_json(new, store.read_json(DRAFT))
    store.delete(DRAFT)
    store.append_jsonl(f"{P}/draft/_moves.jsonl", {"from": DRAFT, "to": new})
    s = state()
    assert s["state"] == "left_behind" and s["now"] == new and "altra-cima/via-finta" in s["changes"][0]["text"]
    store.delete(new)
    s = state()
    assert s["state"] == "left_behind" and s["now"] is None and s["changes"][0]["what"] == "draft_gone"


def test_the_converter_carries_the_state_and_the_banner():
    setup()
    decide_all()
    r = publish_by_hand()
    assert multipitch.convert(r)["currency"] == {"state": "current", "label": "current", "banner": None, "changes": []}
    rebuild(length_a=320)
    c = multipitch.convert(r)["currency"]
    assert c["state"] == "out_of_date" and c["banner"].startswith("Out of date. What it was built on changed after publishing.")
    assert multipitch.convert({**copy.deepcopy(r), "key": None})["currency"]["state"] == "not_known"


def test_the_inbox_lists_both_marks_for_a_person():
    setup()
    decide_all()
    publish_by_hand()
    box = {i["kind"]: i for i in actions.dispatch("inbox.list", HUMAN, research_id=RID)["waiting_for_human"]}
    assert not {"decisions_out_of_date", "published_out_of_date", "published_left_behind"} & set(box)
    rebuild(length_a=320)
    box = {i["kind"]: i for i in actions.dispatch("inbox.list", HUMAN, research_id=RID)["waiting_for_human"]}
    d, p = box["decisions_out_of_date"], box["published_out_of_date"]
    assert d["items"] == [DRAFT] and d["who"] == "human" and d["stage"] == "review" and d["details"][0]["counts"] == {"out_of_date": 1}
    assert p["items"] == [RECORD] and p["who"] == "human" and p["stage"] == "publish"
    assert d["blocks"] is False and p["blocks"] is False      # marks only: nothing is blocked

import json

import pytest

from research import cli
from research.core import actions, store
from research.core.actions import ActionError, PermissionDenied
from research.stages import review
from research.tests.conftest import AGENT, HUMAN

RID = "italy/veneto/tre-cime-ab12"
P = f"research/{RID}"
CRAG, ROUTE = "cima-grande", "comici"
ROUTE_ARGS = {"research_id": RID, "crag": CRAG, "route": ROUTE}
NAT_A = f"{P}/extract/ukc/comici.json"        # copyrighted source
NAT_B = f"{P}/extract/thecrag/comici.json"    # open licence source
CAP_A = f"{P}/capture/ukc/aaaaaaaaaaaaaaaa.html"
CAP_B = f"{P}/capture/thecrag/bbbbbbbbbbbbbbbb.html"
PIC_OPEN = f"{P}/capture/thecrag/cccccccccccccccc.jpg"
PIC_CLOSED = f"{P}/capture/ukc/dddddddddddddddd.jpg"
PROSE = "A classic line up the north face following cracks and chimneys to the summit ridge"
DESCENT_QUOTE = "Abseil 4 x 25 m from bolted anchors down the gully"


def ev(capture, quote):
    return [{"capture": capture, "quote": quote}]


def fld(value, as_written, capture):
    return {"value": value, "as_written": as_written, "evidence": ev(capture, as_written)}


def cand(record, value, original, **kw):
    return {"record": record, "value": value, "original": original, **kw}


def dfield(cands, best=0, disputed=False):
    return {"candidates": cands, "best": best, "agree": 1 if disputed else len(cands), "disputed": disputed}


def make_fixture(descent=True):
    for key, cid, url, rights in [
            (CAP_A, "aaaaaaaaaaaaaaaa", "https://ukc.example/comici", "copyrighted"),
            (CAP_B, "bbbbbbbbbbbbbbbb", "https://thecrag.example/comici", "open_licence"),
            (PIC_OPEN, "cccccccccccccccc", "https://thecrag.example/topo.jpg", "open_licence"),
            (PIC_CLOSED, "dddddddddddddddd", "https://ukc.example/topo.jpg", "copyrighted")]:
        store.write_bytes(key, b"raw")
        store.write_json(key.rsplit(".", 1)[0] + ".json",
                         {"capture_id": cid, "source": "x", "url": url, "status": "ok",
                          "fetched_at": "2026-12-01", "raw_key": key, "rights": rights,
                          "lineage": {"research_id": RID, "run": "capture-1", "stage": "capture",
                                      "created_at": "t", "actor": AGENT, "derived_from": []}})
    store.write_json(NAT_A, {"source": "ukc", "source_url": "https://ukc.example/comici", "capture": CAP_A})
    store.write_json(NAT_B, {"source": "thecrag", "source_url": "https://thecrag.example/comici", "capture": CAP_B})
    approach = {"text": fld("Walk from the Auronzo hut", "Walk from the Auronzo hut", CAP_B), "steps": [],
                "pictures": [{"picture": PIC_OPEN, "capture": CAP_B, "caption": "topo"},
                             {"picture": PIC_CLOSED, "capture": CAP_A, "caption": "guidebook"}],
                "map_features": [{"kind": "parking", "label": "Auronzo",
                                  "geometry": {"type": "Point", "coordinates": [12.29, 46.61]},
                                  "evidence": ev(CAP_B, "park at Auronzo")}]}
    desc_section = {"method": fld("abseil", "Abseil", CAP_A), "text": fld(DESCENT_QUOTE, DESCENT_QUOTE, CAP_A),
                    "steps": [], "abseil_count": fld(4, "4 x 25 m", CAP_A), "abseils": [], "rope_length": None,
                    "pictures": [],
                    "map_features": [{"kind": "abseil_anchor", "label": "first anchor",
                                      "geometry": {"type": "Point", "coordinates": [12.30, 46.62]},
                                      "evidence": ev(CAP_A, DESCENT_QUOTE)}]}
    fields = {
        "name": dfield([cand(NAT_A, "Comici", fld("Comici", "Via Comici", CAP_A)),
                        cand(NAT_B, "Comici", fld("Comici", "Comici-Dimai", CAP_B))]),
        "length": dfield([cand(NAT_A, {"value": 300, "unit": "m"}, fld({"value": 300, "unit": "m"}, "300 m", CAP_A)),
                          cand(NAT_B, {"value": 350, "unit": "m"}, fld({"value": 350, "unit": "m"}, "350m", CAP_B))],
                         best=0, disputed=True),
        "description": dfield([cand(NAT_A, PROSE, fld(PROSE, PROSE, CAP_A))]),
        "approach": dfield([cand(NAT_B, approach, approach)]),
    }
    if descent:
        fields["descent"] = dfield([cand(NAT_A, desc_section, desc_section)], best=None)
    draft = {"research_id": RID, "crag": CRAG, "route": ROUTE, "match_group": f"{P}/match/group-1.json",
             "fields": fields,
             "pitches": [
                 {"number": 1, "fields": {"grade": dfield(
                     [cand(NAT_A, {"value": "VII", "system": "uiaa"}, fld({"value": "VII", "system": "uiaa"}, "VII", CAP_A)),
                      cand(NAT_B, {"value": "VI+", "system": "uiaa"}, fld({"value": "VI+", "system": "uiaa"}, "VI+", CAP_B))],
                     disputed=True)}},
                 {"number": 2, "fields": {"length": dfield(
                     [cand(NAT_B, {"value": 40, "unit": "m"}, fld({"value": 40, "unit": "m"}, "40 m", CAP_B))])}}],
             "lineage": {"research_id": RID, "run": "normalise-1", "stage": "normalise", "created_at": "t",
                         "actor": AGENT, "derived_from": [NAT_A, NAT_B]}}
    store.write_json(f"{P}/draft/{CRAG}/{ROUTE}.json", draft)
    store.write_json(f"{P}/brief.json", {"research_id": RID})
    return draft


def decide(actor=HUMAN, **kw):
    return actions.dispatch("review.decide", actor, **ROUTE_ARGS, **kw)


def suggest(actor=AGENT, **kw):
    return actions.dispatch("review.suggest", actor, **ROUTE_ARGS, **kw)


@pytest.fixture(autouse=True)
def fixture():
    make_fixture()


def test_get_disputed_first_with_wording_and_captures():
    v = actions.dispatch("review.get", AGENT, **ROUTE_ARGS)
    assert [f["field"] for f in v["disputed"]] == ["length"]
    assert {f["field"] for f in v["agreed"]} == {"name", "description", "approach", "descent"}
    length = v["disputed"][0]
    assert [c["original_wording"] for c in length["candidates"]] == ["300 m", "350m"]
    assert length["candidates"][1]["captures"] == [CAP_B]
    assert length["suggestion"]["candidate"] == 0
    assert v["pitches"][0]["disputed"][0]["target"] == "p1:grade"
    assert v["pitches"][1]["agreed"][0]["target"] == "p2:length"
    assert v["open_disputes"] == ["length", "p1:grade"]
    assert v["sections"]["approach"]["map_features"][0]["origin"] == "from_source"
    assert v["sections"]["descent"]["human_only"] is True
    assert v["sections"]["descent"]["map_features"][0]["kind"] == "abseil_anchor"
    descent = next(f for f in v["agreed"] if f["field"] == "descent")
    assert descent["suggestion"] is None and descent["descent"] is True


def test_decide_is_human_only_on_dispatch_function_and_cli(capsys):
    with pytest.raises(PermissionDenied):
        decide(AGENT, op="field", field="length", choice="accept")
    with pytest.raises(PermissionDenied):  # the function itself checks too
        review.decide(AGENT, **ROUTE_ARGS, op="field", field="length", choice="accept")
    rc = cli.main(["review.decide", "--actor-kind", "agent", f"research_id={RID}", f"crag={CRAG}",
                   f"route={ROUTE}", "op=field", "field=length", "choice=accept"])
    assert rc == 1 and "PermissionDenied" in capsys.readouterr().err
    log = store.read_jsonl(f"{P}/log.jsonl")
    assert [e["outcome"] for e in log] == ["denied", "denied"]
    assert not store.exists(f"{P}/draft/{CRAG}/{ROUTE}.decisions.json")


def test_several_attributed_values_and_draft_untouched():
    before = (store.read_bytes(f"{P}/draft/{CRAG}/{ROUTE}.json"), store.read_bytes(NAT_A), store.read_bytes(NAT_B))
    r = decide(op="field", field="length", choice="several", values=[{"candidate": 0}, {"candidate": 1}])
    assert r["version"] == 1 and r["warning"] is None
    d = store.read_json(r["key"])["fields"]["length"]
    assert [(x["value"]["value"], x["record"]) for x in d["values"]] == [(300, NAT_A), (350, NAT_B)]
    assert d["actor"] == HUMAN and d["at"]
    r = decide(op="field", field="grade", pitch=1, choice="type", value={"value": "VII-", "system": "uiaa"})
    d = store.read_json(r["key"])["fields"]["p1:grade"]
    assert d["values"][0]["entered_by_curator"] is True and d["values"][0]["record"] is None
    assert before == (store.read_bytes(f"{P}/draft/{CRAG}/{ROUTE}.json"), store.read_bytes(NAT_A), store.read_bytes(NAT_B))
    with pytest.raises(ActionError):
        decide(op="field", field="length", choice="several", values=[{"candidate": 0}])
    with pytest.raises(LookupError):
        decide(op="field", field="nope", choice="accept")


def test_stale_version_warns_but_saves():
    a = decide(op="field", field="length", choice="pick", candidate=1, seen_version=0)
    assert a["warning"] is None
    b = decide({"kind": "human", "name": "dan"}, op="field", field="grade", pitch=1, choice="accept", seen_version=1)
    assert b["warning"] is None and b["version"] == 2
    c = decide(op="field", field="length", choice="accept", seen_version=1)  # opened before dan saved
    assert "version 1, now 2" in c["warning"] and "dan" in c["warning"] and c["version"] == 3
    assert store.read_json(c["key"])["fields"]["length"]["choice"] == "accept"


def test_descent_rules():
    with pytest.raises(ActionError, match="no suggestion"):
        decide(op="field", field="descent", choice="accept")
    r = decide(op="field", field="descent", choice="pick", candidate=0)
    d = store.read_json(r["key"])["fields"]["descent"]
    assert d["values"][0]["evidence"] and d["values"][0]["entered_by_curator"] is False
    r = decide(op="field", field="descent", choice="type", value={"method": "abseil", "note": "checked on site"})
    assert store.read_json(r["key"])["fields"]["descent"]["values"][0]["entered_by_curator"] is True
    # agents: no values at all, only a pointer at a source quote
    for kw in ({"choice": "pick", "candidate": 0}, {"choice": "type", "value": "walk off"}, {"value": None}):
        with pytest.raises(PermissionDenied):
            suggest(field="descent", reasons="looks right", **kw)
    s = suggest(field="descent", candidate=0, quote="4 x 25 m", reasons="the source states the abseils here")
    assert s["suggestion"]["kind"] == "points_at_quote" and s["suggestion"]["evidence"][0]["capture"] == CAP_A
    with pytest.raises(ActionError, match="not in the candidate"):
        suggest(field="descent", candidate=0, quote="walk off to the east", reasons="x")
    with pytest.raises(ActionError, match="do state the descent"):
        decide(op="descent_not_stated")
    with pytest.raises(PermissionDenied):
        review.decide(AGENT, **ROUTE_ARGS, op="field", field="descent", choice="pick", candidate=0)


def test_descent_feature_needs_human():
    v = actions.dispatch("review.get", HUMAN, **ROUTE_ARGS)
    fid = v["sections"]["descent"]["map_features"][0]["id"]
    with pytest.raises(PermissionDenied):
        decide(AGENT, op="keep_feature", feature_id=fid)
    decide(op="keep_feature", feature_id=fid)
    v = actions.dispatch("review.get", HUMAN, **ROUTE_ARGS)
    assert v["sections"]["descent"]["map_features"][0]["decision"]["op"] == "keep"


def test_suggestions_never_count_as_decisions():
    suggest(field="length", choice="pick", candidate=1, reasons="the newer topo says 350 m")
    v = actions.dispatch("review.get", HUMAN, **ROUTE_ARGS)
    assert "length" in v["open_disputes"] and v["decisions"]["fields"] == {} and v["version"] == 0
    assert v["disputed"][0]["suggested_decisions"][0]["reasons"] == "the newer topo says 350 m"
    assert v["suggestions"][0]["by"] == AGENT


def test_map_features_add_move_delete():
    r = decide(op="add_feature", section="approach", kind="route_start",
               geometry={"type": "Point", "coordinates": [12.301, 46.618]}, label="start")
    assert r["feature_id"] == "cur-1"
    v = actions.dispatch("review.get", HUMAN, **ROUTE_ARGS)
    feats = {f["id"]: f for f in v["sections"]["approach"]["map_features"]}
    assert feats["cur-1"]["origin"] == "placed_by_curator" and feats["cur-1"]["placed_by"] == HUMAN
    src = next(f for f in feats if f.startswith("src:"))
    assert feats[src]["origin"] == "from_source"
    decide(op="move_feature", feature_id=src, geometry={"type": "Point", "coordinates": [12.0, 46.0]})
    decide(op="delete_feature", feature_id="cur-1")
    v = actions.dispatch("review.get", HUMAN, **ROUTE_ARGS)
    feats = {f["id"]: f for f in v["sections"]["approach"]["map_features"]}
    assert feats[src]["origin"] == "placed_by_curator" and feats[src]["geometry"]["coordinates"] == [12.0, 46.0]
    assert feats[src]["record"] == NAT_B and feats["cur-1"]["deleted"] is True
    # an abseil anchor added by a curator goes into the descent section
    r = decide(op="add_feature", section="approach", kind="abseil_anchor",
               geometry={"type": "Point", "coordinates": [1, 2]})
    v = actions.dispatch("review.get", HUMAN, **ROUTE_ARGS)
    assert r["feature_id"] in {f["id"] for f in v["sections"]["descent"]["map_features"]}


def test_evidence_of_keeps_path_evidence_from_databases():
    from research.stages.review import evidence_of
    ev = {"capture": "research/x/capture/camptocamp/abc.json", "quote": "IV+",
          "path": "$.payload.routes[3].global_rating", "key": "global_rating"}
    assert evidence_of({"value": "IV+", "as_written": "IV+", "evidence": [ev]}) == [ev]

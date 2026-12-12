"""The questions answered before publishing (Michel, 2026-12-12): names and grades are not
copied text, a route with the same name as a published one waits for an answer, a route no
source places at a crag waits for a person to place it, and twin crag folders are one
question. Made-up records only."""
import copy

import pytest

from research.core import actions, store
from research.core.actions import ActionError, PermissionDenied
from research.core.schemas import validate
from research.export import multipitch
from research.stages import match, normalise, placing, publish
from research.tests.conftest import AGENT, HUMAN, clear_safety
from research.tests.test_publish import KEY, decide_everything, pub
from research.tests.test_review import (CAP_A, CRAG, NAT_A, P, RID, ROUTE, ROUTE_ARGS, cand, decide, dfield, fld,
                                        make_fixture)

LONG_NAME = "La via dei camini e delle fessure della parete nord"   # ten words, from the copyrighted page


@pytest.fixture(autouse=True)
def fixture():
    make_fixture()


def d(name, actor=HUMAN, **kw):
    return actions.dispatch(name, actor, research_id=RID, **kw)


def second_draft(crag=CRAG, route="comici-bis", name="Comici", nat=f"{P}/extract/other/comici-bis.json"):
    """Another made-up draft of the research, with its own source record."""
    draft = copy.deepcopy(store.read_json(f"{P}/draft/{CRAG}/{ROUTE}.json"))
    draft.update(crag=crag, route=name,
                 match_group=f"{P}/match/group-{route}.json")
    store.write_json(nat, {"source": "other", "source_url": "https://other.example/x", "capture": CAP_A})
    for f in draft["fields"].values():
        for c in f["candidates"]:
            c["record"] = nat
    for p in draft["pitches"]:
        for f in p["fields"].values():
            for c in f["candidates"]:
                c["record"] = nat
    draft["fields"]["name"] = dfield([cand(nat, name, fld(name, name, CAP_A))])
    store.write_json(f"{P}/draft/{crag}/{route}.json", draft)
    return {"research_id": RID, "crag": crag, "route": route}


def decide_all(args):
    kw = {k: v for k, v in args.items() if k != "research_id"}
    d("review.decide", **kw, op="field", field="length", choice="pick", candidate=0)
    d("review.decide", **kw, op="field", field="grade", pitch=1, choice="pick", candidate=0)
    d("review.decide", **kw, op="field", field="descent", choice="type", cite=0, value={"text": "Four abseils."})
    fid = d("review.get", **kw)["sections"]["descent"]["map_features"][0]["id"]
    d("review.decide", **kw, op="keep_feature", feature_id=fid)
    d("review.decide", **kw, op="field", field="description", choice="type", value="Cracks to the ridge.")
    clear_safety(**args)


# -- B: names and grades are facts -----------------------------------------------------

def test_a_long_name_from_a_copyrighted_page_is_not_refused():
    draft = store.read_json(f"{P}/draft/{CRAG}/{ROUTE}.json")
    draft["fields"]["name"] = dfield([cand(NAT_A, LONG_NAME, fld(LONG_NAME, LONG_NAME, CAP_A))])
    draft["fields"]["first_ascent"] = dfield([cand(NAT_A, LONG_NAME + " 1931", fld(LONG_NAME + " 1931", LONG_NAME + " 1931", CAP_A))])
    store.write_json(f"{P}/draft/{CRAG}/{ROUTE}.json", draft)
    decide_everything()
    assert pub(check=True)["ready"]
    assert not publish.copied_from([LONG_NAME], publish.protected_prose(draft))   # names are not in the prose either
    assert publish.is_fact_not_prose("grade", 3) and not publish.is_fact_not_prose("description", 3)


def test_quote_marks_only_the_safety_facts():
    assert all(publish.may_quote(f) for f in ("descent.text", "descent.methods.2", "descent.stations.1", "descent.abseil.3.length",
                                             "descent.abseil_count", "descent.rope_length", "ropes.1", "retreat.2", "abseils_on_route.1"))
    # second round, 2026-12-12: protection, gear, approach and parking join the list
    assert all(publish.may_quote(f) for f in ("protection.style.1", "protection.own_gear.2", "protection.belays.1",
                                             "protection.fixed_gear.3", "protection.style[0]", "gear", "approach.text",
                                             "approach.time", "approach.step.2", "approach.ways.1", "approach.difficulty.1",
                                             "parking.text", "parking.time", "parking.step.1", "parking.ways.2"))
    assert not any(publish.may_quote(f) for f in ("description", "access_text", "restriction_text", "history",
                                                 "conditions.hazards.1", "conditions.aspect.1", "flags.1", "name"))
    assert not publish.may_quote("descent.text", 2) and not publish.may_quote("description", 1)


def test_the_published_page_shows_a_quote_with_its_site():
    rec = {"key": KEY, "fields": {"descent.text": {"decision": "picked", "values": [
        {"value": "Abseil the gully from the big ledge in four long steps", "quoted_from": {"site": "ukc.example", "url": None},
         "attribution": {"kind": "source", "record": NAT_A, "evidence": [{"capture": CAP_A, "quote": "x"}]}}]}}}
    v = multipitch.convert(rec)["climbData"]["descent"][0]["values"][0]
    assert v["quote"] == {"site": "ukc.example"} and v["text"].startswith("Abseil the gully")


# -- C: the same name ------------------------------------------------------------------

def test_same_name_blocks_until_a_person_answers():
    decide_everything()
    pub()
    other = second_draft()
    decide_all(other)
    chk = publish.publish_route(HUMAN, **other, check=True)
    same = [p for p in chk["problems"] if p["target"] == "same_name"]
    assert len(same) == 1 and same[0]["records"] == [KEY] and same[0]["existing"]["name"] == "Comici"
    assert chk["same_name"] == same and chk["this_route"]["name"] == "Comici"
    box = {i["kind"]: i for i in d("inbox.list", AGENT)["waiting_for_human"]}
    assert box["same_names"]["details"][0]["existing"] == KEY and box["same_names"]["who"] == "human"
    with pytest.raises(PermissionDenied):
        d("publish.same_name", AGENT, **{k: v for k, v in other.items() if k != "research_id"}, existing=KEY, answer="different_route", note="x y z")
    args = {k: v for k, v in other.items() if k != "research_id"}
    with pytest.raises(ActionError, match="note"):
        d("publish.same_name", **args, existing=KEY, answer="different_route", note="other")
    d("publish.same_name", **args, existing=KEY, answer="same_route")
    p = next(p for p in publish.publish_route(HUMAN, **other, check=True)["problems"] if p["target"] == "same_name")
    assert "Merge the two in Match" in p["problem"]
    d("publish.same_name", **args, existing=KEY, answer="different_route", note="other face, other first ascent")
    r = publish.publish_route(HUMAN, **other, accept_ungated=True)
    rec = store.read_json(r["key"])
    validate("curated-record", rec)
    assert [(a["existing"], a["answer"], a["note"]) for a in rec["same_name_answers"]] == \
        [(KEY, "different_route", "other face, other first ascent")]
    dec = store.read_json(f"{P}/draft/{CRAG}/comici-bis.decisions.json")
    assert dec["same_name"][KEY]["actor"] == HUMAN
    # a new version of either record is not asked again for that pair
    assert not [p for p in pub(check=True)["problems"] if p["target"] == "same_name"]
    assert pub()["version"] == 2


def test_a_name_folded_the_same_way_matches_and_an_unrelated_one_does_not():
    decide_everything()
    pub()
    other = second_draft(route="comici-x", name="  COMICÍ! ")
    decide_all(other)
    assert any(p["target"] == "same_name" for p in publish.publish_route(HUMAN, **other, check=True)["problems"])
    third = second_draft(route="dimai", name="Dimai", nat=f"{P}/extract/other/dimai.json")
    decide_all(third)
    assert not any(p["target"] == "same_name" for p in publish.publish_route(HUMAN, **third, check=True)["problems"])


# -- D: the crag -------------------------------------------------------------------------

def roster(*crags):
    store.write_json(f"{P}/roster.json", {"research_id": RID, "crags": [
        {"id": ids_, "name": name, "other_names": [], "lat": 46.6, "lon": 12.3, "routes": [], "sources": []} for ids_, name in crags]})


def test_a_draft_with_no_crag_waits_until_a_person_places_it():
    roster(("cima-piccola", "Cima Piccola"))
    args = second_draft(crag="unknown-crag", route="nameless", name="Nameless", nat=f"{P}/extract/other/nameless.json")
    decide_all(args)
    probs = publish.publish_route(HUMAN, **args, check=True)["problems"]
    assert [p["target"] for p in probs] == ["crag"]
    box = {i["kind"]: i for i in d("inbox.list", AGENT)["waiting_for_human"]}
    assert box["crags_to_place"]["items"] == [f"{P}/draft/unknown-crag/nameless.json"]
    q = d("review.crag_questions", AGENT)
    assert [(o["name"], o["from"], o["position"]) for o in q["options"]] == [("Cima Piccola", "roster", True), ("cima-grande", "sources", None)]
    kw = {"crag": "unknown-crag", "route": "nameless"}
    with pytest.raises(PermissionDenied):
        d("review.place_crag", AGENT, **kw, choice="not_known", note="no page names it")
    with pytest.raises(ActionError, match="not a crag"):
        d("review.place_crag", **kw, choice="picked", to_crag="Somewhere Else")
    r = d("review.place_crag", **kw, choice="picked", to_crag="Cima Piccola")
    assert (r["crag"], r["route"]) == ("cima-piccola", "nameless")
    assert not store.exists(f"{P}/draft/unknown-crag/nameless.json")
    moved = {"research_id": RID, "crag": "cima-piccola", "route": "nameless"}
    assert store.read_json(f"{P}/draft/cima-piccola/nameless.json")["crag"] == "Cima Piccola"
    chk = publish.publish_route(HUMAN, **moved, check=True)   # decisions and the safety check went with it
    assert not [p for p in chk["problems"] if p["target"] != "gate"], chk["problems"]
    out = publish.publish_route(HUMAN, **moved, accept_ungated=True)
    rec = store.read_json(out["key"])
    assert out["key"] == f"record/italy/veneto/cima-piccola/nameless.json"
    assert rec["crag_placement"]["choice"] == "picked" and rec["crag_placement"]["crag"] == "Cima Piccola"
    validate("curated-record", rec)
    row = next(x for x in d("web.published_map", AGENT)["routes"] if x["route"] == "nameless")
    assert row["position"]["lat"] == 46.6 and "crag not known" not in row["flags"]
    # normalise keeps the person's crag: the next draft of that route is built there
    assert normalise.placed_crag([f"{P}/draft/cima-piccola/nameless.json"]) == "Cima Piccola"


def test_crag_not_known_needs_a_note_and_publishes_flagged():
    args = second_draft(crag="unknown-crag", route="nameless", name="Nameless", nat=f"{P}/extract/other/nameless.json")
    decide_all(args)
    kw = {"crag": "unknown-crag", "route": "nameless"}
    with pytest.raises(ActionError, match="note"):
        d("review.place_crag", **kw, choice="not_known", note="none")
    d("review.place_crag", **kw, choice="not_known", note="no page names the crag")
    assert not [p for p in publish.publish_route(HUMAN, **args, check=True)["problems"] if p["target"] == "crag"]
    rec = store.read_json(publish.publish_route(HUMAN, **args, accept_ungated=True)["key"])
    assert rec["crag_placement"]["choice"] == "not_known" and rec["key"].startswith("record/italy/veneto/unknown-crag/")
    with pytest.raises(ActionError):   # a crag a source states is never placed this way
        d("review.place_crag", crag=CRAG, route=ROUTE, choice="not_known", note="no page names the crag")


def test_twin_folders_are_one_question_and_same_moves_the_routes(monkeypatch):
    assert placing.are_twins("pala-del-gallo", "pala-del-gallu") and placing.are_twins("la-pala-del-gallo", "pala-del-gallo")
    assert placing.are_twins("sasso", "sasso-ovest") and not placing.are_twins("monte-di-sasso", "costa-di-sasso")
    a = second_draft(crag="pala-del-gallo", route="alfa", name="Alfa", nat=f"{P}/extract/other/alfa.json")
    b = second_draft(crag="pala-del-gallu", route="beta", name="Beta", nat=f"{P}/extract/other/beta.json")
    for args, name in ((a, "Pala del Gallo"), (b, "PALA DEL GALLU")):
        k = f"{P}/draft/{args['crag']}/{args['route']}.json"
        store.write_json(k, {**store.read_json(k), "crag": name})
    monkeypatch.setattr(match, "load_records", lambda rid: {f"{P}/extract/other/alfa.json": {"crag": {"value": "Pala del Gallo"}},
                                                            f"{P}/extract/other/beta.json": {"crag": {"value": "PALA DEL GALLU"}}})
    decide_all(a)
    assert any("nearly identical" in p["problem"] for p in publish.publish_route(HUMAN, **a, check=True)["problems"])
    box = {i["kind"]: i for i in d("inbox.list", AGENT)["waiting_for_human"]}
    assert box["crag_twins"]["items"] == ["pala-del-gallo|pala-del-gallu"]
    with pytest.raises(PermissionDenied):
        d("review.same_crag", AGENT, crags=["pala-del-gallo", "pala-del-gallu"], answer="different")
    with pytest.raises(ActionError, match="which name"):
        d("review.same_crag", crags=["pala-del-gallo", "pala-del-gallu"], answer="same")
    r = d("review.same_crag", crags=["pala-del-gallo", "pala-del-gallu"], answer="same", main="Pala del Gallo")
    g = store.read_json(r["group"])
    assert g["state"] == "confirmed" and g["main"] == "Pala del Gallo" and g["decided_by"] == HUMAN
    validate("match-group", g)
    assert store.exists(f"{P}/draft/pala-del-gallo/beta.json") and not store.exists(f"{P}/draft/pala-del-gallu/beta.json")
    assert store.read_json(f"{P}/draft/pala-del-gallo/beta.json")["crag_alternates"] == ["PALA DEL GALLU"]
    assert normalise.crag_names(RID)["PALA DEL GALLU"][0] == "Pala del Gallo"   # normalise keeps the person's name
    assert placing.twins(RID) == []
    assert not any(p["target"] == "crag" for p in publish.publish_route(HUMAN, **a, check=True)["problems"])


def test_twin_answered_different_is_not_asked_again(monkeypatch):
    second_draft(crag="sasso", route="gamma", name="Gamma", nat=f"{P}/extract/other/gamma.json")
    second_draft(crag="sasso-ovest", route="delta", name="Delta", nat=f"{P}/extract/other/delta.json")
    for crag, route, name in (("sasso", "gamma", "Sasso"), ("sasso-ovest", "delta", "Sasso Ovest")):
        k = f"{P}/draft/{crag}/{route}.json"
        store.write_json(k, {**store.read_json(k), "crag": name})
    monkeypatch.setattr(match, "load_records", lambda rid: {f"{P}/extract/other/gamma.json": {"crag": {"value": "Sasso"}},
                                                            f"{P}/extract/other/delta.json": {"crag": {"value": "Sasso Ovest"}}})
    assert [t["id"] for t in placing.twins(RID)] == ["sasso|sasso-ovest"]
    d("review.same_crag", crags=["sasso", "sasso-ovest"], answer="different", note="a sector of its own")
    assert placing.twins(RID) == []
    assert store.exists(f"{P}/draft/sasso-ovest/delta.json")

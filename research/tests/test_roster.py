"""Roster stage, brief.update and the Camptocamp summit handling. No network."""
import json
from pathlib import Path

import pytest

from ingest import runstore, schema as ingest_schema
from ingest.sources import camptocamp
from research.core import actions, ids, lineage, store
from research.core.schemas import validate
from research.stages import brief, roster
from research.tests.conftest import AGENT, HUMAN
from research.tests.test_brief import fake_geocoder

FIX = Path(__file__).parent / "fixtures"
C2C = json.loads((FIX / "camptocamp_summit.json").read_text())
OSM = json.loads((Path(__file__).parents[2] / "ingest/tests/fixtures/osm_overpass_sample.json").read_text())
EXTRA = []   # more (item, payload) camptocamp captures for one test
C2C_ITEM = {"kind": "crag", "id": "40595", "name": "Cima Grande di Lavaredo",
            "lat": 46.6195, "lon": 12.3024, "wtyp": "summit"}


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(brief, "GEOCODER", fake_geocoder)
    monkeypatch.setattr(runstore, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(roster, "LEGACY_DIR", tmp_path / "absent")
    calls = []
    EXTRA.clear()

    def fake_ingest(bbox, sources, caps):
        calls.append((bbox, list(sources), caps))
        run = runstore.Run.create(bbox, list(sources), caps, {})
        if "camptocamp" in sources:
            run.save_raw("camptocamp", C2C_ITEM, C2C)
            for item, payload in EXTRA:
                run.save_raw("camptocamp", item, payload)
        if "osm" in sources:
            run.save_raw("osm", {"kind": "bbox", "id": "46.59,12.26,46.65,12.34"}, OSM)
        for s in sources:
            run.set_status(s, "done")
        return run.run_id
    monkeypatch.setattr(roster, "INGEST", fake_ingest)
    return calls


def _open(**kw):
    return actions.dispatch("brief.open", HUMAN, place="Tre Cime di Lavaredo", radius_km=6, **kw)["research_id"]


def _routes(rid):
    doc = actions.dispatch("roster.get", AGENT, research_id=rid)["roster"]
    return doc, {r["id"]: r for c in doc["crags"] for r in c["routes"]}


def _every_artefact_valid(rid):
    p = f"research/{rid}"
    n = 0
    for k in store.list_keys(p):
        if k.endswith(".capture.json"):
            validate("capture", store.read_json(k)); n += 1
        elif "/extract/" in k:
            validate("native-record", store.read_json(k)); n += 1
        elif k.endswith(lineage.SIDECAR):
            assert set(store.read_json(k)) >= {"research_id", "run", "stage", "derived_from"}
    validate("roster", store.read_json(f"{p}/roster.json"))
    validate("brief", store.read_json(f"{p}/brief.json"))
    return n


# --- brief.update ------------------------------------------------------------

def test_brief_update_keeps_id_recomputes_box_and_logs():
    rid = _open()
    before = actions.dispatch("brief.get", AGENT, research_id=rid)["brief"]
    r = actions.dispatch("brief.update", AGENT, research_id=rid, languages=["it", "de"], radius_km=3,
                         route_filter={"min_pitches": 3, "min_length_m": 100})
    b = store.read_json(f"research/{rid}/brief.json")
    validate("brief", b)
    assert b["research_id"] == rid and r["run"] == "brief-2"
    assert b["languages"] == ["it", "de", "en"]
    assert b["bbox"] == brief.bbox(b["place"]["lat"], b["place"]["lon"], 3) != before["bbox"]
    assert b["route_filter"] == {"min_pitches": 3, "min_length_m": 100}
    assert set(r["changed"]) == {"radius_km", "bbox", "languages", "route_filter"}
    run = store.read_json(f"research/{rid}/runs/brief-2.json")
    assert run["params"]["update"]["languages"]["from"] == ["it", "en"]
    assert store.read_jsonl(f"research/{rid}/log.jsonl")[-1]["action"] == "brief.update"
    # no change -> no new run
    assert actions.dispatch("brief.update", HUMAN, research_id=rid, languages=["it", "de", "en"])["run"] is None


def test_brief_update_unknown_research():
    with pytest.raises(LookupError):
        actions.dispatch("brief.update", HUMAN, research_id="italy/veneto/nope-0000", radius_km=2)


# --- camptocamp summits --------------------------------------------------------

def test_camptocamp_summit_parse_filters_activities_and_tags_grades():
    out = camptocamp.parse(C2C_ITEM, C2C, (46.5, 12.2, 46.7, 12.4))
    (c,) = out["crags"]
    assert ingest_schema.validate(c) == []
    routes = {r["name"]: r for r in c["routes"]}
    assert "Tour des Tre Cime" not in routes            # hiking route dropped
    assert routes["Spigolo Giallo"]["grade"] == {"value": "6a", "system": "french"}
    assert routes["Mazzorana - Milani (JZ raz)"]["grade"] == {"value": "TD-", "system": "alpine"}
    assert "multi-pitch" in routes["Spigolo Giallo"]["disciplines"]
    assert c["rock_type"] == "dolomite"


def test_camptocamp_plan_and_fetch_cover_summits(monkeypatch):
    seen = []
    listing = {"total": 2, "documents": [
        {"document_id": 40595, "waypoint_type": "summit", "locales": [{"lang": "it", "title": "Cima Grande"}],
         "geometry": {"geom": json.dumps({"type": "Point", "coordinates": [1369500.0, 5880100.0]})}},
        {"document_id": 7, "waypoint_type": "climbing_outdoor", "locales": [{"lang": "it", "title": "Falesia"}],
         "geometry": {"geom": json.dumps({"type": "Point", "coordinates": [1369600.0, 5880200.0]})}}]}

    def fake_get(path, params=None):
        seen.append((path, dict(params or {})))
        if path == "/waypoints":
            return listing
        if path == "/routes":
            return {"total": 0, "documents": []}
        return {"document_id": 1}
    monkeypatch.setattr(camptocamp, "_get", fake_get)
    items = camptocamp.plan((46.5, 12.2, 46.7, 12.4))
    assert seen[0][1]["wtyp"] == "climbing_outdoor,summit"
    assert [(i["id"], i["wtyp"]) for i in items] == [("40595", "summit"), ("7", "climbing_outdoor")]
    camptocamp.fetch(items[0]); camptocamp.fetch(items[1])
    route_calls = [p for path, p in seen if path == "/routes"]
    assert route_calls[0]["act"] == "rock_climbing,mountain_climbing" and "act" not in route_calls[1]
    assert "github" not in camptocamp.UA.lower()


# --- roster.build --------------------------------------------------------------

def test_build_writes_captures_natives_and_roster(offline):
    rid = _open()
    r = actions.dispatch("roster.build", AGENT, research_id=rid)
    assert offline[0][1] == ["camptocamp", "osm", "openbeta"]
    assert r["ingest_run"] and store.read_json(f"research/{rid}/runs/roster-1.json")["params"]["ingest_run"] == r["ingest_run"]
    assert r["sources"]["camptocamp"]["captures"] == 1 and r["sources"]["camptocamp"]["records"] == 3
    doc, routes = _routes(rid)
    assert _every_artefact_valid(rid) >= 2 + 3

    sg = routes["cima-grande-di-lavaredo/spigolo-giallo"]
    assert (sg["grade"]["value"], sg["grade"]["system"]) == ("6a", "french") and sg["length_m"] is None and sg["search"]
    assert sg["grade"]["parts"]["free"] == [{"value": "6a", "system": "french"}]   # parts under their own names
    assert sg["search_reason"] == "source states multi-pitch"
    src = sg["sources"][0]
    rec = store.read_json(src["record"])
    assert rec["language"] == "it" and rec["descent"] is None and rec["pitch_count"] is None
    ev = rec["name"]["evidence"][0]
    assert ev["capture"] == src["capture"] and ev["quote"] == "Spigolo Giallo"
    assert ev["path"] == "$.payload.routes[document_id=54558].locales[lang=it].title" and ev["key"] == "title"
    g = rec["grade"]["evidence"][0]
    assert g["path"] == "$.payload.routes[document_id=54558].rock_free_rating" and g["quote"] == "6a"
    assert "note" not in ev
    assert rec["crag"]["value"] == "Cima Grande di Lavaredo"
    assert lineage.read(src["record"])["derived_from"] == [src["capture"]]
    assert lineage.read(src["capture"])["stage"] == "capture"

    # multi-pitch stated without pitch count or length -> flagged, evidence in leftovers
    mm = routes["cima-grande-di-lavaredo/mazzorana-milani-jz-raz"]
    assert mm["pitches"] is None and mm["length_m"] is None and mm["search"]
    (left,) = store.read_json(mm["sources"][0]["record"])["leftovers"]
    assert left["evidence"]["quote"] == "multi"
    # single pitch, 25 m -> listed, not flagged
    assert not routes["cima-grande-di-lavaredo/monotiro-di-prova"]["search"]

    # OSM: values as written, unknown stays unflagged but listed
    comici = routes["cima-test-nordwand/comici"]
    assert comici["pitches"] == 17 and comici["search"]
    crec = store.read_json(comici["sources"][0]["record"])
    assert crec["pitch_count"]["as_written"] == "17" and crec["language"] == "und"
    assert not routes["cima-test-nordwand/via-dibona"]["search"]
    assert crec["first_ascent"] is None
    dib = store.read_json(routes["cima-test-nordwand/via-dibona"]["sources"][0]["record"])
    assert dib["first_ascent"] is None     # OSM `author` is not a first-ascent tag
    assert {o["key"]: o["value"] for o in dib["other_stated"]}["author"] == "A. Dibona; 1909"
    assert dib["grade"]["evidence"][0]["path"] == '$.payload.elements[type=node,id=201].tags["climbing:grade:uiaa"]'
    lonely = store.read_json(routes["unattached-osm-routes/lonely-line"]["sources"][0]["record"])
    assert lonely["length"] is None and lonely["crag"] is None   # "about 40" and the synthetic bucket


def test_tick_persists_across_rebuild_and_filter_changes():
    rid = _open()
    actions.dispatch("roster.build", AGENT, research_id=rid)
    dib = "cima-test-nordwand/via-dibona"
    actions.dispatch("roster.tick", HUMAN, research_id=rid, route_ids=[dib])
    _, routes = _routes(rid)
    assert routes[dib]["ticked"] and routes[dib]["search"]
    r2 = actions.dispatch("roster.build", AGENT, research_id=rid)
    assert r2["run"] == "roster-3"     # roster-2 was the tick
    doc, routes = _routes(rid)
    assert routes[dib]["ticked"] and routes[dib]["search"]
    assert len(routes) == r2["routes"] and len(routes["cima-grande-di-lavaredo/spigolo-giallo"]["sources"]) == 1
    actions.dispatch("roster.tick", HUMAN, research_id=rid, route_ids=[dib], ticked=False)
    _, routes = _routes(rid)
    assert not routes[dib]["ticked"] and not routes[dib]["search"]
    # untick a filter-passing route keeps it flagged by the filter
    mm = "cima-grande-di-lavaredo/mazzorana-milani-jz-raz"
    actions.dispatch("roster.tick", HUMAN, research_id=rid, route_ids=[mm], ticked=False)
    assert _routes(rid)[1][mm]["search"]
    with pytest.raises(LookupError):
        actions.dispatch("roster.tick", HUMAN, research_id=rid, route_ids=["nope/nope"])
    _every_artefact_valid(rid)


def test_browser_sources_only_when_asked_and_capped(offline):
    rid = _open()
    actions.dispatch("roster.build", AGENT, research_id=rid, sources=["ukc"])
    bbox, sources, caps = offline[0]
    assert sources == ["camptocamp", "osm", "openbeta", "ukc"]
    assert caps["max_crags"] and caps["max_pages"]


def test_legacy_routes_inside_radius(monkeypatch, tmp_path):
    root = tmp_path / "record"
    (root / "italy/dolomites/cima-grande").mkdir(parents=True)
    (root / "italy/dolomites/far").mkdir(parents=True)
    (root / "areas.json").write_text(json.dumps({"areas": [
        {"id": 1, "name": "Cima Grande di Lavaredo", "lat": 46.6190, "lon": 12.3030},
        {"id": 2, "name": "Far Crag", "lat": 46.0, "lon": 11.0}]}))
    (root / "italy/dolomites/cima-grande/spigolo-giallo.json").write_text(json.dumps({
        "id": 77, "name": "Spigolo  giallo", "area_id": 1, "original_grade": "VI",
        "grade_system_code": "UIAA", "length_m": 330, "pitches_count": 12,
        "descent_notes": "Abseil the north side.", "descent_method": None}))
    (root / "italy/dolomites/far/x.json").write_text(json.dumps({"id": 78, "name": "Far route", "area_id": 2}))
    monkeypatch.setattr(roster, "LEGACY_DIR", root)
    rid = _open()
    r = actions.dispatch("roster.build", AGENT, research_id=rid)
    assert r["sources"]["legacy"]["records"] == 1
    _, routes = _routes(rid)
    sg = routes["cima-grande-di-lavaredo/spigolo-giallo"]
    assert {s["source"] for s in sg["sources"]} == {"camptocamp", "legacy"}
    assert sg["other_names"] == ["Spigolo  giallo"]
    rec = store.read_json(next(s["record"] for s in sg["sources"] if s["source"] == "legacy"))
    assert rec["descent"]["text"]["value"] == "Abseil the north side." and rec["descent"]["method"] is None
    assert rec["descent"]["abseil_count"] is None and rec["pitch_count"]["value"] == 12
    cap = next(s["capture"] for s in sg["sources"] if s["source"] == "legacy")
    assert store.read_json(cap.replace(".json", ".capture.json"))["rights"] == "own"
    assert not any("far" in k for k in routes)
    _every_artefact_valid(rid)


def test_old_routes_join_only_when_the_name_and_a_figure_agree():
    e = {"grade": {"value": "E2 (5b, 5a)", "original": "E2 (5b, 5a)"}, "length_m": 57}
    def rec(g=None, m=None):
        return {"grade": g and {"value": {"value": g}}, "length": m and {"value": {"value": m, "unit": "m"}}}
    assert roster.agrees(e, rec("E2 5b", 66))            # both words printed; the other length stays in its record
    assert roster.agrees(e, rec("HVS 5a", 57))           # the length agrees
    assert not roster.agrees(e, rec("E2 5c", 66)) and not roster.agrees(e, rec("E1 5b"))
    assert not roster.agrees(e, rec("E2")) and not roster.agrees(e, rec()) and not roster.agrees({"grade": None}, rec("E2 5b", 57))


def test_an_old_draft_joins_across_crag_names_or_stands_alone_unsearched(monkeypatch, tmp_path):
    root = tmp_path / "record" / "italy" / "dolomites" / "cima-grande"
    root.mkdir(parents=True)
    (tmp_path / "record" / "areas.json").write_text(json.dumps({"areas": [
        {"id": 1, "name": "Cima Grande", "kind": "crag", "lat": 46.6190, "lon": 12.3030, "parent_id": None},
        {"id": 2, "name": "North Wall Area", "kind": "sector", "lat": None, "lon": None, "parent_id": 1}]}))
    old = [("a", "Comici", 330), ("b", "Comici", 12), ("c", "Nobody's Route", 200), ("d", "Spigolo Giallo", 330)]
    for i, (f, name, m) in enumerate(old):
        (root / f"{f}.json").write_text(json.dumps({"id": i, "name": name, "area_id": 2, "length_m": m, "pitches_count": 9, "status": "draft"}))
    monkeypatch.setattr(roster, "LEGACY_DIR", tmp_path / "record")
    monkeypatch.setattr(roster, "agrees", lambda e, rec: rec["length"]["value"]["value"] == 330)
    rid = _open()
    out = actions.dispatch("roster.build", AGENT, research_id=rid)
    crags, routes = _routes(rid)
    assert out["old_routes_joined"] == 1 and [x["old"] for x in out["same_name_to_check"]] == ["1", "3"]   # 3: two crags have one, a person chooses
    alone = routes["north-wall-area/nobody-s-route"]
    assert alone["old_draft"] and not alone["search"]
    actions.dispatch("roster.tick", AGENT, research_id=rid, route_ids=[alone["id"]])
    assert _routes(rid)[1][alone["id"]]["search"]
    assert store.read_json(f"{ids.research_prefix(rid)}/roster.json")["crags"]
    _every_artefact_valid(rid)


def test_a_person_joins_two_routes_of_one_name_and_a_rebuild_follows(monkeypatch, tmp_path):
    root = tmp_path / "record" / "italy" / "dolomites" / "old"
    root.mkdir(parents=True)
    (tmp_path / "record" / "areas.json").write_text(json.dumps({"areas": [
        {"id": 1, "name": "Old Sector", "kind": "crag", "lat": 46.6190, "lon": 12.3030, "parent_id": None}]}))
    for i, name in ((7, "Comici"), (8, "Via Dibona"), (9, "Comici")):
        (root / f"{i}.json").write_text(json.dumps({"id": i, "name": name, "area_id": 1, "length_m": 9000 + i % 2, "status": "draft"}))
    monkeypatch.setattr(roster, "LEGACY_DIR", tmp_path / "record")
    rid = _open()
    built = actions.dispatch("roster.build", AGENT, research_id=rid)
    wait = {x["old"]: x for x in actions.dispatch("roster.get", AGENT, research_id=rid)["same_name"]}
    assert set(wait) == {"7", "8"}
    target = wait["7"]["same_name"][0]["id"]
    say = {"research_id": rid, "old": "7", "decision": "join", "route": target}
    with pytest.raises(actions.PermissionDenied):
        actions.dispatch("roster.join", AGENT, **say)
    with pytest.raises(LookupError):
        actions.dispatch("roster.join", HUMAN, **{**say, "route": "somewhere/else"})
    actions.dispatch("roster.tick", AGENT, research_id=rid, route_ids=[wait["7"]["route"]["id"]])
    actions.dispatch("roster.join", HUMAN, **say)
    actions.dispatch("roster.join", HUMAN, research_id=rid, old="8", decision="separate")
    for again in (False, True):
        if again:
            actions.dispatch("roster.build", AGENT, research_id=rid, ingest_run=built["ingest_run"])
        _, routes = _routes(rid)
        assert "old-sector/comici" not in routes and "old-sector/via-dibona" in routes
        assert {s["source_id"] for s in routes[target]["sources"] if s["source"] == "legacy"} == {"7", "9"} and routes[target]["ticked"]
        assert actions.dispatch("roster.get", AGENT, research_id=rid)["same_name"] == []
    _every_artefact_valid(rid)


def _c2c_waypoint(wid, name, routes):
    wp = dict(C2C["waypoint"], document_id=wid, locales=[{"lang": "it", "title": name}])
    return ({"kind": "crag", "id": str(wid), "name": name, "lat": 46.6190, "lon": 12.3020, "wtyp": "summit"},
            {"waypoint": wp, "routes": routes})


def _route(did, title):
    return {"document_id": did, "activities": ["rock_climbing"], "locales": [{"lang": "sl", "title": title}],
            "rock_free_rating": "5a", "global_rating": None, "height_diff_difficulties": 200,
            "climbing_outdoor_type": "multi"}


def test_same_source_same_name_routes_stay_separate():
    EXTRA.append(_c2c_waypoint(182859, "Torre Test", [_route(1, "Dülferjeva smer"), _route(2, "Dülferjeva smer")]))
    rid = _open()
    actions.dispatch("roster.build", AGENT, research_id=rid)
    _, routes = _routes(rid)
    dulfer = [r for k, r in routes.items() if k.startswith("torre-test/dulferjeva-smer")]
    assert len(dulfer) == 2 and {r["id"] for r in dulfer} == {"torre-test/dulferjeva-smer", "torre-test/dulferjeva-smer-2"}
    assert all(len(r["sources"]) == 1 for r in dulfer)
    keys = [r["sources"][0]["record"] for r in dulfer]
    assert len(set(keys)) == 2 and all(store.exists(k) for k in keys)


def test_route_on_parent_and_child_lands_once_under_child():
    parent_routes = C2C["routes"] + [_route(4242, "Solo sul padre")]
    EXTRA.append(_c2c_waypoint(182859, "Tre Cime Di Lavaredo", parent_routes))
    rid = _open()
    r = actions.dispatch("roster.build", AGENT, research_id=rid)
    assert r["sources"]["camptocamp"]["also_listed"] == 3
    doc, routes = _routes(rid)
    sids = [s["source_id"] for c in doc["crags"] for x in c["routes"] for s in x["sources"] if s["source"] == "camptocamp"]
    assert len(sids) == len(set(sids)) == 4
    sg = routes["cima-grande-di-lavaredo/spigolo-giallo"]
    assert sg["also_listed_under"] == ["tre-cime-di-lavaredo"]
    assert "tre-cime-di-lavaredo/spigolo-giallo" not in routes
    assert "tre-cime-di-lavaredo/solo-sul-padre" in routes
    recs = [k for k in store.list_keys(f"research/{rid}/extract/camptocamp") if not k.endswith(lineage.SIDECAR)]
    assert len(recs) == 4
    # ticks survive a rebuild
    actions.dispatch("roster.tick", HUMAN, research_id=rid, route_ids=["tre-cime-di-lavaredo/solo-sul-padre"])
    actions.dispatch("roster.build", AGENT, research_id=rid)
    assert _routes(rid)[1]["tre-cime-di-lavaredo/solo-sul-padre"]["ticked"]
    _every_artefact_valid(rid)


# --- structured evidence: paths, the check, honest mapping --------------------

def test_paths_resolve_and_pin_the_route():
    doc = {"payload": {"routes": [{"document_id": 1, "height_diff_difficulties": 300},
                                  {"document_id": 2, "height_diff_difficulties": 300,
                                   "locales": [{"lang": "it", "title": "A"}]}],
                       "elements": [{"type": "way", "id": 5, "tags": {"climbing:length": "30 m"}}]}}
    assert roster.resolve(doc, "$.payload.routes[document_id=2].locales[lang=it].title") == "A"
    assert roster.resolve(doc, '$.payload.elements[type=way,id=5].tags["climbing:length"]') == "30 m"
    assert roster.route_object(doc, "$.payload.routes[document_id=2].height_diff_difficulties")["document_id"] == 2
    for bad in ("$.payload.routes[document_id=3].height_diff_difficulties", "$.payload.routes[0].nope",
                "$.payload.routes[height_diff_difficulties=300]"):   # two matches is not a location
        with pytest.raises(KeyError):
            roster.resolve(doc, bad)


def test_check_record_drops_fields_that_do_not_resolve():
    cap = "research/x/capture/c2c/a.json"
    doc = {"payload": {"routes": [{"document_id": 7, "rock_free_rating": "5c+", "height_diff_up": 300,
                                   "locales": [{"lang": "it", "title": "Via"}]}]}}
    base = "$.payload.routes[document_id=7]"
    rec = roster._empty_record("camptocamp", "u", "7", cap, "it", roster._fld(cap, base + ".locales[lang=it]", "title", "Via"))
    rec["grade"] = roster._fld(cap, base, "rock_free_rating", "5c+", {"value": "5c+", "system": "french"})
    rec["length"] = roster._fld(cap, base, "height_diff_difficulties", 300, {"value": 300, "unit": "m"})  # not there
    rec["other_stated"] = [roster._other(cap, base, "height_diff_up", 300), roster._other(cap, base, "elevation_max", 1)]
    out, dropped = roster.check_record(rec, docs=lambda k: doc)
    assert dropped == 2 and out["length"] is None and out["grade"]["value"]["value"] == "5c+"
    assert [o["key"] for o in out["other_stated"]] == ["height_diff_up"]
    validate("native-record", out)
    rec["name"]["evidence"][0]["quote"] = "Other"
    assert roster.check_record(rec, docs=lambda k: doc)[0] is None


def test_c2c_height_gain_is_never_route_length():
    payload = json.loads(json.dumps(C2C))
    r0 = payload["routes"][0]
    r0.update(height_diff_difficulties=None, height_diff_up=300, elevation_max=2999, route_length=4200)
    crag = {"source_id": "40595", "name": "Cima Grande di Lavaredo"}
    route = {"source_id": "54558", "name": "Spigolo Giallo", "url": "u"}
    rec = roster.native_from_payload("camptocamp", {"payload": payload}, "k", crag, route)
    assert rec["length"] is None
    other = {o["key"]: o for o in rec["other_stated"]}
    assert other["height_diff_up"]["value"] == 300 and other["route_length"]["value"] == 4200
    assert other["global_rating"]["value"] == "TD"          # the grade came from rock_free_rating
    assert other["height_diff_up"]["evidence"][0]["path"] == "$.payload.routes[document_id=54558].height_diff_up"
    assert rec["crag"]["evidence"][0]["path"] == "$.payload.waypoint[document_id=40595].locales[lang=it].title"


def test_audit_window_is_the_routes_own_object():
    from research.stages import audit
    rid = _open()
    actions.dispatch("roster.build", AGENT, research_id=rid)
    _, routes = _routes(rid)
    rec = store.read_json(routes["cima-grande-di-lavaredo/monotiro-di-prova"]["sources"][0]["record"])
    assert rec["length"] is None
    sect = next(o for o in rec["other_stated"] if o["key"] == "height_diff_difficulties")
    win = audit.path_window(sect["evidence"][0])
    assert '"document_id": 999001' in win and "Spigolo Giallo" not in win
    assert win.startswith("path: $.payload.routes[document_id=999001].height_diff_difficulties")


def test_c2c_climbing_section_height_is_not_length_but_can_flag():
    EXTRA.append(_c2c_waypoint(5, "Torre Alta", [dict(_route(11, "Parete Sud"), climbing_outdoor_type=None,
                                                      height_diff_difficulties=200),
                                                 dict(_route(12, "Placca"), climbing_outdoor_type=None,
                                                      height_diff_difficulties=40)]))
    rid = _open()
    actions.dispatch("roster.build", AGENT, research_id=rid)
    _, routes = _routes(rid)
    ps, pl = routes["torre-alta/parete-sud"], routes["torre-alta/placca"]
    assert ps["length_m"] is None and ps["search"]
    assert ps["search_reason"] == "flagged from climbing-section height (200 m vertical >= 60 m)"
    assert not pl["search"] and "search_reason" not in pl
    rec = store.read_json(ps["sources"][0]["record"])
    assert rec["length"] is None
    (sect,) = [o for o in rec["other_stated"] if o["key"] == "height_diff_difficulties"]
    assert sect["value"] == 200 and sect["label"] == "height of the climbing section (vertical)"
    assert sect["evidence"][0]["path"] == "$.payload.routes[document_id=11].height_diff_difficulties"
    actions.dispatch("roster.tick", HUMAN, research_id=rid, route_ids=["torre-alta/placca"])
    assert _routes(rid)[1]["torre-alta/placca"]["search_reason"] == "ticked by hand"


def test_alternate_names_summit_link_and_durations():
    payload = json.loads(json.dumps(C2C))
    payload["waypoint"]["associations"] = {"all_routes": {"total": 1, "documents": [{"document_id": 54558}]}}
    r0 = payload["routes"][0]
    r0["locales"].append({"lang": "de", "title": "Gelbe Kante", "summary": None})
    r0["durations"] = ["1"]
    crag = {"source_id": "40595", "name": "Cima Grande di Lavaredo"}
    rec = roster.native_from_payload("camptocamp", {"payload": payload}, "k", crag,
                                     {"source_id": "54558", "name": "Spigolo Giallo", "url": "u"})
    alts = {(a["of"], a["value"], a["language"]) for a in rec["alternate_names"]}
    assert alts == {("route", "Gelbe Kante", "de"), ("crag", "Grosse Zinne", "de")}
    link = rec["crag"]["evidence"][1]
    assert link["path"] == "$.payload.waypoint[document_id=40595].associations.all_routes.documents[document_id=54558].document_id"
    assert roster.check_record(rec, docs=lambda k: {"payload": payload})[1] == 0
    (dur,) = [o for o in rec["other_stated"] if o["key"] == "durations"]
    assert dur["label"] == roster.DURATION_LABEL and dur["value"] == ["1"]
    # a route the summit does not list gets no link evidence
    payload["waypoint"]["associations"]["all_routes"]["documents"] = []
    rec2 = roster.native_from_payload("camptocamp", {"payload": payload}, "k", crag,
                                      {"source_id": "54558", "name": "Spigolo Giallo", "url": "u"})
    assert len(rec2["crag"]["evidence"]) == 1


def test_osm_metadata_dropped_and_names_are_alternates():
    osm = json.loads(json.dumps(OSM))
    el = next(e for e in osm["elements"] if e["id"] == 101)
    el["tags"].update({"name:de": "Comici-Führe", "alt_name": "Via Comici", "wikimedia_commons": "File:x.jpg",
                       "wikimedia_commons:2:path": "p", "website": "w", "source": "survey", "type": "route"})
    crag = {"source_id": "relation/9001", "name": "Cima Test Nordwand"}
    rec = roster.native_from_payload("osm", {"payload": osm}, "k", crag,
                                     {"source_id": "way/101", "name": "Comici", "url": "u", "grade": {"value": "VII", "system": "uiaa"}})
    keys = {o["key"] for o in rec["other_stated"]}
    assert not keys & {"wikimedia_commons", "wikimedia_commons:2:path", "website", "source", "type", "name:de", "alt_name"}
    assert {(a["value"], a["language"]) for a in rec["alternate_names"]} == {("Comici-Führe", "de"), ("Via Comici", None)}
    assert rec["alternate_names"][0]["evidence"][0]["path"].startswith('$.payload.elements[type=way,id=101].tags["')
    validate("native-record", roster.check_record(rec, docs=lambda k: {"payload": osm})[0])


def test_roster_other_names_get_alternates():
    rid = _open()
    actions.dispatch("roster.build", AGENT, research_id=rid)
    doc, _ = _routes(rid)
    cg = next(c for c in doc["crags"] if c["id"] == "cima-grande-di-lavaredo")
    assert "Grosse Zinne" in cg["other_names"]


def test_a_running_roster_build_says_what_it_is_doing_and_stops_when_it_ends(offline, monkeypatch):
    """The run card shows more than seconds: while the databases are asked (the slow part)
    research.status "now" names them, and nothing is said once the build has ended."""
    rid = _open()
    real, seen = roster.INGEST, []

    def ingest_and_look(bbox, sources, caps):
        seen.append(actions.dispatch("research.status", AGENT, research_id=rid)["now"].get("roster"))
        return real(bbox, sources, caps)
    monkeypatch.setattr(roster, "INGEST", ingest_and_look)
    actions.dispatch("roster.build", AGENT, research_id=rid)
    assert "camptocamp, osm, openbeta" in seen[0]["step"] and "slow part" in seen[0]["detail"]
    assert actions.dispatch("research.status", AGENT, research_id=rid)["now"] == {}


# -- the databases a roster reads (2026-12-14, Peak District: 6 crags and no route) -----------

def _default_leads(rid):
    from research.stages import survey
    doc = survey._load(rid)
    survey.add_defaults(doc, store.read_json(f"research/{rid}/brief.json"), AGENT, None)
    survey._save(doc, AGENT)


def test_the_roster_says_which_databases_it_can_read_and_which_it_read(offline):
    """roster.databases lists every database for this place: the three always read, and the
    ones read only when asked, each with whether its lead is approved and whether the last
    build read it."""
    rid = _open()
    _default_leads(rid)
    dbs = {d["source"]: d for d in actions.dispatch("roster.databases", AGENT, research_id=rid)["databases"]}
    assert {s for s, d in dbs.items() if d["always"]} == {"camptocamp", "osm", "openbeta"}
    assert dbs["ukc"]["approved"] and dbs["ukc"]["slow"] and not dbs["ukc"]["always"] and not dbs["ukc"]["read"]
    assert "irishwiki" not in dbs                                        # not a database for Italy
    assert dbs["ukc"]["title"] == "UKClimbing logbook"
    actions.dispatch("roster.build", AGENT, research_id=rid, sources=["ukc"])
    dbs = {d["source"]: d for d in actions.dispatch("roster.databases", AGENT, research_id=rid)["databases"]}
    assert dbs["ukc"]["read"] and dbs["camptocamp"]["read"] and not dbs["thecrag"]["read"]


def test_an_approved_database_that_was_not_read_is_said_on_the_build_and_on_the_roster(offline):
    """What went wrong at the Peak District: UKClimbing was approved and never read, and
    nothing said so. The build's warnings and roster.get's notes name every approved
    database the last build left out, in plain words, until a build reads it."""
    rid = _open()
    _default_leads(rid)
    r = actions.dispatch("roster.build", AGENT, research_id=rid)
    notes = actions.dispatch("roster.get", AGENT, research_id=rid)["notes"]
    for said in (r["warnings"], notes):
        line = next(w for w in said if "UKClimbing logbook" in w)
        assert "approved" in line and "not read" in line and "sources=" not in line
        assert any("theCrag" in w for w in said)
    actions.dispatch("roster.build", AGENT, research_id=rid, sources=["ukc", "thecrag"])
    notes = actions.dispatch("roster.get", AGENT, research_id=rid)["notes"]
    assert not any("UKClimbing" in w or "theCrag" in w for w in notes)


def test_a_roster_with_no_route_says_so_and_what_to_try(offline, monkeypatch):
    """Six crag names and no route is not a route list: the build and the roster say that the
    databases returned no route, and what to try."""
    rid = _open()

    def nothing(bbox, sources, caps):
        run = runstore.Run.create(bbox, list(sources), caps, {})
        for s in sources:
            run.set_status(s, "done")
        return run.run_id
    monkeypatch.setattr(roster, "INGEST", nothing)
    monkeypatch.setattr(roster, "LEGACY_DIR", Path("/nonexistent"))
    r = actions.dispatch("roster.build", AGENT, research_id=rid)
    notes = actions.dispatch("roster.get", AGENT, research_id=rid)["notes"]
    for said in (r["warnings"], notes):
        assert any("no route" in w and "radius" in w for w in said)


def test_the_limits_of_a_slow_database_can_be_set_for_one_build(offline):
    """A database read in a browser is limited to 5 crags and 40 pages unless the build says
    otherwise (the Peak District needs more)."""
    rid = _open()
    actions.dispatch("roster.build", AGENT, research_id=rid, sources=["ukc"])
    assert offline[-1][2] == {"max_crags": 5, "max_pages": 40}
    actions.dispatch("roster.build", AGENT, research_id=rid, sources=["ukc"], max_crags=60, max_pages=400)
    assert offline[-1][2] == {"max_crags": 60, "max_pages": 400}
    lim = actions.dispatch("roster.databases", AGENT, research_id=rid)["limits"]
    assert lim == {"max_crags": {"default": 5, "min": 1, "max": 500}, "max_pages": {"default": 40, "min": 1, "max": 5000}}
    with pytest.raises(Exception):
        actions.dispatch("roster.build", AGENT, research_id=rid, sources=["ukc"], max_pages=5001)


def test_roster_get_before_any_build_is_an_empty_answer_not_an_error(offline):
    rid = _open()
    out = actions.dispatch("roster.get", AGENT, research_id=rid)
    assert out["roster"] is None and out["notes"] == []
    with pytest.raises(LookupError):
        actions.dispatch("roster.get", AGENT, research_id="italy/none/nowhere-0000")


def test_the_databases_lines_reach_the_run_card_while_they_are_read(offline, monkeypatch):
    """The readers log "thecrag: X -> +0 crag(s) [68 pages, ...]" per page; the run card shows the latest."""
    rid = _open()
    seen = []

    def work_run(run):
        run.log("thecrag: Bird Hide Block area -> +0 crag(s), +0 route(s) [68 pages, 6 crags, 188 routes, 22 pending]")
        seen.append(actions.dispatch("research.status", AGENT, research_id=rid)["now"]["roster"])
        for s in run.manifest["sources"]:
            run.set_status(s, "done")
    import ingest.runner
    monkeypatch.setattr(ingest.runner, "work_run", work_run)
    monkeypatch.setattr(roster, "INGEST", roster.run_ingest)
    actions.dispatch("roster.build", AGENT, research_id=rid)
    assert "Bird Hide Block area" in seen[0]["detail"] and "22 pending" in seen[0]["detail"]
    assert "Asking the databases" in seen[0]["step"]


def test_the_roster_plan_names_the_sources_it_will_read(offline):
    rid = _open()
    plan = actions.dispatch("web.stage_plan", AGENT, research_id=rid, stage="roster.build")
    assert plan["sources"] == ["camptocamp", "osm", "openbeta"] and plan["radius_km"] == 6

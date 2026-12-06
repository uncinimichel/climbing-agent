"""web.* read actions: drafts, records, capture text, published record. All read only."""
import json

import pytest

from research.core import actions, store
from research.core.actions import ActionError
from research.tests.conftest import TOPICS, AGENT, HUMAN

RID = "italy/veneto/tre-cime-ab12"
P = f"research/{RID}"
CAP = f"{P}/capture/somesite/aaaaaaaaaaaaaaaa.html"
CAP_JSON = f"{P}/capture/camptocamp/bbbbbbbbbbbbbbbb.json"
NAT = f"{P}/extract/somesite/aaaaaaaaaaaaaaaa/extract-1/comici.json"
DRAFT = f"{P}/draft/cima-grande/comici.json"


def _seed():
    store.write_json(f"{P}/brief.json", {"research_id": RID, "place": {"name": "Tre Cime"}, "radius_km": 5})
    store.write_bytes(CAP, b"<html><script>alert(1)</script><p>Via Comici 550 m</p></html>")
    store.write_bytes(CAP.replace(".html", ".clean.txt"), b"Via Comici <b>550 m</b> abseil 4 x 25 m")
    store.write_json(CAP.replace(".html", ".capture.json"),
                     {"capture_id": "aaaaaaaaaaaaaaaa", "source": "somesite", "url": "https://example.org/x",
                      "rights": "copyrighted", "status": "ok", "content_type": "text/html",
                      "raw_key": CAP, "text_key": CAP.replace(".html", ".clean.txt")})
    store.write_json(CAP_JSON, {"title": "Via Comici", "height": 550})
    store.write_json(CAP_JSON.replace(".json", ".capture.json"),
                     {"capture_id": "bbbbbbbbbbbbbbbb", "source": "camptocamp", "content_type": "application/json",
                      "raw_key": CAP_JSON, "text_key": None, "rights": "open_licence", "status": "ok"})
    ev = [{"capture": CAP, "quote": "Via Comici"}]
    store.write_json(NAT, {"source": "somesite", "source_url": "https://example.org/x", "capture": CAP,
                           "language": "it", "name": {"value": "Via Comici", "as_written": "Via Comici", "evidence": ev},
                           "crag": {"value": "Cima Grande", "as_written": "Cima Grande", "evidence": ev},
                           "grade": {"value": {"value": "VII", "system": "uiaa"}, "as_written": "VII", "evidence": ev},
                           "length": {"value": {"value": 550, "unit": "m"}, "as_written": "550 m", "evidence": ev},
                           "pitch_count": None, "pitches": []})
    cand = {"record": NAT, "value": "Via Comici", "original": {"value": "Via Comici", "as_written": "Via Comici", "evidence": ev}}
    cand2 = {**cand, "value": "Comici-Dimai"}
    store.write_json(DRAFT, {"research_id": RID, "crag": "Cima Grande", "route": "Via Comici", "match_group": "g",
                             "fields": {"name": {"candidates": [cand, cand2], "best": None, "agree": 1, "disputed": True}},
                             "pitches": []})
    store.write_json(DRAFT.replace(".json", ".decisions.json"), {"fields": {}})  # never listed as a draft


def call(name, actor=HUMAN, **kw):
    return actions.dispatch(name, actor, **kw)


def test_drafts_lists_review_state():
    _seed()
    rows = call("web.drafts", research_id=RID)["drafts"]
    assert len(rows) == 1
    r = rows[0]
    assert (r["crag"], r["route"], r["name"]) == ("cima-grande", "comici", "Via Comici")
    assert r["disputed"] == 1 and r["open_disputes"] == 1 and r["descent"] == "not_decided"
    assert r["published"] is None and r["sources"] == 1


def test_records_summaries_and_scope():
    _seed()
    got = call("web.records", AGENT, research_id=RID, keys=[NAT, f"{P}/extract/x/missing.json"])
    s = got["records"][0]
    assert (s["name"], s["grade"], s["grade_system"], s["length_m"]) == ("Via Comici", "VII", "uiaa", 550)
    assert s["capture_id"] == "aaaaaaaaaaaaaaaa" and s["name_quote"] == "Via Comici"
    assert got["missing"] == [f"{P}/extract/x/missing.json"]
    store.write_json("research/other/place/x-1/extract/a.json", {"name": {"value": "elsewhere"}})
    other = call("web.records", research_id=RID, keys=["research/other/place/x-1/extract/a.json", f"{P}/brief.json"])
    assert other["records"] == [] and len(other["missing"]) == 2


def test_capture_returns_cleaned_text_never_raw_html():
    _seed()
    got = call("web.capture", research_id=RID, key=CAP)
    assert got["text_from"] == "cleaned text"
    assert "<script>" not in got["text"] and "550" in got["text"]
    assert got["manifest"]["rights"] == "copyrighted"
    js = call("web.capture", research_id=RID, key=CAP_JSON)
    assert js["text_from"].startswith("raw JSON") and json.loads(js["text"])["height"] == 550
    with pytest.raises(ValueError):
        call("web.capture", research_id=RID, key=f"{P}/capture/../../../brief.json")
    with pytest.raises(ValueError):
        call("web.capture", research_id=RID, key=f"{P}/brief.json")


def test_published_absent_then_present():
    _seed()
    assert call("web.published", research_id=RID, crag="cima-grande", route="comici")["published"] is False
    key = "record/italy/veneto/cima-grande/comici.json"
    store.write_json(key, {"version": 2, "published_by": HUMAN, "published_at": "t",
                           "fields": {"name": {"values": [{"value": "Via Comici"}]}}, "pitches": [], "map_features": []})
    store.write_json("record/italy/veneto/cima-grande/versions/comici-2.json", {})
    got = call("web.published", research_id=RID, crag="cima-grande", route="comici")
    assert got["published"] and got["version"] == 2 and got["fields"][0]["field"] == "name"
    assert got["versions"] == ["record/italy/veneto/cima-grande/versions/comici-2.json"]


def test_web_actions_write_nothing():
    _seed()
    before = set(store.list_keys("research")) - {f"{P}/log.jsonl"}
    for name, kw in [("web.drafts", {}), ("web.records", {}), ("web.capture", {"key": CAP}),
                     ("web.published", {"crag": "cima-grande", "route": "comici"})]:
        call(name, research_id=RID, **kw)
    assert set(store.list_keys("research")) - {f"{P}/log.jsonl"} == before


def test_unknown_research():
    with pytest.raises(LookupError):
        call("web.drafts", research_id="italy/veneto/nowhere-0000")
    with pytest.raises(ActionError):
        call("web.capture", research_id=RID)


# -- second pass: pictures, gates, stage plans, source plans, geocode, overview ---------------

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60
PIC = f"{P}/capture/somesite/cccccccccccccccc.jpg"
PIC2 = f"{P}/capture/somesite/dddddddddddddddd.png"
SVG = f"{P}/capture/somesite/eeeeeeeeeeeeeeee.svg"


def _pic(key, data, ctype, rights, **extra):
    cid = key.rsplit("/", 1)[1].split(".")[0]
    store.write_bytes(key, data)
    store.write_json(key.rsplit(".", 1)[0] + ".capture.json",
                     {"capture_id": cid, "source": "somesite", "url": f"https://example.org/{cid}",
                      "parent": "aaaaaaaaaaaaaaaa", "rights": rights, "status": "ok", "content_type": ctype,
                      "raw_key": key, "alt": "Topo der Route", "caption": "Abseilpiste", **extra})


def _seed_pics():
    _seed()
    _pic(PIC, JPEG, "image/jpeg", "copyrighted")
    _pic(PIC2, PNG, "image/png", "open_licence")
    _pic(SVG, b"<svg onload='alert(1)'/>", "image/svg+xml", None)
    store.write_json(f"{P}/extract/somesite/aaaaaaaaaaaaaaaa/extract-2/_summary.json",
                     {"records": [], "picture_labels": {PIC: {"kind": "topo_with_line", "legibility": "good"}}})
    store.write_json(f"{P}/extract/somesite/aaaaaaaaaaaaaaaa/extract-1/_summary.json",
                     {"records": [], "picture_labels": {PIC: {"kind": "junk"}}})


def test_pictures_of_a_page_with_rights_and_labels():
    _seed_pics()
    got = call("web.pictures", research_id=RID, key=CAP)
    by = {p["capture_id"]: p for p in got["pictures"]}
    assert set(by) == {"cccccccccccccccc", "dddddddddddddddd", "eeeeeeeeeeeeeeee"}
    c = by["cccccccccccccccc"]
    assert c["private"] and c["rights"] == "copyrighted" and c["servable"]
    assert c["label"] == {"kind": "topo_with_line", "legibility": "good"}  # the latest extraction run
    assert c["caption"] == "Abseilpiste" and c["alt"] == "Topo der Route"
    assert by["dddddddddddddddd"]["private"] is False
    assert by["eeeeeeeeeeeeeeee"]["private"] is True  # no rights label = unknown = private
    assert by["eeeeeeeeeeeeeeee"]["servable"] is False  # SVG is never served


def test_picture_serves_raster_bytes_only():
    import base64
    _seed_pics()
    got = call("web.picture", research_id=RID, key=PIC)
    assert got["content_type"] == "image/jpeg" and base64.b64decode(got["data"]) == JPEG and got["private"]
    assert call("web.picture", research_id=RID, key=PIC2)["content_type"] == "image/png"
    with pytest.raises(ValueError):
        call("web.picture", research_id=RID, key=SVG)  # SVG can carry script
    with pytest.raises(ValueError):
        call("web.picture", research_id=RID, key=CAP)  # an HTML page is not a picture


def test_picture_refuses_path_traversal_and_other_places(data_dir):
    _seed_pics()
    for bad in [f"{P}/capture/../../../../etc/passwd", f"{P}/capture/somesite/..\\..\\x.jpg",
                f"{P}/brief.json", "research/other/place/x-1/capture/a/b.jpg", "/etc/passwd", f"{P}/capture/x/../../brief.json"]:
        with pytest.raises(ValueError):
            call("web.picture", research_id=RID, key=bad)
    # a manifest whose raw key climbs out of the data root
    evil = f"{P}/capture/somesite/ffffffffffffffff.capture.json"
    store.write_json(evil, {"capture_id": "ffffffffffffffff", "status": "ok", "content_type": "image/jpeg",
                            "raw_key": "research/../../outside.jpg"})
    (data_dir.parent / "outside.jpg").write_bytes(JPEG)
    with pytest.raises(ValueError):
        call("web.picture", research_id=RID, key=evil)
    # a symlink inside the store that points outside the data root
    link = f"{P}/capture/somesite/9999999999999999.jpg"
    (data_dir / link).symlink_to(data_dir.parent / "outside.jpg")
    store.write_json(link.replace(".jpg", ".capture.json"), {"capture_id": "9999999999999999", "status": "ok",
                                                             "content_type": "image/jpeg", "raw_key": link})
    with pytest.raises(ValueError):
        call("web.picture", research_id=RID, key=link)
    # bytes that are not what the manifest says
    fake = f"{P}/capture/somesite/8888888888888888.jpg"
    _pic(fake, b"<html>not a picture</html>", "image/jpeg", "own")
    with pytest.raises(ValueError):
        call("web.picture", research_id=RID, key=fake)


def test_gates_and_stage_plan():
    _seed()
    g = call("web.gates")
    assert g["stages"]["extract.run"] == list(TOPICS) and g["stages"]["roster.build"] == []
    assert g["agents"]["grades"]["open"] is False  # no eval report in an empty store
    plan = call("web.stage_plan", research_id=RID, stage="extract.run")
    assert plan["needs_ungated"] and plan["gates"][0]["agent"] == "description" and plan["cost"]
    from research.tests.conftest import pass_gate
    pass_gate(*TOPICS)
    plan = call("web.stage_plan", research_id=RID, stage="extract.run")
    assert plan["gated"] and not plan["needs_ungated"]
    assert call("web.stage_plan", research_id=RID, stage="roster.build")["needs_ungated"] is False
    with pytest.raises(Exception):
        call("web.stage_plan", research_id=RID, stage="publish.route")


def test_geocode_uses_the_brief_geocoder_and_mints_nothing(monkeypatch):
    from research.stages import brief
    seen = []
    monkeypatch.setattr(brief, "GEOCODER", lambda q: seen.append(q) or {
        "name": "Tre Cime", "display_name": "Tre Cime, Veneto, Italia", "lat": 46.62, "lon": 12.30,
        "country": "Italy", "country_code": "it", "region": "Veneto", "address_parts": ["Veneto"], "osm": {}})
    got = call("web.geocode", place="Tre Cime", radius_km=4)
    assert seen == ["Tre Cime"] and got["found"] and got["languages"] == ["it", "en"]
    assert got["bbox"] == brief.bbox(46.62, 12.30, 4)
    assert [k for k in store.list_keys("research") if not k.endswith("log.jsonl")] == []
    monkeypatch.setattr(brief, "GEOCODER", lambda q: None)
    assert call("web.geocode", place="Nowhere")["found"] is False


def test_overview_counts_published():
    _seed()
    assert call("web.overview", research_id=RID) == {"research_id": RID, "drafts": 1, "published": 0}
    store.write_json("record/italy/veneto/cima-grande/comici.json", {"version": 1})
    from research.stages import publish
    if publish.record_key(RID, "cima-grande", "comici") == "record/italy/veneto/cima-grande/comici.json":
        assert call("web.overview", research_id=RID)["published"] == 1


def test_second_pass_actions_write_nothing():
    _seed_pics()
    before = set(store.list_keys("research")) - {f"{P}/log.jsonl"}
    for name, kw in [("web.pictures", {"key": CAP}), ("web.picture", {"key": PIC}), 
                     ("web.overview", {}), ("web.stage_plan", {"stage": "match.run"})]:
        call(name, research_id=RID, **kw)
    assert set(store.list_keys("research")) - {f"{P}/log.jsonl"} == before


# -- third pass: audit findings on drafts, other stated facts -----------------------------

def test_audit_findings_placed_on_the_draft_field():
    _seed()
    old = NAT.replace("/extract-1/", "/extract-0/")
    store.write_json(f"{P}/audit/audit-1.json", {"items": [
        {"record": old, "route": "Via Comici", "crag": None, "field": "name", "value": "Via Comici",
         "quote": "Via Comici", "capture": CAP, "descent": False, "verdict": "wrong_route", "reason": "a link-up page"},
        {"record": NAT, "route": "Via Comici", "field": "grade", "value": "VII", "quote": "VII", "capture": CAP,
         "descent": False, "verdict": "supported", "reason": "ok"}]})
    got = call("web.audit", research_id=RID)
    assert got["counts"] == {"wrong_route": 1}
    f = got["findings"][0]
    assert f["reason"] == "a link-up page"
    assert f["draft"]["route"] == "comici" and f["draft"]["target"] == "name" and f["draft"]["earlier_extraction"]


def test_records_carry_other_stated_facts():
    _seed()
    rec = store.read_json(NAT)
    rec["other_stated"] = [{"key": "height_diff_difficulties", "label": "height of the climbing section (vertical)",
                            "value": 200, "as_written": "200",
                            "evidence": [{"capture": CAP_JSON, "path": "$.height", "key": "height", "quote": "200"}]}]
    store.write_json(NAT, rec)
    s = call("web.records", research_id=RID, keys=[NAT])["records"][0]
    assert s["other_stated"][0]["label"].startswith("height of the climbing section")
    assert s["length_m"] == 550  # never mixed into the route length


def test_stage_runs_lists_finished_starts_only():
    _seed()
    store.append_jsonl(f"{P}/log.jsonl", {"at": "t1", "action": "extract.run", "outcome": "ok", "actor": HUMAN})
    store.append_jsonl(f"{P}/log.jsonl", {"at": "t2", "action": "review.decide", "outcome": "ok", "actor": HUMAN})
    store.append_jsonl(f"{P}/log.jsonl", {"at": "t3", "action": "match.run", "outcome": "error", "error": "GateClosed", "actor": HUMAN})
    got = call("web.stage_runs", research_id=RID)["finished"]
    assert [g["action"] for g in got] == ["match.run", "extract.run"] and got[0]["error"] == "GateClosed"


def test_rules_screen_lists_every_setting_with_its_live_value(monkeypatch):
    from research import rulebook
    from research.stages import capture
    r = call("web.rules")
    rows = {x["name"]: x for s in r["sections"] for x in s["items"]}
    assert rows["SITE_PAGES"]["value"] == capture.SITE_PAGES and rows["SITE_PAGES"]["set"].startswith("per run")
    assert rows["MAX_IMAGES"]["value"] == capture.MAX_IMAGES and "pictures are very important" in rows["MAX_IMAGES"]["meaning"]
    monkeypatch.setattr(capture, "SITE_DEPTH", 4)                      # read live, never copied
    assert {x["name"]: x for s in call("web.rules")["sections"] for x in s["items"]}["SITE_DEPTH"]["value"] == 4
    for _section, module, name, _how, meaning in rulebook.SETTINGS:    # no entry points at a constant that is gone
        assert hasattr(__import__(module, fromlist=[name]), name) and len(meaning) > 20
    other = [x["name"] for s in r["sections"] if s["id"] == "other" for x in s["items"]]
    assert "LINK_DENSE" in other                                        # constants without an entry are still shown
    assert any("Descent" in x["name"] for x in r["hard_rules"])
    assert {"match.confirm", "review.decide", "publish.route"} <= set(r["permissions"]["human_only"])
    assert {a["agent"] for a in r["agents"]} >= {"description", "descent", "leftovers", "matching", "translation", "picture", "survey"}
    assert all("pass_marks" in a and "gate_open" in a for a in r["agents"])
    assert any(s["site"] == "ukclimbing.com" and s["status"] == "allowed" for s in r["sites"]["sites"])
    assert any(t["id"] == "route+crag" for t in r["searches"]["templates"])
    assert {"alpine", "british_adjectival", "yds", "aid"} <= {x["id"] for x in r["grades"]["scales"]}
    assert "climbing_height" in {x["id"] for x in r["grades"]["heights"]}
    assert "obligatory" in {x["id"] for x in r["grades"]["parts"]}
    assert {"trad", "sport", "bouldering", "via-ferrata", "multi-pitch"} <= {x["id"] for x in r["grades"]["kinds"]}
    assert next(x for x in r["grades"]["kinds"] if x["id"] == "multi-pitch")["group"].startswith("form")
    assert "nuts" in r["grades"]["protection_words"]["bring (leader protection)"]
    assert "limestone" in {x["id"] for x in r["grades"]["rocks"]}

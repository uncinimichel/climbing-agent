"""UKClimbing and Irish climbing wiki payloads become native records with their facts as
written, each with its evidence. Small invented payloads in the shape the readers store
(ingest/sources/ukc.py via corpus/tools/ukc_client.py; ingest/sources/irishwiki.py). No network."""
import json

import pytest

from ingest import runstore
from ingest.sources import irishwiki, ukc
from research.core import actions, store
from research.core.schemas import validate
from research.stages import roster
from research.tests.conftest import AGENT
from research.tests.test_roster import _every_artefact_valid, _open, _routes, offline  # noqa: F401

UKC_ITEM = {"kind": "crag", "id": "test_head-1", "name": "Test Head", "lat": 46.6195, "lon": 12.3024,
            "nroutes": 4, "country": "Northern Ireland", "region": "Co. Antrim", "rock_type": None, "aspect": "N"}


def _ukc_route(rid, name, adj, tech, disc, length=None, pitches=1, desc=None, sector=None, stars=0):
    return {"id": rid, "name": name, "url": f"https://www.ukclimbing.com/logbook/crags/test_head-1/x-{rid}",
            "sector_id": 9, "sector_name": sector, "adjectival_grade": adj, "tech_grade": tech,
            "discipline_label": disc, "stars": stars, "length_m": length, "pitches": pitches, "description": desc}


UKC_PAYLOAD = {"url": "https://www.ukclimbing.com/logbook/crags/test_head-1/", "routes": [
    _ukc_route(101, "Big Groove", "E1", "5b", "Trad", 90, 3, "Climb the groove in three pitches.<br />\r\nBelay on the ledge.",
               "Main Crag", 2),
    _ukc_route(102, "Short Crack", "VS", None, "Trad"),
    _ukc_route(103, "Roof Problem", "f6A", "", "Bouldering"),
    _ukc_route(104, "Odd Grade", "E3", "6a", "Sport"),
]}

WIKI_HTML = (
    '<div class="mw-parser-output"><p>Intro to the test crag.\n</p>'
    '<p><b>Approach</b> Walk in from the car park.\n</p>'
    '<p><b>12. Big Corner * 60m HVS (5a, 4c)</b><br />\n<i>A. Person 1990.</i><br />\nTake the corner.\n</p>'
    '<p><b>Short Wall</b> \t10m\tVD<br />\nB. Person 1994.<br />\nThe wall.\n</p>'
    '<p><b>Museum Piece</b>   **   17m   E1 4c, 5b, 3c   <i>C. Person</i>   April 2011 <br />\nA route.\n</p>'
    '<p><b>Ice Fall</b>    50m lll<br />\nWinter only.\n</p>'
    '</div>')
WIKI_ITEM = {"kind": "crag", "id": "Test_Wiki_Crag", "name": "Test Wiki Crag", "region": "Antrim",
             "country": "Northern Ireland", "url": "http://wiki.climbing.ie/index.php?title=Test_Wiki_Crag"}
WIKI_PAYLOAD = {"parse": {"title": "Test_Wiki_Crag", "pageid": 1, "text": {"*": WIKI_HTML}}}


def _convert(source, item, payload):
    """{name: record} for every route the reader parses, with every evidence path checked."""
    raw = {"item": item, "fetched_at": "2026-12-17T00:00:00+0000", "payload": payload}
    crag = (ukc if source == "ukc" else irishwiki).parse(item, payload, None)["crags"][0]
    out = {}
    for route in crag["routes"]:
        rec = roster.native_from_payload(source, raw, "k", crag, route)
        if rec is None:
            out[route["name"]] = None
            continue
        rec, dropped = roster.check_record(rec, docs=lambda k: raw)
        assert dropped == 0
        validate("native-record", rec)
        out[route["name"]] = rec
    return out


def test_ukc_route_becomes_a_record_with_its_facts_and_evidence():
    recs = _convert("ukc", UKC_ITEM, UKC_PAYLOAD)
    big = recs["Big Groove"]
    assert big["grade"]["value"] == {"value": "E1 5b", "system": "BAS", "original": "E1 5b"}
    assert [e["path"] for e in big["grade"]["evidence"]] == [
        "$.payload.routes[id=101].adjectival_grade", "$.payload.routes[id=101].tech_grade"]
    assert [e["quote"] for e in big["grade"]["evidence"]] == ["E1", "5b"]
    assert big["length"]["value"] == {"value": 90, "unit": "m"} and big["length"]["as_written"] == "90"
    assert big["length"]["evidence"][0]["path"] == "$.payload.routes[id=101].length_m"
    assert big["pitch_count"]["value"] == 3 and big["pitch_count"]["evidence"][0]["key"] == "pitches"
    assert big["description"]["value"].startswith("Climb the groove")       # verbatim, markup kept
    assert big["sector"]["value"] == "Main Crag" and big["climbing_type"]["value"] == "Trad"
    assert big["crag"]["value"] == "Test Head" and big["crag"]["evidence"][0]["path"] == "$.item.name"
    assert {o["key"]: o["value"] for o in big["other_stated"]} == {"stars": 2}
    assert big["source_route_id"] == "101" and big["language"] == "en"
    # a grade with no technical part: the adjectival grade alone
    vs = recs["Short Crack"]
    assert vs["grade"]["value"]["value"] == "VS" and vs["grade"]["value"]["system"] == "BAS"
    assert vs["length"] is None and vs["description"] is None and vs["sector"] is None
    # a Font grade on a boulder problem keeps its text and gets no system (never BAS)
    fb = recs["Roof Problem"]["grade"]
    assert fb["value"] == {"value": "f6A", "system": None, "original": "f6A"} and len(fb["evidence"]) == 1
    # BAS only for routes UKC labels Trad
    assert recs["Odd Grade"]["grade"]["value"]["system"] is None


def test_ukc_route_not_in_payload_or_renamed_gets_no_record():
    raw = {"item": UKC_ITEM, "payload": UKC_PAYLOAD}
    assert roster.native_from_payload("ukc", raw, "k", {"name": "Test Head"}, {"source_id": 999, "name": "Big Groove"}) is None
    assert roster.native_from_payload("ukc", raw, "k", {"name": "Test Head"}, {"source_id": 101, "name": "Other"}) is None


def test_wiki_route_becomes_a_record_quoting_the_page():
    recs = _convert("irishwiki", WIKI_ITEM, WIKI_PAYLOAD)
    assert "Approach" not in recs
    big = recs["12. Big Corner  60m HVS (5a, 4c)"]
    assert big["name"]["value"] == "Big Corner"
    assert big["grade"]["value"] == {"value": "HVS (5a, 4c)", "system": None, "original": "HVS (5a, 4c)"}
    assert big["length"]["value"] == {"value": 60, "unit": "m"} and big["length"]["as_written"] == "60m"
    assert big["pitch_count"]["value"] == 2 and big["pitch_count"]["as_written"] == "(5a, 4c)"
    ev = big["grade"]["evidence"][0]
    assert ev["quote"] == "HVS (5a, 4c)" and ev["quote"] in WIKI_HTML and "path" not in ev
    assert '$.payload.parse.text["*"]' in ev["note"] and "12. Big Corner * 60m HVS (5a, 4c)" in ev["note"]
    assert big["crag"]["value"] == "Test Wiki Crag" and big["crag"]["evidence"][0]["path"] == "$.payload.parse.title"
    # name in bold, "<n>m <grade>" after it on the same line
    sw = recs["Short Wall"]
    assert sw["grade"]["value"]["value"] == "VD" and sw["length"]["value"]["value"] == 10
    assert sw["pitch_count"] is None                     # no bracketed pitch grades: never counted
    mp = recs["Museum Piece"]
    assert mp["grade"]["value"]["value"] == "E1 4c, 5b, 3c" and mp["length"]["value"]["value"] == 17
    assert mp["pitch_count"] is None
    # a line not of the whole shape: the name only, nothing guessed
    ice = recs["Ice Fall"]
    assert ice["name"]["value"] == "Ice Fall" and ice["grade"] is None and ice["length"] is None
    for rec in recs.values():
        for f in ("name", "grade", "length", "pitch_count"):
            for e in (rec[f] or {}).get("evidence", []):
                assert e["quote"] in WIKI_HTML


def test_wiki_value_not_verbatim_in_the_page_is_left_out():
    payload = json.loads(json.dumps(WIKI_PAYLOAD))
    raw = {"item": WIKI_ITEM, "payload": payload}
    route = irishwiki.parse(WIKI_ITEM, payload, None)["crags"][0]["routes"][0]
    assert roster.native_from_payload("irishwiki", raw, "k", {"name": "Test Wiki Crag"},
                                      {**route, "name": "Something Else"}) is None
    assert roster.native_from_payload("irishwiki", raw, "k", {"name": "Test Wiki Crag"},
                                      {**route, "source_id": "Test_Wiki_Crag#99"}) is None


def test_build_puts_ukc_and_wiki_facts_on_the_roster(offline, monkeypatch):  # noqa: F811
    def fake_ingest(bbox, sources, caps):
        run = runstore.Run.create(bbox, list(sources), caps, {})
        run.save_raw("ukc", UKC_ITEM, UKC_PAYLOAD)
        run.save_raw("irishwiki", WIKI_ITEM, WIKI_PAYLOAD)
        for s in sources:
            run.set_status(s, "done")
        return run.run_id
    monkeypatch.setattr(roster, "INGEST", fake_ingest)
    rid = _open()
    r = actions.dispatch("roster.build", AGENT, research_id=rid, sources=["ukc", "irishwiki"])
    assert r["sources"]["ukc"]["records"] == 4 and r["sources"]["irishwiki"]["records"] == 4
    _every_artefact_valid(rid)
    _, routes = _routes(rid)
    big = routes["test-head/big-groove"]
    assert (big["grade"]["value"], big["grade"]["system"], big["pitches"], big["length_m"]) == ("E1 5b", "BAS", 3, 90)
    assert big["search"] and big["sources"][0]["record"].endswith("/extract/ukc/101.json")
    rec = store.read_json(big["sources"][0]["record"])
    assert rec["grade"]["evidence"][0]["capture"] == big["sources"][0]["capture"]
    corner = routes["test-wiki-crag/big-corner"]
    assert (corner["grade"]["value"], corner["pitches"], corner["length_m"]) == ("HVS (5a, 4c)", 2, 60)
    assert corner["sources"][0]["record"] and corner["search"]
    assert routes["test-wiki-crag/short-wall"]["sources"][0]["record"]


@pytest.mark.parametrize("text,bas", [("E1 5b", True), ("HVS", True), ("E10 7a", True), ("f6A", False),
                                      ("6a+", False), ("E3 (6a)", False), ("IV,5", False)])
def test_ukc_bas_rule_is_the_legacy_shape(text, bas):
    assert bool(roster.UKC_BAS.match(text)) == bas

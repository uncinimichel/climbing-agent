"""The seams between stages closed by the integration pass (one test per seam)."""
import pytest

from research.core import actions, gate, lineage, store
from research.core.schemas import validate
from research.stages import capture, extract, normalise
from research.tests.conftest import AGENT, HUMAN

RID = "italy/veneto/seam-crag-ab12"
P = f"research/{RID}"


def _native(name, cap):
    return {"source": "s", "source_url": f"https://s.example/{name}", "source_route_id": None, "capture": cap,
            "language": "en", "name": {"value": name, "as_written": name, "evidence": [{"capture": cap, "quote": name}]},
            "link_up": None, "crag": None, "sector": None, "grade": None, "length": None, "pitch_count": None,
            "pitches": [], "gear": None, "approach": None, "parking": None, "descent": None, "access_text": None,
            "restriction_text": None, "first_ascent": None, "description": None, "pictures": []}


def test_latest_extraction_run_per_capture_is_current():
    cap = f"{P}/capture/s/0123456789abcdef.html"
    for run, names in (("extract-1", ["Old Name", "Same"]), ("extract-3", ["Same"]), ("extract-2", ["Mid"])):
        folder = f"{P}/extract/s/0123456789abcdef/{run}"
        keys = [lineage.write_json(f"{folder}/{n.lower().replace(' ', '-')}.json", _native(n, cap), research_id=RID,
                                   run=run, stage="extract", actor=AGENT) for n in names]
        store.write_json(f"{folder}/_summary.json", {"records": keys})
    flat = lineage.write_json(f"{P}/extract/camptocamp/abc-1.json", _native("Db Route", cap), research_id=RID,
                              run="roster-1", stage="roster", actor=AGENT)
    cur = extract.current_records(RID)
    assert sorted(cur) == sorted([f"{P}/extract/s/0123456789abcdef/extract-3/same.json", flat])
    got = extract.get(AGENT, RID)
    assert sorted(r["key"] for r in got["records"]) == sorted(cur) and len(got["pages"]) == 1


def test_draft_listing_skips_decisions_and_suggestions():
    for name in ("spigolo.json", "spigolo.decisions.json", "spigolo.decisions-v2.json", "spigolo.suggestions.jsonl"):
        store.write_bytes(f"{P}/draft/cima/{name}", b"{}")
    store.write_bytes(f"{P}/draft/cima/spigolo.json.lineage.json", b"{}")
    assert normalise.draft_keys(RID) == [f"{P}/draft/cima/spigolo.json"]


@pytest.mark.parametrize("quote,coords,ok", [
    ("Parking 46°36'44\"N 12°17'44\"E", [12.29556, 46.61222], True),
    ("Parcheggio 46° 36′ 44″ N, 12° 17′ 44″ E", [12.2956, 46.6122], True),
    ("Parkplatz 46°36.733'N 12°17.733'E", [12.29555, 46.61222], True),
    ("Parking 46.6122, 12.2956", [12.2956, 46.6122], True),
    ("Parking 46°36'44\"N 12°17'44\"E", [12.31, 46.61222], False),   # another place
    ("Parking at the hut", [12.29, 46.61], False),
    # a map link writes the two numbers with a comma and no space: both are read, east or west
    ("[Open climb location in Google Maps](https://www.google.com/maps/place/68.162493,16.590668)", [68.162493, 16.590668], True),
    ("[See the climb map](https://www.multi-pitch.com/map/?loc=44.961162,6.243941)", [6.243941, 44.961162], True),
    ("https://www.google.com/maps/place/50.175784,-5.620379", [50.175784, -5.620379], True),
    ("https://www.google.com/maps/place/68.162493,16.590668", [68.162493, 16.59], False),      # not the number written
    ("Parking 46,6189,11,25", [46.6189, 11.25], False),            # decimal commas: the second number is not guessed
])
def test_coordinates_as_written_dms_or_decimal(quote, coords, ok):
    ck = extract.Checker(quote, "cap")
    out = ck.features([{"kind": "parking", "label": None, "quote": quote,
                        "geometry": {"type": "Point", "coordinates": coords}}], "parking")
    assert bool(out) is ok
    if ok and "°" in quote:
        assert out[0]["evidence"][0]["note"].startswith("coordinates as written: 46°")
        assert out[0]["geometry"]["coordinates"] == coords


PAGE = b"""<html><body><div id="mw-content-text">
<table class="infobox"><tr><td><img src="/Alps_location_map.png" width="300"></td></tr></table>
<div class="ambox"><img src="/notice.png" width="45"></div>
<p>Before the topo text.</p>
<figure><img src="/topo.jpg" width="300" alt="Topo"><figcaption>Spigolo Giallo topo</figcaption></figure>
<p>After the topo: abseil from the ledge.</p>
<img src="/Flag_of_Italy.svg.png" width="200">
<img src="/icons/tiny.png" width="20">
</div></body></html>"""


def test_picture_selection_and_context():
    imgs = capture.images(PAGE, "https://w.example/wiki/X")
    assert [i["url"] for i in imgs] == ["https://w.example/topo.jpg"]
    assert imgs[0]["alt"] == "Topo" and imgs[0]["caption"] == "Spigolo Giallo topo"
    assert "Before the topo text." in imgs[0]["nearby"] and "abseil from the ledge" in imgs[0]["nearby"]


def test_backfill_picture_context_keeps_lineage():
    kw = dict(research_id=RID, run="capture-1", stage="capture", actor=AGENT)
    page = "https://w.example/wiki/X"
    raw = lineage.write_bytes(f"{P}/capture/w-example/aaaaaaaaaaaaaaaa.html", PAGE, **kw)
    pm = {"capture_id": "aaaaaaaaaaaaaaaa", "source": "w-example", "url": page, "status": "ok", "fetched_at": "x",
          "content_type": "text/html", "raw_key": raw, "parent": None}
    lineage.write_json(f"{P}/capture/w-example/aaaaaaaaaaaaaaaa.capture.json", pm, **kw)
    pic = {"capture_id": "bbbbbbbbbbbbbbbb", "source": "w-example", "url": "https://w.example/topo.jpg", "status": "ok",
           "fetched_at": "x", "content_type": "image/jpeg", "raw_key": f"{P}/capture/w-example/bbbbbbbbbbbbbbbb.jpg",
           "parent": "aaaaaaaaaaaaaaaa"}
    k = lineage.write_json(f"{P}/capture/w-example/bbbbbbbbbbbbbbbb.capture.json", pic, **kw)
    before = store.read_json(k)["lineage"]
    assert capture.backfill_picture_context(RID) == 1
    m = store.read_json(k)
    validate("capture", m)
    assert m["caption"] == "Spigolo Giallo topo" and m["lineage"] == before
    assert capture.backfill_picture_context(RID) == 0   # idempotent


def test_upload_is_one_path(tmp_path, monkeypatch):
    store.write_json(f"{P}/brief.json", {"research_id": RID, "languages": ["it", "en"]})
    monkeypatch.setattr(capture, "pdf_text", lambda data: "Spigolo Giallo VI- 330 m")
    f = tmp_path / "guide-p12.pdf"
    f.write_bytes(b"%PDF-1.4 fake")
    r = actions.dispatch("input.add", AGENT, research_id=RID, path=str(f), title="Guide p.12", rights="permission_held")
    cid = r["capture_id"]
    m = store.read_json(f"{P}/capture/upload/{cid}.capture.json")
    validate("capture", m)
    assert m["lead_id"] == r["lead"]["id"] and m["rights"] == "permission_held" and m["source_plan"] == "upload-pdf"
    assert r["lead"]["kind"] == "upload" and r["lead"]["found_via"]["capture"] == m["raw_key"]
    # the same file through the capture stage's own function is the same capture
    again = capture.capture_upload(RID, HUMAN, "guide-p12.pdf", b"%PDF-1.4 fake", "pdf")
    assert again["capture_id"] == cid
    # extraction sees it
    e = extract.manifest(RID)[cid]
    assert extract._text_key(e) and not extract._done(RID, e)


def test_gate_reads_latest_test_report_for_the_configured_model():
    def report(stem, status):
        store.write_bytes(f"_evals/description/{stem}.md", f"# Eval\n\n- status: **{status}**\n".encode())
    assert gate.status("description")["open"] is False
    report("2026-11-01-sonnet-dev", "pass")                 # dev split never opens the gate
    assert gate.status("description")["open"] is False
    report("2026-11-02-sonnet-test", "pass")
    assert gate.status("description")["open"] is True
    report("2026-11-03-sonnet-test", "fail")                # the latest test result decides
    assert gate.status("description")["open"] is False
    report("2026-11-03-sonnet-test-2", "pass")
    assert gate.status("description")["open"] is True
    report("2026-11-04-opus-test", "pass")                  # another model than agent.json's
    assert gate.status("description")["open"] is False
    with pytest.raises(gate.GateClosed):
        gate.check("description")
    assert gate.check("description", ungated=True) == "ungated"
    report("2026-11-05-sonnet-test", "pass")
    assert gate.check("description") is None


def test_legacy_descent_category_is_never_a_source_statement():
    """An old record with descent.method (an interpreted category): shown as legacy, cannot be
    picked or cited, does not count as the source stating the descent; a human marks it."""
    from research.stages import normalise
    cap = f"{P}/capture/s/0123456789abcdef.html"
    old = _native("Old Route", cap)
    old["crag"] = {"value": "Cima", "as_written": "Cima", "evidence": [{"capture": cap, "quote": "Cima"}]}
    old["descent"] = {"method": {"value": "abseil", "as_written": "Abstieg durch Abseilen",
                                 "evidence": [{"capture": cap, "quote": "Abstieg durch Abseilen"}]},
                      "text": None, "steps": [], "abseil_count": None, "abseils": [], "rope_length": None,
                      "pictures": [], "map_features": []}
    k = lineage.write_json(f"{P}/extract/s/old.json", old, research_id=RID, run="extract-1", stage="extract", actor=AGENT)
    store.write_json(f"{P}/brief.json", {"research_id": RID, "languages": ["en"]})
    draft = normalise.build(RID, {"id": "g-1", "records": [k]}, {k: old}, crag_map={})
    validate("draft", draft)
    c = draft["fields"]["descent.method"]["candidates"][0]
    assert c["legacy"] and c["legacy_note"] == normalise.LEGACY_NOTE and draft["fields"]["descent.method"]["best"] is None
    lineage.write_json(f"{P}/draft/cima/old-route.json", draft, research_id=RID, run="normalise-1",
                       stage="normalise", actor=AGENT)
    args = dict(research_id=RID, crag="cima", route="old-route")
    view = actions.dispatch("review.get", AGENT, **args)
    assert next(v for v in view["agreed"] + view["disputed"] if v["field"] == "descent.method")["candidates"][0]["legacy"]
    for kw in ({"choice": "pick", "candidate": 0}, {"choice": "accept"}, {"choice": "type", "value": "x", "cite": 0}):
        with pytest.raises(actions.ActionError):
            actions.dispatch("review.decide", HUMAN, **args, op="field", field="descent.method", **kw)
    chk = actions.dispatch("publish.route", HUMAN, **args, check=True)
    assert [p["target"] for p in chk["problems"]] == ["descent"]       # undecided, not a source statement
    actions.dispatch("review.decide", HUMAN, **args, op="descent_not_stated", note="only a legacy category")
    assert actions.dispatch("publish.route", HUMAN, **args, check=True)["ready"]


@pytest.mark.parametrize("quote,returned,stored,order,as_written", [
    # a map link of a known form puts the latitude first, whatever order the reader returned
    ("https://www.google.com/maps/place/44.961162,6.243941", [6.243941, 44.961162], [6.243941, 44.961162], "lon_lat", ["44.961162", "6.243941"]),
    ("https://www.google.com/maps/place/44.961162,6.243941", [44.961162, 6.243941], [6.243941, 44.961162], "lon_lat", ["44.961162", "6.243941"]),
    ("https://www.multi-pitch.com/map/?loc=58.26094,-5.38266", [58.26094, -5.38266], [-5.38266, 58.26094], "lon_lat", ["58.26094", "-5.38266"]),
    ("https://www.openstreetmap.org/#map=15/46.6122/12.2956", [46.6122, 12.2956], [12.2956, 46.6122], "lon_lat", ["46.6122", "12.2956"]),
    # letters and words beside the numbers
    ("Parkplatz 12°17.733'E 46°36.733'N", [46.61222, 12.29555], [12.29555, 46.61222], "lon_lat", ["12°17.733'", "46°36.733'"]),
    ("lat 46.6122 lon 12.2956", [12.2956, 46.6122], [12.2956, 46.6122], "lon_lat", ["46.6122", "12.2956"]),
    # a number above 90 can only be a longitude
    ("Devils Tower (44.589680, -104.715252)", [44.58968, -104.715252], [-104.715252, 44.58968], "lon_lat", ["44.589680", "-104.715252"]),
    # the page does not say: kept in the page's order, marked, never guessed
    ("Park near the lighthouse (58.237948, -5.400902).", [58.237948, -5.400902], [58.237948, -5.400902], "not_known", ["58.237948", "-5.400902"]),
    ("Park near the lighthouse (58.237948, -5.400902).", [-5.400902, 58.237948], [58.237948, -5.400902], "not_known", ["58.237948", "-5.400902"]),
])
def test_code_sets_which_number_is_the_latitude_only_from_the_page(quote, returned, stored, order, as_written):
    """Michel, 2026-12-08: "we always capture the original and code normalises after"."""
    out = extract.Checker(quote, "cap").features([{"kind": "parking", "label": None, "quote": quote,
                                                  "geometry": {"type": "Point", "coordinates": returned}}], "parking")
    assert out[0]["geometry"]["coordinates"] == stored and out[0]["order"] == order
    assert out[0]["coordinates_as_written"] == as_written
    assert ("order_from" in out[0]) is (order == "lon_lat")

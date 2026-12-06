"""Extraction gold builders for web sites (UKC, theCrag, multi-pitch.com) and the prose
review flow. Tiny hand-made pages only: nothing fetched, nothing from a real site."""
import json

import pytest

from research.agents.routes_gold import gold_multipitch as MP
from research.agents.routes_gold import gold_prose as P
from research.agents.routes_gold import gold_thecrag as TC
from research.agents.routes_gold import gold_ukc as UKC
from research.agents.routes_gold import gold_web as W
from research.core import store


# --- shared plumbing -------------------------------------------------------------------

class FakeFetcher:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def fetch(self, url):
        self.calls.append(url)
        status, body = self.pages[url]
        ok = status == 200
        return {"url": url, "final_url": url, "ok": ok, "http_status": status, "content_type": "text/html",
                "content": body.encode() if ok else None,
                "reason": None if ok else f"HTTP {status}"}


def test_page_cache_fetches_once_and_stops_on_refusal():
    f = FakeFetcher({"https://a.test/1": (200, "<p>hi</p>"), "https://a.test/2": (404, ""),
                     "https://a.test/3": (403, "")})
    c = W.PageCache("site", fetcher=f)
    assert c.get("https://a.test/1") == b"<p>hi</p>"
    assert c.get("https://a.test/1") == b"<p>hi</p>" and f.calls.count("https://a.test/1") == 1
    assert c.get("https://a.test/2") is None
    with pytest.raises(W.Blocked):
        c.get("https://a.test/3")
    assert W.PageCache("site", offline=True, fetcher=f).get("https://a.test/9") is None


def test_split_text_checks_and_outputs():
    assert W.split_of("x", "42") == W.split_of("x", "42")
    assert W.in_text("HVS 5a", "Grade:\nHVS   5a ***") and not W.in_text("E1", "HVS 5a")
    assert W.number_m_in(115, "115m, 4 pitches.") and not W.number_m_in(15, "115m")
    assert W.excluded_text("Via Steger, Sella Towers") and not W.excluded_text("Brenta")
    items = [W.make_item("site", f"site-{i}", "u", "t", [W.route_expected("A")]) for i in range(6)]
    split = W.write_outputs("site", items, {}, lambda i: i["id"], holdout=True)
    assert split["dev"] == [] and len(split["test"]) == 6
    assert all(i["source"] == "site" for i in W.read_items("site"))


# --- UKC ------------------------------------------------------------------------------------

def ukc_page(name="Pothole Slab", grade="HVS <span>5a</span>", info="115m, 4 pitches.", desc="", roi=True):
    card = ('<div class="card"><div class="card-header">Route of Interest</div><div class="card-body">'
            '<h5><a href="/logbook/c.php?i=1">Cavalli crack</a></h5><p>Grade: HVS 5a ***<br/></p></div></div>') if roi else ""
    return (f'<html><head><title>UKC Logbook</title></head><body><div id="breadcrumb-container"><div class="nav-tabs-header">'
            f'<h1>{name} <small>{grade}</small></h1></div></div><div id="main"><div><span class="text-muted">{info}</span><br/>'
            f'{desc}</div><h3>Feedback</h3><p>There is no feedback for this climb.</p></div>{card}</body></html>').encode()


ROW = {"id": 680492, "name": "Pothole Slab", "slug": "pothole_slab-680492", "techgrade": "5a", "height": 115,
       "pitches": 4, "gradetype": 2, "desc": "P1 - 4c<br />P2 - 4b<br />P3 - 4b<br />P4 - 5a"}


def test_ukc_table_data_and_a_full_item():
    html = 'x table_data = [{"id": 1, "name": "A [b]", "desc": "say \\"hi\\" ]"}]; y'
    assert UKC.table_data(html)[0]["name"] == "A [b]"
    item, why = UKC.build_item("cir_mhor-13421", ROW, ukc_page(desc="P1 - 4c<br/>P2 - 4b<br/>P3 - 4b<br/>P4 - 5a"))
    assert why == [], why
    (main,) = item["expected"]["routes"]     # the "Route of Interest" card is clutter, never a route
    assert "promo_card" in item["tags"]
    assert main == {"name": "Pothole Slab", "grade": "HVS 5a", "length_m": 115, "pitches": 4,
                    "pitch_grades": {"1": "4c", "2": "4b", "3": "4b", "4": "5a"}}
    assert item["source"] == "ukc" and "Pothole Slab" in item["input"]["text"]


def test_ukc_grade_list_reads_by_position_and_arguable_pages_are_left_out():
    row = dict(ROW, pitches=2, height=48, techgrade="5c", desc="5c, 5b")
    item, why = UKC.build_item("x", row, ukc_page(grade="XS <span>5c</span>", info="48m, 2 pitches.", roi=False))
    assert why == [] and item["expected"]["routes"][0]["pitch_grades"] == {"1": "5c", "2": "5b"}
    # pitch grades in another form, a second count, another grade, a length the page lacks
    for desc in ("#1. 80ft 5+ (5b) Trend left", "(The pillar) 16 pitches. Fine.", "5c+ or 5a A0", "2 pitch, 45m route"):
        r = dict(ROW, desc=desc, height=0 if "45m" in desc else 115)
        assert UKC.build_item("x", r, ukc_page(info="4 pitches." if "45m" in desc else "115m, 4 pitches."))[0] is None, desc


# --- theCrag ------------------------------------------------------------------------------

def tick(rid, name, grade, height, pitches, rows=(), desc=""):
    data = json.dumps({"id": str(rid), "name": name, "gradeAtom": {"grade": grade}, "displayHeight": [height, "m"],
                       "pitches": str(pitches)}).replace('"', "&quot;")
    prow = "".join(f'<div><span class="pitches__number">{n}</span>'
                   + (f'<span class="grd gb2">{g}</span>' if g else "") + f'{ln}</div>' for n, g, ln in rows)
    return (f'<div class="route" data-route-tick="{data}"><div class="title"><span class="r-grade"><span>{grade}</span></span>'
            f'<span class="name"><a href="/en/climbing/x/route/{rid}"><span class="primary-node-name">{name}</span></a></span>'
            f'<span class="flags"><span class="attr">{height}m, <span title="{pitches} pitches">{pitches}</span></span></span></div>'
            + (f'<div class="pitches">{prow}</div>' if rows else "") + f'<div class="markdown">{desc}</div></div>')


def crag_page(*ticks_):
    return (f'<html><head><title>Wand, Trad climbing | theCrag</title></head><body><div class="content">map</div>'
            f'<div class="regions__content"><form class="logascentflow"><div class="node-listview">{"".join(ticks_)}'
            f'</div></form></div></body></html>').encode()


def test_thecrag_crag_page_keeps_the_route_list_and_reads_each_route():
    page = crag_page(tick(1, "Westkante", "5-", 280, 3, [(1, "4", "40m"), (2, "5-", "50m"), (3, None, "30m")]),
                     tick(2, "Dülfer", "4+", 150, 6))
    text = TC.page_text(page, "https://www.thecrag.com/en/climbing/x/area/9")
    assert "Westkante" in text and "Dülfer" in text   # the tick form no longer hides the list
    item, why = TC.build_crag_item("https://www.thecrag.com/en/climbing/x/area/9", page, "9")
    assert why == [], why
    west, dul = item["expected"]["routes"]
    assert west == {"name": "Westkante", "grade": "5-", "length_m": 280, "pitches": 3,
                    "pitch_grades": {"1": "4", "2": "5-", "3": None}}
    assert dul["pitches"] is None and "bare_pitch_number" in item["tags"]   # "150m, 6" does not say pitches
    assert item["source"] == "thecrag" and item["meta"]["split_key"] == "9"


def test_thecrag_arguable_routes_leave_the_page_out():
    bad = crag_page(tick(1, "A", "6", 200, 2, [(1, "6", "100m"), (2, "5", "100m")], desc="Die 3. SL im 7. Grad, 1. SL 6a"),
                    tick(2, "B", "5", 100, 2, [(1, "5", "50m"), (2, "4", "50m")]))
    assert TC.build_crag_item("u/area/1", bad, "1")[0] is None
    route = (b'<html><head><title>6 Fossegrimen, 775m Trad climb</title></head><body><div class="regions__content">'
             b'<h1><span itemprop="name">Fossegrimen</span><span class="grade">{UIAA} 6-</span></h1>'
             b'<ul><li>Length: 780m</li><li>Pitches: 1</li></ul></div></body></html>')
    item, why = TC.build_route_item("https://www.thecrag.com/en/climbing/x/route/5", route, "k")
    assert item is None and any("title states" in w for w in why)


# --- multi-pitch.com (hold-out) ----------------------------------------------------------

REC = {"climbData": {"id": "2", "routeName": "Doorpost", "cliff": "Bosigran", "status": "publish", "length": "67",
                     "pitches": "3", "originalGrade": "HS 4b", "tradGrade": "HS", "techGrade": "4b", "gradeSys": "BAS",
                     "intro": "A classic.", "pitchInfo": '<strong class="pitch-title">Pitch 1 – <span>27m</span> 4a</strong> x '
                     '<strong class="pitch-title">Pitch 2 – 15m 4b</strong> y <strong class="pitch-title">Pitch 3 – 25m 4a</strong>'},
       "topoData": {"alternatives": [{"routeName": "Ledge Climb", "grade": "HVD 3c", "length": "63m",
                                      "description": "A gem."}]}}


def mp_page(grade="HS&nbsp;4b"):
    return (f'<html><head><title>Doorpost on Bosigran</title></head><body><main><h1>Bosigran - Doorpost</h1>'
            f'<div class="info-ring"><span class="grade what">Grade</span><span class="grade amount" id="grade">{grade}</span></div>'
            f'<div class="info-ring"><span class="grade what">Length</span><span class="grade amount" id="length">67m</span></div>'
            f'<div class="info-ring"><span class="grade what">Pitches</span>\n<span class="grade amount" id="pitches">3</span></div>'
            f'<p id="pitchInfo"><strong class="pitch-title">Pitch 1 – 27m 4a</strong> x <strong class="pitch-title">Pitch 2 – 15m 4b</strong>'
            f' y <strong class="pitch-title">Pitch 3 – 25m 4a</strong></p><details><summary>undefined. Ledge Climb | HVD 3c - 63m</summary>\n'
            f'<p>A gem.</p></details><div><a href="/climbs/pegasus-on-chair-ladder/">Pegasus on Chair Ladder</a>'
            f'<p>70m climb graded HS 4b.</p></div><script>trackGA("ID = 2 | N = Doorpost")</script></main></body></html>').encode()


def test_multipitch_item_with_alternative_and_nearby_routes():
    peg = {"climbData": {"routeName": "Pegasus", "cliff": "Chair Ladder", "length": "70", "originalGrade": "HS 4b"}}
    assert MP.climb_id(mp_page()) == "2"
    item, why = MP.build_item("https://www.multi-pitch.com/climbs/doorpost-on-bosigran/", mp_page(), REC,
                              {"pegasus on chair ladder": peg})
    assert why == [], why
    main, alt = item["expected"]["routes"]   # the nearby-climb card is clutter, never a route
    assert "nearby_card" in item["tags"]
    assert main.pop("grade_parts") == {"british_adjectival": "HS", "free": "4b"}   # from the record's grade system
    assert main == {"name": "Doorpost", "grade": "HS 4b", "length_m": 67, "pitches": 3,
                    "pitch_grades": {"1": "4a", "2": "4b", "3": "4a"}}
    assert (alt["name"], alt["grade"], alt["length_m"]) == ("Ledge Climb", "HVD 3c", 63)
    assert item["source"] == "multi-pitch"


def test_multipitch_leaves_out_integration_climbs_and_two_grades():
    assert MP.build_item("u", mp_page(), {**REC, "climbData": {**REC["climbData"], "id": "26"}}, {})[0] is None
    rec = {**REC, "climbData": {**REC["climbData"], "originalGrade": "TD (f6a+)", "tradGrade": "HS", "techGrade": "4b",
                                "intro": "Its graded f6a+ with an alpine grade of TD."}}
    item, why = MP.build_item("u", mp_page(), rec, {})
    assert item is None and any("grade" in w for w in why)
    assert MP.HOLDOUT and len(MP.DEBUGGED) <= 5


# --- prose drafts, review page, approval ---------------------------------------------------

TEXT = ("Title: Via Test\n\n# Cima Test – Via Test\n900 mt di sviluppo e 3 lunghezze.\n"
        "- L1, 40 m, 5+ : fessura\n- L2, 30 m, 4 e 4+ : placca\n- L3, 20 m, 3 : uscita\n"
        "Discesa: 2 doppie da 30 m.\n")
URL = "https://www.example.org/via-test"


def spec():
    return {"url": URL, "language": "it", "summary_en": "A test route.",
            "routes": [{"name": ["Via Test", "# Cima Test – Via Test"], "grade": None,
                        "length_m": [900, "900 mt di sviluppo"], "pitches": [3, "3 lunghezze"],
                        "pitch_lines": {"pattern": r"^- L(?P<n>\d+)(?P<g>[^:]*):"}}]}


def test_prose_draft_checks_quotes_and_expands_pitch_lines():
    d, problems = P.build_draft(spec(), TEXT)
    assert problems == []
    r = d["routes"][0]
    assert d["status"] == "draft" and d["source"] == "prose-example.org"
    assert [(p["number"], p["value"]) for p in r["pitch_grades"]] == [(1, "5+"), (2, None), (3, "3")]
    assert "several grades" in r["pitch_grades"][1]["note"]
    assert r["fields"]["grade"]["value"] is None
    bad = spec()
    bad["routes"][0]["length_m"] = [950, "900 mt di sviluppo"]          # value not in its quote
    bad["routes"][0]["pitches"] = [2, "2 doppie da 30 m"]                 # a descent quote
    _, problems = P.build_draft(bad, TEXT)
    assert any("not visible" in p for p in problems) and any("descent" in p for p in problems)
    bad["routes"][0]["grade"] = ["6a", "grado 6a"]                       # quote not on the page
    assert any("not verbatim" in p for p in P.build_draft(bad, TEXT)[1])


def test_prose_review_page_and_approval():
    store.write_bytes(f"{P.TEXTS}/{W.url_key(URL)}.txt", TEXT.encode())
    store.write_json(f"{P.SPECS}/one.json", spec())
    out = P.drafts(log=lambda *a: None)
    assert out["summary"]["drafts"] == 1
    page = store.read_bytes(P.page(log=lambda *a: None)).decode()
    for needle in ("Export decisions", "prefers-color-scheme: dark", "<mark", "English reading aid", URL):
        assert needle in page
    did = out["drafts"][0]["id"]
    dec = {"reviewer": "t", "items": {did: {"routes": [{
        "fields": {"name": {"action": "approve"}, "grade": {"action": "not_stated"},
                   "length_m": {"action": "correct", "value": "900"}, "pitches": {"action": "approve"}},
        "pitch_grades": {"1": {"action": "approve"}, "2": {"action": "correct", "value": "4+"},
                         "3": {"action": "approve"}}}]}}}
    res = P.approve(dec)
    assert res["skipped"] == {}
    (item,) = res["items"]
    assert item["source"] == "prose-example.org"
    assert item["expected"]["routes"][0] == {"name": "Via Test", "grade": None, "length_m": 900, "pitches": 3,
                                             "pitch_grades": {"1": "5+", "2": "4+", "3": "3"}}
    # a correction the page does not contain, or a missing decision, keeps the item out
    dec["items"][did]["routes"][0]["pitch_grades"]["2"] = {"action": "correct", "value": "6a"}
    assert P.approve(dec, write=False)["items"] == []
    del dec["items"][did]["routes"][0]["fields"]["name"]
    assert did in P.approve(dec, write=False)["skipped"]

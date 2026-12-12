"""The multi-pitch.com export view of a curated record: nothing inferred, converted or guessed."""
import copy
import json
from pathlib import Path

import pytest

from research.export import multipitch as mp

KEY = "record/italy/veneto/cima-test/via-prova.json"
NAT = "research/italy/veneto/test-ab12/extract/somesite/0123456789abcdef/extract-1/via-prova.json"
HUMAN = {"kind": "human", "name": "tester"}


def val(value, original=None, quote=None, site="example.org", approximate=False, numbers=None):
    v = {"value": value, "attribution": {"kind": "source", "record": NAT, "actor": HUMAN,
                                         "evidence": [{"capture": "research/x/capture/a.json", "quote": quote or str(value)}],
                                         "source_check": {"state": "by scraper", "domain": site}}}
    if original is not None:
        v["original"] = original
    if approximate:
        v["approximate"] = True
    if numbers:
        v["numbers"] = numbers
    return v


def cf(*values, decision="accepted"):
    return {"values": list(values), "decision": decision, "decided_by": HUMAN, "decided_at": "t"}


def grade(text, system):
    return {"value": text, "system": system, "original": text,
            "parts": {"free": [{"value": text, "system": system}], "obligatory": None, "aid": None, "alpine": "TD",
                      "british_adjectival": None, "commitment": None, "objective_danger": None, "equipment": None,
                      "exposure": None, "other": [], "unassigned": []}}


def record(fields=None, pitches=None, pictures=None, private=None):
    return {"key": KEY, "version": 2, "research_id": "italy/veneto/test-ab12", "legacy": False,
            "fields": fields or {}, "pitches": pitches or [], "map_features": [],
            "pictures": pictures or [], "private_evidence": private or [],
            "published_by": HUMAN, "published_at": "2026-12-11T10:00:00+0000", "derived_from": []}


FULL = record(
    fields={"name": cf(val("Via Prova")), "crag": cf(val("Cima Test")),
            "grade": cf(val(grade("VI+", "uiaa"), original="VI+")),
            "length": cf(val(300, original="300 m")), "pitch_count": cf(val(8)),
            "rock_type": cf(val("dolomite", original="dolomia")),
            "description": cf(val("A fine line.", original="Una bella linea.")),
            "approach.time": cf(val("1 h 30 min", original="1 h 30 min")),
            "approach.text": cf(val("From the hut, path 101.")),
            "descent.methods.1": cf(val("Abseil the route, 4 abseils of 30 m.",
                                        numbers=[{"what": "abseil count", "value": 4, "unit": None, "quote": "4 abseils"},
                                                 {"what": "each abseil", "value": 30, "unit": "m", "quote": "30 m"}]),
                                    decision="picked"),
            "descent.rope_length": cf(val(60, original="corde da 60 m")),
            "protection.belays.1": cf(val("two bolts with chain")),
            "conditions.aspect.1": cf(val("South", original="Sud")),
            "sector": cf(val("Parete Sud"))},
    pitches=[{"number": 2, "fields": {"grade": cf(val(grade("V", None), original="V")), "length": cf(val(40))}},
             {"number": 1, "fields": {"grade": cf(val(grade("VI+", "uiaa"))), "length": cf(val(35)),
                                      "description": cf(val("Up the crack.")), "crux": cf(val("crux"))}}],
    pictures=[{"picture": "research/x/capture/s/p1.jpg", "capture": "research/x/capture/s/a.json",
               "caption": "The face", "rights": "open_licence", "url": "https://example.org/p1.jpg", "target": "pictures"}],
    private=[{"picture": "research/x/capture/s/p2.jpg", "capture": "research/x/capture/s/a.json",
              "caption": "Copyright topo", "rights": "copyrighted", "url": "https://example.org/p2.jpg", "target": None}])


def texts(f):
    return [v["text"] for v in f["values"]]


def test_full_record_fills_the_card_and_the_page():
    before = copy.deepcopy(FULL)
    got = mp.convert(FULL, crag_position={"lat": 46.6, "lon": 12.3, "from": "roster"})
    assert FULL == before, "the stored record is never changed"
    c = got["card"]
    assert texts(c["routeName"]) == ["Via Prova"] and texts(c["cliff"]) == ["Cima Test"]
    assert c["length"]["values"][0]["value"] == 300 and c["length"]["values"][0]["unit"] == "m"
    assert c["length"]["values"][0]["as_written"] == "300 m"
    assert texts(c["pitches"]) == ["8"] and texts(c["approachTime"]) == ["1 h 30 min"]
    assert c["geoLocation"] == {"lat": 46.6, "lon": 12.3, "from": "roster", "of": "crag"}
    assert c["country"]["text"] == "Italy" and c["county"]["text"] == "Veneto"
    assert c["approachDifficulty"] is None and c["project"] is None
    page = got["climbData"]
    assert texts(page["rock"]) == ["dolomite"] and page["rock"]["values"][0]["as_written"] == "dolomia"
    assert [p["number"] for p in page["pitchInfo"]] == [1, 2]
    assert texts(page["pitchInfo"][0]["crux"]) == ["crux"]
    down = {d["field"]: d for d in page["descent"]}
    assert down["descent.methods.1"]["values"][0]["numbers"][0]["value"] == 4
    assert down["descent.rope_length"]["values"][0]["as_written"] == "corde da 60 m"
    assert [a["field"] for a in page["approach"]] == ["approach.time", "approach.text"]
    more = {m["field"]: m["label"] for m in got["more"]}
    assert more == {"protection.belays.1": "Belays", "conditions.aspect.1": "Facing", "sector": "Sector"}
    src = c["routeName"]["values"][0]["source"]
    assert src == {"kind": "source", "label": "example.org", "record": NAT, "quote": "Via Prova"}
    assert got["sources"][0]["label"] == "example.org"
    assert set(mp.NO_PLACE) <= set(page) and all(page[k] is None for k in mp.NO_PLACE)
    assert got["empty"]["not_stated"] == []
    assert "http" not in json.dumps({k: v for k, v in got.items() if k != "empty"})


def test_almost_nothing_stated_stays_empty():
    got = mp.convert(record(fields={"name": cf(val("Nameless"))}))
    c, page = got["card"], got["climbData"]
    for k in ("cliff", "grade", "length", "pitches", "approachTime", "geoLocation", "tileImage"):
        assert c[k] is None, k
    assert page["rock"] is None and page["intro"] is None and page["descent"] == [] and page["pitchInfo"] == []
    assert set(got["empty"]["not_stated"]) >= {"cliff", "grade", "length", "pitches", "approachTime",
                                               "geoLocation", "tileImage", "descent"}
    assert "routeName" not in got["empty"]["not_stated"]


def test_approximate_marks_are_kept():
    rec = record(fields={"name": cf(val("X")), "length": cf(val(200, original="circa 200 m", approximate=True)),
                         "descent.methods.1": cf(val("abseil about 25 m", numbers=[
                             {"what": "each abseil", "value": 25, "unit": "m", "quote": "about 25 m", "approximate": True}]))},
                 pitches=[{"number": 1, "fields": {"length": cf(val(20, original="unos 20 m", approximate=True))}}])
    got = mp.convert(rec)
    assert got["card"]["length"]["values"][0]["approximate"] is True
    assert got["climbData"]["pitchInfo"][0]["length"]["values"][0]["approximate"] is True
    assert got["climbData"]["descent"][0]["values"][0]["numbers"][0]["approximate"] is True
    assert got["card"]["length"]["values"][0]["as_written"] == "circa 200 m"


def test_a_project_keeps_its_mark_and_its_guess_is_not_the_grade():
    rec = record(fields={"name": cf(val("Proj")), "status": cf(val("project", original="progetto")),
                         "proposed_grade": cf(val(grade("7b?", "french")))})
    got = mp.convert(rec)
    assert texts(got["card"]["project"]) == ["project"]
    assert got["card"]["project"]["values"][0]["as_written"] == "progetto"
    assert got["card"]["grade"] is None
    assert texts(got["climbData"]["proposedGrade"]) == ["7b?"]
    assert any(m["field"] == "proposed_grade" for m in got["more"])
    assert mp.convert(record(fields={"name": cf(val("Not one"))}))["card"]["project"] is None


def test_every_picture_appears_with_its_tag():
    got = mp.convert(FULL)
    assert [p["picture"] for p in got["climbData"]["pictures"]] == ["research/x/capture/s/p1.jpg", "research/x/capture/s/p2.jpg"]
    assert got["card"]["tileImage"]["picture"] == "research/x/capture/s/p1.jpg"   # list order, the free one first
    free, held = got["climbData"]["pictures"]
    assert (free["rights"], free["free"], free["credit"]) == ("open_licence", True, {"site": "s", "stated": None, "printed": None, "printed_differs": False})
    assert free["tag"] == "s · open licence"
    assert (held["rights"], held["free"], held["tag"]) == ("copyrighted", False, "© s · copyrighted")
    assert "private" not in got                                                    # no separate strip
    # a picture with no recorded rights is kept and tagged so
    bare = record(fields={"name": cf(val("X"))},
                  pictures=[{"picture": "research/x/capture/s/p3.jpg", "capture": "c", "rights": None}])
    got = mp.convert(bare)
    p = got["card"]["tileImage"]
    assert p["picture"].endswith("p3.jpg") and p["free"] is False and p["rights"] is None
    assert p["tag"] == "site not recorded · rights not recorded"


def test_credit_is_the_site_and_only_what_the_caption_states():
    assert mp.stated_credit("La vía. Foto: J. Smith") == "Foto: J. Smith"
    assert mp.stated_credit("© Club Alpino 2019") == "© Club Alpino 2019"
    assert mp.stated_credit("Photo by Ann Lee; the slab") == "Photo by Ann Lee"
    for words in (None, "The face", "Foto de la vía", "image of the wall", "Croquis de la vía"):
        assert mp.stated_credit(words) is None
    assert mp.picture_tag("copyrighted", "site.example", "Foto: J. Smith") == "© site.example · Foto: J. Smith · copyrighted"
    assert mp.picture_tag("permission_held", "site.example", None) == "site.example · permission held"
    assert mp.picture_tag("own", None, None) == "site not recorded · own"
    pic = {"picture": "research/x/capture/s/p4.jpg", "capture": "research/x/capture/s/a.json",
           "caption": "North face. Foto: A. Person", "rights": "copyrighted", "target": "pictures"}
    got = mp.convert(record(fields={"name": cf(val("X"))}, private=[pic]))["climbData"]["pictures"][0]
    assert got["credit"] == {"site": "s", "stated": "Foto: A. Person", "printed": None, "printed_differs": False}
    assert got["tag"] == "© s · Foto: A. Person · copyrighted"


def test_printed_credit_and_alt_credit_reach_the_tag():
    """What the picture agent read printed on the picture goes next to the page's credit. When
    it does not name the page's site the tag says so; the recorded rights never change."""
    pic = {"picture": "research/x/capture/s/p5.jpg", "capture": "research/x/capture/s/a.json",
           "caption": "The slab", "rights": "open_licence", "target": "pictures"}
    info = {pic["picture"]: {"site": "topos.example.org", "alt": "Photo: B. Climber",
                             "label": {"kind": "topo_line", "legibility": 3, "text": None, "printed_credit": "© Other Guides 2018"}}}
    got = mp.convert(record(fields={"name": cf(val("X"))}, pictures=[pic]), picture_info=info)["climbData"]["pictures"][0]
    assert got["credit"] == {"site": "topos.example.org", "stated": "Photo: B. Climber",
                             "printed": "© Other Guides 2018", "printed_differs": True}
    assert got["rights"] == "open_licence" and got["free"] is True
    assert got["tag"] == ("topos.example.org · Photo: B. Climber · printed on the picture: © Other Guides 2018"
                          " · printed credit does not name the page's site · open licence")
    # the page's own site printed on the picture: no note
    info[pic["picture"]]["label"]["printed_credit"] = "www.Topos.example.org"
    got = mp.convert(record(fields={"name": cf(val("X"))}, pictures=[pic]), picture_info=info)["climbData"]["pictures"][0]
    assert got["credit"]["printed_differs"] is False and "does not name" not in got["tag"]
    assert mp.printed_names_site("Croquis: Enlavertical", "en.enlavertical.com")
    assert mp.printed_names_site("Croquis: Enlavertical", "en-enlavertical-com")     # a source folder name
    assert not mp.printed_names_site("A. Person", "someblog.blogspot.com")
    assert not mp.printed_names_site("blogspot", "someblog.blogspot.com")          # hosting words never count
    assert not mp.printed_names_site(None, "site.example")


def test_a_picture_a_person_attached_says_so():
    pic = {"picture": "research/x/capture/s/p6.jpg", "capture": "research/x/capture/s/a.json", "caption": None,
           "rights": "copyrighted", "target": "approach.pictures", "attached_by": {"kind": "human", "name": "tester"}}
    got = mp.convert(record(fields={"name": cf(val("X"))}, private=[pic]))["climbData"]
    p = got["approachPictures"][0]
    assert p["attached_by"] == "tester" and p["tag"] == "© s · attached by tester · copyrighted"


def test_no_grade_conversion():
    for text, system in (("VI+", "uiaa"), ("E1 5b", "british"), ("5.10a", "yds"), ("V", None), ("6a+", "french")):
        got = mp.convert(record(fields={"name": cf(val("X")), "grade": cf(val(grade(text, system), original=text))}))
        g = got["card"]["grade"]["values"][0]
        assert g["text"] == text and g["grade"]["as_written"] == text and g["grade"]["system"] == system
        assert got["climbData"]["dataGrade"] is None and got["climbData"]["tradGrade"] is None
        assert got["climbData"]["techGrade"] is None
    # printed parts are kept as printed, never filled in
    g = mp.convert(FULL)["card"]["grade"]["values"][0]["grade"]
    assert g["parts"] == {"free": [{"value": "VI+", "system": "uiaa"}], "alpine": "TD"}


def test_curator_entry_is_named_as_such():
    v = {"value": "Walk off north", "attribution": {"kind": "curator", "record": None, "evidence": [], "actor": HUMAN}}
    got = mp.convert(record(fields={"name": cf(val("X")), "descent.text": cf(v, decision="typed")}))
    s = got["climbData"]["descent"][0]["values"][0]["source"]
    assert s == {"kind": "curator", "label": "entered by tester", "record": None, "quote": None}


# -- quoted safety facts (Michel 2026-12-12, "Protection and approach") ---------------------------

QUOTED = {"site": "guides.example", "url": "https://guides.example/via-prova"}
QUOTED_FIELDS = {
    "approach.step.1": "Follow the marked path past the old hut to the gully",
    "approach.time": "about forty five minutes from the hut on foot",
    "parking.text": "Park in the gravel area after the third hairpin bend",
    "gear": "Twelve quickdraws and two long slings for every pitch",
    "protection.own_gear.1": "Bring cams up to size four for the wide crack",
    "approach.difficulty.1": "easy",
}


def quoted_record():
    fields = {"name": cf(val("Via Prova"))}
    for f, text in QUOTED_FIELDS.items():
        fields[f] = cf({**val(text), "quoted_from": QUOTED}, decision="picked")
    fields["access_text"] = cf(val("Dogs on a lead through the farm"))     # not quoted: a plain value
    return record(fields=fields)


def test_quoted_protection_gear_approach_and_parking_carry_their_quote():
    got = mp.convert(quoted_record(), pages={NAT: {"url": QUOTED["url"], "language": "en"}})
    shown = {x["field"]: x["values"][0] for x in got["climbData"]["approach"] + got["more"]}
    for f, text in QUOTED_FIELDS.items():
        assert shown[f]["quote"] == {"site": "guides.example"} and shown[f]["text"] == text, f
    assert shown["access_text"]["quote"] is None
    assert got["card"]["approachTime"]["values"][0]["quote"] == {"site": "guides.example"}
    # the website's approach difficulty, read from a quoted value, keeps the quote
    diff = got["climbData"]["approachDifficulty"]
    assert diff["value"] == 1 and diff["values"][0]["quote"] == {"site": "guides.example"}


def test_the_page_shows_the_quotes_with_their_site():
    """The climb page and card in Chromium (research/web/js/mpcard.js), from the converter's output."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("Playwright is not installed")
    web = Path(__file__).resolve().parents[1] / "web"
    climb = mp.convert(quoted_record())

    def serve(route):
        path = route.request.url.split("//", 1)[1].split("/", 1)[1].split("?")[0]
        f = web / path
        if path.endswith(".js") and f.is_file():
            return route.fulfill(status=200, body=f.read_text(encoding="utf-8"), content_type="text/javascript")
        return route.fulfill(status=200, body="<!doctype html><html><body></body></html>", content_type="text/html")
    try:
        p = sync_playwright().start()
        browser = p.chromium.launch()
    except Exception as e:
        pytest.skip(f"Playwright's Chromium cannot start ({type(e).__name__})")
    try:
        page = browser.new_page()
        page.route("**/*", serve)
        page.goto("http://app.test/blank.html")
        got = page.evaluate("""async climb => {
          const m = await import('/js/mpcard.js');
          const pg = m.mpPage(climb), card = m.mpCard(climb);
          document.body.append(pg, card);
          const lines = [...pg.querySelectorAll('li')].map(li => li.textContent);
          return {lines, quoted: [...pg.querySelectorAll('.src.quoted')].map(x => x.textContent),
                  q: [...pg.querySelectorAll('q.mp-quote')].map(x => x.textContent),
                  card: card.textContent,
                  ring: [...pg.querySelectorAll('.info-ring')].map(x => x.title).join('\\n')};
        }""", climb)
    finally:
        browser.close()
        p.stop()
    for f, text in QUOTED_FIELDS.items():
        assert text in got["q"], f
        line = next(x for x in got["lines"] if text in x and "Approach difficulty:" not in x)
        assert "quoted from guides.example" in line, f
    assert not any("Dogs on a lead" in x for x in got["q"])
    assert "quoted from guides.example" in got["card"]                      # the card's approach time
    assert "quoted from guides.example" in got["ring"]                      # the approach ring's title
    site_line = next(x for x in got["lines"] if x.startswith("Approach difficulty:"))
    assert "quoted from guides.example" in site_line

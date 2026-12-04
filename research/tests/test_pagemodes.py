"""Page cleaning modes (minimal / trimmed / fallback), the re-clean command and the
needs-browser tag. Every page here is a tiny hand-made fixture; nothing is fetched."""
import json

import pytest

from research.core import actions, lineage, store
from research.core.schemas import SchemaError, validate
from research.stages import capture, extract, inbox
from research.tests.conftest import AGENT, pass_gate
from research.tests.test_capture import ctx, lead, site, write_leads  # noqa: F401  (fixture)

RID = "italy/veneto/test-crag-ab12"
URL = "https://climb.example/page"

PAGE = b"""<html><head><title>Spigolo Giallo</title><style>.x{color:red}</style>
<script>var tracking = 1;</script></head><body>
<nav class="menu"><a href="/">Home</a> <a href="/crags">Crags</a> NAVTEXT</nav>
<header><h1>Spigolo Giallo</h1></header>
<main><h2>Route</h2><p>Grade VI, 330 m, 12 pitches. See the <a href="/topo">topo</a>.</p>
<img src="/img/topo.jpg" alt="topo"><img src="data:image/gif;base64,R0lGOD" alt="dot">
<ul><li>P1 V+</li><li></li></ul>
<table><tr><td>L1</td><td>V+</td></tr></table>
<p hidden>HIDDEN-ATTR</p><p aria-hidden="true">ARIA-HIDDEN</p>
<p style="display: none">DISPLAY-NONE</p><div style="visibility:hidden">VIS-HIDDEN</div>
<svg><text>SVGTEXT</text></svg><iframe src="/ad">IFRAMETEXT</iframe>
<noscript>NOSCRIPTTEXT</noscript><template>TEMPLATETEXT</template>
<p>The same long paragraph repeated twice on the page, word for word, for the test.</p>
<p>The same long paragraph repeated twice on the page, word for word, for the test.</p>
</main>
<aside class="sidebar">Sidebar: SIDEBARTEXT</aside>
<form class="comment-form"><label>Your comment about the descent: COMMENTTEXT</label>
<input type="text" value="INPUTVALUE"><textarea>TEXTAREATEXT</textarea>
<select><option>OPTIONTEXT</option></select><button>BUTTONTEXT</button></form>
<footer>FOOTERTEXT</footer></body></html>"""


# -- PART 1: cleaning modes ---------------------------------------------------------------

def test_minimal_keeps_page_furniture_and_drops_only_the_listed_things():
    t = capture.clean_html(PAGE, URL, mode="minimal")
    assert t.startswith("Title: Spigolo Giallo\nURL: https://climb.example/page\n\n")
    for kept in ("NAVTEXT", "SIDEBARTEXT", "COMMENTTEXT", "FOOTERTEXT", "# Spigolo Giallo", "## Route",
                 "Grade VI, 330 m, 12 pitches.", "[topo](https://climb.example/topo)",
                 "[image: topo](https://climb.example/img/topo.jpg)", "- P1 V+", "L1 | V+ |",
                 "[Home](https://climb.example/)"):
        assert kept in t, kept
    for gone in ("tracking", "color:red", "HIDDEN-ATTR", "ARIA-HIDDEN", "DISPLAY-NONE", "VIS-HIDDEN", "SVGTEXT",
                 "IFRAMETEXT", "NOSCRIPTTEXT", "TEMPLATETEXT", "INPUTVALUE", "TEXTAREATEXT", "OPTIONTEXT",
                 "BUTTONTEXT", "data:image", "dot"):
        assert gone not in t, gone
    assert t.count("The same long paragraph") == 1     # exact repeated block dropped
    assert "\n-\n" not in t and not t.rstrip().endswith("-")   # empty list item leaves no bullet


def test_minimal_ignores_a_selector_and_trimmed_is_still_the_default():
    assert capture.clean_html(PAGE, URL, "main", mode="minimal") == capture.clean_html(PAGE, URL, mode="minimal")
    trimmed = capture.clean_html(PAGE, URL)
    assert trimmed == capture.clean_html(PAGE, URL, mode="trimmed")
    assert "NAVTEXT" not in trimmed and "FOOTERTEXT" not in trimmed and "Grade VI, 330 m" in trimmed


def test_fallback_uses_minimal_only_when_trimmed_keeps_under_80_percent():
    full = capture.clean_html(PAGE, URL, mode="fallback")
    assert full == capture.clean_html(PAGE, URL, mode="minimal")   # trimmed drops nav/sidebar/footer: < 80%
    lean = b"<html><head><title>T</title></head><body><main><h1>T</h1><p>" + b"Route text. " * 200 + b"</p></main></body></html>"
    assert capture.clean_html(lean, URL, mode="fallback") == capture.clean_html(lean, URL, mode="trimmed")
    with pytest.raises(ValueError):
        capture.clean_html(PAGE, URL, mode="everything")


def test_derive_records_the_mode_and_the_schema_takes_it():
    d = capture.derive(PAGE, "text/html", URL, mode="minimal")
    assert d["text_mode"] == "minimal" and d["text_status"] == "extracted" and d["needs_browser"] is False
    assert capture.derive(PAGE, "text/html", URL)["text_mode"] == capture.DEFAULT_CLEAN_MODE
    assert capture.derive(b"%PDF-1.4 nope", "application/pdf", URL)["text_mode"] is None
    m = {"capture_id": "0" * 16, "source": "climb-example", "url": URL, "status": "ok", "fetched_at": "x",
         "raw_key": "r.html", "text_status": "needs_browser", "text_mode": "minimal",
         "needs_browser": True, "needs_browser_reason": "an empty app root (#app)"}
    validate("capture", m)
    with pytest.raises(SchemaError):
        validate("capture", {**m, "text_mode": "everything"})


def test_reclean_rewrites_from_raw_without_fetching(site):  # noqa: F811
    store.write_json(f"research/{RID}/brief.json", {"languages": ["en"]})
    m = capture.capture_url(ctx(), "https://climb.example/crag/alpha", content=False)["manifest"]
    old = store.read_bytes(m["text_key"]).decode()
    n = len(site.requests)
    r = actions.dispatch("capture.reclean", AGENT, research_id=RID, mode="trimmed")   # report only
    assert r["mode"] == "trimmed" and r["pages"][0]["changed"] and r["written"] == []
    assert store.read_bytes(m["text_key"]).decode() == old
    assert "NAVTEXT" in old and "FOOTERTEXT" in old                                # default is minimal
    r = actions.dispatch("capture.reclean", AGENT, research_id=RID, mode="trimmed", write=True)
    assert r["written"] == [m["capture_id"]] and len(site.requests) == n          # nothing fetched
    new = store.read_bytes(m["text_key"]).decode()
    assert "NAVTEXT" not in new and "FOOTERTEXT" not in new
    mf = store.read_json(capture.manifest_key(RID, "climb-example", m["capture_id"]))
    assert mf["text_mode"] == "trimmed" and mf["lineage"]
    validate("capture", mf)


# -- PART 3: needs a browser -----------------------------------------------------------------

def _page(body: str, head: str = "") -> bytes:
    return f"<html><head><title>X</title>{head}</head><body>{body}</body></html>".encode()


BUNDLE = "<script>" + "function f(a){return a*2};" * 2000 + "</script>"
ARTICLE = _page("<nav>" + "<a href='/x'>Menu</a>" * 30 + "</nav><article><h1>Via Comici</h1>"
                + "<p>Long route description with many words about the climbing. </p>" * 40 + "</article>",
                head='<script type="application/ld+json">{"@type": "Article", "headline": "Via Comici"}</script>'
                + "<script>" + "window.dataLayer=window.dataLayer||[];" * 2000 + "</script>")
ROWS = [{"id": i, "name": f"Route number {i}", "slug": f"route_{i}", "grade": "HVS"} for i in range(30)]


@pytest.mark.parametrize("raw, word", ids=lambda x: x if isinstance(x, str) and len(x) < 40 else "", argvalues=[
    (_page('<div id="app"></div>' + BUNDLE), "app root"),
    (_page('<div id="__next"></div><noscript>You need to enable JavaScript to run this app.</noscript>'), "JavaScript"),
    (_page('<div id="root"><p>Loading...</p></div>'), "loading"),
    (_page('<div class="shell"><p>Caricamento in corso</p></div>'), "loading"),
    (_page("<div>Climbing</div>" + BUNDLE), "mostly script"),
    (_page('<div id="nuxt-shell">Menu</div><script>window.__NUXT__={"a":1}</script>'), "JSON state"),

    (_page("<nav>Logbook Crags Photos Forums</nav><h1>Fair Head</h1>" + "<p>A great crag by the sea. </p>" * 60 +
           "<div id='routes'></div><script>var table_data = " + json.dumps(ROWS) + ";</script>"), "data table"),
])
def test_script_drawn_pages_are_tagged(raw, word):  # ids: the expected reason word
    r = capture.browser_check(raw)
    assert r["needs_browser"] is True and word.lower() in r["reason"].lower()


@pytest.mark.parametrize("raw", ids=["article", "short-note", "table-also-in-text", "server-rendered-app"], argvalues=[
    ARTICLE,                                                     # a long article with tag-manager script
    _page("<h1>Short note</h1><p>Two lines about a crag.</p>"),  # little text, no app mark
    _page("<p>The crag faces south. </p>" * 40 + "<ul>" + "".join(f"<li>{r['name']} HVS</li>" for r in ROWS) + "</ul>"
          "<script>var table_data = " + json.dumps(ROWS) + ";</script>"),   # the table is also in the text
    _page('<div id="app">' + "<p>Server-rendered route text, a full paragraph. </p>" * 40 + "</div>" + BUNDLE),
])
def test_ordinary_pages_are_not_tagged(raw):
    assert capture.browser_check(raw) == {"needs_browser": False, "reason": None}
    assert capture.browser_check(b"%PDF", "application/pdf")["needs_browser"] is False


SPA = _page('<div id="app"></div><noscript>Please enable JavaScript.</noscript>' + BUNDLE)


def test_tagged_capture_is_kept_but_never_extracted_and_shows_in_inbox_and_leads(site, monkeypatch):  # noqa: F811
    site.pages["/crag/spa"] = (200, "text/html", SPA)
    store.write_json(f"research/{RID}/brief.json", {"languages": ["en"]})
    write_leads(RID, [lead(1, "https://climb.example/crag/spa"), lead(2, "https://climb.example/crag/alpha"),
                      lead(3, "https://other.example/x", state="found")])
    actions.dispatch("capture.run", AGENT, research_id=RID)
    ms = {m["url"]: m for m in capture.manifests(RID)}
    spa, ok = ms["https://climb.example/crag/spa"], ms["https://climb.example/crag/alpha"]
    assert spa["needs_browser"] is True and spa["text_status"] == "needs_browser" and spa["text_key"]
    assert "app root" in spa["needs_browser_reason"] and spa["text_mode"] == capture.DEFAULT_CLEAN_MODE
    assert ok["needs_browser"] is False and ok["text_status"] == "extracted"
    # roll-up per domain, stored on every lead of that domain
    st = actions.dispatch("capture.status", AGENT, research_id=RID)
    assert [b["capture_id"] for b in st["needs_browser"]] == [spa["capture_id"]]
    assert st["captures"]["climb-example"]["needs_browser"] == 1
    assert st["browser_domains"]["climb.example"]["needs_browser"] == 1
    leads = {x["id"]: x for x in store.read_json(f"research/{RID}/leads.json")["leads"]}
    assert leads["lead-1"]["needs_browser"] and "1 of 2 captured pages" in leads["lead-1"]["needs_browser_reason"]
    assert leads["lead-2"]["needs_browser"] and "needs_browser" not in leads["lead-3"]
    validate("leads", store.read_json(f"research/{RID}/leads.json"))
    # Extract never runs the agent on it; it lists it instead
    calls = []
    pass_gate("extraction")
    monkeypatch.setattr(extract, "CALL", lambda p, m, t: calls.append(p) or json.dumps(
        {"language": "en", "routes": [], "names_only": []}))
    r = actions.dispatch("extract.run", AGENT, research_id=RID, captures=[spa["capture_id"]])
    assert r["pages"] == 0 and r["needs_browser"] == [spa["capture_id"]] and calls == []
    r = actions.dispatch("extract.run", AGENT, research_id=RID, leftovers=False)
    assert r["pages"] == 1 and all("crag/spa" not in p for p in calls), r
    # inbox: one informational item that blocks nothing; not "waiting for extraction"
    box = inbox.inbox(AGENT, RID)
    item = next(i for i in box["waiting_for_human"] if i["kind"] == "needs_browser")
    assert item["items"] == [spa["capture_id"]] and item["blocks"] is False
    assert box["activity"]["pages_needing_browser"]["count"] == 1
    assert spa["capture_id"] not in box["activity"]["pages_waiting_for_extraction"]["items"]


def test_shared_capture_carries_the_tag(site):  # noqa: F811
    site.pages["/crag/spa"] = (200, "text/html", SPA)
    a = capture.capture_url(ctx(), "https://climb.example/crag/spa", content=False)["manifest"]
    b = capture.capture_url(ctx("italy/veneto/other-place-cd34"), "https://climb.example/crag/spa",
                            content=False)["manifest"]
    assert a["needs_browser"] and b["needs_browser"] and b["text_status"] == "needs_browser"
    assert lineage.read(capture.manifest_key("italy/veneto/other-place-cd34", "climb-example", b["capture_id"]))


# -- PART 2: the measured loop (no model: canned replies) -------------------------------------

def test_cleanmodes_loop_scores_counts_absent_values_and_clutter_quotes():
    from research.loops import cleanmodes as C
    page = {"id": "fixture-1", "source": "prose-climb.example", "group": "prose", "url": URL, "raw": PAGE,
            "expected": {"routes": [{"name": "Spigolo Giallo", "grade": "VI", "length_m": 330, "pitches": 12,
                                     "pitch_grades": {}}]},
            "probes": [("name", "quote", "# Spigolo Giallo"), ("grade", "quote", "Grade VI, 330 m"),
                       ("length", "metres", 330), ("pitches", "count", 12), ("grade", "quote", "SIDEBARTEXT")]}
    texts = {m: capture.clean_html(PAGE, URL, mode=m) for m in C.MODES}
    reply = {"language": "en", "names_only": [], "routes": [{
        "name": {"value": "Spigolo Giallo", "quote": "Spigolo Giallo"}, "link_up": None,
        "crag": {"value": "SIDEBARTEXT", "quote": "Sidebar: SIDEBARTEXT"}, "sector": None,
        "grade": {"value": "VI", "system": None, "original": "VI", "parts": {}, "quote": "Grade VI, 330 m"},
        "length": {"value": 330, "unit": "m", "quote": "Grade VI, 330 m"},
        "pitch_count": {"value": 12, "quote": "12 pitches"}, "pitches": [], "gear": None, "approach": None,
        "parking": None, "descent": None, "access_text": None, "restriction_text": None, "first_ascent": None,
        "description": None, "pictures": []}]}

    class Canned(C.Caller):
        def __call__(self, prompt, model, tools):
            self.calls += 1
            return json.dumps(reply)
    caller = Canned()
    rows = [C.run_page(page, m, texts, caller, "sonnet") for m in C.MODES]
    t, mi, fb = rows
    assert [x["field"] for x in t["absent"]] == ["grade"] and mi["absent"] == []   # SIDEBARTEXT only in minimal
    assert t["metrics"]["name"] == 1.0 and t["metrics"]["grade"] == 1.0 and t["metrics"]["pitches"] == 1.0
    assert t["clutter_quotes"] == [] and [q["where"] for q in mi["clutter_quotes"]] == ["Spigolo Giallo.crag"]
    assert fb["chosen"] == "minimal" and mi["chars"] > t["chars"]
    s = C.summarise(rows)
    assert s["minimal"]["prose"]["clutter_quotes"] == 1 and s["trimmed"]["all"]["absent"] == 1
    assert "| trimmed | all | 1 |" in C.markdown(s, {"date": "d", "model": "m", "pages": 1, "calls": 3, "cached": 0})


def test_cleanmodes_caller_reads_the_cache_and_stops_on_the_usage_limit():
    from research.loops import cleanmodes as C
    c = C.Caller()
    store.write_json(c.key("p", "sonnet"), {"result": "{}", "seconds": 1})
    assert c("p", "sonnet", []) == "{}" and c.cached == 1
    c.stop = "usage limit: reached"
    with pytest.raises(C.UsageLimit):
        c("another prompt", "sonnet", [])
    assert C.LIMIT_WORDS.search("Claude AI usage limit reached|1764")

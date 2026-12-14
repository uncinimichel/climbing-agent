"""Capture stage: fetcher, raw and cleaned storage, sharing, leads. No network: a fake
site served by httpx.MockTransport. All page text here is written for the tests."""
import httpx
import pytest

from research import fetch
from research.core import actions, ids, lineage, store
from research.core.schemas import validate
from research.stages import capture
from research.tests.conftest import AGENT, HUMAN

RID = "italy/veneto/test-crag-ab12"
RID2 = "italy/veneto/other-place-cd34"

LANDING = b"""<html><head><title>Climb Example</title></head><body>
<nav><a href="/crags">Crags</a> <a href="/login">Login</a></nav>
<main><h1>Welcome</h1><p>See the <a href="/crags">crag list</a>.</p>
<a href="/private/notes">private</a></main><footer>Footer junk</footer></body></html>"""
CRAGS = b"""<html><head><title>Crags</title></head><body><main><h1>Crags</h1><ul>
<li><a href="/crag/alpha">Alpha Wall</a></li><li><a href="/crag/beta">Beta Slab</a></li>
<li><a href="/login">Login</a></li><li><a href="https://elsewhere.example/x">Elsewhere</a></li>
</ul></main></body></html>"""


def crag_page(name):
    return f"""<html><head><title>{name}</title><script>var x = 1;</script></head><body>
<nav><a href="/">Home</a> NAVTEXT</nav>
<article><h1>{name}</h1><h2>Routes</h2><p>The classic line goes up the <a href="/crag/beta">left arete</a>.</p>
<img src="/img/{name.lower()}.jpg" alt="topo of {name}" width="800">
<img src="/img/logo.png" alt="site logo"><img src="/img/dot.gif" width="16" height="16">
<ul><li>Route One, 4 pitches</li></ul></article>
<footer>FOOTERTEXT</footer></body></html>""".encode()


PAGES = {
    "/robots.txt": (200, "text/plain", b"User-agent: *\nDisallow: /private/\n"),
    "/": (200, "text/html; charset=utf-8", LANDING),
    "/crags": (200, "text/html", CRAGS),
    "/crag/alpha": (200, "text/html", crag_page("Alpha")),
    "/crag/beta": (200, "text/html", crag_page("Beta")),
    "/img/alpha.jpg": (200, "image/jpeg", b"\xff\xd8JPEGALPHA" * 50),
    "/img/beta.jpg": (200, "image/jpeg", b"\xff\xd8JPEGBETA" * 50),
    "/forbidden": (403, "text/html", b"no"),
    "/busy": (429, "text/html", b"slow down"),
    "/private/notes": (200, "text/html", b"secret"),
}
PERMS = {"climb.example": "allowed", "ask.example": "ask_first", "blocked.example": "blocked"}


class Site:
    """A fake web: records every request."""

    def __init__(self, pages=None):
        self.pages = dict(PAGES if pages is None else pages)
        self.requests = []

    def handler(self, request: httpx.Request):
        self.requests.append(str(request.url))
        assert "cookie" not in request.headers
        assert request.headers["user-agent"] == fetch.USER_AGENT
        path = request.url.path
        if path == "/moved":
            return httpx.Response(301, headers={"location": "/crag/alpha"})
        if path not in self.pages:
            return httpx.Response(404, text="not found")
        code, ct, body = self.pages[path]
        return httpx.Response(code, headers={"content-type": ct, "set-cookie": "s=1"}, content=body)

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    def page_requests(self):
        return [u for u in self.requests if not u.endswith("/robots.txt")]


def permission(url):
    return {"status": PERMS.get(fetch.host_of(url), "ask_first"), "reason": "test table"}


class Clock:
    def __init__(self):
        self.t, self.sleeps = 1000.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(round(s, 3))
        self.t += s


@pytest.fixture
def site(monkeypatch, tmp_path):
    s = Site()
    monkeypatch.setattr(capture, "CLIENT", s.client())
    monkeypatch.setattr(capture, "PERMISSION", permission)
    monkeypatch.setattr(capture, "SEARCH_API", None)
    monkeypatch.setenv("RESEARCH_SOURCE_PLANS_DIR", str(tmp_path / "source_plans"))
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)  # rate limiting is tested with a fake clock
    return s


def ctx(rid=RID, max_requests=50, **kw):
    return capture.Ctx(rid, lineage.start_run(rid, "capture", AGENT), AGENT, capture.make_fetcher(max_requests), **kw)


def lead(i, url, state="approved", perm="allowed", rights="open_licence", kind="website"):
    return {"id": f"lead-{i}", "kind": kind, "title": f"lead {i}", "url": url, "language": "en",
            "permission": {"status": perm, "basis": "test"}, "rights": rights, "state": state,
            "found_by": HUMAN}


def write_leads(rid, leads):
    doc = {"research_id": rid, "leads": leads}
    validate("leads", doc)
    store.write_json(f"research/{rid}/leads.json", doc)


# -- fetcher ------------------------------------------------------------------------

def test_rate_limit_one_per_second_per_host():
    s, clock = Site(), Clock()
    f = fetch.Fetcher(client=s.client(), permission=permission, sleep=clock.sleep, clock=clock)
    assert f.fetch("https://climb.example/crags")["ok"]
    assert f.fetch("https://climb.example/crag/alpha")["ok"]
    # robots.txt, then two pages: every request after the first waits a full second
    assert clock.sleeps == [1.0, 1.0]
    assert f.requests == 2 and f.robots_requests == 1


def test_permission_refusal_never_requests():
    s = Site()
    f = fetch.Fetcher(client=s.client(), permission=permission, sleep=lambda x: None)
    for host, word in (("ask.example", "ask_first"), ("blocked.example", "blocked"), ("unknown.example", "ask_first")):
        r = f.fetch(f"https://{host}/page")
        assert not r["ok"] and word in r["reason"]
    assert s.requests == []


def test_missing_permission_checker_means_ask_first(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "research.stages.survey", None)
    monkeypatch.setitem(sys.modules, "research.search", None)
    assert fetch.default_permission("https://climb.example/")["status"] == "ask_first"


def test_robots_and_blocks_are_respected():
    s, clock = Site(), Clock()
    f = fetch.Fetcher(client=s.client(), permission=permission, sleep=clock.sleep, clock=clock)
    r = f.fetch("https://climb.example/private/notes")
    assert not r["ok"] and "robots" in r["reason"]
    r = f.fetch("https://climb.example/forbidden")
    assert not r["ok"] and "403" in r["reason"]
    assert s.page_requests().count("https://climb.example/forbidden") == 1   # not retried
    r = f.fetch("https://climb.example/busy")
    assert not r["ok"] and "429" in r["reason"]
    assert s.page_requests().count("https://climb.example/busy") == 2        # one backoff only
    assert 10.0 in clock.sleeps
    r = f.fetch("https://climb.example/moved")
    assert r["ok"] and r["final_url"] == "https://climb.example/crag/alpha"


def test_fetch_cap():
    s = Site()
    f = fetch.Fetcher(client=s.client(), permission=permission, max_requests=1, sleep=lambda x: None)
    f.fetch("https://climb.example/crags")
    with pytest.raises(fetch.FetchCapReached):
        f.fetch("https://climb.example/crag/alpha")


# -- storage ------------------------------------------------------------------------

def test_raw_verbatim_cleaned_derived_and_regenerated(site):
    lead_doc = lead(1, "https://climb.example/crag/alpha")
    got = capture.capture_url(ctx(), "https://climb.example/crag/alpha", lead=lead_doc)
    m = got["manifest"]
    validate("capture", m)
    assert m["status"] == "ok" and m["rights"] == "open_licence" and m["lead_id"] == "lead-1"
    assert store.read_bytes(m["raw_key"]) == PAGES["/crag/alpha"][2]
    assert m["raw_key"] == f"research/{RID}/capture/climb-example/{ids.capture_id(m['url'])}.html"
    text = store.read_bytes(m["text_key"]).decode()
    assert "# Alpha" in text and "## Routes" in text and "- Route One, 4 pitches" in text
    assert "[left arete](https://climb.example/crag/beta)" in text
    assert "var x" not in text                      # scripts never reach the text
    assert "NAVTEXT" in text and "FOOTERTEXT" in text   # default cleaning is minimal: menus stay
    trimmed = capture.clean_html(PAGES["/crag/alpha"][2], m["url"], mode="trimmed")
    assert "NAVTEXT" not in trimmed and "FOOTERTEXT" not in trimmed and "# Alpha" in trimmed
    assert lineage.read(m["text_key"])["derived_from"] == [m["raw_key"]]
    assert lineage.read(m["raw_key"])["stage"] == "capture"
    # pictures in the main content, icons skipped, each its own capture linked to the page
    assert [i["url"] for i in got["images"]] == ["https://climb.example/img/alpha.jpg"]
    img = got["images"][0]
    assert img["parent"] == m["capture_id"] and img["text_status"] == "none" and img["rights"] == "open_licence"
    assert store.read_bytes(img["raw_key"]) == PAGES["/img/alpha.jpg"][2]
    # the cleaned copy is regenerable from raw at any time
    mk = capture.manifest_key(RID, "climb-example", m["capture_id"])
    store.get_backend()._path(m["text_key"]).unlink()
    assert capture.regenerate_text(mk) == m["text_key"]
    assert store.read_bytes(m["text_key"]).decode() == text


def test_failed_capture_recorded_with_reason(site):
    m = capture.capture_url(ctx(), "https://climb.example/forbidden")["manifest"]
    validate("capture", m)
    assert m["status"] == "failed" and "403" in m["reason"]
    assert store.exists(capture.manifest_key(RID, "climb-example", m["capture_id"]))


def test_captures_shared_by_url_across_researches(site):
    a = capture.capture_url(ctx(RID), "https://climb.example/crag/alpha")["manifest"]
    n = len(site.page_requests())
    b = capture.capture_url(ctx(RID2), "https://climb.example/crag/alpha")["manifest"]
    assert len(site.page_requests()) == n          # no new fetch, page nor picture
    assert b["raw_key"] == a["raw_key"] and b["sha256"] == a["sha256"]
    assert lineage.read(capture.manifest_key(RID2, "climb-example", b["capture_id"]))["derived_from"] == [
        capture.manifest_key(RID, "climb-example", a["capture_id"])]
    # older than the freshness window: fetched again
    capture.capture_url(ctx(RID2, fresh_days=0), "https://climb.example/crag/alpha", content=False)
    assert len(site.page_requests()) == n + 1


def test_changed_page_keeps_old_raw(site):
    a = capture.capture_url(ctx(), "https://climb.example/crags", content=False)["manifest"]
    site.pages["/crags"] = (200, "text/html", CRAGS + b"<!-- changed -->")
    b = capture.capture_url(ctx(fresh_days=0), "https://climb.example/crags", content=False)["manifest"]
    assert b["raw_key"] != a["raw_key"] and store.read_bytes(a["raw_key"]) == CRAGS


def test_uploads():
    store.write_json(f"research/{RID}/brief.json", {"languages": ["en"]})
    photo = capture.capture_upload(RID, HUMAN, "topo.jpg", b"\xff\xd8photo", "photo")
    validate("capture", photo)
    assert photo["source"] == "upload" and photo["text_status"] == "none" and photo["rights"] == "own"
    pdf = capture.capture_upload(RID, HUMAN, "scan.pdf", b"%PDF-1.4 not really", "pdf")
    assert pdf["text_status"] == "not_extracted" and pdf["text_key"] is None
    assert store.read_bytes(pdf["raw_key"]) == b"%PDF-1.4 not really"
    with pytest.raises(ValueError):
        capture.capture_upload(RID, HUMAN, "x", b"x", "video")


# -- capture.run on leads ---------------------------------------------------------------

def test_run_fetches_only_approved_allowed_leads(site):
    write_leads(RID, [lead(1, "https://climb.example/crag/alpha"),
                      lead(2, "https://climb.example/crag/beta", state="found"),
                      lead(3, "https://ask.example/page", perm="ask_first"),
                      lead(4, "https://climb.example/forbidden")])
    r = actions.dispatch("capture.run", AGENT, research_id=RID, site_pages=1)   # the lead pages only
    assert r["fetched_leads"] == 1 and r["failed_leads"] == 1 and r["stopped"] == "queue empty"
    states = {x["id"]: x["state"] for x in store.read_json(f"research/{RID}/leads.json")["leads"]}
    assert states == {"lead-1": "captured", "lead-2": "found", "lead-3": "approved", "lead-4": "failed"}
    assert not any("ask.example" in u or "beta" in u for u in site.requests)
    st = actions.dispatch("capture.status", AGENT, research_id=RID)
    assert st["jobs"]["fetch"] == {"done": 1, "skipped": 1, "failed": 1}
    assert st["captures"]["climb-example"] == {"ok": 2, "failed": 1}


def test_run_stops_at_fetch_cap_and_resumes(site):
    write_leads(RID, [lead(1, "https://climb.example/crag/alpha"), lead(2, "https://climb.example/crags")])
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=1)
    assert "cap" in r["stopped"] and r["pending"] == 2
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=10)
    assert r["stopped"] == "queue empty" and r["fetched_leads"] == 2
    assert site.page_requests().count("https://climb.example/crag/alpha") == 1   # resumed, not refetched


def test_run_with_only_each_leads_own_page_stops_cleanly_at_the_fetch_cap(site):
    """site_pages=1 (the lead's own page and its pictures): a spent fetch limit used to
    crash the run instead of stopping it (found on the Altea end-to-end run, 2026-12-11)."""
    write_leads(RID, [lead(1, "https://climb.example/crag/alpha"), lead(2, "https://climb.example/crags")])
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=1, site_pages=1)
    assert "cap" in r["stopped"] and r["pending"] >= 1
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=20, site_pages=1)
    assert r["stopped"] == "queue empty" and r["fetched_leads"] == 2


def test_a_running_capture_says_what_it_is_doing_and_stops_saying_it_when_it_ends(site, monkeypatch):
    """The run card shows more than seconds: research.status "now" holds the step while the
    capture runs (read at the moment each lead's site is fetched), and nothing once it has
    ended, also when it failed."""
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID, "languages": ["en"]})
    write_leads(RID, [lead(1,"https://climb.example/crag/alpha"), lead(2, "https://climb.example/crags")])
    real, seen = capture.crawl_site, []

    def crawl_and_look(ctx_, lead_, stats, opts):
        seen.append(actions.dispatch("research.status", AGENT, research_id=RID)["now"].get("capture"))
        return real(ctx_, lead_, stats, opts)
    monkeypatch.setattr(capture, "crawl_site", crawl_and_look)
    actions.dispatch("capture.run", AGENT, research_id=RID, site_pages=1)
    assert [s["step"] for s in seen] == ["Fetching approved leads"] * 2
    assert [(s["done"], s["total"]) for s in seen] == [(0, 2), (1, 2)]
    assert all("climb.example" in s["detail"] for s in seen) and seen[0]["seconds_ago"] < 60
    assert actions.dispatch("research.status", AGENT, research_id=RID)["now"] == {}

    write_leads(RID, [lead(3, "https://climb.example/crag/beta")])

    def broken(*a, **kw):
        raise KeyboardInterrupt
    monkeypatch.setattr(capture, "crawl_site", broken)
    with pytest.raises(KeyboardInterrupt):
        actions.dispatch("capture.run", AGENT, research_id=RID, site_pages=1)
    assert actions.dispatch("research.status", AGENT, research_id=RID)["now"] == {}


def test_pictures_in_a_page_wide_wrapper_named_like_navigation_are_kept():
    """climber.co.uk wraps the whole page in div.nav_wrapper: its article pictures, topo included, were all dropped."""
    body = "<p>" + "A long article about the route, pitch by pitch. " * 40 + "</p>"
    raw = (f'<html><body><div class="wrapper nav_wrapper"><div class="menu"><a href="/">Home</a><img src="/m/menu-photo.jpg"></div>'
           f'<main><h1>Joy Division</h1>{body}<p><img src="/images/Topo2-WEB.jpg" alt="topo"></p></main></div></body></html>').encode()
    assert capture.image_urls(raw, "https://mag.example/a") == ["https://mag.example/images/Topo2-WEB.jpg"]


def test_inline_elements_side_by_side_are_not_glued_into_one_word():
    """multilargo.com's pitch list: <span>L1</span><span>6b</span> is pitch 1, grade 6b; read
    as "L16b" it would be a different and wrong fact."""
    from research.stages.capture import clean_html
    html = (b'<html><body><main><ol><li><span class="n">L<!-- -->1</span><span class="g">6b</span></li>'
            b'<li><span>L2</span><span>7b+</span><span>35 m</span></li></ol>'
            b'<p>Grade 6a<sup>+</sup> and <b>bold</b>text, <span>a</span> b.</p></main></body></html>')
    for mode in ("minimal", "trimmed"):
        text = clean_html(html, "https://x.example/p", mode=mode)
        assert "L1 6b" in text and "L2 7b+ 35 m" in text and "L16b" not in text, mode
        assert "6a+" in text and "boldtext" in text and "a b." in text      # text glued to an element stays as the page wrote it


def test_reused_page_cleaned_in_an_older_mode_gets_its_own_fresh_text(site):
    """A page another research fetched is not fetched again, but text made by an older
    cleaning mode is not reused: this research gets its own text from the same raw bytes."""
    a = capture.capture_url(ctx(RID), "https://climb.example/crag/alpha", content=False)["manifest"]
    ak = capture.manifest_key(RID, "climb-example", a["capture_id"])
    store.write_bytes(a["text_key"], b"OLD TRIMMED TEXT")                 # as an older mode left it
    store.write_json(ak, {k: v for k, v in store.read_json(ak).items() if k != "text_mode"})
    n = len(site.page_requests())
    b = capture.capture_url(ctx(RID2), "https://climb.example/crag/alpha", content=False)["manifest"]
    assert len(site.page_requests()) == n and b["raw_key"] == a["raw_key"]
    assert b["text_key"] != a["text_key"] and b["text_mode"] == capture.DEFAULT_CLEAN_MODE
    assert store.read_bytes(b["text_key"]) != b"OLD TRIMMED TEXT"
    assert store.read_bytes(a["text_key"]) == b"OLD TRIMMED TEXT"         # the first research's text is untouched
    assert store.read_json(capture.manifest_key(RID2, "climb-example", b["capture_id"]))["text_key"] == b["text_key"]
    # a page already in today's mode is shared whole, text included
    c = capture.capture_url(ctx(RID), "https://climb.example/crags", content=False)["manifest"]
    d = capture.capture_url(ctx(RID2), "https://climb.example/crags", content=False)["manifest"]
    assert d["text_key"] == c["text_key"]

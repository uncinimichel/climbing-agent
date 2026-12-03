"""Cleaned text: page furniture removed, climbing content kept, quotes preserved on
regeneration. Every page here is written for the tests (invented crag and routes)."""
from research.core import lineage, store
from research.stages import capture
from research.tests.conftest import AGENT

URL = "https://climb.example/topic/fake-tower-normal-route/"

FORUM = """<html><head><title>Fake Tower normal route</title></head><body>
<div class="cookie-banner" id="cmplz-cookiebanner">We use cookies. <a href="/privacy">Privacy policy</a> <button>Accept</button></div>
<header class="site-header"><ul class="menu"><li><a href="/">Home</a></li><li><a href="/forums">Forums</a></li>
<li><a href="/login">Login</a></li></ul></header>
<main>
<div class="breadcrumbs"><a href="/">Home</a> › <a href="/forums">Forums</a> › <a href="/forums/reports">Reports</a></div>
<h1>Fake Tower – Via Inventata</h1>
<div class="post">
<p>We started at 6 from the Rifugio Nessuno and walked 40 minutes to the start.</p>
<img src="data:image/svg+xml,%3Csvg%3E%3C/svg%3E" data-lazy-src="/img/fake-tower-topo.jpg" alt="Topo of Via Inventata" width="800">
<p><a href="http://pics.example/image/abc123/:6rwf6jvd">[/url:6rwf6jvd]</a></p>
<p>Great day out <img src="data:image/svg+xml,%3Csvg%3E%3C/svg%3E" alt="Wink"> with friends.</p>
<h2>Pitches</h2>
<ol><li>L1: 35 m, IV+, crack to a ledge</li><li>L2: 50 m, V-, chimney (Gruber-Kamin)</li><li>L3: 25 m, III</li></ol>
<table class="pitch-table"><tr><th>Pitch</th><th>Length</th><th>Grade</th></tr>
<tr><td><a href="/p/1">1</a></td><td><a href="/len/35">35 m</a></td><td><a href="/g/iv">IV+</a></td></tr>
<tr><td><a href="/p/2">2</a></td><td><a href="/len/50">50 m</a></td><td><a href="/g/v">V-</a></td></tr></table>
<figure><img src="/img/descent-gully.jpg" alt="descent" width="600"><figcaption>The descent gully seen from the Forcella Finta</figcaption></figure>
<h2>Descent</h2>
<p>Abseil 3 times (25 m, 25 m, 20 m) from bolted anchors to the Forcella Finta, then walk down the scree, 46°37'08"N 12°18'20"E.</p>
<p>[youtube:3gb9j1pm][/youtube:3gb9j1pm]</p>
</div>
<div class="share-buttons"><a href="https://facebook.example/share">Facebook</a> <a href="https://x.example/share">X</a> <a href="mailto:?">Mail</a></div>
<div id="respond" class="comment-respond"><h3>Leave a reply</h3><p>Log in to reply</p></div>
<div class="wpd-comment-info-bar">0 Kommentare Inline Feedbacks View all comments</div>
<section class="more-on-this"><h3>More on this</h3><ul>
<li><a href="/a/1">Climbing in Somewhere: the best crags</a></li><li><a href="/a/2">Ten classics of the Fake Range</a></li>
<li><a href="/a/3">Which nuts do I need?</a></li><li><a href="/a/4">Shoes on test</a></li></ul></section>
<div class="cards">
<div class="card"><h3><a href="/hut/1">Hut One</a></h3><p>A small hut near the lake with a...</p><a href="/hut/1">Read more</a></div>
<div class="card"><h3><a href="/hut/2">Hut Two</a></h3><p>Open from June, twenty beds and...</p><a href="/hut/2">Read more</a></div>
</div>
<p>-</p><p>Werbung</p>
</main>
<footer><a href="/imprint">Imprint</a> <a href="/privacy">Privacy</a> Footer text</footer>
</body></html>""".encode()

CONTENT = ["We started at 6 from the Rifugio Nessuno and walked 40 minutes to the start.",
           "L1: 35 m, IV+, crack to a ledge", "L2: 50 m, V-, chimney (Gruber-Kamin)", "L3: 25 m, III",
           "[35 m](https://climb.example/len/35)", "[IV+](https://climb.example/g/iv)",
           "The descent gully seen from the Forcella Finta",
           "Abseil 3 times (25 m, 25 m, 20 m) from bolted anchors to the Forcella Finta, then walk down the scree, "
           "46°37'08\"N 12°18'20\"E.",
           "[image: Topo of Via Inventata](https://climb.example/img/fake-tower-topo.jpg)",
           "Great day out", "with friends.", "# Fake Tower – Via Inventata"]
JUNK = ["cookies", "Accept", "Forums", "Login", "data:image", "[/url:", "6rwf6jvd", "youtube", "Wink",
        "facebook", "Leave a reply", "Log in to reply", "Inline Feedbacks", "More on this", "best crags",
        "Shoes on test", "Hut One", "Read more", "Werbung", "Imprint", "Footer text", "\n-\n"]


def test_cleaner_keeps_climbing_content_and_drops_furniture():
    text = capture.clean_html(FORUM, URL)
    for c in CONTENT:
        assert c in text, c
    for j in JUNK:
        assert j not in text, j


def test_lone_read_more_link_and_link_dense_main_content_are_kept():
    page = b"""<html><body><main><h1>Index</h1><ul>
<li><a href="/r/1">Via Uno</a></li><li><a href="/r/2">Via Due</a></li><li><a href="/r/3">Via Tre</a></li></ul>
<p>Spigolo Finto, 300 m, V. <a href="/r/4">Read more</a></p></main></body></html>"""
    text = capture.clean_html(page, URL)
    assert "[Via Uno](https://climb.example/r/1)" in text           # the list IS the page: kept
    assert "Spigolo Finto, 300 m, V." in text and "Read more" in text  # one read-more is not a teaser grid


def test_modifier_classes_do_not_mark_content_as_junk():
    page = b"""<html><body><main><div class="col hasSidebar"><p>Grade 6+/7-, 450 m</p></div>
<div class="is-share">ok</div><aside class="sidebar">Sidebar junk</aside></main></body></html>"""
    text = capture.clean_html(page, URL)
    assert "Grade 6+/7-, 450 m" in text and "Sidebar junk" not in text


def test_picture_selection_uses_lazy_sources_and_skips_furniture():
    pics = [p["url"] for p in capture.images(FORUM, URL)]
    assert "https://climb.example/img/fake-tower-topo.jpg" in pics      # lazy-loaded topo found
    assert "https://climb.example/img/descent-gully.jpg" in pics
    assert not any(p.startswith("data:") for p in pics)
    page = b"""<html><body><main><p>x</p><div class="social-share"><img src="/img/share-photo.jpg" width="300"></div>
<img src="/smilies/wink.gif"><div class="lightbox-gallery"><img src="/img/route.jpg" width="900"></div></main></body></html>"""
    pics = [p["url"] for p in capture.images(page, URL)]
    assert pics == ["https://climb.example/img/route.jpg"]


# -- the regeneration check -----------------------------------------------------------

RID = "italy/veneto/fake-tower-ab12"


def _capture(old_text: str, raw: bytes = FORUM) -> dict:
    run = lineage.start_run(RID, "capture", AGENT)
    kw = dict(research_id=RID, run=run, stage="capture", actor=AGENT)
    folder = f"research/{RID}/capture/climb-example"
    raw_k = lineage.write_bytes(f"{folder}/aaaaaaaaaaaaaaaa.html", raw, **kw)
    text_k = lineage.write_bytes(f"{folder}/aaaaaaaaaaaaaaaa.clean.txt", old_text.encode(), derived_from=[raw_k], **kw)
    m = {"capture_id": "aaaaaaaaaaaaaaaa", "source": "climb-example", "url": URL, "lead_id": None, "source_plan": None,
         "rights": "copyrighted", "parent": None, "status": "ok", "reason": None, "fetched_at": lineage.now(),
         "http_status": 200, "content_type": "text/html", "bytes": len(raw), "sha256": "0" * 64,
         "raw_key": raw_k, "text_key": text_k, "text_status": "extracted"}
    lineage.write_json(f"{folder}/aaaaaaaaaaaaaaaa.capture.json", m, **kw)
    return m


def _quote(m, quote, where="record"):
    """A database-style native record (flat under extract/<source>/) citing one quote."""
    store.write_json(f"research/{RID}/extract/climb-example/r{abs(hash(quote)) % 10**6}.json",
                     {"source": "climb-example", "source_url": URL, "name": {
                         "value": "Via Inventata", "as_written": "Via Inventata",
                         "evidence": [{"capture": m["raw_key"], "quote": quote}]}})


def test_text_check_reports_lost_quotes_and_keeps_old_text():
    old = "Title: x\n\nWe use cookies. Accept\n\nL1: 35 m, IV+, crack to a ledge\n"
    m = _capture(old)
    _quote(m, "L1: 35 m, IV+, crack to a ledge")       # survives
    _quote(m, "We use cookies.")                       # junk: lost
    r = capture.text_check(RID, write=True, mode="trimmed")   # trimmed drops the cookie banner
    assert r["lost_total"] == 1 and [q["quote"] for q in r["pages"][0]["lost"]] == ["We use cookies."]
    assert r["kept_old"] == ["aaaaaaaaaaaaaaaa"] and store.read_bytes(m["text_key"]).decode() == old
    assert store.read_bytes(m["raw_key"]) == FORUM                       # raw never touched
    r = capture.text_check(RID, write=True, junk_ok=["aaaaaaaaaaaaaaaa"], mode="trimmed")  # checked by hand: junk
    assert r["written"] == ["aaaaaaaaaaaaaaaa"]
    assert "cookies" not in store.read_bytes(m["text_key"]).decode()
    assert lineage.read(m["text_key"])["derived_from"] == [m["raw_key"]]


def test_text_check_rewrites_when_nothing_is_lost():
    m = _capture("Title: old\n\nAbseil 3 times (25 m, 25 m, 20 m) from bolted anchors\n")
    _quote(m, "Abseil 3 times (25 m, 25 m, 20 m) from bolted anchors")
    r = capture.text_check(RID, write=True)
    assert r["lost_total"] == 0 and r["written"] == ["aaaaaaaaaaaaaaaa"]
    assert capture.text_check(RID)["pages"][0]["changed"] is False     # idempotent


def test_picture_cap_is_respected_including_zero():
    assert capture.images(FORUM, URL, cap=0) == []
    assert len(capture.images(FORUM, URL, cap=1)) == 1
    assert len(capture.images(FORUM, URL, cap=2)) == 2


# -- content that sits where the cleaner used to lose it (hand-made pages) -----------

def test_empty_main_is_passed_over_for_the_real_content():
    page = (b"<html><head><title>Via X</title></head><body><main>Loading</main>"
            b"<div class='scheda'><h1>Via X</h1><p>" + b"Bella via di sei tiri su roccia ottima. " * 12 +
            b"</p></div></body></html>")
    text = capture.clean_html(page, URL)
    assert "Bella via di sei tiri" in text and "# Via X" in text


def test_real_main_is_still_preferred_over_the_whole_page():
    page = (b"<html><body><div class='altro'><p>" + b"Altre notizie del sito. " * 20 + b"</p></div>"
            b"<main><h1>Via Y</h1><p>" + b"Relazione della via, tiro per tiro. " * 20 + b"</p></main></body></html>")
    text = capture.clean_html(page, URL)
    assert "Relazione della via" in text and "Altre notizie" not in text


def test_title_and_grade_above_the_content_block_are_kept():
    page = (b"<html><body><div id='top'><a href='/'><h1>SITE</h1></a></div>"
            b"<div class='hdr'><h1>Slab Route <small>HVS 4c</small></h1></div>"
            b"<div id='main'><p>" + b"A fine climb up the slab on good holds. " * 10 + b"</p></div></body></html>")
    text = capture.clean_html(page, URL)
    assert "# Slab Route" in text and "HVS 4c" in text and "# SITE" not in text


def test_route_list_inside_a_form_is_kept_but_a_comment_form_is_dropped():
    routes = b"".join(b"<tr><td><input type='checkbox'>Route %d</td><td>VI+</td><td>30 m</td></tr>" % i
                      for i in range(1, 40))
    page = (b"<html><body><main><h1>Crag</h1><form action='/tick'><table>" + routes + b"</table></form>"
            b"<form class='comment-form'><label>Your name</label><input><button>Send</button></form>"
            b"</main></body></html>")
    text = capture.clean_html(page, URL)
    assert "Route 17" in text and "VI+" in text and "Your name" not in text

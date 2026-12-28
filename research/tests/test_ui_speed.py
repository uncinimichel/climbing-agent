"""Clicking a stage shows its screen fast, and every screen still opens: a real browser over
the app, on a made-up research of realistic size (research/tests/uidata.py).

The app runs in this process on a copy of that research; Chromium (Playwright, in agent/.venv)
clicks each stage in the top strip and opens each main screen in turn, then the Published
screen's route card and climb page. For each click it checks:

  (a) the time from the click until the screen finished drawing is under a budget (the aim
      is 150 ms; the budget has headroom so a busy laptop does not fail it). The table is printed.
  (b) a plain change of screen does not read the shell's counts again (inbox.list,
      research.status, web.overview, brief.get): they are read when a research opens, after
      a write, and when its files changed.
  (c) no console error and no failed request.

Then the two ways counts must come back right: after a write made in the page, and after a
change on disk made by another program. And the rail: a stage's screen lists that stage's
decisions, the rest one click away.

No network: every request off this machine gets an empty answer (maps say they did not load).
Skipped, with the reason, when Playwright or its Chromium is missing.
"""
import shutil
import socket
import statistics
import threading
import time

import pytest

from research import perf
from research.core import actions, store
from research.tests import uidata

DRAWN_BUDGET_MS = 600       # any one click
MEDIAN_BUDGET_MS = 250      # over all clicks of the measured round
SHELL = {"inbox.list", "research.status", "web.overview", "brief.get"}
HUMAN = {"kind": "human", "name": "tester"}


def _playwright_or_skip():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("Playwright is not installed (pip install playwright in agent/.venv)")
    try:
        with sync_playwright() as p:
            p.chromium.launch().close()
    except Exception as e:
        pytest.skip(f"Playwright's Chromium cannot start ({type(e).__name__}): run `playwright install chromium`")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    """The app on a private copy of the made-up research (the tests here write to it)."""
    _playwright_or_skip()
    src, info = uidata.built(tmp_path_factory)
    data = tmp_path_factory.mktemp("ui") / "data"
    shutil.copytree(src, data)
    import uvicorn

    from research import api, search
    mp = pytest.MonkeyPatch()
    mp.setenv("RESEARCH_DATA_DIR", str(data))
    mp.setenv("RESEARCH_USER", "tester")
    mp.setattr(search, "ROBOTS_FETCH", lambda url: (404, ""))     # no network
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(api.app, host="127.0.0.1", port=sock.getsockname()[1], log_level="warning"))
    t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    yield {"url": f"http://localhost:{sock.getsockname()[1]}/", "data": data, **info}
    server.should_exit = True
    t.join(5)
    mp.undo()


@pytest.fixture
def env(app, monkeypatch):
    # each test gets its own empty store from conftest: point it back at the app's data
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(app["data"]))
    store.set_backend(store.DiskBackend())
    return app


def _steps(app):
    crag, route = app["crag"], app["route"]
    return perf.screen_plan(app["rid"], crag, route)


def _published(b: perf.Browser) -> list[dict]:
    """Open a published route's card on the map page, then its climb page."""
    pg, out = b.page, []
    for name, click, shown in (("route card", ".pr.pub", ".pub-card:not([hidden])"),
                               ("climb page", ".pub-card .open-tile", ".pub-full:not([hidden])")):
        e0, f0 = len(b.errors), len(b.failed)
        t0 = pg.evaluate("() => performance.now()")
        pg.locator(click).first.click()
        pg.wait_for_selector(shown, timeout=10000)
        ms = pg.evaluate("() => performance.now()") - t0
        out.append({"name": name, "view": "published", "drawn_ms": round(ms, 1), "settled_ms": round(ms, 1), "calls": [],
                    "error": None, "console_errors": b.errors[e0:], "failed_requests": b.failed[f0:]})
    return out


def test_every_screen_opens_fast_without_reading_the_counts_again(env, capsys):
    b = perf.Browser(env["url"])
    try:
        rid = env["rid"]
        b.open(perf._href(rid))
        warm = [b.step(rid, s) for s in _steps(env)]          # first visit: modules load, caches fill
        b.step(rid, {"name": "published", "strip": "Publish"})
        warm += _published(b)
        b.page.reload()                                       # the shell reads the counts once more, then:
        b.page.wait_for_function("() => window.__drawn", timeout=60000)
        b.settle()
        rows = [b.step(rid, s) for s in _steps(env)]
        b.step(rid, {"name": "published", "strip": "Publish"})
        rows += _published(b)
    finally:
        b.close()
    with capsys.disabled():
        print("\nmeasured round (after one warm-up round):")
        perf.print_screens(rows)
    problems = [f"{r['name']}: {r['error'] or ''} {r['console_errors']} {r['failed_requests']}"
                for r in warm + rows if r["error"] or r["console_errors"] or r["failed_requests"]]
    assert not problems, problems
    slow = [f"{r['name']} {r['drawn_ms']:.0f} ms" for r in rows if r["drawn_ms"] > DRAWN_BUDGET_MS]
    assert not slow, f"over {DRAWN_BUDGET_MS} ms: {slow}"
    med = statistics.median(r["drawn_ms"] for r in rows)
    assert med <= MEDIAN_BUDGET_MS, f"median {med:.0f} ms, budget {MEDIAN_BUDGET_MS} ms"
    reread = [f"{r['name']}: {sorted(SHELL & set(r['calls']))}" for r in rows if SHELL & set(r["calls"])]
    assert not reread, f"a plain change of screen read the shell's counts again: {reread}"
    assert all(r["calls"].count(c) <= 1 for r in rows for c in SHELL | {"inbox.counts"}), "an action was called twice"


def _strip(b, label):
    return b.page.locator("#stages a.stg", has=b.page.locator(".lbl", has_text=label)).first.locator(".st").text_content()   # kept for screen readers; the steps on the left show it


def _expected_survey(rid):
    box = actions.dispatch("inbox.list", HUMAN, research_id=rid)["waiting_for_human"]
    n = sum(i["count"] for i in box if i["stage"] == "survey" and i["who"] != "agent")
    return f"{n} need you" if n else None


def _found_leads(rid, n):
    return [x for x in actions.dispatch("leads.list", HUMAN, research_id=rid)["leads"]
            if x["state"] == "found" and x["permission"]["status"] == "allowed"][:n]


def test_counts_are_right_after_a_write_and_after_a_change_on_disk(env):
    rid = env["rid"]
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(rid, "match"))
        before = _strip(b, "Survey")
        assert before == _expected_survey(rid)
        # 1. a write made in the page: the next screen reads the counts before drawing
        lead = _found_leads(rid, 1)[0]
        b.page.evaluate("async a => { const m = await import('/js/api.js'); await m.call('leads.approve', a) }",
                        {"research_id": rid, "lead_id": lead["id"]})
        assert b.page.evaluate("() => document.body.classList.contains('shell-updating')")   # old counts are dimmed
        r = b.step(rid, {"name": "review", "strip": "Review"})
        assert "inbox.list" in r["calls"]
        after = _strip(b, "Survey")
        assert after == _expected_survey(rid) != before
        assert not b.page.evaluate("() => document.body.classList.contains('shell-updating')")
        # 2. a change on disk by another program (here: this test, not the page)
        other = _found_leads(rid, 1)[0]
        actions.dispatch("leads.approve", HUMAN, research_id=rid, lead_id=other["id"])
        b.step(rid, {"name": "match", "strip": "Match"})
        want = _expected_survey(rid)
        b.page.wait_for_function("([w]) => [...document.querySelectorAll('#stages a.stg')].some(a => a.textContent.includes(w))",
                                 arg=[want], timeout=10000)
        assert _strip(b, "Survey") == want != after
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_a_stage_screen_lists_its_own_decisions_and_the_rest_on_a_click(env):
    rid = env["rid"]
    box = actions.dispatch("inbox.list", HUMAN, research_id=rid)["waiting_for_human"]
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(rid, "match"))
        b.page.locator("#bar-btn").click()       # the side bar is closed until asked for
        rail = b.page.locator("aside.rail[data-shell-rail]")
        shown = rail.locator(".q a.qi").evaluate_all("els => els.filter(e => e.offsetParent).map(e => e.title.split(':')[0])")
        assert shown and set(shown) == {"match"}
        others = [i for i in box if i["stage"] != "match"]
        more = rail.locator(".rail-more")
        assert more.inner_text() == f"{sum(i['count'] for i in others)} more in other stages"
        more.click()
        every = rail.locator(".q a.qi").evaluate_all("els => els.filter(e => e.offsetParent).map(e => e.title.split(':')[0])")
        assert len(every) == len(box)                     # nothing waiting is out of reach
        # the research home keeps everything, grouped by stage in pipeline order
        b.step(rid, {"name": "home", "strip": "Place"})
        stages = b.page.locator(".pane.center > .ibl > .ibr-d .stage").all_text_contents()
        assert len(stages) == len(box)
        order = ["brief", "survey", "roster", "capture", "extract", "match", "normalise", "review", "audit", "publish", "rules", "agents"]
        assert stages == sorted(stages, key=order.index)
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_the_strip_marks_the_stage_that_was_clicked(env):
    """Roster, Capture and Extract share a screen, and so do Normalise and Review: a click on
    any stage must mark that stage, and Roster, Capture and Extract each show their own step."""
    rid = env["rid"]
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(rid, "published"))            # a click on the stage already open draws nothing
        labels = b.page.locator("#stages a.stg .lbl").all_text_contents()
        assert labels == ["Place", "Survey", "Roster", "Capture", "Extract", "Match", "Normalise", "Review", "Publish"]
        for label in labels:
            row = b.step(rid, {"name": label, "strip": label})
            assert not row["error"], row
            cur = b.page.locator("#stages a.stg.cur .lbl").all_text_contents()
            assert cur == [label], f"clicked {label}, the strip marks {cur}"
            if label == "Roster":
                assert b.page.locator(".fr-title").inner_text() == "Route list"
                assert b.page.locator(".part-capture, .part-extract").count() == 0
            elif label == "Capture":
                assert b.page.locator(".fr-body .part-capture", has_text="name searches waiting").count() == 1
                assert b.page.locator(".part-extract, .crag").count() == 0
            elif label == "Extract":
                assert b.page.locator(".fr-body .part-extract").count() == 1
                assert b.page.locator(".part-capture, .crag").count() == 0
        # the old address without a stage still opens the screen, marked as Roster
        b.open(perf._href(rid, "roster"))
        assert b.page.locator("#stages a.stg.cur .lbl").all_text_contents() == ["Roster"]
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_picking_a_lead_does_not_move_the_list_and_says_what_is_asked(env):
    """A click on a row marks it and fills the right side; the list is not drawn again
    (it used to be rebuilt and scrolled on every click)."""
    rid = env["rid"]
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(rid, "leads"))
        pg = b.page
        assert pg.locator(".fr-ask").inner_text().strip()             # the question sits above the list
        rows = pg.locator(".pane.center .lead")
        n = rows.count()
        assert n > 3
        pg.evaluate("() => { const c = document.querySelector('.pane.center .fr-body'); c.scrollTop = c.scrollHeight; "
                    "window.__row = [...c.querySelectorAll('.lead')].at(-1); }")
        y = pg.evaluate("() => document.querySelector('.pane.center .fr-body').scrollTop")
        assert y > 0
        rows.nth(n - 1).click()
        pg.wait_for_function("() => window.__row.classList.contains('on')")       # the same element: not rebuilt
        assert pg.evaluate("() => window.__row.isConnected")
        assert pg.evaluate("() => document.querySelector('.pane.center .fr-body').scrollTop") == y
        assert pg.locator(".pane.center .lead.on").count() == 1
        assert pg.locator(".fr-ask").inner_text().strip()
        assert pg.locator(".fr-act button, .fr-act .fr-act-note").count() >= 1   # the answers, or why there is none
        assert pg.locator(".fr-beside button").count() == 0                       # beside is for looking
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_a_decision_shows_the_next_item_without_waiting_for_the_counts(env):
    """After an answer the next lead is shown as soon as the list is read again. It used to
    wait for the strip and the left list to be counted again first (about a second on a real
    research, 2026-12-13). The counts still catch up behind."""
    rid = env["rid"]
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(rid, "leads") + "?state=found")
        pg = b.page
        held = []
        pg.route("**/api/actions/inbox.list", lambda r: held.append(r))      # the counts never answer
        first = pg.locator(".pane.center .lead.on").get_attribute("data-id")
        assert first
        pg.locator(".fr-act button", has_text="Approve").first.click()
        pg.wait_for_function("(id) => { const on = document.querySelector('.pane.center .lead.on'); "
                             "return on && on.dataset.id !== id; }", arg=first, timeout=5000)
        for _ in range(100):                                                  # the counts are asked for behind it
            if held:
                break
            pg.wait_for_timeout(50)
        assert held, "the counts were not asked for again"
        assert not pg.locator(".fr-act button", has_text="Approve").first.is_disabled()   # ready for the next answer
        for r in held:
            r.continue_()
        pg.unroute("**/api/actions/inbox.list")
    finally:
        b.close()

"""The app on a phone, the side bar, and the remembered login (Michel, 2026-12-28), in a real browser.

  - no screen is wider than a phone; a screen's two panels are shown one at a time;
  - the side bar is closed until its button opens it, and a computer keeps the choice;
  - the phone's menu holds the stages and the bar, and gives them back;
  - the login is renewed without asking, a refused one is asked for, and signing out ends it.
"""
import base64
import functools
import http.server
import json
import threading
import time
from pathlib import Path

import pytest

from research import perf
from research.tests.test_ui_speed import _playwright_or_skip, app, env  # noqa: F401  (fixtures)

WEB = Path(__file__).parents[1] / "web"
WIDER = """() => { const W = innerWidth, out = [];
  if (document.documentElement.scrollWidth > W) out.push('the page');
  for (const e of document.querySelectorAll('header.top, #panes, main, main > *, .fr-head, .fr-body, .fr-act, .fr-act > *, .fr-body > *, .pane > *')) {
    if (!e.checkVisibility()) continue;
    const r = e.getBoundingClientRect();
    if (r.right > W + 1 || r.left < -1) out.push(e.tagName + '.' + e.className);
    if (!e.matches('table') && e.matches('main, .pane, .fr-body') && e.scrollWidth > e.clientWidth + 1) out.push('scrolls sideways: ' + e.className);
  } return out; }"""


@pytest.fixture
def phone(env):  # noqa: F811
    b = perf.Browser(env["url"])
    b.page.set_viewport_size({"width": 390, "height": 800})
    yield b, env
    b.close()


def test_no_screen_is_wider_than_a_phone(phone):
    b, env = phone  # noqa: F811
    rid, at = env["rid"], f"{env['crag']}/{env['route']}"
    for screen in ["", "leads", "roster", "names", "sources", "sitelabels", "match", "review", "pictures", "crags", "audit",
                   "published", f"review/{at}", f"verify/{at}", f"publish/{at}"]:
        b.open(perf._href(rid, screen))
        b.settle()
        assert not b.page.evaluate(WIDER), screen
        other = b.page.locator("#panes:not([hidden]) button")
        if other.count():
            other.nth(1).click()
            assert not b.page.evaluate(WIDER), f"{screen}, second panel"
    for h in ["#/", "#/new", "#/rules", "#/agents", "#/system", "#/system?on=aws"]:
        b.open(h)
        b.settle()
        assert not b.page.evaluate(WIDER), h
    assert not b.errors, b.errors


def test_the_phone_menu_holds_the_stages_and_gives_them_back(phone):
    b, env = phone  # noqa: F811
    b.open(perf._href(env["rid"], "names"))
    pg = b.page
    assert not pg.locator("main > .rail").is_visible()
    pg.click("#bar-btn")
    assert pg.locator("#menu #stages a.stg").count() == 9 and pg.locator("#menu .rail").is_visible()
    pg.locator("#menu #stages a.stg", has_text="Match").click()
    pg.wait_for_function("() => location.hash.endsWith('/match') && document.querySelector('main > .rail')")
    assert not pg.locator("#menu").is_visible() and pg.locator(".rail").count() == 1
    pg.set_viewport_size({"width": 1440, "height": 900})
    pg.wait_for_selector(".top #stages a.stg")


def test_a_picked_row_shows_its_details_with_the_buttons_still_there(phone):
    b, env = phone  # noqa: F811
    b.open(perf._href(env["rid"], "sources"))
    b.settle()
    row = b.page.locator(".fr-row").first
    row.click()
    assert b.page.locator(".fr-beside").is_visible() and not b.page.locator(".fr-body").is_visible()
    assert b.page.locator(".fr-act button").first.is_visible()


def test_the_side_bar_is_closed_until_asked_for_and_the_choice_is_kept(env):  # noqa: F811
    b = perf.Browser(env["url"])
    try:
        rail = b.page.locator("main > .rail")
        b.open(perf._href(env["rid"], "names"))
        assert not rail.is_visible()
        b.page.click("#bar-btn")
        assert rail.is_visible()
        b.page.reload()
        rail.wait_for(state="visible")
        b.page.keyboard.press("[")
        assert not rail.is_visible()
    finally:
        b.close()


# ---------------------------------------------------------------- the login, with the pool played by the test
def _pass(seconds):
    body = base64.urlsafe_b64encode(json.dumps({"exp": time.time() + seconds}).encode()).decode().rstrip("=")
    return f"x.{body}.y"


@pytest.fixture
def door():
    _playwright_or_skip()
    from playwright.sync_api import sync_playwright

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(WEB)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://localhost:{srv.server_port}/"
    good, seen = _pass(3600), {"token": [], "revoke": 0, "answer": 200}
    with sync_playwright() as p:
        br = p.chromium.launch()
        pg = br.new_page()

        def pool(r):
            head = {"access-control-allow-origin": "*"}
            if r.request.url.endswith("/revoke"):
                seen["revoke"] += 1
                return r.fulfill(status=200, headers=head)
            seen["token"].append(r.request.post_data)
            ok = seen["answer"] == 200
            r.fulfill(status=seen["answer"], headers=head, content_type="application/json", body=json.dumps({"id_token": good} if ok else {"error": "invalid_grant"}))

        def api(r):
            ok = r.request.headers.get("authorization") == f"Bearer {good}"
            r.fulfill(status=200 if ok else 401, content_type="application/json",
                      body=json.dumps({"actor": {"kind": "human", "name": "tester"}, "research": []} if ok else {"detail": "sign in"}))
        pg.route("**/*", lambda r: r.fallback() if "localhost" in r.request.url else r.fulfill(status=200, body=""))
        pg.route("https://login.example/**", pool)
        pg.route("**/api/**", api)
        pg.route("**/config.js", lambda r: r.fulfill(content_type="application/javascript", body="window.RESEARCH_CLOUD={region:'x',clientId:'c',login:'login.example'};"))
        yield pg, url, seen
        br.close()
    srv.shutdown()


def _hold(pg, url, token, stay):
    pg.route("**/blank", lambda r: r.fulfill(content_type="text/html", body="blank"))
    pg.goto(url + "blank")
    pg.evaluate("([t, s]) => { localStorage.setItem('rd-login', t); localStorage.setItem('rd-stay', s); }", [token, stay])
    pg.goto(url)


def test_the_login_is_remembered_and_renewed_without_asking(door):
    pg, url, seen = door
    _hold(pg, url, _pass(-10), "renewal")
    pg.wait_for_selector("main.front")
    assert len(seen["token"]) == 1 and "grant_type=refresh_token" in seen["token"][0]
    pg.reload()                                       # and the next visit needs neither Google nor the pool
    pg.wait_for_selector("main.front")
    assert len(seen["token"]) == 1
    pg.click("#me")
    pg.click("#dlg-ok")                               # Sign out
    pg.get_by_role("button", name="Sign in with Google").wait_for()
    assert seen["revoke"] == 1 and pg.evaluate("() => !localStorage.getItem('rd-login') && !localStorage.getItem('rd-stay')")


def test_a_login_that_is_over_asks_for_google_again(door):
    pg, url, seen = door
    seen["answer"] = 400
    _hold(pg, url, _pass(-10), "taken off the list")
    pg.get_by_role("button", name="Sign in with Google").wait_for()
    assert pg.evaluate("() => !localStorage.getItem('rd-stay')")
    assert not pg.locator("#bar-btn").is_visible()


def test_a_pass_the_server_keeps_refusing_ends_at_the_door(door):
    pg, url, seen = door
    pg.route("**/api/**", lambda r: r.fulfill(status=401, body="{}"))
    _hold(pg, url, _pass(3600), "renewal")
    pg.get_by_role("button", name="Sign in with Google").wait_for()
    assert len(seen["token"]) <= 2

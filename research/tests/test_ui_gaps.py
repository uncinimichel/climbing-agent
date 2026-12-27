"""Gaps found in an end-to-end run, each shown in a real browser (same app and made-up
research as test_ui_speed.py):

  - the roster screen of a research with no roster asks for nothing that fails;
  - the roster start dialog's cost follows the databases ticked in it;
  - the extract screen starts picture labelling through the same start dialog;
  - a run card shows a run as started once the stage says what it is doing;
  - the capture dialog and the roster screen say how many routes wait for a route search;
  - a route search shows which route it is on while the call is held open.
"""
import time

from research import perf
from research.core import actions, progress
from research.stages import brief
from research.tests.test_ui_speed import HUMAN, app, env  # noqa: F401  (fixtures)


def _go(b, rid, screen, query=""):
    b.page.goto(b.url + perf._href(rid, screen) + query)
    b.page.wait_for_function("() => window.__drawn", timeout=60000)
    b.settle()


def test_a_research_with_no_roster_opens_its_roster_screen_without_an_error(env, monkeypatch):
    monkeypatch.setattr(brief, "GEOCODER", lambda q: {
        "name": "Nowhere Crag", "display_name": "x", "lat": 46.5, "lon": 11.76, "country": "Italy", "country_code": "it",
        "region": "Trentino", "address_parts": ["Trentino"], "osm": {"type": "way", "id": 1}})
    rid = actions.dispatch("brief.open", HUMAN, place="Nowhere Crag", radius_km=3)["research_id"]
    b = perf.Browser(env["url"])
    try:
        _go(b, rid, "roster")
        assert "No roster yet" in b.page.locator(".fr-work").inner_text()
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_the_roster_dialog_cost_follows_the_databases_ticked(env, monkeypatch):
    from research.stages import roster
    fake = [{"source": "camptocamp", "title": "Camptocamp", "always": True, "slow": False, "lead_state": None, "approved": False, "read": False},
            {"source": "ukc", "title": "UKClimbing", "always": False, "slow": True, "lead_state": "approved", "approved": True, "read": False},
            {"source": "irishwiki", "title": "Irish wiki", "always": False, "slow": False, "lead_state": "approved", "approved": True, "read": False}]
    monkeypatch.setattr(roster, "databases", lambda rid: fake)
    b = perf.Browser(env["url"])
    try:
        _go(b, env["rid"], "roster")
        b.page.locator(".fr-menu summary").click()
        b.page.get_by_role("button", name="Rebuild the roster…").click()
        b.page.wait_for_selector("#dlg .rp-cost li")

        def cost():
            return b.page.locator("#dlg .rp-cost").inner_text()
        assert "openbeta, ukc, irishwiki over" in cost()            # an approved database starts ticked
        for s in ("ukc", "irishwiki"):
            b.page.locator(f'[data-roster-source="{s}"]').uncheck()
        assert "camptocamp, osm, openbeta over" in cost() and "ukc" not in cost()
        b.page.locator('[data-roster-source="ukc"]').check()
        assert "openbeta, ukc over" in cost() and "UKClimbing is read in a browser" in cost()
        b.page.locator('[data-roster-source="irishwiki"]').check()
        assert "ukc, irishwiki over" in cost()
        b.page.locator('[data-roster-source="ukc"]').uncheck()
        assert "openbeta, irishwiki over" in cost() and "browser" not in cost()
        assert not b.errors, b.errors
    finally:
        b.close()


def test_the_extract_screen_starts_picture_labelling_through_the_start_dialog(env):
    b = perf.Browser(env["url"])
    try:
        _go(b, env["rid"], "roster", "?stage=extract")
        b.page.locator(".fr-menu summary").click()
        b.page.get_by_role("button", name="Label the captured pictures…").click()
        b.page.wait_for_selector("#dlg-t")
        assert b.page.locator("#dlg-t").inner_text().lower() == "start label pictures?"
        assert b.page.locator('#dlg [data-limit="limit"]').count() == 1
        assert "picture" in b.page.locator("#dlg .rp-does").inner_text().lower()
        assert b.page.locator("#dlg-ok").is_disabled()          # nothing runs until the confirm tick
        b.page.keyboard.press("Escape")
        assert not b.errors, b.errors
    finally:
        b.close()


def test_a_run_card_shows_the_run_as_started_once_the_stage_says_what_it_does(env):
    b = perf.Browser(env["url"])
    try:
        _go(b, env["rid"], "roster")
        words = b.page.evaluate("""async () => { const { runWords } = await import('/js/runs.js');
          return [runWords([], null), runWords([], { step: 'Asking the databases' }), runWords(['roster-3'], null)]; }""")
        assert words == ["waiting for the run to start…", "started", "run roster-3"]
    finally:
        b.close()


def test_the_capture_dialog_and_the_roster_screen_point_to_the_route_search(env):
    b = perf.Browser(env["url"])
    try:
        pl = actions.dispatch("routesearch.plan", HUMAN, research_id=env["rid"])
        n = pl["to_search"]
        assert n > 0, "the made-up research has no route flagged for a search"
        word = f"{n} routes are" if n != 1 else "1 route is"
        _go(b, env["rid"], "roster")
        note = b.page.locator("[data-route-search-note]").first
        assert note.inner_text().startswith(f"{word} flagged for a route search: run it from Route search")
        assert note.locator("a").get_attribute("href").endswith("/sources")
        _go(b, env["rid"], "roster", "?stage=capture")
        assert b.page.locator("[data-route-search-note]").count() == 1
        b.page.get_by_role("button", name="Start capture…").click()
        b.page.wait_for_selector("#dlg [data-route-search-note]")
        b.page.locator("#dlg [data-route-search-note] a").click()
        b.page.wait_for_function("() => !document.getElementById('dlg').open")
        assert b.page.url.endswith("/sources")
        assert not b.errors, b.errors
    finally:
        b.close()


def test_a_route_search_shows_which_route_it_is_on_while_it_runs(env, monkeypatch):
    rid = env["rid"]

    def slow_run(actor, research_id, route_ids=None, max_routes=3, max_cost=1.0, more="auto"):
        progress.say(research_id, "routesearch", "Searching route 2 of 5: Made Up Route", done=1, total=5)
        time.sleep(4)
        progress.clear(research_id, "routesearch")
        return {"searched": [], "cost": 0, "left": 0, "stopped": None, "failed": [], "waiting_for_the_index": 0}
    monkeypatch.setattr(actions.REGISTRY["routesearch.run"], "fn", slow_run)
    b = perf.Browser(env["url"])
    try:
        _go(b, rid, "sources")
        b.page.get_by_role("button", name="Search the").first.click()
        b.page.wait_for_selector("#dlg-ok")
        b.page.locator("#dlg-ok").click()
        b.page.wait_for_function("() => document.body.innerText.includes('Searching route 2 of 5: Made Up Route')", timeout=8000)
        b.page.wait_for_function("() => !document.body.innerText.includes('Searching route 2 of 5')", timeout=15000)
        assert not b.errors, b.errors
    finally:
        b.close()


def test_the_start_dialog_says_who_answers_and_switches(env, monkeypatch):
    from research.core import models
    monkeypatch.setenv("RESEARCH_BEDROCK_ROLE", "1")
    b = perf.Browser(env["url"])
    try:
        _go(b, env["rid"], "roster", "?stage=extract")
        b.page.get_by_role("button", name="Extract captured pages…").first.click()
        b.page.wait_for_selector("#dlg [data-model-switch]")
        assert b.page.locator("#dlg [data-usage]").count() == 1
        b.page.locator('#dlg [data-backend="bedrock"]').click()
        b.page.wait_for_selector('#dlg[open] [data-backend="bedrock"][aria-pressed="true"]')     # opened again with the other gates
        b.page.wait_for_function("() => !document.querySelector('#dlg [data-usage]')")
        assert "$5.00" in b.page.locator("#dlg [data-model-switch]").inner_text() and models.backend() == "bedrock"
        assert b.page.locator("#dlg-ok").is_disabled()
        assert not b.errors, b.errors
    finally:
        models.choose("subscription", HUMAN)
        b.close()

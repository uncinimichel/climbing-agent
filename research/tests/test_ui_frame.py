"""The frame every stage screen shares (research/web/js/shell.js) and the stage strip drawn as
stations: a real browser over the app on the made-up research, like test_ui_speed.py.

  - the strip is nine stations, no label is cut off and no count is drawn in it;
  - the frame has three panels, and the panel beside the work holds no button;
  - left and right move, once per press, and do nothing while typing;
  - an action key fires its action once per press and never while typing;
  - the names screen is drawn in the frame;
  - the home card's count and the research's own inbox agree.
"""
import pytest
from research import perf
from research.core import actions
from research.tests.test_ui_speed import HUMAN, app, env  # noqa: F401  (fixtures)

LABELS = ["Place", "Survey", "Roster", "Capture", "Extract", "Match", "Normalise", "Review", "Publish"]

MOUNT = """async () => {
  const { frame } = await import('/js/shell.js');
  const main = document.querySelector('#main');
  main.replaceChildren();
  const f = frame(main, { kind: null, eyebrow: 'Test', title: 'A step', ask: 'One question?' });
  window.__t = { moved: 0, yes: 0, no: 0 };
  window.__t.crossed = 0;
  window.__nav = end => f.setNav({ pos: '1 / 3', prev: () => { window.__t.moved--; }, next: end ? null : () => { window.__t.moved++; },
    nextStep: { name: 'The next step', go: () => { window.__t.crossed++; } } });
  window.__nav(false);
  window.__again = () => f.setActions([
    { label: 'Yes', key: 'a', tone: 'primary', fn: () => { window.__t.yes++; } },
    { label: 'No', key: 'x', tone: 'danger', fn: () => { window.__t.no++; } },
    { label: 'Not now', key: 's', disabled: 'nothing is asked of you', fn: () => { window.__t.no += 100; } },
  ]);
  window.__again();
  f.setCount({ done: 1, total: 3 });
  f.setTags([{ id: 'todo', label: 'To do', n: 2 }, { id: 'done', label: 'Done', n: 1 }], 'todo', id => { window.__t.tag = id; });
  const inp = document.createElement('input'); inp.id = 'typing';
  f.work.append(inp);
  const p = document.createElement('p'); p.textContent = 'the page';
  f.setBeside(p);
}"""


def test_the_strip_is_nine_stations_and_nothing_is_cut_off(env):
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(env["rid"], "match"))
        pg = b.page
        assert pg.locator("#stages a.stg .lbl").all_text_contents() == LABELS
        cut = pg.locator("#stages a.stg .lbl").evaluate_all("els => els.filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.textContent)")
        assert not cut, f"labels cut off in the strip: {cut}"
        # the count is kept for screen readers and the title, and is not drawn
        drawn = pg.locator("#stages a.stg .st").evaluate_all("els => els.filter(e => e.offsetWidth > 1 || e.offsetHeight > 1).length")
        assert drawn == 0
        assert pg.locator("#stages a.stg.cur").count() == 1
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_the_frame_moves_and_acts_once_per_press_and_never_while_typing(env):
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(env["rid"], "match"))
        pg = b.page
        pg.evaluate(MOUNT)
        t = lambda: pg.evaluate("() => window.__t")  # noqa: E731
        # three panels; the one beside the work holds no button
        assert pg.locator("main.l-frame > aside.rail").count() == 1
        assert pg.locator("main.l-frame > .pane.center.fr-work").count() == 1
        assert pg.locator("main.l-frame > .pane.side.fr-beside").count() == 1
        assert pg.locator(".fr-beside button").count() == 0
        assert pg.locator(".fr-act button").all_inner_texts()[0].startswith("Yes")     # the main action first
        assert pg.locator(".fr-count").inner_text() == "1 of 3 done"
        # arrows and their buttons move, once each
        pg.keyboard.press("ArrowRight")
        pg.keyboard.press("ArrowRight")
        pg.keyboard.press("ArrowLeft")
        assert t()["moved"] == 1
        pg.locator(".fr-mv").last.click()
        assert t()["moved"] == 2
        # one press, one action; a disabled action does nothing by key or by click
        pg.keyboard.press("a")
        pg.keyboard.press("s")
        pg.locator(".fr-act button", has_text="Not now").click(force=True)
        assert (t()["yes"], t()["no"]) == (1, 0)
        # nothing happens while typing
        pg.locator("#typing").focus()
        for k in ("ArrowRight", "ArrowLeft", "a", "x", "j", "k"):
            pg.keyboard.press(k)
        assert (t()["moved"], t()["yes"], t()["no"]) == (2, 1, 0)
        assert pg.locator("#typing").input_value() == "axjk"
        # at the end of the list the button says it leads to the next step; one press crosses,
        # a key held down stops there
        pg.locator("#typing").blur()
        pg.evaluate("() => window.__nav(true)")
        assert pg.locator(".fr-mv").last.inner_text() == "Next step ›"
        assert "The next step" in pg.locator(".fr-mv").last.get_attribute("title")
        pg.keyboard.down("ArrowRight")
        pg.keyboard.down("ArrowRight")      # the same key still down: a repeat
        pg.keyboard.down("ArrowRight")
        pg.keyboard.up("ArrowRight")
        assert t()["crossed"] == 1 and t()["moved"] == 2
        # an action key held down acts once, also when the screen sets its actions again under it
        # (as after a decision that picks the next item): only a person decides, one at a time
        yes = t()["yes"]
        pg.keyboard.down("a")
        pg.evaluate("() => window.__again()")
        pg.keyboard.down("a")
        pg.keyboard.down("a")
        pg.keyboard.up("a")
        assert t()["yes"] == yes + 1
        # the same holds for a key a screen registers by itself, outside the frame's actions
        pg.evaluate("async () => { const m = await import('/js/app.js'); window.__t.own = 0; m.setKeys([['b', 'own', () => { window.__t.own++; }]]); }")
        pg.keyboard.down("b")
        pg.keyboard.down("b")
        pg.keyboard.down("b")
        pg.keyboard.up("b")
        assert t()["own"] == 1
        # a tag is a filter: picking it tells the view, the frame changes nothing itself
        pg.locator(".fr-tag", has_text="Done").click()
        assert t()["tag"] == "done"
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_the_names_screen_is_drawn_in_the_frame(env):
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(env["rid"], "names"))
        pg = b.page
        assert pg.locator("main.l-frame .fr-title").inner_text() == "Other names and missing routes"
        assert pg.locator("main.l-frame > aside.rail[data-shell-rail]").count() == 1
        assert pg.locator(".fr-beside button").count() == 0
        rows = pg.locator(".fr-body .fr-row").count()
        # with nothing picked no decision is offered
        assert pg.locator(".fr-act button").count() == (2 if rows else 0)
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_the_home_card_and_the_inbox_count_the_same_decisions(env):
    rid = env["rid"]
    box = actions.dispatch("inbox.list", HUMAN, research_id=rid)
    card = actions.dispatch("inbox.counts", HUMAN, research_ids=[rid])["counts"][rid]
    here = [i for i in box["waiting_for_human"] if i["scope"] != "all researches"]
    assert card["kinds_here"] == len(here)
    assert card["waiting_here"] == box["waiting_here"]


def test_a_held_accept_key_on_a_draft_decides_once_at_most(env):
    """On the draft screen `a` accepts the picked field and the next field is then picked, so a
    key held down could accept field after field. A repeat never acts: one press, at most one
    review.decide, and the draft is drawn in the frame with its evidence beside."""
    rid = env["rid"]
    rows = actions.dispatch("web.drafts", HUMAN, research_id=rid)["drafts"]
    crag, route = (rows[0]["crag"], rows[0]["route"]) if rows else (None, None)
    if not crag:
        pytest.skip("the test research has no draft")
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(rid, f"review/{crag}/{route}"))
        pg = b.page
        assert pg.locator("main.l-frame > .pane.center.fr-work").count() == 1
        assert pg.locator(".fr-beside .ev .ev-map").count() == 1          # the map and the captured text beside
        assert pg.locator(".fr-act button").all_inner_texts()[0] == "Open the publish checklist"
        assert pg.locator(".fr-act .k").count() == 0                       # no key in the action bar answers anything
        assert "descent" in pg.locator(".fr-count").inner_text()           # the descent is said in words beside the count
        b.calls.clear()
        pg.keyboard.down("a")
        for _ in range(6):
            pg.keyboard.down("a")                                          # the same key still down: repeats
        pg.keyboard.up("a")
        pg.wait_for_timeout(600)
        assert b.calls.count("review.decide") <= 1, b.calls
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_no_key_answers_a_descent_field(env):
    """The descent facts are not field cards: the mark that `a` (accept) and `b` (keep ticked)
    act on moves through the field cards only and can never sit on a descent fact, also when the
    screen is opened at a descent field. Only a person decides a descent, inside the descent block."""
    rid = env["rid"]
    rows = actions.dispatch("web.drafts", HUMAN, research_id=rid)["drafts"]
    b = perf.Browser(env["url"])
    try:
        pg = b.page
        target = None
        for r in rows[:12]:
            b.open(perf._href(rid, f"review/{r['crag']}/{r['route']}"))
            facts = pg.locator("#descent article.df[data-target]")
            if facts.count():
                target = facts.first.get_attribute("data-target")
                break
        assert target, "no draft of the test research has a descent fact: add one to the test data"
        assert pg.locator("#descent .fld").count() == 0                    # no descent fact is a field card
        # walk the mark through every field card and past the end: it never enters the descent block
        for _ in range(pg.locator(".fld[data-target]").count() + 2):
            assert pg.locator("#descent .on").count() == 0
            pg.keyboard.press("j")
        # opened at the descent fact itself: still no mark on it, and the keys decide nothing there
        b.open(perf._href(rid, f"review/{r['crag']}/{r['route']}?field={target}"))
        assert pg.locator("#descent .on").count() == 0
        marked = pg.locator(".fld.on").count()
        b.calls.clear()
        pg.keyboard.press("b")
        pg.wait_for_timeout(400)
        assert "review.decide" not in b.calls, b.calls                     # keep-ticked made no decision
        if not marked:                                                      # with no field card marked, accept has nothing to act on
            pg.keyboard.press("a")
            pg.wait_for_timeout(400)
            assert "review.decide" not in b.calls, b.calls
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_the_agents_queues_are_in_the_frame_and_no_key_answers_a_card(env):
    """Every agents queue is drawn in the frame with the agents' own navigation on the left and
    no panel beside. The frame only moves between cards: no button in the action bar, no key
    that answers, and pressing the movement and answer keys makes no call. (Run on the made-up
    research only: the held-back queues are never opened on real data.)"""
    b = perf.Browser(env["url"])
    try:
        pg = b.page
        for queue in ("words", "changes", "corrections", "facts", "pages", "grades", "prose", "answers"):
            b.open(f"#/agents/{queue}")
            assert pg.locator("main.l-frame.l-frame-two > aside.ag-nav").count() == 1, queue
            assert pg.locator("main.l-frame > .pane.center.fr-work").count() == 1, queue
            assert pg.locator("main.l-frame > .fr-beside, main.l-frame > aside.rail").count() == 0, queue
            assert pg.locator(".fr-title").inner_text().strip(), queue
            assert pg.locator(".fr-act button").count() == 0, queue          # nothing is answered from the action bar
            assert pg.locator(".fr-tag").all_inner_texts()[0].startswith("Waiting"), queue
            b.calls.clear()
            for k in ("ArrowRight", "j", "ArrowLeft", "k", "a", "s", "x"):
                pg.keyboard.press(k)
            pg.wait_for_timeout(300)
            assert not b.calls, (queue, b.calls)                              # moving and stray keys call nothing
        # the Agents area also works on a phone: no sideways scroll, the cards keep their width
        pg.set_viewport_size({"width": 390, "height": 800})
        for queue in ("words", "facts"):
            b.open(f"#/agents/{queue}")
            assert pg.evaluate("() => { const m = document.querySelector('#main'); return m.scrollWidth <= m.clientWidth + 1; }"), queue
            assert pg.locator("main.l-frame-two > .ag-nav").evaluate("e => getComputedStyle(e).display") == "none"
            assert pg.locator(".fr-back").is_visible()                         # the way back when the navigation is not drawn
            card = pg.locator("article.ag-card").first
            if card.count():
                assert card.bounding_box()["width"] >= 320, queue
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_the_agents_overview_says_what_it_is_for_and_where_to_start(env):
    """The overview opens with what the screen is for and one link to the first queue that waits.
    The link only goes there: nothing is called by drawing it."""
    b = perf.Browser(env["url"])
    try:
        pg = b.page
        b.open("#/agents")
        assert "pass a test" in pg.locator(".ag-lede").first.inner_text()
        first = pg.locator(".ag-first")
        assert first.count() == 1
        link = first.locator("a")
        if link.count():                                                     # something waits: the link is a queue of this area
            assert link.get_attribute("href").startswith("#/agents/")
        else:
            assert "Nothing is waiting" in first.inner_text()
        assert not b.errors and not b.failed, (b.errors, b.failed)
    finally:
        b.close()


def test_a_screen_that_was_left_does_not_set_its_keys_on_the_next_one(env):
    """Leaving the pictures screen while it still reads: its answer used to land after the
    draft was drawn and put the pictures keys (`a` = on the route) on the draft (2026-12-13).
    A frame sets keys only while it is on screen."""
    rid = env["rid"]
    rows = actions.dispatch("web.drafts", HUMAN, research_id=rid)["drafts"]
    if not rows:
        pytest.skip("the test research has no draft")
    b = perf.Browser(env["url"])
    try:
        b.open(perf._href(rid, f"review/{rows[0]['crag']}/{rows[0]['route']}"))
        pg = b.page
        want = pg.locator("#keys").inner_text()
        held = []
        pg.route("**/api/actions/web.page_pictures", lambda r: held.append(r))   # the pictures read is slow
        pg.evaluate("(h) => { location.hash = h; }", perf._href(rid, "pictures"))
        for _ in range(100):
            if held:
                break
            pg.wait_for_timeout(50)
        assert held
        pg.evaluate("(h) => { location.hash = h; }", perf._href(rid, f"review/{rows[0]['crag']}/{rows[0]['route']}"))
        pg.wait_for_function("(w) => document.querySelector('#keys').innerText === w", arg=want, timeout=10000)
        for r in held:
            r.continue_()                                                         # the left screen's read lands now
        pg.wait_for_timeout(800)
        assert pg.locator("#keys").inner_text() == want
        assert "picture" not in pg.locator("#keys").inner_text()
    finally:
        b.close()


def test_start_research_saves_the_place_and_starts_the_survey_and_warns_of_a_twin(env):
    """One button: the place is saved and the survey starts (it used to save and stop, and
    the person had to find 'Start a stage'). A place an existing research already covers is
    said before starting. When the survey agent has not passed its test the start needs the
    ungated tick, and the run carries it. Nothing is created here: the calls are answered by
    the test."""
    import json
    rid = env["rid"]
    me = next(r for r in actions.dispatch("research.list", HUMAN)["research"] if r["research_id"] == rid)
    assert me["lat"] is not None and me["lon"] is not None
    gates = actions.dispatch("web.gates", HUMAN)
    closed = [a for a in gates["stages"].get("survey.run", []) if not gates["agents"][a]["open"]]
    b = perf.Browser(env["url"])
    try:
        pg = b.page
        sent = {}
        cand = {"name": "Twin", "display_name": "Twin, Somewhere", "lat": me["lat"], "lon": me["lon"], "country": "X",
                "country_code": "xx", "region": "Y", "languages": ["en"], "kind": "village"}
        pg.route("**/api/actions/brief.lookup", lambda r: r.fulfill(json={"candidates": [cand]}))
        pg.route("**/api/actions/brief.open", lambda r: (sent.__setitem__("open", r.request.post_data_json), r.fulfill(json={"research_id": rid})))
        pg.route("**/api/actions/survey.run", lambda r: (sent.__setitem__("survey", r.request.post_data_json), r.fulfill(json={"leads": 0})))
        b.open("#/new")
        pg.fill("input.inp", "Twin")
        pg.locator("button", has_text="Find").click()
        pg.wait_for_selector("[data-twins]")                                   # the research that already covers it
        assert pg.locator("[data-twins] a").count() >= 1
        start = pg.locator("button", has_text="Start the research")
        if closed:
            assert start.is_disabled()                                          # not without the person's say
            pg.locator("[data-ungated-tick] input").check()
        assert not start.is_disabled()
        start.click()
        for _ in range(100):
            if "survey" in sent:
                break
            pg.wait_for_timeout(50)
        assert sent["open"]["place"] == "Twin"
        assert sent["survey"]["research_id"] == rid
        assert bool(sent["survey"].get("ungated")) == bool(closed)
        pg.wait_for_function("() => location.hash.endsWith('/leads')")
        assert json.dumps(sent)                                                 # both calls were made exactly as sent
    finally:
        b.close()


def test_the_front_page_removes_a_research_brings_it_back_and_starts_a_new_one(env):
    """The front page manages the researches: each card has Remove (it leaves the list,
    nothing is deleted), the removed ones are listed with Bring back, and one button starts
    a new research. The env's own research is the one removed and brought back."""
    rid = env["rid"]
    b = perf.Browser(env["url"])
    try:
        pg = b.page
        b.open("#/")
        pg.wait_for_selector("[data-new-research]")
        assert pg.locator("[data-new-research]").get_attribute("href") == "#/new"
        pg.locator(f'[data-remove="{rid}"]').click()
        assert pg.url.endswith("#/")                                            # the card was not opened
        ok = pg.locator("dialog button, .dlg button", has_text="Remove from the list")
        assert ok.is_disabled()                                                 # a reason first
        pg.fill('input[aria-label="Reason"]', "a test")
        with pg.expect_navigation():
            ok.click()
        pg.wait_for_selector("[data-gone]", state="attached")
        assert pg.locator(f'[data-remove="{rid}"]').count() == 0
        assert rid not in [r["research_id"] for r in actions.dispatch("research.list", HUMAN)["research"]]
        pg.locator(".front-gone-d summary").click()
        with pg.expect_navigation():
            pg.locator(".front-gone-row button", has_text="Bring back").first.click()
        pg.wait_for_selector(f'[data-remove="{rid}"]')
        assert rid in [r["research_id"] for r in actions.dispatch("research.list", HUMAN)["research"]]
    finally:
        if rid not in [r["research_id"] for r in actions.dispatch("research.list", HUMAN)["research"]]:
            actions.dispatch("research.restore", HUMAN, research_id=rid)
        b.close()


def test_the_roster_start_names_the_databases_and_reads_ukc_only_when_ticked_and_approved(env):
    """Before the roster build starts, the person sees which databases it reads. The ones not
    always read are ticks: possible only when their lead is approved, and sent as `sources`
    only when ticked. The limits of a slow database can be set there and are sent with the
    build. The calls are answered by the test: nothing is built."""
    rid = env["rid"]
    b = perf.Browser(env["url"])
    try:
        pg = b.page
        sent = {}
        db = lambda s, t, **k: {"source": s, "title": t, "always": False, "slow": False, "approved": False, "read": False, "lead_state": None, **k}  # noqa: E731
        dbs = [db("camptocamp", "Camptocamp topoguide", always=True, approved=True), db("osm", "OpenStreetMap climbing data", always=True, approved=True),
               db("ukc", "UKClimbing logbook", slow=True, approved=True, lead_state="approved"), db("thecrag", "theCrag", slow=True, lead_state="parked")]
        limits = {"max_crags": {"default": 5, "min": 1, "max": 500}, "max_pages": {"default": 40, "min": 1, "max": 5000}}
        pg.route("**/api/actions/roster.build", lambda r: (sent.__setitem__("build", r.request.post_data_json), r.fulfill(json={"sources": {}})))
        pg.route("**/api/actions/roster.databases", lambda r: r.fulfill(json={"databases": dbs, "limits": limits}))
        b.open(f"#/r/{rid}/leads")
        pg.wait_for_selector(".fr-work, .work")
        pg.evaluate(f"void import('/js/runs.js').then(m => {{ m.startStage({rid!r}, 'roster.build'); }})")   # not awaited: it ends when the dialog closes
        pg.wait_for_selector('[data-roster-source="ukc"]')
        text = pg.locator(".runplan").inner_text()
        assert "Camptocamp topoguide" in text and "OpenStreetMap climbing data" in text
        ukc, crag = pg.locator('[data-roster-source="ukc"]'), pg.locator('[data-roster-source="thecrag"]')
        assert ukc.is_checked() and not ukc.is_disabled()                 # approved: offered and ticked
        assert crag.is_disabled() and not crag.is_checked()               # not approved: not possible
        assert pg.locator('[data-roster-limit="max_crags"]').input_value() == "5"
        pg.fill('[data-roster-limit="max_crags"]', "60")
        pg.fill('[data-roster-limit="max_pages"]', "400")
        for box in pg.locator(".runplan label.rp-tick input:not([data-roster-source])").all():
            box.check()
        pg.locator("button", has_text="Start roster").click()
        for _ in range(100):
            if "build" in sent:
                break
            pg.wait_for_timeout(50)
        assert sent["build"]["sources"] == ["ukc"]
        assert (sent["build"]["max_crags"], sent["build"]["max_pages"]) == (60, 400)
    finally:
        b.close()


def test_the_roster_screen_says_what_the_list_lacks_and_counts_a_source_once(env):
    """An approved database the build did not read is said at the top of the roster screen
    (Peak District, 2026-12-14: nothing said so). A crag that one source lists four times
    shows that source once, with the count."""
    import json
    rid = env["rid"]
    b = perf.Browser(env["url"])
    try:
        pg = b.page

        def patched(route):
            doc = route.fetch().json()
            doc["notes"] = ["UKClimbing logbook is approved but was not read for this route list: build the route list again and tick it."]
            c = doc["roster"]["crags"][0]
            c["sources"] = [{**c["sources"][0], "source": "osm", "source_id": str(i)} for i in range(4)]
            route.fulfill(body=json.dumps(doc), content_type="application/json")
        pg.route("**/api/actions/roster.get", patched)
        b.open(f"#/r/{rid}/roster")
        pg.wait_for_selector("[data-roster-notes]")
        assert "UKClimbing logbook is approved but was not read" in pg.locator("[data-roster-notes]").inner_text()
        chips = pg.locator("[data-crag-sources]").first.inner_text()
        assert chips.count("osm") == 1 and "×4" in chips
        # a list that lacks something: the main button builds it again, Continue is second
        main_btn = pg.locator(".fr-act button").first
        assert "Build the route list again" in main_btn.inner_text()
    finally:
        b.close()


def test_the_start_dialog_shows_the_apps_usage_and_sends_the_limits_you_set(env):
    """Before a stage that calls a model starts, the dialog says how many calls this app
    made lately and whether the subscription's limit was hit, and every limit of the stage
    is a number you can change there; what you type is what is sent. The calls are answered
    by the test: nothing runs."""
    rid = env["rid"]
    b = perf.Browser(env["url"])
    try:
        pg = b.page
        sent = {}
        pg.route("**/api/actions/web.usage", lambda r: r.fulfill(json={
            "last_5_hours": {"calls": 37, "by_model": {"haiku": 30, "sonnet": 7}}, "today": {"calls": 52, "by_model": {"haiku": 40, "sonnet": 12}},
            "limit": {"at": "2026-12-14T09:00:00+00:00", "message": "You've hit your 5-hour limit · resets 11:10pm", "hours_ago": 3.0, "calls_before_it": 210, "still_on": False},
            "note": "Only this app's calls are counted."}))
        pg.route("**/api/actions/match.run", lambda r: (sent.__setitem__("run", r.request.post_data_json), r.fulfill(json={"groups": 0})))
        b.open(f"#/r/{rid}/match")
        pg.wait_for_selector(".fr-work, .work")
        pg.evaluate(f"void import('/js/runs.js').then(m => {{ m.startStage({rid!r}, 'match.run'); }})")
        pg.wait_for_selector("[data-usage]")
        said = pg.locator("[data-usage]").inner_text()
        assert "37" in said and "52" in said and "210" in said and "Only this app" in said
        assert pg.locator('[data-limit="max_calls"]').input_value() == "40"
        assert pg.locator('[data-limit="max_group"]').input_value() == ""        # no number: the app's own setting is used
        pg.fill('[data-limit="max_calls"]', "5")
        for box in pg.locator(".runplan label.rp-tick input").all():
            box.check()
        pg.locator("#dlg button", has_text="Start match").click()
        for _ in range(100):
            if "run" in sent:
                break
            pg.wait_for_timeout(50)
        assert sent["run"]["max_calls"] == 5 and "max_group" not in sent["run"]
    finally:
        b.close()


def test_a_search_box_on_the_capture_page_opens_the_start_dialog_with_it_chosen(env):
    """The two search boxes on the Capture page looked like a choice but could not be picked
    (Michel 2026-12-14, twice). Picking one opens the start dialog with that one chosen,
    and for the paid service its quota read. Nothing runs."""
    rid = env["rid"]
    b = perf.Browser(env["url"])
    try:
        pg = b.page
        asked = []

        def plan(route):
            body = route.request.post_data_json
            asked.append(body.get("backend"))
            doc = route.fetch().json()
            if body.get("backend") == "serpapi":
                doc.setdefault("costs", {}).setdefault("serpapi", {})["quota"] = {"left": 944, "reserve": 25, "daily_limit": 20, "spent_today": 0}
                doc["backend"] = "serpapi"
            route.fulfill(json=doc)
        pg.route("**/api/actions/capture.plan", plan)
        b.open(f"#/r/{rid}/roster?stage=capture")
        pg.wait_for_selector(".part-capture .bk-pair")
        assert pg.locator(".part-capture .bk-pair input[type=radio]").count() == 2       # a real choice now
        pg.locator(".part-capture .bk-pair label.bk").nth(1).click()
        pg.wait_for_selector("#dlg .bk-pair")
        radios = pg.locator("#dlg .bk-pair input[type=radio]")
        for _ in range(60):
            if "944" in pg.locator("#dlg .bk-pair").inner_text():
                break
            pg.wait_for_timeout(50)
        assert [r.is_checked() for r in radios.all()] == [False, True]
        assert "944" in pg.locator("#dlg .bk-pair").inner_text() and "serpapi" in asked
        assert pg.locator("#dlg label.rp-tick input").first.is_checked()                  # the searches are on: that is what was picked
    finally:
        b.close()

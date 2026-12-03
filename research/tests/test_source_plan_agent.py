"""A source plan is a fetching plan only: the once-per-site source plan queue, needs-browser sites, the
links a plan would fetch, the source plan agent's gold builder and scorer. No network, no model: a fake site (pages written
for these tests) and a fake agent."""
import json

import pytest

from research.agents.extraction import gold_web as W
from research.agents.source_plan import gold as rgold
from research.agents.source_plan import scorer as rscorer
from research.core import actions, evalkit, store
from research.core.schemas import SchemaError, validate, validate_with
from research.source_plans import engine
from research.stages import capture
from research.tests.conftest import AGENT, HUMAN, pass_gate
from research.tests.test_capture import RID, Site, lead, permission, write_leads

D = "climb.example"


def route_page(name, grade="6a+", length="250 m"):
    return f"""<html><head><title>{name}</title></head><body>
<nav class="menu"><ul><li><a href="/">Home</a></li><li><a href="/routes">All routes</a></li></ul></nav>
<div class="facts"><table><tr><td>Grade</td><td>{grade}</td></tr><tr><td>Length</td><td>{length}</td></tr></table></div>
<article><h1>{name}</h1><p>Seven pitches on good rock, the crux is the third.</p></article>
<footer class="foot"><ul><li><a href="/about">About us</a></li></ul></footer>
</body></html>""".encode()


SHELL = b"""<html><head><title>App</title></head><body><div id="app"></div><p>Loading...</p>
<script>window.start()</script></body></html>"""

PAGES = {
    "/robots.txt": (200, "text/plain", b"User-agent: *\n"),
    "/route/alpha": (200, "text/html", route_page("Via Alpha")),
    "/route/beta": (200, "text/html", route_page("Via Beta", "5c", "180 m")),
    "/route/gamma": (200, "text/html", route_page("Via Gamma", "7a", "320 m")),
}
GOOD = {"start_urls": [f"https://{D}/routes"], "follow": ["/routes$"], "content": [r"/route/[a-z0-9]+$"],
        "max_depth": 1, "max_pages": 5, "notes": "route list then route pages"}
BAD = {**GOOD, "content": ["/topo/"]}
URL = f"https://{D}/route/alpha"


@pytest.fixture
def fake_site(monkeypatch, tmp_path):
    s = Site(PAGES)
    monkeypatch.setattr(capture, "CLIENT", s.client())
    monkeypatch.setattr(capture, "PERMISSION", permission)
    monkeypatch.setattr(capture, "SEARCH_API", None)
    monkeypatch.setenv("RESEARCH_SOURCE_PLANS_DIR", str(tmp_path / "source_plans"))
    from research import fetch
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    pass_gate("source_plan")
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID, "languages": ["en"]})
    return s


class FakeAgent:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def __call__(self, prompt, model, tools):
        self.prompts.append(prompt)
        return json.dumps(self.reply)


def use_agent(monkeypatch, reply) -> FakeAgent:
    a = FakeAgent(reply)
    monkeypatch.setattr(capture, "AGENT_CALL", a)
    return a


def capture_two(paths=("/route/alpha", "/route/beta")):
    write_leads(RID, [lead(i, f"https://{D}{p}") for i, p in enumerate(paths)])
    return actions.dispatch("capture.run", AGENT, research_id=RID)


# -- a source plan never changes how a page is read ------------------------------------------------

def test_page_text_is_the_same_whatever_the_source_plan_says(fake_site, monkeypatch):
    capture_two()
    plain = {m["url"]: store.read_bytes(m["text_key"]) for m in capture.manifests(RID) if m.get("text_key")}
    use_agent(monkeypatch, GOOD)
    actions.dispatch("source_plan.run", AGENT, research_id=RID)
    actions.dispatch("source_plan.approve", HUMAN, domain=D)
    actions.dispatch("capture.reclean", AGENT, research_id=RID, write=True)
    after = {m["url"]: store.read_bytes(m["text_key"]) for m in capture.manifests(RID) if m.get("text_key")}
    assert after == plain and b"Grade" in plain[URL] and b"6a+" in plain[URL]
    with pytest.raises(SchemaError):     # reading instructions are not part of a source plan any more
        engine.save({**engine.load(D), "drop": [{"selector": "nav", "why": "menu"}]})


def test_preview_lists_the_links_the_plan_would_fetch(fake_site, monkeypatch):
    capture_two()
    use_agent(monkeypatch, GOOD)
    r = actions.dispatch("source_plan.run", AGENT, research_id=RID)
    assert r["sites"][0]["result"] == "proposed"
    row = actions.dispatch("web.source_plans", AGENT, research_id=RID)["source_plans"][0]
    assert row["waiting"] and not row["site_needs_browser"]
    assert set(row["links"]["content"]) == {f"https://{D}/route/alpha", f"https://{D}/route/beta"}
    assert row["links"]["follow"] == [f"https://{D}/routes"] and row["links"]["ignored"] >= 2   # home, about


def test_planned_links_are_same_site_only():
    raw = b'<a href="/route/x1">x</a><a href="https://other.example/route/y">y</a><a href="/login">in</a>'
    got = engine.planned_links({"domain": D, **GOOD}, [(raw, f"https://{D}/routes")])
    assert got["content"] == [f"https://{D}/route/x1"] and got["follow"] == [f"https://{D}/routes"] and got["ignored"] == 1


# -- 1. every non-database site, once ------------------------------------------------------------

def test_site_is_queued_once_per_research_and_analysed_once(fake_site, monkeypatch):
    r = capture_two()
    assert r["source_plans_queued"] == [D]
    r = capture_two(("/route/gamma",))
    assert r["source_plans_queued"] == []                                   # idempotent per domain
    q = capture.source_plan_queue(RID)["domains"]
    assert list(q) == [D] and q[D]["state"] == "pending"
    inbox = actions.dispatch("inbox.list", AGENT, research_id=RID)["waiting_for_human"]
    assert next(i for i in inbox if i["kind"] == "source_plans_queued")["items"] == [D]
    agent = use_agent(monkeypatch, GOOD)
    actions.dispatch("source_plan.run", AGENT, research_id=RID)
    actions.dispatch("source_plan.run", AGENT, research_id=RID)
    assert len(agent.prompts) == 1                                     # once
    assert "Seven pitches" not in agent.prompts[0] and "Via Alpha" in agent.prompts[0]   # outlines only
    assert capture.source_plan_queue(RID)["domains"][D]["state"] == "done"
    assert capture.queue_source_plans(RID, "capture-9", AGENT) == []
    rows = actions.dispatch("web.source_plans", AGENT, research_id=RID)["source_plans"]
    assert rows[0]["waiting"] and "reading" not in rows[0]


def test_database_sites_are_never_queued(fake_site, monkeypatch):
    assert {"ukclimbing.com", "thecrag.com", "camptocamp.org"} <= capture.scraper_domains()
    monkeypatch.setattr(capture, "scraper_domains", lambda rid=None: {D})
    assert capture_two()["source_plans_queued"] == []
    monkeypatch.undo()


def test_closed_gate_leaves_the_site_queued(fake_site, monkeypatch):
    capture_two()
    for k in store.list_keys("_evals/source_plan"):
        store.write_bytes(k, b"# Eval\n\n- status: **fail**\n")
    agent = use_agent(monkeypatch, GOOD)
    r = actions.dispatch("source_plan.run", AGENT, research_id=RID)
    assert r["stopped"] and "has not passed" in r["stopped"] and r["pending"] == [D] and not agent.prompts
    r = actions.dispatch("source_plan.run", AGENT, research_id=RID, ungated=True)
    assert r["sites"][0]["gate"] == "ungated" and len(agent.prompts) == 1


def test_needs_browser_site_gets_a_source_plan_saying_so(fake_site, monkeypatch):
    fake_site.pages.update({f"/app/{n}": (200, "text/html", SHELL) for n in ("a", "b", "c")})
    write_leads(RID, [lead(i, f"https://{D}/app/{n}") for i, n in enumerate("abc")])
    actions.dispatch("capture.run", AGENT, research_id=RID)
    agent = use_agent(monkeypatch, GOOD)
    r = actions.dispatch("source_plan.run", AGENT, research_id=RID)
    assert not agent.prompts and r["sites"][0]["result"] == "needs_browser"
    rec = engine.load(D)
    assert rec["needs_browser"] and rec["written_by"] == "code" and "drawn by script" in rec["needs_browser_reason"]
    rows = actions.dispatch("web.source_plans", AGENT, research_id=RID)["source_plans"]
    assert rows[0]["site_needs_browser"] and not rows[0]["waiting"]
    kinds = [i["kind"] for i in actions.dispatch("inbox.list", AGENT, research_id=RID)["waiting_for_human"]]
    assert "source_plans_to_approve" not in kinds and "needs_browser" in kinds


def test_site_browser_tag_is_half_the_pages():
    assert engine.site_needs_browser([True, True, False, False])
    assert not engine.site_needs_browser([True, False, False])
    assert not engine.site_needs_browser([])


# -- 3. the eval: saved site copies, navigation styles, replaying the plan ---------------------------

def index_page(links):
    return ("<html><head><title>Routes</title></head><body><h1>All areas</h1><form><input type='search' name='q'></form>"
            + "".join(f'<a href="{u}">{u}</a>' for u in links) + "</body></html>").encode()


ABOUT = b"<html><head><title>About</title></head><body><h1>About us</h1><p>We are a small team. Write to us.</p></body></html>"


def _save_site(pages: dict, start="/"):
    """pages: {path: (raw, depth)} -> a snapshot and its cached pages, as gold.fetch leaves them."""
    snap = {"domain": D, "start": f"https://{D}{start}", "pages": []}
    for path, (raw, depth) in pages.items():
        url = f"https://{D}{path}"
        store.write_bytes(f"{rgold.OUT}/site-cache/{W.url_key(url)}.html", raw)
        snap["pages"].append({"url": url, "depth": depth,
                              "links": [u for u in engine.links(raw, url) if engine.same_site(u, D)]})
    store.write_json(rgold.snap_key(D), snap)
    return snap


def deep_site():
    grades = ("5a", "5b", "5c", "6a", "6b", "6c")
    routes = {f"/route/r{i}": (route_page(f"Via R{i}", f"{g}+", f"{200 + 10 * i} m").replace(
        b"</article>", f"<p>Pitch 1 of route {i}: {g}. Pitch 2 of route {i}: {g}+. Abseil from the top of crag {i}.</p></article>".encode()), 2)
              for i, g in enumerate(grades)}
    return {"/": (index_page(["/area/north", "/about"]), 0), "/about": (ABOUT, 1),
            "/area/north": (index_page(list(routes)), 1), **routes}


PLAN = {"start_urls": [f"https://{D}/"], "follow": [r"/area/"], "content": [r"/route/r\d+$"], "max_depth": 2,
        "max_pages": 50, "notes": "areas then routes"}


def test_gold_item_is_one_site_with_code_labels_and_a_style():
    _save_site(deep_site())
    got = rgold.build()
    it = got["items"][0]
    assert [x["id"] for x in got["items"]] == [f"plan-{D}"] and it["source"] == "deep" and it["domain"] == D
    labels = {urlpath(p["url"]): p["label"] for p in it["expected"]["pages"]}
    assert labels["/about"] == "other" and labels["/route/r0"] == "climbing"
    pages = _pages([("/", 0, "climbing", []), ("/area", 1, "climbing", [f"https://{D}/r{i}" for i in range(4)]),
                    ("/r0?m=1", 1, "climbing", []), ("/tag/x", 1, "climbing", [])]
                   + [(f"/r{i}", 2, "climbing", []) for i in range(4)])
    rgold.mark_indexes(pages)
    assert [p["label"] for p in pages] == ["index", "climbing", "index", "index"] + ["climbing"] * 4
    assert it["expected"]["has_search"] and "has_search" in it["tags"]
    assert sum(p["sample"] for p in it["expected"]["pages"]) == 1 + rgold.MAX_SAMPLES
    assert "Seven pitches" not in json.dumps(it["input"])                      # outlines only
    assert got["split"][rgold.split_of(D)] == [it["id"]]                       # a site is wholly on one side


def urlpath(u):
    return "/" + u.split("/", 3)[3]


def _pages(spec):
    return [{"url": f"https://{D}{p}", "depth": d, "label": lab, "links": links} for p, d, lab, links in spec]


def test_navigation_styles_are_worked_out_in_code():
    two = [(f"/r{i}", 1, "climbing", []) for i in range(3)]
    assert rgold.style_of(_pages([("/", 0, "climbing", [])]), [False]) == "single"
    assert rgold.style_of(_pages([("/", 0, "other", [])] + two), [False] * 4) == "list"
    assert rgold.style_of(_pages([("/", 0, "other", [f"https://{D}/page/2"])] + two), [False] * 4) == "paged"
    assert rgold.style_of(_pages([("/", 0, "other", [])] + [(f"/a/r{i}", 2, "climbing", []) for i in range(3)]),
                          [False] * 4) == "deep"
    assert rgold.style_of(_pages([("/", 0, "other", [])] + two), [True, True, False, False]) == "needs_browser"


def test_candidates_never_include_database_or_held_out_sites():
    doms = {c["domain"] for c in rgold.candidates()}
    assert not doms & {"ukclimbing.com", "thecrag.com", "camptocamp.org", "multi-pitch.com"}
    assert all("/feeds/" not in c["start"] and "alt=json" not in c["start"] for c in rgold.candidates())


def test_a_refused_site_is_skipped_with_the_reason():
    store.write_json(rgold.snap_key(D), {"domain": D, "start": f"https://{D}/", "pages": [], "refused": "robots"})
    got = rgold.build()
    assert got["items"] == [] and got["skipped"] == [{"domain": D, "why": "refused: robots"}]


def _gold_item():
    _save_site(deep_site())
    return rgold.build()["items"][0]


def test_scorer_replays_the_plan_on_the_saved_copy():
    it = _gold_item()
    good = rscorer.score(it["expected"], PLAN)
    assert good["reached"] == 1.0 and good["pages_found"] == 1.0 and good["needs_browser_right"] == 1.0
    assert good["junk_fetched"] == 0.0
    shallow = rscorer.score(it["expected"], {**PLAN, "follow": []})         # right patterns, cannot get there
    assert shallow["pages_found"] == 1.0 and shallow["reached"] == 0.0
    assert rscorer.explain(it["expected"], {**PLAN, "follow": []})[0]["why"] == "content pattern matches but the crawl never gets there"
    wrong = rscorer.score(it["expected"], {**PLAN, "content": ["/topo/"]})
    assert wrong["reached"] == 0.0 and wrong["pages_found"] == 0.0
    assert rscorer.score(it["expected"], {**PLAN, "follow": [r"/area/", r"/route/"], "content": ["/topo/"]})["reached"] == 1.0
    broad = rscorer.score(it["expected"], {**PLAN, "follow": [".*"], "content": [".*"]})
    assert broad["reached"] == 1.0 and broad["junk_fetched"] > 0
    assert rscorer.score(it["expected"], {**PLAN, "max_pages": 2})["reached"] == 0.0     # the page limit counts
    assert rscorer.score(it["expected"], {**PLAN, "content": ["("]})["reached"] == 0.0   # does not compile
    assert rscorer.score(it["expected"], {**PLAN, "needs_browser": True})["needs_browser_right"] == 0.0
    shell = {**it["expected"], "needs_browser": True}
    assert rscorer.score(shell, {**PLAN, "needs_browser": True})["reached"] == 1.0
    assert rscorer.score(shell, PLAN)["reached"] == 0.0


def _write_gold(items, side="dev"):
    store.write_bytes("_gold/source_plan/items.jsonl", "".join(json.dumps(i) + "\n" for i in items).encode())
    store.write_json("_gold/source_plan/split.json", {"dev": [i["id"] for i in items] if side == "dev" else [],
                                                 "test": [i["id"] for i in items] if side == "test" else []})


def test_eval_runs_through_the_harness_and_fails_on_missed_pages():
    _write_gold([_gold_item()])
    r = rscorer.evaluate("dev", call=lambda p, m, t: json.dumps({**PLAN, "content": ["/topo/"]}))
    assert r["metrics"]["reached"] < 1 and not r["passed"]
    rows = store.read_jsonl(r["items_file"])
    assert rows[0]["source"] == "deep" and rows[0]["domain"] == D


def test_eval_stops_cleanly_at_the_usage_limit(monkeypatch):
    from research.loops import cleanmodes
    _write_gold([_gold_item()])

    def limited(self, prompt, model, tools):
        raise cleanmodes.UsageLimit("usage limit: try later")
    monkeypatch.setattr(cleanmodes.Caller, "__call__", limited)
    r = rscorer.evaluate("dev")
    assert r["status"] == "stopped" and not r["passed"]
    assert store.list_keys("_evals/source_plan") == []                  # no partial verdict
    assert store.read_json("_gold/source_plan/progress-dev.json")["done"] == 0


def test_eval_caches_agent_replies_by_input(monkeypatch):
    from research.loops import cleanmodes
    _write_gold([_gold_item()])
    calls = []

    def fake_claude(self, prompt, model, tools):
        k = self.key(prompt, model)
        if store.exists(k):
            return store.read_json(k)["result"]
        if self.dry_run:
            raise cleanmodes.UsageLimit("dry run")
        calls.append(1)
        store.write_json(k, {"result": json.dumps(PLAN)})
        return json.dumps(PLAN)
    monkeypatch.setattr(cleanmodes.Caller, "__call__", fake_claude)
    r = rscorer.evaluate("dev")
    assert r["metrics"]["reached"] == 1.0 and len(calls) == 1
    rscorer.evaluate("dev")
    assert len(calls) == 1                                          # second run: all from the cache
    assert evalkit.load_gold("source_plan")[0]["id"] == f"plan-{D}"


def test_usage_limit_leaves_the_site_queued(fake_site, monkeypatch):
    from research.core import agents
    capture_two()

    def limited(prompt, model, tools):
        raise agents.AgentError("claude exited 1: ")    # what claude_call raises at the usage limit
    monkeypatch.setattr(capture, "AGENT_CALL", limited)
    r = actions.dispatch("source_plan.run", AGENT, research_id=RID)
    assert r["stopped"].startswith("source plan agent unavailable") and r["pending"] == [D] and r["sites"] == []
    assert capture.source_plan_queue(RID)["domains"][D]["state"] == "pending"
    assert capture.transient(agents.AgentError("claude error: You've hit your 5-hour limit"))
    assert not capture.transient(agents.AgentError("source_plan: invalid output after retry: Schema errors"))

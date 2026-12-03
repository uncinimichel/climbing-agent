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


# -- 3. the eval: gold builder and scorer ---------------------------------------------------------

def _cache(site, url, raw):
    k = W.url_key(url)
    store.write_bytes(f"{W.OUT}/{site}-cache/{k}.html", raw)
    store.write_json(f"{W.OUT}/{site}-cache/{k}.json", {"url": url, "ok": True, "content_type": "text/html"})
    return f"{W.OUT}/{site}-cache/{k}.html"


def _draft(i, url, name, grade):
    return {"id": f"prose-{i}", "status": "draft", "source": f"prose-{D}", "url": url, "language": "en",
            "routes": [{"fields": {"name": {"value": name, "quote": name}, "grade": {"value": grade, "quote": grade}},
                        "pitch_grades": []}]}


def test_gold_builder_holds_other_pages_and_never_uses_test_items():
    urls = [f"https://{D}/route/{n}" for n in ("a", "b", "c", "d", "e")]
    for u, g in zip(urls, ("6a+", "5c", "7a", "6b", "4c")):
        _cache("prose", u, route_page(u.rsplit("/", 1)[1], g))
    store.write_bytes(f"{W.OUT}/prose-drafts.jsonl", "".join(
        json.dumps(_draft(i, u, u.rsplit("/", 1)[1], g)) + "\n" for i, (u, g) in enumerate(zip(urls[:2], ("6a+", "5c")))).encode())
    test_url = "https://www.ukclimbing.com/logbook/c/r1"     # an extraction TEST item: never used
    _cache("ukc", test_url, route_page("Secret"))
    store.write_bytes(f"{W.OUT}/ukc-items.jsonl", (json.dumps({"id": "u1", "input": {"url": test_url},
                                                                  "expected": {"routes": []}}) + "\n").encode())
    store.write_json(f"{W.OUT}/ukc-split.json", {"dev": [], "test": ["u1"]})
    got = rgold.build()
    assert [it["id"] for it in got["items"]] == [f"source_plan-{D}-1", f"source_plan-{D}-2"]
    for it in got["items"]:
        held = {h["url"] for h in it["expected"]["held"]}
        samples = {s["url"] for s in it["expected"]["samples"]}
        assert len(held) == 1 and not held & samples and 3 <= len(samples) <= 5
        assert it["source"] == f"prose-{D}" and it["domain"] == D and it["kind"] == "unknown"
        assert "ukclimbing" not in json.dumps(it)
    side = rgold.split_of(D)
    assert got["split"][side] == [it["id"] for it in got["items"]]   # a site is wholly on one side
    assert "Seven pitches" not in json.dumps([it["input"] for it in got["items"]])   # outlines only


def _gold_item(raw_url="https://climb.example/route/alpha"):
    k = _cache("prose", raw_url, route_page("Via Alpha"))
    s = [_cache("prose", f"https://{D}/route/s{i}", route_page(f"S{i}")) for i in range(3)]
    return {"id": "source_plan-x-1", "source": f"prose-{D}", "kind": "blog", "domain": D,
            "input": {"domain": D, "landing": capture.outline(route_page("S0"), f"https://{D}/route/s0", D), "samples": []},
            "expected": {"held": [{"id": "p", "url": raw_url, "cache": k, "group": "prose",
                                   "probes": [["grade", "quote", "6a+"], ["name", "quote", "Via Alpha"],
                                              ["length", "metres", 250]]}],
                         "samples": [{"url": f"https://{D}/route/s{i}", "cache": c, "needs_browser": False}
                                     for i, c in enumerate(s)],
                         "needs_browser": False, "needs_browser_reason": None}}


def test_scorer_asks_whether_the_plan_fetches_the_known_route_pages():
    it = _gold_item()
    assert rscorer.score(it["expected"], GOOD) == {"pages_found": 1.0, "needs_browser_right": 1.0, "junk_kept": 0.0}
    bad = rscorer.score(it["expected"], BAD)
    assert bad["pages_found"] == 0.0 and rscorer.explain(it["expected"], BAD)[0]["url"].endswith("/route/alpha")
    broad = rscorer.score(it["expected"], {**GOOD, "content": [".*"]})
    assert broad["pages_found"] == 1.0 and broad["junk_kept"] == 1.0
    assert rscorer.score(it["expected"], {**GOOD, "content": ["("]})["pages_found"] == 0.0     # does not compile
    assert rscorer.score(it["expected"], {**GOOD, "needs_browser": True})["needs_browser_right"] == 0.0
    shell = {**it["expected"], "needs_browser": True}
    assert rscorer.score(shell, {**BAD, "needs_browser": True})["pages_found"] == 1.0


def _write_gold(items, side="dev"):
    store.write_bytes("_gold/source_plan/items.jsonl", "".join(json.dumps(i) + "\n" for i in items).encode())
    store.write_json("_gold/source_plan/split.json", {"dev": [i["id"] for i in items] if side == "dev" else [],
                                                 "test": [i["id"] for i in items] if side == "test" else []})


def test_eval_runs_through_the_harness_and_fails_on_missed_pages():
    _write_gold([_gold_item()])
    r = rscorer.evaluate("dev", call=lambda p, m, t: json.dumps(BAD))
    assert r["metrics"]["pages_found"] < 1 and not r["passed"]
    rows = store.read_jsonl(r["items_file"])
    assert rows[0]["source"] == f"prose-{D}" and rows[0]["kind"] == "blog" and rows[0]["domain"] == D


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
        store.write_json(k, {"result": json.dumps(GOOD)})
        return json.dumps(GOOD)
    monkeypatch.setattr(cleanmodes.Caller, "__call__", fake_claude)
    r = rscorer.evaluate("dev")
    assert r["metrics"]["pages_found"] == 1.0 and len(calls) == 1
    rscorer.evaluate("dev")
    assert len(calls) == 1                                          # second run: all from the cache
    assert evalkit.load_gold("source_plan")[0]["id"] == "source_plan-x-1"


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

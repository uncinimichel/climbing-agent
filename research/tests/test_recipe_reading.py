"""Recipe reading, the safety rule, the once-per-site recipe queue, needs-browser sites, the
recipe agent's gold builder and scorer. No network, no model: a fake site (pages written
for these tests) and a fake agent."""
import json

import pytest

from research.agents.extraction import gold_web as W
from research.agents.recipe import gold as rgold
from research.agents.recipe import scorer as rscorer
from research.core import actions, evalkit, store
from research.core.schemas import SchemaError, validate, validate_with
from research.recipes import engine, reading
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
BAD = {"start_urls": [f"https://{D}/route/alpha"], "follow": [], "content": ["/route/"], "max_depth": 0,
       "max_pages": 5, "main_selector": "article", "notes": "the article holds the route"}
GOOD = {**BAD, "main_selector": None, "drop": [{"selector": "nav.menu", "why": "site menu"},
                                               {"selector": "footer.foot", "why": "site footer"}],
        "headings": [{"selector": "div.facts", "heading": "Route facts"}]}
URL = f"https://{D}/route/alpha"


@pytest.fixture
def fake_site(monkeypatch, tmp_path):
    s = Site(PAGES)
    monkeypatch.setattr(capture, "CLIENT", s.client())
    monkeypatch.setattr(capture, "PERMISSION", permission)
    monkeypatch.setattr(capture, "SEARCH_API", None)
    monkeypatch.setenv("RESEARCH_RECIPES_DIR", str(tmp_path / "recipes"))
    from research import fetch
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    pass_gate("recipe")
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


# -- 2. the safety rule, mechanically ---------------------------------------------------------

def test_selector_that_drops_the_grade_box_is_not_applied():
    raw = route_page("Via Alpha")
    c = reading.check({"kind": "site", **BAD}, [{"url": URL, "raw": raw}])
    assert not c["applied"] and c["state"] == "not_applied"
    lost = [x["text"] for x in c["pages"][0]["lost"]]
    assert any("6a+" in t for t in lost) and "250 m" in lost
    assert c["reason"].startswith("recipe not applied: would lose")
    # with extraction results the quotes decide, and a lost quote is never excused
    c = reading.check({"kind": "site", **BAD}, [{"url": URL, "raw": raw, "quotes": ["6a+", "Via Alpha"]}])
    assert not c["applied"] and c["pages"][0]["basis"] == "quotes"
    assert [x["text"] for x in c["pages"][0]["lost"]] == ["6a+"]
    dropping_facts = {"kind": "site", **GOOD, "drop": [{"selector": "div.facts", "why": "looks like a widget"}]}
    assert reading.check(dropping_facts, [{"url": URL, "raw": raw}])["applied"]      # structure: justified
    assert not reading.check(dropping_facts, [{"url": URL, "raw": raw, "quotes": ["6a+"]}])["applied"]  # quote: no


def test_good_recipe_only_removes_justified_clutter_and_adds_structure():
    raw = route_page("Via Alpha")
    text = reading.recipe_text(raw, URL, {"kind": "site", **GOOD})
    minimal = capture.clean_html(raw, URL, mode="minimal")
    assert "About us" in minimal and "About us" not in text and "All routes" not in text
    assert "## Route facts" in text and "6a+" in text and "250 m" in text and len(text) < len(minimal)
    c = reading.check({"kind": "site", **GOOD}, [{"url": URL, "raw": raw}])
    assert c["applied"] and c["justified"] >= 2 and all(j["why"] for j in c["pages"][0]["justified"])
    # the same drop without a reason is not justified: not applied
    no_why = {"kind": "site", **GOOD, "drop": [{"selector": "nav.menu", "why": ""}]}
    assert not reading.check(no_why, [{"url": URL, "raw": raw}])["applied"]
    # nothing to check on: never applied
    assert not reading.check({"kind": "site", **GOOD}, [])["applied"]


def test_lossy_recipe_falls_back_to_minimal_after_approval(fake_site, monkeypatch):
    capture_two()
    agent = use_agent(monkeypatch, BAD)
    r = actions.dispatch("recipe.run", AGENT, research_id=RID)
    assert len(agent.prompts) == 1 and r["sites"][0]["result"] == "not_applied"
    rec = engine.load(D)
    assert rec["check"]["applied"] is False and "would lose" in rec["check"]["reason"]
    assert reading.summary(rec)["words"] == "not applied: would lose content"
    # approval stays a human action, unchanged; approving does not make a lossy recipe read pages
    with pytest.raises(actions.PermissionDenied):
        actions.dispatch("recipe.approve", AGENT, domain=D)
    actions.dispatch("recipe.approve", HUMAN, domain=D, research_id=RID)
    assert reading.for_url(f"https://{D}/route/gamma") is None
    write_leads(RID, [lead(9, f"https://{D}/route/gamma")])
    actions.dispatch("capture.run", AGENT, research_id=RID)
    m = next(x for x in capture.manifests(RID) if x["url"].endswith("/gamma"))
    assert "text_recipe" not in m
    text = store.read_bytes(m["text_key"]).decode()
    assert "7a" in text and "320 m" in text and "About us" in text      # the plain minimal page
    inbox = actions.dispatch("inbox.list", AGENT, research_id=RID)["waiting_for_human"]
    lossy = next(i for i in inbox if i["kind"] == "recipes_not_applied")
    assert lossy["items"] == [D] and "would lose" in lossy["reasons"][D] and lossy["blocks"] is False


def test_applied_recipe_reads_pages_after_approval_only(fake_site, monkeypatch):
    capture_two()
    use_agent(monkeypatch, GOOD)
    r = actions.dispatch("recipe.run", AGENT, research_id=RID)
    assert r["sites"][0]["result"] == "applied"
    assert reading.for_url(f"https://{D}/route/gamma") is None          # not approved yet
    actions.dispatch("recipe.approve", HUMAN, domain=D, research_id=RID)
    write_leads(RID, [lead(9, f"https://{D}/route/gamma")])
    actions.dispatch("capture.run", AGENT, research_id=RID)
    m = next(x for x in capture.manifests(RID) if x["url"].endswith("/gamma"))
    validate("capture", m)
    assert m["text_recipe"] == D
    text = store.read_bytes(m["text_key"]).decode()
    assert "7a" in text and "## Route facts" in text and "About us" not in text


def test_page_guard_holds_even_with_a_forged_check(fake_site):
    """An approved recipe whose stored verdict says applied (written by anyone) is still
    refused on a page it would cut: that page keeps the plain text and says why."""
    engine.save({"domain": D, "kind": "site", "status": "approved", **BAD,
                 "check": {"state": "applied", "applied": True}})
    write_leads(RID, [lead(1, URL)])
    actions.dispatch("capture.run", AGENT, research_id=RID)
    m = next(x for x in capture.manifests(RID) if x["url"] == URL)
    assert "text_recipe" not in m and m["text_recipe_note"].startswith("recipe not applied to this page")
    assert "6a+" in store.read_bytes(m["text_key"]).decode()


def test_check_uses_extraction_quotes_once_they_exist(fake_site, monkeypatch):
    capture_two()
    use_agent(monkeypatch, {**GOOD, "drop": GOOD["drop"] + [{"selector": "div.facts", "why": "a widget"}]})
    actions.dispatch("recipe.run", AGENT, research_id=RID)
    assert engine.load(D)["check"]["applied"]           # structural check: the drop has a reason
    m = next(x for x in capture.manifests(RID) if x["url"] == URL)
    monkeypatch.setattr(capture, "page_quotes", lambda rid: {m["raw_key"]: ["6a+"]})
    got = actions.dispatch("recipe.check", AGENT, research_id=RID, domain=D)
    assert got["check"]["state"] == "not_applied" and "6a+" in got["check"]["reason"]


# -- 1. every non-database site, once ------------------------------------------------------------

def test_site_is_queued_once_per_research_and_analysed_once(fake_site, monkeypatch):
    r = capture_two()
    assert r["recipes_queued"] == [D]
    r = capture_two(("/route/gamma",))
    assert r["recipes_queued"] == []                                   # idempotent per domain
    q = capture.recipe_queue(RID)["domains"]
    assert list(q) == [D] and q[D]["state"] == "pending"
    inbox = actions.dispatch("inbox.list", AGENT, research_id=RID)["waiting_for_human"]
    assert next(i for i in inbox if i["kind"] == "recipes_queued")["items"] == [D]
    agent = use_agent(monkeypatch, GOOD)
    actions.dispatch("recipe.run", AGENT, research_id=RID)
    actions.dispatch("recipe.run", AGENT, research_id=RID)
    assert len(agent.prompts) == 1                                     # once
    assert "Seven pitches" not in agent.prompts[0] and "Via Alpha" in agent.prompts[0]   # outlines only
    assert capture.recipe_queue(RID)["domains"][D]["state"] == "done"
    assert capture.queue_recipes(RID, "capture-9", AGENT) == []
    rows = actions.dispatch("web.recipes", AGENT, research_id=RID)["recipes"]
    assert rows[0]["reading"]["words"] == "applied" and rows[0]["waiting"]


def test_database_sites_are_never_queued(fake_site, monkeypatch):
    assert {"ukclimbing.com", "thecrag.com", "camptocamp.org"} <= capture.scraper_domains()
    monkeypatch.setattr(capture, "scraper_domains", lambda rid=None: {D})
    assert capture_two()["recipes_queued"] == []
    monkeypatch.undo()


def test_closed_gate_leaves_the_site_queued(fake_site, monkeypatch):
    capture_two()
    for k in store.list_keys("_evals/recipe"):
        store.write_bytes(k, b"# Eval\n\n- status: **fail**\n")
    agent = use_agent(monkeypatch, GOOD)
    r = actions.dispatch("recipe.run", AGENT, research_id=RID)
    assert r["stopped"] and "has not passed" in r["stopped"] and r["pending"] == [D] and not agent.prompts
    r = actions.dispatch("recipe.run", AGENT, research_id=RID, ungated=True)
    assert r["sites"][0]["gate"] == "ungated" and len(agent.prompts) == 1


def test_needs_browser_site_gets_a_recipe_saying_so(fake_site, monkeypatch):
    fake_site.pages.update({f"/app/{n}": (200, "text/html", SHELL) for n in ("a", "b", "c")})
    write_leads(RID, [lead(i, f"https://{D}/app/{n}") for i, n in enumerate("abc")])
    actions.dispatch("capture.run", AGENT, research_id=RID)
    agent = use_agent(monkeypatch, GOOD)
    r = actions.dispatch("recipe.run", AGENT, research_id=RID)
    assert not agent.prompts and r["sites"][0]["result"] == "needs_browser"
    rec = engine.load(D)
    assert rec["needs_browser"] and rec["written_by"] == "code" and "drawn by script" in rec["needs_browser_reason"]
    assert reading.summary(rec)["words"] == "needs a browser" and not reading.applies(rec)
    rows = actions.dispatch("web.recipes", AGENT, research_id=RID)["recipes"]
    assert rows[0]["reading"]["state"] == "needs_browser" and not rows[0]["waiting"]
    kinds = [i["kind"] for i in actions.dispatch("inbox.list", AGENT, research_id=RID)["waiting_for_human"]]
    assert "recipes_to_approve" not in kinds and "needs_browser" in kinds


def test_site_browser_tag_is_half_the_pages():
    assert reading.site_needs_browser([True, True, False, False])
    assert not reading.site_needs_browser([True, False, False])
    assert not reading.site_needs_browser([])


# -- 6. schemas: optional fields only ----------------------------------------------------------------

def test_recipe_schema_reading_fields_optional():
    base = {"domain": D, "kind": "site", "status": "draft", **{k: BAD[k] for k in
            ("start_urls", "follow", "content", "max_depth", "max_pages")}}
    validate_with(engine.SCHEMA, base)
    validate_with(engine.SCHEMA, {**base, "drop": GOOD["drop"], "headings": GOOD["headings"], "needs_browser": False,
                                  "check": {"state": "applied", "applied": True, "reason": None, "pages": []},
                                  "written_by": "agent", "agent_needs_browser": None})
    for bad in ({"drop": [{"selector": "nav"}]}, {"check": {"state": "maybe", "applied": True}},
                {"headings": [{"selector": "div", "heading": ""}]}):
        with pytest.raises(SchemaError):
            validate_with(engine.SCHEMA, {**base, **bad})


def test_capture_schema_recipe_text_fields_optional():
    m = {"capture_id": "a" * 16, "source": "climb-example", "url": URL, "status": "ok", "fetched_at": "t",
         "raw_key": "x.html"}
    validate("capture", m)
    validate("capture", {**m, "text_recipe": D, "text_recipe_note": None})
    with pytest.raises(SchemaError):
        validate("capture", {**m, "text_recipe_note": "x" * 700})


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
    assert [it["id"] for it in got["items"]] == [f"recipe-{D}-1", f"recipe-{D}-2"]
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
    return {"id": "recipe-x-1", "source": f"prose-{D}", "kind": "blog", "domain": D,
            "input": {"domain": D, "landing": capture.outline(route_page("S0"), f"https://{D}/route/s0", D), "samples": []},
            "expected": {"held": [{"id": "p", "url": raw_url, "cache": k, "group": "prose",
                                   "probes": [["grade", "quote", "6a+"], ["name", "quote", "Via Alpha"],
                                              ["length", "metres", 250]]}],
                         "samples": [{"url": f"https://{D}/route/s{i}", "cache": c, "needs_browser": False}
                                     for i, c in enumerate(s)],
                         "needs_browser": False, "needs_browser_reason": None}}


def test_scorer_content_kept_is_the_safety_rule_as_a_metric():
    it = _gold_item()
    bad = rscorer.score(it["expected"], BAD)
    assert bad["content_kept"] == pytest.approx(1 / 3) and bad["applied"] == 0.0 and bad["clutter_removed"] > 0.3
    good = rscorer.score(it["expected"], GOOD)
    assert good["content_kept"] == 1.0 and good["applied"] == 1.0 and good["clutter_removed"] > 0 and good["reads"] == 1.0
    plain = rscorer.score(it["expected"], {"main_selector": None})
    assert plain["content_kept"] == 1.0 and plain["clutter_removed"] == 0.0 and plain["reads"] == 0.0
    assert rscorer.score(it["expected"], {**GOOD, "needs_browser": True})["needs_browser_right"] == 0.0
    assert rscorer.explain(it["expected"], BAD)[0]["lost"][0]["needle"] == "6a+"


def _write_gold(items, side="dev"):
    store.write_bytes("_gold/recipe/items.jsonl", "".join(json.dumps(i) + "\n" for i in items).encode())
    store.write_json("_gold/recipe/split.json", {"dev": [i["id"] for i in items] if side == "dev" else [],
                                                 "test": [i["id"] for i in items] if side == "test" else []})


def test_eval_runs_through_the_harness_and_fails_on_lost_content():
    _write_gold([_gold_item()])
    r = rscorer.evaluate("dev", call=lambda p, m, t: json.dumps(BAD))
    assert r["metrics"]["content_kept"] < 1 and not r["passed"]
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
    assert store.list_keys("_evals/recipe") == []                  # no partial verdict
    assert store.read_json("_gold/recipe/progress-dev.json")["done"] == 0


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
    assert r["metrics"]["content_kept"] == 1.0 and len(calls) == 1
    rscorer.evaluate("dev")
    assert len(calls) == 1                                          # second run: all from the cache
    assert evalkit.load_gold("recipe")[0]["id"] == "recipe-x-1"


def test_usage_limit_leaves_the_site_queued(fake_site, monkeypatch):
    from research.core import agents
    capture_two()

    def limited(prompt, model, tools):
        raise agents.AgentError("claude exited 1: ")    # what claude_call raises at the usage limit
    monkeypatch.setattr(capture, "AGENT_CALL", limited)
    r = actions.dispatch("recipe.run", AGENT, research_id=RID)
    assert r["stopped"].startswith("recipe agent unavailable") and r["pending"] == [D] and r["sites"] == []
    assert capture.recipe_queue(RID)["domains"][D]["state"] == "pending"
    assert capture.transient(agents.AgentError("claude error: You've hit your 5-hour limit"))
    assert not capture.transient(agents.AgentError("recipe: invalid output after retry: Schema errors"))

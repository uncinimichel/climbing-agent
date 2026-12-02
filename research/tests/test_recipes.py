"""Recipe engine, recipe agent, approval, broken detection, search queue and budget plan.
No network: the fake site from test_capture, a fake search service, a fake model."""
import json

import pytest

from research.agents.recipe import scorer
from research.core import actions, store
from research.core.actions import PermissionDenied
from research.recipes import engine
from research.stages import capture
from research.tests.conftest import AGENT, HUMAN
from research.tests.test_capture import RID, ctx, lead, site, write_leads  # noqa: F401  (site is a fixture)

RECIPE = {"domain": "climb.example", "kind": "site", "status": "draft",
          "start_urls": ["https://climb.example/crags"], "follow": [r"/crags$"],
          "content": [r"/crag/[a-z]+$"], "max_depth": 1, "max_pages": 20}


def test_engine_on_fake_site(site):
    c = ctx()
    res = engine.run(RECIPE, lambda u, is_content: capture.capture_url(c, u, recipe=RECIPE, content=is_content))
    assert res["complete"]
    assert sorted(m["url"] for m in res["content"]) == ["https://climb.example/crag/alpha",
                                                        "https://climb.example/crag/beta"]
    fetched = site.page_requests()
    assert "https://climb.example/login" not in fetched and not any("elsewhere" in u for u in fetched)
    assert "https://climb.example/img/beta.jpg" in fetched          # content pages bring their pictures
    assert all(m["recipe"] == "climb.example" for m in res["pages"])
    # the index page is stored whole too: a recipe never discards content
    assert len(res["pages"]) == 3


def test_engine_stops_cleanly_at_cap(site):
    c = ctx(max_requests=2)
    res = engine.run(RECIPE, lambda u, is_content: capture.capture_url(c, u, recipe=RECIPE, content=is_content))
    assert not res["complete"] and "cap" in res["stopped"]


def test_broken_recipe_detection(site):
    engine.save({**RECIPE, "status": "approved"})
    kw = dict(research_id=RID, run_id="capture-1")
    assert engine.record_run("climb.example", "https://climb.example/crags", 9, **kw) is None
    assert engine.load("climb.example")["status"] == "approved"
    assert engine.record_run("climb.example", "https://climb.example/crags", 4, **kw) is None   # not under a third
    assert "returned 1 pages" in engine.record_run("climb.example", "https://climb.example/crags", 1, **kw)
    assert engine.load("climb.example")["status"] == "broken"
    engine.save({**RECIPE, "status": "approved"})
    assert "no pages" in engine.record_run("climb.example", "https://climb.example/other", 0, **kw)
    assert engine.approved("climb.example") is None


def test_unapproved_recipe_never_runs_and_approval_is_human_only(site):
    engine.save(RECIPE)  # draft
    write_leads(RID, [lead(1, "https://climb.example/crags")])
    actions.dispatch("capture.run", AGENT, research_id=RID)
    assert site.page_requests() == ["https://climb.example/crags"]   # the single page only
    with pytest.raises(PermissionDenied):
        actions.dispatch("recipe.approve", AGENT, domain="climb.example")
    with pytest.raises(PermissionDenied):   # the in-function check holds even without the table
        capture.approve(AGENT, domain="climb.example")
    r = actions.dispatch("recipe.approve", HUMAN, domain="climb.example", research_id=RID)
    assert r["recipe"]["status"] == "approved" and r["recipe"]["approved_by"] == HUMAN
    write_leads(RID, [lead(1, "https://climb.example/crags", state="captured"),
                      lead(2, "https://climb.example/crags?x=1")])
    actions.dispatch("capture.run", AGENT, research_id=RID)
    assert "https://climb.example/crag/beta" in site.page_requests()


def test_reject_is_human_only_and_a_rejected_recipe_never_runs(site):
    engine.save(RECIPE)  # draft
    with pytest.raises(PermissionDenied):
        actions.dispatch("recipe.reject", AGENT, domain="climb.example")
    with pytest.raises(PermissionDenied):
        capture.reject(AGENT, domain="climb.example")
    r = actions.dispatch("recipe.reject", HUMAN, domain="climb.example", research_id=RID, reason="follows the shop pages")
    assert r["recipe"]["status"] == "rejected" and r["recipe"]["rejected_by"] == HUMAN
    assert r["recipe"]["reject_reason"] == "follows the shop pages"
    assert engine.approved("climb.example") is None
    write_leads(RID, [lead(1, "https://climb.example/crags")])
    actions.dispatch("capture.run", AGENT, research_id=RID)
    assert site.page_requests() == ["https://climb.example/crags"]   # the single page only
    with pytest.raises(LookupError):
        actions.dispatch("recipe.reject", HUMAN, domain="nowhere.example")


def test_propose_writes_draft_and_preview(site):
    sent = []

    def fake_model(prompt, model, tools):
        sent.append(prompt)
        return json.dumps({k: RECIPE[k] for k in ("follow", "content", "max_depth", "max_pages")}
                          | {"start_urls": ["https://climb.example/crags"], "main_selector": "article",
                             "image_selector": None, "notes": "crag list then crag pages"})
    capture.AGENT_CALL = fake_model
    try:
        r = actions.dispatch("recipe.propose", AGENT, research_id=RID, url="https://climb.example/")
    finally:
        capture.AGENT_CALL = None
    assert "The classic line" not in sent[0] and "Alpha Wall" in sent[0]   # outlines, never page text
    assert r["recipe"]["status"] == "draft" and engine.load("climb.example")["status"] == "draft"
    prev = store.read_json(r["preview_key"])
    assert [p["url"] for p in prev["pages"]] == ["https://climb.example/crag/alpha", "https://climb.example/crag/beta"]
    assert "left arete" in prev["pages"][0]["text"] and prev["pages"][0]["images"][0]["status"] == "ok"
    assert engine.approved("climb.example") is None


def test_scorer_and_no_gold():
    exp = {"urls": ["https://s/a/1", "https://s/a/2", "https://s/b", "https://s/login"],
           "content": ["https://s/a/1", "https://s/a/2", "https://s/b"]}
    assert scorer.score(exp, {"content": [r"/a/\d+$"]}) == {"recall": 2 / 3, "precision": 1.0}
    assert scorer.score(exp, {"content": [r"https://s/"]}) == {"recall": 1.0, "precision": 0.75}
    assert scorer.evaluate()["status"] == "no gold yet"


# -- search queue and budget ------------------------------------------------------------

def only_templates(monkeypatch, tmp_path, *keep):
    """Point research.query_variants at a copy of the config with every other template off."""
    from research import query_variants
    cfg = query_variants.load_config()
    cfg["disabled"] = [t["id"] for t in cfg["templates"] if t["id"] not in keep]
    path = tmp_path / "query_templates.json"
    path.write_text(json.dumps(cfg))
    monkeypatch.setattr(query_variants, "CONFIG_FILE", path)

class FakeSearch:
    class SearchBudgetError(Exception):
        pass

    def __init__(self, daily=2, left=100, reserve=5, refuse=False):
        self.daily, self.left, self.reserve, self.spent, self.refuse = daily, left, reserve, 0, refuse
        self.queries, self.templates = [], []

    def quota(self):
        return {"left": self.left, "reserve": self.reserve, "spent_today": self.spent, "daily_limit": self.daily}

    def search(self, query, *, lang="en", num=10, backend="agent", research_id, run, actor, template=None):
        if self.refuse:
            raise self.SearchBudgetError("monthly reserve")
        self.queries.append((query, lang))
        self.templates.append(template)
        self.spent += 1
        self.left -= 1
        n = len(self.queries)
        return [{"title": f"hit {n}", "url": f"https://climb.example/crag/alpha?q={n}", "snippet": "", "site": "climb.example", "date": None},
                {"title": "shared", "url": "https://ask.example/forum", "snippet": "", "site": "ask.example", "date": None}]

    def next_day(self):
        self.spent = 0


def setup_research(crags=2, routes=0, langs=("it", "en")):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID, "languages": list(langs)})
    doc = {"research_id": RID, "crags": [
        {"id": f"crag-{c}", "name": f"Crag {c}", "sources": [], "routes": [
            {"id": f"crag-{c}-r{r}", "name": f"Route {r}", "sources": [], "ticked": False, "search": r % 2 == 0}
            for r in range(routes)]} for c in range(crags)]}
    store.write_json(f"research/{RID}/roster.json", doc)


def test_budget_plan_arithmetic(monkeypatch, tmp_path):
    only_templates(monkeypatch, tmp_path, "route+allwords")
    setup_research(crags=3, routes=3, langs=("it", "de", "en"))   # routes 0 and 2 are flagged
    monkeypatch.setattr(capture, "SEARCH_API", FakeSearch(daily=4, left=100))
    p = actions.dispatch("capture.plan", AGENT, research_id=RID, backend="serpapi")
    assert (p["crag_searches"], p["route_searches"], p["searches"], p["days"]) == (9, 18, 27, 7)
    assert p["message"].startswith("about 27 searches of 100 remaining, 4 per day, so 7 days")
    assert p["templates"] == ["route+allwords/de", "route+allwords/en", "route+allwords/it"]
    monkeypatch.setattr(capture, "SEARCH_API", FakeSearch(daily=4, left=20, reserve=5))
    assert "only 15 can run before the reserve" in actions.dispatch("capture.plan", AGENT, research_id=RID,
                                                                     backend="serpapi")["message"]


def test_route_searches_follow_the_template_config(monkeypatch, tmp_path):
    setup_research(crags=1, routes=1, langs=("it", "de", "en"))
    p = actions.dispatch("capture.plan", AGENT, research_id=RID)
    assert "route+crag/it" in p["templates"] and "route+relazione/it" in p["templates"]
    assert p["route_searches"] == len(p["templates"])
    only_templates(monkeypatch, tmp_path, "route+crag", "altname+crag")
    p = actions.dispatch("capture.plan", AGENT, research_id=RID)
    assert p["templates"] == ["route+crag/it"]     # "Crag 0" has no German name: one query, not three


def test_queue_stops_at_daily_limit_and_resumes(site, monkeypatch):
    setup_research(crags=2)
    api = FakeSearch(daily=2)
    monkeypatch.setattr(capture, "SEARCH_API", api)
    r = actions.dispatch("capture.run", AGENT, research_id=RID)          # not confirmed: no searches
    assert api.queries == [] and r["searches"] == 0
    r = actions.dispatch("capture.run", AGENT, research_id=RID, search=True, backend="serpapi")
    assert r["searches"] == 2 and r["stopped"] == "daily search limit reached" and r["pending"] == 2
    r = actions.dispatch("capture.run", AGENT, research_id=RID, search=True, backend="serpapi")
    assert r["searches"] == 0 and r["stopped"] == "daily search limit reached"
    api.next_day()
    r = actions.dispatch("capture.run", AGENT, research_id=RID, search=True, backend="serpapi")
    assert r["searches"] == 2 and r["stopped"] == "queue empty"
    assert [q for q in api.queries] == [('"Crag 0" arrampicata', "it"), ('"Crag 0" climbing', "en"),
                                        ('"Crag 1" arrampicata', "it"), ('"Crag 1" climbing', "en")]
    leads = store.read_json(f"research/{RID}/leads.json")["leads"]
    assert len(leads) == 5 and all(x["state"] == "found" for x in leads)     # never auto-approved
    assert {x["permission"]["status"] for x in leads} == {"allowed", "ask_first"}
    assert site.requests == []                                               # nothing fetched


def test_search_budget_error_stops(site, monkeypatch):
    setup_research(crags=1)
    monkeypatch.setattr(capture, "SEARCH_API", FakeSearch(refuse=True))
    r = actions.dispatch("capture.run", AGENT, research_id=RID, search=True, backend="serpapi")
    assert r["stopped"].startswith("search refused") and r["pending"] == 2


def test_auto_fetch_allowed_results(site, monkeypatch):
    setup_research(crags=1, langs=("en",))
    monkeypatch.setattr(capture, "SEARCH_API", FakeSearch())
    r = actions.dispatch("capture.run", AGENT, research_id=RID, search=True, auto_fetch_allowed=True)
    assert r["fetched_leads"] == 1
    states = {x["url"]: x["state"] for x in store.read_json(f"research/{RID}/leads.json")["leads"]}
    assert states == {"https://climb.example/crag/alpha?q=1": "captured", "https://ask.example/forum": "found"}
    assert not any("ask.example" in u for u in site.requests)


def test_plan_shows_both_backend_costs(monkeypatch, tmp_path):
    only_templates(monkeypatch, tmp_path, "route+allwords")
    setup_research(crags=3, routes=3, langs=("it", "de", "en"))
    api = FakeSearch(daily=4, left=100)
    api.quota_reads = 0
    real_quota = api.quota

    def quota():
        api.quota_reads += 1
        return real_quota()
    api.quota = quota
    monkeypatch.setattr(capture, "SEARCH_API", api)
    p = actions.dispatch("capture.plan", AGENT, research_id=RID, max_agent_searches=10)
    assert p["backend"] == "agent"                                   # no brief setting: agent
    assert api.quota_reads == 0 and p["quota"] is None               # SerpAPI not touched when not chosen
    assert p["costs"]["serpapi"]["searches"] == 27
    assert p["costs"]["agent"] == {**p["costs"]["agent"], "agent_calls": 27, "search_quota": 0,
                                   "per_run_cap": 10, "runs": 3}
    assert p["message"].startswith("about 27 searches with the agent backend: 27 agent calls and no search quota")
    p = actions.dispatch("capture.plan", AGENT, research_id=RID, backend="serpapi")
    assert p["costs"]["serpapi"]["days"] == 7 and api.quota_reads == 1
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID, "languages": ["it", "de", "en"],
                                                    "search_backend": "serpapi"})
    assert actions.dispatch("capture.plan", AGENT, research_id=RID)["backend"] == "serpapi"


def test_agent_backend_searches_routes_without_quota(site, monkeypatch, tmp_path):
    only_templates(monkeypatch, tmp_path, "route+allwords")
    setup_research(crags=1, routes=1, langs=("it", "de"))   # route 0 is flagged for search
    api = FakeSearch(daily=0, left=0)                        # no paid quota at all
    calls = []
    real = api.search

    def search(query, *, backend="agent", **kw):
        calls.append(backend)
        return real(query, backend=backend, **kw)
    api.search = search
    monkeypatch.setattr(capture, "SEARCH_API", api)
    r = actions.dispatch("capture.run", AGENT, research_id=RID, search=True, max_agent_searches=3)
    assert r["backend"] == "agent" and r["searches"] == 3 and r["stopped"] == "max_agent_searches 3 reached"
    assert set(calls) == {"agent"}
    r = actions.dispatch("capture.run", AGENT, research_id=RID, search=True)
    assert r["stopped"] == "queue empty"
    assert ('"Route 0" Crag 0 relazione via arrampicata', "it") in api.queries
    assert ('"Route 0" Crag 0 Topo Kletterroute Tourenbericht', "de") in api.queries
    assert "route+allwords/it" in api.templates and "route+allwords/de" in api.templates
    leads = store.read_json(f"research/{RID}/leads.json")["leads"]
    assert all(x["state"] == "found" for x in leads)                            # never auto-approved
    assert any(x["route"] == "crag-0-r0" for x in leads)                         # attached to the route
    by_route = [x for x in leads if x["route"] == "crag-0-r0"]
    assert by_route[0]["found_via"]["template"] == "route+allwords/it"           # lineage: which query shape
    assert by_route[0]["found_via"]["backend"] == "agent"
    crag_leads = [x for x in leads if x["route"] is None]
    assert crag_leads and crag_leads[0]["found_via"]["template"] == "crag/it"
    assert site.requests == []


def test_unknown_backend_is_refused():
    setup_research(crags=1)
    with pytest.raises(Exception):
        actions.dispatch("capture.plan", AGENT, research_id=RID, backend="bing")

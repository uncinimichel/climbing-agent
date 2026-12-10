"""The site crawl (code, no agent), search queue and budget plan.
No network: the fake site from test_capture, a fake search service."""
import json

import pytest

from research import climbwords
from research.core import actions, store
from research.source_plans import engine
from research.stages import capture, extract
from research.tests.conftest import AGENT, HUMAN
from research.tests.test_capture import RID, ctx, lead, site, write_leads  # noqa: F401  (site is a fixture)

D = "climb.example"


@pytest.fixture(autouse=True)
def old_route_queue(monkeypatch):
    """These tests are about the per-route queue itself, superseded since 2026-12-10 but kept."""
    monkeypatch.setattr(capture, "ROUTE_QUEUE_SUPERSEDED", None)


def page(title, body, links=()):
    return (200, "text/html", (f"<html><head><title>{title}</title></head><body><h1>{title}</h1><p>{body}</p>"
                               + "".join(f'<a href="{u}">{t}</a>' for u, t in links) + "</body></html>").encode())


ROUTE = "Pitch 1: 5c. Pitch 2: 6a+. Pitch 3: 6b. Abseil the route from the top."
SITE = {
    "/robots.txt": (200, "text/plain", b"User-agent: *\n"),
    "/blog/trip": page("A week in Spain", "We climbed the Espolon Central, 6a.", [
        ("/zona/puig-campana", "Puig Campana"), ("/shop", "Our shop"), ("/contact", "Contact"),
        ("/routes", "All climbing routes"), ("/login", "Log in")]),
    "/zona/puig-campana": page("Puig Campana", "The big wall. " + ROUTE, [
        ("/via/diamante", "Diamante"), ("/via/julia", "Julia"), ("/about", "About")]),
    "/via/diamante": page("Diamante", ROUTE),
    "/via/julia": page("Julia", ROUTE),
    "/routes": page("All climbing routes", "Routes by area.", [("/routes/more", "More climbing routes")]),
    "/routes/more": page("More climbing routes", "Routes by area, page 2.", [("/via/far", "Far away route")]),
    "/via/far": page("Far", ROUTE),
    "/shop": page("Shop", "Buy a mug."),
    "/contact": page("Contact", "Write to us."),
    "/about": page("About", "Who we are."),
    "/sitemap-only": page("Puig Campana north face", ROUTE),
}


def use_site(site, pages=SITE, roster=("Puig Campana",)):
    site.pages = dict(pages)
    store.write_json(f"research/{RID}/roster.json", {"crags": [{"name": n, "routes": []} for n in roster]})
    write_leads(RID, [lead(1, f"https://{D}/blog/trip")])


def fetched(site):
    return sorted(u.replace(f"https://{D}", "") for u in site.page_requests() if "sitemap" not in u)


def test_site_crawl_follows_roster_names_and_climbing_words_only(site):
    use_site(site)
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200)
    got = fetched(site)
    assert {"/blog/trip", "/zona/puig-campana", "/routes", "/routes/more", "/via/diamante", "/via/julia"} <= set(got)
    assert not {"/shop", "/contact", "/login"} & set(got)          # no roster name, no climbing word
    assert "/about" in got                                           # linked from a route page: followed, then left unread
    assert "/via/far" not in got                                     # three link steps away: over site_depth 2
    crawl = capture.site_crawls(RID)["sites"][D]
    assert crawl["state"] == "done" and crawl["pages"] == len(got) and r["site_pages"] == 500
    waiting = {e["url"] for e in extract.waiting(RID, extract.manifest(RID))}
    assert f"https://{D}/about" not in waiting and f"https://{D}/via/julia" in waiting
    assert len(crawl["unread"]) == 1


def test_site_crawl_limits_are_parameters(site):
    use_site(site)
    actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200, site_pages=2, site_depth=1)
    assert fetched(site) == ["/blog/trip", "/zona/puig-campana"]     # best link first, then the page limit
    assert "more links were waiting" in capture.site_crawls(RID)["sites"][D]["note"]


def test_site_pages_one_means_the_lead_page_only(site):
    use_site(site)
    actions.dispatch("capture.run", AGENT, research_id=RID, site_pages=1)
    assert fetched(site) == ["/blog/trip"] and capture.site_crawls(RID)["sites"] == {}


def test_sitemap_addresses_with_a_roster_name_are_seeds(site):
    pages = dict(SITE)
    pages["/sitemap.xml"] = (200, "application/xml", (
        f"<urlset><url><loc>https://{D}/sitemap-only</loc></url><url><loc>https://{D}/puig-campana-north</loc></url>"
        f"<url><loc>https://{D}/shop</loc></url></urlset>").encode())
    pages["/puig-campana-north"] = SITE["/sitemap-only"]
    use_site(site, pages)
    actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200)
    got = fetched(site)
    assert "/puig-campana-north" in got and "/sitemap-only" not in got and "/shop" not in got
    assert capture.site_crawls(RID)["sites"][D]["seeds"] == 1


def test_a_site_is_crawled_once_per_research(site):
    use_site(site)
    actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200)
    n = len(site.requests)
    write_leads(RID, [lead(1, f"https://{D}/blog/trip", state="captured"), lead(2, f"https://{D}/via/far")])
    actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200)
    assert [u for u in site.requests[n:] if not u.endswith("robots.txt")] == [f"https://{D}/via/far"]


def test_crawl_stops_cleanly_at_the_fetch_cap_and_resumes(site):
    use_site(site)
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=3)
    assert "cap" in r["stopped"] and r["pending"] == 1
    assert capture.site_crawls(RID)["sites"].get(D, {}).get("state") in (None, "stopped")
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200)
    assert r["pending"] == 0 and capture.site_crawls(RID)["sites"][D]["state"] == "done"


def test_site_restricted_search_when_the_sitemap_gives_nothing(site, monkeypatch):
    use_site(site)

    class Api:
        queries = []

        def search(self, query, **kw):
            self.queries.append((query, kw.get("template")))
            return [{"url": f"https://{D}/via/far", "title": "far"}, {"url": "https://other.example/x", "title": "x"}]
    stats = {"site_searches": 0}
    seeds = capture._site_search_seeds(ctx(), Api(), "agent", D, ["Puig Campana", "Toix"], stats, limit=1)
    assert seeds == [f"https://{D}/via/far"] and stats["site_searches"] == 1       # the limit holds
    assert Api.queries == [(f'site:{D} "Puig Campana"', "site+crag")]


def test_climbing_signal_and_link_relevance():
    assert climbwords.signal("Pitch 1: 5c. Pitch 2: 6a+. Then 6b. Abseil.") == "route"
    assert climbwords.signal("Our jackets: Alpine III and VS 7c model") == "some"
    assert climbwords.signal("Opening hours and prices") == "none"
    keys = climbwords.name_keys(["Peñón d'Ifach", "Toix"])
    assert keys == ["penon d ifach"]                                  # short names say too little
    assert climbwords.relevance("https://x.example/penon-d-ifach/", "", keys) >= 3
    assert climbwords.relevance("https://x.example/a", "Escalada en el Peñón d’Ifach", keys) >= 3
    assert climbwords.relevance("https://x.example/contacto", "Contacto", keys) == 0


def test_sitemap_index_is_followed_a_little():
    docs = {"https://x.example/sitemap.xml": b"<sitemapindex><sitemap><loc>https://x.example/s1.xml</loc></sitemap></sitemapindex>",
            "https://x.example/s1.xml": b"<urlset><url><loc>https://x.example/a</loc></url></urlset>"}
    assert engine.sitemap_locs(docs.get, "https://x.example/blog/1") == ["https://x.example/a"]
    assert engine.sitemap_locs(lambda u: None, "https://x.example/") == []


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


def test_route_queue_is_superseded_by_the_route_search(monkeypatch, tmp_path):
    only_templates(monkeypatch, tmp_path, "route+allwords")
    setup_research(crags=3, routes=3, langs=("it", "de", "en"))
    monkeypatch.setattr(capture, "SEARCH_API", FakeSearch(daily=4, left=100))
    monkeypatch.setattr(capture, "ROUTE_QUEUE_SUPERSEDED", {"by": "routesearch", "version": 3, "as_of": "2026-12-10"})
    p = actions.dispatch("capture.plan", AGENT, research_id=RID, backend="serpapi")
    assert (p["crag_searches"], p["route_searches"]) == (9, 0)   # per-crag searches stay, per-route ones are the route search's
    assert p["route_searches_superseded"]["by"] == "routesearch"

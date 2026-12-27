"""Capture run, found on the Fair Head end-to-end run (2026-12-17):

1. a search-result lead on a general site (a brand's blog) crawled that whole site;
2. the fetch limit went on three leads' crawls and 42 approved leads were never fetched;
3. the name searches waited behind the fetch queue and never ran once the limit was hit.

No network: the fake web of test_capture (pages by path, the same on every host)."""
from research.core import actions, store
from research.stages import capture
from research.tests import test_capture as tc
from research.tests.conftest import AGENT
from research.tests.test_capture import RID, lead, site, write_leads  # noqa: F401  (site is a fixture)
from research.tests.test_source_plans import SITE, FakeSearch, page

D = "climb.example"


def path_of(u):
    return u.split("://", 1)[1].split("/", 1)[1] if "/" in u.split("://", 1)[1] else ""


# -- 1. a general site's page is not a reason to crawl the whole site -----------------

BRAND = dict(SITE)
BRAND["/blog/trip"] = (200, "text/html", (
    "<html><head><title>A week in Spain</title></head><body><main><h1>A week in Spain</h1>"
    "<p>We climbed the Espolon Central, 6a, on the big wall.</p>"
    '<img src="/img/wall.jpg" alt="the wall" width="800">'
    '<a href="/zona/puig-campana">Puig Campana</a> <a href="/routes">All climbing routes</a> '
    '<a href="/shop">Our shop</a> <a href="/news/other-trip">Climbing in the Alps</a>'
    "</main></body></html>").encode())
BRAND["/img/wall.jpg"] = (200, "image/jpeg", b"\xff\xd8WALL" * 50)
BRAND["/news/other-trip"] = page("Climbing in the Alps", "Pitch 1: 5c. Pitch 2: 6a.")


def brand_site(site, kind, **extra):
    site.pages = dict(BRAND)
    store.write_json(f"research/{RID}/roster.json", {"crags": [{"id": "puig", "name": "Puig Campana", "routes": []}]})
    write_leads(RID, [{**lead(1, f"https://{D}/blog/trip", kind=kind), **extra}])


def test_a_search_result_on_a_general_site_follows_only_links_naming_the_roster(site):
    brand_site(site, "search_result")
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200)
    got = {path_of(u) for u in site.page_requests() if "sitemap" not in u}
    assert "blog/trip" in got and "img/wall.jpg" in got                  # its own page, with its picture
    assert "zona/puig-campana" in got                                    # the link names a roster crag
    assert not {"routes", "news/other-trip", "shop"} & got               # climbing words alone are not enough
    assert not {"via/diamante", "via/julia"} & got                       # nor a route signal on the page
    assert r["fetched_leads"] == 1
    crawl = capture.site_crawls(RID)["sites"][D]
    assert crawl["state"] == "done" and crawl["mode"] == "names"


def test_a_search_result_on_a_guidebook_site_is_crawled_as_before(site):
    brand_site(site, "search_result", source_kind="guidebook")
    actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200)
    got = {path_of(u) for u in site.page_requests()}
    assert {"routes", "via/diamante", "via/julia"} <= got
    assert capture.site_crawls(RID)["sites"][D]["mode"] == "site"


def test_the_domain_kinds_table_marks_a_climbing_site(site):
    brand_site(site, "search_result")
    store.write_json("_sources/domain-kinds.json", {"domains": {D: "database"}})
    actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200)
    assert "routes" in {path_of(u) for u in site.page_requests()}


def test_a_website_lead_keeps_the_full_crawl(site):
    brand_site(site, "website")
    actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=200)
    assert {"routes", "news/other-trip"} <= {path_of(u) for u in site.page_requests()}


# -- 2. every lead's own page first, then the crawls share what is left ------------------

HOSTS = ["a.example", "b.example", "c.example", "d.example"]


def big_site(n=40):
    pages = {"/robots.txt": (200, "text/plain", b"User-agent: *\n"),
             "/lead": page("Puig Campana guide", "Pitch 1: 5c. Pitch 2: 6a.",
                           [(f"/p{i}", f"Puig Campana sector {i}") for i in range(n)])}
    for i in range(n):
        pages[f"/p{i}"] = page(f"Puig Campana sector {i}", "Pitch 1: 5c. Pitch 2: 6a. Abseil.")
    return pages


def many_leads(site, monkeypatch, n_hosts=4):
    for h in HOSTS:
        monkeypatch.setitem(tc.PERMS, h, "allowed")
    site.pages = big_site()
    store.write_json(f"research/{RID}/roster.json", {"crags": [{"id": "puig", "name": "Puig Campana", "routes": []}]})
    write_leads(RID, [lead(i, f"https://{h}/lead") for i, h in enumerate(HOSTS[:n_hosts])])


def test_every_lead_page_is_fetched_before_any_crawl_page(site, monkeypatch):
    many_leads(site, monkeypatch)
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=16)
    reqs = [u for u in site.page_requests() if "sitemap" not in u]
    assert sorted(reqs[:4]) == sorted(f"https://{h}/lead" for h in HOSTS)    # the four lead pages first
    assert r["fetched_leads"] == 4 and "cap" in r["stopped"]
    states = {x["id"]: x["state"] for x in store.read_json(f"research/{RID}/leads.json")["leads"]}
    assert set(states.values()) == {"captured"}


def test_crawl_pages_are_shared_fairly_across_sites(site, monkeypatch):
    many_leads(site, monkeypatch)
    actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=16)
    per = {h: sum(1 for u in site.page_requests() if h in u and "/p" in u) for h in HOSTS}
    sitemaps = sum(1 for u in site.page_requests() if "sitemap" in u)           # one per site, at its crawl's start
    assert sitemaps == 4 and sum(per.values()) == 16 - 4 - sitemaps
    assert max(per.values()) - min(per.values()) <= 1, per


def test_an_unfinished_crawl_resumes_in_the_next_run(site, monkeypatch):
    many_leads(site, monkeypatch, n_hosts=2)
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=10)
    assert r["pending"] == 2 and r["fetched_leads"] == 2
    n = len(site.page_requests())
    r = actions.dispatch("capture.run", AGENT, research_id=RID, max_fetches=500)
    assert r["pending"] == 0 and r["stopped"] == "queue empty"
    again = [u for u in site.page_requests()[n:] if "sitemap" not in u]
    assert not any(u.endswith("/lead") for u in again)                   # lead pages reused, not fetched again
    assert len(again) == 80 - (10 - 2 - 2)                               # the rest of both sites (less the 2 lead pages
    assert len(set(again)) == len(again)                                 # and 2 sitemaps of run one), each page once
    assert all(capture.site_crawls(RID)["sites"][h]["state"] == "done" for h in HOSTS[:2])


# -- 3. name searches run when the fetch limit is spent ----------------------------------

def test_name_searches_run_after_the_fetch_limit_is_spent(site, monkeypatch):
    many_leads(site, monkeypatch, n_hosts=2)
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID, "languages": ["en"]})
    api = FakeSearch(daily=100)
    monkeypatch.setattr(capture, "SEARCH_API", api)
    r = actions.dispatch("capture.run", AGENT, research_id=RID, search=True, max_fetches=4)
    assert r["searches"] == 1 and ('"Puig Campana" climbing', "en") in api.queries
    assert "cap" in r["stopped"]


def test_the_run_says_when_the_name_searches_could_not_run(site, monkeypatch):
    many_leads(site, monkeypatch, n_hosts=1)
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID, "languages": ["en"]})
    monkeypatch.setattr(capture, "SEARCH_API", FakeSearch(daily=0))
    r = actions.dispatch("capture.run", AGENT, research_id=RID, search=True, backend="serpapi", max_fetches=200)
    assert r["searches"] == 0 and r["searches_not_run"] == 1
    assert "1 name search did not run: daily search limit reached" in r["message"]

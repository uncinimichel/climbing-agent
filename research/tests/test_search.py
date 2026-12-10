import json

import pytest

from research import search
from research.core import lineage, store
from research.core.schemas import validate
from research.tests.conftest import AGENT

RID = "italy/veneto/test-place-abcd"
KEY = "test-key-123"


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text(f"OTHER=1\nSERPAPI_KEY={KEY}\n")
    monkeypatch.setattr(search, "ENV_PATH", env)
    monkeypatch.delenv("RESEARCH_SEARCH_DAILY_LIMIT", raising=False)
    calls = {"account": 0, "search": 0, "left": 100, "robots": []}

    def http_get(url):
        if "account.json" in url:
            calls["account"] += 1
            return json.dumps({"plan_searches_left": calls["left"]}).encode()
        calls["search"] += 1
        return json.dumps({"search_metadata": {"note": f"echo {KEY}"},
                           "organic_results": [
                               {"position": 1, "title": "Spigolo Giallo", "link": "https://www.example.it/vie/spigolo",
                                "snippet": "Via classica", "date": "Jul 15, 2026"},
                               {"position": 2, "title": "No link"}]}).encode()
    monkeypatch.setattr(search, "HTTP_GET", http_get)

    def no_agent(*a):
        raise AssertionError("no claude call in tests")
    monkeypatch.setattr(search, "AGENT_CALL", no_agent)
    return calls


def run_search(q="tre cime", **kw):
    kw.setdefault("backend", "serpapi")   # these tests exercise the optional paid service
    return search.search(q, lang=kw.pop("lang", "it"), research_id=RID, run="survey-1", actor=AGENT, **kw)


def test_agent_is_the_default_backend(offline, monkeypatch):
    monkeypatch.setattr(search, "AGENT_CALL", lambda prompt, model, tools: "[]")
    assert search.search("q", research_id=RID, run="survey-1", actor=AGENT) == []
    assert offline["search"] == 0 and offline["account"] == 0           # SerpAPI never touched
    led = store.read_jsonl(search.LEDGER)
    assert led[-1]["backend"] == "agent"


def test_template_is_recorded_with_the_results(offline, monkeypatch):
    monkeypatch.setattr(search, "AGENT_CALL", lambda prompt, model, tools:
                        '[{"title": "t", "url": "https://a.example/p", "snippet": "", "date": null}]')
    search.search('"Via Comici" Grosse Zinne', lang="de", research_id=RID, run="capture-1", actor=AGENT,
                  template="route+crag/de")
    raw = search.capture_of(RID, "agent", '"Via Comici" Grosse Zinne', "de", 10)
    doc = store.read_json(raw.rsplit(".", 1)[0] + ".results.json")
    assert doc["template"] == "route+crag/de"
    assert store.read_jsonl(search.LEDGER)[-1]["template"] == "route+crag/de"


def test_serpapi_result_shape_and_raw_capture(offline):
    rows = run_search()
    assert rows == [{"title": "Spigolo Giallo", "url": "https://www.example.it/vie/spigolo",
                     "snippet": "Via classica", "site": "example.it", "date": "2026-07-15"}]
    caps = [k for k in store.list_keys(f"research/{RID}/capture/search") if k.endswith(".json")
            and not k.endswith((".capture.json", ".results.json", lineage.SIDECAR))]
    assert len(caps) == 1
    raw = store.read_bytes(caps[0])
    assert KEY.encode() not in raw and b"<redacted>" in raw  # verbatim, key scrubbed
    assert lineage.read(caps[0])["stage"] == "capture"
    m = store.read_json(caps[0].replace(".json", ".capture.json"))
    validate("capture", m)
    assert m["source"] == "search" and m["url"].startswith("search:serpapi?") and m["raw_key"] == caps[0]
    assert search.capture_of(RID, "serpapi", "tre cime", "it", 10) == caps[0]
    led = store.read_jsonl(search.LEDGER)
    assert led[-1]["backend"] == "serpapi" and not led[-1]["cached"] and KEY not in json.dumps(led)


def test_same_search_same_day_is_replayed_without_spend(offline):
    a = run_search()
    b = run_search()
    assert a == b and offline["search"] == 1
    assert search.spent_today() == 1


def test_refuses_below_reserve(offline):
    offline["left"] = search.RESERVE  # one more would leave 24
    with pytest.raises(search.SearchBudgetError, match="flight monitor"):
        run_search()
    assert offline["search"] == 0
    offline["left"] = search.RESERVE + 1
    run_search()
    assert offline["search"] == 1


def test_daily_limit(offline, monkeypatch):
    monkeypatch.setenv("RESEARCH_SEARCH_DAILY_LIMIT", "2")
    run_search("a")
    run_search("b")
    with pytest.raises(search.SearchBudgetError, match="daily"):
        run_search("c")
    q = search.quota()
    assert q == {"left": 100, "reserve": 25, "spent_today": 2, "daily_limit": 2}


def test_missing_key_refuses(offline, tmp_path, monkeypatch):
    monkeypatch.setattr(search, "ENV_PATH", tmp_path / "nope.env")
    with pytest.raises(search.SearchBudgetError):
        run_search()


def test_agent_backend_stores_raw_reply(offline, monkeypatch):
    reply = 'Here you go:\n[{"title": "Drei Zinnen Nordwand", "url": "https://bergsteigen.example.de/x", ' \
            '"snippet": "Comici", "date": null}, {"title": "bad", "url": "ftp://x"}]'
    seen = {}

    def call(prompt, model, tools):
        seen["tools"] = tools
        return reply
    monkeypatch.setattr(search, "AGENT_CALL", call)
    rows = run_search("drei zinnen", lang="de", backend="agent")
    assert seen["tools"] == ["WebSearch"]
    assert rows == [{"title": "Drei Zinnen Nordwand", "url": "https://bergsteigen.example.de/x",
                     "snippet": "Comici", "site": "bergsteigen.example.de", "date": None}]
    raw_key = search.capture_of(RID, "agent", "drei zinnen", "de", 10)
    assert raw_key.endswith(".txt") and store.read_bytes(raw_key).decode() == reply


def test_injected_backend():
    def fake(query, lang, num):
        return b"raw", "txt", [{"title": "t", "url": "https://a.example/p", "snippet": "", "date": None}]
    rows = search.search("q", backend=fake, research_id=RID, run="survey-1", actor=AGENT)
    assert rows[0]["site"] == "a.example"


# --- permissions -------------------------------------------------------------

ROBOTS = {
    "open.example": (200, "User-agent: *\nDisallow: /admin\n"),
    "closed.example": (200, "User-agent: *\nDisallow: /\n"),
    "noclaude.example": (200, "User-agent: ClaudeBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"),
    "nogpt.example": (200, "User-agent: GPTBot\nDisallow: /\n"),
    "tdm.example": (200, "# EU text and data mining reservation applies\nUser-agent: *\nAllow: /\n"),
    "none.example": (404, ""),
    "gated.example": (403, ""),
    "down.example": (None, ""),
}


@pytest.fixture
def robots(monkeypatch):
    fetched = []

    def fetch(url):
        host = url.split("/")[2]
        fetched.append(host)
        return ROBOTS[host]
    monkeypatch.setattr(search, "ROBOTS_FETCH", fetch)
    return fetched


@pytest.mark.parametrize("url,status", [
    ("https://www.thecrag.com/en/climbing/italy", "allowed"),
    ("https://api.camptocamp.org/routes/1", "allowed"),
    ("https://www.vertical-life.info/x", "blocked"),
    ("https://vimeo.com/123", "ask_first"),
    ("https://www.facebook.com/groups/x", "blocked"),
    ("https://open.example/route/1", "allowed"),
    ("https://open.example/admin/x", "blocked"),
    ("https://closed.example/x", "blocked"),
    ("https://noclaude.example/x", "blocked"),
    ("https://nogpt.example/x", "ask_first"),
    ("https://tdm.example/x", "ask_first"),
    ("https://none.example/x", "allowed"),
    ("https://gated.example/x", "ask_first"),
    ("https://down.example/x", "ask_first"),
])
def test_site_permission(robots, url, status):
    p = search.site_permission(url)
    assert p["status"] == status and p["basis"]


def test_recorded_entries_skip_robots_and_carry_rights(robots):
    p = search.site_permission("https://www.youtube.com/watch?v=1")
    assert p["social"] and p["status"] == "blocked" and robots == []
    assert search.site_permission("https://www.camptocamp.org/routes/1")["rights"] == "open_licence"


def test_robots_fetched_once_per_host_and_failures_not_cached(robots):
    search.site_permission("https://open.example/a")
    search.site_permission("https://open.example/b")
    search.site_permission("https://down.example/a")
    search.site_permission("https://down.example/b")
    assert robots == ["open.example", "down.example", "down.example"]
    assert store.exists("_cache/robots/open-example.json")


def test_domain_of():
    assert search.domain_of("https://www.ukclimbing.com/forums/x") == "ukclimbing.com"
    assert search.domain_of("https://blog.example.co.uk/x") == "example.co.uk"
    assert search.domain_of("https://muntanyenc.blogspot.com/2020/x") == "muntanyenc.blogspot.com"
    assert search.domain_of("api.camptocamp.org") == "camptocamp.org"


def test_serper_returns_google_results_keeps_the_key_out_and_has_its_own_daily_limit(monkeypatch):
    monkeypatch.setenv("SERPER_API_KEY", "sk-serper-secret")
    seen = {}

    def post(url, body, headers):
        seen.update(url=url, body=body, headers=headers)
        return json.dumps({"organic": [{"title": "Gelbe Kante", "link": "https://a.example/gk", "snippet": "topo", "date": "2 days ago"},
                                       {"title": "no link"}], "echo": "sk-serper-secret"}).encode()
    monkeypatch.setattr(search, "HTTP_POST", post)
    raw, ext, results = search.serper_backend("Gelbe Kante Kleine Zinne", "de", 20)
    assert seen["url"] == search.SERPER_URL and seen["body"] == {"q": "Gelbe Kante Kleine Zinne", "gl": "de", "hl": "de", "num": 10}   # capped: a free account refuses more
    assert seen["headers"] == {"X-API-KEY": "sk-serper-secret"} and b"sk-serper-secret" not in raw and ext == "json"
    assert [r["url"] for r in results] == ["https://a.example/gk"] and results[0]["date"]
    monkeypatch.setattr(search, "SERPER_DAILY_LIMIT", 0)
    with pytest.raises(search.SearchBudgetError):
        search.serper_backend("q", "it", 10)
    monkeypatch.delenv("SERPER_API_KEY")
    monkeypatch.setattr(search, "ENV_PATH", search.ENV_PATH.parent / "no-such-env")
    assert not search.serper_ready()


def test_permission_held_on_all_sites_overrides_robots_but_not_the_table(monkeypatch):
    """Michel, 2026-12-10: the permission he holds covers all sites. A site not in the table
    whose robots file disallows crawlers is then allowed, with the robots result kept in the
    basis; a platform recorded as blocked (it needs a login) stays blocked."""
    monkeypatch.setattr(search, "ROBOTS_FETCH", lambda url: (200, "User-agent: *\nDisallow: /\n"))
    assert search.site_permission("https://unlisted.example/a")["status"] == "blocked"
    monkeypatch.setattr(search, "HELD_ON_ALL", "permission held on all sites (test)")
    p = search.site_permission("https://unlisted.example/a")
    assert p["status"] == "allowed" and p["rights"] == "permission_held" and "robots said" in p["basis"]
    assert search.site_permission("https://www.facebook.com/groups/x")["status"] == "blocked"

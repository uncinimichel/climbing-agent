"""Route search: one index query and three Google queries per route under all its names;
everything stored; only pages judged about the route become leads, tied to that route; more
rounds only when the first pass found many sites; a stored search is never repeated."""
import json

import pytest

from research import search
from research.core import actions, store
from research.stages import brief, routesearch as rs

AGENT = {"kind": "agent", "name": "claude"}
HUMAN = {"kind": "human", "name": "michel"}


@pytest.fixture
def place(monkeypatch):
    monkeypatch.setattr(brief, "GEOCODER", lambda q: {
        "name": "Passo Sella", "display_name": "x", "lat": 46.5, "lon": 11.76, "country": "Italy", "country_code": "it",
        "region": "Trentino", "address_parts": ["Trentino"], "osm": {"type": "way", "id": 1}})
    monkeypatch.setattr(search, "ROBOTS_FETCH", lambda url: (404, ""))
    rid = actions.dispatch("brief.open", HUMAN, place="Passo Sella", radius_km=3)["research_id"]
    route = {"id": "prima-torre/voie-delenda", "name": "Face SSW - Voie Delenda Carthago", "other_names": ["Via Delenda Carthago"],
             "sources": [], "ticked": True, "search": True}
    store.write_json(f"research/{rid}/roster.json", {"research_id": rid, "crags": [
        {"id": "prima-torre", "name": "Prima Torre del Sella", "other_names": ["Erster Sellaturm"], "sources": [], "routes": [route]}]})
    calls = {"index": [], "google": [], "model": []}

    def model(prompt, model_name, tools):
        calls["model"].append(prompt)
        if prompt.startswith("Write web searches"):
            assert "Via Delenda Carthago" in prompt and "Erster Sellaturm" in prompt
            return json.dumps({"index": ["Delenda Carthago, Prima Torre del Sella: relazione", "Delenda Carthago Sellaturm Topo"],
                               "google": [{"query": '"Delenda Carthago" Sella', "lang": "it"}, {"query": '"Delenda Carthago" Sellaturm', "lang": "de"},
                                          {"query": '"Via Delenda Carthago" Torre', "lang": "it"}]})
        if prompt.startswith("Pages found so far"):
            return json.dumps(["Delenda Carthago trip report"])
        rows = [l for l in prompt.splitlines() if l[:1].isdigit() and ". " in l[:5]]
        return json.dumps([{"n": i, "v": "route" if "delenda" in l.lower() else "mentions" if "sella" in l.lower() else "other"}
                           for i, l in enumerate(rows, 1)])

    def index(query, results):
        calls["index"].append((query, results))
        return ([{"url": "https://a.example/delenda", "title": "Delenda Carthago", "snippet": "6b"},
                 {"url": "https://b.example/sella", "title": "Torri del Sella", "snippet": "all routes"},
                 {"url": "https://c.example/hotel", "title": "Hotel", "snippet": ""}], 0.09)

    def google(query, lang, results, ctx):
        calls["google"].append(query)
        return [{"url": "https://a.example/delenda", "title": "Delenda Carthago", "snippet": ""},
                {"url": "https://d.example/dc", "title": "Via Delenda Carthago, relazione", "snippet": ""}]

    monkeypatch.setattr(rs, "CALL", model)
    monkeypatch.setattr(rs, "INDEX", index)
    monkeypatch.setattr(rs, "GOOGLE", google)
    return rid, calls


def test_first_pass_keeps_everything_and_only_route_pages_become_leads(place):
    rid, calls = place
    plan = actions.dispatch("routesearch.plan", AGENT, research_id=rid)
    assert (plan["routes"], plan["to_search"], plan["google_queries"]) == (1, 1, 3)
    out = actions.dispatch("routesearch.run", AGENT, research_id=rid)
    s = out["searched"][0]
    assert (s["pages"], s["about_the_route"], s["sites"], s["rounds"], s["new_leads"]) == (4, 2, 2, 1, 2)
    assert calls["index"] == [("Delenda Carthago, Prima Torre del Sella: relazione", 10), ("Delenda Carthago Sellaturm Topo", 10)] and len(calls["google"]) == 3
    doc = actions.dispatch("routesearch.get", AGENT, research_id=rid, route_id="prima-torre/voie-delenda")
    by = {p["url"]: p for p in doc["pages"]}
    assert by["https://b.example/sella"]["verdict"] == "mentions" and by["https://c.example/hotel"]["verdict"] == "other"
    assert {v["index"] for v in by["https://a.example/delenda"]["found_by"]} == {"exa", "google"}
    leads = [l for l in store.read_json(f"research/{rid}/leads.json")["leads"] if l.get("route") == "prima-torre/voie-delenda"]
    assert {l["url"] for l in leads} == {"https://a.example/delenda", "https://d.example/dc"}   # the page that only mentions it is not a lead
    assert all(l["found_via"]["template"] == "routesearch" for l in leads)


def test_a_stored_search_is_never_repeated_and_a_searched_route_is_skipped(place):
    rid, calls = place
    actions.dispatch("routesearch.run", AGENT, research_id=rid)
    n = (len(calls["index"]), len(calls["google"]))
    again = actions.dispatch("routesearch.run", AGENT, research_id=rid)
    assert again["searched"] == [] and (len(calls["index"]), len(calls["google"])) == n


def test_more_rounds_only_when_the_first_pass_found_many_sites(place, monkeypatch):
    rid, calls = place
    monkeypatch.setattr(rs, "MORE_AT", 2)
    out = actions.dispatch("routesearch.run", AGENT, research_id=rid)
    assert out["searched"][0]["rounds"] == 2 and calls["index"][2] == ("Delenda Carthago trip report", 25)


def test_no_google_service_is_said_not_hidden(place, monkeypatch):
    rid, calls = place
    monkeypatch.setattr(rs, "GOOGLE", lambda *a: None)
    out = actions.dispatch("routesearch.run", AGENT, research_id=rid)
    assert "no Google service" in out["searched"][0]["notes"][0] and out["searched"][0]["about_the_route"] == 1


def test_more_rounds_do_not_run_past_the_cost_limit(place, monkeypatch):
    rid, calls = place
    monkeypatch.setattr(rs, "MORE_AT", 2)
    out = actions.dispatch("routesearch.run", AGENT, research_id=rid, max_cost=0.2)
    s = out["searched"][0]
    assert s["rounds"] == 1 and "cost limit" in s["notes"][0] and len(calls["index"]) == 2


def test_when_the_index_cannot_run_the_route_is_still_searched_on_google_and_searched_again_later(place, monkeypatch):
    rid, calls = place
    good = rs.INDEX

    def broke(query, results):
        raise RuntimeError("exa HTTP 402")
    monkeypatch.setattr(rs, "INDEX", broke)
    s = actions.dispatch("routesearch.run", AGENT, research_id=rid)["searched"][0]
    assert "index queries not run" in s["notes"][0] and s["about_the_route"] == 2 and len(calls["google"]) == 3
    monkeypatch.setattr(rs, "INDEX", good)
    again = actions.dispatch("routesearch.run", AGENT, research_id=rid)["searched"][0]
    assert again["notes"] == [] and len(calls["index"]) == 2 and len(calls["google"]) == 3   # Google not repeated


def test_google_queries_drop_repeats_and_other_languages():
    written = [{"query": '"Njold\'s Saga" Fair Head', "lang": "en"}, {"query": '"Njold\'s Saga"  fair head', "lang": "en"},
               {"query": '"Njold\'s Saga" Fair Head Kletterroute', "lang": "de"}]
    got = rs.google_queries(written, ["en"], "Fairhead", 3)
    assert [g["query"] for g in got] == ['"Njold\'s Saga" Fair Head', '"Njold\'s Saga" Fairhead climbing']
    assert all(g["lang"] == "en" for g in got)


def test_json_reads_a_reply_with_a_comma_before_the_bracket():
    assert rs._json('here: {"google": [{"query": "a", "lang": "it"},], }', "{") == {"google": [{"query": "a", "lang": "it"}]}


def test_a_route_with_no_page_of_its_own_gets_the_pages_that_list_it_as_leads_of_the_place(place, monkeypatch):
    rid, _ = place
    crag_page = {"url": "https://ukc.example/crag", "title": "Prima Torre del Sella - logbook", "snippet": "Delenda Carthago, 6b. Trenker, IV."}
    monkeypatch.setattr(rs, "INDEX", lambda q, n: ([crag_page, {"url": "https://x.example/sella", "title": "Sella pass hotels", "snippet": "sella"}], 0.01))
    monkeypatch.setattr(rs, "GOOGLE", lambda *a: [crag_page])

    def model(prompt, model_name, tools):   # the judge: nothing is about the route, both pages only mention the place
        if prompt.startswith("Write web searches"):
            return json.dumps({"index": ["Delenda Carthago Sella"], "google": [{"query": '"Delenda Carthago" Sella', "lang": "it"}]})
        rows = [l for l in prompt.splitlines() if l[:1].isdigit() and ". " in l[:5]]
        return json.dumps([{"n": i, "v": "mentions"} for i, _ in enumerate(rows, 1)])
    monkeypatch.setattr(rs, "CALL", model)
    out = actions.dispatch("routesearch.run", AGENT, research_id=rid)
    assert out["searched"][0]["about_the_route"] == 0
    assert out["listings"] == {"research_id": rid, "pages": 1, "routes_listed": 1, "new_leads": 1}   # the hotel page does not write the name
    lead = next(l for l in store.read_json(f"research/{rid}/leads.json")["leads"] if l.get("url") == "https://ukc.example/crag")
    assert lead.get("route") is None and lead["found_via"]["template"] == "routesearch-listing"   # a lead of the place, not of the route
    assert "Face SSW - Voie Delenda Carthago" in lead["notes"]
    row = actions.dispatch("routesearch.list", AGENT, research_id=rid)["routes"][0]
    assert [x["url"] for x in row["listed_on"]] == ["https://ukc.example/crag"]


def test_a_running_route_search_says_which_route_it_is_on_and_stops_when_it_ends(place, monkeypatch):
    rid, calls = place
    seen = []
    real = rs.INDEX

    def index(query, results):
        seen.append(actions.dispatch("research.status", AGENT, research_id=rid)["now"].get("routesearch"))
        return real(query, results)
    monkeypatch.setattr(rs, "INDEX", index)
    actions.dispatch("routesearch.run", AGENT, research_id=rid)
    assert seen[0]["step"] == "Searching route 1 of 1: Face SSW - Voie Delenda Carthago"
    assert actions.dispatch("research.status", AGENT, research_id=rid)["now"] == {}

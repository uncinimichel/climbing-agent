"""The inbox: leads, books and names carry what a person needs to judge them; a book is counted once; work on
the agents' test sets is marked as not belonging to this place; the search queue says how much repeats the route search."""
import re

import pytest

from research.core import actions, store
from research.stages import capture, inbox, names, routesearch, survey
from research.tests.conftest import AGENT

RID = "united-kingdom/northern-ireland/fair-head-2c58"
P = f"research/{RID}"
ALLOWED = {"status": "allowed", "basis": "robots", "contact": None}


def lead(i, kind="search_result", url=None, state="found", route=None, perm=ALLOWED, **kw):
    return {"id": i, "kind": kind, "title": f"Title {i}", "url": url, "language": "en", "permission": perm,
            "rights": "copyrighted", "state": state, "state_reason": None, "found_by": AGENT, "found_via": {},
            "default_database": False, "route": route, "isbn": None, "notes": "", **kw}


@pytest.fixture
def research(monkeypatch):
    store.write_json(f"{P}/brief.json", {"research_id": RID, "languages": ["en"],
                                         "place": {"query": "Fair Head, Northern Ireland", "name": "Fair Head"}})
    store.write_json(f"{P}/leads.json", {"research_id": RID, "leads": [
        lead("L-1", url="https://www.ukclimbing.com/logbook/crags/fair_head-1/zulu-2", route="fairhead/128-zulu"),
        lead("L-2", url="https://climber.example/fair-head"),
        lead("B-1", kind="book_to_buy", url="https://shop.example/fair-head-book", isbn="978"),
        lead("L-3", kind="database", url="https://www.ukclimbing.com/logbook/", state="approved", default_database=True),
        lead("L-4", url="https://ask.example/x", perm={"status": "ask_first", "basis": "asks", "contact": "a@b.c"}, state="parked"),
    ]})
    store.write_json(f"{P}/roster.json", {"crags": []})
    monkeypatch.setattr(names, "list_", lambda actor, rid: {"proposals": [
        {"id": "P-1", "kind": "other_name", "name": "The Gray Man", "route": "The Grey Man", "crag": "Fair Head",
         "sites": ["ukclimbing.com"], "decision": None}]})
    return RID


def items(rid):
    box = actions.dispatch("inbox.list", AGENT, research_id=rid)
    return {i["kind"]: i for i in box["waiting_for_human"]}, box


def test_lead_book_and_name_items_carry_title_url_and_site(research):
    it, _ = items(research)
    d = {x["id"]: x for x in it["leads_to_approve"]["details"]}
    assert it["leads_to_approve"]["items"] == ["L-1", "L-2"]
    assert d["L-1"] == {"id": "L-1", "title": "Title L-1", "url": "https://www.ukclimbing.com/logbook/crags/fair_head-1/zulu-2",
                        "site": "ukclimbing.com", "route": "fairhead/128-zulu"}
    assert it["books_to_buy"]["details"][0]["title"] == "Title B-1" and it["books_to_buy"]["details"][0]["site"] == "shop.example"
    n = it["names_to_decide"]["details"][0]
    assert (n["name"], n["route"], n["kind"]) == ("The Gray Man", "The Grey Man", "other_name")


def test_a_book_is_counted_once_under_books(research):
    it, _ = items(research)
    assert "B-1" not in it["leads_to_approve"]["items"] and it["leads_to_approve"]["count"] == 2
    assert it["books_to_buy"]["items"] == ["B-1"]


def test_scope_and_waiting_here(research, monkeypatch):
    from research import training
    monkeypatch.setattr(training, "waiting_gold", lambda: ["facts:a", "facts:b"])
    it, box = items(research)
    assert it["gold_to_label"]["scope"] == "all researches"
    assert all(i["scope"] == "this research" for k, i in it.items() if k != "gold_to_label")
    assert box["total"] - box["waiting_here"] == 2 and box["waiting_here"] > 0


def test_search_queue_says_how_many_repeat_the_route_search(research, monkeypatch):
    jobs = [{"id": "search:crag:fairhead:en", "kind": "search", "state": "pending"},
            {"id": "search:route:fairhead/128-zulu:route+topo/en", "kind": "search", "state": "pending"},
            {"id": "search:route:fairhead/128-zulu:route+allwords/en", "kind": "search", "state": "pending"},
            {"id": "search:route:fairhead/130-other:route+topo/en", "kind": "search", "state": "pending"}]
    monkeypatch.setattr(capture, "_wanted_jobs", lambda rid, searches: jobs)
    store.write_json(f"{P}/routesearch/fairhead--128-zulu/result.json", {"version": routesearch.VERSION, "complete": True})
    q = items(research)[0]["search_budget"]
    assert (q["count"], q["covered_by_route_search"], q["remaining"]) == (4, 2, 2)
    assert "2 of them for routes the route search already covered" in q["unblocks"]
    assert len(capture._load_queue(research)["jobs"]) == 0   # the queue itself is untouched


def test_unread_site_lists_the_known_pages_and_searches_by_short_name(research):
    out = survey.unread_sites(AGENT, research)
    s = next(x for x in out["sites"] if x["site"] == "ukclimbing.com")
    assert [(p["lead_id"], p["route"]) for p in s["pages"]] == [("L-1", "fairhead/128-zulu")]
    assert "1 page on it" in s["detail"] and "has not read it" in s["detail"]
    search_url = next(k["url"] for k in s["look"] if k["label"] == "search the site")
    assert "Fair+Head" in search_url and "Northern" not in search_url and "%2C" not in search_url


def test_wording_has_no_builder_jargon_or_em_dashes(research):
    it, _ = items(research)
    for i in it.values():
        text = f"{i['title']} {i['unblocks']}"
        assert "—" not in text
        assert not re.search(r"\b(capture|gate|gates|lineage|ungated|queue)\b", text, re.I), text

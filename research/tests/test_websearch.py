"""The web search behind Survey and Capture is an agent with a test, like the others
(2026-12-14: it decided which pages every later stage can read and nothing measured it).

What it must do: run exactly the query it is given and report what the search returned.
What is checked: its answer is well formed, it stays on the site a `site:` query names, and
it finds again the pages a person approved that the same query found before."""
import importlib.util
import json

import pytest

from research import search
from research.core import actions, agents, store
from research.stages import brief, survey
from research.tests.conftest import AGENT, HUMAN
from research.tests.test_brief import fake_geocoder

DIR = agents.load("websearch")["dir"]


def _mod(name):
    spec = importlib.util.spec_from_file_location(f"websearch_{name}_t", DIR / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_folder_is_a_full_agent():
    cfg = agents.load("websearch")["config"]
    assert cfg["model"] and cfg["tools"] == ["WebSearch"]
    assert set(cfg["pass_marks"]) == {"well_formed", "on_site", "found_again"} and cfg["pass_marks"]["well_formed"] == 1.0
    assert "Provisional" in cfg["pass_marks_note"]                      # a person has not agreed the marks yet


def test_the_scorer_checks_form_site_and_pages_found_again():
    score = _mod("scorer").score
    res = lambda *urls: {"results": [{"title": "t", "url": u, "snippet": "", "date": None} for u in urls]}  # noqa: E731
    exp = {"domains": ["climb-it.example", "vertical.example"], "site": None, "num": 8}
    m = score(exp, res("https://www.climb-it.example/a", "https://other.example/b"))
    assert (m["found_again"], m["well_formed"], m["on_site"], m["hard_fail"]) == (0.5, 1.0, 1.0, False)
    # a `site:` query: every result must be on that site
    m = score({"domains": ["ukclimbing.com"], "site": "ukclimbing.com", "num": 8},
              res("https://www.ukclimbing.com/logbook/x", "https://elsewhere.example/y"))
    assert m["on_site"] == 0.5 and m["found_again"] == 1.0
    # not well formed: an address that is not a web address, the same page twice, more than asked for
    assert score(exp, res("ftp://x", "https://a.example/"))["well_formed"] == 0.0
    assert score(exp, res("https://a.example/p", "https://a.example/p"))["well_formed"] == 0.0
    assert score({**exp, "num": 1}, res("https://a.example/1", "https://b.example/2"))["well_formed"] == 0.0
    # nothing returned: formed, but nothing found
    m = score(exp, {"results": []})
    assert (m["well_formed"], m["found_again"], m["on_site"]) == (1.0, 0.0, 1.0)


def test_the_running_search_is_the_tested_agent(monkeypatch, tmp_path):
    """The prompt and the model of a live search come from the agent's folder, so the test
    measures what runs. Both reply shapes are read: the folder's {"results": [...]} and the
    bare list older replies used."""
    seen = {}

    def call(prompt, model, tools):
        seen.update(prompt=prompt, model=model, tools=tools)
        return json.dumps({"results": [{"title": "A", "url": "https://a.example/x", "snippet": "s", "date": None}]})
    monkeypatch.setattr(search, "AGENT_CALL", call)
    rows = search.agent_backend('tre cime "spigolo giallo"', "it", 5)[2]
    a = agents.load("websearch")
    assert seen["model"] == a["config"]["model"] and seen["tools"] == ["WebSearch"]
    assert a["prompt"].strip().splitlines()[0] in seen["prompt"]
    assert '"query": "tre cime \\"spigolo giallo\\""' in seen["prompt"] and '"num": 5' in seen["prompt"]
    assert [r["url"] for r in rows] == ["https://a.example/x"]
    monkeypatch.setattr(search, "AGENT_CALL", lambda p, m, t: '[{"title": "B", "url": "https://b.example/", "snippet": ""}]')
    assert [r["url"] for r in search.agent_backend("q", "en", 5)[2]] == ["https://b.example/"]


def test_the_known_answers_are_the_approved_pages_each_query_found(monkeypatch):
    """Built by code from what a person approved: for every query that found an approved
    lead, the sites it must find again. Rejected and parked leads, standard databases and
    leads no query found are left out. Queries of one research stay in one half."""
    monkeypatch.setattr(brief, "GEOCODER", fake_geocoder)
    rid = actions.dispatch("brief.open", HUMAN, place="Tre Cime di Lavaredo", radius_km=6)["research_id"]
    doc = survey._load(rid)
    via = lambda q: {"backend": "agent", "query": q, "lang": "it", "capture": None}  # noqa: E731
    for url, q, state in (("https://www.climb-it.example/a", "tre cime vie", "approved"), ("https://vertical.example/b", "tre cime vie", "approved"),
                          ("https://junk.example/c", "tre cime vie", "rejected"), ("https://ukc.example/d", "site:ukc.example tre cime", "approved")):
        lead = survey.new_lead(kind="website", title=url, url=url, language="it", actor=AGENT, found_via=via(q))
        lead["state"] = state
        survey.merge(doc, lead)
    survey.add_defaults(doc, store.read_json(f"research/{rid}/brief.json"), AGENT, None)
    survey._save(doc, AGENT)
    gold = _mod("gold")
    out = gold.build()
    rows = {r["input"]["query"]: r for r in store.read_jsonl("_gold/websearch/items.jsonl")}
    assert out["items"] == 2 and set(rows) == {"tre cime vie", "site:ukc.example tre cime"}
    assert rows["tre cime vie"]["expected"] == {"domains": ["climb-it.example", "vertical.example"], "site": None, "num": rows["tre cime vie"]["input"]["num"]}
    assert rows["site:ukc.example tre cime"]["expected"]["site"] == "ukc.example"
    assert all(r["source"] == rid and r["input"]["lang"] == "it" for r in rows.values())
    split = store.read_json("_gold/websearch/split.json")
    assert sorted(split["dev"] + split["test"]) == sorted(r["id"] for r in rows.values())
    assert not split["dev"] or not split["test"]                       # one research: all its queries in one half

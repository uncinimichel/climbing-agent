"""Source study: the site profile is checked by code, never holds a route's facts, and the
verdict is per site and per topic agent."""
import json

import pytest

from research.core import actions, agents, store
from research.core.actions import ActionError
from research.core.schemas import errors
from research.stages import study, topics
from research.tests.conftest import AGENT

PAGES = [{"url": "https://site.example/via/uno", "text": "Via Uno\nFicha\nGrado (guía)\n6b+ (6a obl.)\nRápeles\n4 rápeles\nCuerda\ndoble\nComentarios (0)"},
         {"url": "https://site.example/sector/sur", "text": "Sector Sur\nVia Uno 6b+\nVia Dos 6a\nVer el croquis"}]


def fact(present=True, where="", labels=(), examples=()):
    return {"present": present, "where": where, "labels": list(labels), "examples": [{"url": u, "quote": q} for u, q in examples]}


def profile(**over):
    p = {"page_types": [{"name": "route page", "how_to_tell": "the URL has /via/ and the page has a fact box headed Ficha",
                         "routes_per_page": "one", "example_url": PAGES[0]["url"]},
                        {"name": "sector page", "how_to_tell": "the URL has /sector/ and lists routes one per line",
                         "routes_per_page": "several", "example_url": PAGES[1]["url"]}],
         "grade_systems": ["french"],
         "facts": {"grades": fact(where="a fact box row; the obligatory grade follows in brackets", labels=["Grado (guía)"],
                                  examples=[(PAGES[0]["url"], "6b+ (6a obl.)"), (PAGES[0]["url"], "7a (6c obl.)")]),
                   "sizes": fact(False), "approach": fact(False), "protection": fact(False), "description": fact(False),
                   "descent": fact(where="fact box rows for the abseils and the rope", labels=["Rápeles", "Cuerda"],
                                   examples=[(PAGES[0]["url"], "4 rápeles")])},
         "clutter": [{"what": "a comment counter", "example": {"url": PAGES[0]["url"], "quote": "Comentarios (0)"}},
                     {"what": "a link to the topo", "example": {"url": "https://other.example/x", "quote": "Ver el croquis"}}],
         "notes": "The fact box labels are in Spanish."}
    p.update(over)
    return p


def test_agent_folder_is_complete_and_uses_a_frontier_model_only_here():
    a = agents.load("source-study")
    assert a["config"]["model"] == "opus" and errors(a["output_schema"], profile()) == []
    assert errors(a["input_schema"], {"domain": "site.example", "pages": PAGES}) == []
    assert "never a route" in a["prompt"].lower()
    # a reader starts on the frontier model and steps down only with a passing test (Michel, 2026-12-06)
    assert all(agents.load(t)["config"]["model"] in ("haiku", "sonnet", "opus", "fable") for t in topics.TOPICS)


def test_example_quotes_are_checked_against_the_page_they_cite():
    kept, checks = study.check_profile(profile(), PAGES)
    assert checks["examples_total"] == 5 and checks["examples_kept"] == 3 and checks["route_facts"] == []
    assert [e["quote"] for e in kept["facts"]["grades"]["examples"]] == ["6b+ (6a obl.)"]      # the invented 7a is dropped
    assert kept["clutter"][1]["example"] is None                                                # cites a page that was not sampled
    assert len(checks["dropped"]) == 2


def test_a_profile_that_carries_a_routes_numbers_is_rejected():
    bad = profile()
    bad["facts"]["descent"]["where"] = "fact box; the abseils on this wall are 30 m with a 60 m rope"
    _, checks = study.check_profile(bad, PAGES)
    assert checks["route_facts"] and "facts.descent.where" in checks["route_facts"][0]
    # a number inside an example quote is fine: that is the page's own text
    ok = profile()
    ok["facts"]["descent"]["examples"] = [{"url": PAGES[0]["url"], "quote": "4 rápeles"}]
    assert study.check_profile(ok, PAGES)[1]["route_facts"] == []


def test_verdicts_are_per_site_and_per_topic_and_safety_topics_need_their_own_proof():
    table = {"grades": {"domains": {"site.example": {"n": 20, "measured": True, "passed": True}}},
             "sizes": {"domains": {"site.example": {"n": 20, "measured": True, "passed": False}}},
             "description": {"domains": {"site.example": {"n": 6, "measured": False, "passed": False}}},
             "descent": {"domains": {"other.example": {"n": 40, "measured": True, "passed": True}}}}
    v = study.verdicts("site.example", measured=lambda t: table.get(t, {"domains": {}}))
    assert v["grades"]["verdict"] == "proven" and v["sizes"]["verdict"] == "not proven"
    assert v["description"]["verdict"] == "too few pages" and v["description"]["pages"] == 6
    assert v["descent"]["verdict"] == "no gold" and v["descent"]["safety"] and v["protection"]["verdict"] == "no gold"
    assert study.status_of(v) == "partly proven"
    assert study.is_proven("site.example", "grades", measured=lambda t: table.get(t, {"domains": {}}))
    assert not study.is_proven("site.example", "descent", measured=lambda t: table.get(t, {"domains": {}}))
    assert study.status_of(study.verdicts("new.example", measured=lambda t: {"domains": {}})) == "unproven"


def test_run_stores_a_checked_profile_and_refuses_a_leaking_one(monkeypatch):
    rid = "italy/veneto/tre-cime-ab12"
    monkeypatch.setattr(study, "sample", lambda r, d, pages=18: [{**p, "_len": len(p["text"]), "_key": f"k{i}"} for i, p in enumerate(PAGES)])
    monkeypatch.setattr(study, "CALL", lambda p, m, tools: json.dumps(profile()))
    with pytest.raises(Exception):                                   # gated: the agent has no passing eval
        actions.dispatch("study.run", AGENT, research_id=rid, domain="site.example")
    r = actions.dispatch("study.run", AGENT, research_id=rid, domain="site.example", ungated=True)
    assert r["gate"] == "ungated" and r["examples_kept"] == 3 and r["examples_dropped"] == 2 and r["status"] == "unproven"
    got = actions.dispatch("study.get", AGENT, domain="site.example")
    assert got["studied"] and got["profile"]["grade_systems"] == ["french"] and got["verdicts"]["descent"]["verdict"] == "no gold"
    assert [s["domain"] for s in actions.dispatch("study.list", AGENT)["sites"]] == ["site.example"]
    leak = profile(notes="Most routes here are 200 m long.")
    monkeypatch.setattr(study, "CALL", lambda p, m, tools: json.dumps(leak))
    before = store.read_json(study.profile_key("site.example"))
    with pytest.raises(ActionError, match="profile rejected"):
        actions.dispatch("study.run", AGENT, research_id=rid, domain="site.example", ungated=True)
    assert store.read_json(study.profile_key("site.example")) == before        # nothing was stored
    assert not actions.dispatch("study.get", AGENT, domain="never.example")["studied"]


def test_scorer_measures_quotes_leaks_and_systems():
    import importlib.util
    a = agents.load("source-study")
    spec = importlib.util.spec_from_file_location("ss", a["dir"] / "scorer.py")
    sc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sc)
    kept, checks = study.check_profile(profile(), PAGES)
    m = sc.score({"grade_systems": ["french"]}, {"profile": kept, "checks": checks})
    assert m["quotes_verbatim"] == 0.6 and m["no_route_facts"] == 1.0 and m["systems"] == 1.0 and not m["hard_fail"]
    assert sc.score({"grade_systems": ["uiaa"]}, {"profile": kept, "checks": checks})["systems"] == 0.0


def test_a_site_can_be_studied_from_stored_copies_without_fetching(tmp_path, monkeypatch):
    import json as _json
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    folder = tmp_path / "_gold" / "source_plan" / "site-cache"
    folder.mkdir(parents=True)
    body = "<html><body><main><h1>Via Uno</h1><p>" + "Ficha Grado (guía) 6b+ (6a obl.) Rápeles 4 rápeles. " * 20 + "</p></main></body></html>"
    for n, url in enumerate(["https://site.example/via/uno", "https://other.example/x"]):
        (folder / f"{n}.json").write_text(_json.dumps({"url": url, "final_url": url, "ok": True}))
        (folder / f"{n}.html").write_text(body)
    got = study.stored_sample("site.example")
    assert [p["url"] for p in got] == ["https://site.example/via/uno"] and "6b+ (6a obl.)" in got[0]["text"]
    prof = profile()
    for t in prof["page_types"]:
        t["example_url"] = "https://site.example/via/uno"
    r = study.study_stored("site.example", AGENT, call=lambda p, m, tools: json.dumps(prof))
    assert r["pages_sampled"] == 1 and r["status"] == "unproven"
    doc = store.read_json(study.profile_key("site.example"))
    assert doc["gate"] == "ungated" and doc["from"] == "stored copies"
    with pytest.raises(ActionError, match="no stored page"):
        study.study_stored("nowhere.example", AGENT, call=lambda *a: "{}")


def _study_mod(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(f"study_{name}_t", agents.load("source-study")["dir"] / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_scorer_checks_the_agents_own_answer_itself():
    """The harness hands the scorer the raw answer: with nothing checked, an invented quote or
    a leaked length must not score as perfect."""
    score = _study_mod("scorer").score
    exp = {"grade_systems": ["french"], "pages": PAGES}
    m = score(exp, profile())
    assert m["quotes_verbatim"] == 0.6 and m["no_route_facts"] == 1.0 and not m["hard_fail"]
    m = score(exp, profile(notes="Most routes here are 200 m long."))
    assert m["no_route_facts"] == 0.0 and m["hard_fail"]
    none = profile(clutter=[], facts={t: fact(False) for t in ("grades", "sizes", "descent", "approach", "protection", "description")})
    assert score(exp, none)["quotes_verbatim"] == 0.0               # no example shows nothing


def test_the_scorer_knows_the_sites_layout():
    score = _study_mod("scorer").score
    exp = {"grade_systems": ["french"], "may": ["aid"], "pages": PAGES, "present": {"grades": True, "descent": True},
           "labels": {"descent": [["Rápeles"], ["Cuerda"]], "grades": [["Grado (guía)", "Grado"]]}, "types": {"/via/": "one", "/sector/": "several"}}
    m = score(exp, profile())
    assert (m["systems_only"], m["labels_known"], m["labels_on_page"], m["present_right"], m["types_right"]) == (1.0,) * 5
    bad = profile(grade_systems=["french", "yds"])
    bad["facts"]["descent"] = fact(False, labels=["Rappels"])
    bad["page_types"][0]["routes_per_page"] = "several"
    m = score(exp, bad)
    assert m["systems"] == 1.0 and m["systems_only"] == 0.0         # naming every system is not a way through
    assert (m["labels_known"], m["labels_on_page"], m["present_right"], m["types_right"]) == (1 / 3, 0.5, 0.5, 0.5)


def test_study_gold_counts_only_labels_that_stand_in_the_sample(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    g = _study_mod("gold")
    pages = [{"url": "https://multilargo.com/via/x", "text": "Rápeles\n4 rápeles\nCuerda\ndoble\nAproximación\n1 h"}]
    it = g.item("multilargo.com", g.SITES["multilargo.com"], pages)
    assert it["expected"]["labels"] == {"descent": [["Rápeles"], ["Cuerda"]], "approach": [["Aproximación", "APROXIMACIÓN"]]}
    assert errors(agents.load("source-study")["input_schema"], it["input"]) == []
    out = g.build(pages=lambda d: pages)
    assert out["sites"] == len(g.SITES) == sum(out["calls_per_test"].values())


def test_study_gold_keeps_camptocamps_labels_equal_to_the_full_table():
    import ast
    g = _study_mod("gold")
    src = (agents.load("source-study")["dir"].parent / "routes_gold" / "gold_c2c.py").read_text()
    table = next(ast.literal_eval(n.value) for n in ast.parse(src).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "LABELS")
    assert g.C2C == {f: sorted({table[lang][f] for lang in table}) for f in g.C2C}


def test_a_long_menu_does_not_use_up_the_sample():
    """Pages that all start with the same long menu: the study must still see the routes."""
    menu = "\n".join(f"[Menu entry {i}](https://site.example/{i})" for i in range(300))
    found = [{"url": f"u{i}", "text": f"Title: Via {i}\nURL: u{i}\n\n{menu}\n\n# Via {i}\nLongitud\n{i}00 m\nCuerda\ndoble"} for i in range(5)]
    assert len(menu) > study.PAGE_CHARS
    got = study.cut(found)
    assert "Menu entry 0" in got[0]["text"] and "# Via 0\nLongitud" in got[0]["text"]    # one page still shows how the menu starts
    for i, p in enumerate(got[1:], 1):
        assert p["text"].startswith(f"Title: Via {i}\nURL: u{i}") and f"# Via {i}\nLongitud\n{i}00 m\nCuerda" in p["text"]
        assert "Menu entry" not in p["text"] and study.MENU_LEFT_OUT in p["text"] and len(p["text"]) <= study.PAGE_CHARS
    alone = [{"url": "u", "text": "Title: x\n\nLongitud\n200 m"}]
    assert study.cut(alone) == alone                                                    # nothing to compare with: left as it is

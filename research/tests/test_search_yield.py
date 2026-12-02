"""Query variants (research.query_variants) and the search-yield eval (research.search_yield).
No network: a fake search backend, robots.txt answered locally."""
import json

import pytest

from research import query_variants as qv
from research import search, search_yield
from research.core import actions, store
from research.core.schemas import validate
from research.tests.conftest import AGENT

RID = "italy/veneto/tre-cime-test-abcd"
GRANDE = {"id": "cima-grande", "name": "Tre Cime di Lavaredo - Cima Grande",
          "other_names": ["Cima Grande di Lavaredo / Grosse Zinne", "Drei Zinnen - Große Zinne", "Velika Cina"]}
PICCOLA = {"id": "cima-piccola", "name": "Tre Cime di Lavaredo - Cima Piccola",
           "other_names": ["Drei Zinnen - Kleine Zinne"]}
PATERNO = {"id": "paterno", "name": "Monte Paterno (Paternkofel)", "other_names": []}
COMICI = {"id": "cima-grande/via-comici", "name": "Via Comici", "other_names": ["Comici - Dimai"],
          "grade": {"value": "VII", "system": "uiaa"}, "search": True}
GIALLO = {"id": "cima-piccola/spigolo-giallo", "name": "Spigolo Giallo", "other_names": [],
          "grade": None, "search": True, "first_ascent": "Comici, Varale, Zanutti"}


# --- variants --------------------------------------------------------------------

def test_crag_names_per_language():
    cfg = qv.load_config()
    assert qv.tower_names(GRANDE)[:3] == ["Cima Grande", "Cima Grande di Lavaredo", "Grosse Zinne"]
    assert qv.crag_name_for(GRANDE, "it", cfg) == "Cima Grande"
    assert qv.crag_name_for(GRANDE, "de", cfg) == "Grosse Zinne"     # "Große Zinne" folds to the same name
    assert qv.crag_name_for(GRANDE, "en", cfg) == "Cima Grande"       # no English name: the first name
    assert qv.crag_name_for(PATERNO, "de", cfg) == "Paternkofel"      # a name in brackets, German by "-kofel"
    assert qv.crag_name_for(PATERNO, "it", cfg) == "Monte Paterno"


def test_variants_are_labelled_and_deduplicated():
    vs = qv.variants(COMICI, GRANDE, ["it", "de", "en"])
    by = {v["template"]: v["query"] for v in vs}
    assert by["route+crag/it"] == '"Via Comici" Cima Grande'
    assert by["route+crag/de"] == '"Via Comici" Grosse Zinne'
    assert "route+crag/en" not in by                                  # same query as route+crag/it
    assert by["altname+crag/de"] == '"Comici - Dimai" Grosse Zinne'
    assert by["route+relazione/it"] == '"Via Comici" Cima Grande relazione'
    assert by["route+tourenbericht/de"] == '"Via Comici" Grosse Zinne Tourenbericht'
    assert by["route+trip-report/en"] == '"Via Comici" Cima Grande trip report'
    assert by["route+grade/it"] == '"Via Comici" Cima Grande VII'     # once: the first language only
    assert "route+fa/it" not in by                                    # no first ascent known
    assert len({v["query"].lower() for v in vs}) == len(vs)
    assert all(v["template"] == f"{v['shape']}/{v['lang']}" for v in vs)
    g = {v["template"]: v["query"] for v in qv.variants(GIALLO, PICCOLA, ["it", "de", "en"])}
    assert g["route+fa/it"] == '"Spigolo Giallo" Comici, Varale, Zanutti'
    assert not any(t.startswith(("altname", "route+grade")) for t in g)


def test_every_template_id_is_known_and_disabled_ones_drop_out():
    cfg = qv.load_config()
    ids_ = qv.all_template_ids(["it", "de", "en"], cfg)
    assert {"route+crag/it", "route+relazione/it", "route+topo/en", "route+kletterroute/de",
            "altname+crag/de", "route+allwords/en", "route+grade/it", "route+fa/it"} <= set(ids_)
    produced = {v["template"] for v in qv.variants(COMICI, GRANDE, ["it", "de", "en"], cfg=cfg)}
    assert produced <= set(ids_)
    cfg["disabled"] = ["route+via/it", "route+word", "altname+crag/de"]
    kept = {v["template"] for v in qv.variants(COMICI, GRANDE, ["it", "de", "en"], cfg=cfg)}
    assert not any(t.startswith(("route+relazione", "route+topo", "route+via")) for t in kept)
    assert "altname+crag/de" not in kept and "altname+crag/it" in kept
    every = {v["template"] for v in qv.variants(COMICI, GRANDE, ["it", "de", "en"], cfg=cfg, enabled_only=False)}
    assert "route+via/it" in every                                     # the eval still measures them


def test_is_about_is_mechanical_and_folded():
    assert qv.is_about({"title": "COMICI-DIMAI, Große Zinne Nordwand", "snippet": ""}, COMICI, GRANDE)[0]
    assert qv.is_about({"title": "Grande di Lavaredo", "snippet": "la via comici è..."}, COMICI, GRANDE)[0]
    ok, why = qv.is_about({"title": "Comici route on the Cima Grande", "snippet": ""}, COMICI, GRANDE)
    assert ok and "core name" in why                                  # "Comici" + a tower name
    assert not qv.is_about({"title": "Emilio Comici biography", "snippet": "Trieste"}, COMICI, GRANDE)[0]
    assert not qv.is_about({"title": "Tre Cime hiking loop", "snippet": "rifugio"}, COMICI, GRANDE)[0]


def test_guess_lang():
    assert qv.guess_lang("Via Comici alla Cima Grande - relazione", "la salita della parete nord",
                         "https://x.example/a", ignore=["Via Comici", "Cima Grande"]) == "it"
    assert qv.guess_lang("Comici Führe Große Zinne", "die Route durch die Nordwand mit 17 Seillängen",
                         "https://bergsteigen.example.at/t") == "de"
    assert qv.guess_lang("Comici route, Cima Grande di Lavaredo", "the north face classic with a long approach",
                         "https://ukc.example.com", ignore=["Cima Grande di Lavaredo"]) == "en"
    assert qv.guess_lang("Comici", "", "https://x.example.com") is None


# --- schedule ----------------------------------------------------------------------

def test_schedule_is_capped_and_balanced():
    per = {r["id"]: qv.variants(r, c, ["it", "de", "en"], enabled_only=False)
           for c, r in ((GRANDE, COMICI), (PICCOLA, GIALLO))}
    plan = search_yield.schedule(per, 20, seed=3)
    assert len(plan) == 20
    counts = {}
    for _, v in plan:
        counts[v["template"]] = counts.get(v["template"], 0) + 1
    assert max(counts.values()) - min(counts.values()) <= 1
    routes = [r for r, _ in plan]
    assert abs(routes.count(COMICI["id"]) - routes.count(GIALLO["id"])) <= 1
    assert search_yield.schedule(per, 20, seed=3) == plan              # seeded: repeatable


# --- the eval end to end -------------------------------------------------------------

def setup_research():
    store.write_json(f"research/{RID}/brief.json", {
        "research_id": RID, "languages": ["it", "de", "en"],
        "place": {"query": "Tre Cime di Lavaredo", "name": "Tre Cime di Lavaredo", "country_code": "it"}})
    store.write_json(f"research/{RID}/roster.json", {"research_id": RID, "crags": [
        {**GRANDE, "routes": [COMICI]}, {**PICCOLA, "routes": [GIALLO]}]})


PAGES = {
    "known": {"title": "Via Comici - Cima Grande", "url": "https://known.example/comici", "snippet": "relazione"},
    "it": {"title": "Via Comici alla Cima Grande", "url": "https://vie.example.it/comici",
           "snippet": "relazione della salita per la parete nord"},
    "de": {"title": "Comici-Dimai Große Zinne", "url": "https://berg.example.at/comici",
           "snippet": "die Route durch die Nordwand"},
    "junk": {"title": "Tre Cime hotel", "url": "https://hotel.example.com/", "snippet": "book now"},
    "giallo": {"title": "Spigolo Giallo", "url": "https://vie.example.it/giallo", "snippet": "la via sulla parete"},
}


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(search, "ROBOTS_FETCH", lambda url: (404, ""))
    calls = []

    def backend(query, lang, num):
        calls.append((query, lang))
        if "Giallo" in query:
            rows = [PAGES["giallo"], PAGES["junk"]]
        elif "Dimai" in query or lang == "de":
            rows = [PAGES["de"], PAGES["known"]]
        else:
            rows = [PAGES["known"], PAGES["it"], PAGES["junk"]]
        return json.dumps(rows).encode(), "json", [{**r, "date": None} for r in rows]
    monkeypatch.setitem(search.BACKENDS, "fake", backend)
    return calls


def test_run_eval_scores_writes_the_report_and_adds_leads(fake):
    setup_research()
    actions.dispatch("leads.add", AGENT, research_id=RID, kind="website", title="known",
                     url="https://known.example/comici", language="it")
    doc = search_yield.run_eval(RID, routes=2, max_searches=12, backend="fake", actor=AGENT, log=lambda *a: None)
    assert len(fake) == 12 and not doc["partial"] and doc["totals"]["searches"] == 12
    assert {r["id"] for r in doc["routes"]} == {COMICI["id"], GIALLO["id"]}
    t = doc["totals"]
    assert t["distinct_new_useful_pages"] == 3                          # it, de, giallo; known is a lead, junk is junk
    assert t["italian_route_pages_survey_missed"] == 2
    for tid, row in doc["templates"].items():
        assert row["searches"] >= 1 and row["about"] <= row["results"]
        assert row["unique_useful"] <= row["about"]
    rates = [row["new_useful_per_search"] for row in doc["templates"].values()]
    assert rates == sorted(rates, reverse=True)                         # ranked
    assert sum(r["new_useful"] for r in doc["templates"].values()) == 3
    assert set(doc["languages"]) <= {"it", "de", "en"}
    md = store.read_bytes(doc["report"]).decode()
    assert "Per template" in md and "PARTIAL" not in md and doc["report"].startswith("_evals/search-yield/")
    assert store.exists(doc["report"][:-3] + ".json")
    # leads: state found, the template in found_via, attached to the route; nothing approved or fetched
    leads = store.read_json(f"research/{RID}/leads.json")
    validate("leads", leads)
    new = [l for l in leads["leads"] if l["kind"] == "search_result"]
    assert len(new) == 3 and all(l["state"] == "found" for l in new)
    assert all(l["found_via"]["template"] and l["found_via"]["backend"] == "fake" for l in new)
    assert {l["route"] for l in new} == {COMICI["id"], GIALLO["id"]}
    assert all(l["found_via"]["capture"] for l in new)
    # every search's parsed results carry the template that produced it
    res = [k for k in store.list_keys(f"research/{RID}/capture/search") if k.endswith(".results.json")]
    assert len(res) == 12 and all(store.read_json(k).get("template") for k in res)


def test_usage_limit_stops_and_marks_partial(monkeypatch):
    setup_research()
    monkeypatch.setattr(search, "ROBOTS_FETCH", lambda url: (404, ""))
    n = {"calls": 0}

    def backend(query, lang, num):
        n["calls"] += 1
        if n["calls"] > 2:
            raise RuntimeError("claude exited 1: usage limit reached")
        return b"[]", "json", [{**PAGES["it"], "date": None}]
    monkeypatch.setitem(search.BACKENDS, "fake", backend)
    doc = search_yield.run_eval(RID, routes=2, max_searches=10, backend="fake", actor=AGENT, log=lambda *a: None)
    assert doc["partial"] and "usage limit" in doc["stopped"]
    assert n["calls"] == 2 + search_yield.USAGE_LIMIT_STREAK
    assert doc["totals"]["searches"] == 2 and doc["totals"]["errors"] == search_yield.USAGE_LIMIT_STREAK
    assert doc["report"].endswith("-partial.md")


def test_pick_routes_spreads_over_crags():
    setup_research()
    got = search_yield.pick_routes(RID, 2)
    assert [r["id"] for _, r in got] == [COMICI["id"], GIALLO["id"]]
    with pytest.raises(LookupError):
        search_yield.pick_routes(RID, 1, ["nope"])

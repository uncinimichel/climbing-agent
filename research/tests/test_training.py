"""The Agents screen (research/training.py, research/stages/training.py): the loop strip
numbers, the six queues, human-only saves, the held-back redaction for agents, the plain
reasons and who can move them, the DOES sentences and the inbox item.

Every page here is invented: no real page, gold or record is read."""
import json

import pytest

from research import training as T
from research.core import actions, evalkit, store
from research.core.actions import PermissionDenied
from research.tests.conftest import AGENT, HUMAN, pass_gate

C2C_DEV = ("Title: Voie des Essais\n\n# Voie des Essais\nCotation libre: 5c\n\n## Description\n\n### Approche 40 minutes\n\n"
           "Du parking du hameau, suivre le sentier balisé jusqu'au pied de la paroi.\n\n### Voie\n\nL1 | 5b | dalle, relais sur deux spits\n"
           "L2 | 5c | dièdre, relais chaîné\n\n### Descente\n\nEn 3 rappels de 25 m dans la voie. Corde de 50 m nécessaire.\n\n"
           "## Matériel\n\n10 dégaines.\n\n## Remarques\n\nVoie entièrement équipée.")
C2C_TEST = ("Title: Arête Inventée\n\n# Arête Inventée\nCotation libre: 6a\n\n## Description\n\n### Approche 1 h\n\n"
            "Depuis le refuge imaginaire, traverser le pierrier.\n\n### Voie\n\nL1 | 6a | fissure\n\n### Descente\n\n"
            "Par le sentier de l'autre versant, ou 2 rappels de 40 m.\n\n## Matériel\n\nCoinceurs moyens.")
CB_DEV = "Title: Vía Prueba\n\nVía Prueba (6b+)\nGrado: 6b+ (6a obl.)\nLongitud: 120 m\nUna vía de prueba en roca caliza imaginaria."
CB_TEST = "Title: Espolón Ficticio\n\nEspolón Ficticio\nGrado: V+/A0\nL1 V, L2 V+, L3 IV+\nUn espolón que no existe."
CB_DEV2 = "Title: Placa Soñada\n\nPlaca Soñada\nGrado: V+/A0\nUna placa soñada para pruebas."
MULTI = ("Title: Three made-up routes\n\nOn the imaginary crag there are three routes.\n"
         "Alpha Line, 6a, 120 m, 4 pitches.\nBeta Crack, 6b, 90 m.\nGamma Slab, 5c, 3 pitches.")
PROSE_DEV = "Title: Via Sognata\n\n# Cima Sognata – Via Sognata\n300 m di sviluppo e 4 lunghezze, max 6a.\n- L1, 6a : fessura\n"
PROSE_TEST = "Title: Via Nascosta\n\n# Cima Nascosta – Via Nascosta\n250 m di sviluppo, 3 lunghezze, 5c.\n"
URL_DEV, URL_TEST = "https://blog.example.org/via-2", "https://blog.example.org/via-0"   # prose split: dev, test


def _item(iid, source, text, url, routes, kind="database"):
    return {"id": iid, "source": source, "kind": kind, "domain": url.split("/")[2],
            "input": {"capture": f"_gold/x/{iid}", "url": url, "language_hint": None, "text": text, "pictures": []},
            "expected": {"routes": routes}}


def _route(name, grade, pitch_grades=None):
    return {"name": name, "grade": grade, "length_m": None, "pitches": None, "pitch_grades": pitch_grades}


def _rec(name, grade, quote, pitches=()):
    return {"name": {"value": name, "evidence": [{"quote": name}]},
            "grade": {"value": {"value": grade, "original": grade}, "evidence": [{"quote": quote}]},
            "pitches": [{"number": n, "grade": {"value": {"value": g, "system": None}, "evidence": [{"quote": q}]}} for n, g, q in pitches]}


def build_fixtures():
    """A small invented data folder: routes gold (camptocamp-like and hand gold), the
    topic gold built from it, one labelled page needing a person on each half, a
    several-routes page, two prose drafts (one per half) and two eval runs."""
    from research.agents import gold_topics as G
    from research.agents import reading_aid as aid
    from research.agents.routes_gold import gold_multi as M
    from research.agents.routes_gold import gold_prose as R
    from research.agents.routes_gold import gold_web as W
    items = [_item("c2c-101-fr", "camptocamp", C2C_DEV, "https://www.camptocamp.org/routes/101/fr", [_route("Voie des Essais", "5c", {"1": "5b", "2": "5c"})]),
             _item("c2c-102-fr", "camptocamp", C2C_TEST, "https://www.camptocamp.org/routes/102/fr", [_route("Arête Inventée", "6a", {"1": "6a"})]),
             _item("cb-1", "costa-blanca", CB_DEV, "https://guide.example.es/via-prueba", [_route("Vía Prueba", "6b+")], "guidebook"),
             _item("cb-2", "costa-blanca", CB_TEST, "https://guide.example.es/espolon", [_route("Espolón Ficticio", "V+/A0", {"1": "V", "2": "V+"})], "guidebook"),
             _item("cb-3", "costa-blanca", CB_DEV2, "https://guide.example.es/placa", [_route("Placa Soñada", "V+/A0")], "guidebook")]
    store.write_bytes("_gold/routes/items.jsonl", "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items).encode())
    store.write_json("_gold/routes/split.json", {"dev": ["c2c-101-fr", "cb-1", "cb-3"], "test": ["c2c-102-fr", "cb-2"]})
    G.build()
    why = {"needs_you": "the pattern reads 3 abseils, the second reader 2", "by": None, "audit": False}
    store.write_json(G.LABELS, {
        "c2c-101-fr": {"descent": {"stated": True, "abseil_count": 3, "rope_length_m": 50, "abseils": {}, "points": [], "confirmed": False, **why},
                       "note": ""},
        "c2c-102-fr": {"descent": {"stated": True, "abseil_count": 2, "rope_length_m": None, "abseils": {"1": 40, "2": 40}, "points": [],
                                   "confirmed": False, **why}, "note": ""}})
    sec = G.heading_sections(C2C_DEV)["descent"]
    store.write_json(aid.CACHE, {aid.key(sec): {"english": "In 3 abseils of 25 m down the route. A 50 m rope is needed.",
                                                "language": "fr", "missing": []}})
    store.write_json(M.PAGES, {M.page_id("https://blog.example.net/three"): {
        "url": "https://blog.example.net/three", "domain": "blog.example.net", "text": MULTI,
        "proposal": [{"name": "Alpha Line", "grade": "6a", "length_m": 120, "pitches": 4},
                     {"name": "Beta Crack", "grade": "6b", "length_m": 90, "pitches": None}]}})
    for url, text, spec in ((URL_DEV, PROSE_DEV, {"name": ["Via Sognata", "# Cima Sognata – Via Sognata"], "grade": ["6a", "max 6a"],
                                                   "length_m": [300, "300 m di sviluppo"], "pitches": [4, "4 lunghezze"],
                                                   "pitch_grades": [[1, "6a", "- L1, 6a"]]}),
                            (URL_TEST, PROSE_TEST, {"name": ["Via Nascosta", "# Cima Nascosta – Via Nascosta"], "grade": ["5c", "3 lunghezze, 5c"],
                                                    "length_m": [250, "250 m di sviluppo"], "pitches": [3, "3 lunghezze"]})):
        store.write_bytes(f"{R.TEXTS}/{W.url_key(url)}.txt", text.encode())
        store.write_json(f"{R.SPECS}/{W.url_key(url)}.json", {"url": url, "language": "it", "summary_en": "An invented route.", "routes": [spec]})
    R.drafts(log=lambda *a: None)
    # two held-back runs: grades (a pitch grade the gold lacks: a case to judge) and descent
    from research import evaldisputes
    outs = {"c2c-102-fr": [_rec("Arête Inventée", "6a", "Cotation libre: 6a", [(1, "6a", "L1 | 6a")])],
            "cb-2": [_rec("Espolón Ficticio", "V+/A0", "Grado: V+/A0", [(1, "V", "L1 V"), (2, "V+", "L2 V+"), (3, "IV+", "L3 IV+")])]}
    by_text = {i["input"]["text"]: outs.get(i["id"], []) for i in items}
    evalkit.run_eval("grades", evaldisputes.scorer("grades").score, fn=lambda inp: {"records": by_text[inp["text"]]})
    evalkit.run_eval("descent", evaldisputes.scorer("descent").score,
                     fn=lambda inp: {"records": [{"name": {"value": "Arête Inventée"}, "descent": {}}]})
    pass_gate("translation")


@pytest.fixture
def fx(tmp_path, monkeypatch):
    monkeypatch.setenv("MULTIPITCH_CLIMBS_DIR", str(tmp_path / "no-records" / "data" / "climbs"))   # never the owner's records
    T._CACHE.clear()
    build_fixtures()
    return tmp_path


def d(action_name, actor=HUMAN, /, **p):
    return actions.dispatch(action_name, actor, **p)


# --- overview ---------------------------------------------------------------------------------

def test_overview_numbers(fx):
    o = d("training.overview", AGENT)
    s = o["strip"]
    # the invented pages, plus the gold two agents keep in their own folder (invented text)
    own = {sp: sum(len(evalkit._load(a, sp, None) or []) for a in ("audit", "prompt-improver")) for sp in ("dev", "test")}
    assert s["known_answers"]["pages"] == 5 + own["dev"] + own["test"]
    assert (s["two_halves"]["tuning"], s["two_halves"]["held_back"]) == (3 + own["dev"], 2 + own["test"])
    n = len(T.agent_names())
    assert s["the_test"] == {"tested": 3, "agents": n}            # grades, descent, translation
    assert s["the_gate"] == {"open": 1, "agents": n}               # translation only
    marks = [m for a in o["agents"] for m in a["marks"]]
    assert s["pass_marks"] == {"marks": len(marks), "no_mistake": sum(1 for m in marks if m["pass"] >= 1.0)} and s["pass_marks"]["no_mistake"] > 0
    q = {r["id"]: r for r in o["queues"]}
    assert (q["facts"]["count"], q["pages"]["count"], q["grades"]["count"], q["prose"]["count"]) == (2, 1, 2, 2)
    assert q["answers"]["count"] == 1 and q["answers"]["opens"] == ["grades"]
    assert q["facts"]["title"] == "Confirm descent, approach and protection on 2 pages"
    assert q["words"]["count"] == len(__import__("research.vocabulary", fromlist=["x"]).waiting())
    waiting = [r for r in o["queues"] if r["count"]]
    assert [len(r["opens"]) for r in waiting] == sorted((len(r["opens"]) for r in waiting), reverse=True)   # most agents first


def test_agent_rows_explain_the_gate_and_what_stands_in_the_way(fx):
    rows = {a["agent"]: a for a in d("training.overview")["agents"]}
    g = rows["grades"]
    assert g["does"] and not g["gate_open"] and g["tested"]
    assert {m["mark"] for m in g["marks"]} == {"name", "grade", "grade_parts", "pitch_grade", "no_invented"}
    inv = next(m for m in g["marks"] if m["mark"] == "no_invented")
    assert inv["no_mistake"] and inv["failing"] == 1 and inv["met"] is False
    gr = next(m for m in g["marks"] if m["mark"] == "grade")
    assert gr["unjudged"] and gr["met"] is None and gr["score"] == 1.0          # too few pages on any site to judge
    whos = {(w["who"], w["link"]) for w in g["in_the_way"]}
    assert ("you", "#/agents/answers") in whos                     # a case waits for a person
    assert ("more gold needed", None) in whos
    assert ("you", "#/agents/grades") in whos                      # its queue has cards waiting
    assert rows["translation"]["gate_open"] and rows["translation"]["in_the_way"] == []
    assert rows["survey"]["tested"] is False and rows["survey"]["in_the_way"][0]["who"] in ("more gold needed", "Claude")


def test_agent_detail_shows_totals_by_site_and_runs_never_pages(fx):
    a = d("training.agent", AGENT, name="grades")
    assert {s["site"] for s in a["by_site"]} == {"camptocamp", "costa-blanca"}
    assert all(set(s) == {"site", "pages", "verdict", "failed", "metrics"} for s in a["by_site"])
    assert a["runs"] and a["runs"][0]["half"] == "held back" and a["runs"][0]["status"] == "fail"
    text = json.dumps(a)
    for private in ("Espolón Ficticio", "L3 IV+", "Arête Inventée"):    # nothing of a held-back page
        assert private not in text
    with pytest.raises(actions.ActionError, match="no agent"):
        d("training.agent", name="nobody")


# --- reasons to tags ----------------------------------------------------------------------------

@pytest.mark.parametrize("reason,waiting,who", [
    ("2 hard fail(s)", 0, "Claude"), ("2 hard fail(s)", 3, "you"),
    ("no_invented is zero-tolerance and 0.5 < 1.0 over all items", 1, "you"),
    ("no_invented is zero-tolerance and 0.5 < 1.0 over all items", 0, "Claude"),
    ("found: no source has 15 items reporting it", 0, "more gold needed"),
    ("grade on source ukc: 0.8 < 0.95 (20 items)", 0, "Claude"),
    ("grade on kind blog: 0.8 < 0.95 (20 items)", 0, "Claude"),
    ("camptocamp is 80% of the split and 1 source(s) pass on their own; two are needed", 0, "more gold needed"),
    ("no kind is covered (gold from 2+ sources) and passing on its own", 0, "more gold needed"),
    ("something new the judge says", 0, "Claude"),
])
def test_reasons_map_to_who_can_move_them(reason, waiting, who):
    e = T.explain(reason, "grades", waiting)
    assert e["who"] == who and e["raw"] == reason
    assert (e["link"] == "#/agents/answers") == (who == "you")
    if reason.startswith("something"):
        assert e["text"] == reason                                     # unrecognised: as written
    else:
        assert not any(w in e["text"] for w in ("split", "dev", "test split", "zero-tolerance", "source"))


def test_every_agent_folder_says_what_it_does():
    missing = [n for n in T.agent_names() if not (T.DOES.get(n) or "").strip()]
    assert not missing, f"add a sentence to training.DOES for: {missing}"
    assert set(T.DOES) == set(T.agent_names()), "a DOES sentence for an agent that is gone"


# --- the gold queues: list, save, human only, held-back redaction --------------------------------

def test_facts_queue_lists_saves_and_is_human_only(fx):
    from research.agents import gold_topics as G
    L = d("training.facts_list")
    assert L["counts"] == {"waiting": 2, "done": 0, "all": 2} and {c["id"] for c in L["cards"]} == {"c2c-101-fr", "c2c-102-fr"}
    c = next(c for c in L["cards"] if c["id"] == "c2c-101-fr")
    assert c["half"] == "tuning" and c["sections"]["descent"].startswith("En 3 rappels") and c["english"]["sections"]["descent"]["english"]
    entry = {"id": c["id"], "descent": {**c["descent"], "abseil_count": 3, "confirmed": True, "by": "human", "needs_you": None, "touched": True},
             "approach": c["approach"], "protection": c["protection"], "note": "checked"}
    with pytest.raises(PermissionDenied):
        d("training.facts_save", AGENT, **entry)
    r = d("training.facts_save", **entry)
    assert r["decided"]["by"] == "tester" and r["counts"] == {"waiting": 1, "done": 1, "all": 2}
    assert store.read_json(G.LABELS)["c2c-101-fr"]["descent"] == {"stated": True, "abseil_count": 3, "rope_length_m": 50, "abseils": {},
                                                                    "points": [], "confirmed": True, "by": "human"}
    done = d("training.facts_list", state="done")["cards"]
    assert [x["id"] for x in done] == ["c2c-101-fr"] and done[0]["decided"]["by"] == "tester"
    with pytest.raises(actions.ActionError, match="no such page"):
        d("training.facts_save", id="c2c-999-fr")


def test_facts_held_back_pages_are_hidden_from_agents(fx):
    human = {c["id"]: c for c in d("training.facts_list", state="all")["cards"]}
    agent = {c["id"]: c for c in d("training.facts_list", AGENT, state="all")["cards"]}
    assert set(human) == set(agent)
    assert human["c2c-102-fr"]["text"] and "hidden" not in human["c2c-102-fr"]
    hid = agent["c2c-102-fr"]
    assert hid == {"id": "c2c-102-fr", "source": "camptocamp", "half": "held back", "state": "waiting", "hidden": T.HIDDEN}
    assert "Arête Inventée" not in json.dumps(agent) and "rappels de 40" not in json.dumps(agent)
    assert agent["c2c-101-fr"]["text"] == human["c2c-101-fr"]["text"]          # the tuning half is open to all


def test_pages_queue_lists_and_saves(fx):
    from research.agents.routes_gold import gold_multi as M
    L = d("training.pages_list", AGENT)
    (c,) = L["cards"]
    assert c["half"] == "tuning" and c["state"] == "waiting" and [r["name"] for r in c["routes"]] == ["Alpha Line", "Beta Crack"]
    routes = c["routes"] + [{"name": "Gamma Slab", "grade": "5c", "length_m": None, "pitches": 3}]
    with pytest.raises(PermissionDenied):
        d("training.pages_save", AGENT, id=c["id"], routes=routes, confirmed=True)
    r = d("training.pages_save", id=c["id"], routes=routes, confirmed=True, note="")
    assert r["counts"] == {"waiting": 0, "done": 1, "all": 1}
    assert [x["name"] for x in store.read_json(M.LABELS)[c["id"]]["routes"]] == ["Alpha Line", "Beta Crack", "Gamma Slab"]
    assert d("training.pages_list")["cards"] == []


def test_grades_queue_lists_saves_and_hides_held_back(fx):
    from research.agents.routes_gold import gold_parts as P
    human = {c["id"]: c for c in d("training.grades_list")["cards"]}
    own = next(c for c in human.values() if c["own"])
    assert own["grade"] == "6b+" and "obl" in " ".join(own["more"]) and own["half"] == "tuning"
    assert human["V+/A0"]["half"] == "held back" and human["V+/A0"]["count"] == 2     # one of its pages is held back
    agent = {c["id"]: c for c in d("training.grades_list", AGENT)["cards"]}
    assert agent["V+/A0"] == {"id": "V+/A0", "half": "held back", "state": "waiting", "own": False, "count": 2, "hidden": T.HIDDEN}
    assert "Espolón" not in json.dumps(agent) and agent[own["id"]]["examples"]
    syms = own["symbols"] + [{"symbol": "6a", "part": "obligatory", "system": None}]
    with pytest.raises(PermissionDenied):
        d("training.grades_save", AGENT, key=own["key"], symbols=syms, confirmed=True)
    r = d("training.grades_save", key=own["key"], symbols=syms, confirmed=True, note="")
    assert r["counts"]["done"] == 1
    assert P.parts_of(store.read_json(P.LABELS)[own["key"]]) == {"free": "6b+", "obligatory": "6a"}


def test_prose_queue_saves_per_page_and_approves_through_the_builder(fx):
    from research.agents.routes_gold import gold_prose as R
    human = {c["half"]: c for c in d("training.prose_list")["cards"]}
    assert set(human) == {"tuning", "held back"}
    agent = {c["half"]: c for c in d("training.prose_list", AGENT)["cards"]}
    assert agent["held back"] == {"id": human["held back"]["id"], "source": "prose-blog.example.org", "language": "it",
                                  "half": "held back", "state": "waiting", "hidden": T.HIDDEN}
    assert "Nascosta" not in json.dumps(agent) and agent["tuning"]["text"] == PROSE_DEV
    c = human["tuning"]
    with pytest.raises(actions.ActionError, match="decide every value"):
        d("training.prose_approve", id=c["id"])
    routes = [{"fields": {"name": {"action": "approve"}, "grade": {"action": "approve"}, "length_m": {"action": "correct", "value": "300"},
                          "pitches": {"action": "not_stated"}}, "pitch_grades": {"1": {"action": "approve"}}}]
    with pytest.raises(PermissionDenied):
        d("training.prose_save", AGENT, id=c["id"], routes=routes)
    d("training.prose_save", id=c["id"], routes=routes)
    assert store.read_json(T.PROSE_DECISIONS)["items"][c["id"]]["routes"][0]["fields"]["length_m"] == {"action": "correct", "value": "300"}
    with pytest.raises(PermissionDenied):
        d("training.prose_approve", AGENT, id=c["id"])
    r = d("training.prose_approve", id=c["id"])
    assert r["gold_items"] == 1 and r["counts"] == {"waiting": 1, "done": 1, "all": 2}
    item = json.loads(store.read_bytes(f"{R.OUT}/prose-items.jsonl").decode().splitlines()[0])
    assert item["expected"]["routes"][0] == {"name": "Via Sognata", "grade": "6a", "length_m": 300, "pitches": None,
                                             "pitch_grades": {"1": "6a"}}
    assert store.read_json(f"{R.OUT}/prose-split.json") == {"dev": [c["id"]], "test": []}
    # a correction the page does not hold keeps the page out, and says why
    other = human["held back"]
    bad = [{"fields": {"name": {"action": "approve"}, "grade": {"action": "correct", "value": "7b"},
                       "length_m": {"action": "approve"}, "pitches": {"action": "approve"}}, "pitch_grades": {}}]
    d("training.prose_save", id=other["id"], routes=bad)
    with pytest.raises(actions.ActionError, match="not in the page text"):
        d("training.prose_approve", id=other["id"])
    assert len(store.read_bytes(f"{R.OUT}/prose-items.jsonl").decode().splitlines()) == 1     # the first page stays
    # a change after approval waits for a new approval; meanwhile the gold keeps what was approved
    changed = [{**routes[0], "fields": {**routes[0]["fields"], "grade": {"action": "not_stated"}}}]
    d("training.prose_save", id=c["id"], routes=changed)
    assert next(x for x in d("training.prose_list", state="all")["cards"] if x["id"] == c["id"])["changed"] is True
    d("training.prose_save", id=other["id"], skip=True)
    assert d("training.prose_approve", id=other["id"])["skipped"] is True
    item = json.loads(store.read_bytes(f"{R.OUT}/prose-items.jsonl").decode().splitlines()[0])
    assert item["expected"]["routes"][0]["grade"] == "6a"
    d("training.prose_approve", id=c["id"])
    item = json.loads(store.read_bytes(f"{R.OUT}/prose-items.jsonl").decode().splitlines()[0])
    assert item["expected"]["routes"][0]["grade"] is None and d("training.prose_list")["counts"]["waiting"] == 0


def test_prose_approval_never_drops_pages_approved_outside_the_screen(fx):
    from research.agents.routes_gold import gold_prose as R
    store.write_bytes(f"{R.OUT}/prose-items.jsonl", (json.dumps({"id": "prose-elsewhere-1"}) + "\n").encode())
    c = d("training.prose_list")["cards"][0]
    d("training.prose_save", id=c["id"], skip=True)
    with pytest.raises(actions.ActionError, match="exported decisions file"):
        d("training.prose_approve", id=c["id"])


def test_answers_and_words_queues_reuse_their_actions(fx):
    L = d("disputes.list")
    assert L["waiting"] == 1 and L["cases"][0]["agent"] == "grades" and L["cases"][0]["split"] == "test"
    case = L["cases"][0]
    d("disputes.decide", key=case["key"], verdict="agent_right")
    q = {r["id"]: r for r in d("training.overview")["queues"]}
    assert q["answers"]["count"] == 0 and q["answers"]["done"] == 1


# --- the inbox ---------------------------------------------------------------------------------

def test_inbox_has_one_shared_gold_item(fx):
    from research.stages import brief
    brief.GEOCODER = lambda q: {"name": "Testplace", "display_name": "Testplace", "lat": 46.6, "lon": 12.3, "country": "Italy",
                                "country_code": "it", "region": "Veneto", "address_parts": ["Veneto"], "osm": None}
    rid = d("brief.open", place="Testplace", radius_km=5)["research_id"]
    item = next(i for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"] if i["kind"] == "gold_to_label")
    assert item["count"] == 7 and item["blocks"] is False and item["who"] == "human"
    assert item["queues"] == {"facts": 2, "pages": 1, "grades": 2, "prose": 2}


def test_inbox_without_gold_has_no_gold_item():
    from research.stages import brief
    brief.GEOCODER = lambda q: {"name": "Emptyplace", "display_name": "Emptyplace", "lat": 46.6, "lon": 12.3, "country": "Italy",
                                "country_code": "it", "region": "Veneto", "address_parts": ["Veneto"], "osm": None}
    rid = d("brief.open", place="Emptyplace", radius_km=5)["research_id"]
    assert "gold_to_label" not in {i["kind"] for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"]}
    assert T.counts()["facts"] == {"waiting": 0, "done": 0, "all": 0}


# --- the pipeline and the control panel of one agent -------------------------------------

training = T


def test_every_agent_is_in_exactly_one_stage_of_the_pipeline():
    placed = [n for s in training.PIPELINE for n in s["agents"]]
    assert sorted(placed) == training.agent_names()
    assert set(training.TOPIC_AGENTS) <= set(placed)


def test_overview_lists_the_stages_in_order_with_their_agents(fx):
    o = d("training.overview")
    assert [s["id"] for s in o["pipeline"]] == [s["id"] for s in training.PIPELINE]
    ex = next(s for s in o["pipeline"] if s["id"] == "extract")
    assert ex["agents"][:7] == list(training.TOPIC_AGENTS) and "leftovers" in ex["agents"] and "switch" not in ex
    assert next(s for s in o["pipeline"] if s["id"] == "review")["agents"] == []
    rows = {r["agent"]: r for r in o["agents"]}
    assert rows["descent"]["role"]["id"] == "working" and "extraction" not in rows
    assert rows["matching"]["stage"] == "match" and rows["prompt-improver"]["role"]["id"] == "helper"


def test_agent_page_is_a_control_panel(fx):
    a = d("training.agent", name="grades")
    c = a["controls"]
    assert c["model"]["key"] == "agent:grades:model" and not c["model"]["changed"]
    assert {m["key"] for m in c["marks"]} == {f"agent:grades:pass_marks.{m}" for m in a["pass_marks"]}
    assert [r["name"] for r in a["test_rules"]["numbers"]] == ["min_source_items", "max_source_share", "min_kind_sources"]
    assert a["stage"]["id"] == "extract" and a["prompt"]["text"] and a["test"]["can_run"]
    assert any(x["name"] == "TOPICS" for x in a["settings"])
    g = a["gold"]
    assert g["has_gold"] and g["tuning"] + g["held_back"] == sum(s["tuning"] + s["held_back"] for s in g["sites"])
    assert a["test"]["pages"] == {"test": g["held_back"], "dev": g["tuning"]}
    # a changed pass mark shows as changed, with the code's value beside it
    d("rules.set", key="agent:grades:pass_marks.name", value=0.95, note="trying a stricter mark")
    m = next(m for m in d("training.agent", name="grades")["controls"]["marks"] if m["mark"] == "name")
    assert m["value"] == 0.95 and m["changed"] and m["code"] != 0.95
    d("rules.reset", key="agent:grades:pass_marks.name")


def test_a_test_is_started_by_a_person_only_one_at_a_time(fx, monkeypatch):
    from research import testruns
    from research.core.actions import ActionError
    import os
    spawned = []
    real = testruns.start
    monkeypatch.setattr(testruns, "start", lambda actor, agent, half="test": real(actor, agent, half, spawn=lambda cmd, out: spawned.append(cmd) or os.getpid()))
    with pytest.raises(PermissionDenied):
        d("training.test_start", AGENT, agent="grades")
    j = d("training.test_start", agent="grades")
    assert j["state"] == "running" and j["pages"] > 0 and spawned[0][-3:] == ["research.testruns", "grades", "test"]
    assert d("training.test_status", AGENT)["running"]["agent"] == "grades"
    with pytest.raises(ActionError, match="one runs at a time"):
        d("training.test_start", agent="sizes")
    with pytest.raises(PermissionDenied):
        d("training.test_stop", AGENT, agent="grades")
    monkeypatch.setattr(testruns.os, "killpg", lambda *a: None)
    assert d("training.test_stop", agent="grades")["state"] == "stopped"
    assert d("training.test_status")["running"] is None
    with pytest.raises(ActionError, match="no agent"):
        d("training.test_start", agent="nobody")


def test_the_separate_process_runs_the_harness_and_keeps_counts_only(fx, monkeypatch):
    from research import testruns
    seen = {}

    def fake(agent, half, call):
        seen["args"] = (agent, half)
        call("p", "haiku", [])
        call("p", "haiku", [])
        return {"status": "fail", "report": "_evals/grades/x-test.md", "n": 3, "hard_fails": ["a"], "errors": []}
    monkeypatch.setattr(testruns, "evaluate", fake)
    j = testruns.run("grades", "test", call=lambda p, m, t: "{}")
    assert seen["args"] == ("grades", "test")
    assert (j["state"], j["status"], j["calls"], j["hard_fails"], j["n"]) == ("done", "fail", 2, 1, 3)
    assert set(testruns.job("grades")) <= {"agent", "half", "state", "pages", "calls", "started", "ts", "by", "model", "pid",
                                           "status", "report", "n", "hard_fails", "errors", "finished", "error"}
    monkeypatch.setattr(testruns, "evaluate", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert testruns.run("grades", "test")["state"] == "failed"


def test_a_run_whose_process_is_gone_is_reported_as_stopped(fx):
    from research import testruns
    from research.core import store
    store.write_json(testruns._key("grades"), {"agent": "grades", "half": "test", "state": "running", "pid": 2 ** 22 + 12345, "calls": 4, "pages": 9})
    j = testruns.job("grades")
    assert j["state"] == "stopped" and "without a result" in j["error"]


def test_a_newer_label_replaces_the_verdicts_given_earlier_on_that_page(fx):
    """Michel, 2026-12-27: his verdicts of 2026-12-06 would have silently undone his newer
    answer on the same page. The older ones stay on file, marked replaced."""
    from research import evaldisputes as E
    v = {"verdict": "agent_right", "by": "tester", "at": "2026-12-06", "agent": "descent", "gold": None, "got": 9, "quote": None}
    store.write_json(E.STORE, {"descent|c2c-101-fr|x|abseil_count": dict(v), "descent|c2c-102-fr|y|abseil_count": dict(v)})
    c = next(c for c in d("training.facts_list")["cards"] if c["id"] == "c2c-101-fr")
    item = {"id": "c2c-101-fr", "expected": {"route": "x", "abseil_count": 3}}
    same = {"id": c["id"], "approach": c["approach"], "protection": c["protection"]}
    d("training.facts_save", **same, descent={**c["descent"], "confirmed": True})            # the descent was not touched
    assert E.amended("descent", [item])[0]["expected"]["abseil_count"] == 9
    d("training.facts_save", **same, descent={**c["descent"], "confirmed": True, "touched": True})
    assert E.amended("descent", [item])[0]["expected"]["abseil_count"] == 3
    doc = store.read_json(E.STORE)
    assert doc["descent|c2c-101-fr|x|abseil_count"]["replaced"]["by"] == "tester" and "replaced" not in doc["descent|c2c-102-fr|y|abseil_count"]

"""The independent topic agents: each folder is complete, their answers join by route name
into the single agent's record shape, any one can run and be scored alone."""
import importlib.util
import json

import pytest

from research.core import agents
from research.core.schemas import errors, validate
from research.stages import extract, topics

PAGE = ("Torre Finta - Parete Sud\nVia Uno 6b+ (6a obl.) 180 m, 5 tiri\nL1 40 m V+ placca grigia\nL2 35 m 6a\n"
        "Via equipada con parabolts. Reuniones con dos parabolts y cadena. Material: 12 cintas.\n"
        "Discesa: 3 doppie da 30 m.\nVia Due 6a 120 m\nAltre vie: Via Tre")
INP = {"capture": "cap", "url": "https://x.example/p", "language_hint": None, "text": PAGE, "pictures": []}


def g(v, q, **parts):
    return {"value": v, "system": None, "original": v, "quote": q, "parts": {"free": [{"value": v, "system": None}], **parts}}


def nq(value, quote):
    return {"value": value, "quote": quote}


ANSWERS = {
    "description": {"language": "it", "names_only": [nq("Via Tre", "Altre vie: Via Tre")], "routes": [
        {"name": "Via Uno", "name_quote": "Via Uno 6b+", "link_up": None, "crag": nq("Torre Finta", "Torre Finta - Parete Sud"),
         "sector": nq("Parete Sud", "Torre Finta - Parete Sud"), "first_ascent": None, "history": None,
         "rock_type": nq("grigia", "placca grigia"), "climbing_type": nq("equipada", "Via equipada con parabolts"), "description": None, "access_text": None,
         "restriction_text": None, "pictures": [], "pitches": [{"number": 1, "description": "placca grigia", "pictures": []}]},
        {"name": "Via Due", "name_quote": "Via Due 6a", "link_up": None, "crag": None, "sector": None, "first_ascent": None,
         "history": None, "rock_type": None, "climbing_type": nq("trad", "Via Due 6a 120 m"),
         "description": None, "access_text": None, "restriction_text": None, "pictures": [], "pitches": []}]},
    "grades": {"routes": [
        {"name": "Via Uno", "name_quote": "Via Uno 6b+", "grade": {**g("6b+", "Via Uno 6b+ (6a obl.)", obligatory="6a"), "original": "6b+ (6a obl.)"},
         "pitches": [{"number": 1, "grade": g("V+", "L1 40 m V+")}, {"number": 2, "grade": g("6a", "L2 35 m 6a")}]},
        {"name": "via  due", "name_quote": "Via Due 6a", "grade": g("6a", "Via Due 6a"), "pitches": []}]},
    "sizes": {"routes": [
        {"name": "Via Uno", "name_quote": "Via Uno 6b+", "length": {"value": 180, "unit": "m", "quote": "180 m, 5 tiri"}, "heights": None,
         "pitch_count": {"value": 5, "quote": "180 m, 5 tiri"}, "pitches": [{"number": 1, "length": {"value": 40, "unit": "m", "quote": "L1 40 m"}}]}]},
    "descent": {"routes": [{"name": "Via Uno", "name_quote": "Via Uno 6b+", "descent": {
        "methods": [nq("3 doppie", "Discesa: 3 doppie")], "stations": [], "text": "Discesa: 3 doppie da 30 m.", "steps": [],
        "abseil_count": {"value": 3, "quote": "3 doppie da 30 m"}, "abseils": [], "rope_length": None, "pictures": [], "map_features": []}}]},
    "approach": {"routes": [{"name": "Via Uno", "name_quote": "Via Uno 6b+", "approach": None, "parking": None}]},
    "protection": {"routes": [{"name": "Via Uno", "name_quote": "Via Uno 6b+", "gear": "Material: 12 cintas.", "protection": {
        "style": [nq("Via equipada con parabolts", "Via equipada con parabolts.")], "fixed_gear": [],
        "belays": [nq("Reuniones con dos parabolts y cadena", "Reuniones con dos parabolts y cadena."),
                   nq("soste a spit", "Reuniones con dos parabolts y cadena.")]}}]},
    "conditions": {"routes": [{"name": "Via Uno", "name_quote": "Via Uno 6b+", "conditions": None}]},
}


def fake(answers=ANSWERS, fail=()):
    def call(prompt, model, tools):
        topic = next(t for t in topics.TOPICS if prompt.startswith(agents.load(t)["prompt"][:60]))
        call.asked.append((topic, model))
        if topic in fail:
            return "not json"
        return json.dumps(answers[topic])
    call.asked = []
    return call


@pytest.mark.parametrize("topic", topics.TOPICS)
def test_every_topic_agent_folder_is_complete_and_stands_alone(topic):
    a = agents.load(topic)
    assert a["config"]["model"] == "haiku" and a["config"]["pass_marks"] and a["prompt"].count("{{input}}") == 1
    assert errors(a["input_schema"], INP) == []
    assert errors(a["output_schema"], ANSWERS[topic]) == [], errors(a["output_schema"], ANSWERS[topic])[:3]
    assert "## What counts as a route" in a["prompt"] and "name_quote" in a["prompt"]
    assert (a["dir"] / "scorer.py").exists()
    others = {"grades": "`pitch_count`", "sizes": "`grade.original`", "descent": "`grade.original`",
              "protection": "`grade.original`", "approach": "`grade.original`", "description": "`grade.original`",
                  "conditions": "`grade.original`"}
    assert others[topic] not in a["prompt"]                      # it carries its own rules, not another agent's


def test_answers_join_by_name_into_one_checked_record():
    call = fake()
    got = topics.process(INP, source="ex", call=call)
    assert sorted(t for t, _ in call.asked) == sorted(topics.TOPICS)             # six independent calls
    uno = next(r for r in got["records"] if r["name"]["value"] == "Via Uno")
    validate("native-record", uno)
    assert uno["grade"]["value"]["parts"]["obligatory"] == "6a" and uno["length"]["value"]["value"] == 180
    assert uno["pitch_count"]["value"] == 5 and uno["crag"]["value"] == "Torre Finta"
    assert uno["climbing_type"]["value"] == "equipada" and uno["rock_type"]["value"] == "grigia"
    assert [(p["number"], bool(p["grade"]), bool(p["length"]), bool(p["description"])) for p in uno["pitches"]] == \
        [(1, True, True, True), (2, True, False, False)]                          # pitch facts from three agents, by number
    assert uno["descent"]["abseil_count"]["value"] == 3 and uno["gear"]["value"] == "Material: 12 cintas."
    prot = uno["protection"]
    assert [f["value"] for f in prot["belays"]] == ["Reuniones con dos parabolts y cadena"]   # "soste a spit" is not the page's words
    assert {t["value"] for t in prot["belays"][0]["tags"]} == {"bolt", "chain"}               # tags by code, from the words
    assert prot["style"][0]["tags"][0]["keyword"] == "parabolts"
    due = next(r for r in got["records"] if r["name"]["value"] == "Via Due")
    assert due["grade"]["value"]["value"] == "6a" and due["length"] is None                   # joined although spelt "via  due"
    assert due["climbing_type"] is None                             # "trad" is not a word of the page: never a guess
    assert got["names_only"] == [{"name": "Via Tre", "quote": "Altre vie: Via Tre"}] and got["language"] == "it"
    assert got["topics"]["not_named_by_all"] == ["Via Due"] and got["topics"]["named_by"]["Via Due"] == ["description", "grades"]


def test_one_agent_failing_does_not_lose_the_others_and_one_can_run_alone():
    got = topics.process(INP, source="ex", call=fake(fail=("descent", "sizes")))
    uno = next(r for r in got["records"] if r["name"]["value"] == "Via Uno")
    assert set(got["topics"]["failed"]) == {"descent", "sizes"} and uno["descent"] is None and uno["length"] is None
    assert uno["grade"]["value"]["value"] == "6b+"
    call = fake()
    only = topics.process(INP, source="ex", call=call, topics=("grades",))
    assert [t for t, _ in call.asked] == ["grades"] and len(only["records"]) == 2
    assert only["records"][0]["length"] is None and only["records"][0]["descent"] is None
    with pytest.raises(agents.AgentError, match="every topic agent failed"):
        topics.process(INP, source="ex", call=fake(fail=topics.TOPICS))


def test_each_scorer_holds_an_agent_only_to_its_own_facts():
    gold = {"routes": [{"name": "Via Uno", "grade": "6b+", "length_m": 180, "pitches": 5, "pitch_grades": {"1": "V+", "2": "6a"}}]}
    out = topics.process(INP, source="gold", call=fake(), topics=("grades",))

    def scorer(topic):
        a = agents.load(topic)
        spec = importlib.util.spec_from_file_location(f"{topic}_s", a["dir"] / "scorer.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.score
    m = scorer("grades")(gold, out)
    assert m["grade"] == 1.0 and m["pitch_grade"] == 1.0 and m["length"] == 1.0 and m["invented"] == 0.0   # no length returned: not held against it
    assert scorer("sizes")(gold, out)["length"] == 0.0                # the sizes scorer would see the missing length
    assert scorer("sizes")(gold, topics.process(INP, source="gold", call=fake(), topics=("sizes",)))["pitches"] == 1.0


def test_descent_rule_still_rejects_an_unquoted_descent_from_the_descent_agent():
    bad = json.loads(json.dumps(ANSWERS))
    bad["descent"]["routes"][0]["descent"]["abseil_count"] = {"value": 4, "quote": "3 doppie da 30 m"}
    got = topics.process(INP, source="ex", call=fake(bad))
    assert got["descent_rejected"] and next(r for r in got["records"] if r["name"]["value"] == "Via Uno")["descent"] is None


def test_protection_tags_come_from_the_words_never_from_a_guess():
    t = extract.protection_tags
    assert {x["value"] for x in t("belays on two pegs and a sling, back them up with cams")} == {"piton", "thread", "own_gear"}
    assert t("a serious route") == [] and t("Stände selbst einzurichten")[0]["value"] == "own_gear"


def test_description_scorer_checks_rock_type_kind_of_climbing_and_history():
    a = agents.load("description")
    spec = importlib.util.spec_from_file_location("description_s", a["dir"] / "scorer.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    gold = {"routes": [{"name": "Voie", "rock_type": "calcaire", "climbing_type": "grande voie",
                        "history": "Ouverte en 1975 par deux guides. Première en libre en 1982."}]}
    f = lambda v: {"value": v}                                                       # noqa: E731
    good = {"records": [{"name": f("Voie"), "rock_type": f("Calcaire"), "climbing_type": f("grande voie"),
                         "history": f("Première en libre en 1982.")}]}
    got = m.score(gold, good)
    assert got["rock_type"] == 1.0 and got["climbing_type"] == 1.0 and got["history"] == 1.0
    bad = {"records": [{"name": f("Voie"), "rock_type": f("granite"), "climbing_type": None,
                        "history": f("Une voie historique du massif.")}]}                  # not the page's history text
    got = m.score(gold, bad)
    assert got["rock_type"] == 0.0 and got["climbing_type"] == 0.0 and got["history"] == 0.0
    assert "rock_type" not in m.score({"routes": [{"name": "Voie"}]}, good) or m.score({"routes": [{"name": "Voie"}]}, good)["rock_type"] == 1.0


def test_camptocamp_gold_takes_rock_kind_and_history_only_when_the_page_shows_them():
    from research.agents.extraction import gold_c2c as C
    text = "# Voie\nType de voie: grande voie\nType de rocher: calcaire\n\n## Historique de l'itinéraire\n\nOuverte en 1975.\n\n## Description\n\nBelle voie."
    doc = {"rock_types": ["calcaire"], "climbing_outdoor_type": "multi"}
    assert C.described(doc, "fr", text) == {"rock_type": "calcaire", "climbing_type": "grande voie", "history": "Ouverte en 1975."}
    assert C.described({"rock_types": ["granit"], "climbing_outdoor_type": None}, "fr", text) == {"history": "Ouverte en 1975."}


def test_extract_run_can_use_the_topic_agents_and_stamps_what_is_ungated(monkeypatch):
    """The reader is chosen when Extract is started; the records land where the single
    agent's would, and an agent that has not passed its gate is refused unless ungated."""
    from research.core import actions, ids, store
    from research.tests.conftest import HUMAN
    from research.tests.test_extract import RID, add_capture
    store.write_json(f"{ids.research_prefix(RID)}/brief.json", {"research_id": RID, "languages": ["it"]})
    cid, _ = add_capture("example", "https://example.invalid/sud", PAGE)
    call = fake()
    monkeypatch.setattr(topics, "CALL", call)
    with pytest.raises(Exception):                       # the topic agents have no passing eval here
        actions.dispatch("extract.run", HUMAN, research_id=RID, reader="topics", leftovers=False)
    out = actions.dispatch("extract.run", HUMAN, research_id=RID, reader="topics", leftovers=False, ungated=True)
    assert out["pages"] == 1 and len(out["records"]) == 2 and out["gate"] == "ungated"
    assert sorted(t for t, _ in call.asked) == sorted(topics.TOPICS)
    recs = [store.read_json(k) for k in out["records"]]
    uno = next(r for r in recs if r["name"]["value"] == "Via Uno")
    assert uno["lineage"]["gate"] == "ungated" and uno["grade"]["value"]["value"] == "6b+" and uno["protection"]["belays"]
    # only some topics: the others are simply not read
    call.asked.clear()
    out = actions.dispatch("extract.run", HUMAN, research_id=RID, reader="topics", topics=["description", "grades"],
                           captures=[cid], leftovers=False, ungated=True)
    assert sorted(t for t, _ in call.asked) == ["description", "grades"]
    assert next(r for r in map(store.read_json, out["records"]) if r["name"]["value"] == "Via Uno")["descent"] is None


def test_history_gold_that_is_only_the_first_ascent_counts_when_filed_as_first_ascent():
    a = agents.load("description")
    spec = importlib.util.spec_from_file_location("description_s2", a["dir"] / "scorer.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    gold = {"routes": [{"name": "Voie", "history": "Erstbegangen von Max Spitzer und Wolfgang Krämer im Jahr 2012."}]}
    rec = {"records": [{"name": {"value": "Voie"}, "history": None,
                        "first_ascent": {"value": "Erstbegangen von Max Spitzer und Wolfgang Krämer im Jahr 2012."}}]}
    assert m.score(gold, rec)["history"] == 1.0
    assert m.score(gold, {"records": [{"name": {"value": "Voie"}}]})["history"] == 0.0
    junk = {"routes": [{"name": "Voie", "history": "[img=1234 right]Legend[/img]"}]}
    assert m.score(junk, {"records": [{"name": {"value": "Voie"}}]}).get("history", 1.0) == 1.0     # markup is not a history: not judged


def test_a_name_with_or_without_its_place_is_the_same_route():
    same = extract.same_name
    assert same("Doorpost on Bosigran", "Doorpost") and same("Bosigran - Doorpost", "Doorpost")
    assert same("Torre Grande - Voie Miriam", "voie miriam") and same("Via del Diedro: Torre del Barancio", "Via del Diedro")
    assert same("Vía Arad", "via arad")
    # a word inside a name is not a joint, and a part of a name is not the name
    assert not same("Dancing on the Ceiling", "Dancing on the Wall") and not same("Voie Miriam", "Voie")
    assert not same("Via Uno", "Via Due") and not same("", "Doorpost")
    assert not same("Fou-Four A La Montagne", "Fou")          # a hyphen inside a word is not a joint


def test_agents_that_name_a_route_with_and_without_its_place_are_joined():
    """multi-pitch.com, 2026-12-06: one agent said "Doorpost on Bosigran", another
    "Bosigran - Doorpost", another "Doorpost". One route, named by its shortest spelling."""
    r = lambda name: {"name": name, "name_quote": name}                                             # noqa: E731
    routes, report = topics.join({"description": {"routes": [r("Doorpost on Bosigran"), r("Ledge Climb")]},
                                  "grades": {"routes": [r("Doorpost"), r("Ledge Climb")]},
                                  "descent": {"routes": [r("Bosigran - Doorpost")]}})
    assert sorted(x["name"]["value"] for x in routes) == ["Doorpost", "Ledge Climb"]
    assert report["named_by"]["Doorpost"] == ["description", "grades", "descent"]


def test_two_names_one_agent_lists_side_by_side_stay_two_routes():
    r = lambda name: {"name": name, "name_quote": name}                                             # noqa: E731
    routes, _ = topics.join({"description": {"routes": [r("Voie A"), r("Voie A - Voie B")]},
                             "grades": {"routes": [r("Voie A - Voie B"), r("Voie A")]}})
    assert sorted(x["name"]["value"] for x in routes) == ["Voie A", "Voie A - Voie B"]


def test_scorers_find_the_record_of_a_route_named_with_its_place():
    def scorer(topic):
        spec = importlib.util.spec_from_file_location(f"{topic}_scorer_names", agents.load(topic)["dir"] / "scorer.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.score
    sc = scorer("grades")
    rec = {"name": {"value": "Original Route on Old Man of Stoer"}, "grade": {"value": {"value": "VS 5a", "original": "VS 5a"}}}
    other = {"name": {"value": "Ledge Climb"}}
    gold = {"routes": [{"name": "Original Route", "grade": "VS 5a", "pitch_grades": None}]}
    m = sc(gold, {"records": [rec, other]})
    assert m["name"] == 1.0 and m["grade"] == 1.0 and m["spurious_routes"] == 1.0      # the other record is still one too many
    # two records fit the name: neither is taken on a guess
    twin = {"name": {"value": "Stoer - Original Route"}}
    assert sc(gold, {"records": [rec, twin]})["name"] == 0.0
    d = scorer("descent")
    got = d({"route": "Original Route", "stated": True, "section": "Abseil.", "validated": False},
            {"records": [{**rec, "descent": {"text": {"value": "Abseil.", "evidence": [{"quote": "Abseil."}]}}}, other]})
    assert got["found"] == 1.0


def test_a_rejected_descent_is_read_once_more_and_held_to_the_same_checks():
    """A miscopied word loses the whole descent (the descent rule). The descent agent reads
    the page again; the second answer is kept only when it passes where the first did not."""
    bad = json.loads(json.dumps(ANSWERS))
    bad["descent"]["routes"][0]["descent"]["methods"] = [nq("3 dopie", "Discesa: 3 doppie")]      # not the page's words
    n = {"descent": 0}

    def call(prompt, model, tools):
        topic = next(t for t in topics.TOPICS if prompt.startswith(agents.load(t)["prompt"][:60]))
        if topic == "descent":
            n["descent"] += 1
            return json.dumps((bad if n["descent"] == 1 else ANSWERS)["descent"])
        return json.dumps(ANSWERS[topic])
    out = topics.process(INP, source="gold", call=call)
    rec = next(r for r in out["records"] if r["name"]["value"] == "Via Uno")
    assert n["descent"] == 2 and out["topics"]["descent_read_again"] == "second answer kept"
    assert rec["descent"]["abseil_count"]["value"] == 3 and not out["descent_rejected"]

    n["descent"] = -10                                   # both answers wrong: nothing is let through
    out = topics.process(INP, source="gold", call=lambda p, m, t: json.dumps(bad["descent"]) if "descent" in p[:80].lower() and n.__setitem__("descent", n["descent"] + 1) is None else call(p, m, t))
    assert out["topics"]["descent_read_again"] == "first answer kept" and out["descent_rejected"]
    assert next(r for r in out["records"] if r["name"]["value"] == "Via Uno").get("descent") is None
    assert topics.process(INP, source="gold", call=fake())["topics"]["descent_read_again"] is None      # nothing rejected: no second read

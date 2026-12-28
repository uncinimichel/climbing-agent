"""The leftovers test is built by taking facts out of a record: what was taken out is really
gone, what is counted as a repeat really stands in the record. Every page here is invented."""
import importlib.util

from research.core import agents, store

DIR = agents.load("leftovers")["dir"]


def _mod(name):
    spec = importlib.util.spec_from_file_location(f"leftovers_{name}_t", DIR / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


gold, scorer = _mod("gold"), _mod("scorer")

TEXT = ("Hollow Arete\nEmpty Buttress\n220m, 7 pitches.\nA. Nobody, B. Noone 1961.\nHeight of the difficulties: 180 m\nFaces: W\n"
        "Gear: a set of nuts and two slings.\nDescent: walk off to the north, then follow the wall down for 180 m.\nThe top pitch stays wet for days after rain.")


def record(**over):
    r = {"name": {"value": "Hollow Arete", "quote": "Hollow Arete"}, "crag": {"value": "Empty Buttress", "quote": "Empty Buttress"},
         "length": {"value": 220, "unit": "m", "quote": "220m, 7 pitches."}, "pitch_count": {"value": 7, "quote": "220m, 7 pitches."},
         "heights": {"climbing_height": {"value": 180, "unit": "m", "quote": "Height of the difficulties: 180 m"}},
         "first_ascent": "A. Nobody, B. Noone 1961.", "gear": "a set of nuts and two slings.",
         "conditions": {"aspect": [{"value": "Faces: W", "quote": "Faces: W"}], "hazards": []},
         "descent": {"text": "walk off to the north, then follow the wall down for 180 m.", "abseils": []},
         "flags": [], "pitches": [], "retreat": [], "abseils_on_route": []}
    return {**r, **over}


def page(id="x-1", source="site-a", **routes):
    return {"id": id, "source": source, "kind": "database", "domain": "site.example", "input": {"url": "https://site.example/1", "text": TEXT},
            "expected": {"routes": [{"name": "Hollow Arete", "length_m": 220, "pitches": 7, "heights_m": {"climbing_height": 180}, **routes}]}}


def test_two_facts_in_one_passage_are_taken_out_together():
    g = {x["kind"]: x for x in gold.groups(record())}
    assert "length+pitch_count" in g and "length" not in g
    after = gold.take_out(record(), g["length+pitch_count"])
    assert after["length"] is None and after["pitch_count"] is None
    assert not any(gold.still_held(f, after) for f in g["length+pitch_count"]["facts"])


def test_a_fact_another_field_still_states_is_not_planted():
    g = {x["kind"]: x for x in gold.groups(record())}["climbing_height"]
    after = gold.take_out(record(), g)
    assert gold.still_held(g["facts"][0], after)                              # the descent text also says 180
    assert not gold.still_held(g["facts"][0], {**after, "descent": None})
    # and a pitch list tells the count, so the count alone is never taken out
    assert not any("pitch_count" in x["kind"] for x in gold.groups(record(pitches=[{"number": 1}])))


def test_a_record_that_disagrees_with_the_gold_is_not_planted():
    f = {"key": "220", "number": True}
    assert gold.agrees("length", f, {"length_m": 220}) and not gold.agrees("length", f, {"length_m": 200})
    assert not gold.agrees("length", f, {"length_m": None})                   # the gold says the page gives no length
    assert not gold.agrees("climbing_type", {"key": "Multipitches", "number": False}, {})


def test_the_builder_writes_known_leftovers_and_keeps_a_page_in_one_half():
    pages = [page(f"x-{i}") for i in range(12)]
    out = gold.build(pages, record=lambda p: record())
    rows, split = store.read_jsonl("_gold/leftovers/items.jsonl"), store.read_json("_gold/leftovers/split.json")
    assert out["items"] == len(rows) == len(split["dev"]) + len(split["test"]) and {r["tags"][0] for r in rows} == {"planted", "complete"}
    for r in rows:
        rec, facts = r["input"]["records"][0], r["expected"]["facts"]
        assert bool(facts) == (r["tags"][0] == "planted")
        assert not any(gold.still_held(f, rec) for f in facts)
        if not facts:
            assert rec == record()
    for i in range(12):
        ids = {f"x-{i}-planted", f"x-{i}-complete"}
        assert not (ids & set(split["dev"]) and ids & set(split["test"]))


def expected(facts, rec):
    return {"facts": facts, "held": gold.held(rec), "page": gold.ws(TEXT), "route": "Hollow Arete"}


def left(*quotes, route=None):
    return {"leftovers": [{"fact": "f", "quote": q, "route": route} for q in quotes]}


def test_the_scorer_wants_the_facts_own_words_in_a_short_quote():
    g = {x["kind"]: x for x in gold.groups(record())}
    rec = gold.take_out(gold.take_out(record(), g["length+pitch_count"]), g["gear"])
    exp = expected(g["length+pitch_count"]["facts"] + g["gear"]["facts"], rec)
    m = scorer.score(exp, left("220m, 7 pitches.", "a set of nuts and two slings"))
    assert (m["found"], m["quotes_verbatim"], m["no_repeats"], m["others"], m["hard_fail"]) == (1.0, 1.0, 1.0, 0.0, False)
    assert scorer.score(exp, left("220m"))["found"] == 1 / 3                  # the length, not the pitches, not the gear
    assert scorer.score(exp, left(TEXT + " " * 5))["found"] == (1.0 if len(TEXT) <= scorer.LONG else 0.0)
    assert scorer.score(exp, {"leftovers": []}) == {"hard_fail": False, "found": 0.0, "others": 0.0}
    assert scorer.score(exp, left("220 metres and seven pitches"))["quotes_verbatim"] == 0.0


def test_a_quote_of_the_whole_page_finds_nothing():
    f = {"kind": "length", "quote": "220m", "key": "220", "number": True}
    text = gold.ws(TEXT * 3)
    assert not scorer.finds(text, f, text) and scorer.finds("220m, 7", f, text)
    # the same number somewhere else on the page is another fact
    other = {"kind": "climbing_height", "quote": "Height of the difficulties: 180 m", "key": "180", "number": True}
    assert not scorer.finds("follow the wall down for 180 m.", other, gold.ws(TEXT))


def test_repeats_and_other_facts_are_told_apart():
    m = scorer.score(expected([], record()), left("A. Nobody, B. Noone 1961", "The top pitch stays wet for days after rain."))
    assert m["no_repeats"] == 0.5 and m["others"] == 1.0 and "found" not in m
    named = scorer.score(expected([{"kind": "aspect", "quote": "Faces: W", "key": "Faces: W", "number": False}], record(conditions=None)),
                         left("Faces: W", route="Another Route"))
    assert named["found"] == 1.0 and named["route_named"] == 0.0


def test_the_marks_say_they_are_provisional():
    cfg = agents.load("leftovers")["config"]
    assert set(cfg["pass_marks"]) == {"found", "no_repeats", "quotes_verbatim"} and "Provisional" in cfg["pass_marks_note"]

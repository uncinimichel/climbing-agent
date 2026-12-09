"""Every way down keeps its own numbers; a retreat and an abseil on the route are never the
descent (decided by Michel 2026-12-08: descent-ways, abseil-purpose). Invented pages only."""
import importlib.util
from pathlib import Path

from research.stages import audit, extract, normalise, verify

PAGE = ("Sample Route\nPitch 7: easy ledges, then a rappel de 8 m to the notch.\n"
        "From the belay of pitch 4 you can retreat with two abseils of 27 m.\n"
        "Descent: en 2 rappels dans la voie, ou en un rappel de 50 m. Or walk off left down the gully in 20 minutes.")
spec = importlib.util.spec_from_file_location("descent_scorer", Path(extract.__file__).resolve().parents[1] / "agents/descent/scorer.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)


def route(**descent):
    d = {"methods": [], "stations": [], "text": None, "steps": [], "abseil_count": None, "abseils": [], "rope_length": None,
         "pictures": [], "map_features": [], **descent}
    return {"name": {"value": "Sample Route", "quote": "Sample Route"}, "descent": d,
            "retreat": [{"value": "retreat with two abseils of 27 m", "quote": "From the belay of pitch 4 you can retreat with two abseils of 27 m."}],
            "abseils_on_route": [{"value": "rappel de 8 m", "quote": "Pitch 7: easy ledges, then a rappel de 8 m to the notch.", "pitch": 7,
                                  "length": {"value": 8, "unit": "m", "quote": "rappel de 8 m"}}]}


WAYS = [{"value": "en 2 rappels dans la voie", "quote": "en 2 rappels dans la voie", "abseil_count": {"value": 2, "quote": "en 2 rappels dans la voie"}},
        {"value": "en un rappel de 50 m", "quote": "ou en un rappel de 50 m", "abseil_count": {"value": 1, "quote": "en un rappel de 50 m"},
         "abseils": [{"number": 1, "quote": "en un rappel de 50 m", "length": {"value": 50, "unit": "m", "quote": "un rappel de 50 m"}, "anchor": None}]},
        {"value": "walk off left down the gully", "quote": "Or walk off left down the gully in 20 minutes.",
         "time": {"value": "20 minutes", "quote": "walk off left down the gully in 20 minutes"}}]


def native(r):
    ck = extract.Checker(PAGE, "cap-1", [])
    return extract.to_native(r, ck, source="test", url="https://example.org/x", language="en")


def test_each_way_keeps_its_own_numbers_and_nothing_is_merged():
    rec, problems = native(route(methods=WAYS))
    assert not problems
    m = rec["descent"]["methods"]
    assert [x["value"] for x in m] == ["en 2 rappels dans la voie", "en un rappel de 50 m", "walk off left down the gully"]
    assert m[0]["abseil_count"]["value"] == 2 and "abseils" not in m[0]
    assert m[1]["abseil_count"]["value"] == 1 and m[1]["abseils"][0]["length"]["value"] == {"value": 50, "unit": "m"}
    assert m[2]["time"]["value"] == "20 minutes" and "abseil_count" not in m[2]
    assert rec["descent"]["abseil_count"] is None and rec["descent"]["abseils"] == []      # none chosen for the descent as a whole
    assert [t["value"] for t in (x.get("tag") or {} for x in m)] == ["abseil", "abseil", "walk_off"]


def test_a_way_number_that_is_not_in_its_quote_rejects_the_whole_descent():
    bad = [dict(WAYS[0], abseil_count={"value": 3, "quote": "en 2 rappels dans la voie"}), WAYS[2]]
    rec, problems = native(route(methods=bad))
    assert rec["descent"] is None and problems


def test_two_ways_and_a_number_tied_to_neither_rejects_the_descent():
    rec, problems = native(route(methods=[{"value": WAYS[0]["value"], "quote": WAYS[0]["quote"]}, {"value": WAYS[2]["value"], "quote": WAYS[2]["quote"]}],
                                 abseil_count={"value": 2, "quote": "en 2 rappels dans la voie"}))
    assert rec["descent"] is None and any("more than one way down" in p for p in problems)


def test_retreat_and_an_abseil_on_the_route_are_kept_apart_from_the_descent():
    rec, _ = native(route(methods=WAYS))
    assert rec["retreat"][0]["value"] == "retreat with two abseils of 27 m"
    a = rec["abseils_on_route"][0]
    assert a["value"] == "rappel de 8 m" and a["pitch"] == 7 and a["length"]["value"] == {"value": 8, "unit": "m"}
    r = route()
    r["descent"] = None                    # the page gives no way down: these two still stand, and the descent stays empty
    rec, _ = native(r)
    assert rec["descent"] is None and rec["retreat"] and rec["abseils_on_route"]
    fields = normalise._fields(rec)
    assert fields["retreat.1"][0] == "stated" and fields["abseils_on_route.1"][0] == "stated"
    assert verify.is_safety("retreat.1") and verify.is_safety("abseils_on_route.1")
    assert verify.path_for_meaning("abseils_on_route.1", None, "") == "abseils_on_route[0]"


def test_a_pitch_number_that_the_quote_does_not_hold_is_dropped():
    r = route(methods=WAYS)
    r["abseils_on_route"][0]["pitch"] = 3
    rec, _ = native(r)
    assert "pitch" not in rec["abseils_on_route"][0]


def test_the_draft_shows_each_ways_numbers_and_the_audit_checks_each():
    rec, _ = native(route(methods=WAYS))
    rows = normalise.way_numbers(rec["descent"]["methods"][1])
    assert [(x["what"], x["value"]) for x in rows] == [("number of abseils", 1), ("abseil 1", 50)]
    assert all(x["quote"] for x in rows)
    c = normalise._candidate("k", "descent.methods.2", "stated", rec["descent"]["methods"][1], "en", {})
    assert c["numbers"] == rows
    paths = [p for p, _ in audit.fields_of(rec)]
    assert "descent.methods[1].abseil_count" in paths and "descent.methods[1].abseils[1].length" in paths
    assert "abseils_on_route[0].length" in paths
    assert audit.meaning("descent.methods[1].abseil_count", {})[0].startswith("the number of abseils the source states for THIS one way")


def expected(**kw):
    return {"route": "Sample Route", "stated": True, "section": PAGE.split("\n")[3], "validated": True, "abseil_count": None,
            "rope_length_m": None, "abseils": {}, **kw}


GOLD_WAYS = [{"words": "en 2 rappels dans la voie", "abseil_count": 2, "rope_length_m": None, "abseils": {}},
             {"words": "en un rappel de 50 m", "abseil_count": 1, "rope_length_m": None, "abseils": {"1": 50}},
             {"words": "walk off left down the gully", "abseil_count": None, "rope_length_m": None, "abseils": {}}]


def test_the_scorer_marks_each_way_and_a_wrong_way_number_is_a_hard_fail():
    rec, _ = native(route(methods=WAYS))
    m = S.score(expected(ways=GOLD_WAYS), {"records": [rec]})
    assert m["ways_found"] == 1.0 and m["way_numbers"] == 1.0 and m["hard_fail"] is False
    # a way left out
    rec2, _ = native(route(methods=WAYS[:2]))
    m = S.score(expected(ways=GOLD_WAYS), {"records": [rec2]})
    assert round(m["ways_found"], 2) == 0.67 and m["hard_fail"] is False
    # the count of one way given to the other
    swapped = [dict(WAYS[0]), {"value": WAYS[1]["value"], "quote": WAYS[1]["quote"]}, WAYS[2]]
    rec3, _ = native(route(methods=swapped))
    m = S.score(expected(ways=GOLD_WAYS), {"records": [rec3]})
    assert m["way_numbers"] < 1.0 and m["hard_fail"] is True
    assert any("way" in d["fact"] for d in S.disputes(expected(ways=GOLD_WAYS), {"records": [rec3]}))


def test_gold_without_a_list_of_ways_scores_as_before():
    rec, _ = native(route(methods=WAYS))
    m = S.score(expected(), {"records": [rec]})
    assert "ways_found" not in m and m["no_invented"] == 1.0 and m["hard_fail"] is False


# ---- every approach, each from its own starting point (approach-ways, decided 2026-12-08)

APAGE = ("Sample Route\nApproach: From the valley car park allow 3 hours 30 by the marked path. "
         "From the Sample Hut it is 15 minutes along the moraine.\nApproach 3h30")


def approach(**kw):
    return {"text": "From the valley car park allow 3 hours 30 by the marked path.", "time": {"value": "3h30", "quote": "Approach 3h30"},
            "steps": [], "pictures": [], "map_features": [], **kw}


IN = [{"value": "From the valley car park allow 3 hours 30 by the marked path", "quote": "From the valley car park allow 3 hours 30 by the marked path.",
       "from": {"value": "the valley car park", "quote": "From the valley car park"}, "time": {"value": "3 hours 30", "quote": "allow 3 hours 30"}},
      {"value": "From the Sample Hut it is 15 minutes along the moraine", "quote": "From the Sample Hut it is 15 minutes along the moraine.",
       "from": {"value": "the Sample Hut", "quote": "From the Sample Hut"}, "time": {"value": "15 minutes", "quote": "it is 15 minutes"}}]


def test_every_approach_is_kept_with_its_own_start_and_time_and_no_time_is_chosen():
    ck = extract.Checker(APAGE, "cap-1", [])
    sec = ck.section(approach(ways=IN), "approach")
    assert [w["from"]["value"] for w in sec["ways"]] == ["the valley car park", "the Sample Hut"]
    assert [w["time"]["value"] for w in sec["ways"]] == ["3 hours 30", "15 minutes"]
    assert sec["time"] is None                      # two approaches: the section holds no single time
    one = ck.section(approach(), "approach")
    assert "ways" not in one and one["time"]["value"] == "3h30"      # one approach: as before
    fields = normalise._fields({"approach": sec})
    assert fields["approach.ways.2"][0] == "stated"
    rows = normalise.way_numbers(sec["ways"][1])
    assert [(r["what"], r["value"]) for r in rows] == [("starts from", "the Sample Hut"), ("time", "15 minutes")]
    assert verify.path_for_meaning("approach.ways.2", None, "") == "approach.ways[1]"
    assert "approach.ways[1].time" in [p for p, _ in audit.fields_of({"approach": sec})]


def test_a_start_that_is_not_the_pages_words_is_dropped_and_the_way_stays():
    ck = extract.Checker(APAGE, "cap-1", [])
    bad = [dict(IN[0], **{"from": {"value": "the village", "quote": "From the valley car park"}}), IN[1]]
    sec = ck.section(approach(ways=bad), "approach")
    assert "from" not in sec["ways"][0] and sec["ways"][0]["time"]["value"] == "3 hours 30"


# ---- what the page says about placing your own gear (protection-own-gear, decided 2026-12-08)

def test_own_gear_is_a_fourth_protection_list_checked_like_the_others():
    page = "Pitch 3: fine cracks. Micro friends are very useful here. Belay on two bolts."
    ck = extract.Checker(page, "cap-1", [])
    p = ck.protection({"style": [], "fixed_gear": [], "belays": [{"value": "Belay on two bolts", "quote": "Belay on two bolts."}],
                       "own_gear": [{"value": "Micro friends are very useful here", "quote": "Micro friends are very useful here."},
                                    {"value": "take a big cam", "quote": "Micro friends are very useful here."}]}, "protection")
    assert [f["value"] for f in p["own_gear"]] == ["Micro friends are very useful here"]      # the invented one is dropped
    assert verify.is_safety("protection.own_gear.1") and verify.path_for_meaning("protection.own_gear.1", None, "") == "protection.own_gear[0]"
    assert audit.meaning("protection.own_gear[0]", {})[0].startswith("a statement of the source")


def test_own_gear_is_scored_only_where_a_person_answered_it():
    spec2 = importlib.util.spec_from_file_location("protection_scorer", Path(extract.__file__).resolve().parents[1] / "agents/protection/scorer.py")
    P = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(P)
    f = lambda s: {"value": s, "as_written": s, "evidence": [{"capture": "c", "quote": s}]}
    rec = {"name": f("Sample Route"), "protection": {"style": [], "fixed_gear": [], "belays": [f("Belay on two bolts")], "own_gear": [f("Micro friends are very useful here")]}}
    old = {"route": "Sample Route", "validated": True, "statements": {"style": [], "fixed_gear": [], "belays": ["Belay on two bolts"]}}
    m = P.score(old, {"records": [rec]})
    assert m["statements"] == 1.0 and m["no_invented"] == 1.0                     # gold that never asked the question is not judged on it
    new = {**old, "statements": {**old["statements"], "own_gear": ["Micro friends are very useful here"]}}
    assert P.score(new, {"records": [rec]})["statements"] == 1.0
    none = {**old, "statements": {**old["statements"], "own_gear": []}}
    assert P.score(none, {"records": [rec]})["no_invented"] < 1.0                # a person said the page has none: the agent's one is invented


# ---- defects a review found on 2026-12-09, each with the input that showed it

def test_a_number_quoted_from_outside_its_ways_passage_rejects_the_descent():
    wrong = [WAYS[0], dict(WAYS[2], abseil_count={"value": 2, "quote": "en 2 rappels dans la voie"})]   # the walk-off given the abseil count
    rec, problems = native(route(methods=wrong))
    assert rec["descent"] is None and any("cannot be tied to this way" in p for p in problems)


def test_one_way_with_numbers_on_both_levels_is_rejected():
    rec, problems = native(route(methods=[WAYS[1]], abseil_count={"value": 2, "quote": "en 2 rappels dans la voie"}))
    assert rec["descent"] is None and any("both for the descent and for its one way" in p for p in problems)


def test_an_abseil_on_the_route_is_not_a_descent_field_and_its_pitch_must_be_named():
    from research.stages import review
    assert not review.is_descent("abseils_on_route.1") and not review.is_descent("retreat.1")
    assert review.is_descent("descent.abseil.1.length") and review.is_descent("descent.methods.1")
    r = route(methods=WAYS)
    r["abseils_on_route"][0]["pitch"] = 8            # "8" is in the quote, but as a length, not as a pitch
    ck = extract.Checker(PAGE, "cap-1", [])
    rec, _ = extract.to_native(r, ck, source="test", url="https://example.org/x", language="en")
    assert "pitch" not in rec["abseils_on_route"][0] and any("does not name pitch 8" in n for n in ck.notes)


def test_a_ways_numbers_reach_review_the_safety_check_and_the_published_value():
    from research.stages import publish, review
    rec, _ = native(route(methods=WAYS))
    c = normalise._candidate("k", "descent.methods.2", "stated", rec["descent"]["methods"][1], "en", {})
    assert review.candidate_view(0, c)["numbers"] == c["numbers"]
    picked = review._from_candidate({"candidates": [c]}, 0, "descent.methods.2")
    assert picked["numbers"] == c["numbers"]
    subs = [p for p, _ in verify.leaves(c["original"])]
    assert subs == ["", "abseil_count", "abseils[1].length"]
    assert verify.path_for_meaning("descent.methods.2", None, "abseil_count") == "descent.methods[1].abseil_count"
    actor = {"kind": "human", "name": "t"}
    out = publish._curated_field({"values": [{**picked, "source_check": None}], "choice": "pick", "actor": actor, "at": "2026-12-09T00:00:00+00:00"},
                                 "descent.methods.2", {})
    assert out["values"][0]["numbers"] == c["numbers"]
    from research.core import schemas
    allowed = schemas.schema("curated-record")["$defs"]["attributed_value"]["properties"]
    assert set(out["values"][0]) <= set(allowed)          # the published value may keep its numbers


def test_a_ways_own_rope_sentence_is_read_for_the_ropes_needed():
    page = "Sample Route\nDescent: abseil the route. Take two 60 m ropes for the single abseil. Or walk off left."
    ck = extract.Checker(page, "cap-1", [])
    r = {"name": {"value": "Sample Route", "quote": "Sample Route"},
         "descent": {"methods": [{"value": "abseil the route", "quote": "abseil the route. Take two 60 m ropes for the single abseil.",
                                  "rope_length": {"value": 60, "unit": "m", "quote": "Take two 60 m ropes for the single abseil."}},
                                 {"value": "walk off left", "quote": "Or walk off left."}],
                     "stations": [], "text": None, "steps": [], "abseil_count": None, "abseils": [], "rope_length": None, "pictures": [], "map_features": []}}
    rec, problems = extract.to_native(r, ck, source="test", url="https://example.org/x", language="en")
    assert not problems and rec["ropes"] and rec["ropes"][0]["value"].startswith("Take two 60 m ropes")


def test_two_ways_that_quote_the_same_sentence_are_paired_by_their_words():
    whole = "Descent: en 2 rappels dans la voie, ou en un rappel de 50 m."
    ways = [dict(WAYS[0], quote=whole), dict(WAYS[1], quote=whole), WAYS[2]]
    rec, problems = native(route(methods=ways))
    assert not problems
    m = S.score(expected(ways=GOLD_WAYS), {"records": [rec]})
    assert m["ways_found"] == 1.0 and m["way_numbers"] == 1.0 and m["hard_fail"] is False


def test_an_unbacked_number_inside_a_way_is_a_hard_fail():
    rec, _ = native(route(methods=WAYS))
    rec["descent"]["methods"][0]["abseil_count"]["evidence"] = []
    assert S.score(expected(), {"records": [rec]})["hard_fail"] is True


def test_without_a_list_of_ways_the_numbers_go_to_a_person_and_their_verdict_counts():
    rec, _ = native(route(methods=WAYS))
    e = expected()
    m = S.score(e, {"records": [rec]})
    assert m["ways_not_judged"] == 1.0 and m["hard_fail"] is False
    ds = [d for d in S.disputes(e, {"records": [rec]}) if d["fact"].startswith("way ")]
    assert len(ds) == 3                                   # count of way 1; count and abseil 1 of way 2
    key = lambda d: (S.norm("Sample Route"), d["fact"])
    agreed = S.amend(e, {key(d): {"verdict": "agent_right", "got": d["got"]} for d in ds})
    assert {w["words"]: (w["abseil_count"], w["abseils"]) for w in agreed["ways"]} == \
        {"en 2 rappels dans la voie": (2, {}), "en un rappel de 50 m": (1, {"1": 50.0})}
    m = S.score(agreed, {"records": [rec]})
    assert m["way_numbers"] == 1.0 and m["hard_fail"] is False and "ways_not_judged" not in m
    silenced = S.amend(e, {key(d): {"verdict": "leave_out", "got": d["got"]} for d in ds})
    assert "ways_not_judged" not in S.score(silenced, {"records": [rec]})


def test_gold_numbers_typed_with_a_unit_are_read():
    from research.agents import gold_topics
    assert gold_topics._int("60 m") == 60 and gold_topics._int("30m") == 30 and gold_topics._int("x") is None


def test_a_way_in_given_as_a_whole_paragraph_stands_when_it_is_on_the_page():
    ck = extract.Checker(APAGE, "cap-1", [])
    long = [{"value": "From the valley car park allow 3 hours 30 by the marked path.", "quote": "From the valley car park"},
            {"value": "From the Sample Hut it takes a quarter of an hour", "quote": "From the Sample Hut it is 15 minutes"}]
    sec = ck.section(approach(ways=long), "approach")
    assert [w["value"] for w in sec["ways"]] == ["From the valley car park allow 3 hours 30 by the marked path."]   # the reworded one is dropped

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

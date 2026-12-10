"""Roster radius: the crags a build trims for lying outside the circle are listed nearest first
(at most 30) and the widening suggestion is plain arithmetic. No network."""
from research.core import store
from research.stages import roster


def c(name, km, routes, source="ukc"):
    return {"name": name, "source": source, "distance_km": km, "routes": routes}


def test_list_is_nearest_first_rounded_and_limited():
    found = [c(f"Crag {i:02d}", 26 + i * 0.37, i) for i in range(40)]
    out = roster.outside_list(list(reversed(found)))
    assert len(out) == 30
    assert [o["distance_km"] for o in out] == sorted(o["distance_km"] for o in out)
    assert out[0] == {"name": "Crag 00", "source": "ukc", "distance_km": 26.0, "routes": 0}
    assert out[1]["distance_km"] == 26.4


def test_list_merges_the_same_crag_seen_twice():
    out = roster.outside_list([c("A", 30.04, 3), c("A", 30.04, 3), c("A", 30.04, 3, "thecrag")])
    assert [(o["source"], o["distance_km"]) for o in out] == [("thecrag", 30.0), ("ukc", 30.0)]


def test_suggestion_rounds_up_to_next_5_km_and_counts_what_falls_inside():
    out = roster.outside_list([c("Near", 29.9, 3), c("Mid", 30.0, 2), c("Far", 30.1, 9), c("Empty", 26.0, 0)])
    # the nearest crag WITH routes is at 29.9 -> 30 km; Empty (26) and Mid (30.0) are inside, Far is not
    assert roster.widen_suggestion(out) == {"radius_km": 30, "crags": 3, "routes": 5}


def test_suggestion_on_an_exact_multiple_stays_there():
    assert roster.widen_suggestion([c("A", 35.0, 4)]) == {"radius_km": 35, "crags": 1, "routes": 4}


def test_no_suggestion_without_routes_or_crags():
    assert roster.widen_suggestion([]) is None
    assert roster.widen_suggestion([c("A", 27.0, 0)]) is None


def test_outside_action_reads_the_sibling_file_and_survives_its_absence():
    rid = "italy/veneto/tre-cime-di-lavaredo-1d82"
    assert roster.outside({"kind": "human", "name": "t"}, rid)["suggestion"] is None
    rows = roster.outside_list([c("Punta Jacu Ruju", 29.9, 4), c("Other", 27.2, 1)])
    store.write_json(f"{roster._p(rid)}/roster-outside.json", {"research_id": rid, "radius_km": 25, "outside": rows})
    got = roster.outside({"kind": "human", "name": "t"}, rid)
    assert got["radius_km"] == 25 and [o["name"] for o in got["outside"]] == ["Other", "Punta Jacu Ruju"]
    assert got["suggestion"] == {"radius_km": 30, "crags": 2, "routes": 5}

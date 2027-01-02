"""Disputed test answers: a value the gold does not hold is listed with the page's words,
only a person judges it, the verdict changes the gold and a stored run is scored again."""
import json

import pytest

from research import evaldisputes as D
from research.core import actions, evalkit, store
from research.core.actions import ActionError, PermissionDenied
from research.tests.conftest import AGENT, HUMAN

TEXT = "Voie Test, 6a. L1 5c. L2 6a. La longueur suivante en III+ puis le sommet. Descente en 3 rappels (30 m, 20 m, puis 50 m)."


def _pitch(n, grade, quote):
    return {"number": n, "grade": {"value": {"value": grade, "system": None}, "evidence": [{"quote": quote}]}}


RECORD = {"name": {"value": "Voie Test"}, "grade": {"value": {"value": "6a", "original": "6a"}, "evidence": [{"quote": "Voie Test, 6a"}]},
          "pitches": [_pitch(1, "5c", "L1 5c"), _pitch(2, "6a", "L2 6a"), _pitch(3, "III+", "La longueur suivante en III+")],
          "descent": {"abseil_count": {"value": 3, "evidence": [{"quote": "Descente en 3 rappels"}]}}}


@pytest.fixture
def runs():
    item = {"id": "p-1", "source": "site", "kind": "database", "domain": "site.org",
            "input": {"url": "https://site.org/p-1", "text": TEXT}}
    ext = {**item, "expected": {"routes": [{"name": "Voie Test", "grade": "6a", "length_m": None, "pitches": None,
                                            "pitch_grades": {"1": "5c", "2": "6a"}}]}}
    des = {**item, "expected": {"route": "Voie Test", "stated": True, "section": "Descente en 3 rappels (30 m, 20 m, puis 50 m).",
                                "validated": True, "abseil_count": None, "rope_length_m": None, "abseils": {}}}
    for fam, it in (("routes", ext), ("descent", des)):
        store.write_bytes(f"_gold/{fam}/items.jsonl", (json.dumps(it) + "\n").encode())
        store.write_json(f"_gold/{fam}/split.json", {"dev": [], "test": ["p-1"]})
    for agent, it in (("grades", ext), ("sizes", ext), ("descent", des)):
        row = {"id": "p-1", "expected": it["expected"], "output": {"records": [RECORD]}, "metrics": {}, "hard_fail": False, "error": None}
        store.write_bytes(f"_evals/{agent}/2026-01-02-haiku-test.items.jsonl", (json.dumps(row) + "\n").encode())
    return {"pitch": "routes|p-1|voie test|pitch_grade:3", "abseils": "descent|p-1|voie test|abseil_count"}


def test_a_value_the_gold_lacks_is_listed_with_the_words_around_it(runs):
    hidden = actions.dispatch("disputes.list", AGENT)
    assert hidden["waiting"] == 2 and len(hidden["cases"]) == 2           # held-back pages: an agent gets the counts only
    assert all(set(c) == {"agent", "split", "source", "run", "decided", "hidden"} for c in hidden["cases"])
    assert "III+" not in json.dumps(hidden) and "Voie Test" not in json.dumps(hidden)
    L = actions.dispatch("disputes.list", HUMAN)
    by = {c["key"]: c for c in L["cases"]}
    assert set(by) == set(runs.values()) and L["waiting"] == 2
    assert L["by_agent"] == {"grades": {"waiting": 1, "decided": 0}, "sizes": {"waiting": 0, "decided": 0},
                             "descent": {"waiting": 1, "decided": 0}, "picture": {"waiting": 0, "decided": 0}}
    c = by[runs["pitch"]]
    assert (c["agent"], c["split"], c["what"], c["gold"], c["got"]) == ("grades", "test", "grade of pitch 3", None, "iii+")
    assert c["passage"]["quote"] == "La longueur suivante en III+" and c["passage"]["before"].endswith("L2 6a. ")
    assert c["url"] == "https://site.org/p-1" and c["decision"] is None
    d = by[runs["abseils"]]
    assert (d["what"], d["gold"], d["got"]) == ("number of abseils", None, 3) and d["section"].startswith("Descente en 3 rappels")


def test_only_a_person_judges_and_leaving_out_needs_a_reason(runs):
    with pytest.raises(PermissionDenied):
        actions.dispatch("disputes.decide", AGENT, key=runs["pitch"], verdict="agent_right")
    with pytest.raises(ActionError, match="arguable"):
        actions.dispatch("disputes.decide", HUMAN, key=runs["pitch"], verdict="leave_out")
    with pytest.raises(ActionError, match="no such case"):
        actions.dispatch("disputes.decide", HUMAN, key="routes|p-1|voie test|pitch_grade:9", verdict="gold_right")
    assert len(D.waiting()) == 2 and not store.exists(D.STORE)


def test_until_judged_a_case_fails_and_a_verdict_changes_the_gold(runs):
    before = D.rescore(("test",))
    assert before["grades test"]["status"] == "fail" and before["descent test"]["status"] == "fail"
    assert any("no_invented" in r for r in before["grades test"]["reasons"])
    assert any("hard fail" in r for r in before["descent test"]["reasons"])

    r = actions.dispatch("disputes.decide", HUMAN, key=runs["pitch"], verdict="agent_right")
    assert r["waiting"] == 1 and r["by"] == "tester" and r["got"] == "iii+"
    gold = evalkit._load("grades", "test", None)[0]["expected"]["routes"][0]
    assert gold["pitch_grades"] == {"1": "5c", "2": "6a", "3": "iii+"}           # a miss in the gold is now a standing check
    assert evalkit._load("grades", "test", None, amend=False)[0]["expected"]["routes"][0]["pitch_grades"] == {"1": "5c", "2": "6a"}
    score = D.scorer("grades").score
    assert score({"routes": [gold]}, {"records": [RECORD]})["no_invented"] == 1.0
    without = {**RECORD, "pitches": RECORD["pitches"][:2]}
    assert score({"routes": [gold]}, {"records": [without]})["pitch_grade"] == pytest.approx(2 / 3)   # a later agent must find it

    actions.dispatch("disputes.decide", HUMAN, key=runs["abseils"], verdict="gold_right", note="the three abseils are another route's")
    after = actions.dispatch("disputes.rescore", AGENT)
    assert not any("no_invented" in r for r in after["grades test"]["reasons"])
    assert any("hard fail" in r for r in after["descent test"]["reasons"])       # the gold stood: still a failure
    L = D.listing()
    assert L["waiting"] == 0 and {c["decision"]["verdict"] for c in L["cases"]} == {"agent_right", "gold_right"}   # kept, with who decided
    assert all(c["decision"]["by"] == "tester" for c in L["cases"])


def test_an_arguable_fact_is_left_out_of_the_scoring(runs):
    actions.dispatch("disputes.decide", HUMAN, key=runs["abseils"], verdict="leave_out", note="two ways down are described")
    gold = evalkit._load("descent", "test", None)[0]["expected"]
    assert gold["unscored"] == ["abseil_count"]
    m = D.scorer("descent").score(gold, {"records": [RECORD]})
    assert m["no_invented"] == 1.0 and not m["hard_fail"]
    assert [c["decision"]["verdict"] for c in D.find("descent")] == ["leave_out"] and D.waiting() == [runs["pitch"]]


def test_the_inbox_flags_the_cases_and_the_rules_screen_holds_them(runs):
    from research import rulebook
    assert rulebook.build()["disputes"]["waiting"] == 2
    from research.stages import brief
    brief.GEOCODER = lambda q: {"name": "Testplace", "display_name": "Testplace", "lat": 46.6, "lon": 12.3, "country": "Italy",
                                "country_code": "it", "region": "Veneto", "address_parts": ["Veneto"], "osm": None}
    rid = actions.dispatch("brief.open", HUMAN, place="Testplace", radius_km=5)["research_id"]
    box = actions.dispatch("inbox.list", AGENT, research_id=rid)
    item = next(i for i in box["waiting_for_human"] if i["kind"] == "test_answers_to_judge")
    assert "Voie" not in json.dumps(item) and "voie" not in json.dumps(item)
    assert item["action"] == "disputes.decide" and item["blocks"] is False and item["count"] == 2


def test_a_descent_the_gold_says_is_not_there_is_shown_in_full(runs):
    """Michel, 2026-12-06: "I don't understand what the agent returned". The card lists it."""
    d = D.scorer("descent")
    gold = {"route": "Voie Test", "stated": False, "validated": False}
    desc = {"methods": [{"value": "3 rappels", "evidence": [{"quote": "Descente en 3 rappels"}]}],
            "abseil_count": {"value": 3, "evidence": [{"quote": "Descente en 3 rappels"}]},
            "rope_length": {"value": {"value": 60, "unit": "m"}, "evidence": [{"quote": "corde de 60 m"}]}}
    case = d.disputes(gold, {"records": [{"name": {"value": "Voie Test"}, "descent": desc}]})[0]
    assert case["fact"] == "stated" and case["returned"] == ["way down: \u201c3 rappels\u201d", "number of abseils: 3", "rope length: 60 m"]


# -- picture answers (2026-12-14): the kinds overlap, so a person says which one a picture is

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64


@pytest.fixture
def pictures(tmp_path):
    rows = []
    for i, (split, gold, got) in enumerate((("dev", "route_photo", "approach_photo"), ("dev", "people", "people"),
                                             ("test", "route_photo", "people"), ("dev", "topo_line", "topo_diagram")), 1):
        p = tmp_path / f"img-{i}.jpg"
        p.write_bytes(JPEG)
        rows.append({"id": f"img-{i}", "split": split, "source": "site", "input": {"image_path": str(p)},
                     "expected": {"kind": gold, "legibility": 3}, "got": got})
    store.write_bytes("_gold/picture/items.jsonl", "".join(json.dumps({k: r[k] for k in ("id", "source", "input", "expected")}) + "\n" for r in rows).encode())
    store.write_json("_gold/picture/split.json", {s: [r["id"] for r in rows if r["split"] == s] for s in ("dev", "test")})
    for s in ("dev", "test"):
        store.write_bytes(f"_evals/picture/2026-01-02-haiku-{s}.items.jsonl", "".join(json.dumps(
            {"id": r["id"], "expected": r["expected"], "output": {"kind": r["got"], "legibility": 3}, "metrics": {}, "hard_fail": False, "error": None}) + "\n"
            for r in rows if r["split"] == s).encode())
    return {"dev": "picture|img-1||kind", "test": "picture|img-3||kind", "topo": "picture|img-4||kind"}


def test_a_picture_whose_kind_differs_is_a_case_and_only_a_person_sees_a_held_back_one(pictures):
    cases = {c["key"]: c for c in D.find("picture")}
    assert set(cases) == set(pictures.values())                      # the picture both agree on is no case
    c = cases[pictures["dev"]]
    assert (c["gold"], c["got"], c["what"], c["picture"]) == ("route_photo", "approach_photo", "kind of picture", True)
    assert "people" in c["choices"]
    assert "image_path" not in json.dumps(c)                          # the path never leaves the server
    # an agent: the tuning picture yes, the held-back one neither listed in full nor shown
    seen = {x.get("key"): x for x in actions.dispatch("disputes.list", AGENT)["cases"]}
    assert pictures["dev"] in seen and pictures["test"] not in seen
    assert actions.dispatch("disputes.picture", AGENT, key=pictures["dev"])["content_type"] == "image/jpeg"
    with pytest.raises(ActionError, match="person only"):
        actions.dispatch("disputes.picture", AGENT, key=pictures["test"])
    assert actions.dispatch("disputes.picture", HUMAN, key=pictures["test"])["base64"]


def test_a_picture_case_says_which_page_the_picture_came_from(pictures, tmp_path, monkeypatch):
    d = tmp_path / "private" / "images"
    d.mkdir(parents=True)
    (d / "items.jsonl").write_text(json.dumps({"id": "img-1", "page": "https://example.org/via", "source": "A blog", "route": "Toix|Via"}) + "\n"
                                   + json.dumps({"id": "img-3", "page": "javascript:x", "source": "B"}) + "\n")
    monkeypatch.setenv("PRIVATE_EVALS", str(tmp_path / "private"))
    assert actions.dispatch("disputes.picture", AGENT, key=pictures["dev"])["from"] == {
        "page": "https://example.org/via", "site": "A blog", "route": "Toix, Via", "caption": None}
    assert actions.dispatch("disputes.picture", HUMAN, key=pictures["test"])["from"]["page"] is None   # only a web address is a link
    monkeypatch.setenv("PRIVATE_EVALS", str(tmp_path / "nowhere"))
    assert actions.dispatch("disputes.picture", AGENT, key=pictures["dev"])["from"] == {}            # the picture still shows
    with pytest.raises(PermissionDenied):
        actions.dispatch("disputes.decide", AGENT, key=pictures["dev"], verdict="agent_right")


def test_a_verdict_on_a_picture_changes_the_gold_it_is_scored_on(pictures):
    score = D.scorer("picture").score
    gold = lambda: {i["id"]: i["expected"] for i in D.amended("picture", evalkit._load("picture", "dev", None, amend=False))}  # noqa: E731
    assert score(gold()["img-1"], {"kind": "approach_photo"})["accuracy"] == 0.0
    actions.dispatch("disputes.decide", HUMAN, key=pictures["dev"], verdict="agent_right")
    assert gold()["img-1"]["kind"] == "approach_photo"
    assert score(gold()["img-1"], {"kind": "approach_photo"})["accuracy"] == 1.0
    # both fit: the picture no longer counts for or against the kind
    actions.dispatch("disputes.decide", HUMAN, key=pictures["topo"], verdict="leave_out", note="a page with a topo on it")
    m = score(gold()["img-4"], {"kind": "topo_diagram"})
    assert "accuracy" not in m and "topo_recall" not in m
    # neither: the person names the kind, and only a known kind is taken
    with pytest.raises(ActionError, match="must be one of"):
        actions.dispatch("disputes.decide", HUMAN, key=pictures["dev"], verdict="corrected", value="nice view")
    actions.dispatch("disputes.decide", HUMAN, key=pictures["dev"], verdict="corrected", value="people")
    assert gold()["img-1"]["kind"] == "people"
    assert score(gold()["img-1"], {"kind": "approach_photo"})["accuracy"] == 0.0


# -- proposed corrections of the gold (2026-12-28) ---------------------------------------------

def _propose(**p):
    base = {"key": "proposal|routes|p-1|x", "agent": "grades", "family": "routes", "item": "p-1", "route": "Voie Test", "fact": "x",
            "what": "Grade of pitch 2", "now": "6a", "proposed": "not numbered on the page", "words": "La longueur suivante en III+", "why": "by order only"}
    store.write_json("_gold/proposals.json", {"proposals": [{**base, **p}]})
    return {**base, **p}["key"]


def _gold(agent):
    return evalkit._load(agent, "test", None)[0]["expected"]


def test_a_proposed_correction_waits_changes_nothing_and_then_reaches_every_agent_of_that_gold(runs):
    k = _propose(change={"drop_pitch": 2})
    case = next(c for c in actions.dispatch("disputes.list", HUMAN)["cases"] if c["key"] == k)
    assert case["proposal"] and case["passage"]["quote"] == "La longueur suivante en III+" and not case["decision"]
    assert k in D.waiting() and _gold("sizes")["routes"][0]["pitch_grades"] == {"1": "5c", "2": "6a"}
    assert "III+" not in json.dumps(actions.dispatch("disputes.list", AGENT))          # held-back page
    with pytest.raises(PermissionDenied):
        actions.dispatch("disputes.decide", AGENT, key=k, verdict="agent_right")
    with pytest.raises(ActionError):
        actions.dispatch("disputes.decide", HUMAN, key=k, verdict="leave_out", note="long enough")
    before = evalkit.judge_version("sizes")
    actions.dispatch("disputes.decide", HUMAN, key=k, verdict="gold_right")
    assert _gold("sizes")["routes"][0]["pitch_grades"] == {"1": "5c", "2": "6a"} and k not in D.waiting()
    actions.dispatch("disputes.decide", HUMAN, key=k, verdict="agent_right")
    assert all(_gold(a)["routes"][0]["pitch_grades"] == {"1": "5c"} for a in ("sizes", "grades"))
    assert evalkit.judge_version("sizes") != before                                    # the old test no longer counts
    assert "stated" in _gold("descent") and _gold("descent")["stated"] is True         # other gold untouched


@pytest.mark.parametrize("change,want", [
    ({"height": ["climbing_start_elevation", 3100]}, {"heights_m": {"climbing_start_elevation": 3100}}),
    ({"grade_part": ["obligatory", "6a"]}, {"grade_parts": {"obligatory": "6a"}}),
    ({"rename": "Voie Test / Test"}, {"name": "Voie Test / Test"}),
    ({"leave_out": "pitch_grade:2"}, {"unscored": ["pitch_grade:2"]})])
def test_each_route_change(runs, change, want):
    actions.dispatch("disputes.decide", HUMAN, key=_propose(change=change), verdict="agent_right")
    g = _gold("grades")["routes"][0]
    assert {k: g[k] for k in want} == want


def test_each_page_change():
    e = {"stated": None, "section": "A", "gear_stated": True, "statements": {"belays": []}, "kind": "topo_line"}
    c = lambda **ch: D._corrected(e, ch, None)                                          # noqa: E731
    assert c(stated=True)["stated"] is True and c(add_passage="B")["section"] == "A\n\nB" and c(gear_not_judged=True)["gear_stated"] is None
    assert c(statement=["fixed_gear", "x"])["statements"] == {"belays": [], "fixed_gear": ["x"]} and c(kind="people")["kind"] == "people"
    assert e["stated"] is None and e["statements"] == {"belays": []}                    # the stored gold is never written


def test_a_record_of_another_route_on_the_page_is_allowed_once_a_person_says_so(runs):
    other = {"name": {"value": "Voisine"}}
    out = {"records": [RECORD, other]}
    assert D.scorer("grades").score(_gold("grades"), out)["spurious_routes"] == 1
    actions.dispatch("disputes.decide", HUMAN, key=_propose(change={"also_route": "Voisine"}), verdict="agent_right")
    m = D.scorer("grades").score(_gold("grades"), out)
    assert m["spurious_routes"] == 0 and D.scorer("grades").score(_gold("grades"), {"records": [RECORD]})["name"] == 1


def test_a_picture_whose_own_file_is_elsewhere_is_shown_from_its_copy(pictures, monkeypatch):
    case = next(c for c in D.listing()["cases"] if c["picture"])
    path = D.picture_path(case)
    store.write_bytes(D.shown_key(case["item"], path.suffix), path.read_bytes())
    want = D.picture_bytes(case["key"], human=True)["base64"]
    path.rename(path.with_name("moved"))
    assert D.picture_bytes(case["key"], human=True)["base64"] == want


# -- English under the words of a card (2027-01-01) ------------------------------------------

def _say(language, fields):
    return {f["id"]: "EN: " + f["text"] for f in fields}


def test_a_card_in_another_language_gets_english_under_the_original(runs):
    by = {c["key"]: c for c in D.listing()["cases"]}
    assert by[runs["pitch"]]["english"] == {"language": "fr", "quote": None, "around": None, "returned": [], "check": [], "ready": False}
    assert sum(D.translate(_say).values()) >= 2
    c = {c["key"]: c for c in D.listing()["cases"]}[runs["pitch"]]              # the listing sees the new translations
    assert c["english"]["ready"] and c["english"]["quote"] == "EN: La longueur suivante en III+"
    assert c["passage"] == by[runs["pitch"]]["passage"] and c["quote"] == by[runs["pitch"]]["quote"]      # the original is untouched
    assert D.translate(lambda *a: pytest.fail("already made")) == {"fr": 0}
    hidden = json.dumps(actions.dispatch("disputes.list", AGENT))
    assert "EN: " not in hidden and "english" not in hidden                       # a held-back page stays hidden from agents


def test_a_translation_that_changes_a_descent_number_says_so(runs):
    D.translate(lambda lang, fs: {f["id"]: f["text"].replace("Descente en 3 rappels", "Descent in 2 abseils") for f in fs})
    c = next(c for c in D.listing()["cases"] if c["key"] == runs["abseils"])
    assert any("3" in x for x in c["english"]["check"])


def test_the_words_to_translate_have_no_addresses_and_no_half_words():
    p = {"before": ("x" * 3 + " [Dülfer](https://a.b/c) ").ljust(D.AROUND, "y")[:D.AROUND - 1] + " ", "quote": "die nur einmal", "after": " und"}
    assert D._readable(p).startswith("Dülfer ") and "https" not in D._readable(p) and D._readable(p).endswith("die nur einmal und")


def test_english_and_italian_cards_are_left_as_they_are():
    case = {"passage": None, "section": "Dalla sosta si scende con una doppia per la via e poi il sentiero.", "returned": None}
    assert D._foreign(case, None) == {}

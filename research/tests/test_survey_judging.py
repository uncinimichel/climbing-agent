"""The survey agent's judging test: recorded calls are rebuilt, asked once, and scored per result."""
import json

from research.agents.survey import judging
from research.core import store

RID = "nowhere/region/testcrag-0000"
PRE = f"research/{RID}"


def seed(n=45):
    store.write_json(f"{PRE}/brief.json", {"place": {"query": "Testcrag", "name": "Testcrag", "region": None, "country": None,
                                                     "country_code": None, "lat": None, "lon": None}, "languages": ["en"]})
    rows = [{"url": f"https://s{i}.example/p", "title": f"T{i}", "snippet": ""} for i in range(n)]
    store.write_json(f"{PRE}/capture/search/a.results.json", {"results": rows[:30]})
    store.write_json(f"{PRE}/capture/search/b.results.json", {"results": rows[20:]})
    store.write_json(f"{PRE}/survey/survey-1.json", {"judged": [], "searches": [
        {"lang": "en", "lens": "crags", "query": "q1", "capture": f"{PRE}/capture/search/a.txt"},
        {"lang": "en", "lens": "topos", "query": "q2", "capture": f"{PRE}/capture/search/b.txt"}]})


def test_calls_are_rebuilt_as_the_stage_made_them():
    seed()
    calls = judging.recorded_calls(RID, judging.fullest_report(RID))
    assert [len(c["input"]["results"]) for c in calls] == [40, 5]        # one row per page, JUDGE_CHUNK at a time
    assert calls[0]["input"]["max_extra_searches"] == 0


def test_a_label_is_a_persons_and_survives_a_rebuild():
    seed(4)
    judging.write_calls([RID])
    key = f"{judging.OUT}/sheets/testcrag-0000.json"
    doc = store.read_json(key)
    for r, (label, suggested) in zip(doc["rows"], [("keep", None), (None, "drop"), ("either", "keep"), ("drop", "keep")]):
        r.update(label=label, suggested=suggested)
    store.write_json(key, doc)
    judging.write_calls([RID])
    assert [i["expected"]["label"] for i in judging.items()] == ["keep", "drop"]
    assert [i["expected"]["label"] for i in judging.items(suggested=True)] == ["keep", "drop", "drop"]


def test_one_call_serves_all_items_without_a_search_tool():
    seed(3)
    judging.write_calls([RID])
    asked = []

    def call(prompt, model, tools):
        asked.append(tools)
        return json.dumps({"leads": [{"url": "https://s0.example/p", "title": "T0", "keep": True, "kind": "website",
                                      "language": "en", "topic": "crags_routes", "reason": "r"}]})
    fn = judging.answerer(call)
    cid = "testcrag-0000-en-1"
    assert fn({"call": cid, "url": "https://s0.example/p"}) == {"keep": True, "judged": True}
    assert fn({"call": cid, "url": "https://s1.example/p"}) == {"keep": False, "judged": False}
    assert asked == [[]]


def test_score_reports_each_mark_only_where_it_applies():
    assert judging.score({"label": "keep"}, {"keep": True}) == {"recall": 1.0, "precision": 1.0}
    assert judging.score({"label": "keep"}, {"keep": False}) == {"recall": 0.0}
    assert judging.score({"label": "drop"}, {"keep": True}) == {"precision": 0.0}
    assert judging.score({"label": "drop"}, {"keep": False}) == {}

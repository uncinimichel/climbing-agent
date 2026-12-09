"""The source coverage check: an open search compared with what the app already has."""
import json

import pytest

from research.core import actions, store
from research.stages import sourcecheck as sc
from research.tests.conftest import AGENT, HUMAN

RID = "italy/veneto/cover-crag-ab12"
P = f"research/{RID}"
ROUTE = "tower/yellow-edge"


@pytest.fixture
def place(monkeypatch):
    store.write_json(f"{P}/brief.json", {"research_id": RID, "place": {"name": "Sample Towers"}, "languages": ["it", "en"]})
    store.write_json(f"{P}/roster.json", {"crags": [{"id": "tower", "name": "Sample Tower", "routes": [
        {"id": ROUTE, "name": "Spigolo Giallo", "search": True}]}]})
    store.write_json(f"{P}/leads.json", {"leads": [
        {"id": "L-1", "kind": "website", "url": "https://www.site-a.example/spigolo-giallo/", "notes": None},
        {"id": "L-2", "kind": "database", "url": "https://db.example/", "notes": None}]})
    store.write_json(f"{P}/capture/search/abc.results.json", {"results": [{"url": "http://site-b.example/report?id=7"}]})
    reply = {"names_searched": ["Spigolo Giallo", "Gelbe Kante"], "queries": ["q1"], "pages": [
        {"url": "https://site-a.example/spigolo-giallo", "title": "A", "kind": "route page", "language": "it"},
        {"url": "https://www.site-b.example/report?id=7", "title": "B", "kind": "trip report"},
        {"url": "https://db.example/route/9", "title": "C", "kind": "logbook"},
        {"url": "https://new.example/gelbe-kante", "title": "D", "kind": "trip report"},
        {"url": "https://new.example/gelbe-kante/", "title": "D again"},
        {"url": "not an address", "title": "E"}]}
    monkeypatch.setattr(sc, "AGENT_CALL", lambda prompt, model, tools: json.dumps(reply))


def test_each_reported_page_is_compared_with_what_the_app_has(place):
    out = sc.run(RID, log=lambda *_: None)
    doc = sc.newest(RID)
    r = doc["routes"][0]
    assert [(p["title"], p["app"]) for p in r["pages"]] == [("A", "lead"), ("B", "returned"), ("C", "database"), ("D", "missed")]
    assert r["names_new"] == ["Gelbe Kante"]                 # a name the app does not search under
    assert out["total"] == {"pages": 4, "lead": 1, "returned": 1, "database": 1, "missed": 1, "missed_unjudged": 1,
                            "missed_useful": 0, "dropped": 0, "had": 0.75, "kept_as_lead": 0.25}
    assert "Gelbe Kante" in store.read_bytes(out["report"]).decode()


def test_only_a_person_judges_a_miss_and_a_page_thrown_out_leaves_the_count(place):
    sc.run(RID, log=lambda *_: None)
    args = {"research_id": RID, "route": ROUTE, "url": "https://new.example/gelbe-kante", "verdict": "not_useful"}
    assert not actions.allowed("sources.check_judge", AGENT)
    with pytest.raises(actions.PermissionDenied):
        sc.check_judge(AGENT, **args)
    with pytest.raises(actions.ActionError):
        sc.check_judge(HUMAN, **{**args, "url": "https://nowhere.example/x"})
    assert sc.check_judge(HUMAN, **args)["marks"]["had"] == 1.0
    got = sc.check_get(AGENT, RID)
    assert got["marks"]["total"]["dropped"] == 1 and got["routes"][0]["pages"][3]["verdict"]["verdict"] == "not_useful"
    assert sc.check_judge(HUMAN, **{**args, "verdict": "useful"})["marks"]["missed_useful"] == 1


def test_a_route_that_fails_does_not_lose_the_report(place, monkeypatch):
    def boom(*a):
        raise RuntimeError("no reply")
    monkeypatch.setattr(sc, "AGENT_CALL", boom)
    out = sc.run(RID, log=lambda *_: None)
    assert out["total"]["pages"] == 0 and sc.newest(RID)["errors"][0]["route"] == ROUTE

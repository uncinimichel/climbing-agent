"""The search-options experiment: pooling, the judge's discard, and the marks."""
import json

from research import search_options as so
from research.core import store

RID = "italy/veneto/opt-crag-ab12"
P = f"research/{RID}"
ROUTE = "tower/yellow-edge"


def test_options_are_pooled_judged_and_scored(monkeypatch):
    store.write_json(f"{P}/brief.json", {"place": {"name": "Sample Towers"}, "languages": ["it"]})
    store.write_json(f"{P}/roster.json", {"crags": [{"id": "tower", "name": "Sample Tower", "routes": [{"id": ROUTE, "name": "Spigolo Giallo", "search": True}]}]})
    store.write_json(f"{P}/leads.json", {"leads": [{"url": "https://a.example/giallo", "title": "Spigolo Giallo", "kind": "website"},
                                                   {"url": "https://a.example/hut", "title": "A hut", "kind": "website"}]})

    def call(prompt, model, tools):
        if "Verdicts:" in prompt:
            rows = [l for l in prompt.splitlines() if l[:1].isdigit() and ". " in l[:4]]
            return json.dumps([{"n": i, "verdict": "other" if "shop" in l else "route"} for i, l in enumerate(rows, 1)])
        return json.dumps({"names_searched": ["Gelbe Kante"], "queries": ["q1", "q2"], "pages": [
            {"url": "https://www.a.example/giallo/", "title": "Spigolo Giallo"}, {"url": "https://b.example/gelbe-kante", "title": "Gelbe Kante"},
            {"url": "https://c.example/shop", "title": "shop"}]})
    monkeypatch.setattr(so, "CALL", call)
    doc = so.run_route(RID, ROUTE, ("o1",))
    assert sorted(p["key"] for p in doc["pages"]) == ["a.example/giallo", "b.example/gelbe-kante", "c.example/shop"]   # the hut never reaches the judge
    m = so.marks(doc, ("o1",))
    assert m["pool"]["route"] == 2 and m["pool"]["other"] == 1
    assert m["o1"]["route"] == 2 and m["o1"]["only_this"] == 1 and m["o1"]["searches"] == 2
    assert m["o5"]["route"] == 1 and m["o5"]["share"] == 0.5
    calls = []
    monkeypatch.setattr(so, "CALL", lambda *a: calls.append(a) or "{}")
    so.run_route(RID, ROUTE, ("o1",))
    assert not calls                                            # nothing on disk is asked again

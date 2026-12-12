"""Site labels: the list merges leads, route searches and survey reports; the suggestion is
only shown; only a person saves a label."""
import pytest

from research.core import store
from research.core.actions import PermissionDenied
from research.stages import sitelabels

AGENT = {"kind": "agent", "name": "claude"}
HUMAN = {"kind": "human", "name": "michel"}
RID = "italy/veneto/tre-cime-di-lavaredo-2e80"
PRE = f"research/{RID}"


REAL_PERMISSION = sitelabels.search.site_permission


@pytest.fixture(autouse=True)
def seeded(monkeypatch):
    monkeypatch.setattr(sitelabels.search, "site_permission", lambda url, **k: {"status": "allowed"})
    store.write_json(f"{PRE}/leads.json", {"leads": [
        {"id": "L-1", "title": "Topo", "url": "https://www.alpha.example/topo"},
        {"id": "L-2", "title": "No url", "url": None}]})
    store.write_json(f"{PRE}/routesearch/a--b/result.json", {"pages": [
        {"url": "https://alpha.example/topo", "title": "Topo", "verdict": "route"},
        {"url": "https://beta.example/1", "title": "B1", "verdict": "route"},
        {"url": "https://beta.example/2", "title": "B2", "verdict": "mentions"},
        {"url": "https://gamma.example/1", "title": "G1", "verdict": "other"},
        {"url": "https://gamma.example/2", "title": "G2", "verdict": "other"},
        {"url": "https://delta.example/1", "title": "D1", "verdict": "mentions"}]})
    store.write_json(f"{PRE}/survey/survey-1.json", {"judged": [
        {"url": "https://epsilon.example/x", "title": "E", "keep": True},
        {"url": "https://zeta.example/x", "title": "Z", "keep": False},
        {"url": "https://gamma.example/2", "title": "G2", "keep": False},
        {"title": "no address", "keep": True}]})


def by_site():
    return {s["site"]: s for s in sitelabels.list_(AGENT, RID)["sites"]}


def test_list_merges_the_three_sources_and_counts():
    got = sitelabels.list_(AGENT, RID)
    s = by_site()
    assert set(s) == {"alpha.example", "beta.example", "gamma.example", "delta.example", "epsilon.example", "zeta.example"}
    assert s["alpha.example"]["pages"] == 1 and s["alpha.example"]["seen_as"]["leads"] == 1 and s["alpha.example"]["seen_as"]["route_pages"] == 1
    assert s["beta.example"]["seen_as"] == {"leads": 0, "route_pages": 1, "mentions_pages": 1, "other_pages": 0, "survey_kept": 0, "survey_junk": 0}
    assert s["gamma.example"]["pages"] == 2 and s["gamma.example"]["seen_as"]["other_pages"] == 2 and s["gamma.example"]["seen_as"]["survey_junk"] == 1
    assert s["epsilon.example"]["seen_as"]["survey_kept"] == 1
    assert s["beta.example"]["examples"][0]["url"] == "https://beta.example/1"   # judged about a route first
    assert s["beta.example"]["permission"] == "allowed"
    assert [x["site"] for x in got["sites"]][:2] == ["beta.example", "gamma.example"]   # most pages, then name
    assert got["totals"] == {"sites": 6, "labelled": 0, "good": 0, "junk": 0, "unsure": 0}


def test_suggestions():
    s = by_site()
    assert [s[k]["suggestion"] for k in ("alpha.example", "beta.example", "epsilon.example")] == ["good"] * 3
    assert s["gamma.example"]["suggestion"] == "junk" and s["gamma.example"]["why"] == "all 2 pages judged not about climbing here"
    assert s["zeta.example"]["suggestion"] == "junk"
    assert s["delta.example"]["suggestion"] == "unsure"
    assert "judged about a route" in s["beta.example"]["why"]


def test_a_permission_failure_does_not_break_the_list(monkeypatch):
    def boom(url, **k):
        raise RuntimeError("robots")
    monkeypatch.setattr(sitelabels.search, "site_permission", boom)
    assert by_site()["beta.example"]["permission"] is None


def test_an_agent_cannot_save_and_nothing_is_written():
    with pytest.raises(PermissionDenied):
        sitelabels.save(AGENT, RID, "beta.example", "good")
    with pytest.raises(PermissionDenied):
        sitelabels.save_many(AGENT, RID, ["beta.example"], "junk")
    assert not store.exists(sitelabels._label_key(RID))


def test_a_human_save_is_stored_replaced_with_history_and_counted():
    r = sitelabels.save(HUMAN, RID, "beta.example", "good", "the main topo site")
    assert r["entry"]["value"] == "good" and r["entry"]["by"] == "michel" and r["totals"]["good"] == 1
    sitelabels.save(HUMAN, RID, "beta.example", "junk")
    doc = store.read_json("_gold/survey/labels/italy--veneto--tre-cime-di-lavaredo-2e80.json")
    e = doc["labels"]["beta.example"]
    assert doc["research_id"] == RID and e["value"] == "junk" and e["history"][0]["value"] == "good" and e["history"][0]["note"] == "the main topo site"
    s = by_site()["beta.example"]
    assert s["label"]["value"] == "junk" and "history" not in s["label"]
    r = sitelabels.save_many(HUMAN, RID, ["gamma.example", "zeta.example", "delta.example"], "junk")
    assert r["totals"] == {"sites": 6, "labelled": 4, "good": 0, "junk": 4, "unsure": 0}
    sitelabels.save(HUMAN, RID, "delta.example", "unsure")
    assert sitelabels.list_(AGENT, RID)["totals"] == {"sites": 6, "labelled": 4, "good": 0, "junk": 3, "unsure": 1}


def test_drawing_the_list_never_goes_to_the_network(monkeypatch):
    """A site that does not answer made the screen wait 15 s on every draw (Oliena 2026-12-12)."""
    from research import search
    monkeypatch.setattr(search, "site_permission", REAL_PERMISSION)
    asked = []
    monkeypatch.setattr(search, "ROBOTS_FETCH", lambda url: asked.append(url) or (None, ""))
    assert by_site()["beta.example"]["permission"] is None      # not read yet: said so, not guessed
    assert asked == []
    assert search.site_permission("https://beta.example/1")["status"] in ("ask_first", "allowed") and asked   # a run still asks

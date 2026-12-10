import pytest

from research.core import actions, store
from research.stages import brief
from research.tests.conftest import AGENT, HUMAN

CORK = {"name": "Fair Head", "display_name": "Fair Head, County Cork, Ireland", "lat": 51.6, "lon": -8.9,
        "country": "Ireland", "country_code": "ie", "region": "County Cork",
        "address_parts": ["County Cork", "Ireland"], "kind": "hamlet", "box_km": None}
ANTRIM = {"name": "Fair Head", "display_name": "Fair Head, Ballycastle, Northern Ireland, United Kingdom",
          "lat": 55.2327, "lon": -6.1495, "country": "United Kingdom", "country_code": "gb",
          "region": "Northern Ireland", "address_parts": ["Northern Ireland", "United Kingdom"],
          "kind": "cliff", "box_km": [2.1, 3.4]}


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    monkeypatch.setattr(brief, "GEOCODER", lambda q: dict(CORK))
    monkeypatch.setattr(brief, "LOOKUP", lambda q, limit=5: [dict(CORK), dict(ANTRIM)][:limit])


def test_lookup_returns_candidates_in_order_with_fields():
    r = brief.lookup_brief(AGENT, place="Fair Head")
    c = r["candidates"]
    assert [x["country_code"] for x in c] == ["ie", "gb"]
    for k in ("name", "display_name", "country", "country_code", "region", "lat", "lon", "kind", "box_km"):
        assert k in c[1]
    assert c[1]["kind"] == "cliff" and c[1]["box_km"] == [2.1, 3.4] and c[1]["region"] == "Northern Ireland"
    assert len(brief.lookup_brief(AGENT, place="Fair Head", limit=1)["candidates"]) == 1


def test_lookup_writes_nothing():
    brief.lookup_brief(HUMAN, place="Fair Head")
    assert brief.list_research(HUMAN)["research"] == []


def test_open_with_point_uses_the_chosen_candidate():
    r = actions.dispatch("brief.open", HUMAN, place="Fair Head", radius_km=6, lat=55.2327, lon=-6.1495,
                         display_name=ANTRIM["display_name"], country_code="GB", country="United Kingdom",
                         region="Northern Ireland")
    p = r["brief"]["place"]
    assert (p["lat"], p["lon"], p["country_code"]) == (55.2327, -6.1495, "gb")
    assert p["display_name"] == ANTRIM["display_name"]
    assert r["research_id"].startswith("united-kingdom/northern-ireland/fair-head-")
    assert r["brief"]["bbox"][0] < 55.2327 < r["brief"]["bbox"][2]


def test_open_without_point_is_unchanged_and_needs_both_coordinates():
    r = actions.dispatch("brief.open", HUMAN, place="Fair Head", radius_km=6)
    assert r["brief"]["place"]["country_code"] == "ie" and r["brief"]["place"]["lat"] == 51.6
    with pytest.raises(Exception):
        actions.dispatch("brief.open", HUMAN, place="Fair Head", radius_km=6, lat=55.2)


def test_archive_takes_a_research_out_of_the_list_and_restore_brings_it_back():
    from research.core import actions, store
    from research.tests.conftest import AGENT, HUMAN
    rid = actions.dispatch("brief.open", HUMAN, place="Tre Cime di Lavaredo", radius_km=6)["research_id"]
    listed = lambda **kw: [r["research_id"] for r in actions.dispatch("research.list", AGENT, **kw)["research"]]
    assert rid in listed()
    actions.dispatch("research.archive", AGENT, research_id=rid, reason="opened by mistake")
    assert rid not in listed() and rid in listed(include_archived=True)
    assert store.exists(f"research/{rid}/brief.json")   # nothing is deleted
    actions.dispatch("research.restore", AGENT, research_id=rid)
    assert rid in listed()

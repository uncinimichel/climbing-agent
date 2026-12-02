"""OSM/Overpass adapter — offline tests against a hand-built Overpass fixture."""
from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path

import pytest

from ingest import schema
from ingest.sources import REGISTRY, osm

FIXTURE = Path(__file__).parent / "fixtures" / "osm_overpass_sample.json"
BBOX = (46.59, 12.26, 46.65, 12.34)


@pytest.fixture
def parsed():
    payload = json.loads(FIXTURE.read_text())
    item = osm.plan(BBOX)[0]
    return osm.parse(item, payload, BBOX)


def _by_name(crags):
    return {c["name"]: c for c in crags}


def test_registered_and_single_item_plan():
    assert REGISTRY["osm"] is osm
    items = osm.plan(BBOX)
    assert len(items) == 1 and items[0]["id"] == "46.59,12.26,46.65,12.34"
    json.dumps(items)  # frontier must round-trip


def test_query_shape():
    q = osm.build_query(BBOX)
    assert "(46.59,12.26,46.65,12.34)" in q
    assert '"sport"="climbing"' in q and "route_bottom" in q
    assert "out center" in q


def test_all_crags_validate(parsed):
    for c in parsed["crags"]:
        assert schema.validate(c) == [], c["name"]
    assert parsed["next"] == []


def test_crags_bbox_and_names(parsed):
    names = set(_by_name(parsed["crags"]))
    assert names == {"Cima Test Nordwand", "Sasso Test", "Unattached OSM routes"}
    # unnamed crag (401) and out-of-box crag (501) are skipped


def test_membership_and_nearest_attachment(parsed):
    crag = _by_name(parsed["crags"])["Cima Test Nordwand"]
    assert crag["source_id"] == "relation/9001"
    assert crag["url"] == "https://www.openstreetmap.org/relation/9001"
    assert crag["rock_type"] is None  # "basaltish" is not a taxonomy code
    routes = {r["name"]: r for r in crag["routes"]}
    # 101 + 201 by membership, 102 by nearest (<300 m); route_bottom 205 deduped
    # into way 102; unnamed 601 skipped
    assert sorted(routes) == ["Comici", "Spigolo Giallo", "Via Dibona"]
    assert routes["Spigolo Giallo"]["source_id"] == "way/102"


def test_route_fields(parsed):
    crag = _by_name(parsed["crags"])["Cima Test Nordwand"]
    routes = {r["name"]: r for r in crag["routes"]}
    comici = routes["Comici"]
    assert comici["grade"] == {"value": "VII", "system": "uiaa"}
    assert comici["length_m"] == 550 and comici["pitches"] == 17
    assert set(comici["disciplines"]) == {"trad", "multi-pitch"}
    dibona = routes["Via Dibona"]
    assert dibona["grade"] == {"value": "IV+", "system": "uiaa"}  # uiaa preferred over french
    assert dibona["bolts_count"] == 3 and dibona["fa"] == "A. Dibona; 1909"
    assert routes["Spigolo Giallo"]["pitches"] is None  # "x" is not a number


def test_natural_feature_crag(parsed):
    sasso = _by_name(parsed["crags"])["Sasso Test"]
    assert sasso["rock_type"] == "dolomite"
    (r,) = sasso["routes"]
    assert r["name"] == "Fessura"
    assert r["grade"] == {"value": "6a", "system": "french"}
    assert r["length_m"] == 30 and r["disciplines"] == ["sport"]


def test_unattached_bucket(parsed):
    bucket = _by_name(parsed["crags"])["Unattached OSM routes"]
    assert bucket["lat"] is None and bucket["lon"] is None
    (r,) = bucket["routes"]
    assert r["name"] == "Lonely Line"
    assert r["grade"] == {"value": "x3", "system": "osm:weird"}
    assert r["length_m"] is None  # "about 40" not guessed


# --- transport politeness ---------------------------------------------------

def _http_error(code):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b""))


def test_retry_then_success(monkeypatch):
    calls = []

    def fake_post(url, query):
        calls.append(url)
        if len(calls) == 1:
            raise _http_error(429)
        return {"elements": []}

    monkeypatch.setattr(osm, "_post", fake_post)
    out = osm._run_query("q", urls=["a", "b"], sleep=lambda s: None)
    assert calls == ["a", "a"] and out["_endpoint"] == "a"


def test_attempts_capped_across_mirrors(monkeypatch):
    calls = []

    def fake_post(url, query):
        calls.append(url)
        raise _http_error(504)

    monkeypatch.setattr(osm, "_post", fake_post)
    with pytest.raises(RuntimeError, match="unavailable"):
        osm._run_query("q", urls=["a", "b", "c"], sleep=lambda s: None)
    assert len(calls) == osm.MAX_ATTEMPTS == 4
    assert calls == ["a", "a", "a", "b"]


def test_non_retryable_moves_to_next_mirror(monkeypatch):
    calls = []

    def fake_post(url, query):
        calls.append(url)
        if url == "a":
            raise _http_error(400)
        return {"elements": []}

    monkeypatch.setattr(osm, "_post", fake_post)
    assert osm._run_query("q", urls=["a", "b"], sleep=lambda s: None)["_endpoint"] == "b"
    assert calls == ["a", "b"]


def test_env_mirrors(monkeypatch):
    monkeypatch.setenv("OVERPASS_URLS", "https://x/api, https://y/api")
    assert osm.overpass_urls() == ["https://x/api", "https://y/api"]
    monkeypatch.delenv("OVERPASS_URLS")
    assert len(osm.overpass_urls()) == 3

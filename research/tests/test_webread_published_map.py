"""web.published_map: every drafted or published route of a research, for the Published screen."""
import pytest

from research.core import actions, store
from research.tests.conftest import AGENT, HUMAN

RID = "italy/veneto/tre-cime-ab12"
P = f"research/{RID}"


def _cf(value, **extra):
    return {"values": [{"value": value, "attribution": {"kind": "source", "record": f"{P}/extract/s/x.json",
                                                         "evidence": [{"capture": f"{P}/capture/s/a.json", "quote": str(value)}]},
                        **extra}], "decision": "accepted", "decided_by": HUMAN, "decided_at": "t"}


def _record(crag, route, name, research_id=RID, **fields):
    key = f"record/italy/veneto/{crag}/{route}.json"
    store.write_json(key, {"key": key, "version": 1, "research_id": research_id, "legacy": False,
                           "fields": {"name": _cf(name), **fields}, "pitches": [], "map_features": [],
                           "pictures": [], "private_evidence": [], "published_by": HUMAN, "published_at": "t",
                           "derived_from": []})
    store.write_json(f"record/italy/veneto/{crag}/versions/{route}-1.json", {"version": 1})


def _draft(crag, route, name, crag_name):
    store.write_json(f"{P}/draft/{crag}/{route}.json", {"research_id": RID, "crag": crag_name, "route": name,
                                                       "fields": {}, "pitches": []})


def _seed():
    store.write_json(f"{P}/brief.json", {"research_id": RID, "place": {"name": "Tre Cime"}, "radius_km": 5})
    store.write_json(f"{P}/roster.json", {"research_id": RID, "crags": [
        {"id": "cima-grande", "name": "Cima Grande", "other_names": [], "lat": 46.61, "lon": 12.30, "routes": []},
        {"id": "nowhere", "name": "Cima Ovest", "other_names": [], "lat": None, "lon": None, "routes": []}]})
    _draft("cima-grande", "comici", "Via Comici", "Cima Grande")
    _draft("cima-grande", "dibona", "Spigolo Dibona", "Cima Grande")
    _draft("cima-ovest", "cassin", "Via Cassin", "Cima Ovest")
    _record("cima-grande", "comici", "Via Comici",
            grade=_cf({"value": "VII", "system": "uiaa", "original": "VII", "parts": {}}, original="VII"),
            length=_cf(550, original="circa 550 m", approximate=True))
    _record("cima-grande", "comici-a1b2c3", "Via Comici")
    _record("unknown-crag", "spigolo", "Spigolo Giallo")
    _record("cima-piccola", "other", "Elsewhere", research_id="italy/veneto/other-cd34")


def call(actor=HUMAN, **kw):
    return actions.dispatch("web.published_map", actor, research_id=RID, **kw)


def test_rows_positions_and_published_state():
    _seed()
    got = call()
    rows = {(r["crag"], r["route"]): r for r in got["routes"]}
    assert set(rows) == {("cima-grande", "comici"), ("cima-grande", "dibona"), ("cima-ovest", "cassin"),
                         ("cima-grande", "comici-a1b2c3"), ("unknown-crag", "spigolo")}
    c = rows[("cima-grande", "comici")]
    assert c["published"]["version"] == 1 and c["has_draft"] is True
    assert c["position"]["lat"] == 46.61 and c["position"]["from"] == "roster"
    assert (c["grade"], c["grade_system"], c["length_m"], c["length_approximate"]) == ("VII", "uiaa", 550, True)
    assert c["climb"]["card"]["geoLocation"]["of"] == "crag"
    d = rows[("cima-grande", "dibona")]
    assert d["published"] is None and d["climb"] is None and d["name"] == "Spigolo Dibona"
    assert d["position"]["lat"] == 46.61
    # matched on the roster name's slug only when it is exact; a crag with no point has none
    assert rows[("cima-ovest", "cassin")]["position"] is None
    assert "no position" in rows[("cima-ovest", "cassin")]["flags"]
    assert rows[("unknown-crag", "spigolo")]["has_draft"] is False
    assert {"crag not known", "no position"} <= set(rows[("unknown-crag", "spigolo")]["flags"])
    assert got["counts"] == {"routes": 5, "published": 3, "with_position": 3, "published_current": 0,
                             "published_out_of_date": 0, "published_left_behind": 2, "published_not_known": 1}
    # out of date marks (outofdate.py): no fingerprint reads not known, no draft reads left behind
    assert c["currency"]["state"] == "not_known" and c["climb"]["currency"]["state"] == "not_known"
    assert rows[("unknown-crag", "spigolo")]["currency"]["state"] == "left_behind"


def test_oddities_are_flagged_not_hidden():
    _seed()
    rows = {(r["crag"], r["route"]): r for r in call(AGENT)["routes"]}
    dup = rows[("cima-grande", "comici-a1b2c3")]
    assert "slug has a hash suffix" in dup["flags"] and "possible duplicate" in dup["flags"]
    assert dup["possible_duplicate_of"] == ["comici"]
    assert rows[("cima-grande", "comici")]["possible_duplicate_of"] == ["comici-a1b2c3"]
    store.write_json(f"{P}/draft/cima-grandi/x.json", {"crag": "Cima Grandi", "route": "X", "fields": {}, "pitches": []})
    assert ["cima-grande", "cima-grandi"] in call()["similar_crags"]


def test_other_researches_records_are_left_out_and_nothing_is_written():
    _seed()
    before = set(store.list_keys(""))
    got = call()
    assert all(r["route"] != "other" for r in got["routes"])
    assert set(store.list_keys("")) - {f"{P}/log.jsonl"} == before - {f"{P}/log.jsonl"}


def test_unknown_research():
    with pytest.raises(LookupError):
        actions.dispatch("web.published_map", HUMAN, research_id="italy/veneto/nowhere-0000")

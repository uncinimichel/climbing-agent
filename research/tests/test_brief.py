import json

import pytest

from research import cli
from research.core import actions, ids, store
from research.core.schemas import validate
from research.stages import brief
from research.tests.conftest import AGENT, HUMAN


def fake_geocoder(query):
    if query == "Nowhere":
        return None
    return {"name": "Tre Cime di Lavaredo", "display_name": "Tre Cime di Lavaredo, Belluno, Veneto, Italy",
            "lat": 46.6187, "lon": 12.3027, "country": "Italy", "country_code": "it",
            "region": "Veneto", "address_parts": ["Belluno", "Veneto", "Italy"],
            "osm": {"type": "node", "id": 1}}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(brief, "GEOCODER", fake_geocoder)


def test_open_writes_valid_brief():
    r = actions.dispatch("brief.open", AGENT, place="Tre Cime di Lavaredo", radius_km=6)
    rid = r["research_id"]
    assert ids.is_research_id(rid) and rid.startswith("italy/veneto/tre-cime-di-lavaredo-")
    assert r["run"] == "brief-1"
    b = store.read_json(f"research/{rid}/brief.json")
    validate("brief", b)
    assert b["languages"] == ["it", "en"] and b["route_filter"] == {"min_pitches": 2}
    s, w, n, e = b["bbox"]
    assert s < 46.6187 < n and w < 12.3027 < e and round(n - s, 3) == round(12 / 111.32, 3)
    assert b["lineage"]["actor"] == AGENT
    assert store.read_jsonl(f"research/{rid}/log.jsonl")[0]["outcome"] == "ok"


def test_open_twice_gives_new_ids():
    a = actions.dispatch("brief.open", HUMAN, place="Tre Cime di Lavaredo", radius_km=6)
    b = actions.dispatch("brief.open", HUMAN, place="Tre Cime di Lavaredo", radius_km=6)
    assert a["research_id"] != b["research_id"]


def test_language_override_and_region_table():
    r = actions.dispatch("brief.open", HUMAN, place="X", radius_km=2, languages=["de"])
    assert r["brief"]["languages"] == ["de", "en"]
    assert brief.default_languages("it", ["Trentino-Alto Adige/Südtirol"]) == ["it", "de", "en"]
    assert brief.default_languages("gb") == ["en"]
    assert brief.default_languages("zz") == ["en"]


def test_place_not_found_is_logged():
    with pytest.raises(LookupError):
        actions.dispatch("brief.open", HUMAN, place="Nowhere", radius_km=5)
    assert store.read_jsonl(actions.GLOBAL_LOG)[-1]["outcome"] == "error"


def test_get_list_status():
    rid = actions.dispatch("brief.open", HUMAN, place="Tre Cime di Lavaredo", radius_km=6)["research_id"]
    assert actions.dispatch("brief.get", AGENT, research_id=rid)["brief"]["radius_km"] == 6
    assert [x["research_id"] for x in actions.dispatch("research.list", AGENT)["research"]] == [rid]
    p = f"research/{rid}"
    store.write_json(f"{p}/leads.json", {"research_id": rid, "leads": [
        {"id": "1", "kind": "database", "state": "approved"}, {"id": "2", "kind": "website", "state": "found"}]})
    store.write_bytes(f"{p}/capture/c2c/a.html", b"x")
    store.write_json(f"{p}/capture/c2c/a.html.lineage.json", {})
    st = actions.dispatch("research.status", AGENT, research_id=rid)
    assert st["stages"]["survey"]["by_state"] == {"approved": 1, "found": 1}
    assert st["stages"]["capture"] == {"state": "has output", "files": 1, "by_folder": {"c2c": 1}}
    assert st["stages"]["roster"]["state"] == "not started"
    assert st["runs"] == {"brief": ["brief-1"]} and st["log_entries"] >= 2


def test_cli(capsys):
    assert cli.main(["brief.open", "--actor-kind", "agent", "--actor-name", "bot",
                     "place=Tre Cime di Lavaredo", "radius_km=6", "languages=it,de"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["brief"]["languages"] == ["it", "de", "en"] and out["brief"]["radius_km"] == 6
    assert cli.main(["match.confirm", "--actor-kind", "agent", "research_id=" + out["research_id"]]) == 1
    assert "PermissionDenied" in capsys.readouterr().err
    assert cli.main(["match.confirm", "--actor-kind", "human", "research_id=" + out["research_id"]]) == 1
    assert "PermissionDenied" not in capsys.readouterr().err   # a human is allowed; it fails on missing params


def test_cli_actor_never_defaults_to_human_for_scripts(capsys, monkeypatch):
    monkeypatch.delenv("RESEARCH_ACTOR_KIND", raising=False)
    monkeypatch.delenv("RESEARCH_ACTOR_NAME", raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main(["research.list"]) == 2
    assert "pass --actor-kind" in capsys.readouterr().err
    monkeypatch.setenv("RESEARCH_ACTOR_KIND", "agent")
    monkeypatch.setenv("RESEARCH_ACTOR_NAME", "env-bot")
    assert cli.resolve_actor(None, None) == ({"kind": "agent", "name": "env-bot"}, None)
    assert cli.resolve_actor("human", "me")[0] == {"kind": "human", "name": "me"}
    assert cli.resolve_actor(None, None, env={"RESEARCH_ACTOR_KIND": "robot"})[0] is None
    assert cli.resolve_actor(None, "me", env={}, interactive=True)[0] == {"kind": "human", "name": "me"}
    assert cli.main(["research.list"]) == 0

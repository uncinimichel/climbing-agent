"""Every limit of a stage can be set where the stage is started (Michel 2026-12-14: "we need
to be able to tune everything possible in that page"). One table says which; these tests
keep it honest so it cannot drift from the actions."""
from research.core import actions
from research.stages import webread
from research.tests.conftest import AGENT, HUMAN

actions.load_stages()


def test_every_listed_limit_is_a_real_parameter_inside_the_actions_own_bounds():
    assert set(webread.STAGE_LIMITS) == {"survey.run", "capture.run", "extract.run", "extract.label_pictures", "match.run", "normalise.run"}
    for stage, rows in webread.STAGE_LIMITS.items():
        props = actions.REGISTRY[stage].params["properties"]
        for r in rows:
            assert set(r) == {"param", "label", "default", "min", "max", "help"}, (stage, r)
            p = props[r["param"]]                                       # a KeyError here: the table names no such parameter
            assert p["type"] == "integer"
            assert r["min"] >= p.get("minimum", r["min"]) and r["max"] <= p.get("maximum", r["max"]), (stage, r)
            assert r["default"] is None or r["min"] <= r["default"] <= r["max"]
            assert r["label"][0].isupper() and len(r["help"]) > 10 and "_" not in r["label"]


def test_no_number_a_run_accepts_is_left_out_of_the_table():
    """A new integer parameter on a run action must be offered in the dialog, or named here
    with the reason it is not."""
    not_offered = {"capture.run": {"max_searches"}}      # the name searches stop at the backend's own limit, shown in its box
    for stage, rows in webread.STAGE_LIMITS.items():
        ints = {k for k, p in actions.REGISTRY[stage].params["properties"].items() if p.get("type") == "integer"}
        assert ints - {r["param"] for r in rows} == not_offered.get(stage, set()), stage


def test_the_plan_of_a_stage_carries_its_limits(monkeypatch):
    from research.stages import brief
    from research.tests.test_brief import fake_geocoder
    monkeypatch.setattr(brief, "GEOCODER", fake_geocoder)
    rid = actions.dispatch("brief.open", HUMAN, place="Tre Cime di Lavaredo", radius_km=6)["research_id"]
    plan = actions.dispatch("web.stage_plan", AGENT, research_id=rid, stage="survey.run")
    assert [r["param"] for r in plan["limits"]] == ["num", "max_extra_searches"]
    assert actions.dispatch("web.stage_plan", AGENT, research_id=rid, stage="roster.build")["limits"] == []

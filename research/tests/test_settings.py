"""Settings a person changes from the Rules screen: typed, noted, applied at once, recorded
on runs, resettable; an agent's gate closes when its marks or model change."""
import json

import pytest

from research import settings
from research.core import actions, agents, gate, lineage, store
from research.core.actions import ActionError, PermissionDenied
from research.stages import capture
from research.tests.conftest import AGENT, HUMAN

KEY = "research.stages.capture.SITE_PAGES"


@pytest.fixture(autouse=True)
def back_to_code():
    yield
    settings._seen = None
    capture.SITE_PAGES = settings._DEFAULTS.get(KEY, capture.SITE_PAGES)
    settings._applied.clear()


def test_only_a_person_changes_a_setting_and_it_needs_a_note_and_the_right_type():
    with pytest.raises(PermissionDenied):
        actions.dispatch("rules.set", AGENT, key=KEY, value=50, note="agents may not")
    with pytest.raises(ActionError, match="wrong type"):
        actions.dispatch("rules.set", HUMAN, key=KEY, value="fifty", note="a number stays a number")
    with pytest.raises(Exception):
        actions.dispatch("rules.set", HUMAN, key=KEY, value=50, note="x")
    with pytest.raises(ActionError, match="not a setting key"):
        actions.dispatch("rules.set", HUMAN, key="os.environ", value=1, note="not ours to set")
    with pytest.raises(ActionError, match="has no value"):
        actions.dispatch("rules.set", HUMAN, key="research.stages.capture.NOPE", value=1, note="no such value")
    assert capture.SITE_PAGES == 500


def test_a_change_takes_effect_is_recorded_on_runs_and_can_be_reset():
    r = actions.dispatch("rules.set", HUMAN, key=KEY, value=40, note="experiment: small crawls")
    assert r == {"key": KEY, "old": 500, "new": 40, "default": 500} and capture.SITE_PAGES == 40
    run = lineage.start_run("italy/veneto/tre-cime-ab12", "capture", HUMAN, {})
    log = store.read_json(f"research/italy/veneto/tre-cime-ab12/runs/{run}.json")
    assert log["settings_overridden"] == {KEY: 40}                      # an experiment's runs name their settings
    h = actions.dispatch("rules.history", AGENT)
    assert h["active"] == {KEY: 40} and h["history"][0]["note"] == "experiment: small crawls" and h["history"][0]["actor"] == HUMAN
    rules = actions.dispatch("web.rules", AGENT)
    row = next(i for s in rules["sections"] for i in s["items"] if i.get("key") == KEY)
    assert row["value"] == 40 and row["default"] == 500 and row["overridden"]
    actions.dispatch("rules.reset", HUMAN, key=KEY)
    assert capture.SITE_PAGES == 500 and actions.dispatch("rules.history", AGENT)["active"] == {}
    run2 = lineage.start_run("italy/veneto/tre-cime-ab12", "capture", HUMAN, {})
    assert "settings_overridden" not in store.read_json(f"research/italy/veneto/tre-cime-ab12/runs/{run2}.json")
    with pytest.raises(ActionError, match="not overridden"):
        actions.dispatch("rules.reset", HUMAN, key=KEY)


def test_agent_model_and_pass_marks_can_be_changed_and_that_closes_its_gate(tmp_path):
    code = json.loads((agents.AGENTS_DIR / "grades" / "agent.json").read_text())
    assert agents.load("grades")["config"]["pass_marks"]["grade"] == code["pass_marks"]["grade"]
    store.write_bytes(f"_evals/grades/2026-12-04-{code['model']}-test.md", b"# Eval\n\n- status: **pass**\n")
    assert gate.status("grades")["open"]
    actions.dispatch("rules.set", HUMAN, key="agent:grades:pass_marks.grade", value=0.5, note="experiment: a looser mark")
    cfg = agents.load("grades")["config"]
    assert cfg["pass_marks"]["grade"] == 0.5 and cfg["pass_marks"]["no_invented"] == 1.0
    st = gate.status("grades")
    assert not st["open"] and "run the eval again" in st["reason"]      # a gate opened under other marks proves nothing
    actions.dispatch("rules.set", HUMAN, key="agent:grades:model", value="sonnet", note="experiment: a larger model")
    assert agents.load("grades")["config"]["model"] == "sonnet"
    with pytest.raises(ActionError, match="between 0 and 1"):
        actions.dispatch("rules.set", HUMAN, key="agent:grades:pass_marks.grade", value=3, note="not a share")
    with pytest.raises(ActionError, match="no agent"):
        actions.dispatch("rules.set", HUMAN, key="agent:nobody:model", value="haiku", note="no such agent")
    table = {a["agent"]: a for a in actions.dispatch("web.rules", AGENT)["agents"]}
    assert table["grades"]["model"] == "sonnet" and table["grades"]["code_model"] == code["model"]
    assert json.loads((agents.AGENTS_DIR / "grades" / "agent.json").read_text()) == code     # the tracked file is never written


def test_lists_keep_their_type_and_hard_rules_are_not_settings():
    assert settings.coerce(["a", "b"], ("x",)) == ("a", "b") and settings.coerce(2, 1.5) == 2.0
    with pytest.raises(settings.SettingError):
        settings.coerce(True, 3)
    rules = actions.dispatch("web.rules", AGENT)
    assert all("key" not in r for r in rules["hard_rules"])
    assert "here" in rules["how_to_change"]

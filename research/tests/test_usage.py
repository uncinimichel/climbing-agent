"""What the app knows about its own use of the subscription (2026-12-14: the start dialog
showed no usage, so choosing between the subscription and the paid search meant nothing)."""
import json
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from research.core import actions, agents, usage
from research.tests.conftest import AGENT

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def test_calls_are_counted_by_window_day_and_model():
    usage.record("sonnet", "ok", at=NOW - timedelta(hours=30))          # yesterday: in neither count
    usage.record("sonnet", "ok", at=NOW - timedelta(hours=7))           # today, outside the 5 hours
    usage.record("haiku", "ok", at=NOW - timedelta(hours=1))
    usage.record("sonnet", "error", at=NOW - timedelta(minutes=5))
    s = usage.summary(now=NOW)
    assert (s["last_5_hours"]["calls"], s["today"]["calls"]) == (2, 3)
    assert s["last_5_hours"]["by_model"] == {"haiku": 1, "sonnet": 1}
    assert s["limit"] is None and "only this app" in s["note"].lower()


def test_the_last_time_the_limit_was_hit_is_kept_with_its_reset():
    usage.record("sonnet", "limit", at=NOW - timedelta(hours=2), message="You've hit your 5-hour limit · resets 11:10pm (Europe/London)")
    s = usage.summary(now=NOW)
    assert s["limit"]["message"].startswith("You've hit your 5-hour limit")
    assert s["limit"]["hours_ago"] == 2.0 and s["limit"]["calls_before_it"] == 0
    assert s["limit"]["still_on"] is True                                 # the stated reset has not come
    s = usage.summary(now=NOW + timedelta(hours=20))
    assert s["limit"]["still_on"] is False


def test_every_claude_call_is_recorded_also_when_it_fails(monkeypatch):
    def fake(out):
        return lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=json.dumps(out), stderr="")
    monkeypatch.setattr(subprocess, "run", fake({"result": "{}", "is_error": False}))
    agents.claude_call("p", "haiku", [])
    monkeypatch.setattr(subprocess, "run", fake({"result": "You've hit your 5-hour limit · resets 3am (Europe/London)", "is_error": True}))
    with pytest.raises(agents.UsageLimitError):
        agents.claude_call("p", "sonnet", [])
    monkeypatch.setattr(subprocess, "run", fake({"result": "broken", "is_error": True}))
    with pytest.raises(agents.AgentError):
        agents.claude_call("p", "sonnet", [])
    s = usage.summary()
    assert s["today"]["calls"] == 3 and s["today"]["by_model"] == {"haiku": 1, "sonnet": 2}
    assert s["limit"]["calls_before_it"] == 1                             # one call went through before the limit


def test_the_usage_is_a_read_action_and_a_stage_plan_carries_it():
    usage.record("sonnet", "ok")
    assert actions.dispatch("web.usage", AGENT)["today"]["calls"] == 1

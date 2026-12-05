"""Waiting for the usage limit to lift, so long runs resume by themselves."""
from datetime import datetime
from zoneinfo import ZoneInfo

from research.core import limits

LONDON = ZoneInfo("Europe/London")
MSG = "usage limit: You've hit your 5-hour limit · resets 11:10pm (Europe/London)"


def test_reset_time_is_read_from_the_message():
    now = datetime(2026, 12, 4, 21, 40, tzinfo=LONDON)
    assert limits.reset_seconds(MSG, now) == 90 * 60
    assert limits.reset_seconds("resets 5pm (Europe/London)", datetime(2026, 12, 4, 18, 0, tzinfo=LONDON)) == 23 * 3600   # tomorrow
    assert limits.reset_seconds("resets 12:05am (Europe/London)", datetime(2026, 12, 4, 23, 55, tzinfo=LONDON)) == 600
    assert limits.reset_seconds("something else went wrong") is None


def test_a_run_waits_for_the_reset_and_carries_on():
    calls, slept = [], []

    def step():
        calls.append(1)
        return {"done": len(calls), "stopped": MSG if len(calls) < 3 else None}
    r = limits.until_done(step, sleep=slept.append, log=lambda *a, **k: None)
    assert r == {"done": 3, "stopped": None} and len(slept) == 2 and all(s > limits.MARGIN_S for s in slept)


def test_it_gives_up_after_a_few_waits_and_does_not_wait_for_other_stops():
    slept = []
    r = limits.until_done(lambda: {"stopped": MSG}, max_waits=2, sleep=slept.append, log=lambda *a, **k: None)
    assert r["stopped"] == MSG and len(slept) == 2
    r = limits.until_done(lambda: {"stopped": "the site refused"}, sleep=slept.append, log=lambda *a, **k: None)
    assert r["stopped"] == "the site refused" and len(slept) == 2

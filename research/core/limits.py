"""Waiting out the subscription's usage limit, so a long run resumes by itself.

The `claude` command answers "You've hit your 5-hour limit · resets 11:10pm
(Europe/London)" when the subscription's window is spent. Runs that call agents stop
cleanly on that (agents.UsageLimitError) and are resumable from their caches. This module
lets such a run wait until the stated reset time and carry on, instead of needing a
person to start it again:

    reset_seconds(message, now)       seconds until the reset the message names (None when
                                      it names none)
    until_done(step, ...)             call `step()` until it returns a result that is not
                                      stopped by the limit, sleeping to the reset between
                                      tries; gives up after `max_waits`

Nothing here works around the limit: it only waits for it to lift.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

RESET = re.compile(r"resets\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s*(?:\(([^)]+)\))?", re.I)
MARGIN_S = 180           # start again this long after the stated reset
FALLBACK_S = 3600        # when the message names no time
MAX_WAITS = 4


def reset_seconds(message: str, now: datetime | None = None) -> float | None:
    """Seconds from `now` to the reset time the message names (the next time the clock
    shows it, in the zone it names), or None."""
    m = RESET.search(message or "")
    if not m:
        return None
    try:
        zone = ZoneInfo(m.group(4)) if m.group(4) else None
    except Exception:  # noqa: BLE001  an unknown zone name: use local time
        zone = None
    now = now or datetime.now(zone)
    if zone and now.tzinfo is None:
        now = now.replace(tzinfo=zone)
    hour = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
    at = now.replace(hour=hour, minute=int(m.group(2) or 0), second=0, microsecond=0)
    if at <= now:
        at += timedelta(days=1)
    return (at - now).total_seconds()


def until_done(step, *, stopped=lambda r: (r or {}).get("stopped"), max_waits: int = MAX_WAITS,
               sleep=time.sleep, log=print):
    """Run `step()` (a resumable run that returns a dict with "stopped": the limit message
    or None). While it stops on the limit, wait for the reset and run it again."""
    result = None
    for attempt in range(max_waits + 1):
        result = step()
        why = stopped(result)
        if not why or "limit" not in str(why).lower():
            return result
        if attempt == max_waits:
            break
        wait = (reset_seconds(str(why)) or FALLBACK_S) + MARGIN_S
        log(f"usage limit reached; waiting {wait / 60:.0f} minutes for the reset, then resuming", flush=True)
        sleep(wait)
    return result

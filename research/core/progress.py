"""What a running stage is doing right now, for the run card on the screen.

A stage that takes minutes says where it is: `say(research_id, stage, "searching", done=3,
total=9, detail="41 results so far")`. Kept in memory only (the app is one process and a
stage runs inside it): nothing is written, nothing here is a fact about climbing, and it
is gone when the stage ends (`clear`) or the app restarts. `research.status` returns it
as "now".
"""
from __future__ import annotations

import threading
import time

_LOCK = threading.Lock()
_NOW: dict[tuple[str, str], dict] = {}
STALE = 30 * 60      # a line nobody refreshed for this long is not shown (the stage died)


def say(research_id: str, stage: str, step: str, done: int | None = None, total: int | None = None,
        detail: str | None = None) -> None:
    with _LOCK:
        _NOW[(research_id, stage)] = {"step": step, "done": done, "total": total, "detail": detail, "at": time.time()}


def clear(research_id: str, stage: str) -> None:
    with _LOCK:
        _NOW.pop((research_id, stage), None)


def get(research_id: str) -> dict:
    """{stage: {"step", "done", "total", "detail", "seconds_ago"}} for the stages running now."""
    t = time.time()
    with _LOCK:
        return {s: {**{k: v for k, v in d.items() if k != "at"}, "seconds_ago": int(t - d["at"])}
                for (r, s), d in _NOW.items() if r == research_id and t - d["at"] < STALE}

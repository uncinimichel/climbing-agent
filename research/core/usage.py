"""What this app knows about its own use of the Claude subscription.

Every call of the `claude` command made by the app is written down (model, outcome, time),
so a person about to start a stage can see how much the app has used lately and whether
the subscription's limit was hit. The subscription itself reports no "used / left" number:
the only sign of the limit is the `claude` command refusing a call ("You've hit your
5-hour limit · resets 11:10pm"). So this is a count of this app's calls, not of the
account: other Claude use by the same person is not seen.

    record(model, outcome, message=None)   outcome: ok | error | limit
    summary()                              calls in the last 5 hours and today, by model,
                                           and the last time the limit was hit

Kept in the private data store (`_usage/calls.jsonl`). Nothing here limits anything.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from research.core import limits, store

KEY = "_usage/calls.jsonl"
WINDOW_H = 5
NOTE = ("Only this app's calls are counted. The subscription reports no used or left amount, "
        "and your other Claude use is not seen here.")


def record(model: str, outcome: str, message: str | None = None, at: datetime | None = None, *,
           tokens: dict | None = None, usd: float | None = None) -> None:
    """Never raises: a failed note must not fail the call it describes."""
    try:
        row = {"at": (at or datetime.now(timezone.utc)).isoformat(timespec="seconds"), "model": model, "outcome": outcome}
        if message:
            row["message"] = message[:300]
        if usd is not None:      # Amazon Bedrock only: the subscription states no price
            row.update(tokens=tokens, usd=usd)
        store.append_jsonl(KEY, row)
    except Exception:
        pass


def _count(rows: list[dict]) -> dict:
    by: dict[str, int] = {}
    for r in rows:
        by[r["model"]] = by.get(r["model"], 0) + 1
    return {"calls": len(rows), "by_model": dict(sorted(by.items()))}


def spent_today(now: datetime | None = None) -> float:
    """Dollars spent on Amazon Bedrock today (UTC), by this app's own estimate."""
    day = (now or datetime.now(timezone.utc)).date().isoformat()
    return sum(r.get("usd") or 0 for r in (store.read_jsonl(KEY) if store.exists(KEY) else [])
               if str(r.get("at", "")).startswith(day))


def spent_this_month(now: datetime | None = None) -> float:
    """The same for the calendar month (UTC), which is how AWS bills."""
    month = (now or datetime.now(timezone.utc)).strftime("%Y-%m-")
    return sum(r.get("usd") or 0 for r in (store.read_jsonl(KEY) if store.exists(KEY) else [])
               if str(r.get("at", "")).startswith(month))


def summary(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows, aws = [], []
    for r in (store.read_jsonl(KEY) if store.exists(KEY) else []):
        try:
            (aws if str(r["model"]).startswith("bedrock-") else rows).append({**r, "_at": datetime.fromisoformat(r["at"])})
        except (KeyError, ValueError):
            continue
    window = [r for r in rows if now - r["_at"] <= timedelta(hours=WINDOW_H) and r["_at"] <= now]
    today = [r for r in rows if r["_at"].date() == now.date()]
    limit = None
    hit = next((r for r in reversed(rows) if r["outcome"] == "limit" and r["_at"] <= now), None)
    if hit:
        wait = limits.reset_seconds(hit.get("message") or "", hit["_at"])
        i = next(n for n, r in enumerate(rows) if r is hit)       # written in order: what came before it in the file
        before = [r for r in rows[:i] if r["outcome"] != "limit" and hit["_at"] - r["_at"] <= timedelta(hours=WINDOW_H)]
        limit = {"at": hit["at"], "message": hit.get("message"), "hours_ago": round((now - hit["_at"]).total_seconds() / 3600, 1),
                 "calls_before_it": len(before),
                 "still_on": bool(wait is not None and hit["_at"] + timedelta(seconds=wait) > now)}
    return {"last_5_hours": _count(window), "today": _count(today), "limit": limit, "note": NOTE,
            "bedrock_today": {"calls": sum(1 for r in aws if r["_at"].date() == now.date()),
                              "usd": round(sum(r.get("usd") or 0 for r in aws if r["_at"].date() == now.date()), 2)}}

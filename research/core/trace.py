"""What each model call was sent, what it thought and what it answered: the Debug panel.

Every call an agent makes (either service) is written down while it runs:

    _trace/<id>.json          who called, for what, state, seconds, tokens, cost
    _trace/<id>.steps.jsonl   in order: reasoning, tool use, tool result, answer
    _trace/<id>.prompt.txt    exactly what was sent

The reasoning is the summary Claude gives of its own thinking. The full thinking is never
given out, by either service, so a summary can leave things out.

A test on the held-back half is written down without its prompt, reasoning or answer
(sealed()): those pages must stay unseen by whoever tunes an agent, and by other agents.

Kept in the private data folder, the newest KEEP calls only. Nothing here may ever fail
the call it describes, so every write is allowed to fail in silence.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone

from research.core import store

DIR = "_trace"
KEEP = 1000
STEP_MAX = 40_000          # characters kept of one step
SEALED = "held-back test page: not kept, so that no agent can be tuned on it"
ID_RE = re.compile(r"^\d{8}T\d{9}-[0-9a-f]{6}$")
_about: contextvars.ContextVar[dict] = contextvars.ContextVar("trace_about", default={})
_open: set[str] = set()
_sealed = 0
_lock = threading.Lock()


@contextlib.contextmanager
def about(**what):
    """Labels for the calls made inside: agents, page, action, research_id, chat."""
    token = _about.set({**_about.get(), **{k: v for k, v in what.items() if v}})
    try:
        yield
    finally:
        _about.reset(token)


def in_context(fn):
    """fn for another thread, with this thread's labels."""
    ctx = contextvars.copy_context()
    return lambda *a: ctx.copy().run(fn, *a)


@contextlib.contextmanager
def sealed(on: bool = True):
    """The whole process keeps no content while a held-back test runs (its threads too)."""
    global _sealed
    with _lock:
        _sealed += on
    try:
        yield
    finally:
        with _lock:
            _sealed -= on


def _quiet(fn):
    def run(*a, **k):
        try:
            return fn(*a, **k)
        except Exception:
            return None
    return run


class Call:
    def __init__(self, prompt: str, model: str, backend: str, tools: list[str]):
        now = datetime.now(timezone.utc)
        self.id = f"{now:%Y%m%dT%H%M%S}{now.microsecond // 1000:03d}-{secrets.token_hex(3)}"
        self.sealed = _sealed > 0
        self._t = time.monotonic()
        what = dict(_about.get())
        if self.sealed:
            what.pop("page", None)
        self.meta = {"id": self.id, "at": now.isoformat(timespec="seconds"), "state": "running", "model": model, "backend": backend,
                     "tools": tools, "prompt_chars": len(prompt), "pid": os.getpid(), **what, **({"sealed": True} if self.sealed else {})}
        self._start(prompt)

    @_quiet
    def _start(self, prompt):
        _open.add(self.id)
        if not self.sealed:
            store.write_bytes(f"{DIR}/{self.id}.prompt.txt", prompt.encode())
        store.write_json(f"{DIR}/{self.id}.json", self.meta)
        _prune()

    @_quiet
    def step(self, kind: str, text, name: str | None = None):
        """kind: reasoning | tool | result | answer"""
        text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, indent=1)
        if self.sealed or not text.strip():
            return
        row = {"kind": kind, "s": round(time.monotonic() - self._t, 1), "text": text[:STEP_MAX]}
        if len(text) > STEP_MAX:
            row["cut"] = len(text)
        store.append_jsonl(f"{DIR}/{self.id}.steps.jsonl", {**row, **({"name": name} if name else {})})

    @_quiet
    def end(self, state: str, error: str | None = None, tokens: dict | None = None, usd: float | None = None):
        _open.discard(self.id)
        if self.meta["state"] != "running":
            return
        self.meta.update(state=state, seconds=round(time.monotonic() - self._t, 1),
                         **{k: v for k, v in (("error", (error or "")[:600]), ("tokens", tokens), ("usd", usd)) if v})
        store.write_json(f"{DIR}/{self.id}.json", self.meta, overwrite=True)


@contextlib.contextmanager
def call(prompt: str, model: str, backend: str, tools: list[str]):
    """One model call. An exception ends it as an error, with its words."""
    c = Call(prompt, model, backend, tools)
    try:
        yield c
        c.end("ok")
    except BaseException as e:
        c.end("limit" if type(e).__name__ == "UsageLimitError" else "error", str(e) or type(e).__name__)
        raise


def _ids() -> list[str]:
    try:
        names = os.listdir(store.root() / DIR)
    except OSError:
        return []
    return sorted((n[:-5] for n in names if n.endswith(".json") and ID_RE.match(n[:-5])), reverse=True)


def _prune():
    for old in _ids()[KEEP:]:
        for end in (".json", ".steps.jsonl", ".prompt.txt"):
            with contextlib.suppress(KeyError, OSError):
                store.delete(f"{DIR}/{old}{end}")


def _alive(m: dict) -> bool:
    if m.get("pid") == os.getpid():
        return m["id"] in _open
    try:
        os.kill(int(m["pid"]), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def _meta(cid: str) -> dict | None:
    try:
        m = store.read_json(f"{DIR}/{cid}.json")
    except (KeyError, ValueError):
        return None
    if m.get("state") == "running":
        if _alive(m):
            m["seconds"] = round((datetime.now(timezone.utc) - datetime.fromisoformat(m["at"])).total_seconds())
        else:
            m.update(state="stopped", error="the app stopped or was restarted during this call")
    m.pop("pid", None)
    return m


def steps(cid: str) -> list[dict]:
    key = f"{DIR}/{cid}.steps.jsonl"
    return store.read_jsonl(key) if store.exists(key) else []


def calls(limit: int = 50, *, agent: str | None = None, research_id: str | None = None, state: str | None = None,
          chat: str | None = None, before: str | None = None) -> list[dict]:
    """The newest calls first, without their content."""
    out = []
    for cid in _ids():
        if before and cid >= before:
            continue
        m = _meta(cid)
        if not m or (agent and agent not in (m.get("agents") or [])) or (research_id and m.get("research_id") != research_id) \
                or (chat and m.get("chat") != chat) or (state and m["state"] not in (("error", "limit", "stopped") if state == "failed" else (state,))):
            continue
        out.append(m)
        if len(out) >= limit:
            break
    return out


def get(cid: str) -> dict:
    m = _meta(cid) if ID_RE.match(cid) else None
    if not m:
        raise KeyError(cid)
    if m.get("sealed"):
        return {**m, "steps": [], "prompt": None, "note": SEALED}
    key = f"{DIR}/{cid}.prompt.txt"
    return {**m, "steps": steps(cid), "prompt": store.read_bytes(key).decode() if store.exists(key) else None}

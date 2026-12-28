"""Looking inside the app: the Debug panel and the supervisor's chat, both on every screen.

    debug.calls      every call the agents made, newest first (no content)
    debug.call       one call: what was sent, its reasoning in order, tools, answer
    debug.log        what was run, by whom, and how it ended
    debug.facts      search every record read from the pages of one research
    supervisor.ask   a question to the supervisor (research/supervisor.py: it can only read)
    supervisor.get   one chat, and what the supervisor is doing now
    supervisor.list  the chats
"""
from __future__ import annotations

import re

from research import supervisor
from research.core import actions, ids, store, trace
from research.core.actions import ActionError, action

STAGE = "debug"
RID = {"type": "string", "description": "a research id: country/region/place"}
CHAT = {"type": "string", "pattern": "^[0-9a-f]{12}$"}


def _params(required=(), **props):
    return {"type": "object", "additionalProperties": False, "required": list(required), "properties": props}


@action("debug.calls", stage=STAGE,
        summary="Every call the agents made to the model, newest first: agent, page, action, state, seconds, tokens, cost, error. No content: ask debug.call for one (read only)",
        params=_params(limit={"type": "integer", "minimum": 1, "maximum": 200}, agent={"type": "string"}, research_id=RID,
                       state={"enum": ["running", "ok", "failed"]}, before={"type": "string", "description": "a call id: only older calls"}))
def calls(actor, limit=50, agent=None, research_id=None, state=None, before=None):
    return {"calls": trace.calls(limit, agent=agent, research_id=research_id, state=state, before=before), "kept": trace.KEEP}


@action("debug.call", stage=STAGE,
        summary="One call of an agent, by its id from debug.calls: its reasoning (the model's own summary), the tools it used, its answer, and what it was sent when with_prompt is true (read only)",
        params=_params(["id"], id={"type": "string"}, with_prompt={"type": "boolean"}))
def call(actor, id, with_prompt=False):
    try:
        c = trace.get(id)
    except KeyError:
        raise ActionError(f"no call {id!r} is kept (only the newest {trace.KEEP} are)") from None
    if not with_prompt:
        c.pop("prompt", None)
    return {"call": c}


@action("debug.log", stage=STAGE,
        summary="What was run lately in one research, or outside any research: action, who, when, and the error when it failed. Plain reading of screens is left out (read only)",
        params=_params(research_id=RID, limit={"type": "integer", "minimum": 1, "maximum": 200}, failed_only={"type": "boolean"}))
def log(actor, research_id=None, limit=50, failed_only=False):
    if research_id and not ids.is_research_id(research_id):
        raise ActionError(f"not a research id: {research_id!r}")
    key = f"{ids.research_prefix(research_id)}/log.jsonl" if research_id else actions.GLOBAL_LOG
    out = []
    for r in reversed(store.read_jsonl(key) if store.exists(key) else []):
        ok, name = r.get("outcome") == "ok", str(r.get("action"))
        if ok and (failed_only or name in supervisor.READ_TOOLS or name.startswith(("web.", "inbox.", "supervisor.", "debug."))):
            continue
        out.append({"at": r.get("at"), "by": f"{r['actor'].get('kind')}:{r['actor'].get('name')}" if r.get("actor") else None,
                    "action": name, "outcome": r.get("outcome"), **({"error": str(r["error"])[:400]} if r.get("error") else {})})
        if len(out) >= limit:
            break
    return {"entries": out}


def _leaves(d, path=""):
    """(field, value as the page wrote it) of every fact in a record; quotes and lineage are not facts."""
    if isinstance(d, dict):
        if isinstance(d.get("as_written"), str):
            yield path, d["as_written"]
            return
        for k, v in d.items():
            if k not in ("evidence", "lineage", "capture", "source", "source_url"):
                yield from _leaves(v, f"{path}.{k}" if path else k)
    elif isinstance(d, list):
        for i, v in enumerate(d, 1):
            yield from _leaves(v, f"{path}.{i}")
    elif d not in (None, "") and not isinstance(d, bool):
        yield path, str(d)


@action("debug.facts", stage=STAGE,
        summary="Search EVERY record read from the captured pages of one research (the newest reading of each page) for facts whose field name, value or route name holds all the given words, for example 'abseil length' or 'cassin grade'. Gives route, field, the page's own words, the page. Says how many records were searched and how many facts matched (read only)",
        params=_params(["research_id", "words"], research_id=RID, words={"type": "string", "minLength": 2, "maxLength": 100},
                       limit={"type": "integer", "minimum": 1, "maximum": 150}))
def facts(actor, research_id, words, limit=60):
    if not ids.is_research_id(research_id):
        raise ActionError(f"not a research id: {research_id!r}")
    newest: dict[str, int] = {}
    keys = [k for k in store.list_keys(f"{ids.research_prefix(research_id)}/extract") if k.endswith(".json") and not k.endswith("_summary.json")]
    run = re.compile(r"^(.*)/extract-(\d+)/")
    for k in keys:
        if m := run.match(k):
            newest[m[1]] = max(newest.get(m[1], 0), int(m[2]))
    keys = [k for k in keys if not (m := run.match(k)) or int(m[2]) == newest[m[1]]]
    want, rows, routes = words.lower().replace("_", " ").split(), [], set()
    n = 0
    for k in keys:
        d = store.read_json(k)
        d = d.get("record", d) if isinstance(d, dict) else {}
        n += 1
        name = next((v for _, v in _leaves(d.get("name"))), None)
        for field, value in _leaves(d):
            hay = f"{field} {value} {name}".lower().replace("_", " ")
            if all(w in hay for w in want):
                routes.add(k)
                rows.append({"route": name, "field": field, "as_written": value[:300], "page": d.get("source_url") or d.get("source"), "record": k})
    return {"research_id": research_id, "records_searched": n, "facts_found": len(rows), "records_with_a_match": len(routes),
            "facts": rows[:limit], "all_shown": len(rows) <= limit}


def _chat(fn, *a, **k):
    try:
        return fn(*a, **k)
    except supervisor.ChatError as e:
        raise ActionError(str(e)) from e


@action("supervisor.ask", stage=STAGE,
        summary="Ask the supervisor a question about the researches, the agents and their work. It can read everything and change nothing. One model call or more, on the chosen service",
        params=_params(["chat_id", "text"], chat_id=CHAT, text={"type": "string", "minLength": 1, "maxLength": 4000},
                       screen={"type": "string", "maxLength": 300}))
def ask(actor, chat_id, text, screen=None):
    return {"chat": _chat(supervisor.ask, actor, chat_id, text, screen=screen)}


@action("supervisor.get", stage=STAGE, summary="One chat with the supervisor, and what it is doing now (read only)",
        params=_params(["chat_id"], chat_id=CHAT))
def get(actor, chat_id):
    return {"chat": _chat(supervisor.get, chat_id)}


@action("supervisor.list", stage=STAGE, summary="The chats with the supervisor, newest first (read only)", params=_params())
def chats(actor):
    return {"chats": supervisor.chats()}

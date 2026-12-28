"""The supervisor: a chat, on every screen, with an agent that can look at everything the app
knows and at every other agent's work, and can change nothing (Michel, 2026-12-28).

It reads through the same actions as every other door, as the agent "supervisor", and only
those in READ_TOOLS. It answers on the service a person chose, like every agent:

    subscription   the `claude` command, with research/mcp_server.py limited to READ_TOOLS
    bedrock        the same tools, answered in this process

A chat is one file, _chats/<id>.json. The model gets the conversation as text each time.
It has no test and no gate: nothing it says is written into a research.
"""
from __future__ import annotations

import json
import re
import sys
import threading
from pathlib import Path

from research.core import actions, agents, lineage, models, store, trace

NAME = "supervisor"
MODEL = "sonnet"
DIR = "_chats"
ID_RE = re.compile(r"^[0-9a-f]{12}$")
RESULT_MAX = 30_000        # characters of one tool result
HISTORY_MAX = 60_000       # characters of earlier conversation sent along
ENV_ONLY = "RESEARCH_MCP_READ_ONLY"
ACTOR = {"kind": "agent", "name": NAME}
READ_TOOLS = (
    "research.list", "research.status", "brief.get", "inbox.list", "leads.list", "leads.unread", "roster.get", "roster.outside",
    "names.list", "sitelabels.list", "routesearch.list", "capture.status", "extract.get", "match.list", "draft.get", "review.get",
    "review.crag_questions", "verify.get", "lineage.trace", "web.overview", "web.drafts", "web.records", "web.published", "web.audit",
    "web.stage_runs", "web.stage_plan", "web.gates", "web.rules", "web.system", "web.usage", "models.status", "study.list", "study.get",
    "rules.history", "vocabulary.list", "disputes.list", "changes.list", "corrections.list", "training.overview", "training.agent",
    "training.test_status", "sources.check_get", "debug.calls", "debug.call", "debug.log", "debug.facts")
_busy: set[str] = set()
_lock = threading.Lock()


class ChatError(ValueError):
    pass


# ---------------------------------------------------------------- its tools --

def tools() -> dict[str, dict]:
    """tool name -> action entry"""
    return {a["name"].replace(".", "_"): a for a in actions.list_actions("agent") if a["name"] in READ_TOOLS}


def run_tool(name: str, inp: dict) -> str:
    """One tool's answer as text, cut to a size a model can read. Raises what the action raises."""
    t = tools().get(name)
    if not t:
        raise ChatError(f"the supervisor has no tool {name!r}: it can only read")
    text = json.dumps(actions.dispatch(t["name"], ACTOR, **(inp or {})), ensure_ascii=False, separators=(",", ":"))
    if len(text) > RESULT_MAX:
        text = text[:RESULT_MAX] + f"\n[CUT: the first {RESULT_MAX} of {len(text)} characters. Ask for a smaller part, or say that you saw only part of it.]"
    return text


def _ask(prompt: str) -> str:
    system = (Path(__file__).parent / "supervisor.md").read_text()
    if models.backend() == "bedrock":
        own = [{"name": n, "description": a["summary"], "input_schema": a["params"]} for n, a in tools().items()]
        return models.call(prompt, MODEL, [], system=system, own_tools=own, run_tool=run_tool)
    env = {ENV_ONLY: "1", "RESEARCH_AGENT_NAME": NAME, "PYTHONPATH": str(store.REPO_ROOT), "RESEARCH_DATA_DIR": str(store.root().resolve())}
    return agents.subscription_call(prompt, MODEL, [], system=system,
                                    mcp={"research": {"command": sys.executable, "args": ["-m", "research.mcp_server"], "env": env}})


# ---------------------------------------------------------------- the chats --

def _key(chat_id: str) -> str:
    if not ID_RE.match(chat_id or ""):
        raise ChatError("a chat id is 12 characters, 0-9 and a-f")
    return f"{DIR}/{chat_id}.json"


def chats(limit: int = 30) -> list[dict]:
    docs = [store.read_json(k) for k in store.list_keys(DIR) if k.endswith(".json")]
    return [{k: d[k] for k in ("id", "title", "by", "at", "last")} for d in sorted(docs, key=lambda d: d["last"], reverse=True)[:limit]]


def get(chat_id: str) -> dict:
    """The chat, and what the supervisor is doing now when it is answering."""
    key = _key(chat_id)
    doc = store.read_json(key) if store.exists(key) else {"id": chat_id, "messages": []}
    doc["answering"] = chat_id in _busy
    if doc["answering"]:
        now = trace.calls(1, chat=chat_id, state="running")
        doc["now"] = [{"kind": s["kind"], "name": s.get("name"), "text": s["text"][:400]}
                      for s in (trace.steps(now[0]["id"]) if now else []) if s["kind"] in ("tool", "reasoning")][-6:]
    return doc


def _prompt(messages: list[dict], screen: str | None) -> str:
    said = [f"{'Person (' + m['by'] + ')' if m['role'] == 'person' else 'You'}: {m['text']}" for m in messages if m["role"] in ("person", "supervisor")]
    before, size = [], 0
    for x in reversed(said[:-1]):
        size += len(x)
        if size > HISTORY_MAX:
            before.append("(earlier messages left out)")
            break
        before.append(x)
    return "\n\n".join([f"Now: {lineage.now()}.", *([f"The person is looking at this screen of the app: {screen}"] if screen else []),
                        *(["The conversation so far:", *reversed(before)] if before else []), "Answer this message:", said[-1]])


def ask(actor: dict, chat_id: str, text: str, *, screen: str | None = None) -> dict:
    """Keep the question, answer it, keep the answer. A failure is kept as a message too, so
    the question is never lost."""
    key, text = _key(chat_id), text.strip()
    if not text:
        raise ChatError("write a question first")
    with _lock:
        if chat_id in _busy:
            raise ChatError("the supervisor is still answering in this chat")
        _busy.add(chat_id)
    try:
        doc = store.read_json(key) if store.exists(key) else {
            "id": chat_id, "title": text[:80], "by": actor["name"], "at": lineage.now(), "messages": []}
        doc["messages"].append({"role": "person", "by": actor["name"], "text": text, "at": lineage.now()})
        doc["last"] = lineage.now()
        store.write_json(key, doc)
        try:
            with trace.about(agents=[NAME], chat=chat_id, page=text[:120]):
                reply = {"role": "supervisor", "text": _ask(_prompt(doc["messages"], screen))}
        except Exception as e:
            reply = {"role": "failed", "text": str(e)[:600] or type(e).__name__}
        made = trace.calls(1, chat=chat_id)
        doc["messages"].append({**reply, "at": lineage.now(), "service": models.BACKENDS[models.backend()],
                                **({"call": made[0]["id"]} if made else {})})
        doc["last"] = lineage.now()
        store.write_json(key, doc)
    finally:
        _busy.discard(chat_id)
    return get(chat_id)

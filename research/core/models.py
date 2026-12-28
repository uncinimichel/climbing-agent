"""Where the agents' model calls go: Michel's Claude subscription, or Amazon Bedrock on his
AWS account (Michel, 2026-12-27: choose either one locally; the deployed app uses Bedrock).

Every agent and every helper calls `agents.claude_call(prompt, model, tools)`. That one
function asks `backend()` and sends the call to one of:

    subscription   the `claude` command, as before (agents.subscription_call)
    bedrock        one Claude model on Amazon Bedrock (BEDROCK_MODEL; call() below), for every agent

The choice is a person's (action models.choose), stored in _settings/model-backend.json with
its history, and written on every run. RESEARCH_MODEL_BACKEND gives the starting value;
RESEARCH_MODEL_BACKENDS limits what can be chosen (the server has no `claude` command).

A test passed on one backend proves nothing about the other: `label()` names the model a
report, a gate and a cached reply belong to, so each backend has its own gate.

Credentials for Bedrock, first found: AWS_BEARER_TOKEN_BEDROCK (a Bedrock API key, in the
environment or the git-ignored .env); RESEARCH_AWS_PROFILE (a profile of ~/.aws); or
RESEARCH_BEDROCK_ROLE=1 (the server's own AWS role, no key stored). Nothing else is tried,
so another AWS login on the machine is never used by accident.

Bedrock has no web search and no file reading of its own, so the two tools the agents use are
answered here: WebSearch by the app's search services, under their daily limits; Read only
for pictures inside the data folder that the prompt itself names.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

from research.core import store

BACKENDS = {"subscription": "Claude subscription", "bedrock": "Amazon Bedrock (AWS)"}
FILE = "_settings/model-backend.json"

# One model for every agent on Bedrock. Michel asked for Sonnet 5.6 (2026-12-27); AWS refused it to
# this account, so he chose Sonnet 4.6 until it opens (2026-12-28). To go back, change this one line:
# gates and stored replies carry the model's name, so nothing passes from one to the other.
# From London it is called through the global profile: AWS may process a call outside Europe.
BEDROCK_MODEL = "global.anthropic.claude-sonnet-4-6"
BEDROCK_LABEL = "bedrock-" + BEDROCK_MODEL.split("anthropic.", 1)[-1]
BEDROCK_REGION = "eu-west-2"
# Sonnet 4.6 at medium wrote 30,000 tokens for one long page ($0.47); at low, 11,000 ($0.17), with
# the same scores on the two tuning pages compared (2026-12-28). Try medium again with 5.6.
BEDROCK_EFFORT = "low"
BEDROCK_MAX_TOKENS = 64000
# Dollars a day (UTC) this app may spend on Bedrock, by its own estimate; then calls stop
# until the next day, like the subscription's limit. RESEARCH_BEDROCK_DAILY_USD changes it.
BEDROCK_DAILY_USD = 5.0
# $ per million tokens: input, output, cache write (5 min), cache read. Anthropic's list
# prices; AWS bills by its own price page, so sums made here are estimates.
PRICES = {"global.anthropic.claude-sonnet-4-6": {"input": 3.0, "output": 15.0, "cache_write": 3.75, "cache_read": 0.30},
          "global.anthropic.claude-sonnet-5-6": {"input": 2.0, "output": 10.0, "cache_write": 2.5, "cache_read": 0.10}}
PRICE = PRICES[BEDROCK_MODEL]      # a model without a price here stops the app at the start, not the limit later
BEDROCK_NAME = "Claude " + BEDROCK_MODEL.split("claude-", 1)[1].replace("-", " ", 1).replace("-", ".").title()     # Claude Sonnet 4.6
MAX_TOOL_ROUNDS = 20
IMAGE_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}
IMAGE_MAX = 3_500_000           # bytes; larger pictures are made smaller before they are sent
INPUT_MARK = "=================== The input ==================="   # agents.render_together: rules before it, the page after

CLIENT = None                   # tests put a stand-in here
_client: dict = {}
_lock = threading.Lock()


# ---------------------------------------------------------------- the choice --

def allowed() -> list[str]:
    names = [b.strip() for b in (os.environ.get("RESEARCH_MODEL_BACKENDS") or "").split(",") if b.strip()]
    return [b for b in names if b in BACKENDS] or list(BACKENDS)


def _doc() -> dict:
    return store.read_json(FILE) if store.exists(FILE) else {"backend": None, "history": []}


def backend() -> str:
    for b in (_doc().get("backend"), os.environ.get("RESEARCH_MODEL_BACKEND")):
        if b in allowed():
            return b
    return allowed()[0]


def choose(name: str, actor: dict) -> dict:
    if name not in allowed():
        raise ValueError(f"{name!r} cannot be chosen here; have {', '.join(allowed())}")
    doc, old = _doc(), backend()
    doc["backend"] = name
    doc["history"].append({"old": old, "new": name, "actor": actor,
                           "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    store.write_json(FILE, doc)
    return status()


def label(model: str | None) -> str | None:
    """The name reports, gates and stored replies use for `model` as it runs now. Unchanged
    on the subscription; on Bedrock the model that really answers."""
    if model is None or backend() != "bedrock" or model.startswith("bedrock-"):
        return model
    return BEDROCK_LABEL


def is_bedrock_label(model: str) -> bool:
    return model.startswith("bedrock-")


def in_force() -> dict:
    """Written on every run that starts."""
    return {"backend": "bedrock", "model": BEDROCK_MODEL, "effort": BEDROCK_EFFORT} if backend() == "bedrock" \
        else {"backend": "subscription"}


def _env(name: str) -> str | None:
    from research import search
    return search._env(name)


def ready(name: str) -> tuple[bool, str]:
    if name == "subscription":
        return (True, "uses the claude command signed in on this computer") if shutil.which("claude") \
            else (False, "the claude command is not on this computer")
    if _env("AWS_BEARER_TOKEN_BEDROCK"):
        return True, "a Bedrock API key is set"
    if os.environ.get("RESEARCH_AWS_PROFILE"):
        return True, "uses an AWS profile of this computer"
    if os.environ.get("RESEARCH_BEDROCK_ROLE") == "1":
        return True, "uses the server's own AWS role"
    return False, "no key yet: add AWS_BEARER_TOKEN_BEDROCK=<your Bedrock API key> to the .env file of the project"


def daily_limit() -> float:
    try:
        return float(os.environ.get("RESEARCH_BEDROCK_DAILY_USD") or BEDROCK_DAILY_USD)
    except ValueError:
        return BEDROCK_DAILY_USD


def monthly_limit() -> float | None:
    """Dollars a calendar month (UTC), or None for no monthly limit. Set on the online server
    (infra/research-server/prepare.sh). A value that is not a number stops spending: 0."""
    v = os.environ.get("RESEARCH_BEDROCK_MONTHLY_USD")
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        return 0.0


def status() -> dict:
    from research.core import usage
    now = backend()
    return {"backend": now, "label": BACKENDS[now], "model": BEDROCK_MODEL if now == "bedrock" else None,
            "choices": [{"id": b, "label": BACKENDS[b], "ready": ready(b)[0], "why": ready(b)[1]} for b in allowed()],
            "bedrock": {"model": BEDROCK_MODEL, "name": BEDROCK_NAME, "spent_today_usd": round(usage.spent_today(), 2), "daily_limit_usd": daily_limit(),
                        "spent_this_month_usd": round(usage.spent_this_month(), 2), "monthly_limit_usd": monthly_limit()}}


# ---------------------------------------------------------------- Bedrock --

def _get_client():
    if CLIENT is not None:
        return CLIENT
    from research.core.agents import UsageLimitError
    ok, why = ready("bedrock")
    if not ok:
        raise UsageLimitError(f"Amazon Bedrock is not set up: {why}")
    from anthropic import AnthropicBedrock
    region = os.environ.get("RESEARCH_BEDROCK_REGION") or BEDROCK_REGION
    key, profile = _env("AWS_BEARER_TOKEN_BEDROCK"), os.environ.get("RESEARCH_AWS_PROFILE")
    sig = (key, profile, region)
    with _lock:
        if _client.get("sig") != sig:
            how = {"api_key": key} if key else {"aws_profile": profile} if profile else {}
            _client.update(sig=sig, client=AnthropicBedrock(aws_region=region, max_retries=6, timeout=900, **how))
        return _client["client"]


TOOLS = {
    "WebSearch": {"name": "WebSearch", "description": "Search the web. Returns results with title, address, snippet and date.",
                  "input_schema": {"type": "object", "additionalProperties": False, "required": ["query"],
                                   "properties": {"query": {"type": "string"},
                                                  "language": {"type": "string", "description": "two-letter language of the results, for example it"}}}},
    "Read": {"name": "Read", "description": "Open the picture file named in the input and look at it.",
             "input_schema": {"type": "object", "additionalProperties": False, "required": ["file_path"],
                              "properties": {"file_path": {"type": "string"}}}},
}
SEARCH_ORDER = ("serper", "exa")    # not SerpAPI: its small quota is shared with the flight monitor


def _web_search(inp: dict) -> str:
    from research import search
    from research.core import lineage
    q = str(inp.get("query") or "").strip()
    lang = str(inp.get("language") or "en")[:2].lower()
    if not q:
        raise ValueError("the query is empty")
    said = []
    for name in SEARCH_ORDER:
        if not search.ready(name):
            continue
        try:
            _, _, rows = search.BACKENDS[name](q, lang, 10)
        except Exception as e:
            said.append(f"{name}: {e}")
            continue
        store.append_jsonl(search.LEDGER, {"at": lineage.now(), "day": search._today(), "backend": name, "query": q,
                                           "lang": lang, "cached": False, "results": len(rows), "for": "agent on bedrock"})
        return json.dumps(rows, ensure_ascii=False)
    raise ValueError("no search service answered: " + ("; ".join(said) or "add SERPER_API_KEY or EXA_API_KEY"))


def _shrunk(data: bytes) -> tuple[bytes, str]:
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((2500, 2500))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=88)
    return out.getvalue(), "image/jpeg"


def _read_picture(inp: dict, prompt: str) -> list[dict]:
    named = str(inp.get("file_path") or "")
    path, root = Path(named).resolve(), store.root().resolve()
    ctype = IMAGE_TYPES.get(path.suffix.lower().lstrip("."))
    # a page's words cannot open another file: only a picture, in the data folder, that code named
    if not ctype or not path.is_relative_to(root) or json.dumps(named, ensure_ascii=False) not in prompt or not path.is_file():
        raise ValueError("only the picture named in the input can be opened")
    data = path.read_bytes()
    head = data[:12]      # the bytes decide the type: a file's name can be wrong
    ctype = ("image/jpeg" if head.startswith(b"\xff\xd8\xff") else "image/png" if head.startswith(b"\x89PNG") else
             "image/gif" if head.startswith(b"GIF8") else "image/webp" if head[:4] == b"RIFF" and head[8:12] == b"WEBP" else ctype)
    if len(data) > IMAGE_MAX:
        data, ctype = _shrunk(data)
    return [{"type": "image", "source": {"type": "base64", "media_type": ctype, "data": base64.b64encode(data).decode()}}]


def _content(prompt: str) -> list[dict]:
    """The prompt, unchanged, in one or two blocks: the rules before a page are the same for
    every page, so they are cached by Bedrock and cost a tenth or less on the next page."""
    at = prompt.find(INPUT_MARK)
    if at <= 0:
        return [{"type": "text", "text": prompt}]
    return [{"type": "text", "text": prompt[:at], "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": prompt[at:]}]


def cost(u) -> dict:
    n = {"input": getattr(u, "input_tokens", 0) or 0, "output": getattr(u, "output_tokens", 0) or 0,
         "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0,
         "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0}
    return {"tokens": n, "usd": round(sum(n[k] * PRICE[k] for k in n) / 1e6, 6)}


def call(prompt: str, model: str, tools: list[str], *, system: str | None = None, own_tools: list[dict] = (), run_tool=None) -> str:
    """See _call. `own_tools` and `run_tool(name, input) -> text`: tools the caller answers itself (the supervisor)."""
    from research.core import trace
    with trace.call(prompt, BEDROCK_LABEL, "bedrock", [*tools, *(["research"] if own_tools else [])]) as tc:
        return _call(tc, prompt, tools, system, list(own_tools), run_tool)


def _call(tc, prompt: str, tools: list[str], system, own_tools, run_tool) -> str:
    """One agent call on Bedrock: the same three arguments and the same answer (the reply's
    text) as the claude command. Every agent runs on BEDROCK_MODEL here, whatever its own
    model setting says."""
    import anthropic

    from research.core import usage
    from research.core.agents import SYSTEM_PROMPT, AgentError, UsageLimitError
    unknown = [t for t in tools if t not in TOOLS]
    if unknown:
        raise AgentError(f"no such tool on Bedrock: {', '.join(unknown)}")
    client, name = _get_client(), BEDROCK_LABEL
    messages = [{"role": "user", "content": _content(prompt)}]
    defs = [TOOLS[t] for t in tools] + own_tools
    extra = {"tools": defs} if defs else {}
    mine = {t["name"] for t in own_tools}
    system = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}] if system else SYSTEM_PROMPT
    total, usd, marked = {}, 0.0, None

    def stop(outcome, exc, message):
        usage.record(name, outcome, message)
        raise exc(message) from None
    for _ in range(MAX_TOOL_ROUNDS):
        month = monthly_limit()
        if month is not None and usage.spent_this_month() >= month:
            stop("limit", UsageLimitError, f"this month's limit of ${month:.2f} for Amazon Bedrock is reached (this app's own estimate); it opens again on the 1st, UTC")
        if usage.spent_today() >= daily_limit():
            stop("limit", UsageLimitError, f"today's limit of ${daily_limit():.2f} for Amazon Bedrock is reached (this app's own estimate); it opens again at midnight UTC")
        try:
            with client.messages.stream(model=BEDROCK_MODEL, max_tokens=BEDROCK_MAX_TOKENS, system=system,
                                        thinking={"type": "adaptive", "display": "summarized"},     # shown in the Debug panel
                                        output_config={"effort": BEDROCK_EFFORT}, messages=messages, **extra) as s:
                r = s.get_final_message()
        # A refused login or a busy service is not the agent's wrong answer: the batch stops
        # and carries on later, as with the subscription's limit.
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError) as e:
            stop("error", UsageLimitError, f"Amazon Bedrock refused the call ({e.status_code}): {str(e.message)[:250]}")
        except anthropic.RateLimitError as e:
            stop("limit", UsageLimitError, f"Amazon Bedrock is limiting calls: {str(e.message)[:250]}")
        except anthropic.APIStatusError as e:
            if e.status_code >= 500:
                stop("error", UsageLimitError, f"Amazon Bedrock is not answering ({e.status_code}): {str(e.message)[:250]}")
            stop("error", AgentError, f"Amazon Bedrock error {e.status_code}: {str(e.message)[:350]}")
        except anthropic.APIConnectionError as e:
            stop("error", UsageLimitError, f"Amazon Bedrock could not be reached: {str(e)[:250]}")
        paid = cost(r.usage)
        usage.record(name, "ok", **paid)
        total, usd = {k: total.get(k, 0) + v for k, v in paid["tokens"].items()}, usd + paid["usd"]
        for b in r.content:
            if b.type == "thinking":
                tc.step("reasoning", getattr(b, "thinking", "") or "")
            elif b.type == "text":
                tc.step("answer", b.text)
            elif b.type == "tool_use":
                tc.step("tool", b.input, b.name)
        if r.stop_reason == "tool_use":
            results = []
            for b in r.content:
                if b.type != "tool_use":
                    continue
                out = {"type": "tool_result", "tool_use_id": b.id}
                try:
                    if b.name in mine:
                        out["content"] = run_tool(b.name, b.input)
                    elif b.name not in tools:
                        raise ValueError("this agent does not have that tool")
                    else:
                        out["content"] = _web_search(b.input) if b.name == "WebSearch" else _read_picture(b.input, prompt)
                except Exception as e:
                    out.update(content=f"{type(e).__name__}: {str(e)[:300]}", is_error=True)
                tc.step("result", out["content"] if isinstance(out["content"], str) else "(the picture)")
                results.append(out)
            if own_tools and results:      # a long talk with tools is sent again each round: only its newest part at full price
                if marked is not None:
                    marked.pop("cache_control", None)
                marked = results[-1]
                marked["cache_control"] = {"type": "ephemeral"}
            messages += [{"role": "assistant", "content": r.content}, {"role": "user", "content": results}]
            continue
        if r.stop_reason != "end_turn":     # a refusal, or an answer cut at the length limit: never half an answer
            raise AgentError(f"the model stopped early: {r.stop_reason}")
        text = "".join(b.text for b in r.content if b.type == "text")
        if not text.strip():
            raise AgentError("the model gave an empty answer")
        tc.end("ok", tokens=total, usd=round(usd, 6))
        return text
    raise AgentError(f"no answer after {MAX_TOOL_ROUNDS} rounds of tool use")

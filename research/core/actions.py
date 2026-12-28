"""Action registry: the one door the CLI, web API and MCP server all go through.

A stage module declares actions:

    @action("leads.approve", stage="survey", summary="Approve a lead for capture",
            params={"type": "object", "required": ["research_id", "lead_id"],
                    "properties": {"research_id": {"type": "string"},
                                   "lead_id": {"type": "string"}}})
    def approve(actor, research_id, lead_id): ... return {...}

`dispatch(name, actor, **params)` then: validates the actor and params, checks
research/permissions.json, runs the function, appends one line to
research/<id>/log.jsonl (or _log.jsonl when no research id is known) and
returns the function's JSON-serialisable dict.

Modules under research/stages/ are imported on first use, so a new stage
never edits this file. permissions.json is the only shared file a stage adds
lines to.
"""
from __future__ import annotations

import importlib
import itertools
import json
import pkgutil
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import jsonschema

from research.core import ids, store, trace
from research.core.lineage import now

PERMISSIONS_PATH = Path(__file__).resolve().parents[1] / "permissions.json"
ACTOR_KINDS = ("human", "agent")
GLOBAL_LOG = "research/_log.jsonl"


class PermissionDenied(Exception):
    pass


class ActionError(Exception):
    """Bad call: unknown action, invalid params or actor."""


@dataclass
class Action:
    name: str
    stage: str
    summary: str
    params: dict
    fn: Callable = field(repr=False)


REGISTRY: dict[str, Action] = {}
_loaded = False
RUNNING: dict[int, tuple[str, float]] = {}   # the actions this process is running now: token -> (name, started)
_token = itertools.count()


def action(name: str, *, stage: str, summary: str, params: dict | None = None):
    """Register fn(actor, **params) -> dict as action `name`."""
    schema = params or {"type": "object", "properties": {}}

    def deco(fn):
        if name in REGISTRY and REGISTRY[name].fn is not fn:
            raise ActionError(f"action {name!r} registered twice")
        REGISTRY[name] = Action(name, stage, summary, schema, fn)
        return fn
    return deco


def load_stages() -> None:
    """Import every module in research.stages (once)."""
    global _loaded
    if _loaded:
        return
    import research.stages as pkg
    for m in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"{pkg.__name__}.{m.name}")
    _loaded = True


def permissions() -> dict[str, list[str]]:
    return json.loads(PERMISSIONS_PATH.read_text())


def allowed(name: str, actor: dict) -> bool:
    return actor.get("kind") in permissions().get(name, [])


def list_actions(actor_kind: str | None = None) -> list[dict]:
    """Registered actions, optionally only those this actor kind may call
    (the MCP server registers only the agent-callable ones)."""
    load_stages()
    perms = permissions()
    return [{"name": a.name, "stage": a.stage, "summary": a.summary, "params": a.params,
             "actors": perms.get(a.name, [])}
            for a in sorted(REGISTRY.values(), key=lambda a: a.name)
            if actor_kind is None or actor_kind in perms.get(a.name, [])]


def check_actor(actor) -> dict:
    if (not isinstance(actor, dict) or actor.get("kind") not in ACTOR_KINDS
            or not isinstance(actor.get("name"), str) or not actor["name"]):
        raise ActionError(f'actor must be {{"kind": "human"|"agent", "name": "..."}}, got {actor!r}')
    return {"kind": actor["kind"], "name": actor["name"]}


def require_human(actor: dict, what: str) -> None:
    """For field-level rules inside an action, e.g. anything in the descent
    section. Raises PermissionDenied; dispatch logs it."""
    if actor.get("kind") != "human":
        raise PermissionDenied(f"{what} is human only (actor {actor.get('kind')}:{actor.get('name')})")


def _log(research_id: str | None, entry: dict) -> None:
    key = GLOBAL_LOG
    if research_id and ids.is_research_id(research_id):
        key = f"{ids.research_prefix(research_id)}/log.jsonl"
    store.append_jsonl(key, entry)


def dispatch(name: str, actor: dict, /, **params) -> dict:
    # positional-only: a param called "name" or "actor" can never replace these two
    load_stages()
    from research import settings
    settings.apply()          # a person's overrides from the Rules screen, before anything runs
    actor = check_actor(actor)
    rid = params.get("research_id")
    entry = {"at": now(), "actor": actor, "action": name, "params": params}

    def fail(outcome: str, exc: Exception):
        _log(rid, {**entry, "outcome": outcome, "error": str(exc)})
        raise exc

    act = REGISTRY.get(name)
    perms = permissions()
    if act is None and name not in perms:
        fail("error", ActionError(f"unknown action {name!r}"))
    if name not in perms:
        fail("denied", PermissionDenied(f"action {name!r} is not in permissions.json"))
    if actor["kind"] not in perms[name]:
        fail("denied", PermissionDenied(
            f"{actor['kind']} {actor['name']!r} may not call {name!r} (allowed: {', '.join(perms[name]) or 'nobody'})"))
    if act is None:
        fail("error", ActionError(f"action {name!r} is in permissions.json but no stage module defines it yet"))
    try:
        jsonschema.validate(params, act.params)
    except jsonschema.ValidationError as e:
        fail("error", ActionError(f"{name}: invalid params: {e.message}"))
    token = next(_token)
    RUNNING[token] = (name, time.monotonic())
    try:
        with trace.about(action=name, research_id=rid):
            result = act.fn(actor, **params)
    except PermissionDenied as e:
        fail("denied", e)
    except Exception as e:
        _log(rid, {**entry, "outcome": "error", "error": f"{type(e).__name__}: {e}",
                   "trace": traceback.format_exc(limit=3)})
        raise
    finally:
        RUNNING.pop(token, None)
    if not isinstance(result, dict):
        raise ActionError(f"{name} returned {type(result).__name__}, expected dict")
    json.dumps(result)  # must be JSON-serialisable
    _log(result.get("research_id") or rid, {**entry, "outcome": "ok"})
    return result

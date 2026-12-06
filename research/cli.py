"""Command line door:

    python -m research <action> --actor-kind human|agent [--actor-name NAME] key=value ...
    python -m research actions            # list actions and who may call them

Who is acting: --actor-kind, else env RESEARCH_ACTOR_KIND (and RESEARCH_ACTOR_NAME).
Without either, only an interactive terminal counts as a human; a script or an agent
(standard input not a terminal) is refused, so it is never logged as a human by default.
The name is --actor-name, else RESEARCH_ACTOR_NAME, else the OS user.

Values are converted with the action's params schema: numbers, integers and
booleans as typed; arrays and objects as JSON, or a comma list for arrays of
strings. Prints the result as JSON; errors go to stderr with exit code 1.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

from research.core import actions


def _convert(value: str, prop: dict):
    t = prop.get("type")
    if t == "integer":
        return int(value)
    if t == "number":
        f = float(value)
        return int(f) if f.is_integer() and "." not in value else f
    if t == "boolean":
        return value.lower() in ("1", "true", "yes", "y")
    if t in ("array", "object"):
        if value.startswith(("[", "{")):
            return json.loads(value)
        if t == "array":
            return [v.strip() for v in value.split(",") if v.strip()]
    return value


def parse_params(name: str, pairs: list[str]) -> dict:
    props = actions.REGISTRY[name].params.get("properties", {}) if name in actions.REGISTRY else {}
    out = {}
    for pair in pairs:
        if "=" not in pair:
            raise SystemExit(f"expected key=value, got {pair!r}")
        k, v = pair.split("=", 1)
        out[k] = _convert(v, props.get(k, {}))
    return out


def resolve_actor(kind: str | None, name: str | None, *, env=None, interactive=None):
    """(actor, None) or (None, reason). See the module docstring for the order."""
    env = os.environ if env is None else env
    interactive = sys.stdin.isatty() if interactive is None else interactive
    name = name or env.get("RESEARCH_ACTOR_NAME") or getpass.getuser()
    if kind is None:
        kind = env.get("RESEARCH_ACTOR_KIND") or None
        if kind is not None and kind not in actions.ACTOR_KINDS:
            return None, f"RESEARCH_ACTOR_KIND={kind!r} is not one of {', '.join(actions.ACTOR_KINDS)}"
    if kind is None:
        if not interactive:
            return None, ("no actor given: pass --actor-kind agent (or human) and --actor-name, or set "
                          "RESEARCH_ACTOR_KIND / RESEARCH_ACTOR_NAME; only an interactive terminal defaults to human")
        kind = "human"
    if kind == "human":
        from research import humankey
        if humankey.is_set() and not humankey.check(env.get("RESEARCH_HUMAN_KEY")):
            return None, ("a human key is set (research/humankey.py): acting as a person needs RESEARCH_HUMAN_KEY "
                          "set to it in your own terminal; an agent passes --actor-kind agent")
    return {"kind": kind, "name": name}, None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m research")
    ap.add_argument("action")
    ap.add_argument("--actor-kind", choices=actions.ACTOR_KINDS, default=None)
    ap.add_argument("--actor-name", default=None)
    ap.add_argument("params", nargs="*", help="key=value")
    a = ap.parse_args(argv)
    actions.load_stages()
    if a.action == "actions":
        print(json.dumps(actions.list_actions(), indent=2))
        return 0
    actor, why = resolve_actor(a.actor_kind, a.actor_name)
    if actor is None:
        print(json.dumps({"error": "NoActor", "message": why}), file=sys.stderr)
        return 2
    try:
        result = actions.dispatch(a.action, actor, **parse_params(a.action, a.params))
    except Exception as e:
        print(json.dumps({"error": type(e).__name__, "message": str(e)}), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0

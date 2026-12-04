"""Settings a person changes from the Rules screen (decided by Michel, 2026-12-04: "I want
everything to be configurable so we can do multiple experiments in prod").

Every constant the Rules screen lists, and every agent's model and pass marks, can be
overridden without a code change. An override:

  - is stored in the data root at _settings/overrides.json, with a history entry saying
    who changed what, from what to what, when, and why (a note is required);
  - must have the same type as the value in the code (a number stays a number);
  - is applied before every action runs, and is written into the log of every run that
    starts while it is active, so an experiment's results can be traced to its settings;
  - can be reset to the value in the code.

What cannot be overridden: the hard rules (they are code, not values), who may call which
action (permissions.json), and anything that is not a plain value. Changing an agent's pass
marks or model closes that agent's gate until its eval has been run again: a gate opened
under other marks proves nothing about the new ones.

    key of a constant      "<module>.<NAME>"              research.stages.capture.SITE_PAGES
    key of an agent value  "agent:<name>:model"           agent:grades:model
                           "agent:<name>:pass_marks.<metric>"
"""
from __future__ import annotations

import importlib
import json
import re
import time

from research.core import store

FILE = "_settings/overrides.json"
_DEFAULTS: dict[str, object] = {}
_applied: dict[str, object] = {}
_seen = None
AGENT_KEY = re.compile(r"^agent:([a-z0-9-]+):(model|pass_marks\.[a-z_]+)$")
CONST_KEY = re.compile(r"^(research(?:\.[a-z_]+)+)\.([A-Z][A-Z0-9_]*)$")


class SettingError(ValueError):
    pass


def load() -> dict:
    return store.read_json(FILE) if store.exists(FILE) else {"values": {}, "history": []}


def values() -> dict:
    return load()["values"]


def _simple(v) -> bool:
    return isinstance(v, (bool, int, float, str)) or (
        isinstance(v, (tuple, list, set, frozenset)) and all(isinstance(x, (str, int, float)) for x in v))


def _const(key: str):
    m = CONST_KEY.match(key)
    if not m:
        raise SettingError(f"not a setting key: {key!r}")
    try:
        mod = importlib.import_module(m.group(1))
    except ImportError as e:
        raise SettingError(f"no module {m.group(1)}") from e
    if not hasattr(mod, m.group(2)):
        raise SettingError(f"{m.group(1)} has no value {m.group(2)}")
    return mod, m.group(2)


def default_of(key: str):
    """The value in the code (not the override)."""
    if key not in _DEFAULTS:
        mod, name = _const(key)
        _DEFAULTS[key] = getattr(mod, name)
    return _DEFAULTS[key]


def coerce(value, like):
    """`value` as the type of `like`, or SettingError: a number stays a number."""
    if isinstance(like, bool):
        if isinstance(value, bool):
            return value
    elif isinstance(like, int):
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    elif isinstance(like, float):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    elif isinstance(like, str):
        if isinstance(value, str):
            return value
    elif isinstance(like, (tuple, list, set, frozenset)):
        if isinstance(value, (list, tuple)) and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for x in value):
            return type(like)(value)
    raise SettingError(f"wrong type: the value in the code is {type(like).__name__} ({like!r}), got {value!r}")


def apply() -> None:
    """Put the active overrides onto the modules (and take off the ones that were reset).
    Cheap: does nothing unless the file changed."""
    global _seen
    p = store.root() / FILE
    stamp_ = (str(p), p.stat().st_mtime_ns) if p.exists() else (str(p), None)
    if stamp_ == _seen:
        return
    vals = values() if p.exists() else {}
    for key in list(_applied):
        if key not in vals:                      # reset: back to the value in the code
            mod, name = _const(key)
            setattr(mod, name, _DEFAULTS[key])
            del _applied[key]
    for key, v in vals.items():
        if AGENT_KEY.match(key):
            continue
        try:
            mod, name = _const(key)
            new = coerce(v, default_of(key))
        except SettingError:
            continue                             # a value the code no longer has: ignored, still listed
        setattr(mod, name, new)
        _applied[key] = new
    _seen = stamp_


def agent_cfg(name: str, cfg: dict) -> dict:
    """An agent's config with a person's overrides (model, pass marks) applied."""
    vals = values() if store.exists(FILE) else {}
    mine = {k: v for k, v in vals.items() if k.startswith(f"agent:{name}:")}
    if not mine:
        return cfg
    cfg = {**cfg, "pass_marks": dict(cfg.get("pass_marks") or {})}
    for k, v in mine.items():
        what = AGENT_KEY.match(k).group(2)
        if what == "model":
            cfg["model"] = v
        else:
            cfg["pass_marks"][what.split(".", 1)[1]] = v
    return cfg


def agent_changed_at(name: str) -> float | None:
    """When a person last changed this agent's model or pass marks (seconds), or None."""
    times = [h["ts"] for h in load()["history"] if h["key"].startswith(f"agent:{name}:")] if store.exists(FILE) else []
    return max(times) if times else None


def _check(key: str, value):
    m = AGENT_KEY.match(key)
    if m:
        from research.core import agents
        cfg = json.loads((agents.AGENTS_DIR / m.group(1) / "agent.json").read_text()) \
            if (agents.AGENTS_DIR / m.group(1) / "agent.json").exists() else None
        if cfg is None:
            raise SettingError(f"no agent {m.group(1)!r}")
        if m.group(2) == "model":
            return coerce(value, "x"), cfg.get("model")
        metric = m.group(2).split(".", 1)[1]
        v = coerce(value, 1.0)
        if not 0.0 <= v <= 1.0:
            raise SettingError("a pass mark is a share between 0 and 1")
        return v, (cfg.get("pass_marks") or {}).get(metric)
    like = default_of(key)
    if not _simple(like):
        raise SettingError(f"{key} is not a plain value and cannot be set from the screen")
    v = coerce(value, like)
    return (list(v) if isinstance(v, (tuple, set, frozenset)) else v), like


def set_value(key: str, value, actor: dict, note: str) -> dict:
    if not note or len(note.strip()) < 5:
        raise SettingError("a note is needed: say why the value is changed (what the experiment is)")
    new, default = _check(key, value)
    doc = load()
    old = doc["values"].get(key, default)
    doc["values"][key] = new
    doc["history"].append({"key": key, "old": _plain(old), "new": new, "default": _plain(default), "actor": actor,
                           "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ts": time.time(), "note": note.strip()})
    store.write_json(FILE, doc)
    apply()
    return {"key": key, "old": _plain(old), "new": new, "default": _plain(default)}


def reset(key: str, actor: dict, note: str) -> dict:
    doc = load()
    if key not in doc["values"]:
        raise SettingError(f"{key} is not overridden")
    old = doc["values"].pop(key)
    doc["history"].append({"key": key, "old": old, "new": None, "reset": True, "actor": actor,
                           "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ts": time.time(), "note": (note or "reset").strip()})
    store.write_json(FILE, doc)
    apply()
    return {"key": key, "old": old, "reset": True}


def _plain(v):
    return sorted(v, key=str) if isinstance(v, (set, frozenset)) else list(v) if isinstance(v, tuple) else v


def active() -> dict:
    """The overrides in force now: written into every run's log."""
    return dict(values()) if store.exists(FILE) else {}

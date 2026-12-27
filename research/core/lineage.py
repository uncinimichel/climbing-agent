"""Lineage: every artefact carries who made it, in which run, from what.

JSON artefacts get a top-level "lineage" object. Byte artefacts (raw HTML,
images, PDFs) get a sidecar "<key>.lineage.json" holding the same object.

    lineage = {research_id, run, stage, created_at, actor, derived_from: [keys]}

A capture is the root of every chain: stage "capture", derived_from [].
"""
from __future__ import annotations

import time

from research.core import ids, store

SIDECAR = ".lineage.json"


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def envelope(*, research_id: str, run: str, stage: str, actor: dict,
             derived_from=(), gate: str | None = None) -> dict:
    """gate="ungated": made by an agent that has not passed its test-split eval
    (research.core.gate); review shows it and publish refuses it without a human's
    accept_ungated."""
    env = {"research_id": research_id, "run": run, "stage": stage,
           "created_at": now(), "actor": dict(actor),
           "derived_from": list(derived_from)}
    if gate:
        env["gate"] = gate
    return env


def _settings_in_force() -> dict:
    """The overrides a person set on the Rules screen that are active as this run starts:
    kept with the run so an experiment's output can be traced to its settings."""
    from research import settings
    from research.core import models
    on = settings.active()
    return {"model_backend": models.in_force(), **({"settings_overridden": on} if on else {})}


def start_run(research_id: str, stage: str, actor: dict, params: dict | None = None) -> str:
    """Mint the next run id for stage (e.g. "extract-2") and record it under
    research/<id>/runs/<run>.json. Never reuses a number."""
    prefix = f"{ids.research_prefix(research_id)}/runs"
    while True:
        existing = [k.rsplit("/", 1)[1][:-5] for k in store.list_keys(prefix) if k.endswith(".json")]
        run = ids.run_id(stage, existing)
        try:
            store.write_json(f"{prefix}/{run}.json",
                             {"research_id": research_id, "run": run, "stage": stage,
                              "started_at": now(), "actor": dict(actor), "params": params or {},
                              **_settings_in_force()},
                             overwrite=False)
            return run
        except FileExistsError:
            continue


def write_json(key: str, doc: dict, *, research_id: str, run: str, stage: str,
               actor: dict, derived_from=(), overwrite: bool = True, gate: str | None = None) -> str:
    out = dict(doc)
    out["lineage"] = envelope(research_id=research_id, run=run, stage=stage,
                              actor=actor, derived_from=derived_from, gate=gate)
    return store.write_json(key, out, overwrite=overwrite)


def write_bytes(key: str, data: bytes, *, research_id: str, run: str, stage: str,
                actor: dict, derived_from=(), overwrite: bool = True, gate: str | None = None) -> str:
    store.write_bytes(key, data, overwrite=overwrite)
    store.write_json(key + SIDECAR, envelope(research_id=research_id, run=run, stage=stage,
                                             actor=actor, derived_from=derived_from, gate=gate))
    return key


def read(key: str, memo: dict | None = None) -> dict | None:
    """The lineage envelope of any artefact, or None if it has none. memo: a dict the caller
    owns for one read-only pass over many artefacts that share ancestors (never across a write)."""
    if memo is not None and key in memo:
        return memo[key]
    env = None
    if store.exists(key + SIDECAR):
        env = store.read_json(key + SIDECAR)
    elif key.endswith(".json") and store.exists(key):
        # only the envelope, remembered while the file is unchanged: drafts are large
        env = store.derived(key, "lineage", _envelope)
    if memo is not None:
        memo[key] = env
    return env


def _envelope(doc):
    return doc.get("lineage") if isinstance(doc, dict) else None


def walk(key: str, memo: dict | None = None) -> list[str]:
    """Every ancestor of key (breadth first, no duplicates, key excluded)."""
    seen, order, queue = {key}, [], [key]
    while queue:
        env = read(queue.pop(0), memo) or {}
        for parent in env.get("derived_from", []):
            if parent not in seen:
                seen.add(parent)
                order.append(parent)
                queue.append(parent)
    return order


def ungated(key: str, memo: dict | None = None) -> list[str]:
    """key and every ancestor of key whose lineage says gate "ungated"."""
    return [k for k in [key] + walk(key, memo) if (read(k, memo) or {}).get("gate") == "ungated"]


def captures(key: str) -> list[str]:
    """The captures key was built from: ancestors whose stage is "capture"
    (key itself if it is one)."""
    keys = [key] + walk(key)
    return [k for k in keys if (read(k) or {}).get("stage") == "capture"]

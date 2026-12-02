"""Eval harness: a hard gate on every agent.

Gold set (paths from agent.json "gold"; relative paths resolve against the
agent folder, "~" is expanded, so private gold can live in another repo):

    items  jsonl, one {"id": str, "input": ..., "expected": ...} per line
    split  json  {"dev": [ids], "test": [ids]}

Rule: only this harness reads the test split. `load_gold()` serves dev only;
tuning loops call it. `run_eval(..., split="test")` is the gate.

A scorer is scorer(expected, output) -> {metric: float in [0, 1], ...}. It may
add "hard_fail": True (e.g. one invented descent fact): the run then fails
whatever its scores. Item metrics are averaged and compared with
agent.json "pass_marks" ({metric: minimum}); every mark must be met.

The report goes to the store at _evals/<agent>/<date>-<model>-<split>.md
(numbered, never overwritten), with the per-item results (id, expected, output,
metrics, error) beside it as <same stem>.items.jsonl. Tuning reads dev files only.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

from research.core import agents, store

NO_GOLD = "no gold yet"


def _gold_paths(agent: str, agents_dir: Path | None) -> tuple[Path | None, Path | None]:
    a = agents.load(agent, agents_dir)
    gold = a["config"].get("gold") or {}

    def resolve(p):
        if not p:
            return None
        p = Path(p).expanduser()
        return p if p.is_absolute() else a["dir"] / p
    return resolve(gold.get("items")), resolve(gold.get("split"))


def _load(agent: str, split: str, agents_dir: Path | None) -> list[dict] | None:
    items_p, split_p = _gold_paths(agent, agents_dir)
    if not items_p or not split_p or not items_p.exists() or not split_p.exists():
        return None
    wanted = set(json.loads(split_p.read_text()).get(split, []))
    items = [json.loads(line) for line in items_p.read_text().splitlines() if line.strip()]
    return [it for it in items if it["id"] in wanted]


def load_gold(agent: str, split: str = "dev", *, agents_dir: Path | None = None) -> list[dict] | None:
    """Gold items for tuning. Only the dev split; None when there is no gold yet."""
    if split != "dev":
        raise PermissionError("only the eval harness reads the test split; use run_eval()")
    return _load(agent, split, agents_dir)


def run_eval(agent: str, scorer: Callable[[object, object], dict], *, split: str = "test",
             fn: Callable[[object], object] | None = None, model: str | None = None,
             agents_dir: Path | None = None, call=None) -> dict:
    """Score `fn` (default: run_agent(agent, ...)) on a gold split and gate it.

    Returns {"agent", "split", "model", "status": "pass"|"fail"|"no gold yet"|"no pass marks",
             "passed": bool, "metrics", "hard_fails", "errors", "n", "report"}.
    """
    cfg = agents.load(agent, agents_dir)["config"]
    model = model or cfg.get("model", "unknown")
    marks = cfg.get("pass_marks") or {}
    result = {"agent": agent, "split": split, "model": model, "pass_marks": marks,
              "metrics": {}, "hard_fails": [], "errors": [], "n": 0, "passed": False}
    items = _load(agent, split, agents_dir)
    if not items:
        result["status"] = NO_GOLD
        result["report"] = _report(result)
        return result
    if fn is None:
        def fn(inp):
            return agents.run_agent(agent, inp, model=model, agents_dir=agents_dir, call=call)

    sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    rows = []
    for it in items:
        output, error = None, None
        try:
            output = fn(it["input"])
            scores = scorer(it["expected"], output)
        except Exception as e:  # a crash scores zero on every mark
            error = f"{type(e).__name__}: {e}"
            result["errors"].append(f"{it['id']}: {error}")
            scores = {m: 0.0 for m in marks}
        hard = bool(scores.pop("hard_fail", False))
        if hard:
            result["hard_fails"].append(it["id"])
        rows.append({"id": it["id"], "expected": it["expected"], "output": output,
                     "metrics": dict(scores), "hard_fail": hard, "error": error})
        for m, v in scores.items():
            sums[m] = sums.get(m, 0.0) + float(v)
            counts[m] = counts.get(m, 0) + 1
    result["n"] = len(items)
    # each metric is averaged over the items that report it (a recall over topo
    # pictures is not reported for non-topo items); a crash reports 0 on every mark
    result["metrics"] = {m: round(v / counts[m], 4) for m, v in sums.items()}
    if not marks:
        result["status"] = "no pass marks"
    else:
        ok = not result["hard_fails"] and all(result["metrics"].get(m, 0.0) >= v for m, v in marks.items())
        result["passed"] = ok
        result["status"] = "pass" if ok else "fail"
    result["report"] = _report(result)
    result["items_file"] = _items(result["report"], rows)
    return result


def _items(report_key: str, rows: list[dict]) -> str:
    """Per-item results beside the report: <report stem>.items.jsonl. A test-split file
    is written for the record; tuning loops must not read it."""
    key = report_key[:-3] + ".items.jsonl"
    data = "".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows).encode()
    return store.write_bytes(key, data)


def _report(r: dict) -> str:
    lines = [f"# Eval: {r['agent']} on {r['split']}", "",
             f"- date: {time.strftime('%Y-%m-%d %H:%M')}", f"- model: {r['model']}",
             f"- items: {r['n']}", f"- status: **{r['status']}**", ""]
    if r["metrics"] or r["pass_marks"]:
        lines += ["| metric | score | pass mark |", "|---|---|---|"]
        for m in sorted(set(r["metrics"]) | set(r["pass_marks"])):
            lines.append(f"| {m} | {r['metrics'].get(m, '-')} | {r['pass_marks'].get(m, '-')} |")
        lines.append("")
    if r["hard_fails"]:
        lines += ["## Hard fails (descent rule or other zero-tolerance)", ""] + [f"- {i}" for i in r["hard_fails"]] + [""]
    if r["errors"]:
        lines += ["## Errors", ""] + [f"- {e}" for e in r["errors"]] + [""]
    stem = f"{time.strftime('%Y-%m-%d')}-{r['model']}-{r['split']}"
    data = "\n".join(lines).encode()
    try:
        return store.write_bytes(f"_evals/{r['agent']}/{stem}.md", data, overwrite=False)
    except FileExistsError:  # same day, model and split again: <stem>-2.md, -3.md ...
        return store.write_bytes_numbered(f"_evals/{r['agent']}", stem, data, ext="md", start=2)

"""Score the live page reader on a fixed sample of tuning pages, beside the seven separate
agents it replaced (their marks of 2026-12-18, same pages, are read from the stored results).

    PYTHONPATH=. agent/.venv/bin/python -m research.experiments.one_reader [--pages 40] [--name live]

Every topic goes through topics.process and its own scorer, exactly as its gate does. Pages
are picked by hash, the same ids every run, from the tuning half only. Nothing is written
to the agents' eval history (_evals/): results go to _experiments/one-reader/. Replies are
kept on disk (topics.kept), so a run stopped by the usage limit carries on.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import threading
import time

from research.core import agents, evalkit, store
from research.stages import topics

OUT = "_experiments/one-reader"


def run(pages: int = 40, name: str = "live") -> dict:
    real = evalkit._load, evalkit._report, evalkit._items, evalkit.WORKERS

    def load(agent, split, agents_dir, amend=True):
        if split != "dev":
            raise PermissionError("the experiment reads tuning pages only")
        items = real[0](agent, split, agents_dir, amend) or []
        return sorted(items, key=lambda it: hashlib.sha256(str(it["id"]).encode()).hexdigest())[:pages]
    cost, lock = {"calls": 0, "retries": 0, "prompt_chars": 0}, threading.Lock()

    def counted(prompt, model, tools):
        with lock:
            cost["calls"] += 1
            cost["prompt_chars"] += len(prompt)
            cost["retries"] += "previous reply to these jobs was rejected" in prompt
        return agents.claude_call(prompt, model, tools)
    call, res = topics.kept(counted), {}
    evalkit._load, evalkit._report, evalkit._items, evalkit.WORKERS = load, (lambda r: None), (lambda *a: None), 6
    try:
        for t in topics.TOPICS:
            spec = importlib.util.spec_from_file_location(f"{t}_scorer", agents.load(t)["dir"] / "scorer.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            r = evalkit.run_eval(t, mod.score, split="dev", call=call,
                                 fn=lambda inp, t=t: topics.process(inp, source="gold", call=call, topics=(t,)))
            rows = {k: r[k] for k in ("n", "metrics", "errors", "hard_fails", "pass_marks")}
            res[t] = rows
            store.write_json(f"{OUT}/results-{name}.json", {**res, "_cost": cost}, overwrite=True)
            print(t, rows["metrics"], "hard:", rows["hard_fails"], "errors:", rows["errors"], flush=True)
    finally:
        evalkit._load, evalkit._report, evalkit._items, evalkit.WORKERS = real
    res["_cost"] = cost
    store.write_bytes(f"{OUT}/report-{name}.md", report(res, pages).encode(), overwrite=True)
    return res


def report(res: dict, pages: int) -> str:
    was = store.read_json(f"{OUT}/results.json") if store.exists(f"{OUT}/results.json") else {}
    f = lambda v: "" if v is None else f"{v:.2f}" if isinstance(v, float) else str(v)      # noqa: E731
    lines = [f"# The live page reader on {pages} tuning pages ({time.strftime('%Y-%m-%d')})", "",
             "| topic | mark | pass mark | seven agents, 2026-12-18 | one reader |", "|---|---|---|---|---|"]
    for t in topics.TOPICS:
        r, s = res[t], (was.get(t) or {}).get("seven") or {}
        for m in sorted(set(r["metrics"]) | set(s.get("metrics") or {})):
            lines.append(f"| {t} | {m} | {f(r['pass_marks'].get(m))} | {f((s.get('metrics') or {}).get(m))} | {f(r['metrics'].get(m))} |")
        lines.append(f"| {t} | errors / hard fails | | {s.get('errors')} / {s.get('hard_fails')} | {len(r['errors'])} / {len(r['hard_fails'])} |")
    c = res["_cost"]
    return "\n".join([*lines, "", f"Calls this run: {c['calls']} ({c['retries']} retries), {c['prompt_chars']:,} prompt characters."]) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=40)
    ap.add_argument("--name", default="live")
    a = ap.parse_args()
    print(report(run(a.pages, a.name), a.pages))

"""Recipe agent scorer and eval.

Gold (research/agents/recipe/gold.py, git-ignored research-data/_gold/recipe/): one item per
site sample set: {"id", "source", "kind", "domain", "input": <recipe agent input: outlines of
3 to 5 sample pages>, "expected": {"held": [OTHER pages of the site with known values:
{"id", "url", "cache", "group", "probes": [[field, kind, needle], ...]}], "samples": [...],
"needs_browser": bool, "needs_browser_reason"}}.

The agent's recipe is applied to the held pages (research.recipes.reading: the same code the
app reads pages with) and compared with the plain minimal text of the same page:

    content_kept          share of the expected values/quotes present in the minimal text
                          that are still present in the recipe's text. Pass mark 1.0 (zero
                          tolerance, judged on every item): this is the safety rule as a metric.
    clutter_removed       1 - recipe chars / minimal chars, mean over held pages (information).
    needs_browser_right   1 when the recipe says needs_browser exactly when the mechanical tag
                          on its sample pages does (information).
    applied               1 when the app's safety rule (reading.check, structural basis) would
                          apply the recipe's reading on the item's sample pages (information).
    reads                 1 when the recipe has reading instructions at all (information).

evaluate(split) first runs every item through the agent with replies cached on disk by a hash
of model + prompt (research-data/_gold/recipe/cache/); if the usage limit is hit it stops,
writes progress.json and NO report (no partial verdict). Then the harness (evalkit.run_eval)
scores from the cache only.

    agent/.venv/bin/python -m research.agents.recipe.scorer --split dev
"""
from __future__ import annotations

import argparse
import json
import time

from research.core import agents, evalkit, store

OUT = "_gold/recipe"
READING_KEYS = ("main_selector", "drop", "headings", "needs_browser", "needs_browser_reason")


def as_recipe(output: dict) -> dict:
    return {"kind": "site", "domain": "gold.invalid", **{k: output.get(k) for k in READING_KEYS}}


def score(expected: dict, output: dict) -> dict:
    from research.loops.cleanmodes import present
    from research.recipes import reading
    from research.stages import capture
    recipe = as_recipe(output or {})
    found = kept = 0
    clutter = []
    for h in expected.get("held") or []:
        raw = store.read_bytes(h["cache"])
        minimal = capture.clean_html(raw, h["url"], mode="minimal")
        text = reading.recipe_text(raw, h["url"], recipe)
        for f, k, n in h["probes"]:
            if present((f, k, n), minimal):
                found += 1
                kept += present((f, k, n), text)
        clutter.append(max(0.0, 1 - len(text) / max(len(minimal), 1)))
    samples = [{"url": s["url"], "raw": store.read_bytes(s["cache"])}
               for s in expected.get("samples") or [] if not s.get("needs_browser")]
    applied = reading.check({**recipe, "needs_browser": False}, samples)["applied"] if samples else False
    return {"content_kept": kept / found if found else 1.0,
            "clutter_removed": sum(clutter) / len(clutter) if clutter else 0.0,
            "needs_browser_right": 1.0 if bool(recipe.get("needs_browser")) == bool(expected.get("needs_browser")) else 0.0,
            "applied": 1.0 if applied else 0.0,
            "reads": 1.0 if reading.has_reading(recipe) else 0.0}


def explain(expected: dict, output: dict) -> list[dict]:
    """The expected values the recipe's text loses, page by page (for the dev failure list)."""
    from research.loops.cleanmodes import present
    from research.recipes import reading
    from research.stages import capture
    recipe = as_recipe(output or {})
    out = []
    for h in expected.get("held") or []:
        raw = store.read_bytes(h["cache"])
        minimal = capture.clean_html(raw, h["url"], mode="minimal")
        got = reading.read(raw, h["url"], recipe)
        lost = [{"field": f, "needle": str(n)[:120]} for f, k, n in h["probes"]
                if present((f, k, n), minimal) and not present((f, k, n), got["text"])]
        if lost:
            out.append({"url": h["url"], "lost": lost, "notes": got["notes"]})
    return out


def evaluate(split: str = "test", *, call=None, model: str | None = None, workers: int = 1) -> dict:
    """Run the recipe agent on one gold split and gate it. With call=None the real agent runs
    (claude -p, cached); a usage-limit stop returns {"status": "stopped"} and writes no report."""
    from research.loops.cleanmodes import Caller, UsageLimit
    cfg = agents.load("recipe")["config"]
    model = model or cfg.get("model")
    items = evalkit._load("recipe", split, None)   # the harness: the only reader of the test split
    if not items or call is not None:
        return evalkit.run_eval("recipe", score, split=split, model=model, call=call)
    caller = Caller(prefix=OUT)
    done, stopped = 0, None

    def warm(it):
        try:
            agents.run_agent("recipe", it["input"], model=model, call=caller)
        except agents.AgentError:
            pass   # scored as an error by the harness, from the same cached replies
    if workers > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for f in [pool.submit(warm, it) for it in items]:
                try:
                    f.result()
                    done += 1
                except UsageLimit as e:
                    stopped = str(e)
    else:
        for it in items:
            try:
                warm(it)
                done += 1
            except UsageLimit as e:
                stopped = str(e)
                break
    if stopped:
        prog = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "split": split, "model": model, "done": done,
                "of": len(items), "stopped": stopped, "calls": caller.calls, "cached": caller.cached}
        store.write_json(f"{OUT}/progress-{split}.json", prog)
        return {"status": "stopped", "passed": False, **prog}
    caller.dry_run = True   # every reply is on disk now: the harness scores from the cache
    r = evalkit.run_eval("recipe", score, split=split, model=model, call=caller)
    r["calls"], r["cached"] = caller.calls, caller.cached
    return r


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m research.agents.recipe.scorer")
    ap.add_argument("--split", default="test", choices=["dev", "test"])
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args(argv)
    r = evaluate(a.split, workers=a.workers)
    print(json.dumps({k: r.get(k) for k in ("status", "metrics", "report", "n", "errors", "calls", "cached",
                                            "stopped")}, indent=1, default=str))
    return r


if __name__ == "__main__":
    main()

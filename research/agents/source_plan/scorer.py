"""Source plan agent scorer and eval.

Gold (research/agents/source_plan/gold.py, git-ignored research-data/_gold/source_plan/): one item per
site sample set: {"id", "source", "kind", "domain", "input": <source plan agent input: outlines of
3 to 5 sample pages>, "expected": {"held": [OTHER pages of the site with known values:
{"id", "url", "cache", "group", "probes": [[field, kind, needle], ...]}], "samples": [...],
"needs_browser": bool, "needs_browser_reason"}}.

A source plan is a fetching plan, so the eval asks one thing: would the plan fetch the pages
that are known to hold route content? The held pages are such pages, and the agent never saw
them (only outlines of other pages of the same site).

    pages_found           share of the held pages' addresses the plan's `content` patterns
                          select (re.search, as the crawler does). Pass mark in agent.json.
                          A plan that says needs_browser on a site whose samples are tagged
                          so scores 1.0 (nothing can be fetched yet); a pattern that does
                          not compile scores 0.
    needs_browser_right   1 when the source plan says needs_browser exactly when the mechanical tag
                          on its sample pages does (information).
    junk_kept             share of typical non-content addresses (login, search, cart, tag,
                          account) the content patterns would also select: a sign of a
                          pattern that is too broad (information).

evaluate(split) first runs every item through the agent with replies cached on disk by a hash
of model + prompt (research-data/_gold/source_plan/cache/); if the usage limit is hit it stops,
writes progress.json and NO report (no partial verdict). Then the harness (evalkit.run_eval)
scores from the cache only.

    agent/.venv/bin/python -m research.agents.source_plan.scorer --split dev
"""
from __future__ import annotations

import argparse
import json
import re
import time
from urllib.parse import urljoin

from research.core import agents, evalkit, store

OUT = "_gold/source_plan"
JUNK_PATHS = ("/login", "/account/settings", "/search?q=climbing", "/cart", "/tag/news", "/wp-login.php")


def _selects(patterns, url: str) -> bool:
    return any(re.search(p, url) for p in patterns)


def score(expected: dict, output: dict) -> dict:
    out = output or {}
    patterns = [p for p in out.get("content") or [] if isinstance(p, str)]
    try:
        for p in patterns + list(out.get("follow") or []):
            re.compile(p)
        valid = True
    except re.error:
        valid = False
    says_nb, is_nb = bool(out.get("needs_browser")), bool(expected.get("needs_browser"))
    held = [h["url"] for h in expected.get("held") or []]
    if not valid:
        found = 0.0
    elif says_nb and is_nb:
        found = 1.0
    else:
        found = sum(_selects(patterns, u) for u in held) / len(held) if held else 1.0
    base = held[0] if held else "https://gold.invalid/"
    junk = [urljoin(base, j) for j in JUNK_PATHS]
    return {"pages_found": found,
            "needs_browser_right": 1.0 if says_nb == is_nb else 0.0,
            "junk_kept": sum(_selects(patterns, u) for u in junk) / len(junk) if valid else 1.0}


def explain(expected: dict, output: dict) -> list[dict]:
    """The held pages the plan would not fetch (for the dev failure list)."""
    patterns = (output or {}).get("content") or []
    try:
        return [{"url": h["url"], "content": patterns} for h in expected.get("held") or []
                if not _selects(patterns, h["url"])]
    except re.error as e:
        return [{"error": f"pattern does not compile: {e}", "content": patterns}]


def evaluate(split: str = "test", *, call=None, model: str | None = None, workers: int = 1) -> dict:
    """Run the source plan agent on one gold split and gate it. With call=None the real agent runs
    (claude -p, cached); a usage-limit stop returns {"status": "stopped"} and writes no report."""
    from research.loops.cleanmodes import Caller, UsageLimit
    cfg = agents.load("source_plan")["config"]
    model = model or cfg.get("model")
    items = evalkit._load("source_plan", split, None)   # the harness: the only reader of the test split
    if not items or call is not None:
        return evalkit.run_eval("source_plan", score, split=split, model=model, call=call)
    caller = Caller(prefix=OUT)
    done, stopped = 0, None

    def warm(it):
        try:
            agents.run_agent("source_plan", it["input"], model=model, call=caller)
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
    r = evalkit.run_eval("source_plan", score, split=split, model=model, call=caller)
    r["calls"], r["cached"] = caller.calls, caller.cached
    return r


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m research.agents.source_plan.scorer")
    ap.add_argument("--split", default="test", choices=["dev", "test"])
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args(argv)
    r = evaluate(a.split, workers=a.workers)
    print(json.dumps({k: r.get(k) for k in ("status", "metrics", "report", "n", "errors", "calls", "cached",
                                            "stopped")}, indent=1, default=str))
    return r


if __name__ == "__main__":
    main()

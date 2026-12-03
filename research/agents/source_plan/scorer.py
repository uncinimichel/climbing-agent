"""Source plan agent scorer and eval.

Gold (research/agents/source_plan/gold.py, git-ignored research-data/_gold/source_plan/): one
item per SITE, a small saved copy of it with every page labelled by code ("climbing", "other",
"unclear") and the site labelled by navigation style (the item's "source": single, list, deep,
paged, needs_browser). The agent saw outlines of the entry page and up to four sample pages.

The plan is REPLAYED on the saved copy, with the same crawler the app uses (engine.run): start
at the plan's start addresses (the copy's entry page when none of them was saved), follow
links as the plan says, within its depth and page limits. Pages outside the copy are unknown
and never counted.

    reached               share of the copy's climbing pages (other than the samples the agent
                          saw) that the replay fetches, as content or as an index page it
                          follows (a crag page that lists routes can fairly be either). This is the
                          mark: it fails when the patterns are wrong and also when the plan
                          cannot get there (wrong start, index pages not followed, too shallow).
                          Pass mark in agent.json. A plan that says needs_browser on a site
                          tagged so scores 1.0; a pattern that does not compile scores 0.
    pages_found           share of those pages the content patterns select, however they are
                          reached (information: tells a pattern fault from a navigation fault).
    junk_fetched          share of the pages the replay fetched that are labelled "other"
                          (information: a plan that is too broad).
    needs_browser_right   1 when the plan says needs_browser exactly when the mechanical tag
                          on the copy does (information).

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

from research.core import agents, evalkit, store

OUT = "_gold/source_plan"
def _selects(patterns, url: str) -> bool:
    return any(re.search(p, url) for p in patterns)


def replay(plan: dict, pages: list[dict], entry: str) -> dict:
    """Run the plan on a saved copy: {"content": [url], "fetched": [url]}."""
    from research.core import ids
    from research.source_plans import engine
    by = {ids.capture_id(p["url"]): p for p in pages}
    html = {p["url"]: ("".join(f'<a href="{u}">x</a>' for u in p["links"])).encode() for p in pages}

    def cap(url, is_content):
        p = by.get(ids.capture_id(url))
        if p is None:
            return {"manifest": {"url": url, "status": "unknown", "content_type": None}, "raw": None, "images": []}
        return {"manifest": {"url": p["url"], "status": "ok", "content_type": "text/html"}, "raw": html[p["url"]],
                "images": []}
    starts = [u for u in plan.get("start_urls") or [] if ids.capture_id(u) in by] or [entry]
    rec = {"domain": engine.domain_of(entry), "follow": plan.get("follow") or [], "content": plan.get("content") or [],
           "max_depth": int(plan.get("max_depth") or 0), "max_pages": int(plan.get("max_pages") or 1),
           "start_urls": starts}
    got = engine.run(rec, cap, max_pages=rec["max_pages"] + len(pages))   # unknown pages do not use up the limit
    ok = [m["url"] for m in got["pages"] if m["status"] == "ok"][:rec["max_pages"]]
    return {"content": [m["url"] for m in got["content"] if m["url"] in ok], "fetched": ok}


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
    pages = expected.get("pages") or []
    target = [p["url"] for p in pages if p["label"] == "climbing" and not p.get("sample")]
    other = {p["url"] for p in pages if p["label"] == "other"}
    m = {"needs_browser_right": 1.0 if says_nb == is_nb else 0.0}
    if not valid:
        return {**m, "reached": 0.0, "pages_found": 0.0, "junk_fetched": 1.0}
    if is_nb:
        return {**m, "reached": 1.0 if says_nb else 0.0}
    got = replay(out, pages, expected["start"])
    fetched = set(got["fetched"])
    if target:
        m["reached"] = sum(u in fetched for u in target) / len(target)
        m["pages_found"] = sum(_selects(patterns, u) for u in target) / len(target)
    if got["fetched"]:
        m["junk_fetched"] = sum(u in other for u in got["fetched"]) / len(got["fetched"])
    return m


def explain(expected: dict, output: dict) -> list[dict]:
    """The climbing pages the plan does not reach, and why (for the dev failure list)."""
    out = output or {}
    patterns = out.get("content") or []
    try:
        got = replay(out, expected.get("pages") or [], expected["start"])
    except re.error as e:
        return [{"error": f"pattern does not compile: {e}", "content": patterns}]
    fetched = set(got["fetched"])
    rows = []
    for p in expected.get("pages") or []:
        if p["label"] == "climbing" and not p.get("sample") and p["url"] not in fetched:
            why = ("content pattern matches but the crawl never gets there" if _selects(patterns, p["url"]) else
                   "no content or follow pattern gets it")
            rows.append({"url": p["url"], "depth": p["depth"], "why": why})
    return rows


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

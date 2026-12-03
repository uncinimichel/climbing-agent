"""extraction_not_worse for the recipe agent: the real extraction agent on a recipe's text
versus the plain minimal text, on DEV pages only (information; no pass mark).

    agent/.venv/bin/python -m research.agents.recipe.extraction_check [--items KEY] [--workers 3] [--dry-run]

Reads the per-item results of the latest recipe DEV eval (_evals/recipe/*-dev*.items.jsonl:
each row holds the recipe the agent wrote), applies each recipe to its item's held pages and,
where the recipe's text differs from the minimal text, runs extract.process on both and scores
them with the extraction scorer against the page's known values. A page whose recipe text
equals its minimal text is "same" (no call). Replies are cached by prompt hash in the
cleanmodes cache (research-data/_loops/cleanmodes/cache/: the minimal runs are usually there
already). At the usage limit it stops, writes progress.json and no verdict.

Per page: not_worse = the recipe text's mean extraction metric >= the minimal text's - TOL.
Report: research-data/_loops/recipe-extraction/<date>/report.{json,md}.
"""
from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor

from research.agents.extraction import scorer as xscorer
from research.agents.recipe.scorer import as_recipe
from research.core import agents, store
from research.loops import cleanmodes
from research.recipes import reading
from research.stages import capture, extract

OUT = "_loops/recipe-extraction"
TOL = 0.02
METRICS = ("name", "grade", "length", "pitches", "pitch_grade", "no_invented")


def latest_dev_items() -> str | None:
    keys = [k for k in store.list_keys("_evals/recipe") if k.endswith(".items.jsonl") and "-dev" in k.rsplit("/", 1)[1]]
    return sorted(keys)[-1] if keys else None


def _run(page: dict, text: str, caller, model: str) -> dict:
    inp = {"capture": f"_loops/cleanmodes/{page['id']}", "url": page["url"], "language_hint": None,
           "text": text, "pictures": []}
    try:
        got = extract.process(inp, source="gold", call=caller, model=model)
        s = xscorer.score(page["expected"], got)
        return {"metrics": {k: s.get(k, 0.0) for k in METRICS}, "error": None}
    except cleanmodes.UsageLimit:
        raise
    except Exception as e:
        return {"metrics": {k: 0.0 for k in METRICS}, "error": f"{type(e).__name__}: {str(e)[:200]}"}


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m research.agents.recipe.extraction_check")
    ap.add_argument("--items", default=None, help="a recipe DEV items file (default: the latest)")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true", help="cached replies only")
    a = ap.parse_args(argv)
    key = a.items or latest_dev_items()
    if not key or "-test" in key.rsplit("/", 1)[1]:
        raise SystemExit("no recipe DEV items file (run the dev eval first); test items are never used here")
    rows = store.read_jsonl(key)
    pages = {p["id"]: p for p in cleanmodes.pages()}
    model = agents.load("extraction")["config"]["model"]
    caller = cleanmodes.Caller(dry_run=a.dry_run)
    jobs = []
    for r in rows:
        if not r.get("output"):
            continue
        recipe = as_recipe(r["output"])
        for h in r["expected"].get("held") or []:
            page = pages.get(h["id"])
            if page is None:
                continue
            raw = store.read_bytes(h["cache"])
            m = capture.clean_html(raw, h["url"], mode="minimal")
            t = reading.recipe_text(raw, h["url"], recipe)
            jobs.append({"item": r["id"], "page": page, "minimal": m, "recipe": t, "same": m == t})
    out, stopped = [], None

    def one(j):
        if j["same"]:
            return {"item": j["item"], "page": j["page"]["id"], "same": True, "not_worse": 1.0}
        mm = _run(j["page"], j["minimal"], caller, model)
        rr = _run(j["page"], j["recipe"], caller, model)
        a_, b_ = (sum(x["metrics"].values()) / len(METRICS) for x in (mm, rr))
        return {"item": j["item"], "page": j["page"]["id"], "same": False, "minimal": mm, "recipe": rr,
                "minimal_mean": round(a_, 3), "recipe_mean": round(b_, 3), "not_worse": 1.0 if b_ >= a_ - TOL else 0.0,
                "chars": [len(j["minimal"]), len(j["recipe"])]}
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        for f in [pool.submit(one, j) for j in jobs]:
            try:
                out.append(f.result())
            except cleanmodes.UsageLimit as e:
                stopped = str(e)
    date = time.strftime("%Y-%m-%d")
    folder = f"{OUT}/{date}"
    meta = {"date": date, "items_file": key, "model": model, "pages": len(jobs), "done": len(out),
            "calls": caller.calls, "cached": caller.cached, "stopped": stopped}
    if stopped:
        store.write_json(f"{folder}/progress.json", {**meta, "rows": out})
        print(json.dumps(meta))
        return meta
    differ = [x for x in out if not x["same"]]
    report = {**meta, "same": len(out) - len(differ), "differ": len(differ),
              "extraction_not_worse": sum(x["not_worse"] for x in out) / len(out) if out else None,
              "not_worse_where_different": sum(x["not_worse"] for x in differ) / len(differ) if differ else None,
              "rows": out}
    store.write_json(f"{folder}/report.json", report)
    lines = [f"# Recipe text vs minimal text, extraction agent ({date}, {model})", "",
             f"Items file: `{key}`. Held pages: {len(out)}; recipe text identical to minimal on {report['same']}.",
             f"extraction_not_worse (all pages): {report['extraction_not_worse']}; where the text differs: "
             f"{report['not_worse_where_different']}. Calls made {caller.calls}, cached {caller.cached}.", "",
             "| item | page | minimal mean | recipe mean | not worse |", "|---|---|---|---|---|"]
    lines += [f"| {x['item']} | {x['page'][:40]} | {x['minimal_mean']} | {x['recipe_mean']} | {x['not_worse']:.0f} |" for x in differ]
    store.write_bytes(f"{folder}/report.md", ("\n".join(lines) + "\n").encode())
    print("\n".join(lines))
    return report


if __name__ == "__main__":
    main()

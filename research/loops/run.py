"""The self-improvement loop for one agent (spec "Self-improvement loops").

    python -m research.loops.run <agent> [--rounds 1] [--max-calls 60] [--limit N] [--model M]

One round:
  1. run the agent's eval on the DEV split (the first round uses the tracked prompt; later
     rounds start from the previous round's proposal and its scores);
  2. read the per-item results file of that dev eval and group the failures;
  3. ask the prompt-improver agent for a full revised prompt and a change note;
  4. re-run the dev eval with the proposed prompt, from a temporary copy of the agent
     folder (the tracked prompt.md is never written), and record the after metrics.

Everything goes to research-data/_loops/<agent>/<date>[-n]/: proposal.json (before and
after metrics, failure groups with example ids, change notes, notes for a human, calls
spent), round-<k>/prompt.md for every round and prompt.md (the best round's prompt).

Hard limits:
  - never edits the tracked prompt, the gold, the pass marks, the scorer or any schema;
  - never reads the test split: gold comes from evalkit.load_gold (dev only) and the
    temporary copy's split file lists dev ids only;
  - stops at --max-calls model calls (default 60) for the whole run; the dev items used
    per eval are cut so every planned eval fits (--limit overrides).
Accepting a proposal is a separate, human step: python -m research.loops.accept.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import random
import shutil
import tempfile
import time
from pathlib import Path

from research.core import agents, evalkit, store

IMPROVER = "prompt-improver"
REAL_AGENTS_DIR = agents.AGENTS_DIR
IN_MARK, OUT_MARK = "[[INPUT]]", "[[OUTPUT_SCHEMA]]"
EXAMPLES = 3          # example items per failure group sent to the improver
EXCERPT = 1200        # characters of an item's input text shown with an example


class BudgetSpent(RuntimeError):
    pass


class Budget:
    """Counts model calls across the whole run and refuses past the cap."""

    def __init__(self, max_calls: int, call=None):
        self.max, self.used, self.inner = max_calls, 0, call or agents.claude_call

    def __call__(self, prompt, model, tools):
        if self.used >= self.max:
            raise BudgetSpent(f"call budget of {self.max} spent")
        self.used += 1
        return self.inner(prompt, model, tools)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def scorer_of(agent: str, agents_dir: Path | None = None):
    d = agents.load(agent, agents_dir)["dir"]
    spec = importlib.util.spec_from_file_location(f"{agent}_loop_scorer", d / "scorer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.score


@contextlib.contextmanager
def variant(agent: str, prompt: str, items: list[dict], agents_dir: Path | None = None):
    """A temporary agents folder holding a copy of `agent` with `prompt` as its prompt and
    a gold set of exactly `items` (dev items, split file without test ids). While it is
    active, agents.AGENTS_DIR points at it so stages that call run_agent(agent) without
    an agents_dir (topics.process) use the variant too. Yields the temp agents dir."""
    src = agents.load(agent, agents_dir)["dir"]
    saved = agents.AGENTS_DIR
    with tempfile.TemporaryDirectory(prefix="loop-") as tmp:
        root = Path(tmp) / "agents"
        d = root / agent
        shutil.copytree(src, d, ignore=shutil.ignore_patterns("__pycache__", "gold"))
        (d / "prompt.md").write_text(prompt)
        for other in agents.companions(agent, agents_dir):      # asked in the same call: they must stand beside it
            if other != agent:
                shutil.copytree(src.parent / other, root / other, ignore=shutil.ignore_patterns("__pycache__", "gold"))
        gold_dir = Path(tmp) / "gold"
        gold_dir.mkdir()
        (gold_dir / "items.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))
        (gold_dir / "split.json").write_text(json.dumps({"dev": [i["id"] for i in items], "test": []}))
        cfg = json.loads((src / "agent.json").read_text())
        cfg["gold"] = {"items": str(gold_dir / "items.jsonl"), "split": str(gold_dir / "split.json")}
        (d / "agent.json").write_text(json.dumps(cfg, indent=2))
        agents.AGENTS_DIR = root
        try:
            yield root
        finally:
            agents.AGENTS_DIR = saved


def eval_fn(agent: str, call, model, root: Path):
    """How one gold input is run for `agent`. A topic agent is scored on what the extract
    stage keeps after its quote checks (as topics.evaluate does)."""
    from research.stages import topics
    if agent in topics.TOPICS:
        def fn(inp):
            return topics.process(inp, source="gold", call=call, model=model, topics=(agent,))
        return fn

    def fn(inp):
        return agents.run_agent(agent, inp, call=call, model=model, agents_dir=root)
    return fn


def dev_eval(agent: str, prompt: str, items: list[dict], budget: Budget, model=None, agents_dir=None) -> dict:
    """Dev eval of `prompt` on `items`; returns the harness result plus the per-item rows
    read back from its results file (a dev file: asserted)."""
    with variant(agent, prompt, items, agents_dir) as root:
        r = evalkit.run_eval(agent, scorer_of(agent, root), split="dev", fn=eval_fn(agent, budget, model, root),
                             model=model, agents_dir=root, call=budget)
    if "items_file" not in r:
        return {**r, "rows": []}
    assert "-dev" in r["items_file"].rsplit("/", 1)[1], r["items_file"]   # never a test-split file
    rows = [json.loads(x) for x in store.read_bytes(r["items_file"]).decode().splitlines() if x.strip()]
    return {**r, "rows": rows}


# -- failure groups ---------------------------------------------------------------

# Metrics that count mistakes (0 is right). Other metrics without a pass mark are rates
# where 1 is right (legible_exact, human_share...) and are reported, not grouped or ranked.
COUNT_METRICS = {"invented", "spurious_routes"}


def failures(row: dict, marks: dict) -> list[str]:
    """Why one item failed: gated metrics under 1, count metrics above 0, the hard fail,
    an error."""
    out = []
    if row.get("error"):
        out.append("error: " + row["error"].split(":", 1)[0])
    if row.get("hard_fail"):
        out.append("hard_fail (descent rule or other zero tolerance)")
    for m, v in sorted((row.get("metrics") or {}).items()):
        if m in marks and v < 1.0:
            out.append(m)
        elif m in COUNT_METRICS and isinstance(v, (int, float)) and v > 0:
            out.append(m)
    return out


def _summary(agent: str, output) -> object:
    """A compact view of an agent output for the improver."""
    if isinstance(output, dict) and isinstance(output.get("records"), list):
        def v(f):
            return None if not f else f.get("value")
        recs = [{"name": v(r.get("name")), "grade": (v(r.get("grade")) or {}).get("value"),
                 "length": v(r.get("length")), "pitch_count": v(r.get("pitch_count")),
                 "pitch_count_quote": ((r.get("pitch_count") or {}).get("evidence") or [{}])[0].get("quote"),
                 "pitches": len(r.get("pitches") or []), "link_up": v(r.get("link_up")),
                 "name_quote": ((r.get("name") or {}).get("evidence") or [{}])[0].get("quote")}
                for r in output.get("records", [])]
        return {"records": recs, "checker_notes": (output.get("notes") or [])[:6],
                "descent_rejected": output.get("descent_rejected")}
    text = json.dumps(output, ensure_ascii=False, default=str)
    return text[:800] + ("…" if len(text) > 800 else "")


def group_failures(agent: str, rows: list[dict], marks: dict, inputs: dict) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for row in rows:
        for why in failures(row, marks):
            groups.setdefault(why, []).append(row)
    out = []
    for why, rs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        examples = []
        for r in rs[:EXAMPLES]:
            inp = inputs.get(r["id"]) or {}
            text = inp.get("text") if isinstance(inp, dict) else None
            examples.append({"id": r["id"], "metrics": r.get("metrics"), "error": r.get("error"),
                             "expected": r.get("expected"), "got": _summary(agent, r.get("output")),
                             "input_excerpt": text[:EXCERPT] if isinstance(text, str) else None})
        out.append({"failure": why, "count": len(rs), "ids": [r["id"] for r in rs], "examples": examples})
    return out


# -- the improver --------------------------------------------------------------------

def to_marks(prompt: str) -> str:
    return prompt.replace("{{input}}", IN_MARK).replace("{{output_schema}}", OUT_MARK)


def from_marks(prompt: str) -> str:
    return prompt.replace(IN_MARK, "{{input}}").replace(OUT_MARK, "{{output_schema}}")


def check_proposal(old: str, new: str) -> list[str]:
    """Reasons to refuse a proposed prompt outright."""
    bad = []
    for ph in ("{{input}}", "{{output_schema}}"):
        if new.count(ph) != 1:
            bad.append(f"placeholder {ph} appears {new.count(ph)} times (needs exactly 1)")
    if len(new) < 0.5 * len(old):
        bad.append(f"proposal is {len(new)} characters, under half the current {len(old)}")
    if "descent" in old.lower() and "descent" not in new.lower():
        bad.append("the descent rule was dropped")
    return bad


RULES = ["Aim at the largest failure groups first.",
         "A failure on a count metric (invented, spurious_routes) means the agent reported something "
         "gold does not have: tighten what counts, never loosen the descent rule."]


def improve(agent: str, prompt: str, out_schema: dict, groups: list[dict], metrics: dict, marks: dict,
            budget: Budget, extra_rules=()) -> dict:
    inp = {"agent": agent, "current_prompt": to_marks(prompt), "output_schema": out_schema,
           "failure_groups": groups, "metrics": metrics, "pass_marks": marks, "rules": RULES + list(extra_rules)}
    out = agents.run_agent(IMPROVER, inp, call=budget, agents_dir=REAL_AGENTS_DIR)
    return {**out, "prompt": from_marks(out["prompt"])}


def _rank(r: dict, marks: dict) -> tuple:
    """Better is larger: no hard fails, marks met, fewer counted errors (COUNT_METRICS),
    mean of marked metrics, fewer crashes."""
    m = r.get("metrics") or {}
    met = sum(1 for k, v in marks.items() if m.get(k, 0.0) >= v)
    mean = sum(m.get(k, 0.0) for k in marks) / max(len(marks), 1)
    counted = sum(v for k, v in m.items() if k in COUNT_METRICS and isinstance(v, (int, float)))
    return (not r.get("hard_fails"), met, -round(counted, 4), round(mean, 4), -len(r.get("errors") or []))


def _brief(r: dict) -> dict:
    return {k: r.get(k) for k in ("status", "metrics", "n", "hard_fails", "errors", "report", "items_file")}


def plan_limit(n_dev: int, rounds: int, max_calls: int) -> int:
    """Dev items per eval so that rounds+1 evals and `rounds` improver calls fit the budget
    with a reserve for retries (one retry per invalid reply)."""
    reserve = max(2, max_calls // 10)
    per_eval = (max_calls - rounds - reserve) // (rounds + 1)
    return max(1, min(n_dev, per_eval))


SEED = 7


def pick(gold: list[dict], n: int, seed: int = SEED) -> list[dict]:
    """n dev items: all of them, or a fixed-seed random spread (gold order kept), so a cut
    dev set is not just the first few items of one kind."""
    if n >= len(gold):
        return list(gold)
    keep = set(random.Random(seed).sample(range(len(gold)), n))
    return [g for i, g in enumerate(gold) if i in keep]


def run_loop(agent: str, *, rounds: int = 1, max_calls: int = 60, limit: int | None = None, model=None,
             call=None, agents_dir: Path | None = None, out_root: str = "_loops", extra_rules=()) -> dict:
    a = agents.load(agent, agents_dir)
    marks = a["config"].get("pass_marks") or {}
    tracked = (a["dir"] / "prompt.md").read_text()
    tracked_sha = sha(tracked)
    gold = evalkit.load_gold(agent, agents_dir=agents_dir)           # dev only, by contract
    if not gold:
        raise SystemExit(f"{agent}: no dev gold")
    n = limit or plan_limit(len(gold), rounds, max_calls)
    items = pick(gold, n)
    inputs = {i["id"]: i["input"] for i in items}
    budget = Budget(max_calls, call)
    day = time.strftime("%Y-%m-%d")
    folder, k = f"{out_root}/{agent}/{day}", 1
    while store.list_keys(folder):
        k += 1
        folder = f"{out_root}/{agent}/{day}-{k}"
    doc = {"agent": agent, "model": model or a["config"].get("model"), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "base_prompt_sha": tracked_sha, "pass_marks": marks, "dev_items": [i["id"] for i in items],
           "dev_items_available": len(gold), "max_calls": max_calls, "rounds_planned": rounds, "rounds": [],
           "stopped": None, "accepted": None,
           "rules": "loop never edits the tracked prompt, gold, pass marks, scorer or schemas; never reads the test split"}
    prompt = tracked
    before = None
    try:
        for rnd in range(1, rounds + 1):
            if before is None:
                before = dev_eval(agent, prompt, items, budget, model, agents_dir)
            groups = group_failures(agent, before["rows"], marks, inputs)
            entry = {"round": rnd, "prompt_sha": sha(prompt), "before": _brief(before), "failure_groups": groups}
            doc["rounds"].append(entry)
            if not groups:
                doc["stopped"] = f"round {rnd}: no failures on the dev items"
                break
            prop = improve(agent, prompt, a["output_schema"], groups, before["metrics"], marks, budget, extra_rules)
            entry.update(change_note=prop["change_note"], notes_for_human=prop.get("notes_for_human") or [])
            bad = check_proposal(prompt, prop["prompt"])
            store.write_bytes(f"{folder}/round-{rnd}/prompt.md", prop["prompt"].encode())
            entry["proposal_sha"] = sha(prop["prompt"])
            if bad:
                entry["refused"] = bad
                doc["stopped"] = f"round {rnd}: proposal refused: {'; '.join(bad)}"
                break
            after = dev_eval(agent, prop["prompt"], items, budget, model, agents_dir)
            entry["after"] = _brief(after)
            entry["after_better"] = _rank(after, marks) > _rank(before, marks)
            if budget.used >= budget.max and any("BudgetSpent" in e for e in after.get("errors") or []):
                doc["stopped"] = f"round {rnd}: call budget spent during the after eval"
                break
            prompt, before = prop["prompt"], after
    except BudgetSpent as e:
        doc["stopped"] = str(e)
    doc["calls_used"] = budget.used
    doc["stopped"] = doc["stopped"] or "all rounds done"
    choose_best(doc, folder)
    store.write_json(f"{folder}/proposal.json", doc)
    store.write_bytes(f"{folder}/summary.md", summary_md(doc).encode())
    return {"folder": folder, **doc}


def choose_best(doc: dict, folder: str) -> None:
    """The best proposal: the round whose after-eval ranks highest (see _rank), kept as
    <folder>/prompt.md only if it beats the tracked prompt's dev scores."""
    marks = doc["pass_marks"]
    for r in doc["rounds"]:
        if r.get("after"):
            r["after_better"] = _rank(r["after"], marks) > _rank(r["before"], marks)
    done = [r for r in doc["rounds"] if r.get("after")]
    best = max(done, key=lambda r: _rank(r["after"], marks), default=None)
    base = doc["rounds"][0]["before"] if doc["rounds"] else None
    if best and base and _rank(best["after"], marks) > _rank(base, marks):
        doc["best_round"] = best["round"]
        store.write_bytes(f"{folder}/prompt.md", store.read_bytes(f"{folder}/round-{best['round']}/prompt.md"))
    else:
        doc["best_round"] = None
        if store.exists(f"{folder}/prompt.md"):
            store.delete(f"{folder}/prompt.md")
    doc["verdict"] = ("proposal improves dev; a human must check the test split before accepting"
                      if doc["best_round"] else "no proposal beat the tracked prompt on dev")


def rerank(folder: str) -> dict:
    """Re-pick the best round of an existing proposal from its stored scores (no calls)."""
    doc = store.read_json(f"{folder}/proposal.json")
    choose_best(doc, folder)
    store.write_json(f"{folder}/proposal.json", doc)
    store.write_bytes(f"{folder}/summary.md", summary_md(doc).encode())
    return doc


def summary_md(doc: dict) -> str:
    marks = doc["pass_marks"]
    lines = [f"# Loop proposal: {doc['agent']}", "",
             f"- dev items used: {len(doc['dev_items'])} of {doc['dev_items_available']}",
             f"- calls used: {doc.get('calls_used')} of {doc['max_calls']}; stopped: {doc['stopped']}",
             f"- best round: {doc['best_round']}; {doc['verdict']}", ""]
    for r in doc["rounds"]:
        lines += [f"## Round {r['round']}", "", "| metric | before | after | mark |", "|---|---|---|---|"]
        b, a_ = (r["before"] or {}).get("metrics") or {}, (r.get("after") or {}).get("metrics") or {}
        for m in sorted(set(b) | set(a_)):
            lines.append(f"| {m} | {b.get(m, '-')} | {a_.get(m, '-')} | {marks.get(m, '-')} |")
        lines += ["", f"hard fails before {r['before'].get('hard_fails')} after {(r.get('after') or {}).get('hard_fails')}",
                  "", "Failure groups: " + "; ".join(f"{g['failure']} x{g['count']} ({', '.join(g['ids'][:4])})"
                                                     for g in r["failure_groups"]), ""]
        if r.get("change_note"):
            lines += ["Change note: " + r["change_note"], ""]
        for n in r.get("notes_for_human") or []:
            lines.append(f"- note for a human: {n}")
        if r.get("refused"):
            lines.append(f"- REFUSED: {r['refused']}")
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m research.loops.run")
    ap.add_argument("agent")
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--max-calls", type=int, default=60)
    ap.add_argument("--limit", type=int, default=None, help="dev items per eval (default: as many as the budget allows)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--rule", action="append", default=[], help="an extra rule for the improver (repeatable)")
    a = ap.parse_args(argv)
    r = run_loop(a.agent, rounds=a.rounds, max_calls=a.max_calls, limit=a.limit, model=a.model, extra_rules=a.rule)
    print(summary_md(r))
    print(f"proposal folder: {store.root() / r['folder']}")
    return r


if __name__ == "__main__":
    main()

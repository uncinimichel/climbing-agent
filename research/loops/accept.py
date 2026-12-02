"""Accept a loop proposal: the one way a proposed prompt replaces a tracked prompt.

    python -m research.loops.accept <agent> <proposal-dir> --reviewer NAME [--round K] [--force]

Without --reviewer it only shows what would change and exits with status 2: a loop (or
an agent) never accepts its own proposal. With --reviewer it copies the proposal's
prompt.md (or round-<K>/prompt.md) over research/agents/<agent>/prompt.md and records who
accepted, when, and both prompt hashes in <proposal-dir>/accepted.json and in
research-data/_loops/<agent>/accepted.jsonl.

It refuses when the tracked prompt changed since the proposal was made (unless --force),
when the chosen round's dev eval had hard fails, or when the proposal has no prompt.
Before accepting, the reviewer should run the agent's TEST split eval with the proposed
prompt (the spec: accept only if the held-back score holds and the descent rule has no
failures); this command reminds, it does not run it.
"""
from __future__ import annotations

import argparse
import difflib
import json
import sys
import time
from pathlib import Path

from research.core import agents, store
from research.loops.run import sha


def _dir(p: str) -> Path:
    q = Path(p).expanduser()
    if not q.is_absolute():
        q = (Path.cwd() / q) if (Path.cwd() / q).exists() else store.root() / p
    return q.resolve()


def accept(agent: str, proposal_dir: str, *, reviewer: str | None, round_: int | None = None,
           force: bool = False, agents_dir: Path | None = None) -> dict:
    d = _dir(proposal_dir)
    doc = json.loads((d / "proposal.json").read_text())
    if doc["agent"] != agent:
        raise SystemExit(f"proposal is for {doc['agent']!r}, not {agent!r}")
    src = d / (f"round-{round_}/prompt.md" if round_ else "prompt.md")
    if not src.exists():
        raise SystemExit(f"no {src.relative_to(d)} in the proposal (no round beat the tracked prompt?)")
    chosen = round_ or doc.get("best_round")
    rnd = next((r for r in doc["rounds"] if r["round"] == chosen), None)
    target = agents.load(agent, agents_dir)["dir"] / "prompt.md"
    current, new = target.read_text(), src.read_text()
    diff = "".join(difflib.unified_diff(current.splitlines(True), new.splitlines(True),
                                        "tracked/prompt.md", f"proposal/{src.relative_to(d)}"))
    out = {"agent": agent, "proposal": str(d), "file": str(src), "round": chosen, "diff_lines": diff.count("\n"),
           "after": (rnd or {}).get("after", {}).get("metrics"), "before": (rnd or {}).get("before", {}).get("metrics")}
    if not reviewer:
        out["accepted"] = False
        out["why"] = "no --reviewer: nothing changed (a human names themself to accept)"
        out["diff"] = diff
        return out
    if sha(current) != doc["base_prompt_sha"] and not force:
        raise SystemExit("the tracked prompt changed since this proposal was made; re-run the loop or pass --force")
    if rnd and (rnd.get("after") or {}).get("hard_fails"):
        raise SystemExit(f"round {chosen}'s dev eval had hard fails {rnd['after']['hard_fails']}: not accepting")
    target.write_text(new)
    rec = {"agent": agent, "reviewer": reviewer, "accepted_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "proposal": str(d), "file": str(src.relative_to(d)), "round": chosen,
           "from_sha": sha(current), "to_sha": sha(new)}
    (d / "accepted.json").write_text(json.dumps(rec, indent=2))
    store.append_jsonl(f"_loops/{agent}/accepted.jsonl", rec)
    return {**out, "accepted": True, "record": rec,
            "next": f"run the {agent} TEST split eval now; the gate reads only test-split reports"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m research.loops.accept")
    ap.add_argument("agent")
    ap.add_argument("proposal_dir")
    ap.add_argument("--reviewer", default=None, help="the human accepting the proposal (required to change anything)")
    ap.add_argument("--round", type=int, default=None, dest="round_")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    r = accept(a.agent, a.proposal_dir, reviewer=a.reviewer, round_=a.round_, force=a.force)
    if not r["accepted"]:
        print(r["diff"] or "(no difference)")
        print(r["why"])
        return 2
    print(json.dumps(r["record"], indent=2))
    print(r["next"])
    return 0


if __name__ == "__main__":
    sys.exit(main())

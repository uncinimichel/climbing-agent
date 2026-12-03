"""Matching agent: scorer, gold converter and eval runner.

Gold item (harness format):
    {"id", "input": <agent input>, "expected": {"label": "same"|"different"|"unsure",
     "refs": [all refs], "clusters": [[refs], ...] | null, "main": [refs] | null}}
`clusters` is the true partition when known; `main` is a set of records that must end
up together (the route the item is about).

Metrics per item (the harness averages each over the items that report it):
    wrong_merge_rate   items not labelled same: 1 if the agent PROPOSES a group that a human
                       split, or proposes anything on an item a human was unsure about (strict)
    missed_merge_rate  items with a `main`: 1 if the agent sends the records apart, or proposes
                       a group that leaves part of `main` out. Sending to a human is not a miss.
    human_share        every item: 1 if the agent's answer routes to a human (needs_mapping)
    no_wrong_merge / no_missed_merge   1 - the rates, gated in agent.json (>= 0.98, >= 0.90)

    python -m research.agents.matching.scorer convert [--private DIR]
    python -m research.agents.matching.scorer eval [--split dev|test] [--limit N] [--model M]

`convert` reads the private Costa Blanca labels at run time and writes
research-data/_gold/matching/{items.jsonl,split.json} (git-ignored), adding every human
decision from _gold/matching/human.jsonl. The private content is never written to the repo.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import sys
from pathlib import Path

from research.core import evalkit, store
from research.stages.match import DEFAULT_THRESHOLD, HUMAN_GOLD, route

AGENT_DIR = Path(__file__).resolve().parent
PRIVATE = Path("~/dev/costa-blanca-climbing/audit").expanduser()
ITEMS, SPLIT = "_gold/matching/items.jsonl", "_gold/matching/split.json"
C2C_GOLD = "_gold/matching/c2c.jsonl"
SEED = "matching-split-v1"
SOURCE = "costa-blanca"  # evalkit's per-item source slug of the private labels


def threshold() -> float:
    return json.loads((AGENT_DIR / "agent.json").read_text()).get("threshold", DEFAULT_THRESHOLD)


def score(expected: dict, output: dict, thr: float | None = None) -> dict:
    thr = threshold() if thr is None else thr
    refs = expected["refs"]
    decision, keep = route(output, len(refs), thr)
    kept = {refs[i] for i in keep}
    out = {"human_share": float(decision == "human")}
    if expected["label"] != "same":
        if decision != "propose":
            wrong = False
        elif expected["label"] == "unsure" or not expected.get("clusters"):
            wrong = True if expected["label"] == "unsure" else kept == set(refs)
        else:
            wrong = sum(1 for c in expected["clusters"] if kept & set(c)) > 1
        out["wrong_merge_rate"] = float(wrong)
        out["no_wrong_merge"] = 1.0 - wrong
    if expected.get("main") and len(expected["main"]) >= 2:
        missed = decision == "separate" or (decision == "propose" and not set(expected["main"]) <= kept)
        out["missed_merge_rate"] = float(missed)
        out["no_missed_merge"] = 1.0 - missed
    return out


# ---------------------------------------------------------------- converter

def _row(ref, src, name, crag, sector, fa=None) -> dict:
    ln = src.get("length_m")
    return {"ref": ref, "source": src["source"], "url": src.get("url") or "", "name": name,
            "crag": crag, "sector": sector, "grade": src.get("grade"),
            "length": f"{float(ln):g} m" if ln else None, "pitches": src.get("pitches"),
            "first_ascent": fa, "description": None}


def _merged(item, label) -> dict | None:
    rows = item["sources"][:16]
    bad = set(label.get("bad_sources") or [])
    recs = [_row(f"r{i + 1}", s, item["name"], item["crag"], item.get("sector"),
                 item.get("fa") if i == 0 else None) for i, s in enumerate(rows)]
    refs = [r["ref"] for r in recs]
    lab = label["label"]
    if lab == "ok":
        exp = {"label": "same", "refs": refs, "clusters": [refs], "main": refs}
    elif lab == "wrong_merge":
        b = [r["ref"] for r, s in zip(recs, rows) if f"{s['source']}:{s.get('url')}" in bad]
        good = [x for x in refs if x not in b]
        if not b:
            return None
        exp = {"label": "different", "refs": refs, "clusters": [good] + [[x] for x in b],
               "main": good if len(good) >= 2 else None}
    elif lab == "unsure":
        exp = {"label": "unsure", "refs": refs, "clusters": None, "main": None}
    else:
        return None
    return {"id": item["id"], **_labels(recs), "input": {"records": recs}, "expected": exp}


def _labels(recs: list[dict]) -> dict:
    """evalkit labels of a private item: one domain/kind only when every record agrees."""
    doms = {evalkit.registrable_domain(r.get("url")) for r in recs}
    kinds = {evalkit.domain_kind(d) for d in doms}
    return {"source": SOURCE, "kind": kinds.pop() if len(kinds) == 1 else evalkit.UNKNOWN,
            "domain": doms.pop() if len(doms) == 1 else None}


def _pair(item, label) -> dict | None:
    recs, sides = [], []
    for side in ("a", "b"):
        s = item[side]
        rows = s["sources"][:8]
        sides.append([f"r{len(recs) + i + 1}" for i in range(len(rows))])
        recs += [_row(f"r{len(recs) + i + 1}", src, s["name"], item["crag"], s.get("sector"),
                      s.get("fa") if i == 0 else None) for i, src in enumerate(rows)]
    refs = [r["ref"] for r in recs]
    lab = label["label"]
    exp = {"same": {"label": "same", "refs": refs, "clusters": [refs], "main": refs},
           "different": {"label": "different", "refs": refs, "clusters": sides, "main": None},
           "unsure": {"label": "unsure", "refs": refs, "clusters": None, "main": None}}.get(lab)
    return {"id": item["id"], **_labels(recs), "input": {"records": recs}, "expected": exp} if exp else None


def _read_jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def in_dev(item_id: str) -> bool:
    return int(hashlib.sha1(f"{SEED}|{item_id}".encode()).hexdigest(), 16) % 2 == 0


def convert(private: Path = PRIVATE) -> dict:
    items = []
    if (private / "match-labels.jsonl").exists():
        labels = {x["id"]: x for x in _read_jsonl(private / "match-labels.jsonl")}
        for name, fn in (("match-merged.jsonl", _merged), ("match-pairs.jsonl", _pair)):
            for it in _read_jsonl(private / name):
                if it["id"] in labels and (g := fn(it, labels[it["id"]])):
                    items.append(g)
    human = store.read_jsonl(HUMAN_GOLD)
    for h in human:
        e = h["expected"]
        refs = [r["ref"] for r in h["input"]["records"]]
        main = max(e["clusters"], key=len) if e.get("clusters") else None
        items.append({"id": h["id"], "source": h.get("source") or "human", "input": h["input"],
                      "expected": {"label": e["label"], "refs": refs, "clusters": e.get("clusters"),
                                   "main": main if main and len(main) >= 2 else None}})
    # camptocamp multilingual items (gold_c2c.py build) are kept across a re-convert
    c2c = store.read_jsonl(C2C_GOLD) if store.exists(C2C_GOLD) else []
    items += c2c
    store.write_bytes(ITEMS, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items).encode())
    split = {"dev": [x["id"] for x in items if in_dev(x["id"])],
             "test": [x["id"] for x in items if not in_dev(x["id"])]}
    store.write_json(SPLIT, split)
    return {"items": len(items), "human": len(human), "c2c": len(c2c), "dev": len(split["dev"]), "test": len(split["test"])}


# ---------------------------------------------------------------- eval

def sample_dev(limit: int, seed: int = 7, exclude=()) -> list[str]:
    """A fixed, label-stratified sample of dev ids (wrong merge, merged ok, pair same, pair different)."""
    dev = evalkit.load_gold("matching") or []
    buckets: dict[str, list[str]] = {}
    for it in dev:
        if it["id"] in set(exclude):
            continue
        e = it["expected"]
        kind = ("wrong_merge" if e["label"] == "different" and e.get("main") else
                f"{it['id'][:1]}-{e['label']}")
        buckets.setdefault(kind, []).append(it["id"])
    rng = random.Random(seed)
    for v in buckets.values():
        rng.shuffle(v)
    order = [k for k in ("wrong_merge", "m-same", "p-same", "p-different", "p-unsure", "m-unsure") if k in buckets]
    order += [k for k in sorted(buckets) if k not in order]
    out = []
    while len(out) < limit and any(buckets[k] for k in order):
        for k in order:
            if buckets[k] and len(out) < limit:
                out.append(buckets[k].pop())
    return out


def run(split: str = "dev", limit: int | None = None, model: str | None = None, exclude=()) -> dict:
    if limit is None:
        return evalkit.run_eval("matching", score, split=split, model=model)
    if split != "dev":
        raise SystemExit("a sample run is dev only; the test split runs whole, through the harness")
    ids_ = sample_dev(limit, exclude=exclude)
    tmp = store.root() / "_gold/matching/sample/matching"
    tmp.mkdir(parents=True, exist_ok=True)
    for f in ("prompt.md", "input.schema.json", "output.schema.json"):
        shutil.copy(AGENT_DIR / f, tmp / f)
    (tmp / "split.json").write_text(json.dumps({"dev": ids_, "test": []}))
    cfg = json.loads((AGENT_DIR / "agent.json").read_text())
    cfg["gold"] = {"items": str(store.root() / ITEMS), "split": str(tmp / "split.json")}
    (tmp / "agent.json").write_text(json.dumps(cfg))
    return evalkit.run_eval("matching", score, split="dev", model=model, agents_dir=tmp.parent)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m research.agents.matching.scorer")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("convert")
    c.add_argument("--private", default=str(PRIVATE))
    e = sub.add_parser("eval")
    e.add_argument("--split", default="dev", choices=["dev", "test"])
    e.add_argument("--limit", type=int)
    e.add_argument("--model")
    e.add_argument("--exclude-from", help="a per-item results file whose ids to leave out (a fresh sample)")
    a = ap.parse_args(argv)
    if a.cmd == "convert":
        print(json.dumps(convert(Path(a.private).expanduser())))
    else:
        excl = [x["id"] for x in store.read_jsonl(a.exclude_from)] if a.exclude_from else ()
        r = run(a.split, a.limit, a.model, excl)
        print(json.dumps({k: r.get(k) for k in ("status", "n", "metrics", "pass_marks", "errors", "report", "items_file")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

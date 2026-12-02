"""Build the whole extraction gold set: private-repo items plus camptocamp items.

    agent/.venv/bin/python research/agents/extraction/build_gold.py [--offline] [--max-requests N]

1. gold.py converts the private-repo items (needs $PRIVATE_EVALS). When the private repo
   is not on this machine, the private items already in items.jsonl are kept as they are.
2. gold_c2c.py builds the camptocamp items (from its cache; fetches only what is missing).
3. Both are merged into _gold/extraction/items.jsonl and split.json (git-ignored). Each
   builder keeps its own split; neither can clobber the other's items.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.agents.extraction import gold, gold_c2c  # noqa: E402
from research.core import store  # noqa: E402

OUT = gold.OUT


def _read_items() -> list[dict]:
    k = f"{OUT}/items.jsonl"
    if not store.exists(k):
        return []
    return [json.loads(x) for x in store.read_bytes(k).decode().splitlines() if x.strip()]


def _read_split() -> dict:
    k = f"{OUT}/split.json"
    return store.read_json(k) if store.exists(k) else {"dev": [], "test": []}


def merge(private_items: list[dict], private_split: dict, c2c_items: list[dict], c2c_split: dict) -> dict:
    ids = [i["id"] for i in private_items] + [i["id"] for i in c2c_items]
    if len(ids) != len(set(ids)):
        raise ValueError("an item id is in both gold sets")
    rows = private_items + c2c_items
    split = {s: list(private_split.get(s, [])) + list(c2c_split.get(s, [])) for s in ("dev", "test")}
    store.write_bytes(f"{OUT}/items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
    store.write_json(f"{OUT}/split.json", split)
    return {"items": len(rows), "private": len(private_items), "c2c": len(c2c_items),
            "dev": len(split["dev"]), "test": len(split["test"])}


def build(*, offline: bool = False, max_requests: int = 800) -> dict:
    try:
        gold.convert()  # rewrites items.jsonl / split.json with the private items only
        priv = _read_items()
        psplit = _read_split()
    except (FileNotFoundError, OSError):
        print("private repo not found: keeping the private items already in items.jsonl", file=sys.stderr)
        priv = [i for i in _read_items() if not i["id"].startswith("c2c-")]
        keep = {i["id"] for i in priv}
        psplit = {s: [x for x in v if x in keep] for s, v in _read_split().items()}
    priv = [i for i in priv if not i["id"].startswith("c2c-")]
    c = gold_c2c.build(max_requests=max_requests, offline=offline)
    return merge(priv, psplit, c["items"], c["split"])


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="camptocamp cache only, no network")
    ap.add_argument("--max-requests", type=int, default=800)
    a = ap.parse_args()
    try:
        print(build(offline=a.offline, max_requests=a.max_requests))
    except gold_c2c.Blocked as e:
        print(f"camptocamp refused a request, stopping: {e}", file=sys.stderr)
        sys.exit(2)

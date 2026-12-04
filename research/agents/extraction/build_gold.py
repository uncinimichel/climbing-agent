"""Build the whole extraction gold set: private-repo items, camptocamp items, and every
other site builder's items.

    agent/.venv/bin/python research/agents/extraction/build_gold.py [--offline] [--max-requests N]

1. gold.py converts the private-repo items (needs $PRIVATE_EVALS). When the private repo
   is not on this machine, the private items already in items.jsonl are kept as they are.
   A person's confirmed labels (gold_parts.py, a local sheet) add the grade parts to
   these hand-made items; a grade string nobody confirmed is not scored for parts.
2. gold_c2c.py builds the camptocamp items (from its cache; fetches only what is missing).
3. Any other builder (gold_<site>.py) that wrote _gold/extraction/<site>-items.jsonl and
   <site>-split.json is picked up as it is (this script never runs it).
4. All are merged into _gold/extraction/items.jsonl and split.json (git-ignored). Each
   builder keeps its own split; none can clobber another's items. Every item carries a
   top-level "source" slug (evalkit; a builder that sets none is "unknown"), plus "domain"
   (from the page url) and "kind" (from the domain table) when the builder left them out.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.agents.extraction import gold, gold_c2c, gold_parts  # noqa: E402
from research.core import evalkit, store  # noqa: E402

OUT = gold.OUT
PART_ITEMS = "-items.jsonl"


def _jsonl(k: str) -> list[dict]:
    if not store.exists(k):
        return []
    return [json.loads(x) for x in store.read_bytes(k).decode().splitlines() if x.strip()]


def _read_items() -> list[dict]:
    return _jsonl(f"{OUT}/items.jsonl")


def _read_split() -> dict:
    k = f"{OUT}/split.json"
    return store.read_json(k) if store.exists(k) else {"dev": [], "test": []}


def builder_parts(skip=("c2c",)) -> dict[str, tuple[list[dict], dict]]:
    """Every <name>-items.jsonl + <name>-split.json pair a site builder left in OUT
    (except `skip`, built here): {name: (items, split)}."""
    out = {}
    for k in store.list_keys(OUT):
        rel = k[len(OUT) + 1:]
        if "/" in rel or not rel.endswith(PART_ITEMS):
            continue
        name = rel[:-len(PART_ITEMS)]
        sk = f"{OUT}/{name}-split.json"
        if name in skip or not store.exists(sk):
            continue
        out[name] = (_jsonl(k), store.read_json(sk))
    return out


def merge(private_items: list[dict], private_split: dict, c2c_items: list[dict], c2c_split: dict,
          extra: list[tuple[list[dict], dict]] = ()) -> dict:
    parts = [(private_items, private_split), (c2c_items, c2c_split), *extra]
    rows = [_label(r) for items, _ in parts for r in items]
    report = gold_parts.audit(rows)   # every grade a page prints must be listed in its gold
    store.write_json(gold_parts.AUDIT, report)
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("an item id is in two gold sets")
    split = {s: [x for _, sp in parts for x in sp.get(s, [])] for s in ("dev", "test")}
    store.write_bytes(f"{OUT}/items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
    store.write_json(f"{OUT}/split.json", split)
    by_source: dict[str, int] = {}
    for r in rows:
        s = r.get("source") if isinstance(r.get("source"), str) else "unknown"
        by_source[s] = by_source.get(s, 0) + 1
    return {"items": len(rows), "private": len(private_items), "c2c": len(c2c_items),
            "by_source": by_source, "dev": len(split["dev"]), "test": len(split["test"]),
            "grade_audit": report["by_source"]}


def _label(item: dict) -> dict:
    """Fill a missing domain (from the page url) and kind (from the domain table); a
    builder's own labels win."""
    dom = item.get("domain") or evalkit.registrable_domain((item.get("input") or {}).get("url"))
    kind = item.get("kind") if item.get("kind") in evalkit.KINDS else evalkit.domain_kind(dom)
    return {**item, "kind": kind, "domain": dom}


def _label_private(item: dict) -> dict:
    return _label({**item, "source": gold.SOURCE})


def build(*, offline: bool = False, max_requests: int = 800) -> dict:
    extra = builder_parts()
    others = {r["id"] for items, _ in extra.values() for r in items}
    try:
        gold.convert()  # rewrites items.jsonl / split.json with the private items only
        priv = _read_items()
        psplit = _read_split()
    except (FileNotFoundError, OSError):
        print("private repo not found: keeping the private items already in items.jsonl", file=sys.stderr)
        priv = [i for i in _read_items() if not i["id"].startswith("c2c-") and i["id"] not in others]
        keep = {i["id"] for i in priv}
        psplit = {s: [x for x in v if x in keep] for s, v in _read_split().items()}
    priv = [_label_private(i) for i in priv if not i["id"].startswith("c2c-") and i["id"] not in others]
    gold_parts.apply(priv)   # a person's confirmed grade-part labels (gold_parts.py); none = not scored
    c = gold_c2c.build(max_requests=max_requests, offline=offline)
    return merge(priv, psplit, c["items"], c["split"], list(extra.values()))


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

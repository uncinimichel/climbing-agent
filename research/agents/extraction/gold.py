"""Build the extraction gold set at run time from the private repo.

Reads $PRIVATE_EVALS (default ~/dev/costa-blanca-climbing/evals)/extract/{items,gold-dev,
gold-test}.jsonl and split.json (old route-record shape) and writes the harness format
into the store, git-ignored:

    _gold/extraction/items.jsonl   {"id", "source": "costa-blanca", "kind", "domain", "input": <agent input>,
                                    "expected": {"routes": [...]}}
    _gold/extraction/split.json    {"dev": [...], "test": [...]}

Nothing from the private repo is ever written into this repo. Run:
    agent/.venv/bin/python research/agents/extraction/gold.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.core import evalkit, store  # noqa: E402

PRIVATE = Path(os.environ.get("PRIVATE_EVALS", "~/dev/costa-blanca-climbing/evals")).expanduser()
OUT = "_gold/extraction"
SOURCE = "costa-blanca"  # evalkit's per-item source slug


def expected_route(r: dict) -> dict:
    """Old route record -> the few facts the scorer compares."""
    return {"name": r["name"],
            "grade": (r.get("grade") or {}).get("value"),
            "length_m": r.get("length_m"),
            "pitches": r.get("pitches"),
            "pitch_grades": {str(p["n"]): p.get("grade") for p in r.get("pitch_list") or []}}


def _lines(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def convert(private: Path = PRIVATE) -> dict:
    d = private / "extract"
    items = {x["id"]: x for x in _lines(d / "items.jsonl")}
    split = json.loads((d / "split.json").read_text())
    gold = {g["id"]: g for name in ("gold-dev.jsonl", "gold-test.jsonl") for g in _lines(d / name)}
    rows = []
    for gid, g in sorted(gold.items()):
        it = items[gid]
        dom = evalkit.registrable_domain(it["source_url"])
        rows.append({"id": gid, "source": SOURCE, "kind": evalkit.domain_kind(dom), "domain": dom,
                     "input": {"capture": f"{OUT}/{gid}", "url": it["source_url"], "language_hint": None,
                               "text": it["text"], "pictures": []},
                     "expected": {"routes": [expected_route(r) for r in g["routes"]]}})
    store.write_bytes(f"{OUT}/items.jsonl",
                      ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode())
    store.write_json(f"{OUT}/split.json", {"dev": split["dev"], "test": split["test"]})
    return {"items": len(rows), "dev": len(split["dev"]), "test": len(split["test"])}


if __name__ == "__main__":
    print(convert())

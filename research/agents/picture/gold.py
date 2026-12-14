"""Build the picture gold set at run time from the private repo.

Reads $PRIVATE_EVALS (default ~/dev/costa-blanca-climbing/evals)/images/{items,gold-dev,
gold-test}.jsonl and split.json and writes, into the git-ignored store:

    _gold/picture/items.jsonl   {"id", "source", "input": {"image_path"}, "expected": {"kind", "legibility"[, "printed_credit"]}}
    _gold/picture/split.json    {"dev": [...], "test": [...]}

Images stay where they are in the private repo; only their paths are written.
    agent/.venv/bin/python research/agents/picture/gold.py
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
OUT = "_gold/picture"
KINDS = {"approach": "approach_photo", "guide_page": "topo_line"}  # old label -> this agent's label


def _lines(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def convert(private: Path = PRIVATE) -> dict:
    d = private / "images"
    items = {x["key"]: x for x in _lines(d / "items.jsonl")}
    split = json.loads((d / "split.json").read_text())
    rows, ids = [], {}
    for name in ("gold-dev.jsonl", "gold-test.jsonl"):
        for g in _lines(d / name):
            it = items[g["key"]]
            ids[g["key"]] = it["id"]
            dom = evalkit.registrable_domain(it.get("page"))
            expected = {"kind": KINDS.get(g["kind"], g["kind"]), "legibility": g["legible"]}
            if "printed_credit" in g:   # only gold that states it is scored on it (null = none printed)
                expected["printed_credit"] = g["printed_credit"]
            rows.append({"id": it["id"], "source": "costa-blanca", "kind": evalkit.domain_kind(dom), "domain": dom,
                         "input": {"image_path": str((private.parent / it["view"]).resolve())},
                         "expected": expected})
    rows.sort(key=lambda r: r["id"])
    # the old split lists image keys or ids; map both to ids
    pick = lambda xs: [ids.get(x, x) for x in xs]  # noqa: E731
    store.write_bytes(f"{OUT}/items.jsonl", ("\n".join(json.dumps(r) for r in rows) + "\n").encode())
    store.write_json(f"{OUT}/split.json", {"dev": pick(split["dev"]), "test": pick(split["test"])})
    return {"items": len(rows), "dev": len(split["dev"]), "test": len(split["test"])}


def context(item_id: str, private: Path | None = None) -> dict:
    """Where one picture came from, for a person judging it: the page it was on, the site
    as credited, and the route the page is about. Read from the private list when asked;
    never given to the agent. The list holds no caption or alt text for these pictures."""
    private = private or Path(os.environ.get("PRIVATE_EVALS", str(PRIVATE))).expanduser()
    p = private / "images" / "items.jsonl"
    if not p.is_file():
        return {}
    it = next((x for x in _lines(p) if x.get("id") == item_id), None)
    if not it:
        return {}
    page = it.get("page") if str(it.get("page") or "").startswith(("http://", "https://")) else None
    return {"page": page, "site": it.get("source") or None, "route": (it.get("route") or "").replace("|", ", ") or None,
            "caption": it.get("caption") or it.get("alt") or None}


if __name__ == "__main__":
    print(convert())

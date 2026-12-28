"""Build the web search gold at run time from what a person approved.

For every research, every query that found a lead a person approved becomes one item: the
agent is given the same query and must find those sites again. Left out: leads that were
rejected or parked, the standard databases (no query found them), and leads added by hand.

    _gold/websearch/items.jsonl   {"id", "source": research id, "kind": "live web",
                                   "input": {"query", "lang", "num"},
                                   "expected": {"domains", "site", "num"}}
    _gold/websearch/split.json    {"dev": [...], "test": [...]}

All the queries of one research go to one half (researches alternate, in name order), so
the held-back half is other places than the tuning half. The store is private: nothing
here is committed.
    agent/.venv/bin/python research/agents/websearch/gold.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.core import store  # noqa: E402
from research.search import domain_of  # noqa: E402

OUT = "_gold/websearch"
NUM = 8                      # the survey's own number of results per search
SITE = re.compile(r"(?:^|\s)site:([^\s]+)")


def items() -> list[dict]:
    rows = []
    for key in sorted(k for k in store.list_keys("research") if k.endswith("/leads.json")):
        rid = key[len("research/"):-len("/leads.json")]
        if store.exists(f"research/{rid}/archived.json"):
            continue
        by_query: dict[tuple, set] = {}
        for lead in store.read_json(key).get("leads", []):
            via = lead.get("found_via") or {}
            if lead.get("state") != "approved" or lead.get("default_database") or not via.get("query") or not lead.get("url"):
                continue
            by_query.setdefault((via["query"], via.get("lang") or lead.get("language") or "en"), set()).add(domain_of(lead["url"]))
        for (query, lang), domains in sorted(by_query.items()):
            m = SITE.search(query)
            if m:       # a "site:" search can only find pages of that site: any other was found some other way
                domains = {d for d in domains if d == domain_of(m.group(1)) or d.endswith("." + domain_of(m.group(1)))}
                if not domains:
                    continue
            rows.append({"id": f"ws-{hashlib.sha256(f'{rid}|{lang}|{query}'.encode()).hexdigest()[:12]}", "source": rid, "kind": "live web",
                         "input": {"query": query, "lang": lang, "num": NUM},
                         "expected": {"domains": sorted(domains), "site": domain_of(m.group(1)) if m else None, "num": NUM}})
    return rows


def build() -> dict:
    rows = items()
    split = {"dev": [], "test": []}
    for n, rid in enumerate(sorted({r["source"] for r in rows})):
        split["dev" if n % 2 == 0 else "test"] += [r["id"] for r in rows if r["source"] == rid]
    store.write_bytes(f"{OUT}/items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
    store.write_json(f"{OUT}/split.json", split)
    return {"items": len(rows), "researches": len({r["source"] for r in rows}), "dev": len(split["dev"]), "test": len(split["test"])}


if __name__ == "__main__":
    print(json.dumps(build()))

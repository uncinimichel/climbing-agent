"""Gold for the conditions agent, made mechanically from the routes gold pages.

Camptocamp prints the route's orientations as its own labelled row ("Orientations: SE, S",
"Esposizioni: W"). That row is the site's coded value, so the aspect needs no person:
    expected = {"route", "aspect": ["SE", "S"], "aspect_row": "Orientations: SE, S"}
The split is the routes gold's split, so a page held back there is held back here.
Written to the git-ignored research-data/_gold/conditions/ (scraped text stays private).

    python research/agents/conditions/gold.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from research.core import store  # noqa: E402

GOLD = "_gold"
ROW = re.compile(r"^(Orientations|Esposizioni|Ausrichtungen|Orientaciones): *(.+)$", re.M)
CODES = {"N", "NE", "E", "SE", "S", "SW", "W", "NW"}


def aspect_of(text: str) -> tuple[list[str], str] | None:
    """The site's orientation row, or None when the page has none or it is not plain codes."""
    m = ROW.search(text or "")
    if not m:
        return None
    codes = [c.strip() for c in m.group(2).split(",") if c.strip()]
    return (codes, m.group(0).strip()) if codes and all(c in CODES for c in codes) else None


# Two Spanish sites that print the aspect as a field of the route page (candidates only,
# research/agents/gold_topics.py `candidates`): multilargo under its "Sol y sombra" heading,
# enlavertical in its "Orientación" row. Whole words only: any other wording gives None.
WORDS = {"norte": "N", "sur": "S", "este": "E", "oeste": "W", "noreste": "NE", "nordeste": "NE", "sureste": "SE", "sudeste": "SE",
         "suroeste": "SW", "sudoeste": "SW", "noroeste": "NW"}
SITE_ROWS = {"multilargo": re.compile(r"^## Sol y sombra\s*\n\s*([^\n]+)", re.M),
             "enlavertical": re.compile(r"^Orientaci\S{1,3}n\s*\n\s*([^\n]+)", re.M)}


def aspect_of_site(source: str, text: str) -> tuple[list[str], str] | None:
    m = SITE_ROWS[source].search(text or "") if source in SITE_ROWS else None
    word = re.sub(r"^\W+", "", m.group(1)).split(" · ")[0].strip().lower() if m else ""
    return ([WORDS[word]], m.group(1).strip()) if word in WORDS else None


def build() -> dict:
    items = [json.loads(x) for x in store.read_bytes(f"{GOLD}/routes/items.jsonl").decode().splitlines() if x.strip()]
    split = store.read_json(f"{GOLD}/routes/split.json")
    rows = []
    for it in items:
        if it.get("source") != "camptocamp":
            continue
        got = aspect_of(it["input"]["text"])
        if got is None:
            continue
        rows.append({"id": it["id"], "source": it["source"], "kind": it.get("kind"), "domain": it.get("domain"),
                     "input": it["input"],
                     "expected": {"route": it["expected"]["routes"][0]["name"], "aspect": got[0], "aspect_row": got[1]}})
    from research.agents import gold_topics
    more, halves = gold_topics.second_site("conditions")
    rows += more
    ids = {r["id"] for r in rows}
    store.write_bytes(f"{GOLD}/conditions/items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
    out = {s: [i for i in split.get(s, []) + halves[s] if i in ids] for s in ("dev", "test")}
    store.write_json(f"{GOLD}/conditions/split.json", out)
    return {"items": len(rows), "dev": len(out["dev"]), "test": len(out["test"])}


if __name__ == "__main__":
    print(json.dumps(build()))

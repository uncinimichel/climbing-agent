"""Recipe agent scorer and eval.

Gold item (jsonl line): {"id": "<domain>", "input": <recipe agent input>,
  "expected": {"urls": [every known URL on the domain], "content": [the content pages]}}

The recipe's selection is the known URLs its `content` patterns match. Score:
recall = selected gold / gold, precision = selected gold / selected. No network.
"""
from __future__ import annotations

import re

from research.core import evalkit


def selected(recipe: dict, urls: list[str]) -> list[str]:
    pats = [re.compile(p) for p in recipe.get("content", [])]
    return [u for u in urls if any(p.search(u) for p in pats)]


def score(expected: dict, recipe: dict) -> dict:
    gold = set(expected["content"])
    sel = set(selected(recipe, expected.get("urls") or sorted(gold)))
    hit = len(sel & gold)
    return {"recall": hit / len(gold) if gold else 1.0,
            "precision": hit / len(sel) if sel else (1.0 if not gold else 0.0)}


def evaluate(split: str = "test", **kw) -> dict:
    """Run the recipe agent on the gold set; "no gold yet" until gold paths are set in agent.json."""
    return evalkit.run_eval("recipe", score, split=split, **kw)


if __name__ == "__main__":
    r = evaluate()
    print(r["status"], r.get("metrics"), r["report"])

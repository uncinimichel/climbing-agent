"""Protection agent scorer.

expected  {"route", "gear_stated": True|None, "gear_section": the site's gear section or
           None, "validated": bool, "statements": {"style": [...], "fixed_gear": [...],
           "belays": [...]} or None (a person's, scored only when validated)}
output    {"records": [native records]}

gear_found       gold has a gear section: the agent returned the gear to carry
gear_in_section  the agent's gear passage lies inside that section
statements       validated gold only: share of the person's statements that the agent
                 returned (its quote overlaps the statement), over the three lists
no_invented      validated gold only, and the person listed none at all: the agent
                 returned no protection statement
hard_fail        validated gold with no belay statement, and the agent states one
                 (a belay that the page does not describe)
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

_spec = importlib.util.spec_from_file_location("extraction_scorer", Path(__file__).resolve().parents[1] / "extraction" / "scorer.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)
PARTS = ("style", "fixed_gear", "belays")


def ws(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def overlap(a: str, b: str) -> bool:
    a, b = ws(a).lower(), ws(b).lower()
    return bool(a) and bool(b) and (a in b or b in a)


def score(expected: dict, output) -> dict:
    recs = output.get("records", []) if isinstance(output, dict) else []
    want = _base.norm(expected.get("route"))
    rec = next((r for r in recs if _base.norm(_base._val(r["name"])) == want), recs[0] if len(recs) == 1 else None) or {}
    gear = _base._val(rec.get("gear"))
    prot = rec.get("protection") or {}
    said = {p: [(f.get("value"), (f.get("evidence") or [{}])[0].get("quote")) for f in prot.get(p) or []] for p in PARTS}
    m, hard = {}, False
    if expected.get("gear_stated") is True:
        m["gear_found"] = 1.0 if gear else 0.0
        if gear:
            m["gear_in_section"] = 1.0 if ws(gear) in ws(expected.get("gear_section")) else 0.0
    if expected.get("validated") and expected.get("statements") is not None:
        gold = expected["statements"]
        total = sum(len(gold.get(p) or []) for p in PARTS)
        if total:
            hit = sum(1 for p in PARTS for g in gold.get(p) or [] if any(overlap(g, v) or overlap(g, q) for v, q in said[p]))
            m["statements"] = hit / total
        else:
            m["no_invented"] = 0.0 if any(said.values()) else 1.0
        hard = not (gold.get("belays") or []) and bool(said["belays"])
    m["hard_fail"] = hard
    return m

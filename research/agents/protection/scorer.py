"""Protection agent scorer.

expected  {"route", "gear_stated": True|None, "gear_section": the site's gear section or
           None, "validated": bool, "statements": {"style": [...], "fixed_gear": [...],
           "belays": [...]} or None (a person's, scored only when validated)}
output    {"records": [native records]}

gear_found       gold has a gear section: the agent returned the gear to carry
gear_in_section  the agent's gear passage lies inside that section
statements       a person answered the three questions (belays, fixed gear, equipped
                 overall): share of the questions the page answers for which the agent
                 returned a passage that overlaps the person's
no_invented      share of the questions the page does NOT answer for which the agent
                 returned nothing
hard_fail        validated gold with no belay statement, and the agent states one
                 (a belay that the page does not describe)
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from research.stages import extract

_spec = importlib.util.spec_from_file_location("routes_scorer", Path(__file__).resolve().parents[1] / "routes_gold" / "scorer.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)
PARTS = ("style", "fixed_gear", "belays")


def ws(s) -> str:
    """One spelling of quote marks, dashes and spaces: the same form the app's own quote check
    uses. A record's quote is stored in that form, so the gold must be read in it too."""
    return extract.ws(str(s or ""))


def overlap(a: str, b: str) -> bool:
    a, b = ws(a).lower(), ws(b).lower()
    return bool(a) and bool(b) and (a in b or b in a)


def score(expected: dict, output) -> dict:
    recs = output.get("records", []) if isinstance(output, dict) else []
    rec = _base.record_named(recs, expected.get("route")) or {}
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
        # own_gear (added 2026-12-09) is judged only on pages where a person answered that question
        parts = PARTS + (("own_gear",) if "own_gear" in gold else ())
        said.update({p: [(f.get("value"), (f.get("evidence") or [{}])[0].get("quote")) for f in prot.get(p) or []] for p in parts})
        asked = [p for p in parts if gold.get(p)]              # questions the page answers
        silent = [p for p in parts if not gold.get(p)]         # questions the page does not answer
        if asked:
            m["statements"] = sum(1 for p in asked if any(overlap(g, v) or overlap(g, q) for g in gold[p] for v, q in said[p])) / len(asked)
        if silent:
            m["no_invented"] = sum(1 for p in silent if not said[p]) / len(silent)
        hard = not (gold.get("belays") or []) and bool(said["belays"])
    m["hard_fail"] = hard
    return m

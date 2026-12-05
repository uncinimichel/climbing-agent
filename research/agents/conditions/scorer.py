"""Conditions agent scorer.

expected  {"route", "aspect": ["SE", "S"] (the site's own orientation row, mechanical),
           "aspect_row": the row as printed}
output    {"records": [native records]}

aspect_found   gold has an orientation row: the agent returned an aspect statement
aspect_right   every one of the site's own codes is among the compass codes that code
               reads from the agent's statements. More is allowed: the prose often adds
               a true statement the row does not hold ("Orientaciones: SE" and, further
               down, "orientación SW para los 10 primeros largos"), found on the first
               tuning run 2026-12-05, where all six "wrong" pages were of this kind.
Sun, wind, tide, seepage, season and hazards have no gold yet and are not scored.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("extraction_scorer", Path(__file__).resolve().parents[1] / "extraction" / "scorer.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)


def score(expected: dict, output) -> dict:
    recs = output.get("records", []) if isinstance(output, dict) else []
    want = _base.norm(expected.get("route"))
    rec = next((r for r in recs if _base.norm(_base._val(r["name"])) == want), recs[0] if len(recs) == 1 else None) or {}
    facts = (rec.get("conditions") or {}).get("aspect") or []
    m = {"hard_fail": False}
    if expected.get("aspect"):
        m["aspect_found"] = 1.0 if facts else 0.0
        if facts:
            got = {t["value"] for f in facts for t in f.get("tags") or [] if t.get("family") == "aspect"}
            m["aspect_right"] = 1.0 if set(expected["aspect"]) <= got else 0.0
    return m

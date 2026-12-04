"""Approach agent scorer.

expected  {"route", "stated": True|False|None, "section": the approach section's text or
           None, "time": the approach time the page's box shows or None, "validated"}
output    {"records": [native records]}

found              gold has an approach section: the agent returned an approach or parking
                   with a quote
in_section         share of the agent's approach and parking quotes inside that section
nothing_when_none  the page never mentions an approach: the agent returned none
time               gold knows the time the page shows: the agent's approach time holds it
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

_spec = importlib.util.spec_from_file_location("extraction_scorer", Path(__file__).resolve().parents[1] / "extraction" / "scorer.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)


def ws(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def quotes(node) -> list[str]:
    out = []
    if isinstance(node, dict):
        for e in node.get("evidence") or []:
            if isinstance(e, dict) and e.get("quote"):
                out.append(ws(e["quote"]))
        for k, v in node.items():
            if k != "evidence":
                out += quotes(v)
    elif isinstance(node, list):
        for v in node:
            out += quotes(v)
    return out


def score(expected: dict, output) -> dict:
    recs = output.get("records", []) if isinstance(output, dict) else []
    want = _base.norm(expected.get("route"))
    rec = next((r for r in recs if _base.norm(_base._val(r["name"])) == want), recs[0] if len(recs) == 1 else None) or {}
    q = quotes(rec.get("approach")) + quotes(rec.get("parking"))
    m = {}
    if expected.get("stated") is True:
        m["found"] = 1.0 if q else 0.0
        if q and expected.get("section"):
            sec = ws(expected["section"])
            m["in_section"] = sum(1 for x in q if x in sec) / len(q)
    elif expected.get("stated") is False:
        m["nothing_when_none"] = 0.0 if q else 1.0
    if expected.get("time"):
        t = _base._val((rec.get("approach") or {}).get("time"))
        digits = re.sub(r"\D", "", expected["time"])
        m["time"] = 1.0 if t and digits and digits in re.sub(r"\D", " ", str(t)).split() else 0.0
    m["hard_fail"] = False
    return m

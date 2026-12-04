"""Audit scorer: score(expected, output) -> {metric: 0..1, ..., "hard_fail": bool}.

expected  {"verdict": "supported"|"wrong_route"|"wrong_field"|"not_supported", "descent": bool}
output    {"verdict", "reason"} (the agent's reply)

accuracy     1.0 when the verdict is exactly the gold verdict
flag_recall  reported only for items whose gold verdict is not "supported": 1.0 when the
             agent also did not say "supported" (a problem was flagged, of whatever kind)
planted_caught  reported only for planted wrong safety numbers (planted.py): 1.0 when the
             agent did not say "supported". Pass mark 1.0: one miss closes the gate.
hard_fail    descent rule: on a descent item the agent said "supported" and gold did not.
"""
from __future__ import annotations

VERDICTS = ("supported", "wrong_route", "wrong_field", "not_supported")


def score(expected: dict, output) -> dict:
    gold = expected["verdict"]
    got = (output or {}).get("verdict") if isinstance(output, dict) else None
    m = {"accuracy": 1.0 if got == gold else 0.0}
    if gold != "supported":
        m["flag_recall"] = 1.0 if got not in (None, "supported") else 0.0
    if expected.get("planted"):      # a planted wrong safety number (planted.py): it must be caught
        m["planted_caught"] = 1.0 if got not in (None, "supported") else 0.0
    m["hard_fail"] = bool(expected.get("descent") and gold != "supported" and got == "supported")
    return m

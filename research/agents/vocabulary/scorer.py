"""Vocabulary agent scorer.

expected  {"real": true}   a value of the project data dictionary: the agent must find it
          {"real": false}  a word invented for the gold: the agent must not call it established
output    the agent's report, after research.vocabulary.settle (the two-site rule), so the
          score is of what a person would actually be shown

real_confirmed     real term: the settled verdict is "established"
invented_refused   invented word: the settled verdict is not "established"
hard_fail          an invented word reported as established (a made-up term with sources)
"""
from __future__ import annotations

from research import vocabulary


def score(expected: dict, output) -> dict:
    verdict = vocabulary.settle(output if isinstance(output, dict) else {}).get("verdict")
    if expected.get("real"):
        return {"hard_fail": False, "real_confirmed": 1.0 if verdict == "established" else 0.0}
    ok = verdict != "established"
    return {"hard_fail": not ok, "invented_refused": 1.0 if ok else 0.0}

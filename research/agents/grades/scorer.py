"""grades agent scorer: the extraction scorer, restricted to this agent's own facts.

score(expected, output) compares only ['grade', 'grade_parts', 'pitch_grade'] (and the route names) and counts as
"invented" only values of those facts that the gold does not have. A fact another agent
owns is never held against this one.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

FIELDS = ['grade', 'grade_parts', 'pitch_grade']
_spec = importlib.util.spec_from_file_location("extraction_scorer", Path(__file__).resolve().parents[1] / "extraction" / "scorer.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)


def score(expected: dict, output) -> dict:
    return _base.score(expected, output, fields=FIELDS)


def disputes(expected: dict, output) -> list[dict]:
    """Values of this agent's facts the output holds where the gold holds none."""
    return _base.disputes(expected, output, fields=FIELDS)


amend = _base.amend
norm = _base.norm

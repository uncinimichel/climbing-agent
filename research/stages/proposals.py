"""Proposed changes to the route record, and corrections made on live researches
(research/proposals.py). Both are settled by a person on the Agents screen.

    changes.list / changes.decide            a proposed change: accept, reject, ask for more
    corrections.list / corrections.decide    a typed-over value: a lesson for tuning, or not
"""
from __future__ import annotations

from research import proposals
from research.core.actions import ActionError, action, require_human

STAGE = "rules"


@action("changes.list", stage=STAGE,
        summary="Every proposed change to what a route record can hold, with the page's words that showed the gap, what the record holds today and would hold, and the decision so far (read only)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def changes_list(actor):
    return proposals.changes()


@action("changes.decide", stage=STAGE,
        summary="Human only: accept a proposed change to the route record (it is then built), reject it, or ask for more (a note is required to reject or to ask)",
        params={"type": "object", "additionalProperties": False, "required": ["id", "decision"],
                "properties": {"id": {"type": "string", "minLength": 2}, "decision": {"enum": list(proposals.DECISIONS)},
                               "note": {"type": "string"}}})
def changes_decide(actor, id, decision, note=None):
    require_human(actor, "deciding on a change to the route record")
    try:
        return proposals.decide_change(actor, id, decision, note)
    except proposals.ProposalError as e:
        raise ActionError(str(e)) from e


@action("corrections.list", stage=STAGE,
        summary="Every value a person typed over the sources' candidates while reviewing a research, beside what the sources held, and whether it was marked as a lesson for tuning the agents (read only)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def corrections_list(actor):
    return proposals.corrections()


@action("corrections.decide", stage=STAGE,
        summary="Human only: say whether a correction made on a research is a lesson for the agents (tuning only, never a test page) or particular to that route",
        params={"type": "object", "additionalProperties": False, "required": ["key", "use"],
                "properties": {"key": {"type": "string", "minLength": 5}, "use": {"enum": list(proposals.USES)},
                               "note": {"type": "string"}}})
def corrections_decide(actor, key, use, note=None):
    require_human(actor, "turning a correction into a tuning case")
    try:
        return proposals.decide_correction(actor, key, use, note)
    except proposals.ProposalError as e:
        raise ActionError(str(e)) from e

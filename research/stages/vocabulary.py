"""Proposed words of the climbing vocabulary (research/vocabulary.py).

    vocabulary.list     every proposed value with the agent's report and the decision
    vocabulary.check    run the vocabulary agent on the waiting proposals (advice only)
    vocabulary.decide   human only: accept, reject, or ask for more with a note
"""
from __future__ import annotations

from research import vocabulary
from research.core.actions import ActionError, action, require_human

STAGE = "rules"


@action("vocabulary.list", stage=STAGE,
        summary="Every climbing word the catalogues recognise that is not in the data dictionary yet, with what the vocabulary agent found about it and what a person decided (read only)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def list_(actor):
    return vocabulary.listing()


@action("vocabulary.check", stage=STAGE,
        summary="Run the vocabulary agent on proposed words (default: every one still waiting): it looks each up on the web and reports whether it is an established term, with sources. Advice only: it decides nothing",
        params={"type": "object", "additionalProperties": False,
                "properties": {"ids": {"type": "array", "items": {"type": "string"}},
                               "ungated": {"type": "boolean"}}})
def check(actor, ids=None, ungated=False):
    try:
        return vocabulary.check(actor, ids, ungated)
    except vocabulary.VocabularyError as e:
        raise ActionError(str(e)) from e


@action("vocabulary.decide", stage=STAGE,
        summary="Human only: accept a proposed word into the vocabulary, reject it, or ask for more (a note is required to reject or to ask)",
        params={"type": "object", "additionalProperties": False, "required": ["id", "decision"],
                "properties": {"id": {"type": "string", "minLength": 3},
                               "decision": {"enum": list(vocabulary.DECISIONS)},
                               "note": {"type": "string"}}})
def decide(actor, id, decision, note=None):
    require_human(actor, "deciding on a proposed word")
    try:
        return vocabulary.decide(actor, id, decision, note)
    except vocabulary.VocabularyError as e:
        raise ActionError(str(e)) from e

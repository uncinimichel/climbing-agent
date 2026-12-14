"""Test answers a person must judge (research/evaldisputes.py).

    disputes.list      every case: an agent's answer where the gold is silent or differs,
                       on a zero-tolerance mark, with the passage of the page
    disputes.picture   the picture of a picture case (a held-back one: a person only)
    disputes.decide    human only: the agent is right, the gold is right, or leave it out
    disputes.rescore   score the stored runs again under the verdicts (no agent call)
"""
from __future__ import annotations

from research import evaldisputes
from research.core.actions import ActionError, action, require_human

STAGE = "rules"
HIDDEN = "held-back page: shown to a person only"


@action("disputes.list", stage=STAGE,
        summary="Every test answer only a person can judge: a grade, a size or a descent number an agent returned where the gold holds none or another, with the page's words around it and the verdict given so far (read only)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def list_(actor):
    """Held-back pages are for a person's eyes only: an agent gets those cases with the
    page's words, the route and both answers removed (the counts stay)."""
    doc = evaldisputes.listing()
    if actor.get("kind") == "human":
        return doc
    keep = ("agent", "split", "source", "run")
    return {**doc, "cases": [c if c["split"] != "test" else
                             {**{k: c[k] for k in keep}, "decided": bool(c["decision"]), "hidden": HIDDEN} for c in doc["cases"]]}


@action("disputes.picture", stage=STAGE,
        summary="The picture of one disputed picture answer, for showing beside the question (read only). A held-back picture is given to a person only",
        params={"type": "object", "additionalProperties": False, "required": ["key"],
                "properties": {"key": {"type": "string", "minLength": 5}}})
def picture(actor, key):
    try:
        return evaldisputes.picture_bytes(key, human=actor.get("kind") == "human")
    except evaldisputes.DisputeError as e:
        raise ActionError(str(e)) from e


@action("disputes.decide", stage=STAGE,
        summary="Human only: judge one disputed test answer. agent_right: the page says it, the gold takes the value; gold_right: the agent is wrong; leave_out: the page is arguable there (a note is required)",
        params={"type": "object", "additionalProperties": False, "required": ["key", "verdict"],
                "properties": {"key": {"type": "string", "minLength": 5},
                               "verdict": {"enum": list(evaldisputes.VERDICTS)},
                               "note": {"type": "string"},
                               "value": {"description": "with verdict corrected: the value the page gives, as you would write it (for a picture: the kind)", "type": ["string", "number"]}}})
def decide(actor, key, verdict, note=None, value=None):
    require_human(actor, "judging a disputed test answer")
    try:
        return evaldisputes.decide(actor, key, verdict, note, value)
    except evaldisputes.DisputeError as e:
        raise ActionError(str(e)) from e


@action("disputes.rescore", stage=STAGE,
        summary="Score the newest stored eval runs of the agents with disputed answers again, under the verdicts a person gave. No agent is called; a new report is written for each run and the gates read it",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def rescore(actor):
    return evaldisputes.rescore()

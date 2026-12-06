"""The Agents screen (research/training.py): how the agents are tested, what waits for a
person, and the gold queues that used to be separate sheets.

    training.overview        the loop strip, the queues with counts, every agent (read only)
    training.agent           one agent: gate, marks, what stands in the way, scores by site, runs
    training.facts_list      descent, approach and protection pages to confirm
    training.facts_save      human only: one page's labels (gold_topics.save)
    training.pages_list      pages that describe several routes
    training.pages_save      human only: one page's routes (gold_multi.save)
    training.grades_list     grade strings and routes whose grade parts a person lists
    training.grades_save     human only: one card's symbols (gold_parts.save)
    training.prose_list      prose drafts with their values and quotes
    training.prose_save      human only: one page's Approve / Correct / Not stated decisions
    training.prose_approve   human only: approve one page (gold_prose.approve)

The two queues that existed before keep their own actions: disputes.* and vocabulary.*.
Held-back pages are shown in full to a person only; an agent gets the same rows without
the page text, passages, quotes or answers.
"""
from __future__ import annotations

from research import training
from research.core.actions import ActionError, action, require_human

STAGE = "agents"
_LIST = {"type": "object", "additionalProperties": False,
         "properties": {"state": {"enum": list(training.STATES)}, "offset": {"type": "integer", "minimum": 0},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 200}}}
_HELD = " Held-back pages come in full to a person only; an agent gets the same rows without page text, quotes or answers"


def _err(fn, *a, **k):
    try:
        return fn(*a, **k)
    except training.TrainingError as e:
        raise ActionError(str(e)) from e


@action("training.overview", stage=STAGE,
        summary="The Agents screen: how many pages have known answers on each half, how many agents are tested and open, "
                "every queue waiting for a person with what it opens, and every agent with its gate, marks and what stands in the way (read only)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def overview(actor):
    return training.overview(actor)


@action("training.agent", stage=STAGE,
        summary="One agent: what it does, its gate, its latest held-back result as totals (never per page), "
                "what stands in the way and who can move it, scores by site and the last runs (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["name"],
                "properties": {"name": {"type": "string", "minLength": 2}}})
def agent(actor, name):
    return _err(training.agent, name)


@action("training.facts_list", stage=STAGE,
        summary="Pages whose descent, approach and protection a person confirms (the gold_topics sheet): the page, "
                "its sections, the proposals and the labels so far." + _HELD,
        params={**_LIST, "properties": {**_LIST["properties"], "source": {"type": "string"},
                                         "half": {"enum": ["tuning", "held back"]}}})
def facts_list(actor, state="waiting", offset=0, limit=20, source=None, half=None):
    return training.facts(actor, state, offset, limit, source, half)


@action("training.facts_save", stage=STAGE,
        summary="Human only: save one page's descent, approach and protection labels (what the old sheet on port 8767 saved)",
        params={"type": "object", "additionalProperties": False, "required": ["id"],
                "properties": {"id": {"type": "string", "minLength": 2}, "descent": {"type": "object"},
                               "approach": {"type": "object"}, "protection": {"type": "object"}, "note": {"type": "string"}}})
def facts_save(actor, id, descent=None, approach=None, protection=None, note=""):
    require_human(actor, "labelling gold")
    return _err(training.save_facts, actor, {"id": id, "descent": descent or {}, "approach": approach or {},
                                             "protection": protection or {}, "note": note})


@action("training.pages_list", stage=STAGE,
        summary="Real pages that describe several routes, each with a first list of its routes for a person to correct "
                "(the gold_multi sheet; every page is on the tuning half)",
        params=_LIST)
def pages_list(actor, state="waiting", offset=0, limit=20):
    return training.pages(actor, state, offset, limit)


@action("training.pages_save", stage=STAGE,
        summary="Human only: save one page's routes (name, grade as printed, length, pitches), confirmed or not",
        params={"type": "object", "additionalProperties": False, "required": ["id", "routes"],
                "properties": {"id": {"type": "string", "minLength": 2}, "routes": {"type": "array", "items": {"type": "object"}},
                               "confirmed": {"type": "boolean"}, "note": {"type": "string"}}})
def pages_save(actor, id, routes, confirmed=False, note=""):
    require_human(actor, "labelling gold")
    return _err(training.save_pages, actor, {"id": id, "routes": routes, "confirmed": confirmed, "note": note})


@action("training.grades_list", stage=STAGE,
        summary="Grades of the hand gold whose parts a person lists (the gold_parts sheet): each grade, what each symbol "
                "is, and where the page prints it." + _HELD,
        params=_LIST)
def grades_list(actor, state="waiting", offset=0, limit=20):
    return training.grades(actor, state, offset, limit)


@action("training.grades_save", stage=STAGE,
        summary="Human only: save what each symbol of one grade is (free, obligatory, aid...), confirmed or not",
        params={"type": "object", "additionalProperties": False, "required": ["key", "symbols"],
                "properties": {"key": {"type": "string", "minLength": 1}, "symbols": {"type": "array", "items": {"type": "object"}},
                               "confirmed": {"type": "boolean"}, "note": {"type": "string"}}})
def grades_save(actor, key, symbols, confirmed=False, note=""):
    require_human(actor, "labelling gold")
    return _err(training.save_grades, actor, {"key": key, "symbols": symbols, "confirmed": confirmed, "note": note})


@action("training.prose_list", stage=STAGE,
        summary="Prose pages (blogs, reports, guide pages) with drafted values and their quotes, waiting for a person "
                "to approve, correct or mark not stated (the gold_prose review page)." + _HELD,
        params=_LIST)
def prose_list(actor, state="waiting", offset=0, limit=20):
    return training.prose(actor, state, offset, limit)


@action("training.prose_save", stage=STAGE,
        summary="Human only: save one prose page's decisions (per value: approve, correct with the value as written, or not stated; "
                "or leave the page out). Nothing becomes gold until the page is approved",
        params={"type": "object", "additionalProperties": False, "required": ["id"],
                "properties": {"id": {"type": "string", "minLength": 2}, "routes": {"type": "array", "items": {"type": "object"}},
                               "skip": {"type": "boolean"}}})
def prose_save(actor, id, routes=None, skip=False):
    require_human(actor, "labelling gold")
    return _err(training.save_prose, actor, id, routes, skip)


@action("training.prose_approve", stage=STAGE,
        summary="Human only: approve one prose page: its decided values become gold items (gold_prose.approve over the pages approved so far)",
        params={"type": "object", "additionalProperties": False, "required": ["id"],
                "properties": {"id": {"type": "string", "minLength": 2}}})
def prose_approve(actor, id):
    require_human(actor, "approving gold")
    return _err(training.approve_prose, actor, id)


@action("training.test_status", stage=STAGE,
        summary="Where the tests started from the Agents screen stand: which agent, which half, how many agent calls so far, and the verdict when done (counts only; read only)",
        params={"type": "object", "additionalProperties": False, "properties": {"agent": {"type": "string", "minLength": 2}}})
def test_status(actor, agent=None):
    from research import testruns
    return {"jobs": [j for j in testruns.jobs() if not agent or j["agent"] == agent], "running": testruns.running()}


@action("training.test_start", stage=STAGE,
        summary="Human only: run one agent's test now, on the held-back half (test) or the tuning half (dev). It runs beside the app, "
                "one at a time; every page is a model call on the subscription. The gate reads the new report when it ends",
        params={"type": "object", "additionalProperties": False, "required": ["agent"],
                "properties": {"agent": {"type": "string", "minLength": 2}, "half": {"enum": ["test", "dev"]}}})
def test_start(actor, agent, half="test"):
    require_human(actor, "starting an agent's test")
    from research import testruns
    try:
        return testruns.start(actor, agent, half)
    except testruns.TestRunError as e:
        raise ActionError(str(e)) from e


@action("training.test_stop", stage=STAGE, summary="Human only: stop the running test of one agent (nothing is written to its results)",
        params={"type": "object", "additionalProperties": False, "required": ["agent"],
                "properties": {"agent": {"type": "string", "minLength": 2}}})
def test_stop(actor, agent):
    require_human(actor, "stopping an agent's test")
    from research import testruns
    try:
        return testruns.stop(actor, agent)
    except testruns.TestRunError as e:
        raise ActionError(str(e)) from e


@action("training.rescore", stage=STAGE,
        summary="Score one agent's newest stored runs again under today's pass marks, test rules and verdicts. No agent is called; "
                "a new report is written and the gate reads it",
        params={"type": "object", "additionalProperties": False, "required": ["agent"],
                "properties": {"agent": {"type": "string", "minLength": 2}}})
def rescore(actor, agent):
    from research import testruns
    try:
        return testruns.rescore(agent)
    except testruns.TestRunError as e:
        raise ActionError(str(e)) from e

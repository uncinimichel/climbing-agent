"""Which service answers the agents: the Claude subscription or Amazon Bedrock.

    models.status   the one in use, what can be chosen, whether each is set up, today's cost
    models.choose   human only: switch. Refused while a stage or a test is running, so one
                    run is never read half by one service and half by the other.

See research/core/models.py.
"""
from __future__ import annotations

import time

from research.core import actions, models
from research.core.actions import ActionError, action, require_human

STAGE = "agents"
LONG_S = 3.0        # an action running longer than this is work under way, not a screen being read


@action("models.status", stage=STAGE,
        summary="Which service answers the agents now (Claude subscription or Amazon Bedrock), what can be chosen here and whether it is set up, and today's estimated Bedrock cost (read only)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def status(actor):
    return models.status()


@action("models.choose", stage=STAGE,
        summary="Human only: choose which service answers the agents. Each service has its own tests and gates. Refused while something is running",
        params={"type": "object", "additionalProperties": False, "required": ["backend"],
                "properties": {"backend": {"enum": list(models.BACKENDS)}}})
def choose(actor, backend):
    require_human(actor, "choosing the model service")
    from research import testruns
    now = time.monotonic()
    busy = sorted({n for n, t in list(actions.RUNNING.values()) if now - t > LONG_S and n != "models.choose"})
    if testruns.running():
        busy.append("an agent's test")
    if busy:
        raise ActionError(f"something is running ({', '.join(busy)}): wait for it to finish, then switch")
    ok, why = models.ready(backend)
    if not ok:
        raise ActionError(f"{models.BACKENDS[backend]} is not set up: {why}")
    try:
        return models.choose(backend, actor)
    except ValueError as e:
        raise ActionError(str(e)) from e

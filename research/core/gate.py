"""The hard gate (spec "Evals: a hard gate"): an agent that fails its eval cannot feed drafts.

The eval harness (evalkit) writes reports to _evals/<agent>/<date>-<model>-<split>[-n].md.
This module reads the LATEST test-split report per agent and only lets a stage use the
agent when that report says pass for the model the agent is configured with now.

A stage that uses an agent calls `check(agent_name, ungated)` before the agent runs:
- gate open            -> returns None; artefacts are written as usual;
- gate closed, ungated -> returns "ungated"; the stage stamps every artefact it writes
                          with lineage gate "ungated" (review shows it, publish refuses
                          it unless a human passes accept_ungated=true);
- gate closed          -> raises GateClosed (nothing is run).
"""
from __future__ import annotations

import re

from research.core import agents, store
from research.core.actions import ActionError

UNGATED = "ungated"
_REPORT = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)-test(?:-(\d+))?\.md$")
_STATUS = re.compile(r"^- status: \*\*(.+?)\*\*", re.M)


class GateClosed(ActionError):
    pass


def latest_test(agent: str) -> dict | None:
    """{"key", "date", "model", "status"} of the newest test-split report made on the backend
    in use now (subscription or Amazon Bedrock), or None: a test passed on one says nothing
    about the other."""
    from research.core import models
    on_aws = models.backend() == "bedrock"
    best = None
    for k in store.list_keys(f"_evals/{agent}"):
        m = _REPORT.match(k.rsplit("/", 1)[1])
        if not m or models.is_bedrock_label(m.group(2)) != on_aws:
            continue
        order = (m.group(1), store.written_at(k), int(m.group(3) or 1))
        if best is None or order > best[0]:
            best = (order, k, m.group(1), m.group(2))
    if best is None:
        return None
    _, key, date, model = best
    st = _STATUS.search(store.read_bytes(key).decode("utf-8", "replace"))
    return {"key": key, "date": date, "model": model, "status": st.group(1) if st else "unknown"}


def status(agent: str) -> dict:
    """{"agent", "open": bool, "reason", "report"}."""
    from research.core import models
    model = models.label(agents.load(agent)["config"].get("model"))
    r = latest_test(agent)
    if r is None:
        return {"agent": agent, "open": False, "reason": "no test-split eval report", "report": None}
    if r["model"] != model:
        return {"agent": agent, "open": False, "report": r["key"],
                "reason": f"latest test-split eval is for model {r['model']}, agent now uses {model}"}
    from research import settings
    changed = settings.agent_changed_at(agent)
    if changed is not None and (store.root() / r["key"]).stat().st_mtime < changed:
        return {"agent": agent, "open": False, "report": r["key"],
                "reason": "its model or pass marks were changed on the Rules screen after the latest eval: run the eval again"}
    if r["status"] != "pass":
        return {"agent": agent, "open": False, "report": r["key"],
                "reason": f"latest test-split eval status is {r['status']}"}
    # the report must be about the agent as it is now (research.core.evalkit, "versions")
    from research.core import evalkit
    v = evalkit.report_versions(r["key"])
    if v["reader"] and v["reader"] != evalkit.reader_version(agent):
        return {"agent": agent, "open": False, "report": r["key"],
                "reason": "its prompt or schemas were changed after the latest test: run the test again"}
    if v["judge"] and v["judge"] != evalkit.judge_version(agent):
        return {"agent": agent, "open": False, "report": r["key"],
                "reason": "its scorer, gold, verdicts or pass marks were changed after the latest test: "
                          "score the stored run again, or run the test if pages were added"}
    return {"agent": agent, "open": True, "reason": "passed", "report": r["key"],
            **({} if v["reader"] and v["judge"] else {"versions": "not recorded: tested before versions were written into reports"})}


def check(agent: str, ungated: bool = False) -> str | None:
    """None when the gate is open; "ungated" when closed but the caller passed ungated=true;
    otherwise raises GateClosed."""
    st = status(agent)
    if st["open"]:
        return None
    if ungated:
        return UNGATED
    raise GateClosed(f"the {agent} agent has not passed its test-split eval ({st['reason']}): "
                     "it cannot feed drafts. Run its eval, or call again with ungated=true "
                     "(every artefact is then stamped gate=ungated and needs a human's accept_ungated to publish)")


def check_all(names, ungated: bool = False) -> str | None:
    out = None
    for n in names:
        out = check(n, ungated) or out
    return out

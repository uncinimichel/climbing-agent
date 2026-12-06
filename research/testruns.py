"""Running an agent's test from the Agents screen (Michel, 2026-12-06: the screen is the
control panel of every agent).

A test is one agent reading every page of one half of its gold, scored by its own scorer
through the harness (evalkit.run_eval): exactly what the command line does. From the
screen it runs in a separate process, because it takes minutes to an hour and must
outlive the request. Only a person starts or stops one (each page is a model call on the
subscription), and only one runs at a time.

    start(actor, agent, half)   human only (the action checks); returns the job
    stop(actor, agent)          human only
    job(agent), jobs()          where a run stands: read by the screen
    rescore(agent)              score the newest stored runs again, no agent call
    python -m research.testruns <agent> <dev|test>     what the separate process runs

The job file (_jobs/tests/<agent>.json) holds counts and the verdict only, never a page
or an answer, so it is safe to show to anyone.
"""
from __future__ import annotations

import importlib.util
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

from research.core import agents, store

JOBS = "_jobs/tests"
HALVES = {"test": "held-back half", "dev": "tuning half"}
WRITE_EVERY = 1      # agent calls between two writes of the job file


class TestRunError(ValueError):
    __test__ = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _key(agent: str) -> str:
    return f"{JOBS}/{agent}.json"


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
    except (OSError, TypeError, ValueError):
        return False
    return True


def job(agent: str) -> dict | None:
    """The latest run started from the screen for this agent, or None. A run whose
    process is gone without a verdict is reported as stopped."""
    if not store.exists(_key(agent)):
        return None
    j = store.read_json(_key(agent))
    if j.get("state") == "running" and not _alive(j.get("pid")):
        j = {**j, "state": "stopped", "error": j.get("error") or "the run ended without a result (the app or the machine was restarted, or it was stopped)"}
    return j


def jobs() -> list[dict]:
    names = sorted(k.rsplit("/", 1)[1].removesuffix(".json") for k in store.list_keys(JOBS) if k.endswith(".json"))
    return [j for j in (job(n) for n in names) if j]


def running() -> dict | None:
    return next((j for j in jobs() if j["state"] == "running"), None)


def _scorer(agent: str):
    d = agents.load(agent)["dir"]
    if not (d / "scorer.py").exists():
        raise TestRunError(f"{agent} has no scorer, so it has no test to run")
    spec = importlib.util.spec_from_file_location(f"{agent}_screen_scorer", d / "scorer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.score


def pages(agent: str, half: str) -> int:
    """How many gold pages the half holds (a count: the harness reads them, nobody else)."""
    from research.core import evalkit
    try:
        return len(evalkit._load(agent, half, None) or [])
    except Exception:
        return 0


def evaluate(agent: str, half: str, call) -> dict:
    """The same test the command line runs, by kind of agent."""
    from research.core import evalkit
    from research.stages import extract, topics
    if agent in topics.TOPICS:
        return topics.evaluate(agent, half, call=call)
    if agent in ("extraction", "picture"):
        return extract.evaluate(agent, half, call=call)
    return evalkit.run_eval(agent, _scorer(agent), split=half, call=call)


def start(actor: dict, agent: str, half: str = "test", *, spawn=None) -> dict:
    if half not in HALVES:
        raise TestRunError("half must be test (held back) or dev (tuning)")
    if not (agents.AGENTS_DIR / agent / "agent.json").exists():
        raise TestRunError(f"no agent called {agent!r}")
    _scorer(agent)
    n = pages(agent, half)
    if not n:
        raise TestRunError(f"{agent} has no gold on the {HALVES[half]} yet, so there is nothing to test it on")
    busy = running()
    if busy:
        raise TestRunError(f"a test of {busy['agent']} is running; one runs at a time so the subscription is not flooded")
    j = {"agent": agent, "half": half, "state": "running", "pages": n, "calls": 0, "started": _now(), "ts": time.time(),
         "by": actor.get("name"), "model": agents.load(agent)["config"].get("model"), "pid": None}
    store.write_json(_key(agent), j)
    log = store.root() / JOBS / f"{agent}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    spawn = spawn or (lambda cmd, out: subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
                                                       env={**os.environ, "RESEARCH_DATA_DIR": str(store.root())}).pid)
    with open(log, "w") as out:
        j["pid"] = spawn([sys.executable, "-m", "research.testruns", agent, half], out)
    store.write_json(_key(agent), j)
    return j


def stop(actor: dict, agent: str) -> dict:
    j = job(agent)
    if not j or j["state"] != "running":
        raise TestRunError(f"no test of {agent} is running")
    try:
        os.killpg(os.getpgid(int(j["pid"])), signal.SIGTERM)
    except (OSError, TypeError, ValueError):
        pass
    j = {**j, "state": "stopped", "finished": _now(), "error": f"stopped by {actor.get('name')}"}
    store.write_json(_key(agent), j)
    return j


def run(agent: str, half: str, *, call=None) -> dict:
    """What the separate process does: run the test, keep the job file up to date."""
    from research import settings
    settings.apply()
    j = (store.read_json(_key(agent)) if store.exists(_key(agent)) else None) or {"agent": agent, "half": half, "started": _now(), "calls": 0}
    j.update(state="running", pid=j.get("pid") or os.getpid())
    inner = call or agents.claude_call

    def counted(prompt, model, tools):
        j["calls"] += 1
        if j["calls"] % WRITE_EVERY == 0:
            store.write_json(_key(agent), j)
        return inner(prompt, model, tools)
    try:
        r = evaluate(agent, half, counted)
        j.update(state="done", status=r.get("status"), report=r.get("report"), n=r.get("n"),
                 hard_fails=len(r.get("hard_fails") or []), errors=len(r.get("errors") or []))
    except Exception as e:      # the verdict of a crashed run is "failed", with why
        j.update(state="failed", error=f"{type(e).__name__}: {e}"[:400])
    j["finished"] = _now()
    store.write_json(_key(agent), j)
    return j


def rescore(agent: str) -> dict:
    """Score this agent's newest stored run of each half again under today's pass marks,
    test rules and verdicts. No agent is called; a new report is written and the gate
    reads it. (A changed MODEL needs a real run: stored answers are another model's.)"""
    from research.core import evalkit
    if not (agents.AGENTS_DIR / agent / "agent.json").exists():
        raise TestRunError(f"no agent called {agent!r}")
    scorer = _scorer(agent)
    from research import evaldisputes
    out = {}
    for half in ("dev", "test"):
        items_key = evaldisputes.latest(agent, half)
        if not items_key:
            continue
        r = evalkit.rescore(agent, items_key, scorer=scorer)
        out[HALVES[half]] = {"status": r.get("status"), "report": r.get("report"), "reasons": r.get("reasons")}
    if not out:
        raise TestRunError(f"{agent} has no stored run to score again: run its test first")
    return {"agent": agent, "rescored": out}


if __name__ == "__main__":
    res = run(sys.argv[1], sys.argv[2])
    print(res)
    sys.exit(0 if res["state"] == "done" else 1)

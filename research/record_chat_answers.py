"""Record, under the person's own name, answers they gave in a chat session.

When the person cannot open the web app, the session asks them the waiting questions and
writes each answer to research-data/_from_chat/answers.jsonl as the action the screen
would have called: {"action", "params", "asked", "answer", "at"}. Nothing is decided by
that file. The person then runs this once, with their passphrase, and each line is sent
through the same action as the screen, as a human actor:

    RESEARCH_HUMAN_KEY='<passphrase>' PYTHONPATH=. agent/.venv/bin/python -m research.record_chat_answers

Without the right passphrase nothing is recorded (research/humankey.py). A line already
recorded is skipped; a line the action refuses is reported and left for the next run.
"""
from __future__ import annotations

import json
import sys

from research import cli
from research.core import actions, store

FILE = "_from_chat/answers.jsonl"
DONE = "_from_chat/recorded.json"


def main() -> int:
    path = store.root() / FILE
    if not path.exists():
        print("nothing to record")
        return 0
    actor, why = cli.resolve_actor("human", None)
    if actor is None or actor.get("kind") != "human":
        print(f"not recorded: {why}", file=sys.stderr)
        return 2
    actions.load_stages()
    done = store.read_json(DONE) if store.exists(DONE) else {"lines": []}
    ok = bad = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line in done["lines"]:
            continue
        e = json.loads(line)
        try:
            actions.dispatch(e["action"], actor, **e["params"])
        except Exception as x:      # reported, left for the next run
            bad += 1
            print(f"refused: {e['action']} {json.dumps(e['params'], ensure_ascii=False)[:120]}: {type(x).__name__}: {x}", file=sys.stderr)
            continue
        done["lines"].append(line)
        store.write_json(DONE, done)
        ok += 1
        print(f"recorded as {actor.get('name')}: {e['action']} {e['params'].get('id') or ''}")
    print(f"{ok} recorded, {bad} refused")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

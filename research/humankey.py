"""The human key: what makes "human only" more than a label (independent review, 2026-12-06).

Every door to the actions used to take the caller's word for being a person: the local web
API treated every request as human, and the command line accepted `--actor-kind human`. An
agent session on the same machine could therefore call a human-only action.

A person sets a passphrase once, in their own terminal:

    agent/.venv/bin/python -m research.humankey set      (asks twice, shows nothing)
    agent/.venv/bin/python -m research.humankey off      (asks for the current one)

Only a salted, slow hash of it is stored (_settings/human-key.json under the data root),
so reading that file does not give the passphrase. While a key is set:

  - the web API counts a request as a person only when it carries the passphrase (the
    browser asks for it once and keeps it for the tab); without it the caller is an agent,
    and human-only actions answer "allowed: human";
  - the command line accepts `--actor-kind human` only with RESEARCH_HUMAN_KEY set to it.

While no key is set, everything works as before and the app says that human-only is not
enforced. Limits, said plainly: an agent that can write files could delete the hash file
(the app then shows "not enforced" again, which a person sees), and the passphrase must
never be typed into a chat with an agent.
"""
from __future__ import annotations

import getpass
import hashlib
import hmac
import os
import sys

from research.core import store

FILE = "_settings/human-key.json"
ROUNDS = 200_000
MIN_LENGTH = 8


def _hash(key: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", key.encode(), salt, ROUNDS).hex()


def is_set() -> bool:
    return store.exists(FILE)


def check(key: str | None) -> bool:
    """True when `key` is the passphrase. Always False when none is set."""
    if not key or not is_set():
        return False
    doc = store.read_json(FILE)
    return hmac.compare_digest(_hash(key, bytes.fromhex(doc["salt"])), doc["hash"])


def set_key(key: str) -> None:
    if len(key) < MIN_LENGTH:
        raise ValueError(f"the passphrase needs at least {MIN_LENGTH} characters")
    salt = os.urandom(16)
    store.write_json(FILE, {"salt": salt.hex(), "hash": _hash(key, salt), "rounds": ROUNDS})


def off(current: str) -> None:
    if not check(current):
        raise ValueError("that is not the current passphrase")
    (store.root() / FILE).unlink()


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv not in (["set"], ["off"], ["status"]):
        print("usage: python -m research.humankey set | off | status")
        return 2
    if argv == ["status"]:
        print("a human key is set: human-only actions need it" if is_set() else "no human key: human-only is not enforced")
        return 0
    if not sys.stdin.isatty():
        print("run this in your own terminal: the passphrase is typed, never passed on a command line")
        return 2
    try:
        if argv == ["off"]:
            off(getpass.getpass("Current passphrase: "))
            print("Human key removed: human-only is no longer enforced.")
            return 0
        if is_set() and not check(getpass.getpass("Current passphrase: ")):
            print("That is not the current passphrase.")
            return 1
        a, b = getpass.getpass("New passphrase: "), getpass.getpass("Again: ")
        if a != b:
            print("The two do not match.")
            return 1
        set_key(a)
        print("Human key set. The browser will ask for it once; restart nothing.")
        return 0
    except ValueError as e:
        print(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())

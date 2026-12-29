"""The answer keys on both copies of the app (infra/research.sh answers).

The online app and the app on this computer keep separate data. Only what the Agents screen
decides on is carried between them, so Michel can decide anywhere:

    merge DIR      his decisions made online (DIR: the server's copies of `FILES`) join the
                   ones made here, entry by entry, against the last exchange (`BASE`)
    bundle FILE    the gold, the stored test runs and the pictures of the picture cases, for the server
    settle         after the server has the bundle: what both copies now hold is the new BASE

An entry changed on one side takes that side's value. An entry changed on both to different
values is a conflict: the later one by its own time, else the one on this computer; it is
always named. Nothing is decided here: every entry was saved by a person on one of the two.
"""
from __future__ import annotations

import json
import sys
import tarfile
from pathlib import Path

from research.core import store

BASE = "_answersync/base.json"
PROSE = "_gold/routes/prose-decisions.json"
# file -> the key its entries stand under (None: the file itself is the entries)
FILES = {
    "_gold/disputes.json": None, "_gold/topics-labels.json": None, "_gold/agents-screen-decided.json": None,
    "_gold/routes/costa-blanca-parts.json": None, "_gold/routes/multi-labels.json": None, PROSE: "items",
    "_vocabulary/proposals.json": "values", "_proposals/changes.json": "decisions",
}
SHOWN = "_gold/picture/shown"
SKIP = ("source_plan", "requests")      # large, and no queue reads them
CACHES = ("multi-pitch-cache",)         # page caches are left out, but the descent queue reads this one


def _time(entry) -> str:
    return max((str(entry.get(k) or "") for k in ("approved_at", "at", "decided_at")), default="") if isinstance(entry, dict) else ""


def merge_entries(base: dict, mine: dict, theirs: dict) -> tuple[dict, list, list]:
    """(merged, keys taken from the other side, keys in conflict)."""
    out, taken, conflicts = {**mine}, [], []
    for k in dict.fromkeys([*base, *mine, *theirs]):
        b, m, t = base.get(k), mine.get(k), theirs.get(k)
        if t == m or t == b:
            continue
        if m != b:
            conflicts.append(k)
            if _time(t) <= _time(m):
                continue
        taken.append(k)
        if t is None:
            out.pop(k, None)
        else:
            out[k] = t
    return out, taken, conflicts


def merge_doc(name: str, base: dict, mine: dict, theirs: dict) -> tuple[dict, list, list]:
    under = FILES[name]
    if under is None:
        return merge_entries(base, mine, theirs)
    got, taken, conflicts = merge_entries(*(d.get(under) or {} for d in (base, mine, theirs)))
    out = {**theirs, **mine, under: got}
    if "history" in out:        # a log: both sides' lines, each once
        lines = [*(mine.get("history") or []), *(theirs.get("history") or [])]
        out["history"] = sorted({json.dumps(x, sort_keys=True): x for x in lines}.values(), key=lambda x: str(x.get("at") or ""))
    return out, taken, conflicts


def _doc(key: str) -> dict:
    return store.read_json(key) if store.exists(key) else {}


def merge(folder: Path) -> dict:
    base, report = _doc(BASE), {}
    for name in FILES:
        p = folder / name
        if not p.is_file():
            continue
        mine = _doc(name)
        out, taken, conflicts = merge_doc(name, base.get(name) or {}, mine, json.loads(p.read_text()))
        if out != mine:
            store.write_json(name, out)
        if taken or conflicts:
            report[name] = {"from online": taken, "decided on both": conflicts}
    if PROSE in report:
        _prose_gold()
    return report


def _prose_gold() -> None:
    """The gold of the approved prose pages, rebuilt from the merged decisions (as training.approve_prose does)."""
    from research.agents.routes_gold import gold_prose as R
    approved = {i: x["approved"] for i, x in (_doc(PROSE).get("items") or {}).items() if x.get("approved")}
    if approved:
        R.approve({"items": approved}, write=True)


def pictures() -> int:
    """The pictures stay in their own folder on this computer: a copy of those a person is
    asked about goes along, with where each came from."""
    from research import evaldisputes as D
    ctx = _doc(f"{SHOWN}/context.json")
    n = 0
    for c in D.listing()["cases"]:
        if not c["picture"]:
            continue
        path = D.picture_path(c)
        if path is None:
            continue
        key = D.shown_key(c["item"], path.suffix)
        if not store.exists(key):
            store.write_bytes(key, path.read_bytes())
        ctx[c["item"]] = D.picture_context(c["item"]) or ctx.get(c["item"]) or {}
        n += 1
    store.write_json(f"{SHOWN}/context.json", ctx)
    return n


def multi_pitch() -> None:
    """The multi-pitch.com records and page names the descent queue reads from that site's own folder."""
    from research import integration_eval as I
    from research.agents.routes_gold import gold_multipitch as M
    site = "/".join(I.COPY.split("/")[:-2])
    if (store.root() / I.COPY) == I.records_dir():
        return
    for p in I.records_dir().glob("*.json"):
        store.write_bytes(f"{I.COPY}/{p.name}", p.read_bytes())
    for slug in M.local_slugs():
        store.write_bytes(f"{site}/climbs/{slug}/here", b"")


def _wanted(rel: Path) -> bool:
    if rel.parts[2:3] and rel.parts[2] in CACHES:
        return True
    return not any(part in SKIP or part.endswith("-cache") or part.startswith(".") for part in rel.parts) and rel.suffix != ".html"


def bundle(out: Path) -> dict:
    n = pictures()
    multi_pitch()
    root, files = store.root(), 0
    with tarfile.open(out, "w:gz") as tar:      # a tar keeps each file's time: the newest test run is found by it
        for top in ("_gold", "_evals"):
            for p in sorted((root / top).rglob("*")):
                if p.is_file() and _wanted(p.relative_to(root)):
                    tar.add(p, arcname=str(p.relative_to(root)))
                    files += 1
        for name in FILES:
            if not name.startswith("_gold/") and store.exists(name):
                tar.add(root / name, arcname=name)
    store.write_json("_answersync/sent.json", {name: _doc(name) for name in FILES})
    return {"files": files, "pictures": n, "mb": round(out.stat().st_size / 1e6, 1)}


def settle() -> None:
    store.write_json(BASE, _doc("_answersync/sent.json"))


if __name__ == "__main__":
    what, *rest = sys.argv[1:]
    print(json.dumps({"merge": lambda: merge(Path(rest[0])), "bundle": lambda: bundle(Path(rest[0])), "settle": settle}[what](), indent=1, ensure_ascii=False))

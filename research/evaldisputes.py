"""Test answers only a person can judge (Michel, 2026-12-06: "yes do it slowly").

Some pass marks are zero-tolerance: an agent must never return a grade, a size or a
descent number the gold does not hold. But every value an agent keeps already has its
quote on the page, so when the gold is silent there are two possibilities and code cannot
tell them apart:

    the page prints it for this route and the gold forgot it   (the gold is wrong)
    the agent put a printed value on the wrong route or pitch   (the agent is wrong)

Each such case is listed here with the passage of the page, and a person gives a verdict:

    agent_right   the gold takes the agent's answer; every later answer must hold it too
                  (a miss in the gold becomes a standing check)
    gold_right    the gold stands; the case stays a failure
    corrected     neither is right ("V+/6a, not just V+"): the gold takes the value the
                  person types, and the agent's answer is then scored as a wrong value
    leave_out     the page is arguable there; the fact is no longer scored

Until a person decides, a case counts against the agent exactly as before: nothing is
excused by code. Verdicts live in the store (`_gold/disputes.json`, private like the gold)
and are applied to the gold whenever the eval harness loads it (`amended`), so a stored
run can be scored again with no agent call (`rescore`).

    find(agent)                 the cases of one agent's latest tuning and held-back runs
    listing()                   every case of every agent, for the Rules screen
    decide(actor, key, ...)     a person's verdict
    rescore()                   score the latest stored runs again under the verdicts

Agents covered: grades and sizes (a value where the gold has none) and descent (a number
that differs from validated gold, and a descent on a page the gold says has none). And the
picture agent (2026-12-14): the kind of a picture where the agent and the gold differ,
because several kinds overlap and only a person can say which one a picture is. Such a
case shows the picture itself (`picture_bytes`).
"""
from __future__ import annotations

import importlib.util
import re
from datetime import datetime, timezone

from research.core import agents, store

STORE = "_gold/disputes.json"
# agent -> the gold it is scored on (grades and sizes share the routes gold)
FAMILY = {"grades": "routes", "sizes": "routes", "descent": "descent", "picture": "picture"}
VERDICTS = {
    "agent_right": "The page says this for this route: the gold takes the agent's answer",
    "gold_right": "The agent is wrong: the gold stands",
    "leave_out": "The page is arguable here: do not score this fact",
    "corrected": "Neither is right: the gold takes the value you type",
}
AROUND = 320
SECTION = 1200      # of a descent section shown when the agent returned nothing to quote
MIN_NOTE = 5
_ITEMS = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)-(dev|test)(?:-(\d+))?\.items\.jsonl$")
_SCORERS: dict = {}


class DisputeError(Exception):
    pass


def scorer(agent: str):
    if agent not in _SCORERS:
        spec = importlib.util.spec_from_file_location(f"{agent}_scorer_disputes", agents.load(agent)["dir"] / "scorer.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SCORERS[agent] = mod
    return _SCORERS[agent]


def key(agent: str, item_id: str, route, fact: str) -> str:
    return f"{FAMILY[agent]}|{item_id}|{scorer(agent).norm(route)}|{fact}"


def load() -> dict:
    return store.read_json(STORE) if store.exists(STORE) else {}


def amended(agent: str, items: list[dict]) -> list[dict]:
    """Gold items with the verdicts applied (what the eval harness scores against)."""
    if agent not in FAMILY:
        return items
    decided = [(k.split("|"), v) for k, v in load().items() if k.startswith(FAMILY[agent] + "|") and not v.get("replaced")]
    if not decided:
        return items
    by_item: dict[str, dict] = {}
    for (_, item_id, route, fact), v in decided:
        if v["verdict"] == "corrected":     # the gold takes the typed value: the agent's own answer is then scored as wrong
            v = {**v, "verdict": "agent_right", "got": v.get("value")}
        by_item.setdefault(item_id, {})[(route, fact)] = v
    mod = scorer(agent)
    return [{**it, "expected": mod.amend(it["expected"], by_item[it["id"]])} if it["id"] in by_item else it for it in items]


def replace(actor: dict, agent: str, item_id: str) -> int:
    """A person labelled this page again: their newer label stands, and their earlier
    verdicts on the page's facts are no longer laid over it (they would silently undo it,
    found 2026-12-27). The verdicts stay in the file, marked with who replaced them and when."""
    doc, n = load(), 0
    for k, v in doc.items():
        if k.startswith(f"{agent}|{item_id}|") and not v.get("replaced"):
            v["replaced"] = {"by": actor.get("name"), "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "with": "a newer label"}
            n += 1
    if n:
        store.write_json(STORE, doc)
    return n


def latest(agent: str, split: str) -> str | None:
    """The newest per-item results file of one split."""
    best = None
    for k in store.list_keys(f"_evals/{agent}"):
        m = _ITEMS.match(k.rsplit("/", 1)[1])
        if m and m.group(3) == split:
            order = (m.group(1), store.written_at(k), int(m.group(4) or 1))
            if best is None or order > best[0]:
                best = (order, k)
    return best[1] if best else None


def fact_words(fact: str) -> str:
    kind, _, sub = fact.partition(":")
    if kind == "pitch_grade":
        return f"grade of pitch {sub}"
    if kind == "part":
        return f"grade part ({sub.replace('_', ' ')})"
    if fact.startswith("abseil ") and fact != "abseil_count":
        return f"length of abseil {fact.split(' ', 1)[1]} (m)"
    return {"grade": "route grade", "length": "route length (m)", "pitches": "number of pitches",
            "kind": "kind of picture",
            "abseil_count": "number of abseils", "rope_length_m": "rope length (m)",
            "stated": "the page describes a descent"}.get(fact, fact)


def _ws(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def passage(text: str, quote: str | None) -> dict | None:
    """The quote with the page's words around it, so a person sees whose value it is."""
    t, q = _ws(text), _ws(quote)
    at = t.find(q) if q else -1
    if at < 0:
        return None
    return {"before": t[max(0, at - AROUND):at], "quote": q, "after": t[at + len(q):at + len(q) + AROUND]}


def find(agent: str, splits=("dev", "test")) -> list[dict]:
    """The cases of this agent's newest run of each split, against the gold as built (a
    case a person already settled keeps its decision beside it)."""
    from research.core import evalkit
    mod, decided, out = scorer(agent), load(), []
    for split in splits:
        items_key = latest(agent, split)
        if not items_key:
            continue
        gold = {it["id"]: it for it in (evalkit._load(agent, split, None, amend=False) or [])}
        for row in store.read_jsonl(items_key):
            it = gold.get(row["id"])
            if it is None or not isinstance(row.get("output"), dict):
                continue
            for d in mod.disputes(it["expected"], row["output"]):
                k = key(agent, row["id"], d["route"], d["fact"])
                out.append({"key": k, "agent": agent, "split": split, "item": row["id"], "source": it.get("source"),
                            "url": (it.get("input") or {}).get("url"), "route": d["route"], "fact": d["fact"],
                            "what": fact_words(d["fact"]), "gold": d["gold"], "got": d["got"], "written": d.get("written"), "returned": d.get("returned"), "quote": d["quote"],
                            "passage": passage((it.get("input") or {}).get("text"), d["quote"]),
                            "section": _ws(it["expected"].get("section"))[:SECTION] or None,
                            "choices": d.get("choices"), "picture": bool((it.get("input") or {}).get("image_path")),
                            "run": items_key.rsplit("/", 1)[1], "decision": decided.get(k)})
    return out


_CACHE: dict = {}


def _signature() -> tuple:
    """Changes when a run is added or a verdict is given (the listing is read on every
    inbox and Rules request, the result files are large)."""
    return (str(store.root()), store.read_bytes(STORE) if store.exists(STORE) else b"",
            tuple(latest(a, s) for a in FAMILY for s in ("dev", "test")))


def listing() -> dict:
    sig = _signature()
    if _CACHE.get("sig") != sig:
        _CACHE.update(sig=sig, doc=_listing())
    return _CACHE["doc"]


def _listing() -> dict:
    cases = [c for a in FAMILY for c in find(a)]
    waiting = [c for c in cases if not c["decision"]]
    return {"cases": cases, "waiting": len(waiting), "verdicts": VERDICTS,
            "by_agent": {a: {"waiting": sum(1 for c in waiting if c["agent"] == a),
                             "decided": sum(1 for c in cases if c["agent"] == a and c["decision"])} for a in FAMILY},
            "where": STORE}


def waiting() -> list[str]:
    """The keys of the cases still waiting for a person."""
    return [c["key"] for c in listing()["cases"] if not c["decision"]]


def _typed_value(fact: str, value):
    """The value a person typed, as the gold holds that fact: a number for sizes and
    descent numbers, the grade as written otherwise."""
    text = str(value if value is not None else "").strip()
    if not text:
        raise DisputeError("type the value the page gives")
    if fact == "stated":
        raise DisputeError("a typed value does not fit this question: choose one of the other answers")
    if fact in ("length", "pitches", "abseil_count", "rope_length_m") or fact.startswith("abseil "):
        try:
            n = float(text.replace(",", ".").removesuffix("m").strip())
        except ValueError:
            raise DisputeError(f"{fact_words(fact)} is a number: type it without words") from None
        return int(n) if n == int(n) else n
    return text


def decide(actor: dict, key_: str, verdict: str, note: str | None = None, value=None) -> dict:
    if verdict not in VERDICTS:
        raise DisputeError(f"verdict must be one of {', '.join(VERDICTS)}")
    note = (note or "").strip()
    if verdict == "leave_out" and len(note) < MIN_NOTE:
        raise DisputeError("say in a few words why the page is arguable")
    case = next((c for a in FAMILY for c in find(a) if c["key"] == key_), None)
    if case is None:
        raise DisputeError(f"no such case in the latest runs: {key_}")
    right = None
    if verdict == "corrected":
        mod = scorer(case["agent"])
        try:
            right = mod.typed(case["fact"], value) if hasattr(mod, "typed") else _typed_value(case["fact"], value)
        except ValueError as e:
            raise DisputeError(str(e)) from e
    doc = load()
    doc[key_] = {"verdict": verdict, "note": note or None, "by": actor.get("name"),
                 "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "agent": case["agent"], "gold": case["gold"], "got": case["got"], "quote": case["quote"]}
    if verdict == "corrected":
        doc[key_]["value"] = right
    store.write_json(STORE, doc)
    return {"key": key_, **doc[key_], "waiting": len(waiting())}


PICTURE_CAP = 12 * 1024 * 1024
_MAGIC = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png", b"GIF8": "image/gif"}


def picture_bytes(key_: str, human: bool) -> dict:
    """The picture of one case, for showing beside the question. The path comes from the
    gold item the case was found on, never from the caller. A held-back picture is for a
    person's eyes only."""
    import base64
    from pathlib import Path

    from research.core import evalkit
    case = next((c for a in FAMILY for c in find(a) if c["key"] == key_), None)
    if case is None or not case.get("picture"):
        raise DisputeError(f"no picture for this case: {key_}")
    if case["split"] == "test" and not human:
        raise DisputeError("held-back picture: shown to a person only")
    it = next(i for i in (evalkit._load(case["agent"], case["split"], None, amend=False) or []) if i["id"] == case["item"])
    path = Path(it["input"]["image_path"])
    if not path.is_file() or path.stat().st_size > PICTURE_CAP:
        raise DisputeError("the picture's file is missing or too large to show")
    data = path.read_bytes()
    ctype = next((t for m, t in _MAGIC.items() if data.startswith(m)), None)
    if not ctype:
        raise DisputeError("not a picture the app shows (JPEG, PNG or GIF only)")
    ctx = {}
    if case["agent"] == "picture":
        spec = importlib.util.spec_from_file_location("picture_gold_disputes", agents.load("picture")["dir"] / "gold.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ctx = mod.context(case["item"])
    return {"key": key_, "content_type": ctype, "base64": base64.b64encode(data).decode(), "from": ctx}


def rescore(splits=("dev", "test")) -> dict:
    """Score each agent's newest stored run again under the verdicts (no agent call). A new
    report is written; the gate reads the newest held-back report as always."""
    from research.core import evalkit
    out = {}
    for a in FAMILY:
        for split in splits:
            items_key = latest(a, split)
            if not items_key:
                continue
            r = evalkit.rescore(a, items_key, scorer=scorer(a).score)
            out[f"{a} {split}"] = {"status": r.get("status"), "reasons": r.get("reasons"), "report": r.get("report")}
    return out


if __name__ == "__main__":
    import json
    L = listing()
    print(json.dumps({"waiting": L["waiting"], "by_agent": L["by_agent"]}, indent=1))

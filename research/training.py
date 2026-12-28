"""The Agents screen: how the agents are tested, what they need from a person, and the
queues where a person labels gold (decided by Michel on 2026-12-06: "a different screen
where I can see, control and make decisions ... independent from the research").

This module only reads what exists and wraps the four labelling sheets that used to run on
their own ports. It never changes what gold means: the builders, scorers, pass marks and
the gate are untouched; saving calls each sheet's own `save` (or `approve`).

    overview(actor)          the loop strip numbers, the queues with counts, every agent
    agent(name)              one agent: gate, marks, what stands in the way, by-site scores,
                             the last runs (totals only, never per-page results of a
                             held-back run)
    queue(name, actor, ...)  one gold queue's cards; held-back cards reach a person only
    save_*(actor, ...)       a person's label, through the sheet's own save

Held-back pages are for a person's eyes only: for an agent actor every card of a held-back
("test") page keeps its id, site, half and state, and loses the page text, passages,
quotes and answers (`hidden`). Counts are the same for everybody.
"""
from __future__ import annotations

import importlib

import json
import re
import time
from pathlib import Path

from research.core import agents as agentsmod
from research.core import store

HIDDEN = "held-back page: shown to a person only"
AGENTS_DIR = agentsmod.AGENTS_DIR
DECIDED = "_gold/agents-screen-decided.json"      # who saved a card on this screen, and when
PROSE_DECISIONS = "_gold/routes/prose-decisions.json"
RUNS_SHOWN = 6

# One plain sentence per agent: what it does (from each prompt.md and the README).
# A test fails when an agent folder has no sentence here.
DOES = {
    "approach": "Reads a climbing page and copies out how to reach the start of each route and where to park, word for word.",
    "audit": "Checks whether a quote on a page really supports the value stored with it, for that route and that field.",
    "conditions": "Reads a climbing page and copies out which way each route faces, sun, wind, tide, seepage, season and the dangers it names.",
    "descent": "Reads a climbing page and copies out how to get down from each route: ways down, abseils, rope length and stations.",
    "description": "Reads a climbing page and says which routes it describes, where each one is, and the page's own description of it.",
    "leftovers": "Reads a page beside the records made from it and lists every climbing fact no field holds, for a person to see.",
    "grades": "Reads a climbing page and copies out each route's grade and each pitch's grade, with the parts of the grade.",
    "matching": "Decides whether route records from different sites describe one and the same route.",
    "picture": "Looks at a picture from a page and says what kind of climbing picture it is, for example a topo, and copies any credit printed on it.",
    "prompt-improver": "Suggests a better prompt for another agent from that agent's mistakes on the tuning half. A person accepts or rejects it.",
    "protection": "Reads a climbing page and copies out how each route is protected: bolts, pegs, belays and the gear to carry.",
    "sizes": "Reads a climbing page and copies out each route's length, heights, pitch count and pitch lengths.",
    "source-study": "Studies a sample of one website once and describes where that site writes each kind of fact.",
    "survey": "Searches the web for a place and sorts the sources a climber would use to research it.",
    "translation": "Translates climbing text into plain English without changing a single number, grade or descent detail.",
    "websearch": "Runs one web search exactly as asked and reports what it returned. Survey uses it for the place and Capture for each route.",
    "vocabulary": "Looks up a proposed climbing word on the web and reports whether it is an established term. A person decides.",
}

# the gold queues, the agents whose gates each one helps, and the command that turns
# labels into test questions
QUEUES = {
    "answers": {"title": "Judge {n} test answer{s}", "unit": "answers", "one": "answer", "opens": None,
                "next": "Press \"Score the stored runs again\" so the gates read your verdicts (no agent is called)."},
    "facts": {"title": "Confirm descent, approach and protection on {n} page{s}", "unit": "pages", "one": "page",
              "opens": ["descent", "approach", "protection"],
              "next": "Run the gold build so the confirmed pages become test questions: agent/.venv/bin/python research/agents/gold_topics.py build"},
    "pages": {"title": "Label {n} page{s} with several routes", "unit": "pages", "one": "page",
              "opens": ["description", "grades", "sizes"],
              "next": "Run the gold build so the confirmed pages join the gold: agent/.venv/bin/python research/agents/routes_gold/gold_multi.py build, then research/agents/routes_gold/build_gold.py"},
    "grades": {"title": "List every grade printed for {n} route{s}", "unit": "routes", "one": "route",
               "opens": ["grades"],
               "next": "Run the gold build so the confirmed grade parts are scored: agent/.venv/bin/python research/agents/routes_gold/build_gold.py"},
    "prose": {"title": "Approve drafts for {n} prose page{s}", "unit": "pages", "one": "page",
              "opens": ["description", "grades", "sizes"],
              "next": "Run the gold build so the approved pages join the gold: agent/.venv/bin/python research/agents/routes_gold/build_gold.py"},
    "changes": {"title": "Decide on {n} proposed change{s} to the route record", "unit": "changes", "one": "change", "opens": [],
                "next": "An accepted change is built with a code change: python -m research.proposals prints what has been decided."},
    "corrections": {"title": "Say whether {n} correction{s} of yours should teach the agents", "unit": "corrections", "one": "correction", "opens": [],
                    "next": "Corrections you type while reviewing a research appear here. Confirmed lessons are tuning material only: no gate ever scores them."},
    "words": {"title": "Decide on {n} proposed climbing word{s}", "unit": "words", "one": "word", "opens": ["vocabulary"],
              "next": "An accepted word enters the dictionary with a code change: python -m research.vocabulary prints what has been decided."},
}
GOLD_QUEUES = ("facts", "pages", "grades", "prose")

# The pipeline, stage by stage, with the agents that work in each one (Michel, 2026-12-06:
# the Agents screen reflects every agent of every stage and is where each one is tuned,
# tested and set). A stage without an agent is listed too, so the picture is whole.
# A test fails when an agent folder is in no stage.
PIPELINE = [
    {"id": "survey", "title": "Survey", "agents": ["survey", "websearch"],
     "about": "Searches the web for the place and lists the sources worth reading. You approve each source before anything is fetched."},
    {"id": "study", "title": "Study a site", "agents": ["source-study"],
     "about": "Before a new site is read, a sample of its pages is studied once to learn where that site writes each kind of fact."},
    {"id": "roster", "title": "Roster", "agents": [],
     "about": "Lists the crags and routes of the place from the approved sources. Code only: no agent."},
    {"id": "capture", "title": "Capture", "agents": [],
     "about": "Fetches each page politely, at most one a second per site, and stores its text and pictures. Code only: no agent."},
    {"id": "extract", "title": "Extract", "agents": ["description", "grades", "sizes", "descent", "approach", "protection", "conditions", "leftovers", "picture"],
     "about": "Seven agents read every stored page in one shared call, each for one kind of fact, word for word, with a quote for every fact. Code joins their answers by route name and checks every quote against the page."},
    {"id": "match", "title": "Match", "agents": ["matching"],
     "about": "Proposes which records from different sites are the same route. You confirm every match."},
    {"id": "normalise", "title": "Normalise", "agents": ["translation"],
     "about": "Puts values in one shape and translates text into English, keeping the original beside it."},
    {"id": "review", "title": "Review", "agents": [],
     "about": "You decide every field of every route, with the sources side by side. No agent decides anything here."},
    {"id": "audit", "title": "Check", "agents": ["audit"],
     "about": "Before publishing, each stored value is checked once more against the quote and the page it came from."},
    {"id": "publish", "title": "Publish", "agents": [],
     "about": "Only you publish a route. No agent."},
    {"id": "helpers", "title": "Beside the pipeline", "agents": ["vocabulary", "prompt-improver"],
     "about": "Agents that help keep the dictionary and tune the other agents. They read no route page of a research."},
]
TOPIC_AGENTS = ("description", "grades", "sizes", "descent", "approach", "protection", "conditions")
MODELS = ("haiku", "sonnet", "opus", "fable")
# the settings shown on an agent's page: the code files of the stage it works in
STAGE_CODE = {"survey": ("research/stages/survey.py", "research/search.py"), "study": ("research/stages/study.py",),
              "extract": ("research/stages/extract.py", "research/stages/topics.py"), "match": ("research/stages/match.py",),
              "normalise": ("research/stages/normalise.py",), "audit": ("research/stages/audit.py", "research/stages/verify.py"),
              "helpers": ("research/vocabulary.py",)}
TEST_RULES = [
    ("min_source_items", "research.core.evalkit.MIN_SOURCE_ITEMS", "A site is judged on its own only when it has at least this many held-back pages. With fewer it cannot pass or fail a mark."),
    ("max_source_share", "research.core.evalkit.MAX_SOURCE_SHARE", "When one site gives more than this share of the held-back pages, two sites must pass on their own, so one site cannot carry the agent."),
    ("min_kind_sources", "research.core.evalkit.MIN_KIND_SOURCES", "A kind of site (database, blog, guidebook...) counts as covered only with known answers from this many different sites."),
]
STATES = ("waiting", "done", "all")


class TrainingError(ValueError):
    pass


# --- small helpers --------------------------------------------------------------------------

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _stat(path: Path | str | None):
    if not path:
        return None
    try:
        s = Path(path).stat()
        return (str(path), s.st_mtime_ns, s.st_size)
    except OSError:
        return (str(path), None)


def _key_stat(*keys: str) -> tuple:
    """A cheap signature of store files: changes when one is written."""
    return tuple(_stat(store.root() / k) for k in keys)


def _prefix_stat(prefix: str) -> tuple:
    try:
        keys = store.list_keys(prefix)
    except (KeyError, OSError, ValueError):
        keys = []
    return tuple(_stat(store.root() / k) for k in keys)


_CACHE: dict = {}


def _cached(name: str, sig: tuple, make):
    """`make()` once per signature (large result files are read on every request)."""
    sig = (str(store.root()),) + tuple(sig)
    hit = _CACHE.get(name)
    if hit and hit[0] == sig:
        return hit[1]
    doc = make()
    _CACHE[name] = (sig, doc)
    return doc


def _is_human(actor: dict | None) -> bool:
    return (actor or {}).get("kind") == "human"


def _redact(card: dict, keep: tuple) -> dict:
    return {**{k: card.get(k) for k in keep}, "hidden": HIDDEN}


def _decided() -> dict:
    return store.read_json(DECIDED) if store.exists(DECIDED) else {}


def _mark_decided(queue: str, card_id: str, actor: dict) -> dict:
    doc = _decided()
    doc[f"{queue}|{card_id}"] = {"by": actor.get("name"), "at": _now()}
    store.write_json(DECIDED, doc)
    return doc[f"{queue}|{card_id}"]


def _who(queue: str, card_id: str, decided: dict) -> dict | None:
    return decided.get(f"{queue}|{card_id}")


def agent_names() -> list[str]:
    return sorted(d.name for d in AGENTS_DIR.iterdir() if (d / "agent.json").exists())


def _gold_files(name: str) -> tuple[Path | None, Path | None]:
    """The agent's gold files, only when they sit in the data folder or the agent's own
    folder (a path elsewhere is never read from this screen)."""
    from research.core import evalkit
    try:
        items, split = evalkit._gold_paths(name, None)
    except Exception:
        return None, None
    ok = []
    for p in (items, split):
        if p is None:
            ok.append(None)
            continue
        r = Path(p).resolve()
        inside = any(base == r or base in r.parents for base in (store.root().resolve(), (AGENTS_DIR / name).resolve()))
        ok.append(p if inside else None)
    return ok[0], ok[1]


# --- the queues: data from each sheet's own functions -----------------------------------------

def _topic_cards() -> list[dict]:
    from research.agents import gold_topics as G
    from research.agents import reading_aid as aid

    def make():
        try:
            return G.cards()
        except (KeyError, FileNotFoundError):        # no routes gold built yet
            return []
    return _cached("facts", _key_stat(G.SOURCE_ITEMS, G.SOURCE_SPLIT, G.LABELS, aid.CACHE), make)


def _needs_me(c: dict) -> bool:
    """The old sheet's "only what needs me": a reason to look, or an audit of an accepted topic."""
    return any((c.get(t) or {}).get("needs_you") or ((c.get(t) or {}).get("audit") and (c.get(t) or {}).get("by") == "second reader")
               for t in ("descent", "approach", "protection"))


def _facts_state(c: dict) -> str:
    if _needs_me(c):
        return "waiting"
    if any((c.get(t) or {}).get("by") == "human" for t in ("descent", "approach", "protection")):
        return "done"
    return "other"


def _multi_cards() -> list[dict]:
    from research.agents import reading_aid as aid
    from research.agents.routes_gold import gold_multi as M
    return _cached("pages", _key_stat(M.PAGES, M.LABELS, aid.CACHE), M.cards)


def _parts_rows() -> list[dict]:
    from research.agents.routes_gold import gold_parts as P

    def make():
        try:
            rows = P.rows()
        except (KeyError, FileNotFoundError):
            return []
        # each card's half: a grade string shared by several routes is held back when any of
        # its pages is (the passages of those pages are what must not be shown)
        items = [json.loads(x) for x in store.read_bytes(f"{P.OUT}/items.jsonl").decode().splitlines() if x.strip()]
        test = set(store.read_json(f"{P.OUT}/split.json").get("test", []))
        test_urls = {(it.get("input") or {}).get("url") for it in items if it["id"] in test}
        for r in rows:
            for e in r["examples"]:
                e["half"] = "held back" if e["url"] in test_urls else "tuning"
            r["half"] = "held back" if any(e["half"] == "held back" for e in r["examples"]) else "tuning"
        return rows
    return _cached("grades", _key_stat(f"{P.OUT}/items.jsonl", f"{P.OUT}/split.json", P.LABELS), make)


def _prose_decisions() -> dict:
    doc = store.read_json(PROSE_DECISIONS) if store.exists(PROSE_DECISIONS) else {}
    doc.setdefault("format", "prose-review-decisions/1")
    doc.setdefault("items", {})
    return doc


def _prose_drafts() -> list[dict]:
    from research.agents.routes_gold import gold_prose as R
    from research.agents.routes_gold import gold_web as W

    def make():
        out = []
        for d in R.read_drafts():
            out.append({**d, "half": "held back" if W.split_of("prose", d["url"]) == "test" else "tuning"})
        return out
    return _cached("prose", _key_stat(R.DRAFTS), make)


def _prose_state(d: dict, decisions: dict) -> str:
    x = decisions["items"].get(d["id"]) or {}
    return "done" if x.get("approved_at") and not x.get("changed_since_approval") else "waiting"


def counts() -> dict:
    """{queue: {"waiting", "done", "all"}} for every queue (cheap after the first call)."""
    from research import evaldisputes, vocabulary
    out = {}
    try:
        L = evaldisputes.listing()
        n = len(L["cases"])
        out["answers"] = {"waiting": L["waiting"], "done": n - L["waiting"], "all": n,
                          "opens": sorted(a for a, b in L["by_agent"].items() if b["waiting"])}
    except Exception as e:      # a broken report must not take the screen down
        out["answers"] = {"waiting": 0, "done": 0, "all": 0, "opens": [], "error": f"{type(e).__name__}: {e}"}
    facts = [_facts_state(c) for c in _topic_cards()]
    out["facts"] = {"waiting": facts.count("waiting"), "done": facts.count("done"), "all": len(facts)}
    pages = _multi_cards()
    out["pages"] = {"waiting": sum(1 for c in pages if not c["confirmed"]), "done": sum(1 for c in pages if c["confirmed"]), "all": len(pages)}
    rows = _parts_rows()
    out["grades"] = {"waiting": sum(1 for r in rows if not r["confirmed"]), "done": sum(1 for r in rows if r["confirmed"]), "all": len(rows)}
    dec = _prose_decisions()
    prose = [_prose_state(d, dec) for d in _prose_drafts()]
    out["prose"] = {"waiting": prose.count("waiting"), "done": prose.count("done"), "all": len(prose)}
    v = vocabulary.listing()
    out["words"] = {"waiting": len(v["waiting"]), "done": len(v["proposals"]) - len(v["waiting"]), "all": len(v["proposals"])}
    from research import proposals
    ch = proposals.changes()
    out["changes"] = {"waiting": len(ch["waiting"]), "done": len(ch["changes"]) - len(ch["waiting"]), "all": len(ch["changes"])}
    try:
        co = proposals.corrections()
        out["corrections"] = {"waiting": len(co["waiting"]), "done": len(co["corrections"]) - len(co["waiting"]), "all": len(co["corrections"])}
    except Exception as e:      # a broken draft must not take the screen down
        out["corrections"] = {"waiting": 0, "done": 0, "all": 0, "error": f"{type(e).__name__}: {e}"}
    return out


def waiting_gold() -> list[str]:
    """Ids of the cards waiting in the four gold queues (for the inbox)."""
    out = [f"facts:{c['id']}" for c in _topic_cards() if _facts_state(c) == "waiting"]
    out += [f"pages:{c['id']}" for c in _multi_cards() if not c["confirmed"]]
    out += [f"grades:{r['key']}" for r in _parts_rows() if not r["confirmed"]]
    dec = _prose_decisions()
    out += [f"prose:{d['id']}" for d in _prose_drafts() if _prose_state(d, dec) == "waiting"]
    return out


def queues() -> list[dict]:
    """The queue rows of "Waiting for you": the one that opens the most agents first."""
    c = counts()
    rows = []
    for q, meta in QUEUES.items():
        n = c[q]["waiting"]
        opens = c[q].get("opens") if meta["opens"] is None else meta["opens"]
        rows.append({"id": q, "route": f"#/agents/{q}", "title": meta["title"].format(n=n, s="" if n == 1 else "s"),
                     "count": n, "done": c[q]["done"], "all": c[q]["all"], "unit": meta["one"] if n == 1 else meta["unit"], "opens": opens or [],
                     "next": meta["next"], **({"error": c[q]["error"]} if c[q].get("error") else {})})
    return sorted(rows, key=lambda r: (-(len(r["opens"]) if r["count"] else -1), -r["count"], r["id"]))


# --- one queue's cards --------------------------------------------------------------------------

def _page(cards: list[dict], state: str, offset: int, limit: int) -> tuple[list[dict], int]:
    shown = cards if state == "all" else [c for c in cards if c["state"] == state]
    return shown[offset:offset + limit], len(shown)


def facts(actor, state="waiting", offset=0, limit=20, source=None, half=None) -> dict:
    decided = _decided()
    cards = []
    for c in _topic_cards():
        if (source and c["source"] != source) or (half and c["half"] != half):
            continue
        c = {**c, "state": _facts_state(c), "decided": _who("facts", c["id"], decided)}
        if c["half"] == "held back" and not _is_human(actor):
            c = _redact(c, ("id", "source", "half", "state"))
        cards.append(c)
    page, total = _page(cards, state, offset, limit)
    all_ = _topic_cards()
    return {"queue": "facts", "cards": page, "shown": total, "counts": counts()["facts"],
            "sources": sorted({c["source"] for c in all_}), "opens": QUEUES["facts"]["opens"]}


def pages(actor, state="waiting", offset=0, limit=20) -> dict:
    decided = _decided()
    cards = []
    for c in _multi_cards():       # every multi-route page is on the tuning half (gold_multi)
        cards.append({**c, "half": "tuning", "state": "done" if c["confirmed"] else "waiting",
                      "decided": _who("pages", c["id"], decided)})
    page, total = _page(cards, state, offset, limit)
    return {"queue": "pages", "cards": page, "shown": total, "counts": counts()["pages"], "opens": QUEUES["pages"]["opens"]}


def grades(actor, state="waiting", offset=0, limit=20) -> dict:
    from research.agents.routes_gold import gold_parts as P
    decided = _decided()
    cards = []
    for r in _parts_rows():
        r = {**r, "id": r["key"], "state": "done" if r["confirmed"] else "waiting", "decided": _who("grades", r["key"], decided)}
        if r["half"] == "held back" and not _is_human(actor):
            r = _redact(r, ("id", "half", "state", "own", "count"))
        cards.append(r)
    page, total = _page(cards, state, offset, limit)
    return {"queue": "grades", "cards": page, "shown": total, "counts": counts()["grades"], "opens": QUEUES["grades"]["opens"],
            "parts": list(P.PARTS), "systems": list(P.SYSTEMS)}


def prose(actor, state="waiting", offset=0, limit=20) -> dict:
    dec = _prose_decisions()
    decided = _decided()
    cards = []
    for d in _prose_drafts():
        mine = dec["items"].get(d["id"]) or {}
        c = {"id": d["id"], "url": d["url"], "source": d["source"], "language": d["language"], "summary_en": d.get("summary_en"),
             "notes": d.get("notes"), "problems": d.get("problems") or [], "routes": d["routes"], "text": d["input"]["text"],
             "half": d["half"], "state": _prose_state(d, dec), "decision": {k: mine.get(k) for k in ("routes", "skip")},
             "approved_at": mine.get("approved_at"), "changed": bool(mine.get("changed_since_approval")),
             "approve_problems": mine.get("approve_problems"),
             "decided": _who("prose", d["id"], decided)}
        if c["half"] == "held back" and not _is_human(actor):
            c = _redact(c, ("id", "source", "language", "half", "state"))
        cards.append(c)
    page, total = _page(cards, state, offset, limit)
    return {"queue": "prose", "cards": page, "shown": total, "counts": counts()["prose"], "opens": QUEUES["prose"]["opens"]}


# --- saving: each through the sheet's own function ----------------------------------------------

def save_facts(actor, entry: dict) -> dict:
    from research.agents import gold_topics as G
    if entry.get("id") not in {c["id"] for c in _topic_cards()}:
        raise TrainingError(f"no such page in the descent, approach and protection queue: {entry.get('id')}")
    G.save(entry)
    d = entry.get("descent") or {}
    if d.get("touched") and d.get("confirmed"):
        from research import evaldisputes
        evaldisputes.replace(actor, "descent", entry["id"])
    who = _mark_decided("facts", entry["id"], actor)
    return {"id": entry["id"], "decided": who, "counts": counts()["facts"]}


def save_pages(actor, entry: dict) -> dict:
    from research.agents.routes_gold import gold_multi as M
    if entry.get("id") not in {c["id"] for c in _multi_cards()}:
        raise TrainingError(f"no such page in the several-routes queue: {entry.get('id')}")
    M.save(entry)
    who = _mark_decided("pages", entry["id"], actor)
    return {"id": entry["id"], "decided": who, "counts": counts()["pages"]}


def save_grades(actor, entry: dict) -> dict:
    from research.agents.routes_gold import gold_parts as P
    if entry.get("key") not in {r["key"] for r in _parts_rows()}:
        raise TrainingError(f"no such grade in the grade parts queue: {entry.get('key')}")
    P.save(entry)
    who = _mark_decided("grades", entry["key"], actor)
    return {"id": entry["key"], "decided": who, "counts": counts()["grades"]}


ACTIONS = ("approve", "correct", "not_stated")


def _clean_value_decision(d) -> dict | None:
    if not isinstance(d, dict) or d.get("action") not in ACTIONS:
        return None
    out = {"action": d["action"]}
    if d["action"] == "correct":
        out["value"] = d.get("value") if isinstance(d.get("value"), (str, int, float)) else ""
    return out


def save_prose(actor, item_id: str, routes: list | None, skip: bool = False) -> dict:
    """One page's decisions, kept in the store in the format of the old exported file."""
    draft = next((d for d in _prose_drafts() if d["id"] == item_id), None)
    if draft is None:
        raise TrainingError(f"no such draft in the prose queue: {item_id}")
    clean = []
    for i, r in enumerate(draft["routes"]):
        got = (routes or [])[i] if i < len(routes or []) and isinstance((routes or [])[i], dict) else {}
        fields = {f: x for f, x in ((f, _clean_value_decision((got.get("fields") or {}).get(f))) for f in r["fields"]) if x}
        pitch = {str(p["number"]): x for p, x in ((p, _clean_value_decision((got.get("pitch_grades") or {}).get(str(p["number"]))))
                                                  for p in r["pitch_grades"]) if x}
        clean.append({"fields": fields, "pitch_grades": pitch})
    doc = _prose_decisions()
    old = doc["items"].get(item_id) or {}
    doc["items"][item_id] = {**old, "routes": clean, "skip": bool(skip), "by": actor.get("name"), "at": _now()}
    if old.get("approved"):     # the gold keeps what was approved until the page is approved again
        doc["items"][item_id]["changed_since_approval"] = old["approved"] != {"routes": clean, "skip": bool(skip)}
    store.write_json(PROSE_DECISIONS, doc)
    who = _mark_decided("prose", item_id, actor)
    return {"id": item_id, "decided": who, "counts": counts()["prose"]}


def approve_prose(actor, item_id: str) -> dict:
    """"Approve this page": the existing gold_prose.approve over every page approved on this
    screen so far plus this one. approve() rewrites prose-items.jsonl from the decisions it is
    given, so it is given exactly the approved pages; its logic is not changed."""
    from research.agents.routes_gold import gold_prose as R
    drafts = [d for d in R.read_drafts()]
    if item_id not in {d["id"] for d in drafts}:
        raise TrainingError(f"no such draft in the prose queue: {item_id}")
    doc = _prose_decisions()
    if item_id not in doc["items"]:
        raise TrainingError("decide every value on this page first (Approve, Correct or Not stated), or leave the page out")
    approved = {i for i, x in doc["items"].items() if x.get("approved")} | {item_id}
    have = set()
    if store.exists(f"{R.OUT}/prose-items.jsonl"):
        have = {json.loads(x)["id"] for x in store.read_bytes(f"{R.OUT}/prose-items.jsonl").decode().splitlines() if x.strip()}
    outside = sorted(have - approved)
    if outside:
        raise TrainingError(f"{len(outside)} page(s) in prose-items.jsonl were approved from an exported decisions file, "
                            "not on this screen; approving here would drop them. Run "
                            "`agent/.venv/bin/python research/agents/routes_gold/gold_prose.py approve <that file>` instead, "
                            f"or copy its items into {PROSE_DECISIONS} with an approved_at time.")
    decisions = {"reviewer": actor.get("name"), "exported_at": _now(),
                 # every other page as it was approved; this page as decided now
                 "items": {i: ({k: doc["items"][i].get(k) for k in ("routes", "skip")} if i == item_id else doc["items"][i]["approved"])
                           for i in approved}}
    out = R.approve(decisions, drafts, write=True)
    problems = out["skipped"].get(item_id)
    if problems and not doc["items"][item_id].get("skip"):
        doc["items"][item_id]["approve_problems"] = problems
        store.write_json(PROSE_DECISIONS, doc)
        raise TrainingError("not approved: " + "; ".join(problems))
    doc["items"][item_id].update(approved_at=_now(), approved_by=actor.get("name"), approve_problems=None,
                                 changed_since_approval=False,
                                 approved={"routes": doc["items"][item_id].get("routes"), "skip": bool(doc["items"][item_id].get("skip"))})
    store.write_json(PROSE_DECISIONS, doc)
    who = _mark_decided("prose", item_id, actor)
    return {"id": item_id, "decided": who, "skipped": bool(doc["items"][item_id].get("skip")),
            "gold_items": len(out["items"]), "counts": counts()["prose"]}


# --- the agents: gate, marks, what stands in the way ---------------------------------------------

def _report_reasons(md: str) -> tuple[list[str], dict]:
    """Reasons and overall metrics of a report written without a per-item file."""
    reasons, metrics = [], {}
    m = re.search(r"^Not met:\n\n((?:- .*\n?)+)", md, re.M)
    if m:
        reasons = [x[2:].strip() for x in m.group(1).splitlines() if x.startswith("- ")]
    for row in re.finditer(r"^\| (\w+) \| ([\d.]+|-) \| ([\d.]+|-) \|$", md, re.M):
        if row.group(2) != "-":
            metrics[row.group(1)] = float(row.group(2))
    return reasons, metrics


def latest_result(name: str) -> dict | None:
    """The newest held-back run of one agent, judged again under today's rules with no agent
    call and nothing written (evalkit.rescore, write=False). Totals only."""
    from research.core import evalkit, gate
    r = gate.latest_test(name)
    if r is None:
        return None
    items_key = r["key"][:-3] + ".items.jsonl"
    gold_items, _ = _gold_files(name)
    from research import evaldisputes, settings
    sig = _key_stat(r["key"], items_key, evaldisputes.STORE, settings.FILE) + (_stat(gold_items),)

    def make():
        out = {"report": r["key"], "date": r["date"], "model": r["model"], "status": r["status"]}
        if store.exists(items_key) and gold_items is not None:
            try:
                res = evalkit.rescore(name, items_key, write=False)
            except Exception as e:
                res = None
                out["error"] = f"{type(e).__name__}: {e}"
            if res is not None:
                rows = store.read_jsonl(items_key)
                zero = {m for m, v in (res.get("pass_marks") or {}).items() if v >= 1.0}
                out.update(n=res["n"], metrics=res["metrics"], reasons=res["reasons"], judged_status=res["status"],
                           failing={m: sum(1 for x in rows if m in (x.get("metrics") or {}) and float(x["metrics"][m]) < 1.0) for m in zero},
                           hard_fails=len(res["hard_fails"]),
                           by_source={s: {"n": b["n"], "verdict": b["verdict"], "failed": b["failed"], "metrics": b["metrics"]}
                                      for s, b in res["by_source"].items()},
                           by_kind={k: {"n": b["n"], "verdict": b["verdict"], "covered": b["covered"], "sources": b["sources"]}
                                    for k, b in res["by_kind"].items()})
                return out
        reasons, metrics = _report_reasons(store.read_bytes(r["key"]).decode("utf-8", "replace"))
        out.update(reasons=reasons, metrics=metrics, by_source={}, by_kind={}, failing={}, from_report=True)
        return out
    return _cached(f"result:{name}", sig, make)


def _pct(x) -> str:
    try:
        return f"{round(float(x) * 100)}%"
    except (TypeError, ValueError):
        return str(x)


def explain(reason: str, name: str, waiting_answers: int = 0) -> dict:
    """One unmet reason of the judge, in plain words, with who can move it:
    "you" (a queue helps), "Claude" (tuning or running the eval) or "more gold needed"."""
    answers = {"who": "you", "link": "#/agents/answers"} if waiting_answers else {"who": "Claude", "link": None}
    m = re.fullmatch(r"(\d+) hard fail\(s\)", reason)
    if m:
        return {"text": f"{m.group(1)} page(s) broke a rule that allows no mistake (for example an invented descent number).",
                **answers, "raw": reason}
    m = re.fullmatch(r"(\w+) is zero-tolerance and (.+) < 1\.0 over all items", reason)
    if m:
        made = "no held-back page could be scored on it, so it counts as not met" if m.group(2) == "not reported" \
            else f"the agent made at least one (score {_pct(m.group(2))})"
        return {"text": f"{m.group(1).replace('_', ' ')} allows no mistake, and {made}.",
                **answers, "raw": reason}
    m = re.fullmatch(r"(\w+): no source has (\d+) items reporting it", reason)
    if m:
        return {"text": f"{m.group(1).replace('_', ' ')}: no site has {m.group(2)} held-back pages that check it, so it cannot be judged yet.",
                "who": "more gold needed", "link": None, "raw": reason}
    m = re.fullmatch(r"(\w+) on (source|kind) (\S+): (\S+) < (\S+) \((\d+) items\)", reason)
    if m:
        what = f"pages from {m.group(3)}" if m.group(2) == "source" else f"{m.group(3)} pages"
        return {"text": f"{m.group(1).replace('_', ' ')} scores {_pct(m.group(4))} on {what} ({m.group(6)} pages); the pass mark is {_pct(m.group(5))}.",
                "who": "Claude", "link": None, "raw": reason}
    m = re.fullmatch(r"(\S+) is (\d+)% of the split and (\d+) source\(s\) pass on their own; two are needed", reason)
    if m:
        return {"text": f"{m.group(1)} gives {m.group(2)}% of the held-back pages, so two sites must pass on their own; {m.group(3)} does.",
                "who": "more gold needed", "link": None, "raw": reason}
    if reason.startswith("no kind is covered"):
        return {"text": "No kind of site (database, blog, guidebook...) has known answers from two different sites and passes on its own.",
                "who": "more gold needed", "link": None, "raw": reason}
    return {"text": reason, "who": "Claude", "link": None, "raw": reason}


def _gate_reason(st: dict) -> str:
    r = st.get("reason") or ""
    if st.get("open"):
        return "It passed its latest test on the held-back half."
    if r == "no test-split eval report":
        return "It has not been tested on the held-back half yet."
    m = re.match(r"latest test-split eval is for model (\S+), agent now uses (\S+)", r)
    if m:
        return f"It was last tested on {m.group(1)}, and it now runs on {m.group(2)}: it must be tested again."
    m = re.match(r"latest test-split eval status is (.+)", r)
    if m:
        return {"fail": "Its latest test on the held-back half did not meet every pass mark.",
                "no gold yet": "It has no known answers to be tested on yet.",
                "no pass marks": "It has no pass marks yet."}.get(m.group(1), f"Its latest test says: {m.group(1)}.")
    if r.startswith("its prompt or schemas were changed"):
        return "Its instructions were changed after its latest test: it must be tested again."
    if r.startswith("its scorer, gold, verdicts or pass marks were changed"):
        return ("What it is judged by (its gold, your verdicts, its pass marks or its scorer) changed after its latest test: "
                "press \"Score the stored run again\"; if pages were added to the gold, run the test.")
    if "changed on the Rules screen" in r:
        return "Its model or pass marks were changed on the Rules screen after its latest test: it must be tested again."
    return r


def _marks(cfg_marks: dict, res: dict | None) -> list[dict]:
    out = []
    reasons = " ".join((res or {}).get("reasons") or [])
    for m, v in cfg_marks.items():
        score = ((res or {}).get("metrics") or {}).get(m)
        zero = v >= 1.0
        row = {"mark": m, "pass": v, "no_mistake": zero, "score": score}
        if zero:
            row["failing"] = ((res or {}).get("failing") or {}).get(m)
            row["met"] = None if score is None else (score >= 1.0)
        elif score is not None and re.search(rf"(?:^|\s){re.escape(m)}: no source has", reasons):
            row["met"], row["unjudged"] = None, True     # too few pages on any one site to judge it
        else:
            row["met"] = None if score is None else (not re.search(rf"(?:^|\s){re.escape(m)} on ", reasons))
        out.append(row)
    return out


def _row(a: dict, queue_rows: list[dict], waiting_answers: dict) -> dict:
    name = a["agent"]
    res = latest_result(name)
    st = {"open": a["gate_open"], "reason": a["gate_reason"]}
    wa = waiting_answers.get(name, 0)
    way = [] if a["gate_open"] else [explain(r, name, wa) for r in ((res or {}).get("reasons") or [])]
    if not a["gate_open"] and res is None:
        gold_items, _ = _gold_files(name)
        if gold_items is None or not Path(gold_items).exists():
            way.append({"text": "It has no known answers yet: gold has to be built or labelled first.", "who": "more gold needed", "link": None})
        else:
            way.append({"text": "Run its test on the held-back half.", "who": "Claude", "link": None})
    elif not a["gate_open"] and st["reason"] and not st["reason"].startswith("latest test-split eval status"):
        way.append({"text": _gate_reason(st), "who": "Claude", "link": None})
    if not a["gate_open"] and res is not None and not way:
        way.append({"text": "Its stored answers meet every mark under today's rules, but the gate reads the latest report: "
                            "score the stored run again so a new report is written.", "who": "Claude", "link": None})
    if not a["gate_open"]:
        for q in queue_rows:
            if q["count"] and name in q["opens"] and q["id"] != "answers":
                way.append({"text": q["title"] + ".", "who": "you", "link": q["route"]})
    return {"agent": name, "does": DOES.get(name), "model": a["model"], "gate_open": a["gate_open"],
            "gate_words": _gate_reason(st), "gate_reason": a["gate_reason"],
            "marks": _marks(a["pass_marks"], res), "tested": res is not None,
            "result": None if res is None else {k: res.get(k) for k in ("date", "model", "status", "n", "hard_fails", "from_report", "error")},
            "in_the_way": way, "queues": [q["id"] for q in queue_rows if name in q["opens"]]}


def _waiting_answers() -> dict:
    from research import evaldisputes
    try:
        return {a: b["waiting"] for a, b in evaldisputes.listing()["by_agent"].items()}
    except Exception:
        return {}


def gold_counts() -> dict:
    """Distinct gold pages over every agent's gold, and how many are on each half."""
    from research.core import evalkit
    files = []
    for n in agent_names():
        items, split = _gold_files(n)
        if items is not None and split is not None:
            files += [items, split]

    def make():
        tuning, held = set(), set()
        for n in agent_names():
            items, split = _gold_files(n)
            if items is None or split is None or not Path(items).exists() or not Path(split).exists():
                continue
            try:
                held |= {it["id"] for it in (evalkit._load(n, "test", None, amend=False) or [])}
                tuning |= {it["id"] for it in (evalkit._load(n, "dev", None, amend=False) or [])}
            except Exception:
                continue
        tuning -= held
        return {"pages": len(tuning | held), "tuning": len(tuning), "held_back": len(held)}
    from research import settings
    return _cached("gold_counts", tuple(_stat(f) for f in sorted(set(map(str, files)))) + _key_stat(settings.FILE), make)


def stage_of(name: str) -> dict | None:
    return next((s for s in PIPELINE if name in s["agents"]), None)


def _role(name: str) -> dict:
    """What the agent does in the pipeline, in plain words."""
    if name in TOPIC_AGENTS:
        return {"id": "working", "words": "One of the seven agents that read the pages"}
    if name == "prompt-improver":
        return {"id": "helper", "words": "Used only when an agent is tuned; a person accepts or rejects what it suggests"}
    if name == "vocabulary":
        return {"id": "helper", "words": "Pre-checks a proposed word; a person decides"}
    return {"id": "working", "words": "Works in this stage"}


def pipeline(rows: list[dict]) -> list[dict]:
    """The stages in order, each with its agents' names and how many gates are open."""
    by = {r["agent"]: r for r in rows}
    out = []
    for s in PIPELINE:
        names = [n for n in s["agents"] if n in by]
        out.append({"id": s["id"], "title": s["title"], "about": s["about"], "agents": names,
                    "open": sum(1 for n in names if by[n]["gate_open"])})
    return out


def overview(actor) -> dict:
    from research import rulebook
    table = rulebook.agents_table()
    qrows = queues()
    wa = _waiting_answers()
    from research import testruns
    rows = [_row(a, qrows, wa) for a in table]
    for r in rows:
        r["stage"] = (stage_of(r["agent"]) or {}).get("id")
        r["role"] = _role(r["agent"])
    marks = [m for r in rows for m in r["marks"]]
    g = gold_counts()
    strip = {"known_answers": {"pages": g["pages"]},
             "two_halves": {"tuning": g["tuning"], "held_back": g["held_back"]},
             "the_test": {"tested": sum(1 for r in rows if r["tested"]), "agents": len(rows)},
             "pass_marks": {"marks": len(marks), "no_mistake": sum(1 for m in marks if m["no_mistake"])},
             "the_gate": {"open": sum(1 for r in rows if r["gate_open"]), "agents": len(rows)}}
    return {"strip": strip, "queues": qrows, "agents": rows, "waiting": sum(q["count"] for q in qrows),
            "pipeline": pipeline(rows), "running": testruns.running()}


def held_back_runs(name: str) -> int:
    """How many times this agent has read the held-back half (real runs, not re-scorings).
    Every run on the same pages makes the test a little less fair: whoever tunes learns
    from each verdict, even without reading a page."""
    rx = re.compile(r"^\d{4}-\d{2}-\d{2}-.+-test(?:-\d+)?\.md$")
    return sum(1 for k in store.list_keys(f"_evals/{name}")
               if rx.match(k.rsplit("/", 1)[1]) and b"rescored from:" not in store.read_bytes(k))


def _runs(name: str) -> list[dict]:
    from research.core import gate
    out = []
    rx = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)-(dev|test)(?:-(\d+))?\.md$")
    for k in store.list_keys(f"_evals/{name}"):
        m = rx.match(k.rsplit("/", 1)[1])
        if not m:
            continue
        st = gate._STATUS.search(store.read_bytes(k).decode("utf-8", "replace"))
        out.append({"date": m.group(1), "model": m.group(2), "half": "held back" if m.group(3) == "test" else "tuning",
                    "status": st.group(1) if st else "unknown", "rescored": b"rescored from:" in store.read_bytes(k),
                    "_order": (m.group(1), store.written_at(k), int(m.group(4) or 1))})
    out.sort(key=lambda r: r["_order"], reverse=True)
    return [{k: v for k, v in r.items() if k != "_order"} for r in out[:RUNS_SHOWN]]


def _controls(a: dict) -> dict:
    """What a person can set for one agent, with the value in the code beside it."""
    name = a["agent"]
    return {"model": {"key": f"agent:{name}:model", "value": a["model"], "code": a["code_model"],
                      "changed": a["model"] != a["code_model"], "choices": list(MODELS)},
            "marks": [{"mark": m, "key": f"agent:{name}:pass_marks.{m}", "value": v, "code": a["code_pass_marks"].get(m, v),
                       "changed": a["code_pass_marks"].get(m) != v, "no_mistake": v >= 1.0} for m, v in a["pass_marks"].items()]}


def _test_rules(name: str) -> dict:
    """The rules this agent's test is judged by: the three numbers (the agent's own value
    when its agent.json sets one, else the value every agent shares) and its lists."""
    from research import settings as st
    cfg = agentsmod.load(name)["config"]
    st.apply()
    rows = []
    for field, key, meaning in TEST_RULES:
        shared = getattr(importlib.import_module(key.rsplit(".", 1)[0]), key.rsplit(".", 1)[1])
        own = field in cfg
        rows.append({"name": field, "value": cfg[field] if own else shared, "meaning": meaning, "own": own,
                     "key": None if own else key, "default": st.default_of(key), "changed": (not own) and key in st.values()})
    return {"numbers": rows,
            "holdout_sources": cfg.get("holdout_sources") or [], "holdout_seen": len(cfg.get("holdout_seen") or []),
            "met_when_unreported": cfg.get("met_when_unreported") or [], "where": f"research/agents/{name}/agent.json"}


def _gold_by_site(name: str) -> dict:
    """How many gold pages this agent has on each half, by site. Counts only."""
    from research.core import evalkit
    items, split = _gold_files(name)
    if items is None or split is None or not Path(items).exists() or not Path(split).exists():
        return {"sites": [], "tuning": 0, "held_back": 0, "has_gold": False}

    def make():
        by: dict[str, dict] = {}
        for half, col in (("dev", "tuning"), ("test", "held_back")):
            try:
                loaded = evalkit._load(name, half, None, amend=False) or []
            except Exception:
                loaded = []
            for it in loaded:
                site = evalkit.labels(it).get("source") or "unknown"
                by.setdefault(site, {"site": site, "tuning": 0, "held_back": 0})[col] += 1
        sites = sorted(by.values(), key=lambda r: -(r["tuning"] + r["held_back"]))
        return {"sites": sites, "tuning": sum(r["tuning"] for r in sites), "held_back": sum(r["held_back"] for r in sites), "has_gold": True}
    from research import settings
    return _cached(f"gold_by_site:{name}", (_stat(items), _stat(split)) + _key_stat(settings.FILE), make)


def _prompt(name: str) -> dict | None:
    p = AGENTS_DIR / name / "prompt.md"
    if not p.exists():
        return None
    text = p.read_text()
    return {"text": text, "where": f"research/agents/{name}/prompt.md", "lines": text.count("\n") + 1}


def _stage_settings(stage_id: str | None) -> list[dict]:
    from research import rulebook
    files = STAGE_CODE.get(stage_id or "", ())
    if not files:
        return []
    out = []
    for sec in rulebook.settings():
        for it in sec["items"]:
            if it.get("key") and any(it["where"].startswith(f) for f in files):
                out.append({k: it.get(k) for k in ("name", "value", "meaning", "key", "default", "overridden", "where")})
    return out


def agent(name: str) -> dict:
    if name not in agent_names():
        raise TrainingError(f"no agent called {name!r}")
    from research import rulebook
    a = next(x for x in rulebook.agents_table() if x["agent"] == name)
    row = _row(a, queues(), _waiting_answers())
    res = latest_result(name) or {}
    sites = [{"site": s, "pages": b["n"], "verdict": b["verdict"], "failed": b["failed"],
              "metrics": {m: b["metrics"].get(m) for m in a["pass_marks"]}} for s, b in (res.get("by_source") or {}).items()]
    from research import testruns
    stage = stage_of(name)
    has_scorer = (AGENTS_DIR / name / "scorer.py").exists()
    return {**row, "pass_marks": a["pass_marks"], "by_site": sites,
            "kinds": [{"kind": k, **b} for k, b in (res.get("by_kind") or {}).items()],
            "runs": _runs(name), "rules_link": "#/rules?at=agents",
            "stage": None if stage is None else {k: stage[k] for k in ("id", "title", "about")},
            "role": _role(name), "controls": _controls(a), "test_rules": _test_rules(name),
            "gold": _gold_by_site(name), "prompt": _prompt(name), "settings": _stage_settings((stage or {}).get("id")),
            "test": {"can_run": has_scorer, "job": testruns.job(name), "running": testruns.running(),
                     "held_back_runs": held_back_runs(name),
                     "pages": {h: testruns.pages(name, h) for h in testruns.HALVES} if has_scorer else {},
                     "halves": testruns.HALVES}}

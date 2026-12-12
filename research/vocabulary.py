"""Proposed words of the climbing vocabulary, waiting for a person (decided by Michel,
2026-12-05: "you can independently with another agent verify them, flag me those in the
web app and I can approve or give you more context").

The catalogues recognise a few values that are NOT in the project's data dictionary yet
(research/climbtypes.py: PROPOSED kinds of climbing, PROPOSED_ROCKS). Each one is a
proposal. Two things happen to a proposal, and only the second decides anything:

  1. the `vocabulary` agent searches the web for the term (search results only, it opens
     no page) and reports what it found: is it
     an established climbing (or rock) term, what do published sources say it means, do
     its words in other languages hold, does it repeat a value the dictionary already has.
     Code then applies one rule: "established" stands only on two sources from two
     different sites, otherwise the verdict is lowered to "unsure".
  2. a person decides on the Rules screen: accept, reject, or ask for more with a note.

The agent's report is advice. It never moves a value into the dictionary, and an accepted
value still enters the dictionary and the catalogues by a code change (the proposal then
leaves this list by itself, because it is no longer in PROPOSED).

Stored in the data root at _vocabulary/proposals.json:
    {"values": {id: {"check": {...}, "decision": {...}}}, "history": [...]}
"""
from __future__ import annotations

import time
from urllib.parse import urlsplit

from research import climbtypes, conditions, terrain
from research.core import agents, gate, store

FILE = "_vocabulary/proposals.json"
AGENT = "vocabulary"
DECISIONS = ("accept", "reject", "more_context")
NEEDS_NOTE = ("reject", "more_context")
MIN_SITES = 2     # an "established" verdict stands on sources from this many different sites
CALL = None       # tests replace the model call


class VocabularyError(ValueError):
    pass


def proposals() -> list[dict]:
    """Every proposed value, read live from the catalogues."""
    out = [{"id": f"kind:{c}", "family": "kind", "code": c, "meaning": m, "words": list(w)}
           for c, (m, w) in climbtypes.PROPOSED.items()]
    out += [{"id": f"rock:{c}", "family": "rock", "code": c, "meaning": None, "words": list(w)}
            for c, w in climbtypes.PROPOSED_ROCKS.items()]
    out += [{"id": f"terrain:{c}", "family": "terrain", "code": c, "meaning": m, "words": list(w)}
            for c, (m, w) in terrain.PROPOSED.items()]
    # words for a yes or no flag the website shows (research/conditions.py, 2026-12-12)
    out += [{"id": f"hazard:{c}", "family": "hazard", "code": c, "meaning": m, "words": list(w)}
            for c, (m, w) in conditions.PROPOSED_FLAG_WORDS.items()]
    return out


# families the vocabulary agent can look up (its input schema); a proposal of another family
# is decided by the person without the agent's report
LOOKED_UP = ("kind", "rock")


def existing(family: str) -> list[str]:
    """The dictionary codes of a family, so the agent can say when a proposal repeats one."""
    if family == "terrain":
        return sorted(terrain.TERRAIN)
    if family == "hazard":
        return sorted(conditions.HAZARDS)
    return sorted([*climbtypes.KINDS, *climbtypes.FORMS] if family == "kind" else climbtypes.ROCKS)


def load() -> dict:
    return store.read_json(FILE) if store.exists(FILE) else {"values": {}, "history": []}


def listing() -> dict:
    doc = load()
    rows = []
    for p in proposals():
        kept = doc["values"].get(p["id"], {})
        rows.append({**p, "check": kept.get("check"), "decision": kept.get("decision")})
    return {"proposals": rows, "waiting": [r["id"] for r in rows if _open(r)],
            "accepted_not_in_code": [r["id"] for r in rows if (r["decision"] or {}).get("decision") == "accept"],
            "where": "research/climbtypes.py (PROPOSED, PROPOSED_ROCKS); decisions in research-data/" + FILE}


def _open(row: dict) -> bool:
    """Still needs the person: no decision, or they asked for more and a newer check came in."""
    d, c = row.get("decision"), row.get("check")
    if not d or d["at"] < climbtypes.REPROPOSED.get(row.get("id"), ""):
        return True          # never decided, or proposed again since with a changed meaning
    return d["decision"] == "more_context" and bool(c) and c["at"] > d["at"]


def waiting() -> list[str]:
    return listing()["waiting"]


def site_of(url) -> str | None:
    host = (urlsplit(url).hostname or "") if isinstance(url, str) and "://" in url else ""
    host = host.lower().removeprefix("www.")
    return host or None


def settle(out: dict) -> dict:
    """The one rule code applies to the agent's report: "established" needs sources from
    MIN_SITES different sites. Otherwise the verdict becomes "unsure", and says why."""
    sites = sorted({s for s in (site_of(x.get("url")) for x in out.get("sources") or []) if s})
    out = {**out, "sites": sites}
    if out.get("verdict") == "established" and len(sites) < MIN_SITES:
        out["verdict"] = "unsure"
        out["lowered"] = f"the agent said established, with sources from {len(sites)} site(s); {MIN_SITES} are needed"
    return out


def input_of(p: dict, context: str | None = None) -> dict:
    return {"family": p["family"], "code": p["code"], "meaning": p["meaning"], "words": p["words"],
            "dictionary": existing(p["family"]), "context": context}


def check(actor: dict, ids_: list[str] | None = None, ungated: bool = False) -> dict:
    """Run the agent on the proposals named (default: every one still waiting) and keep
    its report beside the proposal. Decides nothing."""
    by = {p["id"]: p for p in proposals()}
    wanted = ids_ or waiting()
    unknown = [i for i in wanted if i not in by]
    if unknown:
        raise VocabularyError(f"not a proposed value: {', '.join(unknown)}")
    not_read = [i for i in wanted if by[i]["family"] not in LOOKED_UP]
    if ids_ and not_read:
        raise VocabularyError(f"the vocabulary agent does not look up {by[not_read[0]]['family']} words: decide {', '.join(not_read)} without its report")
    wanted = [i for i in wanted if i not in not_read]
    stamp = gate.check(AGENT, ungated)
    done, failed = [], []
    for i in wanted:
        doc = load()
        kept = doc["values"].setdefault(i, {})
        note = (kept.get("decision") or {}).get("note") if (kept.get("decision") or {}).get("decision") == "more_context" else None
        try:
            out = settle(agents.run_agent(AGENT, input_of(by[i], note), call=CALL))
        except agents.UsageLimitError:
            raise
        except agents.AgentError as e:
            failed.append({"id": i, "error": str(e)})
            continue
        kept["check"] = {**out, "at": _now(), "actor": actor, "model": agents.load(AGENT)["config"]["model"],
                         "gate": stamp or "passed"}
        store.write_json(FILE, doc)
        done.append(i)
    return {"checked": done, "failed": failed, "gate": stamp or "passed"}


def decide(actor: dict, id_: str, decision: str, note: str | None = None) -> dict:
    if id_ not in {p["id"] for p in proposals()}:
        raise VocabularyError(f"not a proposed value: {id_}")
    if decision not in DECISIONS:
        raise VocabularyError(f"decision must be one of {', '.join(DECISIONS)}")
    note = (note or "").strip()
    if decision in NEEDS_NOTE and len(note) < 5:
        raise VocabularyError("say why in a note (it is what the next check and the next person read)")
    doc = load()
    entry = {"decision": decision, "note": note or None, "actor": actor, "at": _now()}
    doc["values"].setdefault(id_, {})["decision"] = entry
    doc["history"].append({"id": id_, **entry})
    store.write_json(FILE, doc)
    return {"id": id_, **entry}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


if __name__ == "__main__":   # what a person has decided, for whoever makes the code change
    import json
    print(json.dumps({k: v for k, v in listing().items() if k != "where"}, indent=2, ensure_ascii=False))

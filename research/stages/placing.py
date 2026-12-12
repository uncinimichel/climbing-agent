"""Questions a person answers before a route is published (Michel, 2026-12-12).

Same name ("Warn and ask"). A published route of the same research, or of the same crag
folder, whose name folds to the same text (match.fold: case, accents, punctuation) blocks
publishing until a person answers: "same route" (it is not published: merge the two in
Match) or "a different route with the same name", with a note of a few words. The answer
is kept beside the draft (decisions file `same_name`, by the existing record's key, so it
is not asked again for that pair) and with the record (`same_name_answers`). A new version
of the same record is not a duplicate, nor is an earlier record built from the same
source records (a copy left behind when the draft moved folder).

Crag ("You place it first"). A draft in the unknown-crag folder (no source states its
crag in a way the app could match) waits until a person picks a crag (from the roster, or
one the sources of this research name) or marks "crag not known" with a note (decisions
file `crag_placement`). A picked crag moves the draft and its review files the way a
confirmed crag group does (normalise.move_draft, which uses _move_review), and
normalise.run keeps it there. Two draft folders whose names are nearly the same (the
Published screen's rule, webread._one_letter_apart, or the same words once articles are
left out) are one question: same crag or not. The answer is a crag group
(match._write_group): confirmed with the name the person picked as `main`, which moves the
routes of both folders under it, or rejected. The app never picks a crag or merges
folders by itself.

Actions: review.crag_questions (read), review.place_crag and review.same_crag (human
only), publish.same_name (human only).
"""
from __future__ import annotations

import re

from research.core import ids, lineage, store
from research.core.actions import ActionError, action, require_human
from research.stages import match, normalise, review

UNKNOWN = normalise.UNKNOWN_CRAG
MIN_NOTE_WORDS = 3
ANSWERS = {"same_route": "the same route", "different_route": "a different route with the same name"}


def _words(s) -> int:
    return len(re.findall(r"\w+", s or ""))


def _note(note, what) -> str:
    note = (note or "").strip()
    if _words(note) < MIN_NOTE_WORDS:
        raise ActionError(f"{what} needs a note of at least {MIN_NOTE_WORDS} words")
    return note


# -- twin crag folders ---------------------------------------------------------------

def _core(slug: str) -> str:
    return "-".join(t for t in slug.split("-") if t not in match.STOP)


def are_twins(a: str, b: str) -> bool:
    """Two crag folder names that are nearly the same: one letter apart, one the other with
    more words on the end (the Published screen's note), or the same once articles and
    prepositions are left out ("la-pala-del-gallo", "pala-del-gallo")."""
    from research.stages.webread import _one_letter_apart
    if a == b or UNKNOWN in (a, b):
        return False
    if _one_letter_apart(a, b) or a.startswith(b + "-") or b.startswith(a + "-"):
        return True
    ca, cb = _core(a), _core(b)
    return bool(ca and cb) and (ca == cb or _one_letter_apart(ca, cb))


def _folders(rid: str) -> dict:
    """crag folder -> its draft keys."""
    out: dict = {}
    for k in normalise.draft_keys(rid):
        out.setdefault(k.rsplit("/", 2)[1], []).append(k)
    return out


def folder_names(keys: list[str]) -> set:
    """The crag names the drafts of one folder carry (their main name and the others)."""
    out = set()
    for k in keys:
        d = store.read_json(k)
        out |= {d.get("crag")} | set(d.get("crag_alternates") or [])
    return out - {None, UNKNOWN}


def _decided_crag_groups(rid: str) -> list[dict]:
    out = []
    for k in match._crag_current(rid):
        g = store.read_json(k)
        if g.get("kind") == "crag" and g.get("state") in ("confirmed", "rejected") and g.get("relation", "same") == "same":
            out.append({**g, "key": k})
    return out


def twin_answer(names_a: set, names_b: set, decided: list[dict]) -> dict | None:
    """The decided crag group that answers whether these two sets of names are one crag."""
    for g in decided:
        cr = set(g["crags"])
        if cr & names_a and cr & names_b:
            return g
    return None


def twins(rid: str, folders: dict | None = None) -> list[dict]:
    """Open twin questions: pairs of draft folders with near identical names that no
    person has answered yet. Drafts are read only for folders that have a twin."""
    folders = _folders(rid) if folders is None else folders
    slugs = sorted(f for f in folders if f != UNKNOWN)
    pairs = [(a, b) for i, a in enumerate(slugs) for b in slugs[i + 1:] if are_twins(a, b)]
    if not pairs:
        return []
    decided = _decided_crag_groups(rid)
    names = {}
    out = []
    for a, b in pairs:
        for f in (a, b):
            if f not in names:
                names[f] = folder_names(folders[f])
        if not twin_answer(names[a], names[b], decided):
            out.append({"id": f"{a}|{b}", "crags": [a, b], "names": {a: sorted(names[a]), b: sorted(names[b])},
                        "drafts": {a: len(folders[a]), b: len(folders[b])}})
    return out


# -- the published routes of a research, by name ----------------------------------------

def _first_text(cf) -> str | None:
    from research.export import multipitch
    vals = (cf or {}).get("values") or []
    return multipitch._text("", vals[0].get("value")) if vals else None


def summary(rec: dict) -> dict:
    """A route in a few words, to set two routes side by side: name, grade, length,
    pitches, the sites behind it."""
    from research.export import multipitch
    f = rec.get("fields") or {}
    sites = sorted({multipitch._source(v.get("attribution"))["label"] for cf in f.values() for v in cf.get("values") or []})
    return {"name": _first_text(f.get("name")), "crag": _first_text(f.get("crag")), "grade": _first_text(f.get("grade")),
            "length": _first_text(f.get("length")), "pitches": _first_text(f.get("pitch_count")), "sites": sites,
            "key": rec.get("key"), "version": rec.get("version"), "published_at": rec.get("published_at"),
            "published_by": (rec.get("published_by") or {}).get("name")}


def _record_info(rec) -> dict | None:
    if not isinstance(rec, dict):
        return None
    names = [v.get("value") for v in ((rec.get("fields") or {}).get("name") or {}).get("values") or []
             if isinstance(v.get("value"), str)]
    return {"research_id": rec.get("research_id"), "folds": sorted({match.fold(n) for n in names} - {""}),
            "identities": sorted({match.identity(x) for x in rec.get("derived_from") or [] if "/extract/" in x}),
            # the pairs this record's publisher already answered: never asked again from the other side
            "answered": {a["existing"]: a for a in rec.get("same_name_answers") or []},
            "summary": summary(rec)}


def published(rid: str) -> list[dict]:
    """Every published record of the research's region, by name (each file's reading is
    kept while the file is unchanged)."""
    country, region, _ = rid.split("/")
    base = f"record/{country}/{region}/"
    out = []
    for k in store.list_keys(base, max_depth=1):
        parts = k[len(base):].split("/")
        if len(parts) != 2 or not k.endswith(".json") or k.endswith(lineage.SIDECAR):
            continue
        info = store.derived(k, "same_name_v2", _record_info)
        if info and info["folds"]:
            out.append({**info, "key": k, "crag": parts[0], "route": parts[1][:-5]})
    return out


def context(rid: str) -> dict:
    """What the questions read once for a whole research (the inbox builds every draft)."""
    folders = _folders(rid)
    return {"published": published(rid), "twins": twins(rid, folders)}


def same_name_found(rid, crag, route, draft, rec, natives, ctx) -> list[dict]:
    mine = {match.fold(v["value"]) for v in (rec["fields"].get("name") or {}).get("values") or []
            if isinstance(v.get("value"), str)} or {match.fold(draft.get("route"))}
    mine.discard("")
    if not mine:
        return []
    from research.stages.publish import record_key
    own_key = record_key(rid, crag, route)
    own_ids = {match.identity(k) for k in natives if "/extract/" in k}
    out = []
    for p in ctx["published"]:
        if p["key"] == own_key or (p["research_id"] != rid and p["crag"] != crag):
            continue
        if mine & set(p["folds"]) and not own_ids & set(p["identities"]):
            out.append(p)
    return out


def checks(rid, crag, route, draft, rec, natives, dec, ctx=None) -> tuple[list[dict], dict]:
    """(problems, what goes into the record) for one draft."""
    ctx = ctx or context(rid)
    problems, extra = [], {}
    answers = dec.get("same_name") or {}
    kept = []
    from research.stages.publish import record_key
    own_key = record_key(rid, crag, route)
    for p in same_name_found(rid, crag, route, draft, rec, natives, ctx):
        a = answers.get(p["key"]) or p.get("answered", {}).get(own_key)
        where = f"{p['summary']['name'] or p['route']} at {p['crag']}/{p['route']}"
        base = {"target": "same_name", "existing": p["summary"], "records": [p["key"]], "answer": a}
        if a and a["answer"] == "different_route":
            kept.append({"existing": p["key"], "answer": a["answer"], "note": a["note"], "actor": a["actor"], "at": a["at"]})
        elif a and a["answer"] == "same_route":
            problems.append({**base, "problem": f"you said this is the same route as {where}: it is not published. "
                                                "Merge the two in Match (match.map)"})
        else:
            problems.append({**base, "problem": f"a published route has the same name: {where}. "
                                                "Say whether it is the same route (publish.same_name)"})
    if kept:
        extra["same_name_answers"] = kept
    pl = dec.get("crag_placement")
    if crag == UNKNOWN and not pl:
        problems.append({"target": "crag", "problem": "no source states the crag: pick it, or mark it not known with a note (review.place_crag)"})
    elif crag == UNKNOWN and pl.get("choice") == "picked":
        problems.append({"target": "crag", "problem": f"you picked {pl.get('crag')}, but the draft has not moved there: pick it again"})
    if pl:
        extra["crag_placement"] = {k: pl.get(k) for k in ("choice", "crag", "note", "actor", "at")}
    for t in ctx["twins"]:
        if crag in t["crags"]:
            other = next(c for c in t["crags"] if c != crag)
            problems.append({"target": "crag", "records": t["crags"],
                             "problem": f"the crag folder {other} has a nearly identical name: say whether it is the same crag (review.same_crag)"})
    return problems, extra


# -- the crag questions --------------------------------------------------------------

def options(rid: str, folders: dict | None = None) -> list[dict]:
    """The crags a person may pick for a route no source places: the roster's (with their
    position), then the crags the sources of this research name (draft folders)."""
    folders = _folders(rid) if folders is None else folders
    out, seen = [], set()
    rk = f"{ids.research_prefix(rid)}/roster.json"
    for c in (store.read_json(rk).get("crags") or []) if store.exists(rk) else []:
        if not c.get("name") or any(s.get("source_id") == "unattached" for s in c.get("sources") or []):
            continue    # a bucket of routes with no crag is not a crag
        f = ids.slug(c["name"])
        if f not in seen:
            seen.add(f)
            out.append({"name": c["name"], "folder": f, "from": "roster",
                        "position": c.get("lat") is not None and c.get("lon") is not None, "drafts": len(folders.get(f, []))})
    for f, keys in sorted(folders.items()):
        if f == UNKNOWN or f in seen:
            continue
        name = store.read_json(keys[0]).get("crag") or f
        seen.add(f)
        out.append({"name": name, "folder": f, "from": "sources", "position": None, "drafts": len(keys)})
    return out


def questions(rid: str) -> dict:
    """Drafts waiting to be placed, the answered ones, and the open twin questions."""
    folders = _folders(rid)
    unplaced, placed = [], []
    for k in folders.get(UNKNOWN, []):
        route = k.rsplit("/", 1)[1][:-5]
        dec = review.load_decisions(rid, UNKNOWN, route)
        d = store.read_json(k)
        row = {"key": k, "crag": UNKNOWN, "route": route, "name": d.get("route"),
               "sites": sorted({c["record"].split("/extract/", 1)[1].split("/", 1)[0]
                                for _f, _p, df in review.all_targets(d) for c in df["candidates"] if "/extract/" in c["record"]})}
        (placed if dec.get("crag_placement") else unplaced).append({**row, "placement": dec.get("crag_placement")})
    return {"research_id": rid, "unplaced": unplaced, "not_known": placed, "twins": twins(rid, folders),
            "options": options(rid, folders)}


@action("review.crag_questions", stage="review",
        summary="The crag questions of a research: drafts no source places (pick a crag or mark it not known), crag folders with nearly identical names (same crag or not), and the crags a person may pick (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def crag_questions(actor, research_id):
    return questions(research_id)


@action("review.place_crag", stage="review",
        summary="Human only: place a route no source places. choice=picked with crag (a name from review.crag_questions options) moves the draft under that crag; choice=not_known needs a note and publishes it flagged",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route", "choice"],
                "properties": {**review._ROUTE, "choice": {"enum": ["picked", "not_known"]},
                               "to_crag": {"type": "string", "minLength": 1}, "note": {"type": "string"}}})
def place_crag(actor, research_id, crag, route, choice, to_crag=None, note=None):
    require_human(actor, "placing a route under a crag")
    rid = research_id
    if crag != UNKNOWN:
        raise ActionError(f"only a draft in {UNKNOWN} is placed this way; {crag} is a crag a source states")
    k = review.keys(rid, crag, route)
    if not store.exists(k["draft"]):
        raise LookupError(f"no draft {k['draft']}")
    dec = review.load_decisions(rid, crag, route)
    at = lineage.now()
    if choice == "not_known":
        dec["crag_placement"] = {"choice": "not_known", "crag": None, "note": _note(note, "crag not known"),
                                 "actor": actor, "at": at}
        return {**review._save(actor, rid, crag, route, dec, "crag_not_known", "crag", None), "crag": crag, "route": route}
    opt = next((o for o in options(rid) if to_crag and o["name"] == to_crag), None)
    if opt is None:
        raise ActionError(f"{to_crag!r} is not a crag of this research: pick one of review.crag_questions options")
    name = normalise.crag_names(rid).get(opt["name"], (opt["name"],))[0]   # a confirmed crag group's main name
    dec["crag_placement"] = {"choice": "picked", "crag": name, "from": opt["from"], "note": (note or "").strip() or None,
                             "actor": actor, "at": at}
    review._save(actor, rid, crag, route, dec, "place_crag", "crag", None)
    run = lineage.start_run(rid, "review", actor, {"place_crag": route, "crag": name})
    moved = normalise.move_draft(rid, k["draft"], name, actor, run)
    new = moved["to"]
    return {"research_id": rid, "crag": new.rsplit("/", 2)[1], "route": new.rsplit("/", 1)[1][:-5], "moved": moved}


@action("review.same_crag", stage="review",
        summary="Human only: answer whether two crag folders with nearly identical names are one crag. same (with main, the name to publish under) puts the routes of both under it; different keeps them apart. Recorded as a crag group",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crags", "answer"],
                "properties": {"research_id": {"type": "string"},
                               "crags": {"type": "array", "minItems": 2, "maxItems": 2,
                                         "items": {"type": "string", "pattern": review.SLUG}},
                               "answer": {"enum": ["same", "different"]},
                               "main": {"type": "string", "minLength": 1}, "note": {"type": "string"}}})
def same_crag(actor, research_id, crags, answer, main=None, note=None):
    require_human(actor, "saying whether two crags are one")
    rid = research_id
    a, b = crags
    folders = _folders(rid)
    if a not in folders or b not in folders or not are_twins(a, b):
        raise ActionError(f"{a} and {b} are not two crag folders with nearly identical names")
    names = folder_names(folders[a]) | folder_names(folders[b])
    if answer == "same" and main not in names:
        raise ActionError(f"same crag: say which name to publish under, one of {', '.join(sorted(names))}")
    recs = match.load_records(rid)
    members = sorted(k for k, r in recs.items() if match._v(r.get("crag")) in names)
    if not members:
        raise ActionError("no source record names these crags: nothing to record")
    run = lineage.start_run(rid, "match", actor, {"same_crag": [a, b], "answer": answer})
    why = f"{'one crag' if answer == 'same' else 'two crags'}: answered by {actor['name']} for the folders {a} and {b}"
    key = match._write_group(rid, run, actor, members, "confirmed" if answer == "same" else "rejected", None,
                             [why + (f": {note.strip()}" if (note or "").strip() else "")], None,
                             stage_actor=actor, decided_by=actor, crags=sorted(names), relation="same",
                             extra={"main": main} if answer == "same" else None)
    match._set_crag_current(rid, [x for x in match._crag_current(rid) if x != key] + [key], run, actor)
    moved = []
    if answer == "same":
        alts = sorted(names - {main})
        for f in (a, b):
            for k in folders[f]:
                moved.append(normalise.move_draft(rid, k, main, actor, run, crag_group=key, alternates=alts))
    return {"research_id": rid, "group": key, "answer": answer, "main": main if answer == "same" else None,
            "moved": [m for m in moved if m.get("files") is not None and m["from"] != m["to"]]}


@action("publish.same_name", stage="publish",
        summary="Human only: answer whether a route and a published route with the same name are the same route (same_route: not published, merge them in Match) or a different route with the same name (needs a note; publishing goes ahead). Kept beside the draft and with the record",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route", "existing", "answer"],
                "properties": {**review._ROUTE, "existing": {"type": "string", "pattern": "^record/"},
                               "answer": {"enum": list(ANSWERS)}, "note": {"type": "string"}}})
def same_name(actor, research_id, crag, route, existing, answer, note=None):
    require_human(actor, "saying whether two routes with the same name are one")
    from research.stages import publish
    rid = research_id
    rec, _problems, natives, dec = publish.build(actor, rid, crag, route)
    found = [p["key"] for p in same_name_found(rid, crag, route, review.load_draft(rid, crag, route), rec, natives,
                                               {"published": published(rid)})]
    if existing not in found:
        raise ActionError(f"{existing} is not a published route with the same name as this one")
    note = _note(note, "a different route with the same name") if answer == "different_route" else ((note or "").strip() or None)
    dec.setdefault("same_name", {})[existing] = {"answer": answer, "note": note, "actor": actor, "at": lineage.now(),
                                                 # the version answered about: a new one marks the answer (outofdate.py)
                                                 "basis": {"version": store.read_json(existing).get("version")}}
    out = review._save(actor, rid, crag, route, dec, "same_name", existing, None)
    return {**out, "answer": answer, "existing": existing,
            "next": "merge the two in Match (match.map)" if answer == "same_route" else "publish"}

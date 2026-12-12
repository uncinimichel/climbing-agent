"""Stage 9, Publish: draft + human decisions -> a numbered curated record version.

Actions: publish.route (human only), lineage.trace (humans and agents).

Writes INSIDE the research data root (research-data/), never corpus/record/:
    record/<country>/<region>/<crag>/<route>.json                 latest version
    record/<country>/<region>/<crag>/versions/<route>-<n>.json    every version, never overwritten
    research/<id>/draft/<crag>/<route>.decisions-v<n>.json        the decisions as published (frozen)

Preconditions (otherwise nothing is written and the problems are listed):
- every disputed field and pitch field has a decision;
- the descent section is decided field by field, or marked "not stated by any source"
  by a human; every source descent map feature is kept, moved or deleted by a human;
- no curated text repeats a run of VERBATIM_WORDS words from a copyrighted (or unknown
  rights) source: those fields are flagged for the human to rewrite (decide choice=type).
  Names, grades and first ascents are facts, never checked (Michel 2026-12-12). Descent,
  abseil, rope and retreat facts, and (second round, same day) protection, gear, approach
  and parking facts, may keep the page's exact words when picked from that page: such a
  value is published as a quotation with its source named (`quoted_from`, Michel 2026-12-12);
- a published route with the same name in the research (or the crag) has an answer from a
  person, and a draft with no known crag has been placed (research/stages/placing.py).
- the safety check (stage Verify) has been run on the draft as it is now, and every red
  row of it has been cleared by a human with a reason. How each safety fact was checked
  is written into the record (`safety_check`).
Agreed, non-descent fields without a decision take the draft's suggestion, accepted by
the publisher. Pictures (the draft's linked pictures, and any inside a decided value) are
attached only when their capture's rights label is own, open licence or permission held;
the rest are listed as private evidence links. Each keeps its target (place). Pictures
need no decision and never block publishing.
"""
from __future__ import annotations

import copy
import posixpath
import re

from research import sources
from research.core import ids, lineage, store
from research.core.actions import ActionError, action, require_human
from research.core.schemas import validate
from research.stages import review, verify

FREE_RIGHTS = ("own", "open_licence", "permission_held")
VERBATIM_WORDS = 8
CHOICE_TO_DECISION = {"accept": "accepted", "pick": "picked", "type": "typed", "several": "several"}


class NotReady(ActionError):
    pass


# -- rights --------------------------------------------------------------------------

def capture_manifest(key: str) -> dict | None:
    """The capture manifest entry for a capture key (raw file or manifest), if one is found:
    <stem>.json beside it, <key>.json, or manifest.json(l) in its folder."""
    if not key:
        return None
    stem = key.rsplit(".", 1)[0] if "." in key.rsplit("/", 1)[-1] else key
    folder = posixpath.dirname(key)
    # the capture stage's manifest: <folder>/<capture_id>.capture.json (raw may be <capture_id>-<n>.<ext>)
    cid16 = re.match(r"[0-9a-f]{16}", key.rsplit("/", 1)[-1])
    stage_manifest = f"{folder}/{cid16.group(0)}.capture.json" if cid16 else None
    for k in (key if key.endswith(".json") else None, stage_manifest, stem + ".json", key + ".json"):
        if k and store.exists(k):
            doc = store.read_json(k)
            if isinstance(doc, dict) and ("rights" in doc or "capture_id" in doc):
                return doc
    entries = store.read_jsonl(f"{folder}/manifest.jsonl")
    if store.exists(f"{folder}/manifest.json"):
        m = store.read_json(f"{folder}/manifest.json")
        entries += m if isinstance(m, list) else m.get("captures", [])
    cid = stem.rsplit("/", 1)[-1]
    for e in entries:
        if e.get("raw_key") == key or e.get("capture_id") == cid:
            return e
    return None


def rights_of(*capture_keys) -> str | None:
    for k in capture_keys:
        m = capture_manifest(k)
        if m and m.get("rights"):
            return m["rights"]
    return None


def record_rights(native_key: str) -> str | None:
    try:
        native = store.read_json(native_key)
    except KeyError:
        return None
    return rights_of(native.get("capture"))


# -- verbatim copy check ---------------------------------------------------------------

def _strings(o, keys=None):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            if keys is None or k in keys or isinstance(v, (dict, list)):
                yield from _strings(v, keys)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v, keys)


def _grams(text: str, n: int) -> set:
    w = re.findall(r"\w+", text.lower())
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


# facts, never prose: not checked for copied text and not part of the prose a value is compared with
NOT_PROSE = ("name", "crag", "sector", "alternate_names", "grade", "proposed_grade", "first_ascent")
NOT_PROSE_PITCH = ("grade",)
# safety facts that may be published in the page's words, as a credited quote (Michel 2026-12-12):
# descent, abseil, rope and retreat, then protection, gear, approach and parking.
# Description, history, conditions, flags, access and restriction text are still refused when copied.
QUOTE_HEADS = ("descent", "abseil", "rope", "retreat", "protection", "gear", "approach", "parking")


def is_fact_not_prose(field: str, pitch: int | None = None) -> bool:
    return field in (NOT_PROSE if pitch is None else NOT_PROSE_PITCH)


def may_quote(field: str, pitch: int | None = None) -> bool:
    """Descent fields, descent methods and stations, abseils, abseil count, rope length,
    ropes, retreat and abseils on the route. Every protection fact (own gear too), gear,
    every approach field (text, time, steps, ways, difficulty) and every parking field.
    Never a pitch field."""
    return pitch is None and re.split(r"[.\[]", field, maxsplit=1)[0].startswith(QUOTE_HEADS)


def quoted_from(record_key: str) -> dict:
    """The source a quoted value is credited to: its site and page address."""
    try:
        native = store.read_json(record_key)
    except KeyError:
        native = {}
    url = native.get("source_url")
    host = (re.match(r"^[a-z]+://([^/:?#]+)", url or "") or [None, None])[1]
    site = (host or "").removeprefix("www.") or native.get("source")
    if not site:
        m = re.search(r"/extract/([^/]+)/", record_key or "")
        site = m.group(1) if m else "a source"
    return {"site": site, "url": url}


def protected_prose(draft: dict) -> list[tuple[str, set]]:
    """(native record key, word n-grams) for each copyrighted or unknown-rights source."""
    out, seen = [], {}
    for _f, _p, df in review.all_targets(draft):
        if is_fact_not_prose(_f, _p):
            continue
        for c in df["candidates"]:
            rec = c["record"]
            if rec not in seen:
                seen[rec] = record_rights(rec) not in FREE_RIGHTS
            if seen[rec]:
                grams = set()
                for s in _strings(c["original"], {"as_written", "quote"}):
                    grams |= _grams(s, VERBATIM_WORDS)
                if grams:
                    out.append((rec, grams))
    return out


def copied_from(value, prose) -> list[str]:
    hits = []
    for s in _strings(value):
        g = _grams(s, VERBATIM_WORDS)
        hits += [rec for rec, grams in prose if g & grams and rec not in hits]
    return hits


# -- pictures -------------------------------------------------------------------------

def take_pictures(value, target, found: list):
    """Copy of value without any "pictures" lists; their refs go into found."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k == "pictures" and isinstance(v, list):
                found += [{**p, "target": target} for p in v if isinstance(p, dict) and "picture" in p]
            else:
                out[k] = take_pictures(v, target, found)
        return out
    if isinstance(value, list):
        return [take_pictures(v, target, found) for v in value]
    return value


def draft_pictures(draft: dict) -> list:
    """The draft's linked pictures (normalise), each with its place as a target. They need
    no decision and never block publishing."""
    return [{"picture": p["picture"], "capture": p["capture"], "caption": p.get("caption"), "target": p.get("target")}
            for p in draft.get("pictures") or [] if isinstance(p, dict) and p.get("picture")]


def sort_pictures(refs: list) -> tuple[list, list]:
    """Free rights -> attached, the rest -> private evidence. One picture linked at two
    places is kept at both (a picture is never dropped for its place)."""
    attached, private, seen = [], [], set()
    for r in refs:
        if (r["picture"], r.get("target")) in seen:
            continue
        seen.add((r["picture"], r.get("target")))
        m = capture_manifest(r["picture"]) or capture_manifest(r["capture"]) or {}
        pic = {"picture": r["picture"], "capture": r["capture"], "caption": r.get("caption"),
               "rights": m.get("rights"), "url": m.get("url"), "target": r.get("target"),
               **({"attached_by": r["attached_by"]} if r.get("attached_by") else {})}   # a person's attachment in review
        (attached if pic["rights"] in FREE_RIGHTS else private).append(pic)
    return attached, private


# -- building ------------------------------------------------------------------------

def record_key(research_id: str, crag: str, route: str) -> str:
    country, region, _ = research_id.split("/")
    return f"record/{country}/{region}/{crag}/{route}.json"


def _curated_field(dec_entry, target, pictures):
    vals = []
    for v in dec_entry["values"]:
        attr = ({"kind": "curator", "record": None, "evidence": v.get("evidence", []), "actor": dec_entry["actor"]}
                if v["entered_by_curator"] else
                {"kind": "source", "record": v["record"], "evidence": v["evidence"], "actor": dec_entry["actor"],
                 **({"source_check": v["source_check"]} if v.get("source_check") else {})})
        out = {"value": take_pictures(copy.deepcopy(v["value"]), target, pictures), "attribution": attr}
        if v.get("original") is not None:
            out["original"] = v["original"]
        if v.get("approximate"):          # the page said "circa": the mark is never dropped
            out["approximate"] = True
        if v.get("numbers"):              # a way down's own numbers are published with that way, never apart from it
            out["numbers"] = v["numbers"]
        if v.get("flag"):                 # a stated yes or no is published with its words
            out["flag"] = v["flag"]
        vals.append(out)
    return {"values": vals, "decision": CHOICE_TO_DECISION[dec_entry["choice"]],
            "decided_by": dec_entry["actor"], "decided_at": dec_entry["at"]}


def build(actor, research_id, crag, route, ctx=None):
    """(record without key/version/lineage, problems, native keys, decisions). `ctx`: what
    the publish questions read once for a whole research (placing.context)."""
    draft = review.load_draft(research_id, crag, route)
    dec = review.load_decisions(research_id, crag, route)
    problems, natives, pictures = [], set(), []
    at = lineage.now()
    prose = protected_prose(draft)

    def field_for(field, pitch, df):
        t = review.target_key(field, pitch)
        for c in df["candidates"]:
            natives.add(c["record"])
        if field.endswith(".map_features"):
            return None  # decided feature by feature below (keep / move / delete)
        d = dec["fields"].get(t)
        if d is None and review.is_legacy(field, df):
            return None  # a legacy category is undecided, never a source statement: not published
        if d is None:
            if df["disputed"]:
                problems.append({"target": t, "problem": "disputed field has no decision"})
                return None
            if review.is_descent(field):
                if df["candidates"]:
                    problems.append({"target": t, "problem": "descent field needs a human decision"})
                return None
            s = review.suggestion_of(field, df)
            if s is None:
                return None
            d = {"choice": "accept", "values": [review._from_candidate(df, s["candidate"], field)],
                 "actor": actor, "at": at}
        if review.is_descent(field):
            for v in d["values"]:
                if not (v["entered_by_curator"] or v["evidence"]) or d["actor"]["kind"] != "human":
                    problems.append({"target": t, "problem": "descent value without source evidence or curator entry"})
        cf = _curated_field(d, t, pictures)
        if is_fact_not_prose(field, pitch):
            return cf   # a name, grade or first ascent is a fact, never copied prose
        hits = []
        for v in cf["values"]:
            got = copied_from([v["value"]], prose)
            own = v["attribution"].get("record")
            if got and may_quote(field, pitch) and v["attribution"]["kind"] == "source" and own in got:
                v["quoted_from"] = quoted_from(own)   # the page's own words: published as its quote, credited
                continue
            hits += [r for r in got if r not in hits]
        if hits:
            problems.append({"target": t, "problem": "verbatim copy of copyrighted prose: rewrite it (choice=type)",
                             "records": hits})
        return cf

    fields = {}
    for f, df in draft["fields"].items():
        if (cf := field_for(f, None, df)) is not None:
            if f == "pictures":
                continue  # route pictures go through the rights filter only
            fields[f] = cf
    for t, d in dec["fields"].items():   # website fields a person typed where no source gave one
        if review.is_site_field(t) and t not in draft["fields"]:
            fields[t] = _curated_field(d, t, pictures)
    pitches = []
    for p in sorted(draft["pitches"], key=lambda p: p["number"]):
        pf = {f: cf for f, df in p["fields"].items() if (cf := field_for(f, p["number"], df)) is not None}
        pitches.append({"number": p["number"], "fields": pf})

    has_descent = [f for f, df in draft["fields"].items()
                   if review.is_descent(f) and df["candidates"] and not review.is_legacy(f, df)]
    legacy_typed = any(review.is_legacy(f, df) and f in dec["fields"] for f, df in draft["fields"].items())
    if not has_descent and not legacy_typed and not dec.get("descent_not_stated"):
        problems.append({"target": "descent", "problem": "descent not decided: a human must mark it not stated by any source"})

    map_features = []
    for feat in review.features(draft, dec):
        if feat["section"] == "descent" and feat["origin"] == "from_source" and feat["decision"] is None \
                and feat["geometry"]:
            problems.append({"target": feat["id"], "problem": "descent map feature needs a human keep/move/delete"})
        if feat["deleted"] or not feat["geometry"]:
            continue
        by = feat.get("placed_by") or (feat["decision"] or {}).get("actor") or actor
        map_features.append({"kind": feat["kind"], "label": feat["label"], "geometry": feat["geometry"],
                             "origin": feat["origin"], "record": feat["record"], "decided_by": by})
        if feat["record"]:
            natives.add(feat["record"])

    from research.stages import picturereview   # pictures a person attached in review come after the sources' links
    attached, private = sort_pictures(pictures + draft_pictures(draft) + picturereview.attached_refs(dec))
    rec = {"research_id": research_id, "legacy": False, "fields": fields, "pitches": pitches,
           "map_features": map_features, "pictures": attached, "private_evidence": private}
    from research.stages import placing   # the same-name and crag questions (2026-12-12)
    more, answers = placing.checks(research_id, crag, route, draft, rec, sorted(natives), dec, ctx)
    problems += more
    rec.update(answers)
    return rec, problems, sorted(natives), dec


@action("publish.route", stage="publish", summary="Publish a reviewed draft as a new numbered curated record version (check=true only lists what blocks it)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route"],
                "properties": {**review._ROUTE, "check": {"type": "boolean"},
                               "accept_ungated": {"type": "boolean",
                                                  "description": "human only: publish although artefacts behind the draft were made by an agent with no passing eval (gate=ungated)"}}})
def publish_route(actor, research_id, crag, route, check=False, accept_ungated=False):
    require_human(actor, "publishing a route")
    rec, problems, natives, dec = build(actor, research_id, crag, route)
    problems += verify.blockers(research_id, crag, route)   # the safety check: red rows a person has not cleared
    rec["safety_check"] = verify.summary(research_id, crag, route)
    k = review.keys(research_id, crag, route)
    ungated = list(dict.fromkeys(u for key in [k["draft"]] + natives for u in lineage.ungated(key)))
    if ungated and not accept_ungated:
        problems.append({"target": "gate", "problem": f"depends on {len(ungated)} ungated artefact(s) (agent not past its eval); "
                                                      "a human must pass accept_ungated=true", "records": ungated[:20]})
    if check:
        from research.stages import placing
        return {"research_id": research_id, "ready": not problems, "problems": problems, "ungated": ungated,
                "source_checks": source_checks(rec), "this_route": placing.summary(rec),
                "same_name": [p for p in problems if p["target"] == "same_name"],
                "same_name_answered": rec.get("same_name_answers", []),
                "out_of_date": _out_of_date(research_id, crag, route, dec)}   # marks only, never a blocker
    if problems:
        raise NotReady("cannot publish: " + "; ".join(f"{p['target']}: {p['problem']}" for p in problems))

    key = record_key(research_id, crag, route)
    prev = store.read_json(key)["version"] if store.exists(key) else None
    version = (prev or 0) + 1
    snap = k["decisions"].removesuffix(".json") + f"-v{dec['version']}.json"
    store.write_json(snap, dec)
    run = lineage.start_run(research_id, "publish", actor, {"crag": crag, "route": route,
                                                            "accept_ungated": bool(ungated) and accept_ungated})
    rec.update(key=key, version=version, previous_version=prev, derived_from=natives + [snap],
               published_by=actor, published_at=lineage.now())
    rec["lineage"] = lineage.envelope(research_id=research_id, run=run, stage="publish", actor=actor,
                                      derived_from=[k["draft"], snap] + natives,
                                      gate="ungated" if ungated else None)
    from research.stages import outofdate   # what it is built from, by content: compared on read
    rec["built_from"] = outofdate.built_from(research_id, crag, route, store.read_json(k["draft"]), dec)
    validate("curated-record", rec)
    crag_dir = posixpath.dirname(key)
    vkey = store.write_json(f"{crag_dir}/versions/{route}-{version}.json", rec, overwrite=False)
    store.write_json(key, rec)
    return {"research_id": research_id, "run": run, "key": key, "version_key": vkey, "version": version,
            "ungated_accepted": len(ungated),
            "pictures_attached": len(rec["pictures"]), "pictures_private": len(rec["private_evidence"])}


def _out_of_date(research_id: str, crag: str, route: str, dec: dict) -> dict:
    """For the publish screen: the review decisions whose basis changed, and whether the record
    published now is still current (outofdate.py). Marks only: nothing here blocks publishing."""
    from research.stages import outofdate
    ctx = outofdate.Context(research_id)
    k = review.keys(research_id, crag, route)
    marks = outofdate.review_marks(research_id, k["draft"], dec, ctx)
    key = record_key(research_id, crag, route)
    state = outofdate.record_state(key, ctx) if store.exists(key) else None
    return {"decisions": {t: m for t, m in marks["targets"].items() if m["state"] != "current"},
            "counts": marks["counts"], "upstream": marks["upstream"], "needs_a_look": marks["needs_a_look"],
            "record": state}


def source_checks(rec: dict) -> list[dict]:
    """The sign-off list: every value going into the record whose source the reading agents
    was never scored on, or only on its kind (research/sources.py). It blocks nothing."""
    out = []
    targets = [(f, cf) for f, cf in rec["fields"].items()]
    targets += [(review.target_key(f, p["number"]), cf) for p in rec["pitches"] for f, cf in p["fields"].items()]
    for t, cf in targets:
        for v in cf["values"]:
            chk = v["attribution"].get("source_check") or {}
            if chk.get("state") in (sources.NOT_MEASURED, sources.KIND_MEASURED):
                out.append({"target": t, "record": v["attribution"].get("record"), "state": chk["state"],
                            "domain": chk.get("domain"), "kind": chk.get("kind")})
    return out


# -- lineage.trace -------------------------------------------------------------------

def _capture_step(capture_key):
    m = capture_manifest(capture_key) or {}
    return {"level": "capture", "key": capture_key, "url": m.get("url"), "rights": m.get("rights"),
            "fetched_at": m.get("fetched_at")}


@action("lineage.trace", stage="publish", summary="Trace one curated field back to decisions, draft, native records and captures",
        params={"type": "object", "additionalProperties": False, "required": ["key", "field"],
                "properties": {"key": {"type": "string", "pattern": "^record/[a-z0-9-]+/[a-z0-9-]+/[a-z0-9-]+/[a-z0-9-]+(/versions/[a-z0-9-]+)?\\.json$"},
                               "field": {"type": "string", "minLength": 1},
                               "pitch": {"type": "integer", "minimum": 1}}})
def trace(actor, key, field, pitch=None):
    rec = store.read_json(key)
    if pitch is None:
        cf = rec["fields"].get(field)
    else:
        cf = next((p["fields"].get(field) for p in rec["pitches"] if p["number"] == pitch), None)
    if cf is None:
        raise LookupError(f"{key} has no field {review.target_key(field, pitch)!r}")
    t = review.target_key(field, pitch)
    steps = [{"level": "curated", "key": key, "version": rec["version"], "target": t,
              "values": [v["value"] for v in cf["values"]], "decision": cf["decision"],
              "decided_by": cf["decided_by"], "decided_at": cf["decided_at"],
              "published_by": rec["published_by"], "published_at": rec["published_at"]}]
    env = rec.get("lineage") or {}
    for k in env.get("derived_from", []):
        if ".decisions-v" in k and store.exists(k):
            d = store.read_json(k)
            steps.append({"level": "decision", "key": k, "decisions_version": d.get("version"),
                          "decision": d["fields"].get(t),
                          "suggestion_accepted_at_publish": t not in d["fields"]})
    draft_key = next((k for k in env.get("derived_from", []) if "/draft/" in k and ".decisions" not in k), None)
    if draft_key and store.exists(draft_key):
        draft = store.read_json(draft_key)
        try:
            df = review.draft_field(draft, field, pitch)
            steps.append({"level": "draft", "key": draft_key, "agree": df["agree"], "disputed": df["disputed"],
                          "candidates": [{"index": i, "record": c["record"], "value": c["value"]}
                                         for i, c in enumerate(df["candidates"])]})
        except LookupError:
            steps.append({"level": "draft", "key": draft_key, "note": "field not in draft"})
    seen = set()
    for v in cf["values"]:
        a = v["attribution"]
        if a["kind"] == "curator":
            steps.append({"level": "curator", "actor": a.get("actor"), "value": v["value"]})
            continue
        if a["record"] not in seen:
            seen.add(a["record"])
            native = store.read_json(a["record"]) if store.exists(a["record"]) else {}
            steps.append({"level": "native", "key": a["record"], "source": native.get("source"),
                          "source_url": native.get("source_url"), "original": v.get("original"),
                          "capture": native.get("capture")})
        for e in a.get("evidence", []):
            steps.append({**_capture_step(e["capture"]), "quote": e.get("quote"), "picture": e.get("picture")})
    return {"research_id": rec.get("research_id"), "key": key, "target": t, "trace": steps,
            "ancestors": lineage.walk(key)}

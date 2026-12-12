"""Stage 8, Review: one draft -> human decisions per field (spec "8. Review").

Actions: review.get, review.decide (human only), review.suggest (agents too).

Files, beside the draft research/<id>/draft/<crag>/<route>.json:
    <route>.decisions.json     human decisions; never touches the draft or native records
    <route>.suggestions.jsonl  suggested decisions (agents or humans); never count as decisions

Decisions file:
    {research_id, draft, version, fields: {target: decision}, features: {id: change},
     descent_not_stated: null | {actor, at}, history: [{at, actor, op, target}], lineage}
    target  "<field>" for a route field, "p<n>:<field>" for a pitch field
    decision {field, pitch, choice: accept|pick|type|several, values: [value], note, actor, at}
    value   {value, candidate, record, original, evidence, entered_by_curator}

Map features: every feature a source states is listed with id "src:<field>:<candidate>:<i>"
and origin from_source; a curator may keep, move or delete it (a moved one becomes
placed_by_curator). Added features get id "cur-<n>", origin placed_by_curator, with the actor.

The descent rule: fields whose name starts with descent/abseil/rope_length, and
abseil_anchor / descent_path features, are the descent section. Nothing there is ever
suggested by code; agents may only point at a source's quote; every decision there is
a human's and either cites a source's evidence (pick) or is entered by the curator (type).
"""
from __future__ import annotations

import re

from research import sources
from research.core import ids, lineage, store
from research.core.actions import ActionError, action, require_human

SECTIONS = ("approach", "parking", "descent")
DESCENT_HEADS = ("descent", "abseil", "rope_length")
DESCENT_KINDS = ("abseil_anchor", "descent_path")
SLUG = "^[a-z0-9][a-z0-9-]*$"
CHOICES = ("accept", "pick", "type", "several")
_UNSET = object()  # tells "value": null (typed as empty) from no value at all

_ROUTE = {"research_id": {"type": "string"},
          "crag": {"type": "string", "pattern": SLUG},
          "route": {"type": "string", "pattern": SLUG}}
_GEOMETRY = {"type": "object", "required": ["type", "coordinates"],
             "properties": {"type": {"enum": ["Point", "LineString"]}, "coordinates": {"type": "array"}}}
_KIND = {"enum": ["parking", "route_start", "belay_anchor", "abseil_anchor", "top_out",
                  "approach_path", "descent_path", "other"]}
_VALUE_ITEM = {"type": "object", "additionalProperties": False,
               "properties": {"candidate": {"type": "integer", "minimum": 0}, "value": {},
                              "cite": {"type": "integer", "minimum": 0}}}


# -- keys and loading ------------------------------------------------------------

def keys(research_id: str, crag: str, route: str) -> dict:
    base = f"{ids.research_prefix(research_id)}/draft/{crag}/{route}"
    return {"draft": f"{base}.json", "decisions": f"{base}.decisions.json",
            "suggestions": f"{base}.suggestions.jsonl"}


def load_draft(research_id, crag, route) -> dict:
    """The draft, with every candidate's `source_check` (research/sources.py): the one
    normalise stored, else computed now and marked stored=false (drafts written before the
    mark existed). In memory only: the draft file is never rewritten here."""
    k = keys(research_id, crag, route)["draft"]
    if not store.exists(k):
        raise LookupError(f"no draft {k}")
    draft = store.read_json(k)
    fill_source_checks(research_id, draft)
    return draft


_MARKERS: dict = {}
MARKER_SECONDS = 5      # one screen loads many drafts at once: they share one reading of the captures


def _marker(research_id: str):
    """The research's Marker, shared for a few seconds. Building one reads every capture
    manifest and the latest eval reports; the inbox and the review list load every draft
    of a research in one request, and each used to build its own."""
    import time
    k = (str(store.root()), research_id)
    hit = _MARKERS.get(k)
    if hit is None or time.monotonic() - hit[0] > MARKER_SECONDS:
        hit = _MARKERS[k] = (time.monotonic(), sources.Marker(research_id))
    return hit[1]


def fill_source_checks(research_id: str, draft: dict, marker=None) -> dict:
    for _f, _p, df in all_targets(draft):
        for c in df["candidates"]:
            if c.get("source_check") is None:
                marker = marker or _marker(research_id)
                c["source_check"] = {**marker.for_record(c["record"]), "stored": False}
    return draft


def load_decisions(research_id, crag, route) -> dict:
    k = keys(research_id, crag, route)
    if store.exists(k["decisions"]):
        return store.read_json(k["decisions"])
    return {"research_id": research_id, "draft": k["draft"], "version": 0, "fields": {},
            "features": {}, "descent_not_stated": None, "history": []}


def target_key(field: str, pitch: int | None = None) -> str:
    return field if pitch is None else f"p{pitch}:{field}"


def section_of(field: str, kind: str | None = None) -> str | None:
    if kind in DESCENT_KINDS:
        return "descent"
    head = re.split(r"[.\[]", field, maxsplit=1)[0]
    if head.startswith(DESCENT_HEADS) and head != "abseils_on_route":   # an abseil on the route is not the way down
        return "descent"
    return head if head in SECTIONS else None


def is_descent(field: str) -> bool:
    return section_of(field) == "descent"


def draft_field(draft: dict, field: str, pitch: int | None = None) -> dict:
    if pitch is None:
        fields = draft["fields"]
    else:
        p = next((p for p in draft["pitches"] if p["number"] == pitch), None)
        if p is None:
            raise LookupError(f"draft has no pitch {pitch}")
        fields = p["fields"]
    if field not in fields:
        raise LookupError(f"draft has no field {target_key(field, pitch)!r}")
    return fields[field]


def all_targets(draft: dict):
    """(field, pitch, draft_field) for every route field, then every pitch field."""
    for f, df in draft["fields"].items():
        yield f, None, df
    for p in draft["pitches"]:
        for f, df in p["fields"].items():
            yield f, p["number"], df


# -- reading source wording ----------------------------------------------------------

def evidence_of(original) -> list[dict]:
    """Evidence objects anywhere in a native field or section (quote/picture + capture)."""
    out = []

    def walk(o):
        if isinstance(o, dict):
            if "capture" in o and ("quote" in o or "picture" in o) and set(o) <= {"capture", "quote", "picture", "note", "path", "key"}:
                out.append(o)
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(original)
    return out


def wording_of(original) -> str | None:
    if isinstance(original, dict):
        if isinstance(original.get("as_written"), str):
            return original["as_written"]
        if isinstance(original.get("text"), dict):
            return original["text"].get("as_written")
    return None


def features_in(original) -> list[dict]:
    return list(original.get("map_features") or []) if isinstance(original, dict) else []


def candidate_view(i: int, c: dict) -> dict:
    ev = evidence_of(c["original"])
    return {"index": i, "record": c["record"], "value": c["value"], "english": c.get("english"), "english_note": c.get("english_note"),
            "original_wording": wording_of(c["original"]), "evidence": ev,
            **({"numbers": c["numbers"]} if c.get("numbers") else {}),   # a way down's own numbers travel with it
            **({"flag": c["flag"]} if c.get("flag") else {}),   # a stated yes or no travels with its words
            "captures": sorted({e["capture"] for e in ev}),
            "ladder": c.get("ladder"), "approx_uk_tech": c.get("approx_uk_tech"),
            "tag": c.get("tag"), "legacy": bool(c.get("legacy")), "legacy_note": c.get("legacy_note"),
            "derived": bool(c.get("derived")), "derived_note": c.get("derived_note"),
            "source_check": _check_view(c.get("source_check"))}


def _check_view(chk: dict | None) -> dict | None:
    """The mark as review shows it: label, title text for the not-measured chip, and whether
    it was stored with the draft (normalise) or computed at review time."""
    if not chk:
        return None
    out = {**chk, "stored": chk.get("stored", True)}
    if chk["state"] == sources.NOT_MEASURED:
        out["title"] = sources.NOT_MEASURED_TITLE
    return out


def is_legacy(field: str, df: dict | None = None) -> bool:
    """descent.method: a category from an earlier extraction. Never the source's words, so it
    can be neither accepted nor picked; a human decides the stated facts or types a value."""
    return field == "descent.method" or bool(df and any(c.get("legacy") for c in df["candidates"]))


def suggestion_of(field: str, df: dict) -> dict | None:
    """The draft's best-supported candidate; never for the descent section."""
    if is_descent(field) or df.get("best") is None or not df["candidates"]:
        return None
    i = df["best"]
    return {"candidate": i, "value": df["candidates"][i]["value"], "record": df["candidates"][i]["record"]}


# -- map features ------------------------------------------------------------------

def features(draft: dict, decisions: dict) -> list[dict]:
    """Source features with curator changes applied, then curator-added ones."""
    out = []
    changes = decisions.get("features", {})
    for f, df in draft["fields"].items():
        if section_of(f) is None:
            continue
        for ci, c in enumerate(df["candidates"]):
            for fi, mf in enumerate(features_in(c["original"])):
                fid = f"src:{f}:{ci}:{fi}"
                unknown = mf.get("order") == "not_known"    # which number is the latitude is not known: never drawn as stated
                feat = {"id": fid, "section": section_of(f, mf.get("kind")), "kind": mf["kind"],
                        "label": mf.get("label"), "geometry": None if unknown else mf.get("geometry"), "origin": "from_source",
                        "record": c["record"], "evidence": mf.get("evidence", []), "decision": None,
                        "deleted": False,
                        **({"order": mf["order"], "coordinates_as_written": mf.get("coordinates_as_written")} if mf.get("order") else {})}
                ch = changes.get(fid)
                if ch:
                    feat["decision"] = ch
                    feat["deleted"] = ch["op"] == "delete"
                    if ch.get("geometry"):
                        feat.update(geometry=ch["geometry"], origin="placed_by_curator", placed_by=ch["actor"])
                out.append(feat)
    for fid, ch in changes.items():
        if fid.startswith("cur-"):
            out.append({"id": fid, "section": ch["section"], "kind": ch["kind"], "label": ch.get("label"),
                        "geometry": ch["geometry"], "origin": "placed_by_curator", "record": None,
                        "evidence": [], "placed_by": ch["actor"], "decision": ch,
                        "deleted": ch["op"] == "delete"})
    return out


# -- review.get --------------------------------------------------------------------

def _field_view(field, pitch, df, decisions, suggestions):
    t = target_key(field, pitch)
    return {"target": t, "field": field, "pitch": pitch, "section": section_of(field),
            "descent": is_descent(field), "disputed": df["disputed"], "agree": df["agree"],
            "sources": len(df["candidates"]),
            "suggestion": suggestion_of(field, df),
            "candidates": [candidate_view(i, c) for i, c in enumerate(df["candidates"])],
            "decision": decisions["fields"].get(t),
            "suggested_decisions": [s for s in suggestions if s["target"] == t]}


def _split(views):
    return {"disputed": [v for v in views if v["disputed"]], "agreed": [v for v in views if not v["disputed"]]}


@action("review.get", stage="review", summary="The review view of one draft: disputed fields first, pitches, sections with map features, decisions",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route"],
                "properties": _ROUTE})
def get(actor, research_id, crag, route):
    draft = load_draft(research_id, crag, route)
    dec = load_decisions(research_id, crag, route)
    k = keys(research_id, crag, route)
    sugg = store.read_jsonl(k["suggestions"])
    # <section>.map_features carry the sources' map features: shown under sections, decided per feature
    route_views = [_field_view(f, None, df, dec, sugg) for f, df in draft["fields"].items()
                   if not f.endswith(".map_features")]
    feats = features(draft, dec)
    sections = {}
    for s in SECTIONS:
        sections[s] = {"fields": [v["target"] for v in route_views if v["section"] == s],
                       "map_features": [f for f in feats if f["section"] == s],
                       "human_only": s == "descent"}
    sections["descent"]["not_stated"] = dec.get("descent_not_stated")
    pitches = []
    for p in sorted(draft["pitches"], key=lambda p: p["number"]):
        views = [_field_view(f, p["number"], df, dec, sugg) for f, df in p["fields"].items()]
        pitches.append({"number": p["number"], **_split(views)})
    open_disputes = [t for f, n, df in all_targets(draft)
                     if df["disputed"] and (t := target_key(f, n)) not in dec["fields"]]
    ungated = lineage.ungated(k["draft"])
    from research.stages import webread   # the pictures sources link, with rights: shown, never decided
    pics = webread.linked_pictures(research_id, draft.get("pictures") or [])
    return {"research_id": research_id, "crag": crag, "route": route, "pictures": pics,
            "draft_key": k["draft"], "decisions_key": k["decisions"], "version": dec["version"],
            "ungated": ungated,
            "out_of_date": _marks(research_id, k["draft"], dec),   # what changed under the decisions (outofdate.py)
            "gate_warning": (f"{len(ungated)} artefact(s) behind this draft were made by an agent that has not "
                             "passed its eval (gate=ungated); publishing needs accept_ungated=true") if ungated else None,
            **_split(route_views), "pitches": pitches, "sections": sections,
            "other_map_features": [f for f in feats if f["section"] not in SECTIONS],
            "decisions": dec, "suggestions": sugg, "open_disputes": open_disputes,
            # website fields a person may fill by hand, each with the value they entered
            "site_fields": [{"field": f, "what": what, "decision": dec["fields"].get(f)} for f, what in SITE_FIELDS.items()]}


# -- website fields a person fills by hand (Michel 2026-12-12) ----------------------------
# A person may fill or correct any of these in review as their own value, marked as entered
# by them. No source is needed: the draft holds no field for them until a person types one.
SITE_FLAGS = ("tidal", "seepage", "polished", "loose", "grassLegdes", "traverse", "boat", "abseil")
FACES = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
APPROACH_LEVELS = ("easy", "moderate", "involved")
SITE_FIELDS = {"site.face": "the compass face, one of " + ", ".join(FACES),
               "site.approachDifficulty": "the approach difficulty: " + ", ".join(APPROACH_LEVELS),
               "site.tradGrade": "the British adjectival grade, as you write it",
               "site.techGrade": "the British technical grade, as you write it",
               "site.guideBooks": "a guidebook: {title, author, publisher, year, page}, as you know it",
               "site.references": "a reference: {site, url} of a page about the route",
               **{f"site.{k}": f"{k}: yes or no" for k in SITE_FLAGS}}


def is_site_field(field: str | None) -> bool:
    return field in SITE_FIELDS


def site_field(draft: dict, field: str, pitch, choice) -> dict:
    """The draft's field when a source gave one, else an empty field a person types into."""
    if pitch is not None:
        raise ActionError(f"{field} belongs to the route, not to a pitch")
    if field in draft["fields"]:
        return draft["fields"][field]
    if choice not in (None, "type", "several"):
        raise ActionError(f"{field}: no source states it here, so only your own value (choice=type) can be saved")
    return {"candidates": [], "best": None, "agree": 0, "disputed": False}


def check_site_value(field: str, choice, value, values) -> None:
    """A person's value for a website field must be one the website can show."""
    got = [value] if choice == "type" else [v.get("value") for v in values or [] if "value" in v]
    for v in got:
        if v is _UNSET or v is None:
            continue
        if field == "site.face" and v not in FACES:
            raise ActionError(f"{field}: pick one of {', '.join(FACES)}")
        if field == "site.approachDifficulty" and v not in APPROACH_LEVELS:
            raise ActionError(f"{field}: pick one of {', '.join(APPROACH_LEVELS)}")
        if field.removeprefix("site.") in SITE_FLAGS and v not in ("yes", "no"):
            raise ActionError(f"{field}: say yes or no")
        if field in ("site.tradGrade", "site.techGrade") and not (isinstance(v, str) and v.strip()):
            raise ActionError(f"{field}: type the grade as words")
        if field == "site.guideBooks" and not (isinstance(v, dict) and str(v.get("title") or "").strip()):
            raise ActionError(f"{field}: a guidebook needs at least its title")
        if field == "site.references" and not (isinstance(v, dict) and str(v.get("site") or v.get("url") or "").strip()):
            raise ActionError(f"{field}: a reference needs its site or its address")


# -- building a decision -------------------------------------------------------------

def _from_candidate(df, i, field):
    if not 0 <= i < len(df["candidates"]):
        raise ActionError(f"{field}: no candidate {i} (has {len(df['candidates'])})")
    c = df["candidates"][i]
    if c.get("legacy"):
        raise ActionError(f"{field}: candidate {i} is a {c.get('legacy_note') or 'legacy category'}; "
                          "it cannot be picked or cited: decide the stated methods and stations, or type a value")
    ev = evidence_of(c["original"])
    if is_descent(field) and not ev:
        raise ActionError(f"{field}: candidate {i} has no source evidence; descent values must cite a source")
    out = {"value": c["value"], "candidate": i, "record": c["record"],
           "original": wording_of(c["original"]), "evidence": ev, "entered_by_curator": False,
           **({"numbers": c["numbers"]} if c.get("numbers") else {}),
           **({"flag": c["flag"]} if c.get("flag") else {})}
    if c.get("source_check"):   # what was known about the source when the value was decided
        out["source_check"] = c["source_check"]
    if isinstance(c.get("original"), dict) and c["original"].get("approximate"):
        out["approximate"] = True   # the page says "circa": kept with the value through to the record
    return out


def _typed(value, df=None, cite=None, field=""):
    """A curator-entered value; `cite` names the candidate it was rewritten from (its evidence is kept)."""
    out = {"value": value, "candidate": None, "record": None, "original": None, "evidence": [],
           "entered_by_curator": True}
    if cite is not None:
        src = _from_candidate(df, cite, field)
        out.update(cites=cite, cited_record=src["record"], evidence=src["evidence"])
    return out


def build_values(field, df, choice, candidate=None, value=_UNSET, values=None, cite=None) -> list[dict]:
    if choice == "accept":
        s = suggestion_of(field, df)
        if s is None:
            raise ActionError(f"{field}: there is no suggestion to accept"
                              + (" (the descent section is never suggested)" if is_descent(field) else ""))
        return [_from_candidate(df, s["candidate"], field)]
    if choice == "pick":
        if candidate is None:
            raise ActionError("pick needs candidate")
        return [_from_candidate(df, candidate, field)]
    if choice == "type":
        if value is _UNSET:
            raise ActionError("type needs value")
        return [_typed(value, df, cite, field)]
    if choice == "several":
        if not values or len(values) < 2:
            raise ActionError("several needs at least two values")
        out = []
        for v in values:
            if "candidate" in v:
                out.append(_from_candidate(df, v["candidate"], field))
            elif "value" in v:
                out.append(_typed(v["value"], df, v.get("cite"), field))
            else:
                raise ActionError("each of several values needs candidate or value")
        return out
    raise ActionError(f"unknown choice {choice!r}")


def _save(actor, research_id, crag, route, dec, op, target, seen_version):
    k = keys(research_id, crag, route)
    current = load_decisions(research_id, crag, route)["version"]
    warning = None
    if seen_version is not None and seen_version != current:
        last = (dec["history"] or [{}])[-1]
        warning = (f"the decisions changed since you opened them (you saw version {seen_version}, now {current}"
                   + (f", last saved by {last['actor']['name']} at {last['at']}" if last else "") + "); saved anyway")
    dec["version"] = current + 1
    dec["history"].append({"at": lineage.now(), "actor": actor, "op": op, "target": target})
    if "lineage" not in dec:
        run = lineage.start_run(research_id, "review", actor, {"crag": crag, "route": route})
        dec["lineage"] = lineage.envelope(research_id=research_id, run=run, stage="review", actor=actor,
                                          derived_from=[k["draft"]])
    store.write_json(k["decisions"], dec)
    return {"research_id": research_id, "key": k["decisions"], "version": dec["version"], "warning": warning}


@action("review.decide", stage="review", summary="Human decision on one field, pitch field or map feature; stored beside the draft",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route", "op"],
                "properties": {**_ROUTE,
                               "op": {"enum": ["field", "clear", "add_feature", "move_feature", "keep_feature",
                                               "delete_feature", "descent_not_stated", "reconfirm"]},
                               "field": {"type": "string", "minLength": 1},
                               "pitch": {"type": "integer", "minimum": 1},
                               "choice": {"enum": list(CHOICES)},
                               "candidate": {"type": "integer", "minimum": 0},
                               "value": {},
                               "cite": {"type": "integer", "minimum": 0,
                                        "description": "with choice=type: the candidate whose evidence the typed value rewrites"},
                               "values": {"type": "array", "items": _VALUE_ITEM},
                               "feature_id": {"type": "string"},
                               "section": {"enum": list(SECTIONS) + ["other"]},
                               "kind": _KIND, "label": {"type": "string"}, "geometry": _GEOMETRY,
                               "note": {"type": "string"},
                               "seen_version": {"type": "integer", "minimum": 0}}})
def decide(actor, research_id, crag, route, op, field=None, pitch=None, choice=None, candidate=None,
           value=_UNSET, cite=None, values=None, feature_id=None, section=None, kind=None, label=None, geometry=None,
           note=None, seen_version=None):
    require_human(actor, "recording a review decision")
    draft = load_draft(research_id, crag, route)
    dec = load_decisions(research_id, crag, route)
    at = lineage.now()
    if op == "reconfirm" or (op == "clear" and (field in MARK_ONLY or (field is None and feature_id))):
        return _look_again(actor, research_id, crag, route, op, draft, dec, field, pitch, feature_id, at, seen_version)

    if op in ("field", "clear"):
        if not field:
            raise ActionError(f"{op} needs field")
        df = site_field(draft, field, pitch, choice) if is_site_field(field) else draft_field(draft, field, pitch)
        t = target_key(field, pitch)
        if is_site_field(field) and op == "field":
            check_site_value(field, choice, value, values)
        if is_descent(field):
            require_human(actor, "deciding anything in the descent section")
        if op == "clear":
            dec["fields"].pop(t, None)
        else:
            if not choice:
                raise ActionError("field decision needs choice")
            vals = build_values(field, df, choice, candidate, value, values, cite)
            dec["fields"][t] = {"field": field, "pitch": pitch, "choice": choice, "values": vals,
                                "note": note, "actor": actor, "at": at}
            dec["fields"][t]["basis"] = _basis(df)   # the candidates it was decided on (outofdate.py)
            if is_descent(field):
                dec["descent_not_stated"] = None
        return _save(actor, research_id, crag, route, dec, op, t, seen_version)

    if op == "descent_not_stated":
        require_human(actor, "marking the descent as not stated")
        stated = [f for f, df in draft["fields"].items()
                  if is_descent(f) and df["candidates"] and not is_legacy(f, df)]
        if stated:
            raise ActionError(f"sources do state the descent ({', '.join(stated)}); decide those fields instead")
        dec["descent_not_stated"] = {"actor": actor, "at": at, "note": note}
        return _save(actor, research_id, crag, route, dec, op, "descent", seen_version)

    # map features
    if op == "add_feature":
        if not (section and kind and geometry):
            raise ActionError("add_feature needs section, kind and geometry")
        n = 1 + sum(1 for f in dec["features"] if f.startswith("cur-"))
        fid = f"cur-{n}"
        sec = "descent" if kind in DESCENT_KINDS else section
        dec["features"][fid] = {"op": "add", "section": sec, "kind": kind, "label": label,
                                "geometry": geometry, "origin": "placed_by_curator", "actor": actor,
                                "at": at, "note": note}
        res = _save(actor, research_id, crag, route, dec, op, fid, seen_version)
        return {**res, "feature_id": fid}
    feats = {f["id"]: f for f in features(draft, dec)}
    if feature_id not in feats:
        raise LookupError(f"no map feature {feature_id!r}")
    if feats[feature_id]["section"] == "descent":
        require_human(actor, "changing a descent map feature")
    prev = dec["features"].get(feature_id, {})
    if op == "move_feature":
        if not geometry:
            raise ActionError("move_feature needs geometry")
        dec["features"][feature_id] = {**prev, "op": "move" if not feature_id.startswith("cur-") else "add",
                                       "geometry": geometry, "origin": "placed_by_curator",
                                       "actor": actor, "at": at, "note": note}
    elif op == "keep_feature":
        if feature_id.startswith("cur-"):
            raise ActionError("keep_feature is for source features")
        dec["features"][feature_id] = {"op": "keep", "actor": actor, "at": at, "note": note}
    elif op == "delete_feature":
        dec["features"][feature_id] = {**prev, "op": "delete", "actor": actor, "at": at, "note": note}
    if feature_id.startswith("src:") and feature_id in dec["features"]:   # the source feature it was decided on
        dec["features"][feature_id]["basis"] = _feature_basis(draft, feature_id)
    return _save(actor, research_id, crag, route, dec, op, feature_id, seen_version)


@action("review.suggest", stage="review", summary="Store a suggested decision with reasons (never counts as a decision; descent: point at a source quote only)",
        params={"type": "object", "additionalProperties": False,
                "required": ["research_id", "crag", "route", "field", "reasons"],
                "properties": {**_ROUTE,
                               "field": {"type": "string", "minLength": 1},
                               "pitch": {"type": "integer", "minimum": 1},
                               "choice": {"enum": list(CHOICES)},
                               "candidate": {"type": "integer", "minimum": 0},
                               "value": {},
                               "values": {"type": "array", "items": _VALUE_ITEM},
                               "quote": {"type": "string", "minLength": 1},
                               "reasons": {"type": "string", "minLength": 1}}})
def suggest(actor, research_id, crag, route, field, reasons, pitch=None, choice=None, candidate=None,
            value=_UNSET, values=None, quote=None):
    draft = load_draft(research_id, crag, route)
    df = draft_field(draft, field, pitch)
    t = target_key(field, pitch)
    entry = {"target": t, "field": field, "pitch": pitch, "by": actor, "at": lineage.now(), "reasons": reasons}
    if is_descent(field):
        # agents never suggest a descent value: only point at a source's own quote
        if choice or values or value is not _UNSET:
            require_human(actor, "suggesting a value in the descent section")
            raise ActionError("descent: nobody suggests values; point at a source quote (candidate + quote) or decide")
        if candidate is None or quote is None:
            raise ActionError("descent suggestion needs candidate and the source quote it points at")
        if not 0 <= candidate < len(df["candidates"]):
            raise ActionError(f"no candidate {candidate}")
        ev = evidence_of(df["candidates"][candidate]["original"])
        hit = [e for e in ev if e.get("quote") and quote in e["quote"]]
        if not hit:
            raise ActionError("that quote is not in the candidate's evidence")
        entry.update(kind="points_at_quote", candidate=candidate,
                     record=df["candidates"][candidate]["record"], evidence=hit)
    else:
        if not choice:
            raise ActionError("suggestion needs choice")
        entry.update(kind="decision", choice=choice,
                     values=build_values(field, df, choice, candidate, value, values))
    k = keys(research_id, crag, route)["suggestions"]
    store.append_jsonl(k, entry)
    return {"research_id": research_id, "key": k, "suggestion": entry}


# -- looking again when what a decision rests on changed (outofdate.py, Michel 2026-12-12) ----
MARK_ONLY = ("crag_placement", "descent_not_stated")   # besides fields, what op=clear may drop


def _basis(df: dict) -> dict:
    from research.stages import outofdate
    return outofdate.basis_of(df)


def _feature_basis(draft: dict, fid: str) -> str | None:
    from research.stages import outofdate
    return outofdate.index(draft)["features"].get(fid)


def _marks(research_id: str, draft_key: str, dec: dict) -> dict:
    from research.stages import outofdate
    return outofdate.review_marks(research_id, draft_key, dec)


def _same_source(df: dict, record: str | None) -> int | None:
    """The candidate of the same source (by identity: record keys change with each extraction)."""
    from research.stages import outofdate
    want = outofdate.ident(record)
    return next((i for i, c in enumerate(df["candidates"]) if want and outofdate.ident(c["record"]) == want), None)


def _look_again(actor, research_id, crag, route, op, draft, dec, field, pitch, feature_id, at, seen_version):
    """op=reconfirm: a person looked at what changed and keeps the decision. It is taken again
    from the draft as it is now (the same sources' values today) and gets a new basis. Nothing
    is chosen for them: a source that no longer states the value must be replaced by hand.
    op=clear also drops a map feature decision, a crag placement or a descent "not stated"."""
    if feature_id and not field:
        if feature_id not in dec["features"]:
            raise ActionError(f"no decision on map feature {feature_id!r}")
        if op == "clear":
            dec["features"].pop(feature_id)
        else:
            if not feature_id.startswith("src:"):
                raise ActionError("a feature a person placed has no source behind it: nothing to confirm again")
            b = _feature_basis(draft, feature_id)
            if b is None:
                raise ActionError("the source no longer states this map feature: clear the decision instead")
            dec["features"][feature_id] = {**dec["features"][feature_id], "basis": b, "actor": actor, "at": at}
        return _save(actor, research_id, crag, route, dec, op, feature_id, seen_version)
    if not field:
        raise ActionError(f"{op} needs field or feature_id")
    if field in MARK_ONLY:
        if op == "reconfirm":
            raise ActionError(f"{field}: clear it or decide it again")
        if field == "crag_placement":
            dec.pop("crag_placement", None)
        else:
            dec["descent_not_stated"] = None
        return _save(actor, research_id, crag, route, dec, op, field, seen_version)
    if field.startswith("same_name:"):
        k = field.split(":", 1)[1]
        a = (dec.get("same_name") or {}).get(k)
        if not a:
            raise ActionError(f"no same-name answer for {k}")
        if not store.exists(k):
            raise ActionError("the published route it was compared with is gone: nothing to confirm")
        dec["same_name"][k] = {**a, "basis": {"version": store.read_json(k).get("version")}, "actor": actor, "at": at}
        return _save(actor, research_id, crag, route, dec, op, field, seen_version)
    t = target_key(field, pitch)
    d = dec["fields"].get(t)
    if d is None:
        raise ActionError(f"nothing is decided on {t}")
    try:
        df = draft_field(draft, field, pitch)
    except LookupError:
        if all(v.get("entered_by_curator") and v.get("cited_record") is None for v in d["values"]):
            df = {"candidates": []}      # a value a person typed where no source states the field
        else:
            raise ActionError(f"{t} is no longer in the draft: clear the decision") from None
    vals = []
    for v in d["values"]:
        if v.get("entered_by_curator"):
            if v.get("cited_record"):
                i = _same_source(df, v["cited_record"])
                if i is None:
                    raise ActionError(f"{t}: the source you rewrote from no longer states it: enter your value again")
                vals.append(_typed(v["value"], df, i, field))
            else:
                vals.append(v)
            continue
        i = _same_source(df, v.get("record"))
        if i is None:
            src = (re.search(r"/extract/([^/]+)/", v.get("record") or "") or [None, "the source"])[1]
            raise ActionError(f"{t}: {src} no longer states it: pick another value or clear the decision")
        vals.append(_from_candidate(df, i, field))
    dec["fields"][t] = {**d, "values": vals, "basis": _basis(df), "actor": actor, "at": at}
    return _save(actor, research_id, crag, route, dec, op, t, seen_version)

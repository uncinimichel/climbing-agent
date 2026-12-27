"""Stage 9, Verify: the safety check of one reviewed route, before it can be published.

A wrong abseil, rope or pitch length can kill a climber. This stage looks only at the
SAFETY FACTS of a route that reached the end of Review (the descent section: ways down,
abseils, anchors, rope length; how the route is protected: belays, fixed gear; and every
pitch length) and shows, fact by fact, how far
each one has been checked. It changes no record and decides nothing.

For every safety fact of every source behind the draft:
  1. code: the quote is in the stored page (a window of text is found around it);
  2. the verifier (the audit agent, asked one narrow question with only the page text and
     the claim): does the page say this, for this route and this field?
  3. code: the same fact across the sources: agree, disagree, one source only;
  4. code: alarms, never corrections (an abseil longer than half the stated rope, pitch
     lengths that do not add up to the route length, an abseil count that differs from
     the abseils listed).

Statuses. Red (blocks publishing until a PERSON clears it with a reason): quote_missing,
verifier_differs, verifier_failed, sources_disagree, alarm. Amber (publishable, shown on
the published route): one_source, compare_words. Green: ready. A report from the rock
("abseil 3 was 60 m, climbed 12 May") is recorded by a person and outranks every source.

Actions: verify.run (agents and humans), verify.get, verify.decide and verify.report
(human only). Files, inside research/<id>/verify/<crag>/:
    <route>.json             the latest check (lineage: the draft and the records behind it)
    <route>.decisions.json   what a person cleared, and the reports from the rock
A clearing holds only while the row it cleared is unchanged.
"""
from __future__ import annotations

import hashlib
import json
import re

from research.core import agents, gate, ids, lineage, store
from research.core.actions import ActionError, action, require_human
from research.core.schemas import SchemaError
from research.stages import audit, extract, review

CALL = None
STAGE = "verify"
# facts whose value must be the source's own words, word for word in the quote
OWN_WORDS = re.compile(r"^(descent\.(methods|stations|down_route)\[\d+\]|descent\.methods\[\d+\]\.down_route|ropes\[\d+\]|retreat\[\d+\]|abseils_on_route\[\d+\]|protection\.(style|fixed_gear|belays|own_gear)\[\d+\]"
                       r"|conditions\.(tide|hazards|warnings)\[\d+\])$")
# statements of the conditions section that are safety facts (added 2026-12-05): a tide
# window and a named danger decide whether a party gets off the route
CONDITION_SAFETY = re.compile(r"^conditions\.(tide|hazards|warnings)\.\d+$")
RED = ("quote_missing", "verifier_differs", "verifier_failed", "sources_disagree", "alarm", "rock_differs")
AMBER = ("one_source", "compare_words")
PITCH_SAFETY = ("length",)          # pitch fields that are safety facts
ROPE_FACTOR = 2                     # an abseil longer than rope / ROPE_FACTOR raises the alarm
SUM_TOLERANCE = 0.15                # pitch lengths vs route length: share that raises the alarm
SUM_TOLERANCE_M = 15                # ... and the least difference in metres
MIN_REASON = 8                      # characters a person must write to clear a red row
LABELS = {"quote_missing": "quote not found in the stored page", "verifier_differs": "the verifier reads the page differently",
          "verifier_failed": "the verifier could not be asked", "sources_disagree": "sources disagree",
          "alarm": "alarm", "rock_differs": "the report from the rock differs from the sources",
          "one_source": "one source only", "compare_words": "several sources, each in its own words",
          "ready": "ready", "cleared": "cleared by a person", "checked_on_rock": "checked on the rock"}
_METRES = {"m", "mt", "mts", "metre", "metres", "meter", "meters", "metros", "metri", "mètres", "metro"}
_FEET = {"ft", "feet", "foot", "'"}


def is_safety(field: str, pitch: int | None = None) -> bool:
    """The safety list (spec, decided 2026-12-04): the descent section, the protection
    section (belays, anchors on the way up, fixed gear) and pitch lengths; since 2026-12-05
    also what a source says about the tide and the dangers it names."""
    if pitch is not None:
        return field in PITCH_SAFETY
    return (review.is_descent(field) or field.startswith("protection") or bool(CONDITION_SAFETY.match(field))
            or bool(re.fullmatch(r"(ropes|retreat|abseils_on_route)\.\d+", field)))


def keys(research_id: str, crag: str, route: str) -> dict:
    base = f"{ids.research_prefix(research_id)}/verify/{crag}/{route}"
    return {"check": base + ".json", "decisions": base + ".decisions.json"}


def number_of(value) -> float | None:
    """A stated safety number in its own unit, in metres when it is a length; None for words."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict) and isinstance(value.get("value"), (int, float)) and "unit" in value:
        unit = str(value["unit"]).strip().lower()
        if unit in _METRES:
            return float(value["value"])
        if unit in _FEET:
            return round(value["value"] * 0.3048, 1)
    return None


def shown(value) -> str:
    return audit._show(value)


def leaves(original) -> list[tuple[str, dict]]:
    """(sub-path, quoted fact) for every quoted leaf of a draft candidate's original value:
    one for a plain field, several for a whole section (abseil_count, abseils[2].length ...)."""
    if not isinstance(original, dict):
        return []
    if "value" in original and isinstance(original.get("evidence"), list):
        # the statement itself, then the numbers it carries (a way down's count, rope, abseils, time)
        return [(p.lstrip("."), f) for p, f in audit.fields_of(original)]
    return [(p, f) for p, f in audit.fields_of(original) if "map_features" not in p]


def row_id(target: str, sub: str) -> str:
    return target + (f"/{sub}" if sub else "")


def path_for_meaning(field: str, pitch: int | None, sub: str) -> str:
    """The native-record path the audit agent's field meanings are written for."""
    if pitch is not None:
        return f"pitches[{pitch}].{field}"
    m = re.fullmatch(r"descent\.abseil\.(\d+)\.(length|anchor)", field)
    if m:
        return f"descent.abseils[{m.group(1)}].{m.group(2)}"
    m = re.fullmatch(r"descent\.(methods|stations|down_route|abseil_lengths)\.(\d+)", field)
    if m:
        return f"descent.{m.group(1)}[{int(m.group(2)) - 1}]" + (f".{sub}" if sub else "")
    m = re.fullmatch(r"(approach|parking)\.ways\.(\d+)", field)
    if m:
        return f"{m.group(1)}.ways[{int(m.group(2)) - 1}]" + (f".{sub}" if sub else "")
    m = re.fullmatch(r"(ropes|retreat|abseils_on_route)\.(\d+)", field)
    if m:
        return f"{m.group(1)}[{int(m.group(2)) - 1}]" + (f".{sub}" if sub else "")
    m = re.fullmatch(r"protection\.(style|fixed_gear|belays|own_gear)\.(\d+)", field)
    if m:
        return f"protection.{m.group(1)}[{int(m.group(2)) - 1}]"
    m = re.fullmatch(r"conditions\.(tide|hazards|warnings)\.(\d+)", field)
    if m:
        return f"conditions.{m.group(1)}[{int(m.group(2)) - 1}]"
    m = re.fullmatch(r"descent\.step\.(\d+)", field)
    if m:
        return f"descent.steps[{m.group(1)}].text"
    base = "descent" if field == "descent" else field
    return f"{base}.{sub}" if sub else base


def facts(research_id: str, draft: dict) -> list[dict]:
    """Every safety fact behind the draft: one entry per (target, sub-path, source record)."""
    texts = audit._texts(research_id)
    out = []
    for field, pitch, df in review.all_targets(draft):
        if not is_safety(field, pitch) or review.is_legacy(field, df):
            continue
        target = review.target_key(field, pitch)
        for c in df["candidates"]:
            for sub, f in leaves(c.get("original")):
                ev = next(e for e in f["evidence"] if e.get("quote"))
                text = (texts.get(ev.get("capture")) or (None, None))[0]
                win = audit.path_window(ev) if ev.get("path") else (audit.window(text, ev["quote"], near=draft.get("route")) if text else None)
                path = path_for_meaning(field, pitch, sub)
                claim, skip = audit.meaning(path, f)
                out.append({"row": row_id(target, sub), "target": target, "field": field, "pitch": pitch, "sub": sub,
                            "path": path, "record": c["record"], "value": f["value"], "shown": ("about " if f.get("approximate") else "") + shown(f["value"]),
                            "number": number_of(f["value"]), "quote": ev["quote"], "capture": ev.get("capture"),
                            "window": win, "meaning": claim if not skip else None})
    return out


def agreement(values: list[dict]) -> str:
    """How the sources of one fact relate: one, agree, disagree, or words to compare by eye.
    Numbers must be exactly equal: a safety number has no tolerance."""
    records = {v["record"] for v in values}
    if len(records) <= 1:
        return "one"
    nums = [v["number"] for v in values]
    if all(n is not None for n in nums):
        return "agree" if len(set(nums)) == 1 else "disagree"
    words = {" ".join(str(v["shown"]).lower().split()) for v in values}
    return "agree" if len(words) == 1 else "words"


def alarms(rows: list[dict], draft: dict) -> list[dict]:
    """Mechanical cross-checks. They only raise a flag; a person decides."""
    out = []

    def nums(rx):
        return [(r, v) for r in rows if re.search(rx, r["id"]) for v in r["values"] if v["number"] is not None]
    ropes = nums(r"rope_length$")
    for r, a in nums(r"(abseils?[\[.]\d+\]?\.length|abseil_lengths\.\d+)$"):
        for _, rope in ropes:
            if a["number"] * ROPE_FACTOR > rope["number"]:
                out.append(f"{r['label']} ({a['number']:g} m) is longer than half the stated rope ({rope['number']:g} m): "
                           "check whether the rope is used single or doubled")

    def place(r):       # one way down, one passage about abseils on the route, or the descent itself
        return r["target"] if re.match(r"(descent\.methods|abseils_on_route)\.\d+$", r.get("target") or "") else "descent"
    listed: dict[str, set] = {}      # counted place by place: the abseils in are not the abseils down
    for r in rows:
        m = re.search(r"abseils?[\[.](\d+)", r["id"])
        if m:
            listed.setdefault(place(r), set()).add(int(m.group(1)))
    for r, c in nums(r"abseil_count$"):
        n = len(listed.get(place(r)) or ())
        if n and n != int(c["number"]):
            out.append(f"the abseil count ({c['number']:g}) differs from the abseils listed ({n})")
    pitch = {}
    for r in rows:
        if r["pitch"] is not None and r["field"] == "length":
            got = {v["number"] for v in r["values"] if v["number"] is not None}
            pitch[r["pitch"]] = got.pop() if len(got) == 1 else None
    numbers = [p["number"] for p in draft.get("pitches") or []]
    complete = sorted(numbers) == list(range(1, len(numbers) + 1))     # only a whole pitch list adds up to a route
    if numbers and complete and all(pitch.get(n) is not None for n in numbers):
        total = sum(pitch[n] for n in numbers)
        for c in (draft.get("fields") or {}).get("length", {}).get("candidates", []):
            length = number_of(c.get("value")) if not isinstance(c.get("value"), (int, float)) else float(c["value"])
            if length and abs(total - length) > max(SUM_TOLERANCE_M, SUM_TOLERANCE * length):
                out.append(f"the pitch lengths add up to {total:g} m but a source gives the route as {length:g} m")
    crux = sorted(p["number"] for p in draft.get("pitches") or []
                  if any(c.get("value") == "crux" for c in ((p.get("fields") or {}).get("crux") or {}).get("candidates", [])))
    if len(crux) > 1:      # a route has one crux (Michel, 2026-12-07): code never picks
        out.append(f"the sources call more than one pitch the crux (pitches {', '.join(map(str, crux))}): "
                   "a route has one crux. Read the quotes and settle which pitch it is")
    for fid, f in sorted((draft.get("fields") or {}).items()):
        if re.fullmatch(r"conditions\.warnings\.\d+", fid):     # never judged by code or an agent (Michel, 2026-12-07)
            for c in f.get("candidates", []):
                said = " ".join(str((c.get("original") or {}).get("value") or c.get("value") or "").split())
                out.append(f"a source warns about this route, or advises against something on it: \"{said[:300]}\". Read it "
                           "in its page and decide whether the route should be published, and with what warning")
    for c in (draft.get("fields") or {}).get("status", {}).get("candidates", []):
        if c.get("value") == "project":      # nobody has climbed it: no grade can be trusted (Michel, 2026-12-07)
            word = (c.get("original") or {}).get("as_written") or "project"
            out.append(f"a source calls this route a project (\"{word}\"): nobody has climbed it yet, so any grade "
                       "printed for it is a guess. Decide whether it should be published at all")
    return [{"id": "alarm:" + hashlib.sha256(t.encode()).hexdigest()[:10], "text": t} for t in dict.fromkeys(out)]


def label_of(field: str, pitch: int | None, sub: str) -> str:
    if pitch is not None:
        return f"Pitch {pitch} {field}"
    words = re.sub(r"[._\[\]]+", " ", f"{field} {sub}").strip()
    words = re.sub(r"\bdescent descent\b", "descent", words)
    return words[:1].upper() + words[1:]


def fingerprint(row: dict) -> str:
    """What a clearing is tied to: the fact's sources, values, verdicts and status."""
    core = [row["id"], row["status"], [(v["record"], v["shown"], v.get("verdict")) for v in row.get("values", [])],
            row.get("text")]
    return hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def stamp(research_id: str, draft: dict) -> str:
    """Changes whenever a safety fact behind the draft changes (the check is then out of date)."""
    core = sorted((f["row"], f["record"], f["shown"], f["quote"]) for f in facts(research_id, draft))
    return hashlib.sha256(json.dumps(core, ensure_ascii=False).encode()).hexdigest()[:16]


def check(research_id: str, draft: dict, *, model: str | None = None, call=None) -> dict:
    """Build the safety sheet: one row per fact, each source judged by the verifier."""
    by: dict[str, dict] = {}
    calls = 0
    for f in facts(research_id, draft):
        row = by.setdefault(f["row"], {"id": f["row"], "target": f["target"], "field": f["field"], "pitch": f["pitch"],
                                       "sub": f["sub"], "label": label_of(f["field"], f["pitch"], f["sub"]), "values": []})
        v = {k: f[k] for k in ("record", "shown", "number", "quote", "capture")}
        v["source"] = (store.read_json(f["record"]).get("source") if store.exists(f["record"]) else None)
        clash = audit.ordinal_clash(f["path"], f["quote"])
        if f["window"] is None:
            v.update(verdict="quote_missing", reason="the quote is not in the stored page")
        elif clash:      # caught by code: no model is asked, and none can talk it away
            v.update(verdict="wrong_field", reason=clash + " (checked by code)")
        elif OWN_WORDS.match(f["path"]) and isinstance(f["value"], str) and not extract.words_in(f["value"], f["quote"]):
            # a way down, a station, a belay: the value must be the source's own words. A
            # translation or a summary of the quote is not ("walk down the east ridge" for
            # "si scende a piedi per la cresta est"), however faithful it reads to a model.
            v.update(verdict="not_supported", reason="the value is not the source's own words in its quote: a translation or "
                                                     "summary is not a stated fact (checked by code)")
        elif f["meaning"] is None:
            v.update(verdict="error", reason=f"no stated meaning for {f['path']}: it cannot be verified")
        else:
            inp = {"route": {"name": draft.get("route"), "crag": draft.get("crag")}, "field": audit.plain_field(f["path"]),
                   "meaning": f["meaning"], "value": f["shown"], "quote": f["quote"], "window": f["window"],
                   "descent": True}
            try:
                got = agents.run_agent("audit", inp, call=call or CALL, model=model)
                v.update(verdict=got["verdict"], reason=got["reason"])
            except agents.UsageLimitError:
                raise
            except (agents.AgentError, SchemaError) as e:
                v.update(verdict="error", reason=str(e)[:300])
            calls += 1
        row["values"].append(v)
    rows = list(by.values())
    for r in rows:
        r["agreement"] = agreement(r["values"])
        verdicts = [v["verdict"] for v in r["values"]]
        if "quote_missing" in verdicts:
            r["status"] = "quote_missing"
        elif "error" in verdicts:
            r["status"] = "verifier_failed"
        elif any(x != "supported" for x in verdicts):
            r["status"] = "verifier_differs"
        elif r["agreement"] == "disagree":
            r["status"] = "sources_disagree"
        else:
            r["status"] = {"one": "one_source", "words": "compare_words"}.get(r["agreement"], "ready")
        r["fingerprint"] = fingerprint(r)
    al = [{"id": a["id"], "target": None, "field": None, "pitch": None, "sub": "", "label": "Alarm", "values": [],
           "text": a["text"], "agreement": None, "status": "alarm"} for a in alarms(rows, draft)]
    for a in al:
        a["fingerprint"] = fingerprint(a)
    return {"rows": rows + al, "agent_calls": calls}


def load_decisions(research_id, crag, route) -> dict:
    k = keys(research_id, crag, route)["decisions"]
    return store.read_json(k) if store.exists(k) else {"cleared": {}, "rock_reports": [], "history": []}


def effective(doc: dict, dec: dict) -> list[dict]:
    """Rows with what a person added: a clearing (while the row is unchanged) and reports
    from the rock. `open` = still blocks publishing."""
    out = []
    reports = {}
    for rep in dec.get("rock_reports", []):
        reports.setdefault(rep["row"], []).append(rep)
    for r in doc["rows"]:
        r = dict(r)
        c = dec.get("cleared", {}).get(r["id"])
        r["cleared"] = c if c and c.get("fingerprint") == r["fingerprint"] else None
        r["rock_reports"] = reports.get(r["id"], [])
        status = r["status"]
        if r["rock_reports"]:
            last = r["rock_reports"][-1]
            nums = {v["number"] for v in r["values"] if v["number"] is not None}
            differs = last.get("number") is not None and bool(nums) and nums != {last["number"]}
            status = "rock_differs" if differs else "checked_on_rock"
        r["shown_status"] = "cleared" if (status in RED and r["cleared"]) else status
        r["open"] = status in RED and not r["cleared"]
        r["status_label"] = LABELS[r["shown_status"]]
        out.append(r)
    return out


def blockers(research_id: str, crag: str, route: str, draft: dict | None = None) -> list[dict]:
    """What the safety check still holds against publishing this route (for publish.route)."""
    draft = draft or review.load_draft(research_id, crag, route)
    if not facts(research_id, draft):
        return []
    k = keys(research_id, crag, route)
    if not store.exists(k["check"]):
        return [{"target": "safety", "problem": "the safety check has not been run (verify.run)"}]
    doc = store.read_json(k["check"])
    if doc.get("stamp") != stamp(research_id, draft):
        return [{"target": "safety", "problem": "the safety check is out of date: a safety fact changed since it ran (run verify.run again)"}]
    return [{"target": f"safety:{r['id']}", "problem": f"{r['label']}: {r['status_label']}"
             + (f" ({r['text']})" if r.get("text") else "") + "; a person must clear it with a reason (verify.decide)"}
            for r in effective(doc, load_decisions(research_id, crag, route)) if r["open"]]


def summary(research_id: str, crag: str, route: str) -> list[dict]:
    """How each safety fact was checked, for the published record."""
    k = keys(research_id, crag, route)
    if not store.exists(k["check"]):
        return []
    out = []
    for r in effective(store.read_json(k["check"]), load_decisions(research_id, crag, route)):
        e = {"fact": r["label"], "status": r["shown_status"], "status_label": r["status_label"],
             "sources": len({v["record"] for v in r["values"]}), "values": sorted({v["shown"] for v in r["values"]})}
        if r.get("text"):
            e["note"] = r["text"]
        if r["cleared"]:
            e["cleared"] = {k2: r["cleared"][k2] for k2 in ("reason", "actor", "at")}
        if r["rock_reports"]:
            e["rock_reports"] = [{k2: x[k2] for k2 in ("value", "climbed_on", "note", "actor", "at")} for x in r["rock_reports"]]
        out.append(e)
    return out


_ROUTE = review._ROUTE


@action("verify.run", stage=STAGE,
        summary="Safety check of one reviewed route: every descent fact and pitch length is checked against its stored page by the verifier, compared across sources and cross-checked; changes nothing, red rows wait for a person",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route"],
                "properties": {**_ROUTE, "model": {"type": "string"},
                               "ungated": {"type": "boolean", "description": "run although the verifier (the audit agent) has not passed its test-split eval; the check is stamped gate=ungated"}}})
def run(actor, research_id, crag, route, model=None, ungated=False):
    g = gate.check("audit", ungated)
    draft = review.load_draft(research_id, crag, route)
    run_id = lineage.start_run(research_id, STAGE, actor, {"crag": crag, "route": route, "gate": g})
    got = check(research_id, draft, model=model)
    doc = {"research_id": research_id, "crag": crag, "route": route, "run": run_id,
           "stamp": stamp(research_id, draft), "rows": got["rows"]}
    k = keys(research_id, crag, route)
    derived = sorted({v["record"] for r in got["rows"] for v in r["values"]} | {review.keys(research_id, crag, route)["draft"]})
    lineage.write_json(k["check"], doc, research_id=research_id, run=run_id, stage=STAGE, actor=actor,
                       derived_from=derived, gate=g)
    rows = effective(doc, load_decisions(research_id, crag, route))
    counts = {}
    for r in rows:
        counts[r["shown_status"]] = counts.get(r["shown_status"], 0) + 1
    return {"research_id": research_id, "run": run_id, "gate": g, "key": k["check"], "facts": len(rows),
            "agent_calls": got["agent_calls"], "counts": counts, "need_a_person": sum(1 for r in rows if r["open"]),
            "next": "a person reads the red rows (verify.get) and clears each with a reason, or goes back to Review"}


@action("verify.get", stage=STAGE, summary="The safety sheet of one route: every safety fact, its sources, the verifier's verdict, its status, what a person cleared and the reports from the rock",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route"],
                "properties": dict(_ROUTE)})
def get(actor, research_id, crag, route):
    draft = review.load_draft(research_id, crag, route)
    k = keys(research_id, crag, route)
    has_facts = bool(facts(research_id, draft))
    if not store.exists(k["check"]):
        return {"research_id": research_id, "crag": crag, "route": route, "checked": False, "has_safety_facts": has_facts,
                "rows": [], "ready": not has_facts, "out_of_date": False}
    doc = store.read_json(k["check"])
    rows = effective(doc, load_decisions(research_id, crag, route))
    stale = doc.get("stamp") != stamp(research_id, draft)
    return {"research_id": research_id, "crag": crag, "route": route, "checked": True, "has_safety_facts": has_facts,
            "run": doc.get("run"), "gate": (doc.get("lineage") or {}).get("gate"), "out_of_date": stale,
            "rows": rows, "need_a_person": sum(1 for r in rows if r["open"]),
            "ready": not stale and not any(r["open"] for r in rows)}


def _row(research_id, crag, route, row):
    k = keys(research_id, crag, route)
    if not store.exists(k["check"]):
        raise ActionError("the safety check has not been run for this route")
    doc = store.read_json(k["check"])
    r = next((x for x in doc["rows"] if x["id"] == row), None)
    if r is None:
        raise ActionError(f"the safety sheet has no row {row!r}")
    return k, r


def _save(k, dec, actor, what):
    dec.setdefault("history", []).append({"what": what, "actor": actor, "at": lineage.now()})
    store.write_json(k["decisions"], dec)


@action("verify.decide", stage=STAGE, summary="Human only: clear one red row of the safety sheet with a written reason (or undo a clearing); it changes no value",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route", "row"],
                "properties": {**_ROUTE, "row": {"type": "string", "minLength": 1}, "reason": {"type": "string"},
                               "undo": {"type": "boolean"}}})
def decide(actor, research_id, crag, route, row, reason=None, undo=False):
    require_human(actor, "clearing a safety row")
    k, r = _row(research_id, crag, route, row)
    dec = load_decisions(research_id, crag, route)
    if undo:
        dec["cleared"].pop(row, None)
        _save(k, dec, actor, f"undo {row}")
        return {"row": row, "cleared": False}
    if r["status"] not in RED:
        raise ActionError(f"row {row!r} is not red ({r['status']}): there is nothing to clear")
    if not reason or len(reason.strip()) < MIN_REASON:
        raise ActionError(f"a reason of at least {MIN_REASON} characters is needed: say what you checked and why it can be published")
    dec["cleared"][row] = {"reason": reason.strip(), "actor": actor, "at": lineage.now(), "fingerprint": r["fingerprint"],
                           "status_cleared": r["status"]}
    _save(k, dec, actor, f"clear {row}")
    return {"row": row, "cleared": True}


@action("verify.report", stage=STAGE, summary="Human only: record a report from the rock for one safety fact (what was found when the route was climbed); it outranks every web source",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route", "row", "value", "climbed_on"],
                "properties": {**_ROUTE, "row": {"type": "string", "minLength": 1},
                               "value": {"type": "string", "minLength": 1, "description": "what was found, as the climber states it: \"60 m\", \"two bolts with a chain\""},
                               "climbed_on": {"type": "string", "pattern": "^\\d{4}-\\d{2}-\\d{2}$"},
                               "note": {"type": "string"}}})
def report(actor, research_id, crag, route, row, value, climbed_on, note=None):
    require_human(actor, "a report from the rock")
    k, r = _row(research_id, crag, route, row)
    if r["status"] == "alarm":
        raise ActionError("a report from the rock belongs to a fact, not to an alarm")
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(m|metres|meters|ft|feet)?\s*", value)
    number = None
    if m:
        number = float(m.group(1).replace(",", "."))
        if (m.group(2) or "").startswith("f"):
            number = round(number * 0.3048, 1)
    dec = load_decisions(research_id, crag, route)
    dec["rock_reports"].append({"row": row, "value": value.strip(), "number": number, "climbed_on": climbed_on,
                                "note": (note or "").strip(), "actor": actor, "at": lineage.now()})
    _save(k, dec, actor, f"rock report {row}")
    return {"row": row, "reports": sum(1 for x in dec["rock_reports"] if x["row"] == row)}

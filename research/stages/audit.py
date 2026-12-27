"""Citation audit (spec "Self-improvement loops": check every citation against the capture).

Action: audit.run (agents and humans). It changes nothing in any record.

Code already checks that every quote occurs in the page. The audit agent
(research/agents/audit/) checks what code cannot: that the quote, read in its context,
supports the value for THAT route and THAT field. Verdicts: supported, wrong_route
(another route or a link-up), wrong_field (a pitch length as route length, an approach
time as climbing time...), not_supported.

Sample: every descent and abseil fact of the current native records (always audited),
plus a random sample of the other fields (fixed seed), n fields in all. Each audited
field gets a window of the cleaned text around its quote.

Files: research/<id>/audit/<run>.json (lineage: derived from the audited records and the
cleaned texts). Findings (every verdict other than supported) wait for a human:
`findings(research_id)` lists those of the latest audit run (for the inbox).

The model call is the module attribute CALL (None = the `claude` command); tests replace it.
"""
from __future__ import annotations

import random
import re

from research.core import agents, gate, ids, lineage, store
from research.core.actions import action
from research.core.schemas import SchemaError
from research.stages import extract

CALL = None
STAGE = "audit"
WINDOW = 700          # characters of cleaned text each side of the quote
DEFAULT_N = 40
DEFAULT_SEED = 7
SKIP = {"name"}       # the route's own name is what every other field is judged against


# -- what each field claims ------------------------------------------------------------
# Every audited field is judged against ONE plain sentence saying what its value claims.
# A field path with no entry here is never sent to the agent: it is counted as no_meaning
# (a new record field must get a meaning before it can be audited, never a guess).
# Paths are matched with list indices removed: "pitches[3].grade" -> "pitches[].grade".
FIELD_MEANINGS = [
    (r"crag", "the crag, tower, peak or cliff this route is on"),
    (r"sector", "the sector, face or part of the crag this route is on"),
    (r"grade", "the overall difficulty grade of the whole route (not one pitch's grade, not a single move, "
               "not an obligatory-minimum or aid grade unless that is the only grade given for the route)"),
    (r"length", "the climbing length of the whole route (not one pitch, not the height gain of an outing, "
                "not an altitude)"),
    (r"pitch_count", "the number of pitches of the whole route, as the source states it"),
    (r"pitches\[\]\.grade", "the grade of that one pitch (the pitch number is in the field name)"),
    (r"pitches\[\]\.length", "the length of that one pitch (the pitch number is in the field name)"),
    (r"pitches\[\]\.description", "a verbatim description of that one pitch"),
    (r"description", "a verbatim passage describing this route"),
    (r"first_ascent", "who first climbed this route and/or when"),
    (r"history", "a verbatim passage of the source on this route's history"),
    (r"rock_type", "the rock the source names for this route or its crag"),
    (r"climbing_type", "the kind of climbing the source names for this route, in its own words (not worked out from a grade or from gear)"),
    (r"gear", "the gear or protection this route needs or has, as written"),
    (r"access_text", "access information for this route or crag, as written"),
    (r"restriction_text", "a restriction or closure affecting this route, as written"),
    (r"link_up", "the routes this link-up (combination) joins"),
    (r"(approach|parking)\.text", "a verbatim passage on how to reach the start of this route ({0})"),
    (r"(approach|parking)\.time", "the time the {0} takes (walking to the route), not the climbing time"),
    (r"(approach|parking)\.steps\[\]\.text|(approach|parking)\.steps\[\]", "one verbatim step of the {0}"),
    (r"descent\.text", "a verbatim passage of the source describing how to get down from this route; it must "
                       "be the source's own words, not a paraphrase or summary"),
    (r"descent\.methods\[\]", "a way down from this route that the source states, given in the source's own "
                              "words (no interpretation, no category)"),
    (r"descent\.stations\[\]", "the source says abseil stations, anchors or fixed gear exist on the DESCENT of "
                               "this route. It claims nothing about the method, the number of abseils or the "
                               "rope length. A sentence about belays or anchors on the way up is not a descent "
                               "station"),
    (r"descent\.method", "the descent method category (walk off, scramble, abseil or mixed) the source states"),
    (r"descent\.abseil_count", "the number of abseils on the descent, as the source states it (never counted "
                               "from a list)"),
    (r"descent\.rope_length", "the rope length needed for the descent, as stated (not one abseil's length)"),
    (r"descent\.abseils\[\]\.length", "the length of that one abseil (its number is in the field name)"),
    (r"descent\.abseils\[\]\.anchor", "the anchor of that one abseil, as written"),
    (r"descent\.abseil_lengths(\[\])?", "an abseil length the source states without saying which abseil it is for (it may stand in a "
                                     "gear list). It claims nothing about how many abseils there are or which one this is"),
    (r"descent\.(methods\[\]\.)?down_route(\[\])?", "the name or description, in the source's words, of the OTHER route that the abseils of this "
                                                   "descent go down"),
    (r"descent\.steps\[\]\.text|descent\.steps\[\]", "one verbatim step of the descent"),
    (r"protection\.style\[\]", "a statement of the source, in its own words, about how this route as a whole is protected "
                                "(bolted, partly equipped, no fixed gear ...); not a category, and not about another route"),
    (r"protection\.fixed_gear\[\]", "a statement of the source, in its own words, about gear in place on the pitches of "
                                     "this route (bolts, pitons, threads)"),
    (r"protection\.own_gear\[\]", "a statement of the source, in its own words, about placing your own protection "
                                   "(friends, nuts, slings, pitons) on a pitch of this route; not a list of gear to carry"),
    (r"protection\.belays\[\]", "a statement of the source, in its own words, about the belays or anchors on the way UP "
                                 "this route (what they are made of, or that they must be built); not an abseil station"),
    (r"(approach|parking)\.ways\[\]", "one approach to this route of the several the source gives, in the source's own words"),
    (r"(approach|parking)\.ways\[\]\.from", "the place THIS one approach starts from, in the source's words"),
    (r"(approach|parking)\.ways\[\]\.time", "the time the source gives for THIS one approach, not for another one"),
    (r"retreat\[\]", "a sentence of the source, in its own words, saying where this route can be abandoned and how. "
                      "It is not the way down after the top"),
    (r"abseils_on_route\[\]", "an abseil the source describes as part of climbing this route or of reaching its start "
                               "(inside a pitch, between two parts of the route, on the approach), in the source's "
                               "own words. It is not the way down after the route"),
    (r"abseils_on_route\[\]\.length", "the length of an abseil that is part of climbing this route or reaching its start, as the source states it"),
    (r"abseils_on_route\[\]\.abseil_count", "the number of abseils in this passage, which are part of the climb or of reaching its start and not the way down"),
    (r"abseils_on_route\[\]\.rope_length", "the rope length the source gives for these abseils, which are part of the climb or of reaching its start"),
    (r"abseils_on_route\[\]\.abseils\[\]\.length", "the length of one of these abseils, which are part of the climb or of reaching its start"),
    (r"abseils_on_route\[\]\.abseils\[\]\.anchor", "the anchor of one of these abseils, in the source's words"),
    (r"descent\.methods\[\]\.abseil_count", "the number of abseils the source states for THIS one way down, not for another way"),
    (r"descent\.methods\[\]\.rope_length", "the rope length the source states for THIS one way down, not for another way"),
    (r"descent\.methods\[\]\.abseils\[\]\.length", "the length of one abseil of THIS one way down, as the source states it"),
    (r"descent\.methods\[\]\.abseils\[\]\.anchor", "the anchor of one abseil of THIS one way down, in the source's words"),
    (r"descent\.methods\[\]\.time", "the time the source gives for THIS one way down, in its own words"),
    (r"ropes\[\]", "a sentence of the source, in its own words, saying how many ropes this route needs or of what kind "
                    "(single, half or twin ropes); not about another route"),
    (r"conditions\.tide\[\]", "a statement of the source, in its own words, about how the sea or the tide affects this "
                                "route, its base or its approach; not about another route or another crag"),
    (r"conditions\.hazards\[\]", "a statement of the source, in its own words, naming a danger on this route (loose or "
                                   "polished rock, stonefall, birds, snow and ice dangers); not about another route"),
    (r"conditions\.warnings\[\]", "a sentence of the source, in its own words, that warns against this route as a whole "
                                    "(advice not to climb it, or that it is dangerous); not about another route"),
]
_MEANINGS = [(re.compile(f"^(?:{rx})$"), text) for rx, text in FIELD_MEANINGS]

# Keys a structured source states without a record field (other_stated). Meaning by key;
# an unknown key is no_meaning. METADATA keys are not climbing facts and are not audited.
OTHER_LABELS = {
    "elevation_max": "the highest altitude of the route or summit (an altitude, not a length)",
    "elevation_min": "the lowest altitude of the route or its start (an altitude, not a length)",
    "height_diff_up": "the height gain of the whole outing, approach included (not the route length)",
    "height_diff_down": "the height loss of the whole outing (descent included)",
    "height_diff_difficulties": "the vertical height of the climbing section",
    "global_rating": "the overall alpine grade of the route (e.g. AD, D, TD)",
    "rock_required_rating": "the obligatory minimum free-climbing grade (must be climbed free)",
    "aid_rating": "the aid-climbing grade",
    "engagement_rating": "the commitment grade (how serious or remote the route is)",
    "equipment_rating": "how well the route is equipped with fixed protection (P1 to P4)",
    "exposition_rock_rating": "the exposure grade of the rock route",
    "risk_rating": "the objective danger grade",
    "orientations": "the direction(s) the route or face faces",
    "durations": "how many days the outing takes",
    "calculated_duration": "the time the outing takes, computed by the source",
    "climbing_outdoor_type": "the kind of climbing (single pitch, multi-pitch, ...)",
    "summary": "the source's short summary of the route",
    "climbing:grade:yds_class": "the route's grade in the YDS class system",
    "climbing:multipitch": "whether the route is multi-pitch",
    "description:de": "a description of the route (German)", "description:fr": "a description of the route (French)",
    "description:it": "a description of the route (Italian)", "description:en": "a description of the route (English)",
    "climbing_time": "the time it takes to climb the route itself, start to top",
}
METADATA_KEYS = re.compile(r"^(type|site|int_name|name:.*|website|wikimedia_commons(:\d+)?(:path)?|wikidata|"
                           r"source.*|fixme|note)$")


def _norm(path: str) -> str:
    return re.sub(r"\[[^\]]*\]", "[]", path)


def plain_field(path: str) -> str:
    """The field name as a reader is shown it: "descent.abseils[2].length" becomes
    "descent: abseil number 2: length". Bracket notation made the verifier wonder whether
    2 counts from zero (it called abseil 3's length supported for abseil 2)."""
    out = re.sub(r"\babseils\[(\d+)\]", r"abseil number \1", path)
    out = re.sub(r"\bpitches\[(\d+)\]", r"pitch number \1", out)
    return out.replace(".", ": ")


_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
        "premier": 1, "première": 1, "deuxième": 2, "troisième": 3, "quatrième": 4, "cinquième": 5,
        "primo": 1, "prima": 1, "secondo": 2, "seconda": 2, "terzo": 3, "terza": 3, "quarto": 4, "quarta": 4, "quinto": 5, "quinta": 5,
        "erste": 1, "erster": 1, "zweite": 2, "zweiter": 2, "dritte": 3, "dritter": 3, "vierte": 4, "vierter": 4, "fünfte": 5, "fünfter": 5,
        "primer": 1, "primera": 1, "segundo": 2, "segunda": 2, "tercer": 3, "tercera": 3, "cuarto": 4, "cuarta": 4}
_NOUN = {"abseils": r"abseil\w*|rappels?|raps?|doppi[ae]|calat[ae]|r[áa]pel(?:es)?",
         "pitches": r"pitch(?:es)?|longueurs?|tiri?|largos?|seillängen?|sl|l"}


def numbers_named(kind: str, quote: str) -> set[int]:
    """The pitch or abseil numbers a quote names outright: "Abseil 3", "L4", "4. Seillänge",
    "Terza doppia", "Tercer rápel". Empty when it names none."""
    noun, q, out = _NOUN[kind], quote or "", set()
    for m in re.finditer(rf"(?i)(?<![\w])(?:{noun})\s?(?:n[°o.]\s?)?(\d{{1,2}})(?![\d.,]|\s?m\b)", q):
        out.add(int(m.group(1)))
    for m in re.finditer(rf"(?i)(?<![\w])(\d{{1,2}})\.\s?(?:{noun})\b", q):
        out.add(int(m.group(1)))
    for m in re.finditer(rf"(?i)(?<![\w])([^\W\d_]+)\s+(?:{noun})\b", q):
        if m.group(1).lower() in _ORD:
            out.add(_ORD[m.group(1).lower()])
    return out


def ordinal_clash(path: str, quote: str) -> str | None:
    """Checked by code, before any model: the claim is about pitch or abseil N, and the
    quote itself names a different one and not N. Returns the reason, or None."""
    m = re.search(r"(pitches|abseils)\[(\d+)\]", path)
    if not m:
        return None
    named = numbers_named(m.group(1), quote)
    n, what = int(m.group(2)), "pitch" if m.group(1) == "pitches" else "abseil"
    if named and n not in named:
        return f"the quote names {what} {', '.join(str(x) for x in sorted(named))}, but the claim is about {what} {n}"
    return None


def meaning(path: str, f: dict) -> tuple[str | None, str | None]:
    """(the sentence the value claims, None) or (None, "no_meaning" | "metadata")."""
    norm = _norm(path)
    if norm == "other_stated[]":
        key = f.get("key") or ""
        if METADATA_KEYS.match(key):
            return None, "metadata"
        label = OTHER_LABELS.get(key) or f.get("label")
        if not label:
            return None, "no_meaning"
        return f"the source's key `{key}` ({label}) has this value for this route", None
    for rx, text in _MEANINGS:
        m = rx.match(norm)
        if m:
            sec = next((g for g in m.groups() if g), "approach") if m.groups() else ""
            out = text.format(sec)
            # Say WHICH pitch or abseil in words. "pitches[2].length" left a reader guessing
            # whether 2 counts from zero; a planted "abseil 3's length claimed for abseil 2"
            # was then called supported (found 2026-12-05). The number in a path is the
            # pitch's or abseil's own number, counted from 1.
            n = re.search(r"(pitches|abseils)\[(\d+)\]", path)
            if n:
                what = "pitch" if n.group(1) == "pitches" else "abseil"
                out += (f". This claim is about {what} number {n.group(2)} (counted from 1), and no other: a quote "
                        f"about another {what} does not support it")
            tag = f.get("tag") if norm == "descent.methods[]" else None
            if tag:
                out += (f". Code also tagged it as '{tag['value']}' because it contains the keyword "
                        f"'{tag['keyword']}': check that this word really names a way down in this sentence "
                        f"(not negated, not about stations or anchors); if not, the tag is wrong (not_supported)")
            return out, None
    return None, "no_meaning"


def _show(value) -> str:
    if isinstance(value, dict):
        if "unit" in value:
            return f"{value['value']:g} {value['unit']}" if isinstance(value["value"], (int, float)) else str(value)
        if "system" in value:
            return f"{value['value']}" + (f" ({value['system']})" if value.get("system") else "")
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


WAY_NUMBERS = ("abseil_count", "rope_length", "abseils", "time", "length", "from", "down_route")


def fields_of(rec: dict) -> list[tuple[str, dict]]:
    """(field path, native field) for every quoted field of one native record."""
    out = []

    def walk(o, path):
        if isinstance(o, dict):
            if "value" in o and isinstance(o.get("evidence"), list):
                if any(e.get("quote") for e in o["evidence"]) and path not in SKIP:
                    out.append((path, o))
                for k in WAY_NUMBERS:      # a way down keeps its own numbers, each a quoted field of its own
                    if o.get(k):
                        walk(o[k], f"{path}.{k}")
                return
            for k, v in o.items():
                if k not in ("lineage", "evidence"):
                    walk(v, f"{path}.{k}" if path else k)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                n = v.get("number") if isinstance(v, dict) else None
                walk(v, f"{path}[{n if n is not None else i}]")
    walk(rec, "")
    return out


def is_descent(path: str) -> bool:
    return path.startswith("descent")


def _texts(rid: str) -> dict[str, str]:
    """raw capture key -> the text quotes were checked against (cleaned text; the raw
    for text-like captures without one, e.g. database JSON)."""
    out = {}
    for e in extract.manifest(rid).values():
        if e.get("status") != "ok" or not e.get("raw_key"):
            continue
        tk = extract._text_key(e)
        if tk:
            out[e["raw_key"]] = (store.read_bytes(tk).decode("utf-8", "replace"), tk)
        elif (e.get("content_type") or "").startswith(("text/", "application/json")):
            out[e["raw_key"]] = (store.read_bytes(e["raw_key"]).decode("utf-8", "replace"), e["raw_key"])
    return out


def occurrences(t: str, q: str) -> list[int]:
    out, i = [], t.find(q)
    while i >= 0 and q:
        out.append(i)
        i = t.find(q, i + 1)
    return out


def window(text: str, quote: str, size: int = WINDOW, near: str | None = None) -> str | None:
    """The text around the quote. A quote found more than once (a bare "300" or "5c+" in
    database JSON) is centred on the occurrence nearest the route's name, if given."""
    t, q = extract.ws(text), extract.ws(quote)
    hits = occurrences(t, q)
    if not hits:
        return None
    i = hits[0]
    if len(hits) > 1 and near:
        names = occurrences(t.lower(), extract.ws(near).lower())
        if names:
            i = min(hits, key=lambda h: min(abs(h - n) for n in names))
    a, b = max(0, i - size), min(len(t), i + len(q) + size)
    return ("…" if a else "") + t[a:b] + ("…" if b < len(t) else "")


def path_window(ev: dict) -> str | None:
    """For evidence with a JSON path: the object the path pins by its id (the route's own
    object), pretty-printed with keys, plus the path and key. None if it does not resolve."""
    import json
    from research.stages import roster
    try:
        doc = json.loads(store.read_bytes(ev["capture"]))
        obj = roster.route_object(doc, ev["path"])
    except (KeyError, ValueError):
        return None
    text = json.dumps(obj, indent=1, ensure_ascii=False)
    if len(text) > 2 * WINDOW * 4:
        text = text[: 2 * WINDOW * 4] + "…"
    return f"path: {ev['path']}\nkey: {ev.get('key')}\n{text}"


def candidates(rid: str) -> list[dict]:
    """Every auditable field of the current native records, with its window."""
    texts = _texts(rid)
    out = []
    for key, rec in sorted(extract.current_records(rid).items()):
        crag = (rec.get("crag") or {}).get("value")
        for path, f in fields_of(rec):
            ev = next(e for e in f["evidence"] if e.get("quote"))
            text, text_key = texts.get(ev.get("capture") or rec.get("capture"), (None, None))
            name = rec["name"]["value"]
            if ev.get("path"):   # structured source: the route's own JSON object, not a text window
                win, hits = path_window(ev), 1
            else:
                win = window(text, ev["quote"], near=name) if text else None
                hits = len(occurrences(extract.ws(text), extract.ws(ev["quote"]))) if text else 0
            claim, skip = meaning(path, f)
            out.append({"record": key, "route": name, "crag": crag, "field": path, "meaning": claim, "skip": skip,
                        "source_key": f.get("key"),
                        "value": _show(f["value"]), "quote": ev["quote"], "capture": ev.get("capture"),
                        "text_key": text_key, "window": win, "descent": is_descent(path),
                        "quote_occurrences": hits})
    return out


def sample(cands: list[dict], n: int, seed: int) -> list[dict]:
    """Every descent fact (a random n of them if there are more), then a random sample of
    the rest up to n. Fields with no window, no stated meaning (no_meaning) or metadata
    keys cannot be audited and are left out."""
    rng = random.Random(seed)
    ok = [c for c in cands if c["window"] and not c.get("skip")]
    desc = [c for c in ok if c["descent"]]
    rest = [c for c in ok if not c["descent"]]
    if len(desc) >= n:
        return rng.sample(desc, n)
    return desc + rng.sample(rest, min(n - len(desc), len(rest)))


def _key(rid: str, run: str) -> str:
    return f"{ids.research_prefix(rid)}/audit/{run}.json"


def latest(research_id: str) -> str | None:
    keys = [k for k in store.list_keys(f"{ids.research_prefix(research_id)}/audit")
            if k.endswith(".json") and not k.endswith(lineage.SIDECAR)]
    return max(keys, key=lambda k: int(k.rsplit("-", 1)[1][:-5])) if keys else None


def findings(research_id: str) -> list[dict]:
    """The latest audit run's findings: items whose verdict is not 'supported' (agent
    errors included), for a human to look at. The inbox counts these."""
    k = latest(research_id)
    return [] if k is None else [i for i in store.read_json(k)["items"] if i["verdict"] != "supported"]


@action("audit.run", stage=STAGE,
        summary="Citation audit: the audit agent checks that sampled quotes support their field values for that route (all descent facts plus a random sample); changes nothing, findings go to a human",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"},
                               "n": {"type": "integer", "minimum": 1, "maximum": 500},
                               "seed": {"type": "integer"},
                               "model": {"type": "string"},
                               "ungated": {"type": "boolean", "description": "run although the audit agent has not passed its test-split eval; the results are stamped gate=ungated"}}})
def run(actor, research_id, n=DEFAULT_N, seed=DEFAULT_SEED, model=None, ungated=False):
    rid = research_id
    g = gate.check("audit", ungated)
    cands = candidates(rid)
    picked = sample(cands, n, seed)
    run_id = lineage.start_run(rid, STAGE, actor, {"n": n, "seed": seed, "gate": g})
    items, calls = [], 0
    for c in picked:
        inp = {"route": {"name": c["route"], "crag": c["crag"]}, "field": plain_field(c["field"]), "meaning": c["meaning"],
               "value": c["value"], "quote": c["quote"], "window": c["window"], "descent": c["descent"]}
        try:
            out = agents.run_agent("audit", inp, call=CALL, model=model)
            verdict, reason = out["verdict"], out["reason"]
        except (agents.AgentError, SchemaError) as e:
            verdict, reason = "error", str(e)[:300]
        calls += 1
        items.append({k: c[k] for k in ("record", "route", "crag", "field", "source_key", "meaning", "value", "quote",
                                         "capture", "descent", "quote_occurrences")}
                     | {"verdict": verdict, "reason": reason})
    counts = {}
    for i in items:
        counts[i["verdict"]] = counts.get(i["verdict"], 0) + 1
    doc = {"research_id": rid, "run": run_id, "n": n, "seed": seed,
           "fields_available": len(cands), "fields_with_window": sum(1 for c in cands if c["window"]),
           "descent_available": sum(1 for c in cands if c["descent"] and c["window"] and not c["skip"]),
           "skipped": {"no_meaning": sum(1 for c in cands if c["skip"] == "no_meaning"),
                       "metadata": sum(1 for c in cands if c["skip"] == "metadata")},
           "no_meaning_fields": sorted({_norm(c["field"]) + (f" key={c['source_key']}" if c["source_key"] else "")
                                        for c in cands if c["skip"] == "no_meaning"}),
           "counts": counts, "items": items}
    derived = sorted({i["record"] for i in items} | {c["text_key"] for c in picked if c["text_key"]})
    key = lineage.write_json(_key(rid, run_id), doc, research_id=rid, run=run_id, stage=STAGE, actor=actor,
                             derived_from=derived, gate=g)
    return {"research_id": rid, "run": run_id, "gate": g, "key": key, "audited": len(items), "agent_calls": calls,
            "counts": counts, "skipped": doc["skipped"],
            "findings": sum(1 for i in items if i["verdict"] != "supported"),
            "next": "a human reads the findings (audit/<run>.json); nothing in the records was changed"}

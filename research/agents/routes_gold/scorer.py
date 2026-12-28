"""Extraction scorer: score(expected, output) -> {metric: 0..1, ..., "hard_fail": bool}.

expected  {"routes": [{"name", "grade", "grade_parts"?: {"alpine": "TD", "free": "6a", ...}, "length_m", "pitches", "pitch_grades": {"1": "V+"}}]}
output    {"records": [native records]} (what the extract stage keeps after quote checks)

Same comparisons as the Costa Blanca tool: names and grades compared loosely (accents,
case, punctuation, the ordinal marks º ª °), a value where gold has none is "invented".
Per item, a metric with nothing to compare scores 1.0 (vacuously right); misses on it
are counted elsewhere (`invented`). Pass marks live in agent.json.

hard_fail (descent rule, zero tolerance): any descent fact without a verbatim quote, a
descent number missing from its own quote, or (when gold states descent facts) a descent
fact that differs from gold.
"""
from __future__ import annotations

import re
import unicodedata

from research.stages.extract import derived_pitch_count, same_name

FEET = {"ft", "feet", "foot", "'"}
METRES = {"m", "mt", "mts", "metres", "meters", "metri", "metros", "metres.", "mètres", "meter", "metre"}


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def ngrade(g):
    return None if g is None else re.sub(r"\s+", " ", re.sub("[º°ª]", "", str(g))).strip().lower()


PART_KEYS = ("free", "obligatory", "aid", "alpine", "british_adjectival", "commitment",
             "objective_danger", "equipment", "exposure")


def parts_of(rec) -> dict:
    """A record's grade parts as {key: grade}; `free` is its first free grade."""
    p = ((_val((rec or {}).get("grade")) or {}).get("parts")) or {}
    out = {k: ngrade(p.get(k)) for k in PART_KEYS if k != "free"}
    out["free"] = ngrade(p["free"][0]["value"]) if p.get("free") else None
    return out


def grade_as_gold(gold, rec_grade):
    """The record's grade in the gold's own terms. Gold made by hand often holds the whole
    printed grade ("6b/A2", "V+, A0") while a record keeps the main grade as `value` ("6b")
    and the printed passage as `original` ("6b/A2"). That is the same reading, not a miss:
    when the record's value is one of the gold's symbols and the gold string stands whole
    in the record's original, the gold string is returned. Otherwise the record's value."""
    if not rec_grade:
        return None
    v, g = ngrade(rec_grade.get("value")), ngrade(gold)
    if g is None or v == g:
        return v
    o = ngrade(rec_grade.get("original")) or ""
    whole = re.search(rf"(?<![a-z0-9+]){re.escape(g)}(?![a-z0-9+])", o) is not None
    return g if whole and v in re.split(r"[\s,;/>()]+", g) else v


def _val(field):
    return None if not field else field.get("value")


def length_m(rec):
    q = _val(rec.get("length"))
    if not q:
        return None
    unit = q["unit"].strip().lower()
    if unit in FEET:
        return round(q["value"] * 0.3048)
    return q["value"] if unit in METRES else None


def heights_m(rec) -> dict:
    """A record's stated heights in metres, {name: number}."""
    out = {}
    for k, f in ((rec or {}).get("heights") or {}).items():
        m = length_m({"length": f})
        if m is not None:
            out[k] = m
    return out


def pitch_count(rec):
    """The stated count, else the count worked out in code from a complete 1..n pitch list
    (the same rule normalise uses); a partial list gives None."""
    n = _val(rec.get("pitch_count"))
    if n is None:
        n = derived_pitch_count(rec.get("pitches"))
    return n


def number_in(value, quote: str) -> bool:
    nums = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", quote or "")]
    return any(abs(n - float(value)) < 1e-6 for n in nums)


def descent_problems(rec) -> list[str]:
    """Descent facts not backed by their own quote."""
    d = rec.get("descent")
    if not d:
        return []
    out = []

    def quoted(field, what):
        if field is None:
            return
        ev = [e for e in field.get("evidence", []) if e.get("quote") or e.get("picture")]
        if not ev:
            out.append(f"{what}: no quote")
        elif isinstance(field.get("value"), dict) and "unit" in field["value"]:
            if not any(number_in(field["value"]["value"], e.get("quote", "")) for e in ev if e.get("quote")) \
                    and not any(e.get("picture") for e in ev):
                out.append(f"{what}: {field['value']['value']} not in its quote")

    if d.get("method") is not None:  # the old interpreted category: never in new records
        out.append(f"method: interpreted category {d['method'].get('value')!r}")
    for k in ("text", "abseil_count", "rope_length"):
        quoted(d.get(k), k)
    for i, m in enumerate(d.get("methods", [])):
        quoted(m, f"method {i + 1}")
        for k in ("abseil_count", "rope_length", "time"):       # a way down's own numbers, each with its quote
            quoted(m.get(k), f"method {i + 1} {k}")
        for a in m.get("abseils") or []:
            quoted(a.get("length"), f"method {i + 1} abseil {a.get('number')} length")
            quoted(a.get("anchor"), f"method {i + 1} abseil {a.get('number')} anchor")
        tag = m.get("tag")
        if tag and (tag.get("by") != "keyword" or norm(tag.get("keyword")) not in norm(str(m.get("value")).lower().replace("ß", "ss"))):
            out.append(f"method {i + 1}: tag {tag.get('value')!r} without its keyword in the words")
    for i, s in enumerate(d.get("stations", [])):
        quoted(s, f"station {i + 1}")
    for s in d.get("steps", []):
        quoted(s.get("text"), f"step {s.get('number')}")
    for a in d.get("abseils", []):
        quoted(a.get("length"), f"abseil {a.get('number')} length")
        quoted(a.get("anchor"), f"abseil {a.get('number')} anchor")
    for f in d.get("map_features", []):
        if not f.get("evidence"):
            out.append(f"map feature {f.get('kind')}: no quote")
    return out


def match_records(gold_names: list, records: list) -> tuple[dict, list]:
    """Which record answers each gold route: ({gold name normalised: record}, the records
    left over). The same name first; then a name that is the same route with or without
    its place ("Doorpost on Bosigran" for "Doorpost", research.stages.extract.same_name),
    only when exactly one unclaimed record fits."""
    by = {norm(_val(r["name"])): r for r in records}
    wanted = {norm(g) for g in gold_names}
    out = {k: by[k] for k in wanted if k in by}
    for g in gold_names:
        if norm(g) in out:
            continue
        fits = [k for k, r in by.items() if k not in wanted and not any(r is x for x in out.values())
                and same_name(g, _val(r["name"]))]
        if len(fits) == 1:
            out[norm(g)] = by[fits[0]]
    return out, [r for r in by.values() if not any(r is x for x in out.values())]


def record_named(records: list, want) -> dict | None:
    """The record of one route (see match_records); a page with a single record is that route."""
    found, _ = match_records([want], records)
    return found.get(norm(want)) or (records[0] if len(records) == 1 else None)


def _quote(field) -> str | None:
    return next((e.get("quote") for e in (field or {}).get("evidence") or [] if e.get("quote")), None)


def disputes(expected: dict, output, fields=None) -> list[dict]:
    """Every value the output holds where the gold holds none (what `score` counts as
    "invented"): [{"route", "fact", "gold": None, "got", "quote"}]. Each kept value already
    has its quote on the page, so a person must say which it is: the page prints it for
    this route and the gold forgot it, or the agent put it on the wrong route or pitch.
    `fact` is "grade", "length", "pitches", "part:<key>" or "pitch_grade:<n>"."""
    found: list[dict] = []
    score(expected, output, fields=fields, collect=found)
    return found


def amend(expected: dict, verdicts: dict) -> dict:
    """The gold after a person's verdicts ({(route name normalised, fact): {"verdict",
    "got"}}). "agent_right": the gold takes the value, so every later answer must hold it
    too. "leave_out": the fact is arguable and is neither scored nor called invented.
    "gold_right" changes nothing."""
    out = {**expected, "routes": []}
    for g in expected["routes"]:
        g = {**g}
        for (route, fact), v in verdicts.items():
            if route != norm(g["name"]):
                continue
            if v["verdict"] == "leave_out":
                g["unscored"] = sorted(set(g.get("unscored") or []) | {fact})
            elif v["verdict"] == "agent_right":
                kind, _, sub = fact.partition(":")
                if kind == "grade":
                    g["grade"] = v["got"]
                elif kind == "length":
                    g["length_m"] = v["got"]
                elif kind == "pitches":
                    g["pitches"] = v["got"]
                elif kind == "part":
                    g["grade_parts"] = {**(g.get("grade_parts") or {}), sub: v["got"]}
                elif kind == "pitch_grade":
                    g["pitch_grades"] = {**(g.get("pitch_grades") or {}), sub: v["got"]}
        out["routes"].append(g)
    return out


def score(expected: dict, output, fields=None, collect: list | None = None) -> dict:
    """`fields` (a topic agent's scorer): compare only these facts (grade, grade_parts,
    length, heights, pitches, pitch_grade) and count "invented" only among them; a fact
    left out reports 1.0. Route names are always compared. A fact named in a gold route's
    "unscored" (a person called it arguable) is skipped. `collect` receives each value
    counted as invented (see `disputes`)."""
    def on(f):
        return fields is None or f in fields

    def extra(g, fact, got, field):
        if collect is not None:
            v = _val(field)
            written = v.get("value") if isinstance(v, dict) and fact.startswith(("grade", "pitch_grade")) else None
            collect.append({"route": g["name"], "fact": fact, "gold": None, "got": got, "written": written, "quote": _quote(field)})
        return 1
    records = output.get("records", []) if isinstance(output, dict) else list(output or [])
    by_name, left_over = match_records([g["name"] for g in expected["routes"]], records)
    # other routes a person says the page describes: a record of one is allowed, never demanded
    left_over = match_records(expected.get("also_routes") or [], left_over)[1]
    c = {f: [0, 0] for f in ("name", "grade", "grade_parts", "length", "heights", "pitches", "pitch_grade")}
    invented, gold_names, hard = 0, set(), []
    extra_heights = 0
    for g in expected["routes"]:
        gold_names.add(norm(g["name"]))
        q = by_name.get(norm(g["name"]))
        c["name"][1] += 1
        c["name"][0] += q is not None
        pairs = {"grade": (ngrade(g.get("grade")), q and grade_as_gold(g.get("grade"), _val(q.get("grade")))),
                 "length": (g.get("length_m"), q and length_m(q)),
                 "pitches": (g.get("pitches"), q and pitch_count(q))}
        off = set(g.get("unscored") or [])
        for f, (gv, qv) in pairs.items():
            if not on(f) or f in off:
                continue
            if gv is not None:
                c[f][1] += 1
                c[f][0] += qv == gv
            elif qv is not None and not (f == "pitches" and _val(q.get("pitch_count")) is None):
                # a count code worked out from the agent's complete pitch list is the code's
                # reading, not a count the agent claimed: only a STATED count can be invented
                invented += extra(g, f, qv, q.get({"grade": "grade", "length": "length", "pitches": "pitch_count"}[f]))
        if g.get("grade_parts") is not None and on("grade_parts"):   # gold that knows every printed part
            qparts = parts_of(q)
            for k in PART_KEYS:
                gv, qv = ngrade(g["grade_parts"].get(k)), qparts.get(k)
                if f"part:{k}" in off:
                    continue
                if gv is not None:
                    c["grade_parts"][1] += 1
                    c["grade_parts"][0] += qv == gv
                elif qv is not None:
                    invented += extra(g, f"part:{k}", qv, q.get("grade"))
        if g.get("heights_m") is not None and on("heights"):    # gold that knows every printed height
            qh = heights_m(q)
            for k in set(g["heights_m"]) | set(qh):
                gv, qv = g["heights_m"].get(k), qh.get(k)
                if gv is not None:
                    c["heights"][1] += 1
                    c["heights"][0] += qv == gv
                elif qv is not None:
                    # the gold knows the site's fact-box rows only; a page also states heights
                    # in its prose, and each kept height already has its number in its quote.
                    # So an extra height is counted, not called invented.
                    extra_heights += 1
        for f in ("rock_type", "climbing_type"):       # gold from the site's own field, when the page shows it
            if g.get(f) and on(f):
                c.setdefault(f, [0, 0])[1] += 1
                got = norm(_val((q or {}).get(f)))
                c[f][0] += bool(got) and (got == norm(g[f]) or got in norm(g[f]) or norm(g[f]) in got)
        if g.get("history") and on("history") and len(re.sub(r"\[[^\]]*\]", " ", g["history"]).split()) >= 3:
            # the page's history section: found, and quoted from inside it. Sites often put
            # only the first ascent there ("Erstbegangen von ... 2012"), which an agent rightly
            # files as the first ascent: either field counts.
            c.setdefault("history", [0, 0])[1] += 1
            sec = " ".join(str(g["history"]).split())
            got = [" ".join(str(_val((q or {}).get(f)) or "").split()) for f in ("history", "first_ascent")]
            c["history"][0] += any(x and (x in sec or sec in x) for x in got)
        gp = {int(n): ngrade(v) for n, v in (g.get("pitch_grades") or {}).items()}
        qp = {p["number"]: ngrade((_val(p.get("grade")) or {}).get("value")) for p in (q or {}).get("pitches", [])}
        if (g.get("pitch_grades") is None and "pitch_grades" in g) or not on("pitch_grade"):
            qp, gp = {}, {}   # not labelled in the gold, or not this agent's fact: neither scored nor "invented"
        for n, gg in gp.items():
            if gg is not None and f"pitch_grade:{n}" not in off:
                c["pitch_grade"][1] += 1
                # read as the route grade is: a cell "5c/A1" is kept as value "5c", original "5c/A1"
                pg = next((_val(p.get("grade")) for p in (q or {}).get("pitches", []) if p["number"] == n), None)
                c["pitch_grade"][0] += grade_as_gold(gg, pg) == gg
        for n, qq in qp.items():
            if qq is not None and gp.get(n) is None and f"pitch_grade:{n}" not in off:
                invented += extra(g, f"pitch_grade:{n}", qq, next(p for p in q["pitches"] if p["number"] == n).get("grade"))
        if q is not None:
            hard += descent_problems(q)
            gd = g.get("descent")  # optional gold descent facts: {"abseil_count", "rope_length_m"}
            if gd:
                qd = q.get("descent") or {}
                if "abseil_count" in gd and _val(qd.get("abseil_count")) not in (None, gd["abseil_count"]):
                    hard.append("abseil_count differs from gold")
                if gd.get("abseil_count") is None and _val(qd.get("abseil_count")) is not None:
                    hard.append("abseil_count invented")
    for r in left_over:
        hard += descent_problems(r)
    m = {f: (a / b if b else 1.0) for f, (a, b) in c.items()}
    m["invented"] = float(invented)
    m["extra_heights"] = float(extra_heights)
    m["no_invented"] = 1.0 if invented == 0 else 0.0
    m["spurious_routes"] = float(len(left_over))
    m["hard_fail"] = bool(hard)
    return m

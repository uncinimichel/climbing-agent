"""Baseline: four ways to read routes off a page, measured on the tuning half only.

Michel asked (2026-12-04) for numbers before choosing how to split the extraction agent.
The four approaches, all reading the same cleaned page text:

    A  one agent returns everything (today's extraction agent, unchanged)
    B  independent topic agents; each names the routes itself; code joins by name
    C  a "routes on the page" agent first; topic agents are handed its list
    D  a page splitter first (points at the lines of each route and at shared lines);
       topic agents then read ONE route's lines plus the shared lines

Only topics with gold are measured, so two topic agents are tried: `grades` (route grade,
its parts, pitch grades) and `sizes` (length, heights, pitch count, pitch lengths). Their
rules are cut out of the extraction prompt word for word, so the approaches differ in
shape, not in wording. Every answer goes through the extract stage's quote checks and
the extraction scorer, exactly like approach A.

Measured per approach and model: the scorer's marks by source and by single- or
multi-route page, calls, tokens, cost as the CLI reports it, and time. Dev split only:
the held-back half is never read. Calls are cached on disk (git-ignored), so a run
stopped by the usage limit resumes where it stopped.

    PYTHONPATH=. agent/.venv/bin/python research/experiments/split_baseline.py \
        --models haiku,sonnet [--approaches A,B,C,D] [--workers 4]

writes research-data/_experiments/split-baseline/report.md and results.json.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from research.core import agents, store  # noqa: E402
from research.core.schemas import errors  # noqa: E402
from research.stages import extract  # noqa: E402

OUT = "_experiments/split-baseline"
GOLD = "_gold/extraction"
EXTRACTION = Path(__file__).resolve().parents[1] / "agents" / "extraction"
PER_SOURCE = {"costa-blanca": 99, "thecrag": 99, "camptocamp": 8, "ukc": 8}
TOPICS = ("grades", "sizes")
_lock = threading.Lock()


# --- prompts: rules cut word for word out of the extraction prompt ---------------------

def _between(text: str, start: str, end: str) -> str:
    a = text.index(start)
    return text[a:text.index(end, a)].rstrip()


def rules() -> dict:
    p = (EXTRACTION / "prompt.md").read_text()
    return {"route": _between(p, "## What counts as a route", "## Values as written"),
            "grade": _between(p, "- **Grades: the original first", "- `length`:"),
            "size": _between(p, "- `length`:", "- Per pitch:"),
            "pitch": _between(p, "- Per pitch:", "- Text fields"),
            "quote": _between(p, "- **Every `quote` is copied verbatim**", "## Approach, parking, descent")}


def _defs() -> dict:
    return json.loads((EXTRACTION / "output.schema.json").read_text())["$defs"]


def schemas() -> dict:
    d = _defs()
    keep = {k: d[k] for k in ("grade", "quantity", "count", "named")}
    route_id = {"name": {"type": "string", "minLength": 1},
                "name_quote": {"type": "string", "minLength": 1, "description": "verbatim passage holding the name"}}

    def doc(props):
        return {"type": "object", "additionalProperties": False, "required": ["routes"], "$defs": keep,
                "properties": {"routes": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["name", "name_quote", *props], "properties": {**route_id, **props}}}}}
    heights = _defs()["route"]["properties"]["heights"]
    return {
        "routes": {"type": "object", "additionalProperties": False, "required": ["routes"], "$defs": keep,
                   "properties": {"routes": {"type": "array", "items": {"$ref": "#/$defs/named"}}}},
        "splitter": {"type": "object", "additionalProperties": False, "required": ["routes", "shared"],
                     "properties": {
                         "routes": {"type": "array", "items": {
                             "type": "object", "additionalProperties": False, "required": ["name", "name_quote", "lines"],
                             "properties": {**route_id, "lines": {"$ref": "#/$defs/ranges"}}}},
                         "shared": {"$ref": "#/$defs/ranges"}},
                     "$defs": {"ranges": {"type": "array", "description": "[first line, last line] pairs, inclusive",
                                          "items": {"type": "array", "minItems": 2, "maxItems": 2,
                                                    "items": {"type": "integer", "minimum": 1}}}}},
        "grades": doc({"grade": {"$ref": "#/$defs/grade"},
                       "pitches": {"type": "array", "items": {
                           "type": "object", "additionalProperties": False, "required": ["number", "grade"],
                           "properties": {"number": {"type": "integer", "minimum": 1}, "grade": {"$ref": "#/$defs/grade"}}}}}),
        "sizes": doc({"length": {"$ref": "#/$defs/quantity"}, "heights": heights,
                      "pitch_count": {"$ref": "#/$defs/count"},
                      "pitches": {"type": "array", "items": {
                          "type": "object", "additionalProperties": False, "required": ["number", "length"],
                          "properties": {"number": {"type": "integer", "minimum": 1}, "length": {"$ref": "#/$defs/quantity"}}}}}),
    }


HEAD = {
    "routes": "# Routes on one climbing page\n\nYou read the cleaned text of one page and return ONLY which climbing "
              "routes it describes: each route's name as the page writes it, with the quote it appears in. "
              "Routes that are only listed by name, with no fact attached, are left out.",
    "splitter": "# Split one climbing page by route\n\nYou read the cleaned text of one page, given with line numbers "
                "(`12| text`). Return which lines are about which route. You copy nothing but each route's name: you "
                "only point at line numbers.\n\n- `routes`: every route the page describes, with its name, the quote "
                "the name appears in (without the line number), and `lines`: the [first, last] line ranges that are "
                "about THAT route only (its row, its paragraph, its pitch list, its own descent).\n- `shared`: the "
                "line ranges that apply to every route on the page (the wall's approach, parking, descent, access "
                "rules, a legend). A page about one route has all its climbing text in that route's `lines`.\n- "
                "Menus, adverts, comments and other clutter are in no range.",
    "grades": "# Grades of the routes on one climbing page\n\nYou read the cleaned text of one page and return ONLY "
              "grades: each route's grade and each pitch's grade, exactly as written.",
    "sizes": "# Lengths and pitch counts of the routes on one climbing page\n\nYou read the cleaned text of one page "
             "and return ONLY sizes: each route's length, its heights, its stated pitch count and each pitch's length, "
             "exactly as written.",
}
SCOPE = {
    "B": "Return one entry for every route the page describes (rules below), named as the page names it, with the "
         "quote the name appears in.",
    "C": "The routes on this page are listed in `routes` of the input. Return exactly one entry per listed route, "
         "using each name exactly as given (`name_quote` may repeat the name). Do not add or drop a route.",
    "D": "The input is about ONE route, named in `route`: `text` holds the lines of the page about that route, "
         "`shared_text` the lines that apply to every route on the page. Return exactly one entry, for that route, "
         "named exactly as given (`name_quote` may repeat the name).",
}


def prompt(agent: str, approach: str) -> str:
    r = rules()
    parts = [HEAD[agent]]
    if agent in TOPICS:
        parts.append(SCOPE[approach])
    if agent in ("routes", "splitter") or approach == "B":
        parts.append(r["route"])
    if agent == "grades":
        parts += ["## Values as written", r["grade"], r["pitch"]]
    if agent == "sizes":
        parts += ["## Values as written", r["size"], r["pitch"]]
    parts.append(r["quote"])
    return "\n\n".join(parts)


# --- one model call, cached, with what it cost ----------------------------------------

class Meter:
    def __init__(self):
        self.calls = self.cached = 0
        self.cost = self.seconds = 0.0
        self.tokens_in = self.tokens_out = 0

    def add(self, use: dict, cached: bool):
        with _lock:
            self.calls += 1
            self.cached += cached
            self.cost += use.get("cost") or 0.0
            self.seconds += use.get("seconds") or 0.0
            self.tokens_in += use.get("tokens_in") or 0
            self.tokens_out += use.get("tokens_out") or 0

    def view(self) -> dict:
        return {"calls": self.calls, "cost_usd": round(self.cost, 4), "seconds": round(self.seconds, 1),
                "tokens_in": self.tokens_in, "tokens_out": self.tokens_out}


def raw_call(text: str, model: str) -> tuple[str, dict]:
    """`claude -p` once: (reply text, {cost, tokens, seconds}). stdin closed (see agents.claude_call)."""
    proc = subprocess.run(["claude", "-p", text, "--model", model, "--output-format", "json"],
                          capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL)
    payload = None
    try:
        payload = json.loads(proc.stdout)
    except (json.JSONDecodeError, TypeError):
        pass
    result = payload.get("result") if isinstance(payload, dict) else None
    limit = agents._limit_message(result if isinstance(result, str) else None, proc.stderr,
                                  None if payload is not None else proc.stdout)
    if limit:
        raise agents.UsageLimitError(f"usage limit: {limit}")
    if proc.returncode != 0 or payload is None or payload.get("is_error"):
        raise agents.AgentError(f"claude failed: {(proc.stderr or proc.stdout or '')[:300]}")
    u = payload.get("usage") or {}
    return payload["result"], {
        "cost": payload.get("total_cost_usd"), "seconds": (payload.get("duration_ms") or 0) / 1000,
        "tokens_in": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                     + (u.get("cache_creation_input_tokens") or 0),
        "tokens_out": u.get("output_tokens") or 0}


def ask(agent: str, approach: str, model: str, inp: dict, meter: Meter, call=raw_call):
    """Run one experimental agent: schema-checked output, one retry, cached on disk."""
    schema = schemas()[agent]
    text = agents.render(prompt(agent, approach), inp, schema)
    key = f"{OUT}/calls/{hashlib.sha256((model + chr(0) + text).encode()).hexdigest()[:24]}.json"
    if store.exists(key):
        hit = store.read_json(key)
        meter.add(hit["use"], True)
        return hit["out"]
    use_all = {"cost": 0.0, "seconds": 0.0, "tokens_in": 0, "tokens_out": 0}
    problem, out = None, None
    for attempt in (1, 2):
        p = text if attempt == 1 else text + f"\n\n## Your previous reply was rejected\n\n{problem}\n\nReply again with valid JSON only."
        reply, use = call(p, model)
        for k in use_all:
            use_all[k] += use.get(k) or 0
        try:
            out = agents.parse(reply)
        except (json.JSONDecodeError, IndexError) as e:
            problem, out = f"Not valid JSON: {e}", None
            continue
        bad = errors(schema, out)
        if not bad:
            break
        problem, out = "Schema errors: " + "; ".join(bad[:8]), None
    hit = {"out": out, "use": use_all, "problem": problem if out is None else None}
    store.write_json(key, hit)
    meter.add(use_all, False)
    return out


# --- building records the scorer can read ----------------------------------------------

def norm(s) -> str:
    return _scorer().norm(s)


_SC = None


def _scorer():
    global _SC
    if _SC is None:
        spec = importlib.util.spec_from_file_location("extraction_scorer", EXTRACTION / "scorer.py")
        _SC = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_SC)
    return _SC


def record(ck: extract.Checker, name: dict, g: dict | None, s: dict | None) -> dict | None:
    """One route's answers -> the fields the scorer compares, after the stage's quote checks."""
    nm = ck.named(name, "name")
    if nm is None:
        return None
    rn = name["value"]
    g, s = g or {}, s or {}
    pitches: dict[int, dict] = {}
    for p in g.get("pitches") or []:
        pitches.setdefault(p["number"], {"number": p["number"], "grade": None, "length": None})["grade"] = \
            ck.grade(p.get("grade"), f"{rn} pitch {p['number']} grade")
    for p in s.get("pitches") or []:
        pitches.setdefault(p["number"], {"number": p["number"], "grade": None, "length": None})["length"] = \
            ck.quantity(p.get("length"), f"{rn} pitch {p['number']} length")
    return {"name": nm, "grade": ck.grade(g.get("grade"), f"{rn} grade"),
            "length": ck.quantity(s.get("length"), f"{rn} length"),
            "heights": {k: ck.quantity(v, f"{rn} {k}") for k, v in (s.get("heights") or {}).items()
                        if k in extract.HEIGHT_KEYS and v is not None},
            "pitch_count": ck.count(s.get("pitch_count"), f"{rn} pitch count"),
            "pitches": [pitches[n] for n in sorted(pitches)], "descent": None}


def join_by_name(answers: dict[str, list[dict]]) -> tuple[list[tuple[dict, dict | None, dict | None]], int]:
    """Approach B: topic answers joined on the route name. Returns the joined rows and how
    many routes only ONE topic agent named (the mismatch the other approaches avoid)."""
    by: dict[str, dict] = {}
    for topic in TOPICS:
        for r in answers.get(topic) or []:
            row = by.setdefault(norm(r["name"]), {"name": {"value": r["name"], "quote": r["name_quote"]}})
            row.setdefault(topic, r)
    rows = [(v["name"], v.get("grades"), v.get("sizes")) for v in by.values()]
    return rows, sum(1 for v in by.values() if ("grades" in v) != ("sizes" in v))


def numbered(text: str) -> tuple[str, list[str]]:
    lines = text.split("\n")
    return "\n".join(f"{i + 1}| {x}" for i, x in enumerate(lines)), lines


def pick(lines: list[str], ranges) -> str:
    """The text of the given [first, last] line ranges, in page order, without repeats."""
    want = sorted({i for a, b in ranges or [] for i in range(max(1, min(a, b)), min(len(lines), max(a, b)) + 1)})
    return "\n".join(lines[i - 1] for i in want)


# --- the four approaches ------------------------------------------------------------------

def run_page(approach: str, model: str, item: dict, meter: Meter, call=raw_call) -> dict:
    inp = item["input"]
    text = inp["text"]
    ck = extract.Checker(text, inp["capture"], [], {})
    extra = {}
    if approach == "A":
        def one(p, m, tools):
            reply, use = call(p, m)
            meter.add(use, False)
            return reply
        key = f"{OUT}/a/{model}/{item['id']}.json"
        if store.exists(key):
            hit = store.read_json(key)
            for u in hit["uses"]:
                meter.add(u, True)
            return {"records": hit["records"], "extra": {}}
        mine = Meter()
        got = extract.process(inp, source="gold", model=model,
                              call=lambda p, m, tools: (lambda r: (mine.add(r[1], False), r[0])[1])(call(p, m)))
        store.write_json(key, {"records": got["records"], "uses": [{"cost": mine.cost, "seconds": mine.seconds,
                                                                     "tokens_in": mine.tokens_in, "tokens_out": mine.tokens_out}]})
        meter.add({"cost": mine.cost, "seconds": mine.seconds, "tokens_in": mine.tokens_in, "tokens_out": mine.tokens_out}, False)
        with _lock:
            meter.calls += mine.calls - 1
        return {"records": got["records"], "extra": {}}
    page = {"url": inp["url"], "text": text}
    rows: list[tuple[dict, dict | None, dict | None]] = []
    if approach == "B":
        ans = {t: ((ask(t, "B", model, page, meter, call) or {}).get("routes") or []) for t in TOPICS}
        rows, extra["named_by_one_agent_only"] = join_by_name(ans)
    elif approach == "C":
        listed = (ask("routes", "C", model, page, meter, call) or {}).get("routes") or []
        names = [r["value"] for r in listed]
        ans = {t: {norm(r["name"]): r for r in ((ask(t, "C", model, {**page, "routes": names}, meter, call) or {})
                                                .get("routes") or [])} for t in TOPICS} if names else {t: {} for t in TOPICS}
        rows = [(r, ans["grades"].get(norm(r["value"])), ans["sizes"].get(norm(r["value"]))) for r in listed]
    elif approach == "D":
        shown, lines = numbered(text)
        cut = ask("splitter", "D", model, {"url": inp["url"], "text": shown}, meter, call) or {"routes": [], "shared": []}
        shared = pick(lines, cut.get("shared"))
        covered = {i for r in cut["routes"] for a, b in r["lines"] for i in range(a, b + 1)}
        extra["routes_found"] = len(cut["routes"])
        extra["lines_in_two_routes"] = sum(1 for i in covered if sum(1 for r in cut["routes"] for a, b in r["lines"] if a <= i <= b) > 1)
        for r in cut["routes"]:
            unit = {"url": inp["url"], "route": r["name"], "text": pick(lines, r["lines"]), "shared_text": shared}
            one = {t: (((ask(t, "D", model, unit, meter, call) or {}).get("routes") or [None])[0]) for t in TOPICS}
            rows.append(({"value": r["name"], "quote": r["name_quote"]}, one["grades"], one["sizes"]))
    records = [x for x in (record(ck, n, g, s) for n, g, s in rows) if x is not None]
    extra["quote_repairs"] = ck.repairs
    return {"records": records, "extra": extra}


# --- the run and its report ---------------------------------------------------------------

def sample() -> list[dict]:
    """Tuning-half pages only: every Costa Blanca and theCrag page (the only ones with
    several routes on a page), and the first few of each database source."""
    dev = set(store.read_json(f"{GOLD}/split.json")["dev"])
    items = [json.loads(x) for x in store.read_bytes(f"{GOLD}/items.jsonl").decode().splitlines() if x.strip()]
    out, seen = [], {}
    for it in items:
        src = it.get("source")
        if it["id"] in dev and seen.get(src, 0) < PER_SOURCE.get(src, 0):
            seen[src] = seen.get(src, 0) + 1
            out.append(it)
    return out


METRICS = ("name", "grade", "grade_parts", "length", "heights", "pitches", "pitch_grade")


def summarise(scored: list[dict]) -> dict:
    """Mean of each mark over the pages, plus the totals of invented values and extra routes."""
    if not scored:
        return {}
    out = {m: round(sum(s[m] for s in scored) / len(scored), 3) for m in METRICS}
    out["pages"] = len(scored)
    out["invented"] = sum(s["invented"] for s in scored)
    out["extra_routes"] = sum(s["spurious_routes"] for s in scored)
    return out


def run(models: list[str], approaches: list[str], workers: int = 4, call=raw_call, items=None) -> dict:
    items = sample() if items is None else items
    sc = _scorer()
    results, stopped = {}, None
    for model in models:
        for ap in approaches:
            meter, rows, errs = Meter(), [], []

            def one(it, ap=ap, model=model, meter=meter):
                got = run_page(ap, model, it, meter, call)
                m = sc.score(it["expected"], {"records": got["records"]})
                return {"id": it["id"], "source": it.get("source"), "routes": len(it["expected"]["routes"]),
                        **{k: v for k, v in m.items() if not isinstance(v, bool)}, "extra": got["extra"]}
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [(it, pool.submit(one, it)) for it in items]
                for it, f in futs:
                    try:
                        rows.append(f.result())
                    except agents.UsageLimitError as e:
                        stopped = str(e)
                    except Exception as e:  # noqa: BLE001  one page failing must not lose the run
                        errs.append(f"{it['id']}: {type(e).__name__}: {str(e)[:160]}")
            groups = {"all": rows, "one route on the page": [r for r in rows if r["routes"] == 1],
                      "several routes on the page": [r for r in rows if r["routes"] > 1]}
            for src in sorted({r["source"] for r in rows}):
                groups[f"source {src}"] = [r for r in rows if r["source"] == src]
            results[f"{ap}/{model}"] = {
                "approach": ap, "model": model, "pages_done": len(rows), "pages": len(items), "errors": errs,
                "usage": meter.view(), "marks": {k: summarise(v) for k, v in groups.items()},
                "one_agent_only": sum(r["extra"].get("named_by_one_agent_only", 0) for r in rows),
                "quote_repairs": sum(r["extra"].get("quote_repairs", 0) for r in rows), "rows": rows}
            store.write_json(f"{OUT}/results.json", {"stopped": stopped, "results": results})
            if stopped:
                return {"stopped": stopped, "results": results}
    return {"stopped": None, "results": results}


NAMES = {"A": "A one agent", "B": "B topic agents, joined by name", "C": "C routes list, then topic agents",
         "D": "D page splitter, then one route at a time"}


def report(res: dict) -> str:
    out = ["# Baseline: four ways to read routes off a page", "",
           "Tuning half only. Marks are the extraction scorer's, averaged over pages; "
           "\"invented\" and \"extra routes\" are totals.", ""]
    if res.get("stopped"):
        out += [f"**Stopped early: {res['stopped']}**", ""]
    for group in ("all", "one route on the page", "several routes on the page"):
        out += [f"## Pages: {group}", "",
                "| approach | model | pages | " + " | ".join(METRICS) + " | invented | extra routes |",
                "|---|---|---|" + "---|" * (len(METRICS) + 2)]
        for r in res["results"].values():
            m = r["marks"].get(group) or {}
            if m:
                out.append(f"| {NAMES[r['approach']]} | {r['model']} | {m['pages']} | "
                           + " | ".join(f"{m[k]:.2f}" for k in METRICS) + f" | {m['invented']:g} | {m['extra_routes']:g} |")
        out.append("")
    out += ["## What it cost", "", "| approach | model | pages done | calls | tokens in | tokens out | cost (USD, as the CLI reports) | model seconds | routes named by one topic agent only | quote repairs | failed pages |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["results"].values():
        u = r["usage"]
        out.append(f"| {NAMES[r['approach']]} | {r['model']} | {r['pages_done']}/{r['pages']} | {u['calls']} | {u['tokens_in']} | "
                   f"{u['tokens_out']} | {u['cost_usd']:.2f} | {u['seconds']:.0f} | {r['one_agent_only']} | {r['quote_repairs']} | {len(r['errors'])} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="haiku,sonnet")
    ap.add_argument("--approaches", default="A,B,C,D")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    res = run(a.models.split(","), a.approaches.split(","), a.workers)
    store.write_bytes(f"{OUT}/report.md", report(res).encode())
    print(report(res))

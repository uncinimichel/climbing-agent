"""Reading a page: seven topics, one call (decided 2026-12-27).

One reader is sent the cleaned page text once and answers seven separate jobs, one per
kind of fact, naming the routes itself in each:

    description   which routes the page describes, their crag and sector, the page's own
                  description, first ascent and history, rock type, kind of climbing,
                  access, link-ups; names only listed
    grades        route and pitch grades, as printed, with their parts
    sizes         length, heights, pitch count, pitch lengths
    descent       ways down, abseils, rope length, stations (zero tolerance)
    approach      approach and parking; the approach difficulty in words and the boat
                  flag (2026-12-12)
    protection    how the route is protected, the belays, fixed gear, gear to carry
    conditions    aspect, sun, wind, tide, seepage, season and the hazards the page names
                  (added 2026-12-05); flags stated in words (tidal, seepage, polished,
                  loose, grass ledges, traverse), added 2026-12-12

Each topic is still its own agent folder: its rules, schema, gold, scorer and pass marks
are its own, and it is scored alone. Only the call is shared (agents.run_together), because
sending every page seven times was 94% of the tokens (measured 2026-12-18). A topic given
another model on the Rules screen is read in a call of its own. Code joins the answers by
route name and then runs exactly the checks in research/stages/extract.py (every quote in
the page, the descent rule).

    process(inp, source=..., topics=...)   the extract stage's reader
    evaluate(topic, split)                 one topic's eval gate, on its own facts only

A topic is always scored on the answer of the whole shared call, never on a prompt of its
own: what is tested is what Extract runs. The same page is read once for all seven tests
(the replies are kept under _cache/page-reader/, by prompt and model).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor

from research.core import agents, models, store, trace
from research.core.schemas import SchemaError
from research.stages import extract

CALL = None
TOPICS = ("description", "grades", "sizes", "descent", "approach", "protection", "conditions")
# what each topic contributes to a route (keys of the joined route draft)
OWNS = {
    "description": ("link_up", "crag", "sector", "first_ascent", "history", "rock_type", "climbing_type", "description",
                    "access_text", "restriction_text", "pictures"),
    "grades": ("grade",),
    "sizes": ("length", "heights", "pitch_count"),
    "descent": ("descent", "retreat", "abseils_on_route"),
    "approach": ("approach", "parking", "flags"),
    "protection": ("gear", "protection"),
    "conditions": ("conditions", "flags"),
}
# owned by more than one agent: their lists are joined, never one put in place of another
SHARED_LISTS = ("flags",)
PITCH_OWNS = {"description": ("description", "pictures"), "grades": ("grade",), "sizes": ("length",)}
EMPTY = {"link_up": None, "crag": None, "sector": None, "grade": None, "length": None, "heights": None,
         "pitch_count": None, "gear": None, "protection": None, "conditions": None, "approach": None, "parking": None, "descent": None,
         "access_text": None, "restriction_text": None, "first_ascent": None, "history": None, "rock_type": None,
         "climbing_type": None, "description": None, "pictures": [], "retreat": [], "abseils_on_route": [], "flags": []}


def norm(name) -> str:
    return extract.loose(name)


def join(answers: dict[str, dict]) -> tuple[list[dict], dict]:
    """Topic answers -> one draft per route, joined on the route name.
    Returns (routes, report): the report says which agents named each route, so a route
    only one agent saw is visible instead of silently thin."""
    by: dict[str, dict] = {}
    seen: dict[str, list[str]] = {}
    # the names each agent gave: two names one agent lists side by side are two routes,
    # however alike ("Voie A" and the link-up "Voie A - Voie B")
    lists = [{norm(r["name"]) for r in (answers.get(t) or {}).get("routes") or []} for t in TOPICS]

    def apart(a: str, b: str) -> bool:
        return any(a in names and b in names for names in lists)
    for topic in TOPICS:
        for r in (answers.get(topic) or {}).get("routes") or []:
            k = norm(r["name"])
            if not k:
                continue
            if k not in by:
                # another agent may have named this route with or without its place
                # ("Doorpost on Bosigran", "Bosigran - Doorpost", "Doorpost"): the same route
                k = next((e for e in by if not apart(e, k) and extract.same_name(by[e]["name"]["value"], r["name"])), k)
            route = by.setdefault(k, {**EMPTY, "pictures": [], "flags": [], "name": {"value": r["name"], "quote": r["name_quote"]},
                                      "_pitches": {}})
            seen.setdefault(k, []).append(topic)
            if len(norm(r["name"])) < len(norm(route["name"]["value"])):
                # the shortest spelling is the route's own name; the longer ones add the place
                route["name"] = {"value": r["name"], "quote": r["name_quote"]}
            for f in OWNS[topic]:
                if f in SHARED_LISTS:
                    route[f] = [*route[f], *(r.get(f) or [])]
                elif r.get(f) is not None and r.get(f) != []:
                    route[f] = r[f]
            for p in r.get("pitches") or []:
                pitch = route["_pitches"].setdefault(p["number"], {"number": p["number"], "length": None, "grade": None,
                                                                    "description": None, "pictures": []})
                for f in PITCH_OWNS.get(topic, ()):
                    if p.get(f) is not None and p.get(f) != []:
                        pitch[f] = p[f]
    routes = []
    for k, route in by.items():
        pitches = route.pop("_pitches")
        route["pitches"] = [pitches[n] for n in sorted(pitches)]
        routes.append(route)
    asked = [t for t in TOPICS if t in answers]
    report = {"routes": len(routes),
              "named_by": {by[k]["name"]["value"]: v for k, v in seen.items()},
              "not_named_by_all": sorted(by[k]["name"]["value"] for k, v in seen.items() if len(v) < len(asked))}
    return routes, report


def read(inp: dict, *, call=None, model: str | None = None, topics=TOPICS) -> tuple[dict, dict[str, str]]:
    """(answers by topic, failures by topic): one call for all topics on the same model."""
    calls: dict[str, list[str]] = {}
    for t in topics:
        calls.setdefault(model or agents.load(t)["config"]["model"], []).append(t)
    answers, failed = {}, {}

    def one(group):
        m, names = group
        try:
            return agents.run_together(names, inp, call=call, model=m)
        except agents.UsageLimitError:
            raise
        except (agents.AgentError, SchemaError) as e:
            return {}, {t: str(e)[:300] for t in names}
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        for got, bad in pool.map(trace.in_context(one), calls.items()):
            answers.update(got)
            failed.update(bad)
    return {t: answers[t] for t in topics if t in answers}, failed


def process(inp: dict, *, source: str, call=None, model: str | None = None, topics=TOPICS) -> dict:
    """Read one page and keep what the text supports. Every page is read by the same shared
    call; `topics` says whose answers are kept. Returns records, drafts, names_only,
    language, repairs, notes, descent_rejected and "topics": who named what and which
    topic failed."""
    call = call or CALL
    answers, failed = read(inp, call=call, model=model)
    answers = {t: a for t, a in answers.items() if t in topics}
    failed = {t: e for t, e in failed.items() if t in topics}
    if not answers:
        raise agents.AgentError("every topic failed: " + "; ".join(f"{t}: {e}" for t, e in failed.items()))
    desc = answers.get("description") or {}
    lang = desc.get("language") or inp.get("language_hint") or "und"

    def checked(answers):
        routes, report = join(answers)
        ck = extract.Checker(inp["text"], inp["capture"], [p["picture"] for p in inp["pictures"]],
                             {p["picture"]: p.get("caption") for p in inp["pictures"]})
        records, kept, rejected = [], [], []
        for r in routes:
            try:
                rec, problems = extract.to_native(r, ck, source=source, url=inp["url"], language=lang)
            except SchemaError as err:
                ck.fail(r["name"]["value"], f"record not schema-valid, dropped: {str(err)[:120]}")
                continue
            if rec is None:
                continue
            records.append(rec)
            kept.append(r)
            if problems:
                rejected.append({"route": rec["name"]["value"], "problems": problems})
        return records, kept, rejected, ck, report
    records, kept, rejected, ck, report = checked(answers)
    retry = None
    if rejected and "descent" in answers:
        # One descent fact that is not word for word on the page makes the code throw the
        # route's whole descent away (the descent rule). A small model sometimes miscopies
        # a word, so the page is read once more for the descent alone; the second answer goes
        # through exactly the same checks and is kept only when fewer descents are lost.
        again, _ = read(inp, call=call, model=model, topics=("descent",))
        retry = "first answer kept"
        if again:
            second = checked({**answers, **again})
            if len(second[2]) < len(rejected):
                records, kept, rejected, ck, report = second
                retry = "second answer kept"
    names = []
    for n in desc.get("names_only") or []:
        if ck.found(n["quote"], f"names_only {n['value']}") and extract.loose(n["value"]) in extract.loose(n["quote"]):
            names.append({"name": n["value"], "quote": extract.ws(n["quote"])})
    return {"records": records, "drafts": kept, "names_only": names, "language": lang, "repairs": ck.repairs,
            "notes": ck.notes, "descent_rejected": rejected, "topics": {**report, "failed": failed, "asked": list(topics), "descent_read_again": retry}}


def kept(call):
    """`call`, with every reply kept on disk by prompt and model: the seven topics are
    scored on the same pages, so a page is read once, and a test stopped by the usage limit
    carries on where it stopped. Any change to the rules is a new prompt, so a new read."""
    def cached(prompt, model, tools):
        key = hashlib.sha256(json.dumps([models.label(model), tools, prompt]).encode()).hexdigest()[:32]
        k = f"_cache/page-reader/{key}.json"
        if store.exists(k):
            return store.read_json(k)["text"]
        text = call(prompt, model, tools)
        store.write_json(k, {"text": text}, overwrite=True)
        return text
    return cached


def evaluate(topic: str, split: str = "test", *, call=None, model: str | None = None) -> dict:
    """The eval gate of ONE topic: the shared call reads each gold page, this topic's answer
    goes through the same checks, and its own scorer compares only its own facts."""
    from research.core import evalkit
    if topic not in TOPICS:
        raise LookupError(f"no topic agent {topic!r}")
    a = agents.load(topic)
    spec = importlib.util.spec_from_file_location(f"{topic}_scorer", a["dir"] / "scorer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    call = kept(call or CALL or agents.claude_call)

    def fn(inp):
        return process(inp, source="gold", call=call, model=model, topics=(topic,))
    return evalkit.run_eval(topic, mod.score, split=split, fn=fn, model=model, call=call)

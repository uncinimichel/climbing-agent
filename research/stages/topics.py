"""Reading a page with independent topic agents (decided 2026-12-04).

Seven small agents each read the
same cleaned page text for ONE kind of fact and name the routes themselves:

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

They do not depend on each other: none sees another's answer, any one can be run, tuned,
scored and replaced alone. Code joins their answers by route name and then runs exactly
the checks in research/stages/extract.py (every quote in the page, the descent rule).

    process(inp, source=..., topics=...)   the extract stage's reader
    evaluate(topic, split)                 one agent's eval gate, on its own facts only

The baseline behind the choice (an experiment on 37 tuning-half pages, 2026-12-04):
this design matched one agent reading everything on both models and cost about the same on
the cheaper one; a routes-list step and a page splitter were no better and cost more.
"""
from __future__ import annotations

import importlib.util
from concurrent.futures import ThreadPoolExecutor

from research.core import agents
from research.core.schemas import SchemaError
from research.stages import extract

CALL = None
TOPICS = ("description", "grades", "sizes", "descent", "approach", "protection", "conditions")
WORKERS = 7
# what each agent contributes to a route (keys of the joined route draft)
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


def process(inp: dict, *, source: str, call=None, model: str | None = None, topics=TOPICS) -> dict:
    """Run the topic agents on one page and keep what the text supports. Returns records,
    drafts, names_only, language, repairs, notes, descent_rejected and "topics": who named
    what and which agent failed."""
    call = call or CALL
    failed: dict[str, str] = {}

    def one(topic):
        try:
            return topic, agents.run_agent(topic, inp, call=call, model=model)
        except agents.UsageLimitError:
            raise
        except (agents.AgentError, SchemaError) as e:
            failed[topic] = str(e)[:300]
            return topic, None
    with ThreadPoolExecutor(max_workers=min(WORKERS, len(topics))) as pool:
        answers = {t: a for t, a in pool.map(one, topics) if a is not None}
    if not answers:
        raise agents.AgentError("every topic agent failed: " + "; ".join(f"{t}: {e}" for t, e in failed.items()))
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
        # a word, so the descent agent reads the page once more; its second answer goes
        # through exactly the same checks and is kept only when fewer descents are lost.
        topic, again = one("descent")
        retry = "first answer kept"
        if again is not None:
            second = checked({**answers, "descent": again})
            if len(second[2]) < len(rejected):
                records, kept, rejected, ck, report = second
                retry = "second answer kept"
    names = []
    for n in desc.get("names_only") or []:
        if ck.found(n["quote"], f"names_only {n['value']}") and extract.loose(n["value"]) in extract.loose(n["quote"]):
            names.append({"name": n["value"], "quote": extract.ws(n["quote"])})
    return {"records": records, "drafts": kept, "names_only": names, "language": lang, "repairs": ck.repairs,
            "notes": ck.notes, "descent_rejected": rejected, "topics": {**report, "failed": failed, "asked": list(topics), "descent_read_again": retry}}


def evaluate(topic: str, split: str = "test", *, call=None, model: str | None = None) -> dict:
    """The eval gate of ONE topic agent: it alone reads each gold page, its answer goes
    through the same checks, and its own scorer compares only its own facts."""
    from research.core import evalkit
    if topic not in TOPICS:
        raise LookupError(f"no topic agent {topic!r}")
    a = agents.load(topic)
    spec = importlib.util.spec_from_file_location(f"{topic}_scorer", a["dir"] / "scorer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def fn(inp):
        return process(inp, source="gold", call=call, model=model, topics=(topic,))
    return evalkit.run_eval(topic, mod.score, split=split, fn=fn, model=model, call=call or CALL or agents.claude_call)

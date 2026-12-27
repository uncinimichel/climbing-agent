"""Route search: find the pages about one route, under every name it goes by.

Measured on twelve routes (README, "Six routes outside the Dolomites, and where the recipe
can stop"): one search of a meaning-matching index with 100 results plus three Google
queries reaches most of the sites any method reached; more query rounds only pay where the
first pass already found many sites.

    first pass   a small model writes ten index queries and three Google queries from the
                 route's names (its own, the other names a person accepted), the crag's
                 names and the place; ten results a query
    more rounds  only when the first pass found MORE_AT sites or more: the model sees what
                 was found and writes more queries
    keep         everything is stored; a small model says of each result, from its title,
                 address and line of text: route / mentions / other / unclear
    leads        only pages judged "route" become leads of the research, each carrying the
                 route it was found for. A page that only mentions the route is stored and
                 never becomes a lead here (review, 2026-12-10: those are where another
                 route's descent would come from).

Every page keeps the route it was found under, the query and the index that returned it,
and whether its site is one the app cannot read itself (so its use can be checked against
the permission held).

    routesearch.plan   what a run would search and roughly cost
    routesearch.run    run it for some routes, within a cost limit
    routesearch.get    what is stored for one route

Files, under the research: routesearch/<route id with -- for />/queries.json, index-<n>.json,
google-<n>.json, verdicts.json, result.json. A stored search is never repeated.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from research import search
from research.core import agents, ids, lineage, progress, store
from research.core.actions import action

SMALL = "haiku"        # checked 2026-12-10: of 40 results it dropped that Sonnet then read in full, none was about the route
FIRST_QUERIES = 10     # ten 10-result queries find as many sites as one 100-result query (164 against 152 on six routes) for under half the price
FIRST_RESULTS = 10
GOOGLE_QUERIES = 3
GOOGLE_RESULTS = 20
MORE_AT = 25           # sites found by the first pass at which more rounds pay
MORE_QUERIES = 8
MORE_RESULTS = 25
CHUNK = 40
INDEX_COST = 0.04      # dollars for the first pass: ten 10-result queries on the cheapest search type, as measured
MORE_COST = 0.02       # dollars for one 25-result index query, as measured
VERSION = 3            # of the query prompt: a route searched under an older one is searched again; stored searches are kept and pooled
CALL = None            # tests: (prompt, model, tools) -> text
INDEX = None           # tests: (query, results) -> ([pages], cost)
GOOGLE = None          # tests: (query, lang, results, ctx) -> [pages] or None when no Google service is ready
RID = {"research_id": {"type": "string"}}

P_QUERIES = """Write web searches that find every page about one climbing route.

Route: {name}
Also called: {others}
On: {crag} (also written: {crag_others})
Place: {place}
Languages climbers there write in: {languages}

Reply with one JSON object only:
{{"index": ["{first} searches, each written as the heading or first line of a page about this route, with the route's own name and the peak: vary the route's names, the languages and the kind of page (route description, topo, trip report, forum thread, guide's page, video, guidebook)"],
  "google": [{{"query": "...", "lang": "it"}}, ... exactly {n} queries]}}
Each Google query puts the route's own name in double quotes, with the peak's name (not in
quotes) as that language writes it, in one of the languages listed above and no other. When
the route's own name is one or two everyday words, or the name of a place, a song or a film
("Kraken", "Girona", "Orange Blossom Special"), add that language's word for climbing
(climbing, arrampicata, escalade, Klettern, escalada) so the results are about the climb. A listed name may be a catalogue title such as
"Face SSW - Voie Delenda Carthago (Bruno Bertoldi)": quote only the route's own name inside
it ("Delenda Carthago"), never the whole title, the face, the word for route or the first
ascensionist. Do not add a name that is not inside the names given. The {n} queries must
differ from each other: another of the route's names where it has one, else another
language's name for the peak.
"""

P_MORE = """Pages found so far about the climbing route "{name}" ({others}) on {crag}, {place}:

{titles}

Write {n} more web searches that would find pages about this route that are NOT in this list:
other kinds of page (trip report, forum thread, guide's page, video, guidebook, club report),
other languages ({languages}), the other names. Each is written as the heading or first line
of the page wanted. Reply with one JSON array of strings only.
"""

P_JUDGE = """Search results for one climbing route. Say what each is, from its title, address and line
of text only.

Route: {name}   also called: {others}
On: {crag}, {place}

  route     the page is about this route (a description, topo, trip report, logbook page, thread, video)
  mentions  the page is about the peak, the area or other routes and names this route
  other     the page is not about this route (another route, another place, another meaning of the words)
  unclear   cannot tell from what is given

Reply with one JSON array only, one entry per result, in order: [{{"n": 1, "v": "route"}}]

{rows}
"""


def _slug(route_id: str) -> str:
    return route_id.replace("/", "--")


def _base(rid: str, route_id: str) -> str:
    return f"{ids.research_prefix(rid)}/routesearch/{_slug(route_id)}"


def site_of(url: str) -> str:
    return re.sub(r"^(www|m)\.", "", (urlparse(url).hostname or "").lower())


def _json(text: str, opener: str):
    closer = "]" if opener == "[" else "}"
    i, j = text.find(opener), text.rfind(closer)
    if i < 0 or j <= i:
        raise ValueError("no JSON in the model's reply")
    body = text[i:j + 1]
    try:
        return json.loads(body)
    except json.JSONDecodeError:   # a comma before a closing bracket (seen at Ifach 2026-12-10, it stopped the run)
        return json.loads(re.sub(r",(\s*[\]}])", r"\1", body))


def _call(prompt: str) -> str:
    return (CALL or agents.claude_call)(prompt, SMALL, [])


def _index(query: str, results: int):
    if INDEX:
        return INDEX(query, results)
    body = {"query": query, "numResults": results, "contents": {"highlights": {"numSentences": 1, "highlightsPerUrl": 1}}}
    if results <= 10:
        body["type"] = "lite"   # Exa's cheapest type: $0.004 for ten results (its pricing page, read 2026-12-10)
    return search.exa_call("search", body)


def google_backend() -> str | None:
    """The Google service to use: Serper when it has a key (cheapest), else SerpAPI, else none."""
    return "serper" if search.ready("serper") else "serpapi" if search.ready("serpapi") else None


def _google(query: str, lang: str, results: int, ctx: dict):
    if GOOGLE:
        return GOOGLE(query, lang, results, ctx)
    backend = google_backend()
    if not backend:
        return None
    return search.search(query, lang=lang, num=results, backend=backend, research_id=ctx["rid"], run=ctx["run"], actor=ctx["actor"])


def _once(key: str, make):
    if store.exists(key):
        return store.read_json(key)
    doc = make()
    store.write_json(key, doc)
    return doc


def context(rid: str, crag: dict, route: dict) -> dict:
    brief = store.read_json(f"{ids.research_prefix(rid)}/brief.json")
    return {"name": route["name"], "others": ", ".join(route.get("other_names") or []) or "no other name known",
            "crag": crag["name"], "crag_others": ", ".join(crag.get("other_names") or []) or "none",
            "place": brief["place"].get("name") or brief["place"].get("query"),
            "languages": ", ".join(brief.get("languages") or ["en"])}


def _pool(docs: list[dict]) -> list[dict]:
    """One row per address, with every query and index that returned it."""
    out: dict[str, dict] = {}
    for d in docs:
        for pg in d.get("pages") or []:
            if not pg.get("url"):
                continue
            row = out.setdefault(ids.normalise_url(pg["url"]), {"url": pg["url"], "title": pg.get("title") or "",
                                                                 "snippet": pg.get("snippet") or "", "found_by": []})
            if not row["snippet"] and pg.get("snippet"):
                row["snippet"] = pg["snippet"]
            via = {"index": d["index"], "query": d["query"]}
            if via not in row["found_by"]:
                row["found_by"].append(via)
    return list(out.values())


def _judge(base: str, c: dict, rows: list[dict]) -> dict:
    key = f"{base}/verdicts.json"
    done = store.read_json(key) if store.exists(key) else {}
    todo = [r for r in rows if r["url"] not in done]
    for i in range(0, len(todo), CHUNK):
        chunk = todo[i:i + CHUNK]
        text = "\n".join(f"{n}. {r['title'][:110]} | {r['url']} | {r['snippet'][:160]}" for n, r in enumerate(chunk, 1))
        try:
            got = _json(_call(P_JUDGE.format(rows=text, **c)), "[")
        except Exception:
            continue   # left unjudged: read again on the next run, never guessed
        for v in got:
            if isinstance(v, dict) and isinstance(v.get("n"), int) and 1 <= v["n"] <= len(chunk) and v.get("v") in ("route", "mentions", "other", "unclear"):
                done[chunk[v["n"] - 1]["url"]] = v["v"]
        store.write_json(key, done)
    return done


CLIMBING = {"en": "climbing", "it": "arrampicata", "fr": "escalade", "de": "Klettern", "es": "escalada"}


def google_queries(written: list, languages: list[str], crag: str, n: int) -> list[dict]:
    """The Google queries to spend: those the model wrote, without repeats and without a
    language the research does not use; a slot left empty is filled with the first query's
    quoted name, the crag and the word for climbing. Seen at Fair Head 2026-12-10: the same
    query run three times for one route, and a German query in an English-only research."""
    langs = languages or ["en"]
    out, seen = [], set()

    def add(query: str, lang: str):
        key = " ".join(query.lower().split())
        if key and key not in seen and len(out) < n:
            seen.add(key)
            out.append({"query": query, "lang": lang})
    for g in written or []:
        if isinstance(g, dict) and g.get("query") and (g.get("lang") or langs[0]) in langs:
            add(str(g["query"]), str(g.get("lang") or langs[0]))
    quoted = next((m.group(0) for g in written or [] if isinstance(g, dict) for m in [re.search(r'"[^"]+"', str(g.get("query") or ""))] if m), None)
    if quoted:
        for lang in langs:
            add(f"{quoted} {crag} {CLIMBING.get(lang, 'climbing')}", lang)
    return out


def find(rid: str, crag: dict, route: dict, ctx: dict, *, more: str = "auto", budget: float | None = None) -> dict:
    """Run the recipe for one route and store everything. Returns the result document.
    Every search ever stored for the route is pooled, whatever version of the queries wrote
    it; only searches not yet stored are run."""
    base = _base(rid, route["id"])
    c = context(rid, crag, route)
    q = _once(f"{base}/queries-v{VERSION}.json", lambda: _json(_call(P_QUERIES.format(n=GOOGLE_QUERIES, first=FIRST_QUERIES, **c)), "{"))
    cost, notes, index_ok = 0.0, [], True

    def index_doc(key: str, query: str, results: int) -> float:
        if store.exists(key):
            return 0.0
        pages, spent = _index(query, results)
        store.write_json(key, {"index": "exa", "query": query, "pages": pages, "cost": spent})
        return spent

    if not store.exists(f"{base}/index-0.json"):   # a route first searched with one 100-result query keeps that as its first pass
        for n, query in enumerate([str(x) for x in q.get("index") or []][:FIRST_QUERIES]):
            try:
                cost += index_doc(f"{base}/first-v{VERSION}-{n}.json", query, FIRST_RESULTS)
            except Exception as e:   # no credit or no key: the route is still searched on Google, and searched again here later
                notes.append(f"index queries not run: {type(e).__name__}: {e}")
                index_ok = False
                break
    for n, g in enumerate(google_queries(q.get("google"), [x.strip() for x in c["languages"].split(",")], crag["name"], GOOGLE_QUERIES)):
        key = f"{base}/google-v{VERSION}-{n}.json"
        if store.exists(key):
            continue
        try:
            pages = _google(str(g["query"]), str(g.get("lang") or "en"), GOOGLE_RESULTS, ctx)
        except Exception as e:   # a spent quota stops Google for this route, not the route
            notes.append(f"Google query not run: {type(e).__name__}: {e}")
            break
        if pages is None:
            notes.append("no Google service has a key: the Google queries were not run")
            break
        store.write_json(key, {"index": "google", "query": g["query"], "lang": g.get("lang"), "pages": pages})

    def stored() -> list[dict]:
        return [store.read_json(k) for k in sorted(store.list_keys(base)) if re.search(r"/(index|first|google)-[v0-9-]+\.json$", k)]

    rows = _pool(stored())
    verdicts = _judge(base, c, rows)
    sites = {site_of(r["url"]) for r in rows if verdicts.get(r["url"]) == "route"}
    mk = f"{base}/queries-more.json"
    wants_more = not store.exists(mk) and (more == "always" or (more == "auto" and len(sites) >= MORE_AT))
    wants_more = wants_more and index_ok
    if wants_more and budget is not None and cost + MORE_QUERIES * MORE_COST > budget:
        notes.append(f"more rounds not run: they would pass the cost limit (about ${MORE_QUERIES * MORE_COST:.2f} more)")
        wants_more = False
    if wants_more:
        titles = "\n".join(f"- {r['title'][:90]} ({site_of(r['url'])})" for r in rows if verdicts.get(r["url"]) == "route")[:6000]
        mq = _once(mk, lambda: {"queries": [str(x) for x in _json(_call(P_MORE.format(n=MORE_QUERIES, titles=titles, **c)), "[")][:MORE_QUERIES]})
        for n, query in enumerate(mq["queries"], 1):
            cost += index_doc(f"{base}/index-{n}.json", query, MORE_RESULTS)
        rows = _pool(stored())
        verdicts = _judge(base, c, rows)
    for r in rows:
        r["verdict"] = verdicts.get(r["url"])
        r["site"] = site_of(r["url"])
        # whether the app may and can read the site itself: looked up only for pages kept
        r["permission"] = search.site_permission(r["url"]).get("status") if r["verdict"] == "route" else None
    if not any(r["verdict"] == "route" for r in rows):   # seen at Ifach: "El Navigante" (it is El Navegante) found nothing, silently
        notes.append("no page about the route under the names searched: the name may be misspelt or written another way on the web (see the names screen)")
    total = round(sum(d.get("cost") or 0 for d in stored()), 4)
    doc = {"research_id": rid, "version": VERSION, "route": route["id"], "name": route["name"], "names_searched": [route["name"], *(route.get("other_names") or [])],
           "at": lineage.now(), "complete": index_ok, "rounds": 2 if store.exists(mk) else 1, "cost": total, "cost_this_run": round(cost, 4), "notes": notes,
           "counts": {v: sum(1 for r in rows if r["verdict"] == v) for v in ("route", "mentions", "unclear", "other", None)},
           "sites_about_the_route": len({r["site"] for r in rows if r["verdict"] == "route"}), "pages": rows}
    doc["counts"]["not_judged"] = doc["counts"].pop(None)
    store.write_json(f"{base}/result.json", doc)
    return doc


def _to_leads(actor, rid: str, route: dict, doc: dict) -> int:
    from research.stages import survey
    new = 0
    for r in doc["pages"]:
        if r["verdict"] != "route":
            continue
        via = {"backend": r["found_by"][0]["index"], "query": r["found_by"][0]["query"], "template": "routesearch"}
        got = survey.add_lead(actor, rid, "search_result", (r["title"] or r["url"])[:300], url=r["url"], route=route["id"], found_via=via,
                              notes=f"route search for {route['name']} (judged about the route from its title and line of text): {r['snippet'][:200]}")
        new += got["outcome"] == "new"
    return new


def _searched(rid: str, route_id: str) -> bool:
    k = f"{_base(rid, route_id)}/result.json"
    if not store.exists(k):
        return False
    d = store.read_json(k)
    return d.get("version") == VERSION and d.get("complete", True)


def _google_done(rid: str, route_id: str) -> bool:
    k = f"{_base(rid, route_id)}/result.json"
    return store.exists(k) and store.read_json(k).get("version") == VERSION


def _routes(rid: str, route_ids: list[str] | None) -> list[tuple[dict, dict]]:
    p = ids.research_prefix(rid)
    if not route_ids and store.exists(f"{p}/brief.json") and not store.exists(f"{p}/roster.json"):
        return []        # no route list yet: no route is flagged for a search
    crags = store.read_json(f"{p}/roster.json")["crags"]
    pairs = [(c, r) for c in crags for r in c.get("routes") or []]
    if route_ids:
        by = {r["id"]: (c, r) for c, r in pairs}
        missing = [x for x in route_ids if x not in by]
        if missing:
            raise LookupError(f"not in the route list: {', '.join(missing)}")
        return [by[x] for x in route_ids]
    return [(c, r) for c, r in pairs if r.get("search")]


@action("routesearch.plan", stage="capture", summary="What a route search would run and roughly cost: routes to search, routes already searched, the Google service in use",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID, "route_ids": {"type": "array", "items": {"type": "string"}}}})
def plan(actor, research_id, route_ids=None):
    pairs = _routes(research_id, route_ids)
    done = [r["id"] for _, r in pairs if _searched(research_id, r["id"])]
    todo = len(pairs) - len(done)
    return {"research_id": research_id, "routes": len(pairs), "already_searched": len(done), "to_search": todo,
            "google_service": google_backend(), "google_queries": todo * GOOGLE_QUERIES,
            "index_ready": search.exa_ready(),
            "index_cost_first_pass": round(todo * INDEX_COST, 2),
            "index_cost_if_every_route_needs_more_rounds": round(todo * (INDEX_COST + MORE_QUERIES * MORE_COST), 2),
            "note": "more rounds run only for a route whose first pass found %d sites or more" % MORE_AT}


@action("routesearch.run", stage="capture", summary="Search for the pages about each route under all its names, keep everything, and add the pages judged about the route as leads",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID, "route_ids": {"type": "array", "items": {"type": "string"}},
                               "max_routes": {"type": "integer", "minimum": 1}, "max_cost": {"type": "number", "minimum": 0},
                               "more": {"enum": ["auto", "never", "always"]}}})
def run(actor, research_id, route_ids=None, max_routes=3, max_cost=1.0, more="auto"):
    rid = research_id
    pairs = [(c, r) for c, r in _routes(rid, route_ids) if not _searched(rid, r["id"])]
    waiting = []
    if not route_ids and not search.exa_ready():   # the index cannot run now: a route whose Google pass is stored has nothing to gain from another go
        waiting = [r["id"] for _, r in pairs if _google_done(rid, r["id"])]
        pairs = [(c, r) for c, r in pairs if r["id"] not in waiting]
    run_id = lineage.start_run(rid, "capture", actor, {"routesearch": True, "max_routes": max_routes, "max_cost": max_cost, "more": more})
    ctx = {"rid": rid, "run": run_id, "actor": actor}
    todo = pairs[:max_routes]
    try:
        return _run_routes(actor, rid, todo, pairs, waiting, run_id, ctx, max_cost, more)
    finally:
        progress.clear(rid, "routesearch")     # what it was doing is shown only while it runs


def _run_routes(actor, rid, todo, pairs, waiting, run_id, ctx, max_cost, more):
    out, spent, stopped, failed = [], 0.0, None, []
    for i, (crag, route) in enumerate(todo):
        progress.say(rid, "routesearch", f"Searching route {i + 1} of {len(todo)}: {route['name']}", done=i, total=len(todo),
                     detail=f"{crag['name']}; ${spent:.2f} spent so far")
        if spent + INDEX_COST > max_cost:
            stopped = f"cost limit reached: ${spent:.2f} of ${max_cost:.2f}"
            break
        try:
            doc = find(rid, crag, route, ctx, more=more, budget=max_cost - spent)
        except search.SearchBudgetError as e:
            stopped = f"search refused: {e}"
            break
        except Exception as e:   # one route that fails is reported, the routes already searched are not lost
            failed.append({"route": route["id"], "error": f"{type(e).__name__}: {e}"})
            continue
        spent += doc["cost_this_run"]
        out.append({"route": route["id"], "pages": len(doc["pages"]), "about_the_route": doc["counts"]["route"],
                    "sites": doc["sites_about_the_route"], "rounds": doc["rounds"], "cost": doc["cost"],
                    "new_leads": _to_leads(actor, rid, route, doc), "notes": doc["notes"]})
    try:   # routes with no page of their own: the pages that list them become leads of the place
        listed = listings(actor, rid) if out else None
    except Exception as e:
        listed = {"error": f"{type(e).__name__}: {e}"}
    return {"research_id": rid, "run": run_id, "searched": out, "listings": listed, "cost": round(spent, 4), "stopped": stopped, "failed": failed,
            "waiting_for_the_index": len(waiting),
            "left": max(0, len(pairs) - len(out))}


@action("routesearch.get", stage="capture", summary="What the route search stored for one route: every page, its verdict, what returned it",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "route_id"],
                "properties": {**RID, "route_id": {"type": "string"}}})
def get(actor, research_id, route_id):
    k = f"{_base(research_id, route_id)}/result.json"
    if not store.exists(k):
        raise LookupError(f"no route search stored for {route_id}")
    return store.read_json(k)


PERSONAL = re.compile(r"/user/|/users?/profile|profile\.php|showlist\.php|showlog\.php|/wishlist|/ticklist", re.I)


def listing_pages(rid: str) -> dict:
    """Pages that list routes which have no page of their own. Some routes exist on the web
    only as a line inside a crag's page (Kraken and Orange Blossom Special at Fair Head,
    2026-12-10: nothing of their own even on a search limited to the climbing databases).
    For every searched route with no page judged about it, the pages judged to mention it
    whose title or line of text writes one of its names; grouped by page."""
    from research.stages import names
    by_url: dict[str, dict] = {}
    for crag, route in _routes(rid, None):
        k = f"{_base(rid, route['id'])}/result.json"
        if not store.exists(k):
            continue
        d = store.read_json(k)
        if d["counts"]["route"]:
            continue
        called = [route["name"], *(route.get("other_names") or [])]
        for pg in d["pages"]:
            if PERSONAL.search(pg["url"]):   # one person's profile, wish list or logbook: not a page of the place
                continue
            if pg.get("verdict") != "mentions" or not any(names.match_text(names.core(n) or n, pg) for n in called):
                continue
            row = by_url.setdefault(pg["url"], {"url": pg["url"], "title": pg.get("title") or "", "site": site_of(pg["url"]),
                                                "found_by": pg["found_by"][0], "routes": []})
            row["routes"].append({"route": route["id"], "name": route["name"], "crag": crag["name"]})
    return by_url


@action("routesearch.listings", stage="capture",
        summary="For routes with no page of their own: add the pages that list them as leads of the place, saying which routes each lists",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": {**RID}})
def listings(actor, research_id):
    from research.stages import survey
    pages = listing_pages(research_id)
    new = 0
    for pg in sorted(pages.values(), key=lambda x: -len(x["routes"])):
        listed = ", ".join(r["name"] for r in pg["routes"][:12]) + (f" and {len(pg['routes']) - 12} more" if len(pg["routes"]) > 12 else "")
        via = {"backend": pg["found_by"]["index"], "query": pg["found_by"]["query"], "template": "routesearch-listing"}
        # a lead of the place, not of one route: the page is about many routes
        got = survey.add_lead(actor, research_id, "search_result", (pg["title"] or pg["url"])[:300], url=pg["url"], found_via=via,
                              notes=f"lists {len(pg['routes'])} route{'s' if len(pg['routes']) != 1 else ''} that the route search found no page of their own for: {listed}")
        new += got["outcome"] == "new"
    store.write_json(f"{ids.research_prefix(research_id)}/routesearch/listings.json",
                     {"research_id": research_id, "at": lineage.now(), "pages": list(pages.values())})
    without = {r["route"] for pg in pages.values() for r in pg["routes"]}
    return {"research_id": research_id, "pages": len(pages), "routes_listed": len(without), "new_leads": new}


def _listed_on(rid: str) -> dict[str, list[dict]]:
    k = f"{ids.research_prefix(rid)}/routesearch/listings.json"
    out: dict[str, list[dict]] = {}
    if store.exists(k):
        for pg in store.read_json(k)["pages"]:
            for r in pg["routes"]:
                out.setdefault(r["route"], []).append({"url": pg["url"], "title": pg["title"], "site": pg["site"]})
    return out


@action("routesearch.list", stage="capture", summary="Every route of a research with what its route search found (or that it has not been searched)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": {**RID}})
def list_(actor, research_id):
    rows, listed = [], _listed_on(research_id)
    for crag, route in _routes(research_id, None):
        k = f"{_base(research_id, route['id'])}/result.json"
        d = store.read_json(k) if store.exists(k) else None
        row = {"route": route["id"], "name": route["name"], "other_names": route.get("other_names") or [], "crag": crag["name"], "searched": bool(d),
               "listed_on": listed.get(route["id"], [])}
        if d:
            row.update(at=d["at"], counts=d["counts"], sites=d["sites_about_the_route"], rounds=d["rounds"], cost=d["cost"], notes=d["notes"])
        rows.append(row)
    return {"research_id": research_id, "routes": rows, "searched": sum(r["searched"] for r in rows),
            "google_service": google_backend(), "cost": round(sum(r.get("cost") or 0 for r in rows), 4)}

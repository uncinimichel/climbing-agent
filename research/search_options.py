"""Experiment: which way of searching returns the most pages about a climb?

Michel, 2026-12-09: at the start of the pipeline get everything that can be got, then let a
model discard; no mechanical fixing of route names. This harness runs several ways of
searching the same routes, pools what they return, lets a judge with no tools discard, and
scores each way against the pool. It is an experiment, not a stage: nothing it finds
becomes a lead, and the app's own stored searches are not touched (the baseline is read
before anything runs).

    PYTHONPATH=. agent/.venv/bin/python -m research.search_options routes [--options o1,o2,o3,o4]
    PYTHONPATH=. agent/.venv/bin/python -m research.search_options places
    PYTHONPATH=. agent/.venv/bin/python -m research.search_options score

Results: research-data/_experiments/search-options/<route slug>/<option>.json, pool.json,
and report.md. Every call's reply is written as soon as it returns, and a call already on
disk is not made again.
"""
from __future__ import annotations

from urllib.parse import urlparse

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor

from research import search
from research.core import agents, ids, lineage, store
from research.stages import sourcecheck as sc
from research import search_yield

OUT = "_experiments/search-options"
MODEL = "sonnet"
JUDGE_MODEL = "haiku"   # 2026-12-09: on 1,703 results Haiku dropped 1 of the 240 pages Sonnet kept as about the route
CALL = None          # tests replace this
WORKERS = 4
ROUTES = {
    "italy/veneto/tre-cime-di-lavaredo-2e80": ["tre-cime-di-lavaredo-cima-piccola/spigolo-giallo",
                                               "tre-cime-di-lavaredo-cima-grande/via-comici",
                                               "tre-cime-di-lavaredo-cima-ovest/voie-cassin"],
    "italy/trentino-alto-adige-sudtirol/passo-sella-bbbe": [
        "prima-torre-del-sella/face-ssw-voie-delenda-carthago-bruno-bertoldi", "seconda-torre-del-sella/diedro-gluck",
        "torri-del-sella/premiere-tour-de-sella-face-ssw-voie-icterus"]}
EXTRA_LANG = {"italy/veneto/tre-cime-di-lavaredo-2e80": ["sl"]}
LANG_NAMES = {"it": "Italian", "de": "German", "en": "English", "fr": "French", "sl": "Slovenian", "es": "Spanish"}
LENSES = {"descriptions": "route descriptions and topos (route database pages, guide sites, topo drawings and PDFs)",
          "reports": "trip reports and blog posts by people who climbed it",
          "logbooks": "logbook pages, ascent lists with comments, and forum threads",
          "clubs": "alpine club and mountain guide pages, magazine articles, and videos of the climb"}

HEAD = """You are looking for web pages about one climbing route, so that a climber could read
everything written about it.

Route, as one source lists it: {name}
On: {crag}
Place: {place}
"""
RULES = """
Report every page a search actually returned that is about this route: do not hold back
ones that look minor, a later step discards. Never invent or edit an address. Reply with one
JSON object only, no prose:

{{"names_searched": ["every route name you searched under"], "queries": ["each query you ran"],
  "pages": [{{"url": "https://...", "title": "...", "snippet": "what the result said, one line", "language": "it"}}]}}
"""
P_OPEN = HEAD + """
Use the WebSearch tool, at most {n} searches. The listed name may be one catalogue's title:
find out what climbers call the route, and search under every name it is known by, in every
language climbers of that area write in, and for every kind of page (descriptions, topos,
trip reports, logbooks, forum threads, club and guide pages, videos).
""" + RULES
P_NAMES = HEAD + """
Use the WebSearch tool, at most 2 searches, to find out every name this route is known by:
the short name climbers use, its names in other languages, and the first ascensionists'
names as used for it. The listed name may be one catalogue's title. Reply with one JSON
object only: {{"names": ["..."], "first_ascensionists": ["..."], "peak_names": ["the peak in each language"]}}
"""
P_LENS = HEAD + """Names it is known by: {names}
The peak is also written: {peaks}

Use the WebSearch tool, at most {n} searches, to find only this kind of page: {lens}.
Search under the different names and in the languages climbers of that area write in.
""" + RULES
P_LANG = HEAD + """
Use the WebSearch tool, at most {n} searches, writing every query in {language}, as a
climber who writes in {language} would: the route's and the peak's names as used in
{language} (the listed name may be one catalogue's title in another language), with the
words {language} climbers use for route descriptions, topos and trip reports.
""" + RULES
P_SITES = HEAD + """
These sites are known to hold climbing pages for this place: {sites}

Use the WebSearch tool, at most {n} searches, each limited to one or a few of those sites
(the tool's allowed_domains, or site: in the query), to find their pages about this route.
The listed name may be one catalogue's title: search under the name climbers would use,
and its names in other languages.
""" + RULES
P_QUERIES = HEAD + """
Write the {n} Google queries most likely to return, between them, the most different pages
about this route. The listed name may be one catalogue's title: use the name climbers would
use. Vary the language (those climbers of the area write in) and the wording. No quotes
around long phrases. Reply with one JSON array only: [{{"query": "...", "lang": "it"}}]
"""
P_JUDGE = """Search results that may be about one climbing route. For each, say what the title,
address and snippet show. Do not guess beyond them.

Route: {name}   also called: {names}
On: {crag} ({place})

Verdicts:
  route      the page is about this route (a description, topo, report, logbook, thread, video, photo page)
  mentions   a page about the peak, the area or several routes that covers this route among others
  other      about another route, another peak, or not about climbing here
  unclear    the title, address and snippet do not show which

Reply with one JSON array only, one entry per result, in order: [{{"n": 1, "verdict": "route"}}]

{rows}
"""


def _call(prompt: str, tools: list[str]) -> str:
    return (CALL or agents.claude_call)(prompt, MODEL, tools)


def _json(text: str, opener: str = "{"):
    try:
        return agents.parse(text)
    except (json.JSONDecodeError, IndexError):
        closer = "}" if opener == "{" else "]"
        m = re.search(re.escape(opener) + ".*" + re.escape(closer), text, re.S)
        return json.loads(m.group(0)) if m else ({} if opener == "{" else [])


def _slug(route_id: str) -> str:
    return route_id.replace("/", "--")


def _once(key: str, make):
    """A call already on disk is not made again; a failure is kept and shown, not retried silently."""
    if store.exists(key):
        return store.read_json(key)
    try:
        doc = make()
    except (agents.UsageLimitError, search.SearchBudgetError):
        raise
    except Exception as e:
        doc = {"error": f"{type(e).__name__}: {e}"[:300], "pages": []}
    store.write_json(key, doc)
    return doc


def _pages(doc: dict) -> dict:
    pages = [{"url": p["url"], "title": str(p.get("title") or ""), "snippet": str(p.get("snippet") or "")}
             for p in (doc.get("pages") or []) if isinstance(p, dict) and str(p.get("url", "")).startswith(("http://", "https://"))]
    return {"names_searched": [str(x) for x in doc.get("names_searched") or []],
            "queries": [str(x) for x in doc.get("queries") or []], "pages": pages}


# Routes outside the two test places, given by hand (no research holds them): the review asked
# whether the recipe carries to other regions and to routes few pages mention.
OUTSIDE = {
    "outside/slieve-lamagan--fm": {"name": "FM", "crag": "Slieve Lamagan", "place": "Mourne Mountains, Northern Ireland", "languages": ["en"]},
    "outside/lower-cove--dots-delight": {"name": "Dot's Delight", "crag": "Lower Cove", "place": "Mourne Mountains, Northern Ireland", "languages": ["en"]},
    "outside/fair-head--hells-kitchen": {"name": "Hell's Kitchen", "crag": "Fair Head", "place": "Fair Head, County Antrim, Northern Ireland", "languages": ["en"]},
    "outside/puig-campana--diedros-magicos": {"name": "Diedros Mágicos", "crag": "Puig Campana", "place": "Puig Campana, Costa Blanca, Spain", "languages": ["es", "en", "de"]},
    "outside/puig-campana--espolon-central": {"name": "Espolón Central", "crag": "Puig Campana", "place": "Puig Campana, Costa Blanca, Spain", "languages": ["es", "en", "de"]},
    "outside/verdon--la-demande": {"name": "La Demande", "crag": "Falaise de l'Escalès", "place": "Gorges du Verdon, France", "languages": ["fr", "en", "de"]},
}


def ctx_of(rid: str, route_id: str) -> dict:
    if route_id in OUTSIDE:
        return {"rid": None, "route": route_id, **OUTSIDE[route_id]}
    crag, route = search_yield.pick_routes(rid, 1, [route_id])[0]
    brief = store.read_json(f"{ids.research_prefix(rid)}/brief.json")
    return {"rid": rid, "route": route_id, "name": route["name"], "crag": crag.get("name") or "",
            "place": brief["place"]["name"], "languages": list(dict.fromkeys(brief["languages"] + ["fr"] + EXTRA_LANG.get(rid, [])))}


def o1(c: dict) -> list[dict]:
    k = f"{OUT}/{_slug(c['route'])}/o1.json"
    return [_once(k, lambda: {"calls": 1, **_pages(_json(_call(P_OPEN.format(n=12, **c), ["WebSearch"])))})]


def o2(c: dict) -> list[dict]:
    base = f"{OUT}/{_slug(c['route'])}"
    names = _once(f"{base}/o2-names.json", lambda: {"calls": 1, **_json(_call(P_NAMES.format(**c), ["WebSearch"]))})
    nm = ", ".join(names.get("names") or [c["name"]]) + ("; first climbed by " + ", ".join(names["first_ascensionists"]) if names.get("first_ascensionists") else "")
    pk = ", ".join(names.get("peak_names") or [c["crag"]])
    return [_once(f"{base}/o2-{lens}.json", lambda what=what: {"calls": 1, **_pages(_json(_call(
        P_LENS.format(n=6, names=nm, peaks=pk, lens=what, **c), ["WebSearch"])))}) for lens, what in LENSES.items()]


def o3(c: dict) -> list[dict]:
    base = f"{OUT}/{_slug(c['route'])}"
    return [_once(f"{base}/o3-{lang}.json", lambda lang=lang: {"calls": 1, **_pages(_json(_call(
        P_LANG.format(n=6, language=LANG_NAMES.get(lang, lang), **c), ["WebSearch"])))}) for lang in c["languages"]]


def o4(c: dict, n: int = 3) -> list[dict]:
    """Queries written by the model, run on Google (SerpAPI), inside the app's daily limit and
    reserve. The results are stored here, not in the research: they must not become part of
    the baseline they are compared with."""
    def make():
        qs = [q for q in _json(_call(P_QUERIES.format(n=n, **c), []), "[") if isinstance(q, dict) and q.get("query")][:n]
        pages, ran = [], []
        for q in qs:
            lang = q.get("lang") if q.get("lang") in search.GOOGLE else "en"
            raw, _, results = search.serpapi_backend(q["query"], lang, 20)       # raises when the budget is spent
            store.append_jsonl(search.LEDGER, {"at": lineage.now(), "day": search._today(), "backend": "serpapi", "query": q["query"],
                                               "lang": lang, "research_id": c["rid"], "run": "search-options",
                                               "actor": {"kind": "agent", "name": "search-options"}, "cached": False, "results": len(results)})
            ran.append(q["query"])
            pages += results
        return {"calls": 1, "google_searches": len(ran), "queries": ran, "names_searched": [], "pages": pages}
    return [_once(f"{OUT}/{_slug(c['route'])}/o4.json", make)]


def o6(c: dict) -> list[dict]:
    """The place survey's sites, searched for the route (the chain survey -> route search)."""
    leads = store.read_json(f"{ids.research_prefix(c['rid'])}/leads.json")["leads"]
    sites = list(dict.fromkeys(search.domain_of(l["url"]) for l in leads if l.get("url") and l.get("kind") != "social"))[:30]
    k = f"{OUT}/{_slug(c['route'])}/o6.json"
    return [_once(k, lambda: {"calls": 1, "sites": sites, **_pages(_json(_call(P_SITES.format(n=8, sites=", ".join(sites), **c), ["WebSearch"])))})]


P_QUERIES_MANY = HEAD + """
Write {n} web search queries that between them will return the most different pages about
this route: descriptions, topos, trip reports, logbooks, forum threads, guide and club
pages, videos. The listed name may be one catalogue's title: use the name climbers use,
its names in the other languages climbers of that area write in, and the first
ascensionists' names with the peak. Name the peak as each language writes it. Vary the
language and the kind of page. Do not put quotes around long phrases.
Reply with one JSON array only: [{{"query": "...", "lang": "it"}}]
"""
SMALL = "haiku"
QUERIES = 10
RESULTS = 20


def written_queries(c: dict) -> list[dict]:
    """One small-model call per route, kept: every search service runs the same queries."""
    doc = _once(f"{OUT}/{_slug(c['route'])}/queries.json", lambda: {"queries": [
        q for q in _json((CALL or agents.claude_call)(P_QUERIES_MANY.format(n=QUERIES, **c), SMALL, []), "[")
        if isinstance(q, dict) and q.get("query")][:QUERIES]})
    return doc.get("queries") or []


def _fixed(opt: str, backend: str):
    """The deployable pipeline on one search service: the written queries run on it and
    everything returned goes to the discard step. No agent loop."""
    def option(c: dict) -> list[dict]:
        def make():
            pages, ran, errors = [], [], []
            for q in written_queries(c):
                lang = q.get("lang") if q.get("lang") in search.GOOGLE else "en"
                try:
                    _, _, results = search.BACKENDS[backend](q["query"], lang, RESULTS)
                except search.SearchBudgetError:
                    raise
                except Exception as e:
                    errors.append(f"{q['query']}: {e}"[:200])
                    continue
                store.append_jsonl(search.LEDGER, {"at": lineage.now(), "day": search._today(), "backend": backend, "query": q["query"],
                                                   "lang": lang, "research_id": c["rid"], "run": "search-options",
                                                   "actor": {"kind": "agent", "name": "search-options"}, "cached": False, "results": len(results)})
                ran.append(q["query"])
                pages += results
            if not ran:
                raise RuntimeError("no query ran: " + "; ".join(errors)[:200])
            return {"calls": 1, "google_searches": len(ran), "queries": ran, "names_searched": [], "errors": errors, "pages": pages}
        return [_once(f"{OUT}/{_slug(c['route'])}/{opt}.json", make)]
    return option


o7, o8, o9 = _fixed("o7", "serper"), _fixed("o8", "tavily"), _fixed("o9", "exa")
FIXED = {"o7": "serper", "o8": "tavily", "o9": "exa"}


# --- refining the deployable search (Michel, 2026-12-10: "refine until we max out") --------
# Each lever is its own option so its gain and its cost can be read apart. All on Exa.

HIGHLIGHTS = {"highlights": {"numSentences": 1, "highlightsPerUrl": 1}}
P_ROUND2 = HEAD + """
A first round of searches ran these queries:
{ran}

and found pages with these titles (site in brackets):
{found}

Write {n} new queries that will return pages the first round did NOT find. Use what the
titles show: other names and spellings the route goes by, the peak's other names, sites and
kinds of page that are missing (trip reports, blogs, forums, logbooks, club pages, PDFs,
videos, guide offers), and languages not yet used (French, Spanish, Slovenian, Czech,
Polish, Dutch where climbers of that area write in them). Do not repeat a first-round query.
Reply with one JSON array only: [{{"query": "...", "lang": "de"}}]
"""


def _exa_option(opt: str, bodies_of):
    def option(c: dict) -> list[dict]:
        def make():
            pages, ran, cost, errors = [], [], 0.0, []
            for path, body in bodies_of(c):
                try:
                    res, usd = search.exa_call(path, body)
                except search.SearchBudgetError:
                    raise
                except Exception as e:
                    errors.append(f"{body.get('query') or body.get('url')}: {e}"[:200])
                    continue
                ran.append(body.get("query") or body.get("url"))
                cost += usd
                pages += res
            return {"calls": 0, "google_searches": len(ran), "queries": ran, "names_searched": [], "errors": errors, "cost": round(cost, 4), "pages": pages}
        return [_once(f"{OUT}/{_slug(c['route'])}/{opt}.json", make)]
    return option


def kept_so_far(c: dict, by: tuple) -> list[dict]:
    """Pages of the given options that the judge kept as about the route (judging first what
    is not judged yet): what a second step may build on."""
    pages = pool(c, by)
    rows = [p for p in pages.values() if p["by"] != ["o5"]]
    judge(c, rows, [c["name"]])
    v = store.read_json(f"{OUT}/{_slug(c['route'])}/verdicts.json")
    return [p for p in rows if v.get(p["key"]) == "route"]


def _deep(c):          # the same ten queries, 25 results each, with a line of the page as snippet
    return [("search", {"query": q["query"], "numResults": 25, "contents": HIGHLIGHTS}) for q in written_queries(c)]


def _round2(c):        # a second set of queries written after seeing what the first found
    def write():
        kept = kept_so_far(c, ("o9",))
        found = "\n".join(f"- {p['title'][:90]} [{search.domain_of(p['url'])}]" for p in kept[:60]) or "(nothing)"
        ran = "\n".join(f"- {q['query']}" for q in written_queries(c))
        text = (CALL or agents.claude_call)(P_ROUND2.format(n=QUERIES, ran=ran, found=found, **c), SMALL, [])
        return {"queries": [q for q in _json(text, "[") if isinstance(q, dict) and q.get("query")][:QUERIES]}
    qs = _once(f"{OUT}/{_slug(c['route'])}/queries-round2.json", write).get("queries") or []
    return [("search", {"query": q["query"], "numResults": 10, "contents": HIGHLIGHTS}) for q in qs]


def _similar(c):       # pages like the ones already found, one per site, up to eight
    seen, out = set(), []
    for p in kept_so_far(c, ("o9",)):
        d = search.domain_of(p["url"])
        if d not in seen and len(out) < 8:
            seen.add(d)
            out.append(("findSimilar", {"url": p["url"], "numResults": 10, "contents": HIGHLIGHTS}))
    return out


def _sites(c):         # the first two queries again, limited to the sites the place survey kept
    leads = store.read_json(f"{ids.research_prefix(c['rid'])}/leads.json")["leads"]
    sites = list(dict.fromkeys(search.domain_of(l["url"]) for l in leads if l.get("url") and l.get("kind") not in ("social", "book_to_buy")))[:60]
    return [("search", {"query": q["query"], "numResults": 25, "includeDomains": sites[i:i + 30], "contents": HIGHLIGHTS})
            for q in written_queries(c)[:2] for i in range(0, len(sites), 30)]


def _keyword(c):       # the first five queries matched by words, not by meaning
    return [("search", {"query": q["query"], "numResults": 10, "type": "keyword", "contents": HIGHLIGHTS}) for q in written_queries(c)[:5]]


P_ASKED = HEAD + """
{known}
{instruction}
Write {n} web search queries. The listed name may be one catalogue's title: use the names
climbers use. Do not repeat these earlier queries:
{ran}
Reply with one JSON array only: [{{"query": "...", "lang": "it"}}]
"""
ASKS = {
    "o15": (12, 10, "Find the kinds of source ordinary searches miss, two queries for each: guidebooks that describe the route (title, publisher, shop or library page); magazine and alpine-journal articles; videos; forum threads and logbook comments; mountain guides' and schools' offers for the route; topo drawings and PDF route sheets."),
    "o16": (12, 10, "Write the queries in languages not used so far, two each, as a climber writing in that language would, with the peak's name as that language writes it: French, Spanish, Slovenian, Czech, Polish, Dutch."),
    "o17": (8, 10, "The search engine matches meaning, not words: write each query as the opening line of the page you want to find, in the page's own language, for example the first sentence of a trip report, the heading of a route sheet, the caption of a topo, the title of a forum thread. Vary language and kind of page."),
    "o18": (10, 10, "Many pages are already found (titles below). Write queries for what is still missing: names, spellings and sites the titles reveal that no query used; reports by year; the route combined with neighbouring routes or the descent; anything a thorough librarian would still try."),
}


def _asked(opt: str):
    n, results, instruction = ASKS[opt]

    def bodies(c):
        def write():
            kept = kept_so_far(c, EXA_OPTS) if opt == "o18" else []
            known = ("Found so far:\n" + "\n".join(f"- {p['title'][:80]} [{search.domain_of(p['url'])}]" for p in kept[:120])) if kept else ""
            ran = [q["query"] for q in written_queries(c)]
            for k in store.list_keys(f"{OUT}/{_slug(c['route'])}"):
                if "/queries-" in k:
                    ran += [q["query"] for q in store.read_json(k).get("queries") or []]
            text = (CALL or agents.claude_call)(P_ASKED.format(n=n, instruction=instruction, known=known, ran="\n".join(f"- {q}" for q in ran), **c), SMALL, [])
            return {"queries": [q for q in _json(text, "[") if isinstance(q, dict) and q.get("query")][:n]}
        qs = _once(f"{OUT}/{_slug(c['route'])}/queries-{opt}.json", write).get("queries") or []
        return [("search", {"query": q["query"], "numResults": results, "contents": HIGHLIGHTS}) for q in qs]
    return bodies


def _hundred(c):       # the first query alone, 100 results
    return [("search", {"query": written_queries(c)[0]["query"], "numResults": 100, "contents": HIGHLIGHTS})]


def _lite(c):          # the same ten queries, ten results each, on Exa's cheapest search type
    return [("search", {"query": q["query"], "numResults": 10, "type": "lite", "contents": HIGHLIGHTS}) for q in written_queries(c)]


def _hundred_lite(c):  # the first query, 100 results, on the cheapest type
    return [("search", {"query": written_queries(c)[0]["query"], "numResults": 100, "type": "lite", "contents": HIGHLIGHTS})]


def _new_sites(c):     # the first query again, 100 results, leaving out every site already found
    seen = sorted({urlparse(p["url"]).hostname for p in pool(c, ("o19", "o9", "o17", "o18")).values() if urlparse(p["url"]).hostname})[:1200]
    return [("search", {"query": written_queries(c)[0]["query"], "numResults": 100, "excludeDomains": seen, "contents": HIGHLIGHTS})]


EXA_OPTS = ("o9", "o10", "o11", "o12", "o13", "o14", "o15", "o16", "o17")
o10, o11, o12, o13, o14 = (_exa_option("o10", _deep), _exa_option("o11", _round2), _exa_option("o12", _similar),
                           _exa_option("o13", _sites), _exa_option("o14", _keyword))
def _from_file(opt: str):
    """Pages a research agent wrote to disk for this route (sites' own search, books and
    media, links followed): pooled and judged like any other option, never run from here."""
    return lambda c: [store.read_json(f"{OUT}/{_slug(c['route'])}/{opt}.json")] if store.exists(f"{OUT}/{_slug(c['route'])}/{opt}.json") else []


OPTIONS = {"a1": _from_file("a1"), "a2": _from_file("a2"), "a3": _from_file("a3"), "a4": _from_file("a4"), "a5": _from_file("a5"), "a6": _from_file("a6"),
           "o1": o1, "o2": o2, "o3": o3, "o4": o4, "o6": o6, "o7": o7, "o8": o8, "o9": o9,
           "o10": o10, "o11": o11, "o12": o12, "o13": o13, "o14": o14,
           "o15": _exa_option("o15", _asked("o15")), "o16": _exa_option("o16", _asked("o16")),
           "o17": _exa_option("o17", _asked("o17")), "o19": _exa_option("o19", _hundred), "o20": _exa_option("o20", _lite), "o21": _exa_option("o21", _hundred_lite), "o22": _exa_option("o22", _new_sites),
           "o18": _exa_option("o18", _asked("o18"))}
LABELS = {"o1": "one open search agent, up to 12 searches", "o2": "names first, then four agents by kind of page",
          "o20": "the ten queries on Exa's cheapest type, 10 results", "o21": "one query, 100 results, cheapest type", "o22": "one query, 100 results, leaving out sites already found", "o3": "one agent per language", "o4": "model-written queries on Google (3 per route)", "o6": "one agent searching the survey's sites, up to 8 searches", "o7": "small model writes 10 queries, run on Serper (Google results)", "o8": "the same queries on Tavily", "o9": "the same queries on Exa", "o10": "the ten queries, 25 results each", "o11": "ten more queries written after seeing round one", "o12": "pages similar to those found", "o13": "two queries limited to the survey's sites", "o14": "five queries matched by words", "o15": "queries for books, magazines, video, forums, guides, PDFs", "o16": "queries in six more languages", "o17": "queries written as the page's opening line", "o18": "a third round after seeing everything", "o19": "one query, 100 results", "a1": "sites' own search (agent)", "a2": "books, video, media channels (agent)", "a3": "links followed from found pages (agent)", "a4": "the ddgs library (DuckDuckGo result pages)", "a5": "sites' own sitemaps (agent)", "a6": "place queries limited to each site the app cannot read (Exa)", "o5": "the app today (leads and stored searches)"}


def baseline(c: dict) -> dict:
    """What the app had before the experiment: every lead and stored search result of the
    research. The judge then says which of them are about this route."""
    k = f"{OUT}/{_slug(c['route'])}/o5.json"
    if store.exists(k):
        return store.read_json(k)
    if not c["rid"]:   # a route given by hand: the app holds nothing for it
        doc = {"calls": 0, "pages": [], "queries": [], "names_searched": []}
        store.write_json(k, doc)
        return doc
    pre = ids.research_prefix(c["rid"])
    pages = [{"url": l["url"], "title": l.get("title") or "", "snippet": ""} for l in store.read_json(f"{pre}/leads.json")["leads"] if l.get("url")]
    for key in store.list_keys(f"{pre}/capture/search"):
        if key.endswith(".results.json"):
            pages += [{"url": r["url"], "title": r.get("title") or "", "snippet": r.get("snippet") or ""}
                      for r in store.read_json(key).get("results") or [] if r.get("url")]
    doc = {"calls": 0, "pages": pages, "queries": [], "names_searched": []}
    store.write_json(k, doc)
    return doc


def pool(c: dict, options) -> dict:
    """Every page any option returned, once, with who returned it."""
    out: dict[str, dict] = {}
    for opt in (*options, "o5"):
        for key in store.list_keys(f"{OUT}/{_slug(c['route'])}"):
            name = key.rsplit("/", 1)[-1]
            if name.split(".")[0].split("-")[0] != opt or name == "o2-names.json" or not name.endswith(".json"):
                continue
            for p in store.read_json(key).get("pages") or []:
                k = sc.key_of(p["url"])
                e = out.setdefault(k, {"key": k, "url": p["url"], "title": "", "snippet": "", "by": []})
                e["title"] = e["title"] or p.get("title") or ""
                e["snippet"] = e["snippet"] or p.get("snippet") or ""
                if opt not in e["by"]:
                    e["by"].append(opt)
    return out


def prefilter(c: dict, pages: dict, names: list[str]) -> list[dict]:
    """The baseline is every result of every search of the place: only those that could be
    about the route go to the judge (a name of the route in the title, address or snippet).
    Pages the options returned all go to the judge."""
    words = {w for n in names for w in re.findall(r"[a-zà-ÿ]{4,}", n.lower())} - {"voie", "face", "via", "spigolo", "diedro", "tour", "torre", "cima", "premiere", "première", "sella", "route", "nord", "parete"}
    out = []
    for p in pages.values():
        text = f"{p['title']} {p['url']} {p['snippet']}".lower()
        if p["by"] != ["o5"] or any(w in text for w in words):
            out.append(p)
    return out


def judge(c: dict, rows: list[dict], names: list[str]) -> None:
    key = f"{OUT}/{_slug(c['route'])}/verdicts.json"
    done = store.read_json(key) if store.exists(key) else {}
    todo = [r for r in rows if r["key"] not in done]
    for i in range(0, len(todo), 40):
        chunk = todo[i:i + 40]
        listing = "\n".join(f"{n}. {r['title'][:120]} | {r['url']} | {r['snippet'][:200]}" for n, r in enumerate(chunk, 1))
        got = _json((CALL or agents.claude_call)(P_JUDGE.format(names=", ".join(names) or "-", rows=listing, **c), JUDGE_MODEL, []), "[")
        for v in got if isinstance(got, list) else []:
            if isinstance(v, dict) and isinstance(v.get("n"), int) and 1 <= v["n"] <= len(chunk) and v.get("verdict") in ("route", "mentions", "other", "unclear"):
                done[chunk[v["n"] - 1]["key"]] = v["verdict"]
        store.write_json(key, done)


def run_route(rid: str, route_id: str, options) -> dict:
    c = ctx_of(rid, route_id)
    baseline(c)
    for opt in options:
        OPTIONS[opt](c)
    names = sorted({n for k in store.list_keys(f"{OUT}/{_slug(route_id)}") if k.endswith(".json") and not k.endswith(("verdicts.json", "pool.json"))
                    for n in (store.read_json(k).get("names_searched") or []) + (store.read_json(k).get("names") or [])})
    pages = pool(c, options)
    rows = prefilter(c, pages, names + [c["name"]])
    judge(c, rows, names)
    verdicts = store.read_json(f"{OUT}/{_slug(route_id)}/verdicts.json")
    spent = {}
    for k in store.list_keys(f"{OUT}/{_slug(route_id)}"):
        n = k.rsplit("/", 1)[-1]
        o = n.split(".")[0].split("-")[0]
        if o in OPTIONS and n.endswith(".json"):
            d = store.read_json(k)
            s = spent.setdefault(o, {"calls": 0, "searches": 0, "failed": 0, "cost": 0.0})
            s["cost"] = round(s["cost"] + (d.get("cost") or 0), 4)
            s["calls"] += d.get("calls") or 0
            s["searches"] += d.get("google_searches") or len(d.get("queries") or []) or (2 if n == "o2-names.json" else 0)
            s["failed"] += 1 if d.get("error") else 0
    doc = {"ctx": c, "names": names, "spent": spent, "pages": [{**p, "verdict": verdicts.get(p["key"])} for p in rows]}
    store.write_json(f"{OUT}/{_slug(route_id)}/pool.json", doc)
    return doc


def marks(doc: dict, options) -> dict:
    """Per option: pages about the route it returned, its share of all such pages in the
    pool, and those only it returned. 'Seen twice' counts pages another option or Google
    also returned: an address only one agent reported was never confirmed to exist."""
    good = [p for p in doc["pages"] if p["verdict"] == "route"]
    out = {"pool": {"route": len(good), "mentions": sum(p["verdict"] == "mentions" for p in doc["pages"]),
                    "other": sum(p["verdict"] == "other" for p in doc["pages"]),
                    "unclear_or_unjudged": sum(p["verdict"] in ("unclear", None) for p in doc["pages"]),
                    "sites": len({search.domain_of(p["url"]) for p in good})}}
    spent = doc.get("spent") or {}
    for opt in (*options, "o5"):
        mine = [p for p in good if opt in p["by"]]
        out[opt] = {"route": len(mine), "share": round(len(mine) / len(good), 4) if good else None,
                    "only_this": sum(p["by"] == [opt] for p in mine), "seen_twice": sum(len(p["by"]) > 1 for p in mine),
                    "sites": len({search.domain_of(p["url"]) for p in mine}),
                    "returned": sum(opt in p["by"] for p in doc["pages"]), **(spent.get(opt) or {"calls": 0, "searches": 0})}
    return out


def report(options) -> str:
    L = ["# Search options: pages about a route, by way of searching", "",
         "Pool = every page any option returned; a judge with no tools kept those about the route (from title, address and snippet; no page was opened).",
         "'only this' pages were reported by one option alone and never confirmed to exist.", ""]
    tot = {o: {"route": 0, "only_this": 0, "seen_twice": 0, "calls": 0, "searches": 0} for o in (*options, "o5")}
    pool_total = 0
    for rid, routes in ROUTES.items():
        for route_id in routes:
            k = f"{OUT}/{_slug(route_id)}/pool.json"
            if not store.exists(k):
                continue
            doc = store.read_json(k)
            m = marks(doc, options)
            pool_total += m["pool"]["route"]
            L += [f"## {doc['ctx']['name']} ({doc['ctx']['crag']})", "",
                  f"Pool: {m['pool']['route']} pages about the route on {m['pool']['sites']} sites; {m['pool']['mentions']} that mention it; {m['pool']['other']} discarded; {m['pool']['unclear_or_unjudged']} unclear.",
                  f"Names used: {', '.join(doc['names'][:14])}", "", "| option | about the route | share of pool | only this | sites | model calls | searches |", "|---|---|---|---|---|---|---|"]
            for o in (*options, "o5"):
                x = m[o]
                L.append(f"| {o} {LABELS[o]} | {x['route']} | {'-' if x['share'] is None else format(x['share'], '.0%')} | {x['only_this']} | {x['sites']} | {x['calls']} | {x['searches']}{' (' + str(x['failed']) + ' failed)' if x.get('failed') else ''} |")
                for f in tot[o]:
                    tot[o][f] += x[f]
            L.append("")
    L += ["## All routes", "", f"Pool: {pool_total} pages about the routes.", "", "| option | about the route | share of pool | only this | confirmed by another | model calls | searches | pages per search |", "|---|---|---|---|---|---|---|---|"]
    for o in (*options, "o5"):
        t = tot[o]
        L.append(f"| {o} {LABELS[o]} | {t['route']} | {format(t['route'] / pool_total, '.0%') if pool_total else '-'} | {t['only_this']} | {t['seen_twice']} | {t['calls']} | {t['searches']} | {format(t['route'] / t['searches'], '.1f') if t['searches'] else '-'} |")
    text = "\n".join(L) + "\n"
    store.write_bytes(f"{OUT}/report.md", text.encode())
    return text

# --- the place survey: which sites hold pages about climbs here? -------------------------

PLACE_LENSES = {
    "databases": "route databases and logbook sites that list climbs here (in any country's community)",
    "guides": "mountain guide, alpine club and climbing school sites with route descriptions here",
    "blogs": "personal blogs and trip-report sites with reports of climbs here",
    "forums": "forums, question threads and community sites where climbs here are discussed",
    "topos": "sites with topos, drawings or PDF descriptions of climbs here, and magazine sites with route pages",
    "books_video": "guidebooks that cover this place (publisher or shop page) and video channels showing climbs here"}
P_PLACE = """You are listing every web site that holds pages about rock climbs at one place, so that
later steps can read them all.

Place: {place} ({region}, {country})
Its crags and peaks: {crags}

Use the WebSearch tool, at most {n} searches, to find only: {lens}.
Search in every language climbers of that area write in ({languages}, and others if the
place is written about in them), under the place's and the peaks' names in each language.

Report every site a search actually returned that fits: do not hold back small ones, a
later step discards. Never invent or edit an address. Reply with one JSON object only:

{{"queries": ["each query you ran"],
  "sites": [{{"url": "https://... (the page the search returned)", "title": "...", "what": "what the site holds about this place, one line", "language": "it"}}]}}
"""
P_PLACE_JUDGE = """Web sites that may hold pages about rock climbs at one place. For each, say what its
title, address and note show. Do not guess beyond them.

Place: {place} ({region}, {country}); crags and peaks: {crags}

Verdicts:
  source   the site holds route descriptions, topos, reports, logbooks or threads about climbs here
  book     a guidebook covering the place (a page to buy or about the book)
  video    a video or channel showing climbs here
  other    not about climbing here (hiking, hotels, news, shops without a guidebook, another area)
  unclear  cannot tell

Reply with one JSON array only, one entry per row, in order: [{{"n": 1, "verdict": "source"}}]

{rows}
"""


def place_ctx(rid: str) -> dict:
    pre = ids.research_prefix(rid)
    brief = store.read_json(f"{pre}/brief.json")
    crags = [c["name"] for c in store.read_json(f"{pre}/roster.json")["crags"]][:25]
    return {"rid": rid, "slug": "place--" + rid.rsplit("/", 1)[-1], "place": brief["place"]["name"], "region": brief["place"].get("region") or "",
            "country": brief["place"].get("country") or "", "crags": ", ".join(crags),
            "languages": ", ".join(LANG_NAMES.get(l, l) for l in brief["languages"])}


def run_place(rid: str) -> dict:
    c = place_ctx(rid)
    base = f"{OUT}/{c['slug']}"
    leads = store.read_json(f"{ids.research_prefix(rid)}/leads.json")["leads"]
    sites: dict[str, dict] = {}
    for l in leads:
        if l.get("url"):
            d = search.domain_of(l["url"])
            sites.setdefault(d, {"domain": d, "url": l["url"], "title": l.get("title") or "", "what": f"lead of kind {l.get('kind')}", "by": ["app"]})
    spent = {"calls": 0, "searches": 0, "failed": 0}
    for lens, what in PLACE_LENSES.items():
        doc = _once(f"{base}/{lens}.json", lambda what=what: {"calls": 1, **_json(_call(P_PLACE.format(n=8, lens=what, **c), ["WebSearch"]))})
        spent["calls"] += 1
        spent["searches"] += len(doc.get("queries") or [])
        spent["failed"] += 1 if doc.get("error") else 0
        for s in doc.get("sites") or []:
            if isinstance(s, dict) and str(s.get("url", "")).startswith(("http://", "https://")):
                d = search.domain_of(s["url"])
                e = sites.setdefault(d, {"domain": d, "url": s["url"], "title": str(s.get("title") or ""), "what": str(s.get("what") or ""), "by": []})
                if lens not in e["by"]:
                    e["by"].append(lens)
    key = f"{base}/verdicts.json"
    done = store.read_json(key) if store.exists(key) else {}
    todo = [s for s in sites.values() if s["domain"] not in done]
    for i in range(0, len(todo), 40):
        chunk = todo[i:i + 40]
        rows = "\n".join(f"{n}. {s['title'][:100]} | {s['url']} | {s['what'][:200]}" for n, s in enumerate(chunk, 1))
        got = _json(_call(P_PLACE_JUDGE.format(rows=rows, **c), []), "[")
        for v in got if isinstance(got, list) else []:
            if isinstance(v, dict) and isinstance(v.get("n"), int) and 1 <= v["n"] <= len(chunk) and v.get("verdict") in ("source", "book", "video", "other", "unclear"):
                done[chunk[v["n"] - 1]["domain"]] = v["verdict"]
        store.write_json(key, done)
    doc = {"ctx": c, "spent": spent, "sites": [{**s, "verdict": done.get(s["domain"])} for s in sites.values()]}
    store.write_json(f"{base}/pool.json", doc)
    return doc


def place_report() -> str:
    L = ["# Place survey: sites that hold pages about climbs at a place", "",
         "Six open search agents per place, one per kind of site, compared with the sites of the app's leads. A judge with no tools discarded; no site was opened.", ""]
    for rid in ROUTES:
        k = f"{OUT}/place--{rid.rsplit('/', 1)[-1]}/pool.json"
        if not store.exists(k):
            continue
        doc = store.read_json(k)
        keep = [s for s in doc["sites"] if s["verdict"] in ("source", "book", "video")]
        app = [s for s in keep if "app" in s["by"]]
        new = [s for s in keep if "app" not in s["by"]]
        L += [f"## {doc['ctx']['place']}", "",
              f"- sites kept by the judge: {len(keep)} (sources {sum(s['verdict'] == 'source' for s in keep)}, guidebooks {sum(s['verdict'] == 'book' for s in keep)}, video {sum(s['verdict'] == 'video' for s in keep)})",
              f"- of them the app's leads already had: {len(app)}; found again by the open agents: {sum(len(s['by']) > 1 for s in app)}",
              f"- new sites the app did not have: **{len(new)}** (sources {sum(s['verdict'] == 'source' for s in new)})",
              f"- discarded or unclear: {len(doc['sites']) - len(keep)}; spent: {doc['spent']['calls']} model calls, {doc['spent']['searches']} searches, {doc['spent']['failed']} failed", "",
              "| kind of site asked for | sites kept | new to the app |", "|---|---|---|"]
        for lens in PLACE_LENSES:
            mine = [s for s in keep if lens in s["by"]]
            L.append(f"| {lens} | {len(mine)} | {sum('app' not in s['by'] for s in mine)} |")
        L += ["", "New source sites: " + ", ".join(sorted(s["domain"] for s in new if s["verdict"] == "source")), ""]
    text = "\n".join(L) + "\n"
    store.write_bytes(f"{OUT}/place-report.md", text.encode())
    return text

# --- place-level harvest: every route page of a place in one pass ------------------------
# Michel, 2026-12-10: the place survey should also bring back route pages. A few place-level
# queries with 100 results each, then a small model says which route each page is about
# (a route of the list, a route not in the list, the peak in general, or nothing).

P_HARVEST_Q = """You are collecting every web page about rock climbs at one place.

Place: {place} ({region}, {country})
Its peaks and crags: {crags}

Write {n} web search queries that between them return the most different pages about climbing
routes here: route descriptions, topos, trip reports, logbooks, forum threads, guide and club
pages, guidebooks, videos. Name the peaks as each language writes them. Spread the queries
over the peaks, the languages climbers of the area write in ({languages}, and French), and
the kinds of page. The search engine matches meaning: a query may be written as the heading
or first line of the page wanted. Reply with one JSON array only: [{{"query": "...", "lang": "it"}}]
"""
P_ASSIGN = """Search results from a search for climbing pages at {place}. For each, say which climbing
route it is about, from its title, address and line of text. Do not guess beyond them.

Routes already listed for this place (peak: routes):
{routes}

For each result give "route": the listed route's name exactly as written above; or
"new: <route name> (<peak>)" when it is about a climbing route here that is not listed;
or "area" when it is about a peak, the place or several routes; or "other" when it is not
about climbing here. Reply with one JSON array only, one entry per result, in order:
[{{"n": 1, "route": "..."}}]

{rows}
"""
HARVEST_QUERIES = 10


def harvest(rid: str) -> dict:
    c = place_ctx(rid)
    base = f"{OUT}/harvest--{rid.rsplit('/', 1)[-1]}"
    qs = _once(f"{base}/queries.json", lambda: {"queries": [q for q in _json((CALL or agents.claude_call)(
        P_HARVEST_Q.format(n=HARVEST_QUERIES, **c), SMALL, []), "[") if isinstance(q, dict) and q.get("query")][:HARVEST_QUERIES]})["queries"]
    pages, cost = {}, 0.0
    for i, q in enumerate(qs):
        doc = _once(f"{base}/q{i}.json", lambda q=q: dict(zip(("pages", "cost"), search.exa_call(
            "search", {"query": q["query"], "numResults": 100, "contents": HIGHLIGHTS}))))
        cost += doc.get("cost") or 0
        for p in doc.get("pages") or []:
            pages.setdefault(sc.key_of(p["url"]), {**p, "key": sc.key_of(p["url"])})
    crags = store.read_json(f"{ids.research_prefix(rid)}/roster.json")["crags"]
    listing = "\n".join(f"{cr['name']}: " + "; ".join(r["name"] for r in cr.get("routes") or []) for cr in crags if cr.get("routes"))
    key = f"{base}/assigned.json"
    done = store.read_json(key) if store.exists(key) else {}
    todo = [p for p in pages.values() if p["key"] not in done]

    def one(chunk):
        rows = "\n".join(f"{n}. {p['title'][:110]} | {p['url']} | {p['snippet'][:160]}" for n, p in enumerate(chunk, 1))
        got = _json((CALL or agents.claude_call)(P_ASSIGN.format(place=c["place"], routes=listing, rows=rows), SMALL, []), "[")
        return {chunk[v["n"] - 1]["key"]: str(v.get("route") or "") for v in got if isinstance(v, dict) and isinstance(v.get("n"), int) and 1 <= v["n"] <= len(chunk)}
    with ThreadPoolExecutor(WORKERS) as ex:
        for got in ex.map(one, [todo[i:i + 40] for i in range(0, len(todo), 40)]):
            done.update(got)
            store.write_json(key, done)
    doc = {"research_id": rid, "queries": [q["query"] for q in qs], "cost": round(cost, 4),
           "pages": [{**p, "route": done.get(p["key"])} for p in pages.values()]}
    store.write_json(f"{base}/harvest.json", doc)
    return doc


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    from research import settings
    settings.apply()
    options = tuple(OPTIONS)
    if "--options" in argv:
        options = tuple(argv[argv.index("--options") + 1].split(","))
    missing = [o for o in options if o in FIXED and not search.ready(FIXED[o])]
    if missing:
        print("no key in .env for:", ", ".join(f"{o} ({FIXED[o]})" for o in missing), "- left out")
        options = tuple(o for o in options if o not in missing)
    if argv and argv[0] == "routes":
        jobs = [(rid, r) for rid, rs in ROUTES.items() for r in rs]
        with ThreadPoolExecutor(WORKERS) as ex:
            for (rid, r), fut in [(j, ex.submit(run_route, *j, options)) for j in jobs]:
                try:
                    print(r, len(fut.result()["pages"]), "pages judged", flush=True)
                except Exception as e:
                    print(r, "FAILED", type(e).__name__, str(e)[:200], flush=True)
    if argv and argv[0] == "outside":
        opts = [o for o in ("o1", "o4", "o17", "o19", "o12", "o18") if o in OPTIONS]
        for r in OUTSIDE:
            d = run_route(None, r, opts)
            print(r, len(d["pages"]), "pages judged")
        return 0
    if argv and argv[0] == "harvest":
        for rid in ROUTES:
            d = harvest(rid)
            print(rid, len(d["pages"]), "pages, $", d["cost"])
        return 0
    if argv and argv[0] == "places":
        with ThreadPoolExecutor(2) as ex:
            list(ex.map(run_place, ROUTES))
        print(place_report())
        return 0
    print(report(options))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

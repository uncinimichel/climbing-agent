"""Source coverage check: what share of the pages about a route did the search stages find?

Asked by Michel 2026-12-09: the searches at the start of the pipeline decide what every
later stage can read, and nothing measured what they miss. A complete list of pages cannot
be made for any place, so this check does not need one:

  1. take a few routes of a research (the roster's search list);
  2. for each, one open search agent looks for every page about the climb, in its own way:
     any name the climb is known by in any language, several searches. It does not see the
     app's query templates or its leads;
  3. each page it reports is compared with what the app already has: a lead, or a result
     of any stored search of that research;
  4. the pages the app did not have go to a person, who says for each: useful, not useful,
     a copy of a page already found, or another route. Verdicts are kept per page, so the
     list of pages a person called useful grows with every run and every place.

What it measures is a lower bound of what is missed: a page neither search finds is not
seen. What the open agent reports is not checked against the web here (no page is opened),
so an address it got wrong shows up as a miss for the person to throw out.

    sources.check_run     start a check (model calls on the subscription; no paid search)
    sources.check_get     the newest report of a research, with the verdicts given so far
    sources.check_judge   human only: the verdict on one missed page
"""
from __future__ import annotations

import datetime as dt
import json
import re
from urllib.parse import urlsplit

from research import query_variants as qv
from research import search, search_yield
from research.core import agents, ids, store
from research.core.actions import ActionError, action, require_human

STAGE = "survey"
OUT = "_evals/source-recall"
VERDICTS_KEY = "_gold/sources/verdicts.json"
VERDICTS = ("useful", "not_useful", "copy", "other_route")
MODEL = "sonnet"
MAX_SEARCHES = 6          # searches the open agent may run for one route
ROUTES = 3                # routes checked in one run
AGENT_CALL = None         # None = agents.claude_call; tests replace this

PROMPT = """You are looking for every web page that describes one climbing route, so that a
climber could read everything written about it.

Route: {name}
On: {crag}
Place: {place}
{known}
Use the WebSearch tool, at most {max_searches} searches. Search under every name the route
is known by, in every language climbers of that area write in (local names, translated
names, the first ascensionists' names with the peak), and for different kinds of page:
route descriptions, topos, trip reports, logbooks, forum threads, club and guide pages.

Report only pages a search actually returned and that are about this route. Never invent or
edit an address. Do not report photographs, shops or pages about another route.
Reply with one JSON object only, no prose:

{{"names_searched": ["every route name you searched under"],
  "queries": ["each query you ran"],
  "pages": [{{"url": "https://...", "title": "...", "kind": "route page | topo | trip report | logbook | forum | other", "language": "it"}}]}}
"""


def key_of(url: str) -> str:
    """One page, whatever the scheme or a leading www."""
    u = ids.normalise_url(url)
    p = urlsplit(u)
    return (p.netloc.removeprefix("www.") + p.path + ("?" + p.query if p.query else "")).lower()


def ask(route: dict, crag: dict, brief: dict, *, max_searches: int = MAX_SEARCHES) -> dict:
    names = qv.route_names(route)
    known = f"Also written: {', '.join(names[1:])}\n" if names[1:] else ""
    prompt = PROMPT.format(name=names[0], crag=crag.get("name") or "", place=(brief.get("place") or {}).get("name") or "",
                           known=known, max_searches=max_searches)
    text = (AGENT_CALL or agents.claude_call)(prompt, MODEL, ["WebSearch"])
    try:
        doc = agents.parse(text)
    except (json.JSONDecodeError, IndexError):
        m = re.search(r"\{.*\}", text, re.S)
        doc = json.loads(m.group(0)) if m else {}
    if not isinstance(doc, dict):
        doc = {}
    pages, seen = [], set()
    for p in doc.get("pages") or []:
        if isinstance(p, dict) and str(p.get("url", "")).startswith(("http://", "https://")) and key_of(p["url"]) not in seen:
            seen.add(key_of(p["url"]))
            pages.append({"url": p["url"], "title": str(p.get("title") or ""), "kind": str(p.get("kind") or ""),
                          "language": p.get("language") if isinstance(p.get("language"), str) else None})
    return {"names_searched": [str(n) for n in doc.get("names_searched") or []],
            "queries": [str(q) for q in doc.get("queries") or []], "pages": pages}


def app_knowledge(rid: str) -> dict:
    """What the app has for this research: its leads (with the kind of each site) and every
    result of every stored search."""
    k = f"{ids.research_prefix(rid)}/leads.json"
    leads = store.read_json(k)["leads"] if store.exists(k) else []
    lead_urls, _ = search_yield.known_urls(rid)
    return {"leads": {key_of(u) for u in lead_urls},
            "returned": {key_of(u) for u in search_yield.earlier_search_urls(rid)},
            "databases": {search.domain_of(l["url"]) for l in leads if l.get("url") and l.get("kind") == "database"},
            "lead_domains": {search.domain_of(u) for u in lead_urls}}


def _verdicts() -> dict:
    return store.read_json(VERDICTS_KEY) if store.exists(VERDICTS_KEY) else {}


def compare(route: dict, found: dict, known: dict, names_known: list[str]) -> dict:
    pages = []
    for p in found["pages"]:
        k = key_of(p["url"])
        dom = search.domain_of(p["url"])
        how = ("lead" if k in known["leads"] else "returned" if k in known["returned"]
               else "database" if dom in known["databases"] else "missed")
        pages.append({**p, "key": k, "domain": dom, "app": how, "site_is_a_lead": dom in known["lead_domains"]})
    have = {qv.fold(n) for n in names_known}
    return {"route": route["id"], "name": route["name"], "names_known": names_known,
            "names_new": [n for n in found["names_searched"] if qv.fold(n) and qv.fold(n) not in have],
            "queries": found["queries"], "pages": pages}


def score(doc: dict, verdicts: dict | None = None) -> dict:
    """Counts over the pages the open search reported. A page a person called not useful, a
    copy or another route leaves the count; a missed page not yet judged stays in it, so the
    share is the worst case until every miss is judged."""
    verdicts = _verdicts() if verdicts is None else verdicts
    rid, out = doc["research_id"], {"routes": {}}
    tot = {"pages": 0, "lead": 0, "returned": 0, "database": 0, "missed": 0, "missed_unjudged": 0, "missed_useful": 0, "dropped": 0}
    for r in doc["routes"]:
        c = dict.fromkeys(tot, 0)
        for p in r["pages"]:
            v = (verdicts.get(f"{rid}|{r['route']}|{p['key']}") or {}).get("verdict")
            if v and v != "useful":
                c["dropped"] += 1
                continue
            c["pages"] += 1
            c[p["app"]] += 1
            if p["app"] == "missed":
                c["missed_useful" if v == "useful" else "missed_unjudged"] += 1
        c["had"] = _share(c["pages"] - c["missed"], c["pages"])
        c["kept_as_lead"] = _share(c["lead"], c["pages"])
        out["routes"][r["route"]] = c
        for k in tot:
            tot[k] += c[k]
    tot["had"] = _share(tot["pages"] - tot["missed"], tot["pages"])
    tot["kept_as_lead"] = _share(tot["lead"], tot["pages"])
    out["total"] = tot
    return out


def _share(a: int, b: int):
    return round(a / b, 4) if b else None


def report_md(doc: dict, marks: dict) -> str:
    t = marks["total"]
    pct = lambda x: "-" if x is None else f"{x:.0%}"
    L = [f"# Source coverage: {doc['research_id']} ({doc['date']})", "",
         f"One open search agent per route ({doc['model']}, at most {doc['max_searches']} searches each), compared with the app's leads and stored searches.",
         "Nothing here was opened: a page counts as the open agent reported it. Misses wait for a person's verdict.", "",
         f"- pages reported about the routes: {t['pages']} ({t['dropped']} more thrown out by a person)",
         f"- the app had them (a lead, a stored search result, or a site it reads as a database): **{pct(t['had'])}**",
         f"- kept as a lead: {pct(t['kept_as_lead'])}",
         f"- missed: {t['missed']} ({t['missed_unjudged']} not judged yet, {t['missed_useful']} called useful)", "",
         "| route | pages | lead | search result only | database site | missed | had |", "|---|---|---|---|---|---|---|"]
    for r in doc["routes"]:
        c = marks["routes"][r["route"]]
        L.append(f"| {r['name']} | {c['pages']} | {c['lead']} | {c['returned']} | {c['database']} | {c['missed']} | {pct(c['had'])} |")
    for r in doc["routes"]:
        L += ["", f"## {r['name']}", "", f"Names the app searches under: {', '.join(r['names_known'])}"]
        if r["names_new"]:
            L.append(f"Names the open agent also searched under: **{', '.join(r['names_new'])}**")
        miss = [p for p in r["pages"] if p["app"] == "missed"]
        if miss:
            L += ["", "Missed:"] + [f"- [{p['kind'] or 'page'}] {p['title'][:70]} <{p['url']}>" + ("" if p["site_is_a_lead"] else " (site unknown to the app)") for p in miss]
    for e in doc.get("errors") or []:
        L.append(f"\nNot checked: {e['route']}: {e['error']}")
    return "\n".join(L) + "\n"


def _slug(rid: str) -> str:
    return rid.rsplit("/", 1)[-1]


def run(rid: str, *, routes: int = ROUTES, wanted: list[str] | None = None, max_searches: int = MAX_SEARCHES, log=print) -> dict:
    brief = store.read_json(f"{ids.research_prefix(rid)}/brief.json")
    known = app_knowledge(rid)          # read before the open search: the check never feeds itself
    doc = {"research_id": rid, "date": dt.date.today().isoformat(), "model": MODEL, "max_searches": max_searches, "routes": [], "errors": []}
    for crag, route in search_yield.pick_routes(rid, routes, wanted):
        try:
            found = ask(route, crag, brief, max_searches=max_searches)
        except agents.UsageLimitError as e:
            doc["errors"].append({"route": route["id"], "error": str(e)})
            break
        except Exception as e:  # one route failing does not lose the others
            doc["errors"].append({"route": route["id"], "error": f"{type(e).__name__}: {e}"[:300]})
            continue
        doc["routes"].append(compare(route, found, known, qv.route_names(route)))
        log(f"{route['id']}: {len(found['pages'])} pages")
        _write(doc)
    return _write(doc)


def _write(doc: dict) -> dict:
    marks = score(doc)
    stem = f"{OUT}/{doc['date']}-{_slug(doc['research_id'])}"
    store.write_json(f"{stem}.json", doc)
    store.write_bytes(f"{stem}.md", report_md(doc, marks).encode())
    return {"report": f"{stem}.md", **marks}


def newest(rid: str) -> dict | None:
    keys = sorted(k for k in store.list_keys(OUT) if k.endswith(f"-{_slug(rid)}.json"))
    return store.read_json(keys[-1]) if keys else None


RID = {"research_id": {"type": "string"}}


@action("sources.check_run", stage=STAGE,
        summary="Source coverage check: an open search agent looks for every page about a few routes and the result is compared with the app's leads and stored searches (model calls on the subscription, no paid search)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID, "routes": {"type": "integer", "minimum": 1, "maximum": 12},
                               "route_ids": {"type": "array", "items": {"type": "string"}},
                               "max_searches": {"type": "integer", "minimum": 1, "maximum": 12}}})
def check_run(actor, research_id, routes=ROUTES, route_ids=None, max_searches=MAX_SEARCHES):
    try:
        return run(research_id, routes=routes, wanted=route_ids, max_searches=max_searches, log=lambda *_: None)
    except LookupError as e:
        raise ActionError(str(e))


@action("sources.check_get", stage=STAGE,
        summary="The newest source coverage check of a research: per route the pages found, which the app had, the names it does not search under, and the missed pages with a person's verdicts",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": RID})
def check_get(actor, research_id):
    doc = newest(research_id)
    if not doc:
        return {"research_id": research_id, "checked": False}
    v = _verdicts()
    for r in doc["routes"]:
        for p in r["pages"]:
            p["verdict"] = v.get(f"{research_id}|{r['route']}|{p['key']}")
    return {**doc, "checked": True, "marks": score(doc, v)}


@action("sources.check_judge", stage=STAGE,
        summary="Human only: say whether a page the searches missed is useful, not useful, a copy of a page already found, or about another route",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "route", "url", "verdict"],
                "properties": {**RID, "route": {"type": "string"}, "url": {"type": "string"},
                               "verdict": {"enum": list(VERDICTS)}, "note": {"type": "string"}}})
def check_judge(actor, research_id, route, url, verdict, note=None):
    require_human(actor, "judging a page the searches missed")
    doc = newest(research_id)
    k = key_of(url)
    if not doc or not any(r["route"] == route and any(p["key"] == k for p in r["pages"]) for r in doc["routes"]):
        raise ActionError("that page is not in the newest source coverage check of this research")
    v = _verdicts()
    v[f"{research_id}|{route}|{k}"] = {"verdict": verdict, "note": note, "by": actor.get("name"),
                                       "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z"), "url": url}
    store.write_json(VERDICTS_KEY, v)
    return {"saved": True, "marks": score(doc, v)["total"]}

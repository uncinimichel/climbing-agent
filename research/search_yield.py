"""Search-yield eval: which per-route query shapes find route pages worth having?

    python -m research.search_yield <research_id> --routes 8 --max-searches 60 --actor-kind agent
        [--route ROSTER_ROUTE_ID ...] [--template ID ...] [--seed 1] [--no-leads]
        [--backend agent|serpapi] [--rescore RUN_JSON]

1. Routes: the --route ids, else N roster routes flagged for search, spread round-robin over
   the crags (routes whose name is more than generic words, with alternate names, first).
2. Variants: research.query_variants for each route in the brief's languages, every
   template of research/query_templates.json (disabled ones included: this is what measures
   them), or only the --template ids.
3. Schedule: at most --max-searches searches, balanced so every template runs on about the
   same number of routes and every route gets about the same number of templates; the order
   inside a route is shuffled (seeded) so no template is always first.
4. Search: research.search.search (backend agent by default; SerpAPI only if asked), every
   raw reply stored as a capture with its template id. The working file is rewritten after
   every search, so an interrupted run keeps what it did.
5. Score, per template, per template language and per page language (mechanical only, no
   model): results, results ABOUT the route (query_variants.is_about: route or alternate
   name in title or snippet, accent- and case-folded, or the name without its generic words
   next to a tower name), NEW useful pages (about the route, not found by an earlier search
   for the same route in this run, not already a lead), UNIQUE useful pages (about the
   route, not a lead, found by no other template for that route: order-free), and distinct
   new domains (not the site of any lead). Page language is query_variants.guess_lang.
6. Leads: every new useful page is added with leads.add (state found; ask-first sites start
   parked, blocked sites can never be approved), found_via carrying backend, query,
   language, raw capture and template. Nothing is fetched or approved.
7. Report: research-data/_evals/search-yield/<date>-<place>.md + .json, templates ranked by
   new useful pages per search. "-partial" in the name when the run stopped early (usage
   limit: three `claude exited` errors in a row, or interrupted).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import sys
from collections import defaultdict

from research import query_variants as qv
from research import search
from research.core import ids, lineage, store
from research.core.actions import dispatch

OUT = "_evals/search-yield"
ACTOR = {"kind": "agent", "name": "search-yield"}
NUM = 10
USAGE_LIMIT_STREAK = 3


# --- inputs -------------------------------------------------------------------------

def _p(rid: str) -> str:
    return ids.research_prefix(rid)


def roster_routes(rid: str) -> list[tuple[dict, dict]]:
    out = []
    for crag in store.read_json(f"{_p(rid)}/roster.json")["crags"]:
        for r in crag.get("routes") or []:
            out.append((crag, r))
    return out


def pick_routes(rid: str, n: int, wanted: list[str] | None = None, cfg: dict | None = None) -> list[tuple[dict, dict]]:
    cfg = cfg or qv.load_config()
    pairs = roster_routes(rid)
    if wanted:
        by_id = {r["id"]: (c, r) for c, r in pairs}
        missing = [w for w in wanted if w not in by_id]
        if missing:
            raise LookupError(f"not in the roster: {', '.join(missing)}")
        return [by_id[w] for w in wanted]
    by_crag: dict[str, list] = defaultdict(list)
    for c, r in pairs:
        if r.get("search") and qv.core_name(r["name"], cfg):
            by_crag[c["id"]].append((c, r))
    for k in by_crag:
        by_crag[k].sort(key=lambda cr: (-len(qv.route_names(cr[1])), cr[1]["id"]))
    out = []
    while len(out) < n and any(by_crag.values()):
        for k in list(by_crag):
            if by_crag[k] and len(out) < n:
                out.append(by_crag[k].pop(0))
    return out


def known_urls(rid: str) -> tuple[set[str], set[str]]:
    """Normalised URLs and domains of every lead (with the "also:" URLs in their notes)."""
    k = f"{_p(rid)}/leads.json"
    urls = set()
    for lead in (store.read_json(k)["leads"] if store.exists(k) else []):
        if lead.get("url"):
            urls.add(ids.normalise_url(lead["url"]))
        for line in (lead.get("notes") or "").splitlines():
            if line.startswith("also: "):
                urls.add(ids.normalise_url(line[6:].strip()))
    return urls, {search.domain_of(u) for u in urls}


def earlier_search_urls(rid: str) -> set[str]:
    """Normalised URLs of every result of every search stored in this research so far."""
    out = set()
    for k in store.list_keys(f"{_p(rid)}/capture/search"):
        if k.endswith(".results.json"):
            for r in store.read_json(k).get("results") or []:
                if r.get("url"):
                    out.add(ids.normalise_url(r["url"]))
    return out


# --- schedule -----------------------------------------------------------------------

def schedule(per_route: dict[str, list[dict]], max_searches: int, seed: int = 1) -> list[tuple[str, dict]]:
    """[(route_id, variant)] of at most max_searches, balanced: the next pick is always the
    least-run template, then the least-searched route; ties broken by a seeded shuffle.
    Each route's picks are then shuffled (seeded) for the run order."""
    rng = random.Random(seed)
    pool = [(rid, v) for rid, vs in per_route.items() for v in vs]
    rng.shuffle(pool)
    t_count: dict[str, int] = defaultdict(int)
    r_count: dict[str, int] = defaultdict(int)
    picked = []
    while pool and len(picked) < max_searches:
        best = min(range(len(pool)), key=lambda i: (t_count[pool[i][1]["template"]], r_count[pool[i][0]], i))
        rid, v = pool.pop(best)
        t_count[v["template"]] += 1
        r_count[rid] += 1
        picked.append((rid, v))
    by_route: dict[str, list] = defaultdict(list)
    for rid, v in picked:
        by_route[rid].append(v)
    out = []
    for rid in per_route:
        vs = by_route.get(rid, [])
        rng.shuffle(vs)
        out += [(rid, v) for v in vs]
    return out


# --- scoring (pure) -------------------------------------------------------------------

def score(runs: list[dict], ctx: dict[str, tuple[dict, dict]], leads_urls: set[str], leads_domains: set[str],
          survey_urls: set[str], cfg: dict | None = None) -> dict:
    """runs: [{"route", "template", "lang", "query", "results": [...], "error"?}] in run order.
    ctx: route id -> (crag, route). Returns {"pages", "templates", "languages", "page_languages", "totals"}."""
    cfg = cfg or qv.load_config()
    pages = []
    for i, r in enumerate(runs):
        if r.get("error"):
            continue
        crag, route = ctx[r["route"]]
        ignore = qv.route_names(route) + qv.tower_names(crag) + [crag.get("name") or ""]
        for res in r["results"]:
            about, why = qv.is_about(res, route, crag, cfg)
            n = ids.normalise_url(res["url"])
            pages.append({"run": i, "route": r["route"], "template": r["template"], "lang": r["lang"],
                          "query": r["query"], "url": res["url"], "norm": n, "domain": search.domain_of(res["url"]),
                          "title": res.get("title") or "", "snippet": res.get("snippet") or "",
                          "about": about, "why": why, "in_leads": n in leads_urls,
                          "in_earlier_searches": n in survey_urls,
                          "page_lang": qv.guess_lang(res.get("title") or "", res.get("snippet") or "", res["url"],
                                                     ignore=ignore, cfg=cfg)})
    # new = first time this route sees it in this run; unique = only one template found it for the route
    seen: set[tuple[str, str]] = set()
    finders: dict[tuple[str, str], set[str]] = defaultdict(set)
    for p in pages:
        if p["about"]:
            finders[(p["route"], p["norm"])].add(p["template"])
    for p in pages:
        key = (p["route"], p["norm"])
        p["new"] = p["about"] and not p["in_leads"] and key not in seen
        p["unique"] = p["about"] and not p["in_leads"] and finders[key] == {p["template"]}
        if p["about"]:
            seen.add(key)

    def agg(group_of) -> dict:
        out: dict[str, dict] = {}
        for r in runs:
            g = group_of(r)
            if g is None:
                continue
            row = out.setdefault(g, {"searches": 0, "errors": 0, "routes": set(), "results": 0, "about": 0,
                                     "new_useful": 0, "unique_useful": 0, "_domains": set(), "_new_langs": defaultdict(int)})
            if r.get("error"):
                row["errors"] += 1
            else:
                row["searches"] += 1
            row["routes"].add(r["route"])
        for p in pages:
            g = group_of(p)
            if g is None or g not in out:
                continue
            row = out[g]
            row["results"] += 1
            row["about"] += p["about"]
            row["new_useful"] += p["new"]
            row["unique_useful"] += p["unique"]
            if p["new"]:
                row["_new_langs"][p["page_lang"] or "?"] += 1
                if p["domain"] not in leads_domains:
                    row["_domains"].add(p["domain"])
        for g, row in out.items():
            s = row["searches"]
            row["routes"] = len(row["routes"])
            row["new_domains"] = len(row.pop("_domains"))
            row["new_by_page_lang"] = dict(sorted(row.pop("_new_langs").items()))
            row["about_rate"] = round(row["about"] / row["results"], 3) if row["results"] else 0.0
            row["new_useful_per_search"] = round(row["new_useful"] / s, 3) if s else 0.0
            row["unique_useful_per_search"] = round(row["unique_useful"] / s, 3) if s else 0.0
        return out

    templates = agg(lambda r: r["template"])
    ranked = sorted(templates.items(), key=lambda kv: (-kv[1]["new_useful_per_search"],
                                                       -kv[1]["unique_useful_per_search"], -kv[1]["about_rate"], kv[0]))
    shapes = agg(lambda r: r["template"].split("/")[0])
    languages = agg(lambda r: r["lang"])

    new_pages: dict[str, dict] = {}
    for p in pages:
        if p["new"]:
            new_pages.setdefault(p["norm"], p)
    page_langs: dict[str, dict] = {}
    for p in new_pages.values():
        lang = p["page_lang"] or "?"
        row = page_langs.setdefault(lang, {"new_useful_pages": 0, "not_in_any_earlier_search": 0})
        row["new_useful_pages"] += 1
        row["not_in_any_earlier_search"] += not p["in_earlier_searches"]
    totals = {"searches": sum(1 for r in runs if not r.get("error")),
              "errors": sum(1 for r in runs if r.get("error")),
              "results": len(pages), "about": sum(p["about"] for p in pages),
              "distinct_new_useful_pages": len(new_pages),
              "distinct_new_domains": len({p["domain"] for p in new_pages.values()} - leads_domains),
              "italian_route_pages_survey_missed": sum(1 for p in new_pages.values()
                                                       if p["page_lang"] == "it" and not p["in_earlier_searches"])}
    return {"pages": pages, "templates": dict(ranked), "shapes": shapes, "languages": languages,
            "page_languages": page_langs, "totals": totals}


def switch_off_candidates(templates: dict, min_searches: int = 2) -> list[str]:
    """Templates that ran at least min_searches times and found no page no other template found."""
    return [t for t, row in templates.items()
            if row["searches"] >= min_searches and row["unique_useful"] == 0 and row["new_useful"] == 0]


# --- the run --------------------------------------------------------------------------

def _usage_limited(err: str) -> bool:
    return "claude exited" in err or "usage limit" in err.lower() or "rate limit" in err.lower()


def run_eval(research_id: str, *, routes: int = 8, max_searches: int = 60, actor: dict = ACTOR,
             route_ids: list[str] | None = None, templates: list[str] | None = None, seed: int = 1,
             add_leads: bool = True, backend="agent", cfg: dict | None = None, out_stem: str | None = None,
             log=print) -> dict:
    cfg = cfg or qv.load_config()
    brief = store.read_json(f"{_p(research_id)}/brief.json")
    langs = brief.get("languages") or ["en"]
    chosen = pick_routes(research_id, routes, route_ids, cfg)
    ctx = {r["id"]: (c, r) for c, r in chosen}
    per_route = {}
    for c, r in chosen:
        vs = qv.variants(r, c, langs, cfg=cfg, enabled_only=False)
        if templates:
            vs = [v for v in vs if v["template"] in templates or v["shape"] in templates]
        per_route[r["id"]] = vs
    plan = schedule(per_route, max_searches, seed)
    leads_urls, leads_domains = known_urls(research_id)
    before_urls = earlier_search_urls(research_id)
    bname = backend if isinstance(backend, str) else getattr(backend, "__name__", "custom")
    run = lineage.start_run(research_id, "capture", actor,
                            {"search_yield": True, "routes": list(ctx), "max_searches": max_searches,
                             "backend": bname, "seed": seed, "planned": len(plan)})
    date = dt.date.today().isoformat()
    stem = out_stem or f"{date}-{ids.slug(research_id.rsplit('/', 1)[-1])}"
    work_key = f"{OUT}/{stem}.work.json"
    runs, streak, stopped = [], 0, None
    log(f"{len(plan)} searches planned over {len(ctx)} routes ({len({v['template'] for _, v in plan})} templates), run {run}")
    try:
        for i, (rid_, v) in enumerate(plan):
            entry = {"route": rid_, "template": v["template"], "shape": v["shape"], "lang": v["lang"],
                     "query": v["query"], "name": v["name"], "crag_name": v["crag_name"]}
            try:
                res = search.search(v["query"], lang=v["lang"], num=NUM, backend=backend, research_id=research_id,
                                    run=run, actor=actor, template=v["template"])
                entry["results"] = [{k: x.get(k) for k in ("title", "url", "snippet", "date")} for x in res]
                entry["capture"] = search.capture_of(research_id, bname, v["query"], v["lang"], NUM)
                streak = 0
            except search.SearchBudgetError as e:
                entry["error"] = f"refused: {e}"
                stopped = f"search refused: {e}"
            except Exception as e:  # noqa: BLE001 - one failed search is recorded, not fatal
                entry["error"] = f"{type(e).__name__}: {e}"[:500]
                streak = streak + 1 if _usage_limited(entry["error"]) else 0
            runs.append(entry)
            log(f"[{i + 1}/{len(plan)}] {v['template']:<28} {len(entry.get('results') or [])} results"
                + (f"  ERROR {entry['error'][:120]}" if entry.get("error") else ""))
            store.write_json(work_key, {"research_id": research_id, "run": run, "plan": len(plan), "runs": runs})
            if stopped:
                break
            if streak >= USAGE_LIMIT_STREAK:
                stopped = f"usage limit: {streak} `claude exited` errors in a row"
                break
    except KeyboardInterrupt:
        stopped = "interrupted"
    partial = stopped is not None or len(runs) < len(plan)
    scored = score(runs, ctx, leads_urls, leads_domains, before_urls, cfg)

    added = []
    if add_leads:
        done = set()
        for p in scored["pages"]:
            if not p["new"] or p["norm"] in done:
                continue
            done.add(p["norm"])
            r = runs[p["run"]]
            try:
                out = dispatch("leads.add", actor, research_id=research_id, kind="search_result",
                               title=(p["title"] or p["url"])[:300], url=p["url"],
                               language=p["page_lang"] or p["lang"], route=p["route"],
                               notes=f"search-yield {run}: {p['template']}: {p['query']} ({p['why']})",
                               found_via={"backend": bname, "query": p["query"], "lang": p["lang"],
                                          "capture": r.get("capture"), "template": p["template"]})
                lead = out.get("lead") or {}
                added.append({"url": p["url"], "outcome": out["outcome"], "state": lead.get("state"),
                              "permission": (lead.get("permission") or {}).get("status")})
            except Exception as e:  # noqa: BLE001
                added.append({"url": p["url"], "outcome": f"error: {type(e).__name__}: {e}"[:300]})

    doc = {"research_id": research_id, "run": run, "date": date, "backend": bname, "partial": partial,
           "stopped": stopped, "planned": len(plan), "routes": [{"id": r["id"], "name": r["name"], "crag": c["name"],
                                                                 "names": qv.route_names(r),
                                                                 "variants": len(per_route[r["id"]])}
                                                                for c, r in chosen],
           "relevance": "mechanical only (query_variants.is_about); no model judging",
           "totals": scored["totals"], "templates": scored["templates"], "shapes": scored["shapes"],
           "languages": scored["languages"], "page_languages": scored["page_languages"],
           "switch_off_candidates": switch_off_candidates(scored["templates"]),
           "not_run": sorted({v["template"] for vs in per_route.values() for v in vs}
                             - {r["template"] for r in runs}),
           "leads_added": added, "searches": runs,
           "pages": [{k: v for k, v in p.items() if k != "norm"} for p in scored["pages"]]}
    final = stem + ("-partial" if partial else "")
    store.write_json(f"{OUT}/{final}.json", doc)
    store.write_bytes(f"{OUT}/{final}.md", report_md(doc).encode())
    if store.exists(work_key):
        store.delete(work_key)   # the finished file holds every search
    doc["report"] = f"{OUT}/{final}.md"
    return doc


# --- report ---------------------------------------------------------------------------

def _table(rows: dict, first: str) -> list[str]:
    head = (f"| {first} | searches | routes | results | about route | about rate | new useful | "
            "new / search | unique useful | new domains | new pages by page language |")
    out = [head, "|" + "---|" * 11]
    for k, r in rows.items():
        langs = ", ".join(f"{lang} {n}" for lang, n in r["new_by_page_lang"].items()) or "-"
        err = f" (+{r['errors']} err)" if r["errors"] else ""
        out.append(f"| `{k}` | {r['searches']}{err} | "
                   f"{r['routes']} | {r['results']} | {r['about']} | {r['about_rate']:.2f} | {r['new_useful']} | "
                   f"{r['new_useful_per_search']:.2f} | {r['unique_useful']} | {r['new_domains']} | {langs} |")
    return out


def report_md(doc: dict) -> str:
    t = doc["totals"]
    lines = [f"# Search yield: {doc['research_id']} ({doc['date']})" + (" — PARTIAL" if doc["partial"] else ""), "",
             f"Run `{doc['run']}`, backend `{doc['backend']}`, {t['searches']} searches of {doc['planned']} planned"
             + (f", {t['errors']} errors" if t["errors"] else "") + (f". Stopped: {doc['stopped']}." if doc["stopped"] else "."),
             f"Relevance: {doc['relevance']}.", "",
             "## Totals", "",
             f"- results: {t['results']}, about the route: {t['about']}",
             f"- distinct new useful pages (about the route, not a lead before): **{t['distinct_new_useful_pages']}** "
             f"on {t['distinct_new_domains']} sites no lead had",
             f"- Italian-language route pages that no earlier search (survey or queue) had returned: "
             f"**{t['italian_route_pages_survey_missed']}**", "",
             "## Routes", "", "| route | crag | names searched | variants |", "|---|---|---|---|"]
    lines += [f"| {r['name']} | {r['crag']} | {' / '.join(r['names'])} | {r['variants']} |" for r in doc["routes"]]
    lines += ["", "## Per template (ranked by new useful pages per search)", "",
              "*new* = about the route, not a lead, first time this route saw it in this run (run order is "
              "shuffled per route); *unique* = about the route, not a lead, and no other template found it "
              "for that route (order-free).", ""]
    lines += _table(doc["templates"], "template")
    lines += ["", "## Per shape (all languages together)", ""] + _table(doc["shapes"], "shape")
    lines += ["", "## Per query language", ""] + _table(doc["languages"], "lang")
    lines += ["", "## New useful pages by page language (guessed from title and snippet)", "",
              "| page language | new useful pages | not returned by any earlier search |", "|---|---|---|"]
    lines += [f"| {k} | {v['new_useful_pages']} | {v['not_in_any_earlier_search']} |"
              for k, v in sorted(doc["page_languages"].items())]
    lines += ["", "## Switch-off candidates", "",
              "Ran at least twice and found no new or unique useful page: "
              + (", ".join(f"`{x}`" for x in doc["switch_off_candidates"]) or "none") + ".",
              "Small samples: one run per template per route; treat as a first measurement, not a verdict."]
    if doc["not_run"]:
        lines += ["", f"Not run (over the search cap): {', '.join(f'`{x}`' for x in doc['not_run'])}."]
    added = doc["leads_added"]
    if added:
        by = defaultdict(int)
        for a in added:
            by[f"{a['outcome']}/{a.get('state')}/{a.get('permission')}"] += 1
        lines += ["", "## Leads added (state found; nothing fetched or approved)", "",
                  ", ".join(f"{k}: {n}" for k, n in sorted(by.items()))]
    lines += ["", "## New useful pages", "", "| route | template | page lang | url | why |", "|---|---|---|---|---|"]
    seen = set()
    for p in doc["pages"]:
        if p["new"] and p["url"] not in seen:
            seen.add(p["url"])
            lines.append(f"| {p['route'].split('/')[-1]} | `{p['template']}` | {p['page_lang'] or '?'} | {p['url']} | {p['why']} |")
    return "\n".join(lines) + "\n"


def rescore(work_json_key: str, *, cfg: dict | None = None) -> dict:
    """Score a working or finished run file again (no searches): for a partial run or after
    the relevance rule changes."""
    doc = store.read_json(work_json_key)
    rid = doc["research_id"]
    ctx = {r["id"]: (c, r) for c, r in roster_routes(rid)}
    leads_urls, leads_domains = known_urls(rid)
    return score(doc.get("runs") or doc.get("searches"), ctx, leads_urls, leads_domains, earlier_search_urls(rid), cfg)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m research.search_yield", description=__doc__.split("\n\n")[0])
    ap.add_argument("research_id")
    ap.add_argument("--routes", type=int, default=8)
    ap.add_argument("--max-searches", type=int, default=60)
    ap.add_argument("--route", action="append", default=[], help="roster route id (repeatable); default: picked")
    ap.add_argument("--template", action="append", default=[], help="template id or shape (repeatable); default: all")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--no-leads", action="store_true", help="do not add the new useful pages as leads")
    ap.add_argument("--backend", default="agent", choices=list(search.BACKENDS))
    ap.add_argument("--actor-kind", default="agent", choices=["agent"], help="always agent: no human decisions")
    ap.add_argument("--actor-name", default=ACTOR["name"])
    ap.add_argument("--dry-run", action="store_true", help="print the schedule only")
    a = ap.parse_args(argv)
    actor = {"kind": a.actor_kind, "name": a.actor_name}
    if a.dry_run:
        cfg = qv.load_config()
        langs = store.read_json(f"{_p(a.research_id)}/brief.json").get("languages") or ["en"]
        chosen = pick_routes(a.research_id, a.routes, a.route or None, cfg)
        per = {r["id"]: [v for v in qv.variants(r, c, langs, cfg=cfg, enabled_only=False)
                         if not a.template or v["template"] in a.template or v["shape"] in a.template]
               for c, r in chosen}
        plan = schedule(per, a.max_searches, a.seed)
        for rid_, v in plan:
            print(f"{rid_:<55} {v['template']:<28} {v['query']}")
        print(f"{len(plan)} searches; {sum(len(x) for x in per.values())} variants in all")
        return 0
    doc = run_eval(a.research_id, routes=a.routes, max_searches=a.max_searches, actor=actor,
                   route_ids=a.route or None, templates=a.template or None, seed=a.seed,
                   add_leads=not a.no_leads, backend=a.backend)
    t = doc["totals"]
    print(f"{t['searches']} searches, {t['distinct_new_useful_pages']} new useful pages, "
          f"{t['italian_route_pages_survey_missed']} Italian route pages no earlier search had -> {doc['report']}"
          + (" (PARTIAL)" if doc["partial"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())

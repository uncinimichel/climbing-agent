"""Names: the other names a route goes by, and routes missing from the route list.

Why (measured 2026-12-10, README "More search experiments"): a route list built from one
catalogue searches every route under that catalogue's title, and misses routes the catalogue
does not hold. At Passo Sella every route was searched under Camptocamp's French title and
about half the routes other sites list were missing.

How: a few place-level searches bring back many pages about climbing at the place. A model
reads each result's title, address and line of text and says which listed route it is about
and what the page calls it, or names a route that is not listed. Code then keeps only names
that are really written on the page it cites. Nothing here changes the route list on its
own (review, 2026-12-10: a wrong merge is where one route's descent gets attached to
another): every name and every missing route is a proposal a person accepts or rejects.

    names.propose   run the searches and write the proposals (agent or person)
    names.list      the proposals with the decision on each
    names.decide    accept or reject one (person only)

An accepted other name is added to the route's other names, which the per-route searches
already use (research.query_variants). An accepted missing route is added to the route
list with its name and the page that names it, nothing else, and is ticked for search.

Files, under the research: names/search/q<i>.json (never repeated once stored),
names/read.json (what the model said per page), names/proposals.json, names/decisions.json.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from urllib.parse import urlparse

from research import search
from research.core import agents, ids, lineage, store
from research.core.actions import action, require_human
from research.core.schemas import validate

MODEL = "sonnet"       # proposals are checked by code and decided by a person
QUERIES = 10
RESULTS = 100
CHUNK = 40
CALL = None            # tests swap the model call: (prompt, model, tools) -> text
SEARCH = None          # tests swap the search call: (query, results) -> ([pages], cost)
RID = {"research_id": {"type": "string"}}

P_QUERIES = """You are collecting every web page about rock climbs at one place.

Place: {place}
Its peaks and crags: {crags}

Write {n} web search queries that between them return the most different pages about climbing
routes here: route descriptions, topos, trip reports, logbooks, forum threads, guide and club
pages, guidebooks, videos. Name the peaks as each language writes them. Spread the queries
over the peaks, the languages climbers of the area write in ({languages}), and the kinds of
page. A query may be written as the heading or first line of the page wanted.
Reply with one JSON array of strings only.
"""

P_READ = """Search results for climbing pages at {place}. For each result say which climbing route it
is about, using only its title, address and line of text. Do not use what you know of the
place, and do not guess.

Routes already listed (peak or crag: routes):
{routes}

For each result that is about ONE climbing route, give:
  "n"     the result's number
  "route" the listed route's name exactly as written above, or null when the route is not listed
  "crag"  the peak or crag exactly as written above (the nearest one for a route not listed)
  "name"  the route's name copied exactly as this result writes it
  "kind_on_page"  what the result itself calls the climb ("boulder problem", "trad route", "sport route",
          "multi-pitch", ...), copied as written; "" when the result does not say. Do not work it out
          from a grade or from what you know.
When the result writes a listed route with a different spelling ("El Navegante" for the listed "El Navigante"),
still give that listed route in "route" and the spelling the result uses in "name": it is offered as another
name for the route, a person decides. Leave out a result whose page is about another crag or place than this one.
Leave out results about a peak, an area, several routes, a via ferrata, a walk, or nothing
to do with climbing here. Two routes on the same face that share a first ascensionist's name
are different routes: say "route": null unless the result plainly means the listed one.
Reply with one JSON array only: [{{"n": 1, "route": "...", "crag": "...", "name": "...", "kind_on_page": "..."}}]

{rows}
"""


def _p(rid: str) -> str:
    return f"{ids.research_prefix(rid)}/names"


def fold(s: str) -> str:
    """Lower case, accents dropped, anything but letters and digits to one space."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


LEAD_WORDS = {"via", "voie", "route", "ruta", "weg", "la", "le", "il", "the", "der", "die"}


def core(name: str) -> str:
    """The name without the word for "route" in front ("Via Tissi", "Voie Tissi" and "Tissi"
    are one name written three ways): used to group proposals, never to decide a match."""
    w = fold(name).split()
    while len(w) > 1 and w[0] in LEAD_WORDS:
        w = w[1:]
    return " ".join(w)


def written_on(name: str, page: dict) -> bool:
    """The name is written in the page's title or line of text (whole words)."""
    n = fold(name)
    return bool(n) and f" {n} " in f" {fold(page.get('title', '') + ' ' + page.get('snippet', ''))} "


CLOSE_LEAD = LEAD_WORDS | {"el", "los", "las", "les", "lo", "un", "una", "l", "de", "du"}


def close_core(name: str) -> str:
    """Folded name for comparing spellings: lead words (via, voie, el, the...), the number a wiki
    line starts with and a length like "65m" are dropped. Never used for the id."""
    w = fold(name).split()
    while w and w[0].isdigit():
        w = w[1:]
    w = [x for x in w if not re.fullmatch(r"\d+m", x)]
    while len(w) > 1 and w[0] in CLOSE_LEAD:
        w = w[1:]
    return " ".join(w)


def _stem(s: str) -> str:
    """Drop a plural s and a gender/number vowel at the end: valencianos, valenciana -> valencian."""
    s = s.replace(" ", "")
    if len(s) > 4 and s.endswith("s"):
        s = s[:-1]
    if len(s) > 4 and s[-1] in "aoe":
        s = s[:-1]
    return s


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def closeness(a: str, b: str) -> str | None:
    """How two route names are close, or None. Measure: after folding case, accents,
    punctuation and lead words, (1) the same words; (2) one letter apart (two for names of 12+
    letters), both 6+ letters long; (3) the same once a plural or gender ending (-s, -a, -o, -e)
    is dropped; (4) one name is the other with words added at the front or back (the added
    words make a different route: "Orange Blossom" / "Orange Blossom Special"; the shorter must
    have 5+ letters). Only a warning for a person: nothing is merged on it."""
    x, y = close_core(a), close_core(b)
    if not x or not y:
        return None
    if x == y:
        return "same_words"
    xs, ys = x.replace(" ", ""), y.replace(" ", "")
    if min(len(xs), len(ys)) >= 6 and edit_distance(x, y) <= (2 if min(len(xs), len(ys)) >= 12 else 1):
        return "spelling"
    if min(len(xs), len(ys)) >= 5 and _stem(x) == _stem(y):
        return "ending"
    xw, yw = x.split(), y.split()
    for short, long_, how in ((xw, yw, "this_is_part_of_listed"), (yw, xw, "listed_is_part_of_this")):
        if len(short) < len(long_) and len("".join(short)) >= 5 and any(long_[i:i + len(short)] == short for i in range(len(long_) - len(short) + 1)):
            return how
    return None


def close_to(name: str, crag: dict, own_id: str | None = None) -> list[dict]:
    """The routes of the same crag (names and other names) this name is close to."""
    out, seen = [], set()
    for r in crag.get("routes") or []:
        if r["id"] == own_id or r["id"] in seen:
            continue
        for n in [r["name"], *(r.get("other_names") or [])]:
            how = closeness(name, n)
            if how:
                seen.add(r["id"])
                out.append({"route_id": r["id"], "name": r["name"], "how": how})
                break
    return out[:6]


def match_text(name: str, page: dict, width: int = 80) -> str:
    """About `width` characters of the page's title or line of text around where the name is
    written ("" when it is not written in one of them whole)."""
    for field in ("title", "snippet"):
        t = page.get(field) or ""
        flat = "".join((unicodedata.normalize("NFKD", ch)[:1] or ch).lower() for ch in t)
        words = [re.escape(w) for w in fold(name).split()]
        m = re.search(r"(?<![a-z0-9])" + r"[^a-z0-9]+".join(words) + r"(?![a-z0-9])", flat) if words else None
        if m:
            a = max(0, m.start() - (width - (m.end() - m.start())) // 2)
            b = min(len(t), a + max(width, m.end() - m.start()))
            a = max(0, min(a, b - width))
            return ("…" if a else "") + t[a:b].strip() + ("…" if b < len(t) else "")
    return ""


PLACE_WORDS = {"falesia", "parete", "settore", "sector", "secteur", "pilastro", "pilier", "pillar", "buttress", "boulders",
               "klettergarten", "national", "nazionale", "sportiva", "climbing", "escalade", "montagne", "mountain", "aiguille"}


def at_this_place(page: dict, labels: list[str]) -> bool:
    """The page's title, line of text or address shows one of the labels (the crag's names and
    the parts of them split at a dash, the place's short name), accents and case folded: as
    written, with other spacing ("Fair Head" / "Fairhead"), or all its words in any order."""
    hay = fold(f"{page.get('title', '')} {page.get('snippet', '')} {page.get('url', '')}")
    flat = hay.replace(" ", "")
    for lab in labels:
        f = fold(lab)
        if len(f.replace(" ", "")) < 4:
            continue
        words = {w for w in hay.split()}
        # as written, spaced differently, or the same words in another order ("Gorropu (Gole di)")
        if f" {f} " in f" {hay} " or f.replace(" ", "") in flat or all(w in words for w in f.split() if len(w) >= 3):
            return True
        # its longest word, when that is a name and not a word for a kind of place: the label
        # "Gole di Gorropu" on a page that writes "Gola di Gorropu" (Hotel Supramonte, 2026-12-10)
        own = max((w for w in f.split() if len(w) >= 6 and w not in PLACE_WORDS), key=len, default=None)
        if own and own in words:
            return True
    return False


def place_labels(crag: dict, place_names: list[str] | None) -> list[str]:
    labs = [crag["name"], *re.split(r"\s+[-–—]\s+", crag["name"]), *(crag.get("other_names") or []), *(place_names or [])]
    return [x for x in labs if x]


def _site(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _json(text: str, opener: str = "["):
    closer = "]" if opener == "[" else "}"
    i, j = text.find(opener), text.rfind(closer)
    if i < 0 or j <= i:
        raise ValueError("no JSON in the model's reply")
    return json.loads(text[i:j + 1])


def _call(prompt: str) -> str:
    return (CALL or agents.claude_call)(prompt, MODEL, [])


def _search(query: str, results: int, ctx: dict | None = None):
    """The index with many results a query; when it cannot run (no key, no credit, its daily
    limit), Google with ten results, so the stage still proposes something and says so."""
    if SEARCH:
        return SEARCH(query, results)
    try:
        return search.exa_call("search", {"query": query, "numResults": results,
                                          "contents": {"highlights": {"numSentences": 1, "highlightsPerUrl": 1}}})
    except Exception as e:
        from research.stages import routesearch
        backend = routesearch.google_backend()
        if not backend or not ctx:
            raise
        rows = search.search(query, lang=ctx["lang"], num=10, backend=backend, research_id=ctx["rid"], run=ctx["run"], actor=ctx["actor"])
        ctx.setdefault("notes", []).append(f"index not run ({type(e).__name__}): Google used, ten results a query")
        return [{"url": r["url"], "title": r.get("title") or "", "snippet": r.get("snippet") or ""} for r in rows], 0.0


def _pid(kind: str, route_id: str | None, crag_id: str, name: str) -> str:
    return "N-" + hashlib.sha256(f"{kind}|{route_id}|{crag_id}|{core(name)}".encode()).hexdigest()[:10]


def _pages(rid: str, place: str, crags: list[dict], languages: list[str], queries: int, results: int, ctx: dict | None = None) -> tuple[list[dict], float]:
    base = f"{_p(rid)}/search"
    qk = f"{base}/queries.json"
    if not store.exists(qk):
        got = _json(_call(P_QUERIES.format(n=queries, place=place, languages=", ".join(languages),
                                           crags="; ".join(c["name"] for c in crags[:25]))))
        store.write_json(qk, {"queries": [str(q) for q in got if str(q).strip()][:queries]})
    pages, cost = {}, 0.0
    for i, q in enumerate(store.read_json(qk)["queries"][:queries]):
        k = f"{base}/q{i}.json"
        if not store.exists(k):   # a stored search is never repeated
            found, c = _search(q, results, ctx)
            store.write_json(k, {"query": q, "pages": found, "cost": c})
        d = store.read_json(k)
        cost += d.get("cost") or 0
        for pg in d["pages"]:
            if pg.get("url"):
                pages.setdefault(pg["url"], {"url": pg["url"], "title": pg.get("title") or "", "snippet": pg.get("snippet") or ""})
    return list(pages.values()), cost


def _read(rid: str, place: str, crags: list[dict], pages: list[dict]) -> dict:
    """What the model said about each page, kept by address so a page is read once."""
    k = f"{_p(rid)}/read.json"
    done = store.read_json(k) if store.exists(k) else {}
    todo = [pg for pg in pages if pg["url"] not in done]
    listing = "\n".join(f"{c['name']}: " + "; ".join(r["name"] for r in c["routes"]) for c in crags if c.get("routes"))
    for i in range(0, len(todo), CHUNK):
        chunk = todo[i:i + CHUNK]
        rows = "\n".join(f"{n}. {pg['title'][:110]} | {pg['url']} | {pg['snippet'][:160]}" for n, pg in enumerate(chunk, 1))
        try:
            got = _json(_call(P_READ.format(place=place, routes=listing, rows=rows)))
        except Exception:   # one unreadable reply does not lose the rest; the chunk is read on the next run
            continue
        said = {v["n"]: v for v in got if isinstance(v, dict) and isinstance(v.get("n"), int)}
        for n, pg in enumerate(chunk, 1):
            v = said.get(n)
            done[pg["url"]] = ({"route": v.get("route"), "crag": str(v.get("crag") or ""), "name": str(v.get("name") or ""),
                                "kind_on_page": " ".join(str(v.get("kind_on_page") or "").split())[:60]}
                               if v else None)
        store.write_json(k, done)
    return done


def proposals_from(crags: list[dict], pages: list[dict], said: dict, place_names: list[str] | None = None,
                   dropped: list[dict] | None = None) -> list[dict]:
    """Turn what the model said into proposals, keeping only names written on the page cited.
    A missing route is also kept only when that page shows the crag or the place (title, line of
    text or address); the ones that fail are appended to `dropped` (name, crag, pages) so a person
    sees what was left out. Pure: no model, no search."""
    left_out: dict[str, dict] = {}
    by_name = {(c["name"], r["name"]): (c, r) for c in crags for r in c.get("routes") or []}
    by_route = {r["name"]: (c, r) for c in crags for r in c.get("routes") or []}
    crag_by_name = {fold(c["name"]): c for c in crags}
    every = [(c, r) for c in crags for r in c.get("routes") or []]
    out: dict[str, dict] = {}
    for pg in pages:
        v = said.get(pg["url"])
        if not v or not v.get("name") or not written_on(v["name"], pg):
            continue
        name = " ".join(v["name"].split())
        hit = by_name.get((v.get("crag"), v.get("route"))) or by_route.get(v.get("route"))
        if hit:
            crag, route = hit
            known = {core(route["name"])} | {core(n) for n in route.get("other_names") or []}
            if core(name) in known:
                continue
            kind, route_id = "other_name", route["id"]
        else:
            crag = crag_by_name.get(fold(v.get("crag") or ""))
            if crag is None:
                continue
            if any(core(name) in ({core(r["name"])} | {core(n) for n in r.get("other_names") or []}) for r in crag.get("routes") or []):
                continue   # already listed on this crag under that name
            kind, route_id = "new_route", None
        pid = _pid(kind, route_id, crag["id"], name)
        if kind == "new_route" and not at_this_place(pg, place_labels(crag, place_names)):
            d = left_out.setdefault(pid, {"id": pid, "name": name, "crag": crag["name"], "pages": []})
            d["pages"].append({"url": pg["url"], "title": pg["title"][:200]})
            continue
        p = out.setdefault(pid, {"id": pid, "kind": kind, "route_id": route_id, "route": hit[1]["name"] if hit else None,
                                 "crag_id": crag["id"], "crag": crag["name"], "name": name, "written_as": [], "evidence": []})
        if name not in p["written_as"]:
            p["written_as"].append(name)
        if len(p["evidence"]) < 8 and pg["url"] not in {e["url"] for e in p["evidence"]}:
            p["evidence"].append({"url": pg["url"], "title": pg["title"][:200], "snippet": pg["snippet"][:300],
                                  "match": match_text(name, pg), "kind_on_page": v.get("kind_on_page") or ""})
    for p in out.values():
        p["sites"] = sorted({_site(e["url"]) for e in p["evidence"]})
        p["kind_on_page"] = " / ".join(dict.fromkeys(e["kind_on_page"] for e in p["evidence"] if e["kind_on_page"]))
        crag = next(c for c in crags if c["id"] == p["crag_id"])
        p["close_to"] = close_to(p["name"], crag, p["route_id"])
        f = fold(p["name"])
        # the same words name another listed route: the person must see that before accepting
        p["also_names"] = sorted({f"{c['name']}: {r['name']}" for c, r in every if r["id"] != p["route_id"]
                                  and (f == fold(r["name"]) or f" {f} " in f" {fold(r['name'])} "
                                       or f in {fold(n) for n in r.get("other_names") or []})})[:6]
    if dropped is not None:
        dropped.extend(d for pid, d in left_out.items() if pid not in out)
    return sorted(out.values(), key=lambda p: (p["kind"], -len(p["sites"]), p["crag"], p["name"]))


def _decisions(rid: str) -> dict:
    k = f"{_p(rid)}/decisions.json"
    return store.read_json(k) if store.exists(k) else {}


def _with_decisions(rid: str, props: list[dict]) -> list[dict]:
    dec = _decisions(rid)
    return [{**p, "decision": dec.get(p["id"])} for p in props]


@action("names.propose", stage="roster",
        summary="Search the place and propose, for a person to decide, the other names its routes go by and routes missing from the list",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID, "queries": {"type": "integer", "minimum": 1, "maximum": 20},
                               "results": {"type": "integer", "minimum": 10, "maximum": 100}}})
def propose(actor, research_id, queries=QUERIES, results=RESULTS):
    rid = research_id
    pre = ids.research_prefix(rid)
    brief = store.read_json(f"{pre}/brief.json")
    crags = store.read_json(f"{pre}/roster.json")["crags"]
    place = brief["place"].get("name") or brief["place"].get("query")
    run = lineage.start_run(rid, "roster", actor, {"names": True, "queries": queries, "results": results})
    ctx = {"rid": rid, "run": run, "actor": actor, "lang": (brief.get("languages") or ["en"])[0]}
    pages, cost = _pages(rid, place, crags, brief.get("languages") or ["en"], queries, results, ctx)
    said = _read(rid, place, crags, pages)
    short = [brief["place"].get("name"), brief["place"].get("query"), (brief["place"].get("query") or "").split(",")[0]]
    dropped: list[dict] = []
    props = proposals_from(crags, pages, said, [x for x in dict.fromkeys(short) if x], dropped)
    store.write_json(f"{_p(rid)}/proposals.json", {"research_id": rid, "run": run, "at": lineage.now(), "pages": len(pages),
                                                   "pages_read": sum(1 for u in said if said[u] is not None or u in said),
                                                   "search_cost": round(cost, 4), "dropped_not_at_this_place": dropped, "proposals": props})
    return {"research_id": rid, "run": run, "stage": "names", "pages": len(pages), "search_cost": round(cost, 4), "notes": sorted(set(ctx.get("notes") or [])),
            "other_names": sum(p["kind"] == "other_name" for p in props),
            "new_routes": sum(p["kind"] == "new_route" for p in props),
            "close_to_listed": sum(bool(p["close_to"]) for p in props),
            "dropped_not_at_this_place": {"count": len(dropped), "names": [d["name"] for d in dropped]}}


@action("names.list", stage="roster", summary="The proposed other names and missing routes of a research, with the decision on each",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": {**RID}})
def list_(actor, research_id):
    k = f"{_p(research_id)}/proposals.json"
    doc = store.read_json(k) if store.exists(k) else {"proposals": [], "pages": 0}
    props = _with_decisions(research_id, doc["proposals"])
    return {"research_id": research_id, "pages": doc.get("pages", 0), "at": doc.get("at"), "proposals": props, "dropped_not_at_this_place": doc.get("dropped_not_at_this_place", []),
            "waiting": sum(1 for p in props if not p["decision"])}


@action("names.decide", stage="roster", summary="Accept or reject one proposed name or missing route (person only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "id", "decision"],
                "properties": {**RID, "id": {"type": "string"}, "decision": {"enum": ["accept", "reject"]},
                               "note": {"type": "string"}}})
def decide(actor, research_id, id, decision, note=None):
    require_human(actor, "deciding a route's other name or a missing route")
    rid = research_id
    doc = store.read_json(f"{_p(rid)}/proposals.json")
    p = next((x for x in doc["proposals"] if x["id"] == id), None)
    if p is None:
        raise LookupError(f"no such proposal: {id}")
    dec = _decisions(rid)
    dec[id] = {"decision": decision, "note": (note or "").strip() or None, "by": actor.get("name"), "at": lineage.now(),
               "kind": p["kind"], "route_id": p["route_id"], "crag_id": p["crag_id"], "name": p["name"],
               "evidence": [e["url"] for e in p["evidence"]]}
    store.write_json(f"{_p(rid)}/decisions.json", dec)
    changed = apply(actor, rid)
    return {"research_id": rid, "id": id, "decision": decision, "route_list_changed": changed}


def accepted_names(rid: str) -> dict[str, list[str]]:
    """route id -> the other names a person accepted for it."""
    out: dict[str, list[str]] = {}
    for d in _decisions(rid).values():
        if d["decision"] == "accept" and d["kind"] == "other_name":
            out.setdefault(d["route_id"], []).append(d["name"])
    return out


def add_to(crags: list[dict], names: dict[str, list[str]]) -> bool:
    """Add accepted names to the routes' other names. True when anything changed."""
    changed = False
    for c in crags:
        for r in c.get("routes") or []:
            for n in names.get(r["id"], []):
                if n != r["name"] and n not in r["other_names"]:
                    r["other_names"].append(n)
                    changed = True
    return changed


SOURCE = "named_on_pages"   # a route a person accepted from pages that name it; no catalogue holds it


def add_routes(crags: list[dict], decisions: dict, flt: dict) -> bool:
    """Add the missing routes a person accepted (and take out one rejected after being
    accepted). Such a route carries only its name and the page that names it: no grade, no
    length, nothing inferred. It is ticked, so the per-route searches run for it."""
    from research.stages import roster
    changed = False
    by_crag = {c["id"]: c for c in crags}
    for pid, d in decisions.items():
        if d["kind"] != "new_route" or d["crag_id"] not in by_crag:
            continue
        c = by_crag[d["crag_id"]]
        mine = [r for r in c["routes"] if any(s["source"] == SOURCE and s.get("source_id") == pid for s in r["sources"])]
        if d["decision"] == "accept" and not mine:
            base = f"{c['id']}/{ids.slug(d['name'])}"
            r = {"id": base if all(x["id"] != base for x in c["routes"]) else f"{base}-{pid.lower()}", "name": d["name"],
                 "other_names": [], "grade": None, "pitches": None, "length_m": None,
                 "sources": [{"source": SOURCE, "source_id": pid, "url": (d.get("evidence") or [None])[0]}],
                 "ticked": True, "search": True}
            roster._flag(r, flt)
            c["routes"].append(r)
            changed = True
        elif d["decision"] == "reject" and mine:
            c["routes"] = [r for r in c["routes"] if r not in mine or len(r["sources"]) > 1]
            changed = True
    return changed


def apply(actor, rid: str) -> bool:
    """Write the accepted names into the stored route list (a rejected name that was accepted
    before is taken out again)."""
    k = f"{ids.research_prefix(rid)}/roster.json"
    doc = store.read_json(k)
    changed = add_to(doc["crags"], accepted_names(rid))
    rejected = {(d["route_id"], d["name"]) for d in _decisions(rid).values() if d["decision"] == "reject" and d["kind"] == "other_name"}
    for c in doc["crags"]:
        for r in c.get("routes") or []:
            keep = [n for n in r["other_names"] if (r["id"], n) not in rejected]
            if keep != r["other_names"]:
                r["other_names"], changed = keep, True
    changed = add_routes(doc["crags"], _decisions(rid), store.read_json(f"{ids.research_prefix(rid)}/brief.json").get("route_filter") or {}) or changed
    if changed:
        run = lineage.start_run(rid, "roster", actor, {"names_applied": True})
        env = doc.get("lineage") or {}
        doc["lineage"] = lineage.envelope(research_id=rid, run=run, stage="roster", actor=actor,
                                          derived_from=env.get("derived_from", []))
        validate("roster", doc)
        store.write_json(k, doc)
    return changed

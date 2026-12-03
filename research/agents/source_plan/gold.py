"""Source plan agent gold: one item per SITE, built mechanically from a small saved copy of it.

    agent/.venv/bin/python -m research.agents.source_plan.gold fetch [--max-sites N]   # polite, resumable
    agent/.venv/bin/python -m research.agents.source_plan.gold build [--dry-run]       # offline

The agent's job is to face a site it has never seen and say which links under it to fetch.
Sites differ, but the ways of getting to their climbing pages are few. So each site is
labelled by its NAVIGATION STYLE, worked out in code from the saved copy, and the eval is
judged per style (the item's "source" label):

    single          the entry page is (almost) the only climbing page: one article
    list            climbing pages are linked straight from the entry page
    deep            most climbing pages are two or more link steps down (area -> crag -> route)
    paged           the index is split over numbered or "older posts" pages
    needs_browser   at least half of the pages are drawn by script (the mechanical tag)

`has_search` (a search box on the entry page) is recorded as information: a plain fetcher
cannot type into a search box, so a site reachable only that way shows up as low `reached`.

Candidate sites: the earlier survey of climbing sites (ingest/research/costa-blanca/evals.json,
verdicts that allow reading) and the sites of the prose drafts. Never a database site (those
have hand-written scrapers and never get a plan), never multi-pitch.com (held out from every
tuning set), never a site its permission or robots.txt refuses (research.fetch decides; a
refusal skips the site and is listed in skipped.json).

The saved copy ("snapshot"): breadth first from the entry address, same site, HTML only, at
most MAX_PAGES pages and MAX_DEPTH link steps, at most one request per second per site
(research.fetch). Pages are cached under research-data/_gold/source_plan/site-cache/ (git-ignored).

Page labels, by code, from the page's visible text (clean_html minimal) after leaving out the lines that
repeat on most of the site's pages (menus, sidebars, footers): "climbing" (at least MIN_GRADES
strict grade tokens and MIN_WORDS route words such as pitch, abseil, approach, first ascent), "other" (no grade token and no climbing word),
else "unclear" (never counted either way). The site's root and address variants (query strings, tag
and category listings, feeds) become "index" (mark_indexes): never a target.

KNOWN LIMIT (2026-12-03): these code-made labels are not reliable enough for a gate. On the
dev sites about half of the "climbing" targets are really list pages, rankings, a blog index
or a grades explainer, and telling a route page from a list page by counting links fails
both ways (route pages link to each other). The replay and the styles are sound; the truth
labels need a reader (a person, or a separate labelling agent that reads each page).

An item: {"id", "source": style, "kind", "domain", "tags",
          "input": the agent's input (outlines of the entry page and up to 4 sample pages),
          "expected": {"start", "style", "has_search", "needs_browser", "needs_browser_reason",
                       "pages": [{"url", "depth", "label", "sample", "links": [url]}]}}.
Split: a stable hash of the domain. Written to research-data/_gold/source_plan/
{items.jsonl, split.json, skipped.json}.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

from research.agents.extraction import gold_web as W
from research.core import evalkit, store
from research.source_plans import engine
from research.stages import capture

OUT = "_gold/source_plan"
SURVEY = Path(__file__).resolve().parents[3] / "ingest" / "research" / "costa-blanca" / "evals.json"
READABLE = ("prose-only", "build-adapter", "metadata-only")
NEVER = {"multi-pitch.com"}
MAX_PAGES, MAX_DEPTH, MAX_SAMPLES = 24, 2, 4
MIN_GRADES, MIN_WORDS, MIN_CLIMBING_PAGES = 3, 2, 2
BOILERPLATE_SHARE = 0.6
STYLES = ("single", "list", "deep", "paged", "needs_browser")
# Strict grade tokens for labelling: a bare digit or a lone "I"/"V" is not evidence of climbing.
GRADE_TOKEN = re.compile(
    r"(?<![\w.])(?:[3-9][abc][+-]?(?:/[3-9]?[abc][+-]?)?|5\.\d{1,2}[abcd]?(?![\d])|(?:IX|VIII|VII|VI|IV|III)[+-]?|V[+-]"
    r"|(?:TD|ED|MD|BD)[+-]?|A[0-4](?![\w])|(?:HVS|VS|E[1-9]))(?![\w])")
# Any climbing word (a page with none, and no grade, is "other") ...
WORDS = re.compile(
    r"\b(?:pitch(?:es)?|multi-?pitch|largos?|longueurs?|seill[aä]ngen?|tiros?|v[ií]as?|routes?|voies?|climb(?:ing|s)?|"
    r"escalada|escalade|arrampicata|klettern|kletterroute|rappel|r[aá]pel|abseil|reuni[oó]n(?:es)?|relais|soste|"
    r"crag|sector|topo|croquis|rese[ñn]a|friends|fisureros|parabolts?|spits?)\b", re.I)
# ... and the words that describe a route or a crag, which a "climbing" page must have: the
# general ones (climbing, route, via, escalada, klettern) also fill shops, menus and tag clouds.
ROUTE_WORDS = re.compile(
    r"\b(?:pitch(?:es)?|multi-?pitch|largos?|longueurs?|seill[aä]ngen?|tiros? de cuerda|rappel(?:s|er)?|r[aá]pel(?:es)?|"
    r"abseil\w*|reuni[oó]n(?:es)?|relais|soste|croquis|rese[ñn]as?|fisureros|friends|parabolts?|spits?|"
    r"erstbegeh\w*|first ascent|primera ascensi[oó]n|aperturistas?|apritori|ouvreurs?|"
    r"approach|aproximaci[oó]n|zustieg|avvicinamento|descenso|abstieg|discesa)\b", re.I)
PAGED = re.compile(r"(?:[?&](?:page|paged|start|offset|updated-max)=|/page/\d+/?(?:$|\?)|[?&]max-results=)", re.I)
FEED = re.compile(r"/feeds?/|alt=json|\.json(?:\?|$)|/wp-json/|/api/", re.I)
SKIP_EXT = re.compile(r"\.(?:jpe?g|png|gif|webp|svg|pdf|zip|gpx|kml|mp4|css|js|xml|rss)(?:\?|$)", re.I)


def _h(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()


def split_of(domain: str) -> str:
    return "dev" if int(_h(f"source-plan-split:{domain}"), 16) % 2 == 0 else "test"


def candidates() -> list[dict]:
    """[{"domain", "start"}]: sites to snapshot, in a stable order, databases and NEVER left out."""
    skip = capture.scraper_domains() | NEVER
    out: dict[str, str] = {}
    if SURVEY.exists():
        for r in json.loads(SURVEY.read_text())["evals"]:
            d = engine.domain_of("https://" + r["domain"])
            if r.get("verdict") in READABLE and r.get("render") != "json-api":
                eg = [u for u in (r.get("example_crag_url"), r.get("example_route_list_url"))
                      if isinstance(u, str) and u.startswith("http") and not FEED.search(u)]
                out.setdefault(d, eg[0] if eg else f"https://{r['domain']}/")
    drafts = f"{W.OUT}/prose-drafts.jsonl"
    if store.exists(drafts):
        for row in store.read_jsonl(drafts):
            if row.get("url"):
                out.setdefault(engine.domain_of(row["url"]), row["url"])
    return [{"domain": d, "start": u} for d, u in sorted(out.items())
            if d and d not in skip and not any(d.endswith("." + s) for s in skip)
            and isinstance(u, str) and u.startswith("http") and engine.same_site(u, d)]


def snap_key(domain: str) -> str:
    return f"{OUT}/snapshots/{domain}.json"


def snapshot(domain: str, start: str, cache: W.PageCache) -> dict:
    """Breadth first from `start`: {"domain", "start", "pages": [{"url", "depth", "links"}]}.
    Raises W.Blocked when the site refuses."""
    queue, seen, pages = deque([(start, 0)]), {start}, []
    while queue and len(pages) < MAX_PAGES:
        url, depth = queue.popleft()
        raw = cache.get(url)
        if raw is None:
            continue
        links = [u for u in engine.links(raw, url) if engine.same_site(u, domain) and not SKIP_EXT.search(u)]
        pages.append({"url": url, "depth": depth, "links": links[:300]})
        if depth < MAX_DEPTH:
            for u in links:
                if u not in seen:
                    seen.add(u)
                    queue.append((u, depth + 1))
    return {"domain": domain, "start": start, "pages": pages}


def fetch(max_sites: int | None = None, *, cache: W.PageCache | None = None, log=print,
          shard: tuple[int, int] = (0, 1)) -> dict:
    """Snapshot every candidate that has none yet (resumable). A refusal skips the site."""
    cache = cache or W.PageCache("source-plan-sites", max_requests=5000)
    cache.prefix = f"{OUT}/site-cache"
    done, refused = [], []
    for i, c in enumerate(candidates()):
        if i % shard[1] != shard[0]:
            continue
        if store.exists(snap_key(c["domain"])):
            continue
        if max_sites is not None and len(done) + len(refused) >= max_sites:
            break
        try:
            snap = snapshot(c["domain"], c["start"], cache)
        except W.Blocked as e:
            snap = {"domain": c["domain"], "start": c["start"], "pages": [], "refused": str(e)[:300]}
            refused.append(c["domain"])
        except Exception as e:   # a site that is down or odd: skipped, with the reason
            snap = {"domain": c["domain"], "start": c["start"], "pages": [], "refused": f"{type(e).__name__}: {e}"[:300]}
            refused.append(c["domain"])
        store.write_json(snap_key(c["domain"]), snap)
        if not snap.get("refused"):
            done.append(c["domain"])
        log(f"{c['domain']:<44} {len(snap['pages']):>3} pages {snap.get('refused') or ''}")
    return {"done": done, "refused": refused}


def _raw(url: str) -> bytes | None:
    k = f"{OUT}/site-cache/{W.url_key(url)}.html"
    return store.read_bytes(k) if store.exists(k) else None


def page_lines(raw: bytes, url: str) -> list[str]:
    """The page's visible text lines (clean_html minimal) without the Title/URL header."""
    text = capture.clean_html(raw, url, mode="minimal")
    return [ln.strip() for ln in text.split("\n") if ln.strip() and not ln.startswith(("Title: ", "URL: "))]


def site_boilerplate(pages_lines: list[list[str]]) -> set[str]:
    """Lines on at least BOILERPLATE_SHARE of a site's pages (menus, sidebars, footers): they
    say nothing about one page, so they are left out before a page is labelled."""
    if len(pages_lines) < 4:
        return set()
    seen: dict[str, int] = {}
    for lines in pages_lines:
        for ln in set(lines):
            seen[ln] = seen.get(ln, 0) + 1
    return {ln for ln, n in seen.items() if n >= BOILERPLATE_SHARE * len(pages_lines)}


def page_label(lines: list[str], boilerplate: set[str] = frozenset()) -> str:
    text = "\n".join(ln for ln in lines if ln not in boilerplate)
    grades = len(GRADE_TOKEN.findall(text))
    if grades >= MIN_GRADES and len(ROUTE_WORDS.findall(text)) >= MIN_WORDS:
        return "climbing"
    return "other" if grades == 0 and not WORDS.search(text) else "unclear"


VARIANT = re.compile(r"[?#]|/feeds?/|/author/|/tag/|/category/|/search/|/label/", re.I)


def mark_indexes(pages: list[dict]) -> None:
    """Relabel as "index" the climbing pages that are not one piece of content: the site's
    root and address variants (query strings, fragments, feeds, tag/category/label/
    author listings). An index page is never a target: whether a plan follows it or keeps it,
    what counts is that the pages under it are reached."""
    for p in pages:
        if p["label"] != "climbing":
            continue
        path = urlsplit(p["url"]).path.strip("/")
        if not path or VARIANT.search(p["url"]):
            p["label"] = "index"


def has_search(raw: bytes) -> bool:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw, "html.parser")
    return bool(soup.select('input[type=search], form[role=search], input[name=q], input[name=s], input[name=search]'))


def style_of(pages: list[dict], browser_flags: list[bool]) -> str:
    """The site's navigation style from its labelled snapshot (see the module docstring)."""
    if engine.site_needs_browser(browser_flags):
        return "needs_browser"
    climbing = [p for p in pages if p["label"] == "climbing"]
    below = [p for p in climbing if p["depth"] >= 1]
    if len(below) < MIN_CLIMBING_PAGES:
        return "single"
    if any(PAGED.search(u) for p in pages if p["depth"] <= 1 for u in p["links"]):
        return "paged"
    return "deep" if sum(p["depth"] >= 2 for p in below) * 2 > len(below) else "list"


def item_of(snap: dict) -> tuple[dict | None, str | None]:
    """(item, None) or (None, why the site gives no item)."""
    d = snap["domain"]
    if snap.get("refused"):
        return None, f"refused: {snap['refused']}"
    pages, flags = [], []
    saved = [(p, _raw(p["url"])) for p in snap["pages"]]
    saved = [(p, raw, page_lines(raw, p["url"])) for p, raw in saved if raw is not None]
    common = site_boilerplate([lines for _, _, lines in saved])
    for p, raw, lines in saved:
        nb = capture.browser_check(raw)
        flags.append(nb["needs_browser"])
        pages.append({"url": p["url"], "depth": p["depth"], "links": p["links"], "label": page_label(lines, common),
                      "needs_browser": nb["needs_browser"], "reason": nb["reason"]})
    if len(pages) < 3:
        return None, f"only {len(pages)} pages saved"
    mark_indexes(pages)
    style = style_of(pages, flags)
    climbing = [p for p in pages if p["label"] == "climbing"]
    if style != "needs_browser" and not climbing:
        return None, "no page labelled climbing in the saved copy"
    landing = pages[0]
    rest = sorted(pages[1:], key=lambda p: _h(p["url"]))
    samples = ([p for p in rest if p["depth"] == 1] + [p for p in rest if p["depth"] > 1])[:MAX_SAMPLES]
    shown = {landing["url"]} | {p["url"] for p in samples}
    outs = [capture.outline(_raw(p["url"]), p["url"], d) for p in [landing] + samples]
    reg = evalkit.registrable_domain(landing["url"])
    return {"id": f"plan-{d}", "source": style, "kind": evalkit.domain_kind(reg), "domain": reg,
            "tags": [style] + (["has_search"] if has_search(_raw(landing["url"])) else []),
            "input": {"domain": d, "landing": outs[0], "samples": outs[1:]},
            "expected": {"start": snap["start"], "style": style, "has_search": has_search(_raw(landing["url"])),
                         "needs_browser": style == "needs_browser",
                         "needs_browser_reason": next((p["reason"] for p in pages if p["needs_browser"]), None)
                         if style == "needs_browser" else None,
                         "pages": [{"url": p["url"], "depth": p["depth"], "label": p["label"],
                                    "sample": p["url"] in shown, "links": p["links"]} for p in pages]}}, None


def build() -> dict:
    items, skipped = [], []
    for k in sorted(store.list_keys(f"{OUT}/snapshots/")):
        if not k.endswith(".json"):
            continue
        snap = store.read_json(k)
        it, why = item_of(snap)
        if it:
            items.append(it)
        else:
            skipped.append({"domain": snap["domain"], "why": why})
    split = {"dev": [], "test": []}
    for it in items:
        split[split_of(it["input"]["domain"])].append(it["id"])
    return {"items": items, "split": split, "skipped": skipped}


def write(got: dict) -> None:
    store.write_bytes(f"{OUT}/items.jsonl",
                      "".join(json.dumps(it, ensure_ascii=False) + "\n" for it in got["items"]).encode())
    store.write_json(f"{OUT}/split.json", got["split"])
    store.write_json(f"{OUT}/skipped.json", {"skipped": got["skipped"]})


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m research.agents.source_plan.gold")
    ap.add_argument("cmd", choices=["fetch", "build", "candidates"])
    ap.add_argument("--max-sites", type=int)
    ap.add_argument("--shard", default="0/1", help="fetch: i/n, this process takes every n-th site starting at i")
    ap.add_argument("--dry-run", action="store_true", help="build: count only, write nothing")
    a = ap.parse_args(argv)
    if a.cmd == "candidates":
        cs = candidates()
        for c in cs:
            print(c["domain"], c["start"])
        return {"candidates": cs}
    if a.cmd == "fetch":
        i, n = (int(x) for x in a.shard.split("/"))
        return fetch(a.max_sites, shard=(i, n))
    got = build()
    if not a.dry_run:
        write(got)
    by: dict = {}
    for it in got["items"]:
        side = "dev" if it["id"] in got["split"]["dev"] else "test"
        by[(side, it["source"])] = by.get((side, it["source"]), 0) + 1
    for (side, style), n in sorted(by.items()):
        print(f"{side:<5} {style:<14} {n} sites")
    print(f"{len(got['items'])} sites ({len(got['split']['dev'])} dev, {len(got['split']['test'])} test); "
          f"skipped {len(got['skipped'])}")
    return got


if __name__ == "__main__":
    main()

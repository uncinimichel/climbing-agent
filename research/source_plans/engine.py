"""The site crawl and the built-in upload plans.

Site crawl (crawl): given one page of a site that a search found, code finds the other pages
of that site worth capturing. No agent and no per-site plan:

  1. seeds: addresses from the site's own page list (sitemap.xml) and from site-restricted
     searches that carry a roster name (a crag or route of this research);
  2. a guided walk from the found page: links are visited best first (roster name in the
     address or link text, then climbing words), a link with no such sign is followed only
     from a page that is itself about a route;
  3. it stops at max_pages pages or max_depth link steps (both set by the caller).

Every fetched page is stored whole by the capture function the caller passes in, and read
the same way as any other page. Pictures are downloaded only for pages with a climbing
signal (research.climbwords.signal).

Upload plans (saved/upload-<type>.json, status "builtin") say how a PDF, a photo of a page
or a sketch is taken in. They are fixed files, not written by an agent.
"""
from __future__ import annotations

import json
import os
import re
from collections import deque
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup

from research.core import ids, store
from research.core.lineage import now
from research.core.schemas import validate_with
from research.fetch import FetchCapReached

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE / "source_plan.schema.json").read_text())
BROKEN_RATIO = 1 / 3


def source_plans_dir() -> Path:
    return Path(os.environ.get("RESEARCH_SOURCE_PLANS_DIR") or HERE / "saved")


def domain_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def same_site(url: str, domain: str) -> bool:
    d = domain_of(url)
    return d == domain or d.endswith("." + domain)


def load(domain: str) -> dict | None:
    p = source_plans_dir() / f"{domain}.json"
    return json.loads(p.read_text()) if p.exists() else None


def save(source_plan: dict) -> dict:
    validate_with(SCHEMA, source_plan)
    for pat in source_plan.get("follow", []) + source_plan.get("content", []):
        re.compile(pat)  # a bad regex fails here, not in the middle of a run
    d = source_plans_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{source_plan['domain']}.json").write_text(json.dumps(source_plan, indent=2, ensure_ascii=False) + "\n")
    return source_plan


def site_needs_browser(flags: list) -> bool:
    """The site-level needs-browser tag from its pages' mechanical tags (capture.browser_check):
    at least half of the pages looked at are drawn by script. Used by the pipeline and the eval."""
    flags = [bool(f) for f in flags]
    return bool(flags) and sum(flags) * 2 >= len(flags)


def links(raw: bytes, base_url: str) -> list[str]:
    soup = BeautifulSoup(raw, "html.parser")
    out = []
    for a in soup.find_all("a", href=True):
        u = urldefrag(urljoin(base_url, a["href"]))[0]
        if urlsplit(u).scheme in ("http", "https") and u not in out:
            out.append(u)
    return out


def links_with_text(raw: bytes, base_url: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(raw, "html.parser")
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        u = urldefrag(urljoin(base_url, a["href"]))[0]
        if urlsplit(u).scheme in ("http", "https") and u not in seen:
            seen.add(u)
            out.append((u, a.get_text(" ", strip=True)[:120]))
    return out


SKIP = re.compile(r"\.(?:jpe?g|png|gif|webp|svg|pdf|zip|gpx|kml|mp4|mp3|css|js|xml|rss|ics)(?:\?|$)|"
                  r"/(?:login|logout|signin|register|cart|checkout|account|wp-admin|wp-login|feeds?)(?:[/?.]|$)|"
                  r"[?&](?:replytocom|share|showComment|action=edit)=", re.I)
SITEMAP_CHILDREN, SITEMAP_LOCS, SEED_CAP = 5, 50000, 200


def sitemap_locs(fetch, start_url: str) -> list[str]:
    """Addresses the site lists in /sitemap.xml (and up to SITEMAP_CHILDREN nested lists).
    fetch(url) -> bytes or None. An absent or odd sitemap gives []."""
    root = "{0.scheme}://{0.netloc}/sitemap.xml".format(urlsplit(start_url))
    out, todo, done = [], [root], 0
    while todo and done <= SITEMAP_CHILDREN and len(out) < SITEMAP_LOCS:
        raw = fetch(todo.pop(0))
        done += 1
        if not raw:
            continue
        locs = [m.strip() for m in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?([^<\]]+)", raw.decode("utf-8", "replace"))]
        if b"<sitemapindex" in raw[:2000]:
            todo += [u for u in locs if u not in todo]
        else:
            out += locs
    return out[:SITEMAP_LOCS]


def crawl(start: str, capture, *, keys: list[str], max_pages: int, max_depth: int, seeds=(), signal=None,
          never=()) -> dict:
    """Best-first walk of one site from `start`. capture(url, content: bool) ->
    {"manifest", "raw", "images"}; signal(manifest) -> "none" | "some" | "route" for a captured
    page. Returns {"pages", "content", "failed", "complete", "stopped", "skipped_links", "left",
    "unread": capture ids of pages with no climbing signal (never the start page)}."""
    import heapq
    from research import climbwords
    domain = domain_of(start)
    heap, order, seen = [], 0, {ids.capture_id(u) for u in never}   # never: addresses a person turned down

    def push(url, depth, score):
        nonlocal order
        cid = ids.capture_id(url)
        if cid in seen or not same_site(url, domain) or (SKIP.search(url) and url != start):
            return
        seen.add(cid)
        order += 1
        heapq.heappush(heap, (-score, depth, order, url))
    push(start, 0, 1000)
    for u in list(seeds)[:SEED_CAP]:
        push(u, 0, 100 + climbwords.relevance(u, "", keys))
    pages, content, failed, stopped, skipped, n_ok, unread = [], [], [], None, 0, 0, []
    while heap and n_ok < max_pages:
        _, depth, _, url = heapq.heappop(heap)
        try:
            got = capture(url, False)
        except FetchCapReached as e:
            stopped = str(e)
            break
        m = got["manifest"]
        pages.append(m)
        if m["status"] != "ok":
            failed.append(m)
            continue
        n_ok += 1
        sig = signal(m) if signal else "some"
        if sig == "none" and url != start:
            unread.append(m["capture_id"])
        if sig != "none" or url == start:
            try:
                got = capture(url, True)       # the page is reused; this brings its pictures
            except FetchCapReached as e:
                stopped = str(e)
                break
            content.append(got["manifest"])
        if depth < max_depth and (m.get("content_type") or "").endswith("html") and got.get("raw"):
            for link, text in links_with_text(got["raw"], url):
                score = climbwords.relevance(link, text, keys) + (1 if sig == "route" else 0)
                if score > 0:
                    push(link, depth + 1, score)
                else:
                    skipped += 1
    return {"pages": pages, "content": content, "failed": failed, "complete": stopped is None,
            "stopped": stopped, "skipped_links": skipped, "left": len(heap), "unread": unread}

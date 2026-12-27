"""The site crawl and the built-in upload plans.

Site crawl (crawl): given one page of a site that a search found, code finds the other pages
of that site worth capturing. No agent and no per-site plan:

  1. seeds: addresses from the site's own page list (sitemap.xml) and from site-restricted
     searches that carry a roster name (a crag or route of this research);
  2. a guided walk from the found page: links are visited best first (roster name in the
     address or link text, then climbing words), a link with no such sign is followed only
     from a page that is itself about a route; with names_only (a general site, not a
     climbing site) only links that carry a roster name are followed;
  3. it stops at max_pages pages or max_depth link steps (both set by the caller).

Crawl walks one page per step, so the caller can take turns between sites (capture.run
shares what is left of its fetch limit round-robin); crawl() runs one walk to its end.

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


NAME_SCORE = 3   # climbwords.relevance gives 3 per roster name, 1 for a climbing word


class Crawl:
    """Best-first walk of one site from `start`, one page at a time (step), so a caller can
    take turns between sites. capture(url, content: bool) -> {"manifest", "raw", "images"};
    signal(manifest) -> "none" | "some" | "route" for a captured page.

    names_only: a link is followed only when its address or its text names a roster crag or
    route (a general site: one page about the place, not a climbing site to walk).

    result(): {"pages", "content", "failed", "complete", "stopped", "skipped_links", "left",
    "unread": capture ids of pages with no climbing signal (never the start page)}."""

    def __init__(self, start: str, capture, *, keys: list[str], max_pages: int, max_depth: int, seeds=(),
                 signal=None, never=(), names_only: bool = False):
        from research import climbwords
        self._relevance = climbwords.relevance
        self.start, self.capture, self.keys, self.signal = start, capture, keys, signal
        self.max_pages, self.max_depth, self.names_only = max_pages, max_depth, names_only
        self.domain = domain_of(start)
        self.heap, self.order = [], 0
        self.seen = {ids.capture_id(u) for u in never}   # never: addresses a person turned down
        self.pages, self.content, self.failed, self.unread = [], [], [], []
        self.stopped, self.skipped, self.n_ok = None, 0, 0
        self._push(start, 0, 1000)
        for u in list(seeds)[:SEED_CAP]:
            self._push(u, 0, 100 + self._relevance(u, "", keys))

    def _push(self, url, depth, score):
        import heapq
        cid = ids.capture_id(url)
        if cid in self.seen or not same_site(url, self.domain) or (SKIP.search(url) and url != self.start):
            return
        self.seen.add(cid)
        self.order += 1
        heapq.heappush(self.heap, (-score, depth, self.order, url))

    @property
    def finished(self) -> bool:
        return self.stopped is not None or not self.heap or self.n_ok >= self.max_pages

    def step(self) -> bool:
        """Capture the next page (and its pictures when it has a climbing signal). False when
        there was nothing to do. Raises FetchCapReached (after noting it) when the run's fetch
        limit is spent: the caller stops every site."""
        import heapq
        if self.finished:
            return False
        _, depth, _, url = heapq.heappop(self.heap)
        try:
            got = self.capture(url, False)
        except FetchCapReached as e:
            self.stopped = str(e)
            raise
        m = got["manifest"]
        self.pages.append(m)
        if m["status"] != "ok":
            self.failed.append(m)
            return True
        self.n_ok += 1
        sig = self.signal(m) if self.signal else "some"
        if sig == "none" and url != self.start:
            self.unread.append(m["capture_id"])
        if sig != "none" or url == self.start:
            try:
                got = self.capture(url, True)       # the page is reused; this brings its pictures
            except FetchCapReached as e:
                self.stopped = str(e)
                raise
            self.content.append(got["manifest"])
        if depth < self.max_depth and (m.get("content_type") or "").endswith("html") and got.get("raw"):
            for link, text in links_with_text(got["raw"], url):
                score = self._relevance(link, text, self.keys)
                if self.names_only:
                    ok = score >= NAME_SCORE
                else:
                    score += 1 if sig == "route" else 0
                    ok = score > 0
                if ok:
                    self._push(link, depth + 1, score)
                else:
                    self.skipped += 1
        return True

    def result(self) -> dict:
        return {"pages": self.pages, "content": self.content, "failed": self.failed,
                "complete": self.stopped is None, "stopped": self.stopped, "skipped_links": self.skipped,
                "left": len(self.heap), "unread": self.unread}


def crawl(start: str, capture, *, keys: list[str], max_pages: int, max_depth: int, seeds=(), signal=None,
          never=(), names_only: bool = False) -> dict:
    """One site's whole walk (Crawl, stepped to the end). See Crawl."""
    c = Crawl(start, capture, keys=keys, max_pages=max_pages, max_depth=max_depth, seeds=seeds, signal=signal,
              never=never, names_only=names_only)
    try:
        while c.step():
            pass
    except FetchCapReached:
        pass
    return c.result()

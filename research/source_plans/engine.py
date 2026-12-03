"""The source plan engine: one engine runs every site source plan.

A source plan is a FETCHING PLAN for one site and nothing else: given the site, which links
under it are fetched. (saved/<domain>.json, schema source_plan.schema.json) It says where to
start, which links to follow (`follow` regexes: index pages), which pages are content
(`content` regexes: their images are downloaded too), how deep and how many pages. Every
fetched page is stored whole and read as the plain visible page, the same way for every
site: a source plan never changes how a page is read, so it can never lose content.

Status: draft (proposed, not usable) -> approved (by a human, source_plan.approve) ->
broken (a run returned nothing or under a third of the previous run's pages).
Only approved source plans run in capture.run. Upload source plans have status "builtin".

Run history (page counts, for broken detection) lives in the store at
_source_plans/<domain>/runs.jsonl, not in the tracked source plan file.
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


def approved(domain: str) -> dict | None:
    r = load(domain)
    return r if r and r.get("kind") == "site" and r.get("status") == "approved" else None


def single_page(url: str) -> dict:
    """The implicit source plan for one plain page: fetch it and its images, nothing else."""
    return {"domain": domain_of(url), "kind": "site", "status": "approved", "single": True, "start_urls": [url],
            "follow": [], "content": [""], "max_depth": 0, "max_pages": 1}


def site_needs_browser(flags: list) -> bool:
    """The site-level needs-browser tag from its pages' mechanical tags (capture.browser_check):
    at least half of the pages looked at are drawn by script. Used by the pipeline and the eval."""
    flags = [bool(f) for f in flags]
    return bool(flags) and sum(flags) * 2 >= len(flags)


def planned_links(source_plan: dict, pages: list[tuple[bytes, str]], cap: int = 200) -> dict:
    """What the plan would fetch, judged on pages already saved (no fetching): the same-site
    links on those pages it keeps as content, follows as index pages, or leaves alone.
    {"content": [url], "follow": [url], "ignored": int}. For a human to check the plan."""
    content, follow, ignored, seen = [], [], 0, set()
    for raw, url in pages:
        for link in [url] + links(raw, url):
            if link in seen or not same_site(link, source_plan["domain"]):
                continue
            seen.add(link)
            if _match(source_plan.get("content") or [], link):
                content.append(link)
            elif _match(source_plan.get("follow") or [], link):
                follow.append(link)
            else:
                ignored += 1
    return {"content": content[:cap], "follow": follow[:cap], "ignored": ignored,
            "content_total": len(content), "follow_total": len(follow)}


def links(raw: bytes, base_url: str) -> list[str]:
    soup = BeautifulSoup(raw, "html.parser")
    out = []
    for a in soup.find_all("a", href=True):
        u = urldefrag(urljoin(base_url, a["href"]))[0]
        if urlsplit(u).scheme in ("http", "https") and u not in out:
            out.append(u)
    return out


def _match(patterns, url) -> bool:
    return any(re.search(p, url) for p in patterns)


def run(source_plan: dict, capture, *, start_urls=None, max_pages=None) -> dict:
    """Breadth first from the start URLs. capture(url, content: bool) ->
    {"manifest", "raw", "images"}. Returns {"pages", "content", "failed", "complete", "stopped"}."""
    domain = source_plan["domain"]
    limit = max_pages or source_plan["max_pages"]
    queue = deque((u, 0) for u in (start_urls or source_plan["start_urls"]))
    seen, pages, content, failed = set(), [], [], []
    stopped = None
    while queue and len(pages) < limit:
        url, depth = queue.popleft()
        cid = ids.capture_id(url)
        if cid in seen:
            continue
        seen.add(cid)
        is_content = _match(source_plan["content"], url)
        try:
            got = capture(url, is_content)
        except FetchCapReached as e:
            stopped = str(e)
            break
        m = got["manifest"]
        pages.append(m)
        if m["status"] != "ok":
            failed.append(m)
            continue
        if is_content:
            content.append(m)
        if depth < source_plan["max_depth"] and (m.get("content_type") or "").endswith("html") and got.get("raw"):
            for link in links(got["raw"], url):
                if same_site(link, domain) and (_match(source_plan["content"], link) or _match(source_plan["follow"], link)):
                    queue.append((link, depth + 1))
    return {"pages": pages, "content": content, "failed": failed,
            "complete": stopped is None, "stopped": stopped}


def preview(source_plan: dict, capture, *, n: int = 3) -> list[dict]:
    """Fetch the start pages, then the first n content pages they link to (or the
    start pages themselves if they are content). For a human to check the source_plan."""
    found = []
    for url in source_plan["start_urls"]:
        if len(found) >= n:
            break
        got = capture(url, False)
        if _match(source_plan["content"], url):
            found.append(url)
        if got["manifest"]["status"] == "ok" and got.get("raw"):
            for link in links(got["raw"], url):
                if same_site(link, source_plan["domain"]) and _match(source_plan["content"], link) and link not in found:
                    found.append(link)
    return [capture(u, True) for u in found[:n]]


def record_run(domain: str, start_url: str, pages_ok: int, *, research_id: str, run_id: str) -> str | None:
    """Log a complete run of an approved source plan. If it returned nothing, or under a
    third of the previous run's pages from the same start, mark the source plan broken and
    return the reason."""
    key = f"_source_plans/{domain}/runs.jsonl"
    prev = [r for r in store.read_jsonl(key) if r["start_url"] == start_url]
    store.append_jsonl(key, {"at": now(), "start_url": start_url, "pages": pages_ok,
                             "research_id": research_id, "run": run_id})
    reason = None
    if pages_ok == 0:
        reason = f"run {run_id} from {start_url} returned no pages"
    elif prev and pages_ok < prev[-1]["pages"] * BROKEN_RATIO:
        reason = f"run {run_id} from {start_url} returned {pages_ok} pages, previous run {prev[-1]['pages']}"
    if reason:
        mark_broken(domain, reason)
    return reason


def mark_broken(domain: str, reason: str) -> None:
    r = load(domain)
    if r and r.get("kind") == "site":
        r["status"], r["broken_reason"] = "broken", reason
        save(r)

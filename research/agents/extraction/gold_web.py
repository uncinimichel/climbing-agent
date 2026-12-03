"""Shared plumbing for the extraction gold builders that read real web pages.

Used by gold_thecrag.py, gold_ukc.py and gold_multipitch.py (one entry point per site).
Only infrastructure lives here; each site's judgement (what its markup means, what makes
a page arguable) stays in its own builder.

- Fetching goes through the app's own polite fetcher (research.fetch.Fetcher): the
  recorded site permission and robots.txt are checked before every request, at most one
  request per second per host, a generic User-Agent, no cookies, no logins. A refusal
  (401/403/429, robots, or a site permission other than "allowed") raises Blocked: the
  build stops for that site and says so; it is never worked around.
- Raw pages are cached under research-data/_gold/extraction/<site>-cache/ (git-ignored);
  a rebuild reads the cache and fetches only what is missing.
- Text is always capture.clean_html, the cleaning every captured page goes through.
- Each builder writes _gold/extraction/<site>-items.jsonl, <site>-split.json and
  <site>-skipped.json. Every item carries a top-level "source": "<site slug>".
"""
from __future__ import annotations

import hashlib
import json
import re

from research import fetch as fetchmod
from research.core import store
from research.stages.extract import ws

OUT = "_gold/extraction"

# Routes kept for the separate integration check (and the Sella group around Pordoi):
# never in any extraction gold set.
EXCLUDED_NAMES = re.compile(r"lavaredo|tre cime|drei zinnen|vajolet|sella|ciavazes|pordoi|piz miara|"
                            r"\bboe\b|sass da ciampac", re.I)
EXCLUDED_BOXES = [(46.60, 12.26, 46.64, 12.34),   # Tre Cime di Lavaredo
                  (46.44, 11.59, 46.48, 11.65),   # Vajolet towers
                  (46.48, 11.70, 46.57, 11.88)]   # Sella group


class Blocked(RuntimeError):
    """The site refused (403/429, robots, or its recorded permission): stop for that site."""


def excluded_text(*texts: str) -> bool:
    return any(EXCLUDED_NAMES.search(t or "") for t in texts)


def excluded_point(lat, lon) -> bool:
    return lat is not None and lon is not None and any(
        s <= lat <= n and w <= lon <= e for s, w, n, e in EXCLUDED_BOXES)


def url_key(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:20]


class PageCache:
    """Raw pages of one site, cached; missing ones fetched politely through research.fetch."""

    def __init__(self, site: str, *, max_requests: int = 200, offline: bool = False, fetcher=None):
        self.site, self.offline = site, offline
        self.prefix = f"{OUT}/{site}-cache"
        self.fetcher = fetcher or fetchmod.Fetcher(max_requests=max_requests)
        self.fetched = 0

    def _keys(self, url: str) -> tuple[str, str]:
        k = url_key(url)
        return f"{self.prefix}/{k}.html", f"{self.prefix}/{k}.json"

    def get(self, url: str) -> bytes | None:
        """The page's raw bytes, or None (not cached while offline, cap spent, 404, not html)."""
        raw_k, meta_k = self._keys(url)
        if store.exists(meta_k):
            meta = store.read_json(meta_k)
            return store.read_bytes(raw_k) if meta.get("ok") else None
        if self.offline:
            return None
        try:
            r = self.fetcher.fetch(url)
        except fetchmod.FetchCapReached:
            return None
        self.fetched += 1
        reason = r.get("reason") or ""
        if not r["ok"]:
            if r.get("http_status") in (401, 403, 429) or reason.startswith(("site permission", "robots")):
                raise Blocked(f"{self.site}: {reason or r.get('http_status')} on {url}")
            if r.get("http_status") in (404, 410):
                store.write_json(meta_k, {"url": url, "ok": False, "http_status": r["http_status"]})
                return None
            raise RuntimeError(f"{self.site}: could not fetch {url}: {reason}")
        ok = (r.get("content_type") or "").startswith(("text/html", "application/xhtml"))
        if ok:
            store.write_bytes(raw_k, r["content"])
        store.write_json(meta_k, {"url": url, "final_url": r["final_url"], "ok": ok,
                                  "http_status": r["http_status"], "content_type": r["content_type"]})
        return r["content"] if ok else None


def split_of(site: str, key: str) -> str:
    """dev or test from a stable hash of a page or route id (salted per site)."""
    return "dev" if int(hashlib.sha256(f"{site}-split:{key}".encode()).hexdigest(), 16) % 2 == 0 else "test"


def in_text(value, text: str) -> bool:
    """value (as written) occurs in text, whitespace and typographic punctuation normalised."""
    return bool(value) and ws(str(value)) in ws(text)


def number_m_in(n, text: str) -> bool:
    """'<n> m' / '<n>m' / '<n> metres' in text (n an int or a float with no fraction)."""
    if n is None:
        return False
    n = int(n) if float(n).is_integer() else n
    return re.search(rf"(?<![\d.,]){re.escape(str(n))}\s*(?:m|mt|metres|meters|metri|metros|mètres)\b", text) is not None


def make_item(site: str, item_id: str, url: str, text: str, routes: list[dict], *,
              tags=(), meta: dict | None = None, language_hint=None) -> dict:
    return {"id": item_id, "source": site,
            "input": {"capture": f"{OUT}/{item_id}", "url": url, "language_hint": language_hint,
                      "text": text, "pictures": []},
            "expected": {"routes": routes},
            "tags": sorted(set(tags)),
            "meta": meta or {}}


def route_expected(name, grade=None, length_m=None, pitches=None, pitch_grades=None) -> dict:
    return {"name": name, "grade": grade, "length_m": length_m, "pitches": pitches,
            "pitch_grades": {str(k): v for k, v in (pitch_grades or {}).items()}}


def write_outputs(site: str, items: list[dict], skipped: dict, split_key, holdout: bool = False) -> dict:
    """Write <site>-items.jsonl / -split.json / -skipped.json. A hold-out site puts every
    item in test."""
    items = sorted(items, key=lambda i: i["id"])
    ids = [i["id"] for i in items]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{site}: duplicate item ids")
    if holdout:
        split = {"dev": [], "test": ids}
    else:
        split = {"dev": [i["id"] for i in items if split_of(site, split_key(i)) == "dev"],
                 "test": [i["id"] for i in items if split_of(site, split_key(i)) == "test"]}
    store.write_bytes(f"{OUT}/{site}-items.jsonl",
                      "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items).encode())
    store.write_json(f"{OUT}/{site}-split.json", split)
    store.write_json(f"{OUT}/{site}-skipped.json", skipped)
    return split


def read_items(site: str) -> list[dict]:
    k = f"{OUT}/{site}-items.jsonl"
    if not store.exists(k):
        return []
    return [json.loads(x) for x in store.read_bytes(k).decode().splitlines() if x.strip()]

"""The polite fetcher: the only way the research app reads a web page.

Rules, all enforced here:
- a generic descriptive User-Agent, no personal details, no cookies, no logins;
- the site permission (survey stage's `site_permission(url)`) is checked before every
  request, redirects included: only "allowed" is fetched, never "ask_first" or "blocked";
- robots.txt is checked before every request;
- at most one request per second per host, and a cap on requests per run;
- 401/403 fail at once; 429/503 get one backoff and one retry, then fail. A block is
  never worked around. A page that cannot be fetched comes back with ok=False and a
  reason, and the caller records it as a failed capture.

`Fetcher(client=...)` takes any httpx.Client (tests use httpx.MockTransport).
"""
from __future__ import annotations

import time
import urllib.robotparser
from urllib.parse import urljoin, urlsplit

import httpx

USER_AGENT = "climbing-research-app/0.1 (route research; low volume; respects robots.txt)"
TIMEOUT = 20.0
MAX_BYTES = 25_000_000
MAX_REDIRECTS = 5
BACKOFF_STATUS = {429, 503}
BACKOFF_MAX_S = 60.0


class FetchCapReached(RuntimeError):
    """The per-run request cap is spent. The caller stops cleanly and resumes later."""


class _TooLarge(Exception):
    pass


def _checker():
    for mod in ("research.search", "research.stages.survey"):
        try:
            return getattr(__import__(mod, fromlist=["site_permission"]), "site_permission")
        except Exception:
            continue
    return None


def default_permission(url: str) -> dict:
    """The survey's site permission (research.search.site_permission, recorded table then
    robots.txt) as {"status", "reason", "rights", "contact"}; "ask_first" when unavailable."""
    check = _checker()
    if check is None:
        return {"status": "ask_first", "reason": "no site permission checker available"}
    try:
        r = check(url)
    except Exception as e:  # a broken checker never means "allowed"
        return {"status": "ask_first", "reason": f"permission check failed: {type(e).__name__}: {e}"}
    return {"status": r.get("status", "ask_first"), "reason": r.get("reason") or r.get("basis") or "",
            "rights": r.get("rights"), "contact": r.get("contact")}


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


class Fetcher:
    def __init__(self, *, client: httpx.Client | None = None, permission=None,
                 max_requests: int = 50, min_interval: float = 1.0,
                 sleep=None, clock=None):
        self.client = client or httpx.Client(timeout=TIMEOUT)
        self.permission = permission or default_permission
        self.max_requests = max_requests
        self.min_interval = min_interval
        self.sleep, self.clock = sleep or time.sleep, clock or time.monotonic
        self.requests = 0          # page/image requests, counted against the cap
        self.robots_requests = 0   # robots.txt requests (rate limited, not capped)
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | str] = {}

    # -- low level ---------------------------------------------------------------
    def _wait(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            gap = self.min_interval - (self.clock() - last)
            if gap > 0:
                self.sleep(gap)

    def _request(self, url: str, *, follow: bool = False) -> tuple[int, httpx.Headers, bytes]:
        host = host_of(url)
        self._wait(host)
        self.client.cookies.clear()  # never keep or send cookies
        try:
            with self.client.stream("GET", url, follow_redirects=follow,
                                    headers={"User-Agent": USER_AGENT, "Accept": "*/*"}) as r:
                chunks, n = [], 0
                for c in r.iter_bytes():
                    n += len(c)
                    if n > MAX_BYTES:
                        raise _TooLarge()
                    chunks.append(c)
                return r.status_code, r.headers, b"".join(chunks)
        finally:
            self._last[host] = self.clock()
            self.client.cookies.clear()

    # -- checks ------------------------------------------------------------------
    def robots(self, url: str):
        p = urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                self.robots_requests += 1
                status, _, body = self._request(base + "/robots.txt", follow=True)
                if status in (401, 403):
                    rp.disallow_all = True
                elif status >= 400:
                    rp.allow_all = True
                else:
                    rp.parse(body.decode("utf-8", "replace").splitlines())
                self._robots[base] = rp
            except (httpx.HTTPError, _TooLarge) as e:
                self._robots[base] = f"robots.txt unreachable ({type(e).__name__})"
        return self._robots[base]

    def refusal(self, url: str) -> str | None:
        """Why url may not be fetched, or None when it may."""
        if urlsplit(url).scheme not in ("http", "https"):
            return f"not an http(s) address: {url}"
        perm = self.permission(url)
        if perm.get("status") != "allowed":
            return f"site permission {perm.get('status')}: {perm.get('reason') or 'no reason given'}"
        rp = self.robots(url)
        if isinstance(rp, str):
            return rp
        if not rp.can_fetch(USER_AGENT, url):
            return "robots.txt disallows this address"
        return None

    # -- fetch -------------------------------------------------------------------
    def fetch(self, url: str) -> dict:
        """{url, final_url, ok, http_status, content_type, content, reason}.
        Raises FetchCapReached before a request the cap does not allow."""
        current, retried = url, False
        out = {"url": url, "final_url": url, "ok": False, "http_status": None,
               "content_type": None, "content": None, "reason": None}
        for _ in range(MAX_REDIRECTS + 2):
            why = self.refusal(current)
            if why:
                return {**out, "final_url": current, "reason": why}
            if self.requests >= self.max_requests:
                raise FetchCapReached(f"run fetch cap of {self.max_requests} requests reached")
            self.requests += 1
            try:
                status, headers, body = self._request(current)
            except _TooLarge:
                return {**out, "final_url": current, "reason": f"larger than {MAX_BYTES} bytes"}
            except httpx.HTTPError as e:
                return {**out, "final_url": current, "reason": f"network error: {type(e).__name__}: {e}"}
            out.update(final_url=current, http_status=status,
                       content_type=(headers.get("content-type") or "").split(";")[0].strip().lower() or None)
            if status in (401, 403):
                return {**out, "reason": f"HTTP {status}: access refused; not retried"}
            if status in BACKOFF_STATUS:
                if retried:
                    return {**out, "reason": f"HTTP {status} again after one backoff; given up"}
                retried = True
                try:
                    wait = float(headers.get("retry-after", "10"))
                except ValueError:
                    wait = 10.0
                self.sleep(min(max(wait, 1.0), BACKOFF_MAX_S))
                continue
            if 300 <= status < 400 and headers.get("location"):
                current = urljoin(current, headers["location"])
                continue
            if not 200 <= status < 300:
                return {**out, "reason": f"HTTP {status}"}
            return {**out, "ok": True, "content": body}
        return {**out, "reason": "too many redirects"}

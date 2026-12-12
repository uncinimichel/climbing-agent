"""Web search and web permissions, shared by Survey and Capture.

    search(query, *, lang="en", num=10, backend="agent", research_id, run, actor, template=None)
        -> [{"title", "url", "snippet", "site", "date"}]       (date may be None)
    quota() -> {"left", "reserve", "spent_today", "daily_limit"}
    site_permission(url) -> {"status": allowed|ask_first|blocked, "basis", "contact",
                             "rights", "social"}

Backends: "agent" (the default: one `claude -p` call allowed the WebSearch tool, on the
subscription, no search quota) and "serpapi" (the recorded search service; optional, never
required; key in the repo-root .env, quota shared with the flight monitor). A backend can
also be a callable fn(query, lang, num) -> (raw_bytes, ext, results) for tests.

`template` is the query-variant template id that produced the query (research.query_variants,
e.g. "route+crag/de"); it is stored with the parsed results and in the ledger, so lineage
shows which query shape found which page.

Every raw reply is stored verbatim as a capture under
research/<id>/capture/search/<capture_id>.<ext> (lineage.write_bytes, stage
"capture") with a capture manifest beside it (<capture_id>.capture.json). The
same backend, query, language and size on the same day is served from that
capture: repeatable, and no second spend.

SerpAPI rules: refuse a search that would leave fewer than RESERVE searches on
the account, or exceed RESEARCH_SEARCH_DAILY_LIMIT (default 20) today. Every
spend is appended to _search/ledger.jsonl. Refusals raise SearchBudgetError.
The key is never printed, logged or stored.
"""
from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from pathlib import Path
from typing import Callable

from research.core import agents, ids, lineage, store
from research.core.schemas import validate

RESERVE = 25
LEDGER = "_search/ledger.jsonl"
ENV_PATH = store.REPO_ROOT / ".env"
USER_AGENT = "climbing-research-app/0.1 (route research; low volume)"
AGENT_SEARCH_MODEL = "sonnet"
DEFAULT_BACKEND = "agent"   # the app's search; serpapi is one more optional input
PERMISSIONS_FILE = Path(__file__).resolve().parent / "site_permissions.json"

# google_domain, gl per search language (hl is the language itself).
GOOGLE = {"it": ("google.it", "it"), "de": ("google.de", "de"), "fr": ("google.fr", "fr"),
          "es": ("google.es", "es"), "ca": ("google.es", "es"), "sl": ("google.si", "si"),
          "cs": ("google.cz", "cz"), "pl": ("google.pl", "pl"), "en": ("google.co.uk", "uk")}


class SearchBudgetError(RuntimeError):
    """A SerpAPI search was refused: reserve, daily limit, or quota unreadable."""


# --- SerpAPI -----------------------------------------------------------------

def _key() -> str:
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            if line.startswith("SERPAPI_KEY="):
                return line.strip().split("=", 1)[1]
    raise SearchBudgetError("SERPAPI_KEY not found in the repo-root .env")


def _http_get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


HTTP_GET = _http_get  # tests replace this


def _account_left() -> int:
    try:
        acct = json.loads(HTTP_GET("https://serpapi.com/account.json?" + urllib.parse.urlencode({"api_key": _key()})))
    except SearchBudgetError:
        raise
    except Exception as e:  # never echo the URL: it holds the key
        raise SearchBudgetError(f"cannot read the SerpAPI quota ({type(e).__name__})") from None
    return int(acct.get("plan_searches_left") or acct.get("total_searches_left") or 0)


def daily_limit() -> int:
    return int(os.environ.get("RESEARCH_SEARCH_DAILY_LIMIT") or 20)


def _today() -> str:
    return dt.date.today().isoformat()


def spent_today() -> int:
    return sum(1 for e in store.read_jsonl(LEDGER)
               if e.get("day") == _today() and e.get("backend") == "serpapi" and not e.get("cached"))


def quota() -> dict:
    return {"left": _account_left(), "reserve": RESERVE, "spent_today": spent_today(),
            "daily_limit": daily_limit()}


def _check_budget() -> None:
    spent, limit = spent_today(), daily_limit()
    if spent + 1 > limit:
        raise SearchBudgetError(f"daily search limit reached: {spent} of {limit} spent today "
                                "(RESEARCH_SEARCH_DAILY_LIMIT)")
    left = _account_left()
    if left - 1 < RESERVE:
        raise SearchBudgetError(f"only {left} SerpAPI searches left; one more would go below the "
                                f"{RESERVE} kept for the flight monitor")


def _published(s: str | None) -> str | None:
    if not s:
        return None
    m = re.match(r"(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago", s.strip())
    if m:
        days = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}[m.group(2)] * int(m.group(1))
        return (dt.date.today() - dt.timedelta(days=days)).isoformat()
    for fmt in ("%b %d, %Y", "%d %b %Y", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(s.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def serpapi_backend(query: str, lang: str, num: int):
    _check_budget()
    key = _key()
    domain, gl = GOOGLE.get(lang, GOOGLE["en"])
    params = {"engine": "google", "q": query, "num": str(num), "hl": lang, "gl": gl,
              "google_domain": domain, "api_key": key}
    try:
        raw = HTTP_GET("https://serpapi.com/search.json?" + urllib.parse.urlencode(params))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"SerpAPI HTTP {e.code}") from None
    raw = raw.replace(key.encode(), b"<redacted>")
    payload = json.loads(raw)
    if payload.get("error") and not payload.get("organic_results"):
        if "hasn't returned any results" not in str(payload["error"]):
            raise RuntimeError(f"SerpAPI error: {payload['error']}")
    results = [{"title": r.get("title") or "", "url": r["link"], "snippet": r.get("snippet") or "",
                "date": _published(r.get("date"))}
               for r in payload.get("organic_results") or [] if r.get("link")]
    return raw, "json", results


# --- Serper (Google results, about a tenth of SerpAPI's price) -----------------
# Michel, 2026-12-09: the searches at the start decide what every later stage reads, and
# they must run from a server for cents. Serper returns Google's results for one POST;
# key in the repo-root .env as SERPER_API_KEY. Its own daily limit, counted in the ledger.

SERPER_URL = "https://google.serper.dev/search"
SERPER_DAILY_LIMIT = 500


def _env(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            if line.startswith(name + "="):
                return line.strip().split("=", 1)[1].strip("'\"") or None
    return None


def serper_ready() -> bool:
    return bool(_env("SERPER_API_KEY"))


def _http_post_json(url: str, body: dict, headers: dict) -> bytes:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


HTTP_POST = _http_post_json  # tests replace this


def serper_spent_today() -> int:
    return sum(1 for e in store.read_jsonl(LEDGER)
               if e.get("day") == _today() and e.get("backend") == "serper" and not e.get("cached"))


SERPER_MAX_RESULTS = 10


def serper_backend(query: str, lang: str, num: int):
    key = _env("SERPER_API_KEY")
    if not key:
        raise SearchBudgetError("SERPER_API_KEY not found in the repo-root .env")
    if serper_spent_today() + 1 > SERPER_DAILY_LIMIT:
        raise SearchBudgetError(f"daily Serper limit reached: {SERPER_DAILY_LIMIT} (research.search.SERPER_DAILY_LIMIT)")
    _, gl = GOOGLE.get(lang, GOOGLE["en"])
    try:
        # a free Serper account refuses more than 10 results for a query with quoted words (seen 2026-12-10)
        raw = HTTP_POST(SERPER_URL, {"q": query, "gl": gl, "hl": lang, "num": min(num, SERPER_MAX_RESULTS)}, {"X-API-KEY": key})
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read()).get("message") or ""
        except Exception:
            why = ""
        raise RuntimeError(f"Serper HTTP {e.code}{': ' + why if why else ''}") from None
    raw = raw.replace(key.encode(), b"<redacted>")
    payload = json.loads(raw)
    results = [{"title": r.get("title") or "", "url": r["link"], "snippet": r.get("snippet") or "",
                "date": _published(r.get("date"))}
               for r in payload.get("organic") or [] if r.get("link")
               and "google.com/goto?" not in r["link"]]   # a redirect address of Google's, not the page (seen with site: queries, 2026-12-10)
    return raw, "json", results


# --- Tavily and Exa: indexes of their own, with a free monthly allowance ----------
# Second indexes beside Google's (2026-12-09: no one index finds everything). The request
# shapes below were written from memory of the two services' documentation and have not
# yet been run against them: the first live call is their test.

SECOND_INDEX_DAILY_LIMIT = 200


def _second_index(name: str, env: str, url: str, body: dict, headers_of, rows_key: str, snippet_key: str):
    key = _env(env)
    if not key:
        raise SearchBudgetError(f"{env} not found in the repo-root .env")
    spent = sum(1 for e in store.read_jsonl(LEDGER) if e.get("day") == _today() and e.get("backend") == name and not e.get("cached"))
    if spent + 1 > SECOND_INDEX_DAILY_LIMIT:
        raise SearchBudgetError(f"daily {name} limit reached: {SECOND_INDEX_DAILY_LIMIT} (research.search.SECOND_INDEX_DAILY_LIMIT)")
    try:
        raw = HTTP_POST(url, body, headers_of(key))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{name} HTTP {e.code}") from None
    raw = raw.replace(key.encode(), b"<redacted>")
    results = [{"title": r.get("title") or "", "url": r["url"], "snippet": str(r.get(snippet_key) or "")[:500],
                "date": (r.get("publishedDate") or r.get("published_date") or "")[:10] or None}
               for r in json.loads(raw).get(rows_key) or [] if r.get("url")]
    for r in results:
        if r["date"] and not re.match(r"^\d{4}-\d{2}-\d{2}$", r["date"]):
            r["date"] = None
    return raw, "json", results


def tavily_backend(query: str, lang: str, num: int):
    return _second_index("tavily", "TAVILY_API_KEY", "https://api.tavily.com/search", {"query": query, "max_results": min(num, 20)},
                         lambda k: {"Authorization": f"Bearer {k}"}, "results", "content")


def exa_backend(query: str, lang: str, num: int):
    return _second_index("exa", "EXA_API_KEY", "https://api.exa.ai/search", {"query": query, "numResults": min(num, 10)},
                         lambda k: {"x-api-key": k}, "results", "text")


def exa_call(path: str, body: dict) -> tuple[list[dict], float]:
    """One call to Exa (search or findSimilar) with any of its options; returns the results
    and what Exa says the call cost. Counted in the ledger by the caller."""
    key = _env("EXA_API_KEY")
    if not key:
        raise SearchBudgetError("EXA_API_KEY not found in the repo-root .env")
    spent = sum(1 for e in store.read_jsonl(LEDGER) if e.get("day") == _today() and e.get("backend") == "exa" and not e.get("cached"))
    if spent + 1 > EXA_DAILY_LIMIT:
        raise SearchBudgetError(f"daily exa limit reached: {EXA_DAILY_LIMIT} (research.search.EXA_DAILY_LIMIT)")
    try:
        d = json.loads(HTTP_POST(f"https://api.exa.ai/{path}", body, {"x-api-key": key}))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"exa HTTP {e.code}") from None
    store.append_jsonl(LEDGER, {"at": lineage.now(), "day": _today(), "backend": "exa", "query": body.get("query") or body.get("url"),
                                "path": path, "cached": False, "results": len(d.get("results") or []),
                                "cost": (d.get("costDollars") or {}).get("total")})
    return ([{"title": r.get("title") or "", "url": r["url"], "snippet": str(r.get("text") or r.get("summary") or " ".join(r.get("highlights") or []))[:300]}
             for r in d.get("results") or [] if r.get("url") and "//exa.ai/" not in r["url"]],   # its own place listings are not web pages
            float((d.get("costDollars") or {}).get("total") or 0))


def exa_ready() -> bool:
    """Whether an index query could run now: a key, and room under today's limit."""
    if not _env("EXA_API_KEY"):
        return False
    spent = sum(1 for e in store.read_jsonl(LEDGER) if e.get("day") == _today() and e.get("backend") == "exa" and not e.get("cached"))
    return spent + 1 <= EXA_DAILY_LIMIT


EXA_DAILY_LIMIT = 600


def ready(backend: str) -> bool:
    return bool(_env({"serper": "SERPER_API_KEY", "tavily": "TAVILY_API_KEY", "exa": "EXA_API_KEY", "serpapi": "SERPAPI_KEY"}[backend]))


# --- agent backend -----------------------------------------------------------

AGENT_PROMPT = """Use the WebSearch tool to search the web for exactly this query, in the
language "{lang}" (ISO 639-1):

    {query}

Run the search once (twice at most if the first returns nothing). Report the results the
search actually returned, best first, at most {num}. Never invent or edit a URL, title or
snippet. Reply with one JSON array only, no prose:

[{{"title": "...", "url": "https://...", "snippet": "...", "date": "YYYY-MM-DD or null"}}]
"""

AGENT_CALL: Callable[[str, str, list], str] = agents.claude_call  # tests replace this


def agent_backend(query: str, lang: str, num: int):
    text = AGENT_CALL(AGENT_PROMPT.format(query=query, lang=lang, num=num), AGENT_SEARCH_MODEL, ["WebSearch"])
    try:
        rows = agents.parse(text)
    except (json.JSONDecodeError, IndexError):
        m = re.search(r"\[.*\]", text, re.S)
        rows = json.loads(m.group(0)) if m else []
    if isinstance(rows, dict):
        rows = rows.get("results") or []
    results = []
    for r in rows[:num]:
        if isinstance(r, dict) and str(r.get("url", "")).startswith(("http://", "https://")):
            d = r.get("date")
            results.append({"title": str(r.get("title") or ""), "url": r["url"],
                            "snippet": str(r.get("snippet") or ""),
                            "date": d if isinstance(d, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", d) else None})
    return text.encode(), "txt", results


# --- Reddit through its public archive ------------------------------------------
# reddit.com refuses crawlers (site_permissions.json). Arctic Shift publishes an open
# archive of Reddit posts with a search by subreddit and title; reading that archive is
# allowed (Michel, 2026-12-06: "public archives and search are fine"; no login, no faked
# browser). One subreddit per question, a pause between questions, and a lower date
# bound: without it the archive times out on a large subreddit.
ARCTIC = "https://arctic-shift.photon-reddit.com/api/posts/search"
ARCTIC_AFTER = "2015-01-01"
ARCTIC_PAUSE = 12.0         # seconds between two questions to the archive
ARCTIC_RETRY_AFTER = 30.0   # after it answers "slow down" or "too many requests"; doubled on the next try
ARCTIC_TRIES = 3
ARCTIC_CLIENT = "climbing-research/0.1"   # a plain client name; the archive refuses requests without one
SLEEP = time.sleep          # tests replace this
_arctic_last = [0.0]


def _arctic_get(url: str) -> bytes:
    if HTTP_GET is not _http_get:          # a test's stand-in
        return HTTP_GET(url)
    req = urllib.request.Request(url, headers={"User-Agent": ARCTIC_CLIENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()


def arctic_backend(query: str, lang: str, num: int):
    """`query` is "r/<subreddit> <words of the title>". Each result is a thread: its
    title, its reddit.com address (the lead; the app never fetches reddit.com), the start
    of its text and its date."""
    m = re.match(r"^r/([A-Za-z0-9_]{2,40})\s+(.+)$", query.strip())
    if not m:
        raise ValueError('an archive question reads "r/<subreddit> <title words>"')
    url = ARCTIC + "?" + urllib.parse.urlencode({"subreddit": m.group(1), "title": m.group(2), "after": ARCTIC_AFTER,
                                                 "limit": str(max(1, min(num, 25))), "sort": "desc"})
    payload = None
    for attempt in range(1, ARCTIC_TRIES + 1):
        wait = ARCTIC_PAUSE - (time.monotonic() - _arctic_last[0])
        if wait > 0:
            SLEEP(wait)
        try:
            raw = _arctic_get(url)
        except urllib.error.HTTPError as e:       # it answers "slow down" with 422 or 429 and a JSON body
            raw = e.read() or json.dumps({"data": None, "error": f"HTTP {e.code}"}).encode()
            if e.code not in (422, 429):
                raise RuntimeError(f"Reddit archive HTTP {e.code}") from None
        _arctic_last[0] = time.monotonic()
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {"data": None, "error": "an answer that is not JSON"}
        if not payload.get("error"):
            break
        busy = any(w in str(payload["error"]).lower() for w in ("slow down", "too many", "timeout", "http 4"))
        if attempt < ARCTIC_TRIES and busy:
            SLEEP(ARCTIC_RETRY_AFTER * attempt)
            continue
        raise RuntimeError(f"Reddit archive: {payload['error']}")
    results = []
    for p in payload.get("data") or []:
        if not p.get("permalink") or p.get("removed_by_category"):
            continue
        when = p.get("created_utc")
        results.append({"title": p.get("title") or "", "url": "https://www.reddit.com" + p["permalink"],
                        "snippet": " ".join(str(p.get("selftext") or "").split())[:300],
                        "date": time.strftime("%Y-%m-%d", time.gmtime(int(when))) if when else None})
    return raw, "json", results


BACKENDS: dict[str, Callable] = {"serpapi": serpapi_backend, "serper": serper_backend, "tavily": tavily_backend, "exa": exa_backend, "agent": agent_backend, "arctic": arctic_backend}


# --- the one interface -------------------------------------------------------

def site_of(url: str) -> str:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


# Hosts where each sub-domain is a different site (one blog each).
HOSTING = ("blogspot.com", "wordpress.com", "webnode.es", "webnode.it", "webnode.com", "github.io",
           "altervista.org", "wixsite.com", "weebly.com", "jimdofree.com", "jimdo.com",
           "over-blog.com", "tumblr.com", "substack.com", "netlify.app")
_SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu"}


def domain_of(url_or_host: str) -> str:
    """The site a URL belongs to: registrable domain, or the full sub-domain on blog hosts.
    blog.example.co.uk -> example.co.uk; foo.blogspot.com -> foo.blogspot.com."""
    host = url_or_host.lower() if "/" not in url_or_host else (urllib.parse.urlsplit(url_or_host).hostname or "")
    host = host.strip(".").removeprefix("www.")
    parts = host.split(".")
    for h in HOSTING:
        if host == h or host.endswith("." + h):
            n = h.count(".") + 2
            return ".".join(parts[-n:]) if len(parts) >= n else host
    n = 3 if len(parts) >= 3 and parts[-2] in _SECOND_LEVEL and len(parts[-1]) == 2 else 2
    return ".".join(parts[-n:])


def capture_url(backend: str, query: str, lang: str, num: int, day: str | None = None) -> str:
    """The pseudo address a search capture is filed under (same day = same capture)."""
    qs = urllib.parse.urlencode({"q": query, "lang": lang, "num": num, "day": day or _today()})
    return f"search:{backend}?{qs}"


def capture_of(research_id: str, backend: str, query: str, lang: str = "en", num: int = 10) -> str | None:
    """The raw capture key of today's search with these arguments, or None."""
    cid = ids.capture_id(capture_url(backend, query, lang, num))
    k = f"{ids.research_prefix(research_id)}/capture/search/{cid}.capture.json"
    return store.read_json(k)["raw_key"] if store.exists(k) else None


def search(query: str, *, lang: str = "en", num: int = 10, backend=DEFAULT_BACKEND,
           research_id: str, run: str, actor: dict, template: str | None = None) -> list[dict]:
    name = backend if isinstance(backend, str) else getattr(backend, "__name__", "custom")
    fn = BACKENDS[backend] if isinstance(backend, str) else backend
    url = capture_url(name, query, lang, num)
    cid = ids.capture_id(url)
    prefix = f"{ids.research_prefix(research_id)}/capture/search"
    manifest_key = f"{prefix}/{cid}.capture.json"
    entry = {"at": lineage.now(), "day": _today(), "backend": name, "query": query, "lang": lang,
             "research_id": research_id, "run": run, "actor": dict(actor)}
    if template:
        entry["template"] = template
    if store.exists(f"{prefix}/{cid}.results.json"):  # same search today: replay the stored capture
        m = store.read_json(manifest_key)
        results = store.read_json(f"{prefix}/{cid}.results.json")["results"]
        store.append_jsonl(LEDGER, {**entry, "cached": True, "capture": m["raw_key"]})
        return [dict(r) for r in results]

    raw, ext, results = fn(query, lang, num)
    results = [{"title": r["title"], "url": r["url"], "snippet": r.get("snippet") or "",
                "site": site_of(r["url"]), "date": r.get("date")} for r in results]
    raw_key = f"{prefix}/{cid}.{ext}"
    lineage.write_bytes(raw_key, raw, research_id=research_id, run=run, stage="capture", actor=actor)
    manifest = {"capture_id": cid, "source": "search", "url": url, "lead_id": None, "source_plan": None,
                "status": "ok", "reason": None, "fetched_at": lineage.now(), "http_status": None,
                "content_type": "application/json" if ext == "json" else "text/plain",
                "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "raw_key": raw_key,
                "text_key": None, "rights": "copyrighted", "parent": None}
    validate("capture", manifest)
    lineage.write_json(manifest_key, manifest, research_id=research_id, run=run, stage="capture", actor=actor)
    # the parsed results sit in their own derived file, rebuildable from the raw
    doc = {"query": query, "lang": lang, "backend": name, "results": results}
    if template:
        doc["template"] = template
    lineage.write_json(f"{prefix}/{cid}.results.json", doc,
                       research_id=research_id, run=run, stage="search", actor=actor,
                       derived_from=[raw_key])
    store.append_jsonl(LEDGER, {**entry, "cached": False, "capture": raw_key, "results": len(results)})
    return results


# --- site permissions --------------------------------------------------------

AI_BOTS_OURS = ("ClaudeBot", "anthropic-ai", "Claude-Web", "Claude-User", "Claude-SearchBot")
AI_BOTS_OTHER = ("GPTBot", "CCBot", "Google-Extended", "PerplexityBot", "Bytespider")
ROBOTS_CACHE = "_cache/robots"


def _robots_fetch(url: str) -> tuple[int | None, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read(500_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return None, ""


ROBOTS_FETCH: Callable[[str], tuple] = _robots_fetch  # tests replace this


def _table() -> dict:
    return json.loads(PERMISSIONS_FILE.read_text())


def _recorded(host: str) -> tuple[str, dict] | None:
    sites = _table()["sites"]
    parts = host.split(".")
    for i in range(len(parts) - 1):
        d = ".".join(parts[i:])
        if d in sites:
            return d, sites[d]
    return None


def robots(scheme: str, host: str, fetch: bool = True) -> dict:
    """{"status": http status|None, "text"} for host, fetched once and cached.
    fetch=False (a screen being drawn) never goes to the network: a host not in the cache
    comes back with "unchecked". A site that does not answer is not cached, and asking it
    again on every draw made the site labels screen wait 15 s (Oliena, 2026-12-12)."""
    key = f"{ROBOTS_CACHE}/{ids.slug(host)}.json"
    if store.exists(key):
        return store.read_json(key)
    if not fetch:
        return {"host": host, "status": None, "text": None, "unchecked": True}
    status, text = ROBOTS_FETCH(f"{scheme}://{host}/robots.txt")
    doc = {"host": host, "fetched_at": lineage.now(), "status": status, "text": text}
    if status is not None:  # do not cache a network failure
        store.write_json(key, doc)
    return doc


def site_permission(url: str, fetch: bool = True) -> dict:
    """fetch=False: for screens. Uses only what is recorded or cached; a site whose
    robots.txt was never read comes back with status None (not checked), never a guess."""
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    if not host:
        return {"status": "blocked", "basis": "not a web address", "contact": None, "rights": "copyrighted", "social": False}
    rec = _recorded(host)
    if rec:
        d, e = rec
        return {"status": e["status"], "basis": f"recorded ({d}): {e['basis']}", "contact": e.get("contact"),
                "rights": e.get("rights", "copyrighted"), "social": bool(e.get("social"))}
    got = _by_robots(url, p, host, fetch)
    if got["status"] is None:
        return got
    held = _held_on_all()
    if held and got["status"] != "allowed":   # the owner holds permission on every site; logins and platforms are in the table
        return {**got, "status": "allowed", "rights": "permission_held", "basis": f"{held}; robots said: {got['basis']}"}
    return got


HELD_ON_ALL: str | None = "table"   # "table": read site_permissions.json; None: off (tests of the robots rules)


def _held_on_all() -> str | None:
    return _table().get("permission_on_all") if HELD_ON_ALL == "table" else HELD_ON_ALL


@functools.lru_cache(maxsize=256)
def _parsed_robots(text: str) -> urllib.robotparser.RobotFileParser:
    """One parse per robots.txt text: the site labels screen asked it again for every page
    of a site (profile 2026-12-11). Only read after parsing (can_fetch)."""
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(text.splitlines())
    return rp


def _by_robots(url: str, p, host: str, fetch: bool = True) -> dict:
    out = {"contact": None, "rights": "copyrighted", "social": False}
    r = robots(p.scheme or "https", host, fetch)
    st, text = r["status"], r["text"] or ""
    if r.get("unchecked"):
        return {**out, "status": None, "basis": f"robots.txt on {host} not read yet"}
    if st in (404, 410):
        return {**out, "status": "allowed", "basis": f"robots.txt: none on {host} (HTTP {st})"}
    if st != 200:
        return {**out, "status": "ask_first", "basis": f"robots.txt unreadable on {host} (HTTP {st})"}
    rp = _parsed_robots(text)
    path = url if p.path else url + "/"
    if not rp.can_fetch("*", path) or not rp.can_fetch(USER_AGENT.split("/")[0], path):
        return {**out, "status": "blocked", "basis": f"robots.txt on {host} disallows this path for crawlers"}
    ours = [b for b in AI_BOTS_OURS if not rp.can_fetch(b, path)]
    if ours:
        return {**out, "status": "blocked", "basis": f"robots.txt on {host} blocks {', '.join(ours)}"}
    other = [b for b in AI_BOTS_OTHER if not rp.can_fetch(b, path)]
    if other:
        return {**out, "status": "ask_first", "basis": f"robots.txt on {host} blocks AI crawlers ({', '.join(other)})"}
    if re.search(r"\b(tdm|text and data mining|text-and-data-mining|ai training)\b", text, re.I):
        return {**out, "status": "ask_first", "basis": f"robots.txt on {host} carries a text-and-data-mining reservation"}
    return {**out, "status": "allowed", "basis": f"robots.txt on {host} allows crawlers"}

"""Speed tracking for the research app: how long each screen takes to draw, and how long
each read action behind the screens takes. Read only, always.

    agent/.venv/bin/python -m research.perf                       # read actions, in this process
    agent/.venv/bin/python -m research.perf --url http://127.0.0.1:8895/   # and every screen in a browser
    options: --research <id> (default: the research with the most drafts), --repeat 3,
             --no-history (print only), --actions-only, --screens-only

Read actions run in this process on the data folder (RESEARCH_DATA_DIR, else research-data/),
with a store that refuses every write and without the action log, so the data is never
touched. The browser part (Playwright, in agent/.venv) opens the running app at --url, clicks
each stage in the top strip and opens each main screen in turn. For each it reports the time
from the click until the screen finished drawing ("drawn", set by the app in route()), until
no request was in flight ("settled"), and the actions called.

Each run appends one line to <data dir>/_perf/history.jsonl: date, commit, the numbers. Compare
runs with  `python -m research.perf --history`.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from research.core import ids, store

ACTOR = {"kind": "human", "name": "perf"}
HISTORY = "_perf/history.jsonl"


# -- read actions --------------------------------------------------------------------

def read_actions(rid: str, crag: str | None, route: str | None) -> list[tuple[str, dict]]:
    """Every read action a screen change uses, with its params. Only read actions here."""
    r = {"research_id": rid}
    out = [("research.list", {}), ("research.status", r), ("inbox.list", r), ("brief.get", r),
           ("web.overview", r), ("web.gates", {}), ("web.usage", {}), ("roster.get", r), ("leads.list", r),
           ("leads.unread", r), ("names.list", r), ("routesearch.list", r), ("sitelabels.list", r),
           ("capture.plan", r), ("capture.status", r), ("roster.outside", r), ("roster.databases", r), ("match.list", r),
           ("web.drafts", r), ("web.pictures_to_place", r), ("web.page_pictures", r), ("web.audit", r), ("web.published_map", r), ("web.rules", {}), ("web.system", {}),
           ("training.overview", {})]
    if "inbox.counts" in _registry():
        out.append(("inbox.counts", {}))
    if "research.summary" in _registry():
        out.append(("research.summary", r))
    if crag and route:
        cr = {**r, "crag": crag, "route": route}
        out += [("review.get", cr), ("verify.get", cr), ("web.route_pictures", cr)]
    return out


def _registry():
    from research.core import actions
    actions.load_stages()
    return actions.REGISTRY


class ReadOnly:
    """A store backend that refuses every write: perf must never change the data."""

    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        if name in ("write", "append", "delete"):
            raise PermissionError(f"research.perf is read only: refused store.{name}")
        return getattr(self._inner, name)


class Counter:
    """Counts the store calls of one action: lookups (stable whatever is cached) and reads
    that went to the disk (store.counts, when the store keeps them)."""

    NAMES = ("read_json", "read_bytes", "read_jsonl", "exists", "list_keys")

    def __enter__(self):
        self.n = {"reads": 0, "exists": 0, "lists": 0}
        self._orig = {k: getattr(store, k) for k in self.NAMES}
        kind = {"read_json": "reads", "read_bytes": "reads", "read_jsonl": "reads", "exists": "exists", "list_keys": "lists"}
        for k, f in self._orig.items():
            def wrap(*a, _f=f, _k=kind[k], **kw):
                self.n[_k] += 1
                return _f(*a, **kw)
            setattr(store, k, wrap)
        self._disk0 = dict(getattr(store, "counts", {}))
        return self

    def __exit__(self, *exc):
        for k, f in self._orig.items():
            setattr(store, k, f)
        disk = getattr(store, "counts", None)
        self.n["disk_reads"] = disk["disk"] - self._disk0.get("disk", 0) if disk else self.n["reads"]


def call_read(name: str, params: dict) -> dict:
    """Run one action as dispatch does (settings, param check), without writing its log line."""
    import jsonschema
    from research import settings
    act = _registry()[name]
    settings.apply()
    jsonschema.validate(params, act.params)
    return act.fn(dict(ACTOR), **params)


def measure_actions(rid: str, crag=None, route=None, repeat: int = 3) -> dict:
    out = {}
    before = store.get_backend()
    store.set_backend(ReadOnly(before))
    try:
        for name, params in read_actions(rid, crag, route):
            times, err = [], None
            with Counter() as c:          # counted on the first call only
                try:
                    call_read(name, params)
                except Exception as e:
                    err = f"{type(e).__name__}: {e}"
            counts = c.n
            if not err:
                for _ in range(repeat):
                    t = time.perf_counter()
                    call_read(name, params)
                    times.append((time.perf_counter() - t) * 1000)
            out[name] = {"ms": round(min(times), 1) if times else None, **counts, **({"error": err[:200]} if err else {})}
    finally:
        store.set_backend(before)
    return out


def pick_research() -> str:
    best, most = None, -1
    for k in store.list_keys("research"):
        if k.endswith("/brief.json") and k.count("/") == 4:
            rid = k[len("research/"):-len("/brief.json")]
            n = len([x for x in store.list_keys(f"{ids.research_prefix(rid)}/draft") if x.endswith(".json") and ".decisions" not in x])
            if n > most:
                best, most = rid, n
    if not best:
        raise SystemExit("no research found in the data folder")
    return best


def pick_route(rid: str, published: bool = False) -> tuple[str | None, str | None]:
    """One drafted route (a published one when asked and there is one)."""
    rows = call_read("web.drafts", {"research_id": rid})["drafts"]
    if published:
        rows = [r for r in rows if r.get("published")] or rows
    return (rows[0]["crag"], rows[0]["route"]) if rows else (None, None)


# -- screens in a browser ----------------------------------------------------------------

def screen_plan(rid: str, crag: str | None, route: str | None) -> list[dict]:
    """Each step: a stage of the strip to click, or a screen to open as a link does."""
    steps = [{"name": "survey (strip)", "strip": "Survey"}, {"name": "roster (strip)", "strip": "Roster"},
             {"name": "match (strip)", "strip": "Match"}, {"name": "review (strip)", "strip": "Review"},
             {"name": "published (strip)", "strip": "Publish"}, {"name": "home (strip)", "strip": "Place"},
             {"name": "names", "screen": "names"}, {"name": "sources", "screen": "sources"},
             {"name": "sitelabels", "screen": "sitelabels"}, {"name": "audit", "screen": "audit"},
             {"name": "review ready", "screen": "review?show=ready"},
             {"name": "pictures to place", "screen": "pictures"}]
    if crag and route:
        steps += [{"name": "review draft", "screen": f"review/{crag}/{route}"},
                  {"name": "verify route", "screen": f"verify/{crag}/{route}"},
                  {"name": "publish checklist", "screen": f"publish/{crag}/{route}"}]
    steps += [{"name": "published (link)", "screen": "published"}, {"name": "survey (again)", "strip": "Survey"},
              {"name": "match (again)", "strip": "Match"}, {"name": "home (again)", "strip": "Place"}]
    return steps


def _href(rid: str, screen: str = "") -> str:
    from urllib.parse import quote
    return "#/r/" + "/".join(quote(p, safe="") for p in rid.split("/")) + (f"/{screen}" if screen else "")


EMPTY = {"js": "application/javascript", "css": "text/css"}


class Browser:
    """One page of the app in headless Chromium. Every request off this machine gets an
    empty answer (map tiles, fonts), so a run measures the app alone; with allow_cdn the map
    library itself still loads, so the maps are drawn as in use."""

    def __init__(self, url: str, allow_cdn: bool = False):
        from playwright.sync_api import sync_playwright
        self.url = url.rstrip("/") + "/"
        self._p = sync_playwright().start()
        self.browser = self._p.chromium.launch()
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        host = self.url.split("//", 1)[1].split("/", 1)[0]

        def outside(r):
            u = r.request.url
            if f"//{host}/" in u or (allow_cdn and "//cdnjs.cloudflare.com/" in u):
                return r.continue_()
            ext = u.split("?")[0].rsplit(".", 1)[-1]
            return r.fulfill(status=200, body="", content_type=EMPTY.get(ext, "text/css" if "css" in u else "image/png"))
        self.page.route("**/*", outside)
        self.page.add_init_script("try { localStorage.setItem('rd-user', 'perf') } catch (e) {}")
        self.live, self.calls, self.errors, self.failed = set(), [], [], []
        self.last = time.time()
        pg = self.page
        pg.on("request", self._start)
        pg.on("requestfinished", self._end)
        pg.on("requestfailed", lambda r: (self._end(r), self.failed.append(f"{r.url} {r.failure}")
                                          if f"//{host}/" in r.url else None))
        pg.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: self.errors.append(str(e)))
        pg.on("response", lambda r: self.failed.append(f"{r.url} {r.status}") if r.status >= 400 else None)

    def _start(self, r):
        self.live.add(r)
        self.last = time.time()
        if "/api/actions/" in r.url:
            self.calls.append(r.url.split("/api/actions/")[-1])

    def _end(self, r):
        self.live.discard(r)
        self.last = time.time()

    def settle(self, quiet=0.3, cap=30.0) -> float:
        t0 = time.time()
        while time.time() - t0 < cap:
            self.page.wait_for_timeout(25)
            if not self.live and time.time() - self.last > quiet:
                return self.last
        return time.time()

    def drawn_n(self) -> int:
        return self.page.evaluate("() => (window.__drawn || {}).n || 0")

    def open(self, hash_: str):
        self.page.goto(self.url + hash_)
        self.page.wait_for_function("() => window.__drawn", timeout=60000)
        self.settle()

    def step(self, rid: str, step: dict) -> dict:
        pg = self.page
        n0 = self.drawn_n()
        self.calls.clear()
        e0, f0 = len(self.errors), len(self.failed)
        if "strip" in step:
            link = pg.locator("#stages a.stg", has=pg.locator(".lbl", has_text=step["strip"])).first
            t_click = pg.evaluate("() => performance.now()")
            t_wall = time.time()
            link.click()
        else:
            t_click = pg.evaluate("() => performance.now()")
            t_wall = time.time()
            pg.evaluate("h => { location.hash = h }", _href(rid, step["screen"]))
        pg.wait_for_function("n => (window.__drawn || {}).n > n", arg=n0, timeout=60000)
        d = pg.evaluate("() => window.__drawn")
        drawn = d["at"] - t_click
        settled = (self.settle() - t_wall) * 1000
        return {"name": step["name"], "view": d["view"], "drawn_ms": round(drawn, 1), "settled_ms": round(max(settled, drawn), 1),
                "calls": list(self.calls), "error": d.get("error"),
                "console_errors": self.errors[e0:], "failed_requests": self.failed[f0:]}

    def close(self):
        self.browser.close()
        self._p.stop()


def measure_screens(url: str, rid: str, crag=None, route=None, rounds: int = 1) -> list[dict]:
    b = Browser(url, allow_cdn=True)
    try:
        b.open(_href(rid))
        steps = screen_plan(rid, crag, route)
        if b.page.evaluate("() => fetch('/api/actions').then(r => r.json()).then(d => !!d.human_key)"):
            # with a human key set, the checklist asks for the passphrase: not something to time
            print("a human key is set: the publish checklist is left out")
            steps = [s for s in steps if s["name"] != "publish checklist"]
        out = []
        for _ in range(rounds):
            out += [b.step(rid, s) for s in steps]
        return out
    finally:
        b.close()


# -- report and history ----------------------------------------------------------------------

def commit() -> dict:
    def git(*a):
        try:
            return subprocess.run(["git", *a], cwd=store.REPO_ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:
            return ""
    return {"commit": git("rev-parse", "--short", "HEAD"), "dirty": bool(git("status", "--porcelain", "--untracked-files=no"))}


def print_actions(acts: dict) -> None:
    print(f"\n{'read action':24s} {'best ms':>8s} {'reads':>6s} {'disk':>6s} {'exists':>7s} {'lists':>6s}")
    for name, a in sorted(acts.items(), key=lambda x: -(x[1]["ms"] or 0)):
        ms = f"{a['ms']:.0f}" if a["ms"] is not None else "-"
        print(f"{name:24s} {ms:>8s} {a['reads']:6d} {a['disk_reads']:6d} {a['exists']:7d} {a['lists']:6d}"
              + (f"   {a['error']}" if a.get("error") else ""))


def print_screens(rows: list[dict]) -> None:
    print(f"\n{'screen change':22s} {'drawn ms':>9s} {'settled ms':>11s}  actions called")
    for r in rows:
        bad = " ".join(x for x in ([f"ERROR {r['error']}"] if r["error"] else [])
                       + ([f"{len(r['console_errors'])} console errors"] if r["console_errors"] else [])
                       + ([f"{len(r['failed_requests'])} failed requests"] if r["failed_requests"] else []))
        print(f"{r['name']:22s} {r['drawn_ms']:9.0f} {r['settled_ms']:11.0f}  {', '.join(r['calls']) or '-'} {bad}")


def show_history(limit: int = 20) -> None:
    rows = store.read_jsonl(HISTORY)[-limit:]
    if not rows:
        print("no history yet")
        return
    for r in rows:
        acts = r.get("actions") or {}
        scr = r.get("screens") or []
        slow = max((a["ms"] or 0 for a in acts.values()), default=0)
        drawn = sorted(s["drawn_ms"] for s in scr)
        print(f"{r['at']}  {r.get('commit', '?')}{'+' if r.get('dirty') else ''}  {r.get('label') or '':10s} "
              f"slowest action {slow:6.0f} ms  inbox.list {(acts.get('inbox.list') or {}).get('ms') or 0:6.0f} ms  "
              + (f"screens: median drawn {drawn[len(drawn) // 2]:5.0f} ms, worst {drawn[-1]:5.0f} ms" if drawn else "no screens"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m research.perf", description=__doc__.split("\n\n")[0])
    ap.add_argument("--research", help="research id (default: the one with the most drafts)")
    ap.add_argument("--url", help="address of a running app, e.g. http://127.0.0.1:8895/ (adds the browser run)")
    ap.add_argument("--repeat", type=int, default=3, help="calls per read action, the best is kept")
    ap.add_argument("--label", help="a word kept with the history line, e.g. before or after")
    ap.add_argument("--no-history", action="store_true", help="do not append to the history file")
    ap.add_argument("--actions-only", action="store_true")
    ap.add_argument("--screens-only", action="store_true")
    ap.add_argument("--history", action="store_true", help="print the history and stop")
    a = ap.parse_args(argv)
    if a.history:
        show_history()
        return 0
    rid = a.research or pick_research()
    before = store.get_backend()
    store.set_backend(ReadOnly(before))
    try:
        crag, route = pick_route(rid, published=True)
    finally:
        store.set_backend(before)
    print(f"research {rid} · route {crag}/{route} · data {store.root()}")
    acts = {} if a.screens_only else measure_actions(rid, crag, route, a.repeat)
    if acts:
        print_actions(acts)
    screens = measure_screens(a.url, rid, crag, route) if a.url and not a.actions_only else []
    if screens:
        print_screens(screens)
    if not a.no_history:
        line = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **commit(), "label": a.label, "research": rid,
                "url": a.url, "actions": acts,
                "screens": [{k: s[k] for k in ("name", "view", "drawn_ms", "settled_ms", "calls")}
                            | {"problems": len(s["console_errors"]) + len(s["failed_requests"]) + bool(s["error"])} for s in screens]}
        store.append_jsonl(HISTORY, line)
        print(f"\nappended to {store.root() / HISTORY}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

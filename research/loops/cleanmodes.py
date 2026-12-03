"""Page-cleaning modes compared on pages with known answers (dev only, measured loop).

    agent/.venv/bin/python -m research.loops.cleanmodes [--workers 3] [--limit N] [--dry-run]

Pages: the UKC and theCrag DEV gold items (raw pages in _gold/extraction/<site>-cache/)
and the prose DRAFTS (_gold/extraction/prose-drafts.jsonl + prose-cache/; unapproved
drafts whose values carry their quotes: usable to compare modes, not gold). Never the
multi-pitch items (held out) and never a test item.

Each page's input text is built three ways with capture.clean_html: "trimmed" (no
selector), "minimal", "fallback" (trimmed unless it keeps under 80% of minimal's text).
The real extraction agent runs through extract.process (quote checks included) and the
extraction scorer judges the records. Replies are cached on disk by a hash of the full
prompt (research-data/_loops/cleanmodes/cache/), so a rerun costs nothing and fallback
(always equal to one of the other two inputs) costs nothing extra. If the usage limit
is hit the run stops, writes its progress and NO verdict.

Report (research-data/_loops/cleanmodes/<date>/report.{json,md}) per mode and per
source: every scorer metric; expected values whose quote (prose) or value (ukc,
theCrag) is ABSENT from the input text (content lost by cleaning); characters and
tokens per page; agent quotes found only in minimal's extra text (clutter quoted);
wall time per page.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from research.agents.extraction import gold_web as W
from research.agents.extraction import scorer
from research.core import agents, evalkit, store
from research.stages import capture, extract
from research.stages.extract import ws

OUT = "_loops/cleanmodes"
MODES = ("trimmed", "minimal", "fallback")
LIMIT_WORDS = re.compile(r"usage limit|hit your limit|limit reached|rate limit|quota|5-hour limit|weekly limit", re.I)


class UsageLimit(RuntimeError):
    pass


# -- pages --------------------------------------------------------------------------

def _raw(site: str, url: str) -> bytes | None:
    k = f"{W.OUT}/{site}-cache/{W.url_key(url)}.html"
    return store.read_bytes(k) if store.exists(k) else None


def pages() -> list[dict]:
    """[{"id", "source", "group", "url", "raw", "expected", "probes"}]; probes are
    (field, kind, needle): kind "quote" (prose: the quote must be in the text) or "value"."""
    out = []
    for site in ("ukc", "thecrag"):
        split_k = f"{W.OUT}/{site}-split.json"
        if not store.exists(split_k):
            continue
        dev = set(store.read_json(split_k).get("dev", []))
        for it in W.read_items(site):
            if it["id"] not in dev:
                continue
            url = it["input"]["url"]
            raw = _raw(site, url)
            if raw is None:
                continue
            probes = []
            for r in it["expected"]["routes"]:
                probes.append(("name", "value", r["name"]))
                if r.get("grade"):
                    probes.append(("grade", "value", r["grade"]))
                if r.get("length_m") is not None:
                    probes.append(("length", "metres", r["length_m"]))
                if r.get("pitches") is not None and site != "thecrag":  # theCrag: counted from the grade list
                    probes.append(("pitches", "count", r["pitches"]))
                for g in (r.get("pitch_grades") or {}).values():
                    if g:
                        probes.append(("pitch_grade", "value", g))
            out.append({"id": it["id"], "source": site, "group": site, "url": url, "raw": raw,
                        "expected": it["expected"], "probes": probes})
    dk = f"{W.OUT}/prose-drafts.jsonl"
    if store.exists(dk):
        for d in (json.loads(x) for x in store.read_bytes(dk).decode().splitlines() if x.strip()):
            raw = _raw("prose", d["url"])
            if raw is None:
                continue
            routes, probes = [], []
            for r in d["routes"]:
                f = r["fields"]
                v = {k: (f.get(k) or {}).get("value") for k in ("name", "grade", "length_m", "pitches")}
                pg = {p["number"]: p.get("value") for p in r.get("pitch_grades") or []}
                routes.append(W.route_expected(v["name"], v["grade"], v["length_m"], v["pitches"], pg))
                for k in ("name", "grade", "length_m", "pitches"):
                    q = (f.get(k) or {}).get("quote")
                    if (f.get(k) or {}).get("value") is not None and q:
                        probes.append((k.replace("_m", ""), "quote", q))
                for p in r.get("pitch_grades") or []:
                    if p.get("value") and p.get("quote"):
                        probes.append(("pitch_grade", "quote", p["quote"]))
            out.append({"id": d["id"], "source": d["source"], "group": "prose", "url": d["url"], "raw": raw,
                        "expected": {"routes": routes}, "probes": probes})
    return out


def present(probe, text: str) -> bool:
    _, kind, needle = probe
    if kind in ("quote", "value"):
        return ws(str(needle)) in ws(text)
    if kind == "metres":
        return W.number_m_in(needle, text)
    if kind == "count":
        return re.search(rf"(?<![\d.,]){int(needle)}\s*(?:pitch|pitches|tiri|lunghezze|seill|largos|longueurs)",
                         text, re.I) is not None
    return False


# -- the cached model call ------------------------------------------------------------

class Caller:
    """claude -p with replies cached on disk by a hash of model + prompt (under
    `<prefix>/cache/`); raises UsageLimit (and refuses further calls) at the usage limit."""

    def __init__(self, dry_run: bool = False, prefix: str = OUT):
        self.dry_run, self.stop, self.lock, self.prefix = dry_run, None, threading.Lock(), prefix
        self.calls = self.cached = 0

    def key(self, prompt: str, model: str) -> str:
        return f"{self.prefix}/cache/{hashlib.sha256((model + chr(0) + prompt).encode()).hexdigest()}.json"

    def __call__(self, prompt: str, model: str, tools: list) -> str:
        k = self.key(prompt, model)
        if store.exists(k):
            with self.lock:
                self.cached += 1
            return store.read_json(k)["result"]
        if self.stop or self.dry_run:
            raise UsageLimit(self.stop or "dry run: no model calls")
        import subprocess
        t0 = time.time()
        argv = ["claude", "-p", prompt, "--model", model, "--output-format", "json"]
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL)
        secs = time.time() - t0
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError:
            payload = {"is_error": True, "result": (proc.stdout or proc.stderr)[:400]}
        msg = str(payload.get("result") or proc.stderr)[:400]
        if proc.returncode != 0 or payload.get("is_error"):
            if LIMIT_WORDS.search(msg) or LIMIT_WORDS.search(proc.stderr or ""):
                with self.lock:
                    self.stop = f"usage limit: {msg[:200]}"
                raise UsageLimit(self.stop)
            raise agents.AgentError(f"claude exited {proc.returncode}: {msg}")
        store.write_json(k, {"result": payload["result"], "seconds": round(secs, 1),
                             "duration_ms": payload.get("duration_ms"), "usage": payload.get("usage"),
                             "cost_usd": payload.get("total_cost_usd"), "model": model})
        with self.lock:
            self.calls += 1
        return payload["result"]


def _calls_for(caller: Caller, prompts: list[str], model: str) -> dict:
    """Usage and time of the cached replies a page's run used."""
    tok, secs = 0, 0.0
    for p in prompts:
        k = caller.key(p, model)
        if store.exists(k):
            c = store.read_json(k)
            u = c.get("usage") or {}
            tok += sum(int(u.get(x) or 0) for x in ("input_tokens", "cache_creation_input_tokens",
                                                     "cache_read_input_tokens"))
            secs += c.get("seconds") or 0
    return {"input_tokens": tok, "seconds": round(secs, 1)}


# -- one page in one mode ---------------------------------------------------------------

def quotes_of(records: list[dict]) -> list[tuple[str, str]]:
    out = []

    def walk(o, path):
        if isinstance(o, dict):
            for ev in o.get("evidence") or []:
                if isinstance(ev, dict) and ev.get("quote"):
                    out.append((path, ev["quote"]))
            for k, v in o.items():
                if k not in ("evidence", "lineage"):
                    walk(v, f"{path}.{k}" if path else k)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]")
    for r in records:
        walk(r, (r.get("name") or {}).get("value") or "?")
    return out


def run_page(page: dict, mode: str, texts: dict, caller: Caller, model: str) -> dict:
    text = texts[mode]
    inp = {"capture": f"_loops/cleanmodes/{page['id']}", "url": page["url"], "language_hint": None,
           "text": text, "pictures": []}
    absent = [{"field": f, "needle": str(n)[:120]} for f, k, n in page["probes"] if not present((f, k, n), text)]
    row = {"id": page["id"], "source": page["source"], "group": page["group"], "mode": mode,
           "chosen": ("minimal" if text == texts["minimal"] else "trimmed") if mode == "fallback" else mode,
           "chars": len(text), "est_tokens": round(len(text) / 4), "probes": len(page["probes"]),
           "absent": absent}
    prompts: list[str] = []

    def recording(prompt, m, tools):
        prompts.append(prompt)
        return caller(prompt, m, tools)
    try:
        got = extract.process(inp, source="gold", call=recording, model=model)
        scores = scorer.score(page["expected"], got)
        row["metrics"] = {k: v for k, v in scores.items() if k != "hard_fail"}
        row["hard_fail"] = bool(scores.get("hard_fail"))
        row["repairs"] = got["repairs"]
        row["records"] = [{"name": r["name"]["value"],
                           "grade": ((r.get("grade") or {}).get("value") or {}).get("value"),
                           "length_m": scorer.length_m(r), "pitches": scorer.pitch_count(r)} for r in got["records"]]
        tw, mw = ws(texts["trimmed"]), ws(texts["minimal"])
        row["clutter_quotes"] = [{"where": w, "quote": q[:200]} for w, q in quotes_of(got["records"])
                                 if ws(q) not in tw and ws(q) in mw]
        row["error"] = None
    except UsageLimit:
        raise
    except Exception as e:  # scored zero, as the harness does
        row["error"] = f"{type(e).__name__}: {str(e)[:300]}"
        row["metrics"] = {m: 0.0 for m in ("name", "grade", "length", "pitches", "pitch_grade", "no_invented")}
        row["hard_fail"] = False
        row["clutter_quotes"] = []
    row.update(_calls_for(caller, prompts, model))
    return row


# -- report ----------------------------------------------------------------------------

def _stats(xs):
    xs = [x for x in xs if x is not None]
    return {"median": statistics.median(xs) if xs else None, "max": max(xs) if xs else None,
            "total": sum(xs) if xs else 0}


def summarise(rows: list[dict]) -> dict:
    out = {}
    for mode in MODES:
        mrows = [r for r in rows if r["mode"] == mode]
        groups = {"all": mrows}
        for r in mrows:
            groups.setdefault(r["group"], []).append(r)
        out[mode] = {}
        for g, rs in groups.items():
            metrics, _ = evalkit._mean([{"metrics": r["metrics"]} for r in rs])
            out[mode][g] = {
                "n": len(rs), "metrics": metrics,
                "hard_fails": sum(r["hard_fail"] for r in rs),
                "errors": sum(1 for r in rs if r.get("error")),
                "invented_total": sum(r["metrics"].get("invented", 0) for r in rs),
                "spurious_total": sum(r["metrics"].get("spurious_routes", 0) for r in rs),
                "probes": sum(r["probes"] for r in rs),
                "absent": sum(len(r["absent"]) for r in rs),
                "pages_with_absent": sum(1 for r in rs if r["absent"]),
                "chars": _stats([r["chars"] for r in rs]),
                "est_tokens": _stats([r["est_tokens"] for r in rs]),
                "input_tokens": _stats([r.get("input_tokens") for r in rs]),
                "seconds": _stats([r.get("seconds") for r in rs]),
                "clutter_quotes": sum(len(r["clutter_quotes"]) for r in rs),
                "pages_with_clutter_quotes": sum(1 for r in rs if r["clutter_quotes"]),
                "repairs": sum(r.get("repairs") or 0 for r in rs),
                "chose_minimal": sum(1 for r in rs if r["chosen"] == "minimal") if mode == "fallback" else None,
            }
    return out


def markdown(summary: dict, meta: dict) -> str:
    cols = ["name", "grade", "length", "pitches", "pitch_grade", "no_invented"]
    lines = [f"# Cleaning modes compared ({meta['date']}, model {meta['model']})", "",
             f"Pages: {meta['pages']} (ukc dev, thecrag dev, prose DRAFTS: unapproved, quotes checked). "
             f"Model calls made {meta['calls']}, cached {meta['cached']}.", "",
             "| mode | group | n | " + " | ".join(cols) + " | invented | spurious | hard | err | absent/probes | "
             "chars med/max | tokens med/max | sec med | clutter q (pages) | repairs |",
             "|" + "---|" * (len(cols) + 13)]
    for mode, groups in summary.items():
        for g, s in groups.items():
            m = s["metrics"]
            lines.append(f"| {mode} | {g} | {s['n']} | " + " | ".join(f"{m.get(c, 0):.3f}" for c in cols)
                         + f" | {s['invented_total']:.0f} | {s['spurious_total']:.0f} | {s['hard_fails']} | {s['errors']}"
                         f" | {s['absent']}/{s['probes']} | {s['chars']['median']:.0f}/{s['chars']['max']}"
                         f" | {s['input_tokens']['median'] or 0:.0f}/{s['input_tokens']['max'] or 0}"
                         f" | {s['seconds']['median'] or 0:.0f} | {s['clutter_quotes']} ({s['pages_with_clutter_quotes']})"
                         f" | {s['repairs']} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m research.loops.cleanmodes")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=None, help="first N pages only (smoke run)")
    ap.add_argument("--dry-run", action="store_true", help="cached replies only, no model calls")
    ap.add_argument("--model", default=None)
    a = ap.parse_args(argv)
    model = a.model or agents.load("extraction")["config"]["model"]
    ps = pages()[: a.limit] if a.limit else pages()
    caller = Caller(dry_run=a.dry_run)
    date = time.strftime("%Y-%m-%d")
    folder = f"{OUT}/{date}"
    texts = {p["id"]: {m: capture.clean_html(p["raw"], p["url"], mode=m) for m in MODES} for p in ps}
    rows, stopped = [], None
    jobs = [(p, m) for p in ps for m in ("trimmed", "minimal")]

    def one(job):
        p, m = job
        return run_page(p, m, texts[p["id"]], caller, model)
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futs = [pool.submit(one, j) for j in jobs]
        for f in futs:
            try:
                r = f.result()
            except UsageLimit as e:
                stopped = str(e)
                continue
            rows.append(r)
            store.write_bytes(f"{folder}/rows.jsonl",
                              "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows).encode())
            print(f"{len(rows):>4}/{len(jobs)} {r['mode']:<8} {r['id'][:50]:<50} "
                  f"{r['chars']:>7}ch name={r['metrics'].get('name', 0):.2f} absent={len(r['absent'])} "
                  f"{r.get('error') or ''}", flush=True)
    done = {(r["id"], r["mode"]) for r in rows}
    if not stopped:  # fallback = one of the two inputs already run: cached, no new calls
        for p in ps:
            if (p["id"], "trimmed") in done and (p["id"], "minimal") in done:
                rows.append(run_page(p, "fallback", texts[p["id"]], caller, model))
    meta = {"date": date, "model": model, "pages": len(ps), "calls": caller.calls, "cached": caller.cached,
            "done": len(rows), "jobs": len(jobs), "stopped": stopped}
    store.write_bytes(f"{folder}/rows.jsonl", "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows).encode())
    if stopped:
        store.write_json(f"{folder}/progress.json", meta)
        print(json.dumps({"stopped": stopped, "done": len(rows), "of": len(jobs)}))
        return {"meta": meta, "rows": rows}
    summary = summarise(rows)
    store.write_json(f"{folder}/report.json", {"meta": meta, "summary": summary})
    store.write_bytes(f"{folder}/report.md", markdown(summary, meta).encode())
    print(markdown(summary, meta))
    return {"meta": meta, "summary": summary, "rows": rows}


if __name__ == "__main__":
    main()

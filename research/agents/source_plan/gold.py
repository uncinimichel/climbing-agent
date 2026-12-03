"""Source plan agent gold, built mechanically from saved pages with known answers (no labelling).

    agent/.venv/bin/python -m research.agents.source_plan.gold [--dry-run]

Pages: the raw pages the extraction gold builders saved (git-ignored
research-data/_gold/extraction/{ukc,thecrag,prose}-cache/). Known answers: the UKC and theCrag
DEV extraction items and the prose DRAFTS (the same pages research.loops.cleanmodes uses,
through its pages()). Never an extraction TEST item (their pages are left out entirely),
never multi-pitch (held out from every tuning set; all its items are extraction test).

An item is one site:
    input     the source plan agent's input: outlines (capture.outline) of 3 to 5 SAMPLE pages of
              the site (the site's root page as landing when it was saved);
    expected  {"held": [{"id", "url", "cache", "group", "probes"}]: OTHER pages of the same
               site with known values/quotes (cleanmodes probes: (field, kind, needle)),
               "samples": [{"url", "cache", "needs_browser"}],
               "needs_browser": the mechanical site tag on the samples (engine.site_needs_browser),
               "needs_browser_reason"}.
A site with N known pages gives up to three items (the known pages dealt round-robin into
the held sets; samples come from the site's other pages). On a site with at least three
pages drawn by script, the first item's samples are those pages (so the needs-browser call
is measured).

Labels: "source" (ukc, thecrag, prose-<domain>), "kind" (evalkit.domain_kind of the
registrable domain), "domain". Split: a stable hash of the domain, so a site is wholly dev
or wholly test. Written to research-data/_gold/source_plan/{items.jsonl, split.json, skipped.json}.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from urllib.parse import urlsplit

from research.agents.extraction import gold_web as W
from research.core import evalkit, store
from research.source_plans import engine
from research.stages import capture

OUT = "_gold/source_plan"
SITES = ("ukc", "thecrag", "prose")
MAX_ITEMS_PER_SITE = 3
MIN_SAMPLES, MAX_SAMPLES = 3, 5


def _h(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()


def split_of(domain: str) -> str:
    return "dev" if int(_h(domain), 16) % 2 == 0 else "test"


def source_label(domain: str) -> str:
    return {"ukclimbing.com": "ukc", "thecrag.com": "thecrag"}.get(domain, f"prose-{domain}")


def excluded_keys() -> set[str]:
    """Cache keys of every extraction item that is NOT dev (test items, held-out sources)."""
    out = set()
    for site in ("ukc", "thecrag", "multi-pitch"):
        k = f"{W.OUT}/{site}-split.json"
        if not store.exists(k):
            continue
        dev = set(store.read_json(k).get("dev", []))
        for it in W.read_items(site):
            if it["id"] not in dev or site == "multi-pitch":
                out.add(W.url_key(it["input"]["url"]))
    return out


def cached_pages(skip: set[str]) -> list[dict]:
    """Every saved HTML page of the three caches: [{"url", "cache", "site"}]."""
    out = []
    for site in SITES:
        prefix = f"{W.OUT}/{site}-cache/"
        for k in store.list_keys(prefix):
            if not k.endswith(".json"):
                continue
            stem = k[len(prefix):-5]
            meta = store.read_json(k)
            raw_k = f"{prefix}{stem}.html"
            if stem in skip or not meta.get("ok") or not store.exists(raw_k):
                continue
            if "html" not in (meta.get("content_type") or "text/html"):
                continue
            out.append({"url": meta["url"], "cache": raw_k, "site": site})
    return out


def build() -> dict:
    from research.loops import cleanmodes
    skip = excluded_keys()
    known = {}
    for p in cleanmodes.pages():
        site = "prose" if p["group"] == "prose" else p["source"]
        k = f"{W.OUT}/{site}-cache/{W.url_key(p['url'])}.html"
        if W.url_key(p["url"]) in skip or not p["probes"] or not store.exists(k):
            continue
        known[k] = {"id": p["id"], "url": p["url"], "cache": k, "group": p["group"],
                    "probes": [list(x) for x in p["probes"]]}
    by_domain: dict[str, dict] = {}
    for pg in cached_pages(skip):
        d = engine.domain_of(pg["url"])
        site = by_domain.setdefault(d, {"known": [], "other": []})
        if pg["cache"] in known:
            site["known"].append(known[pg["cache"]])
        else:
            site["other"].append(pg)
    items, skipped = [], []
    for d in sorted(by_domain):
        k_pages = sorted(by_domain[d]["known"], key=lambda x: x["id"])
        if not k_pages:
            skipped.append({"domain": d, "why": "no page with known answers"})
            continue
        n = min(MAX_ITEMS_PER_SITE, len(k_pages))
        for i in range(n):
            held = k_pages[i::n]
            held_keys = {h["cache"] for h in held}
            pool = [{"url": p["url"], "cache": p["cache"]} for p in by_domain[d]["other"]]
            pool += [{"url": p["url"], "cache": p["cache"]} for p in k_pages if p["cache"] not in held_keys]
            for p in pool:
                p["needs_browser"] = capture.browser_check(store.read_bytes(p["cache"]))
            pool.sort(key=lambda p: _h(f"{i}:{p['cache']}"))
            roots = [p for p in pool if urlsplit(p["url"]).path.strip("/") == ""]
            tagged = [p for p in pool if p["needs_browser"]["needs_browser"]]
            if i == 0 and len(tagged) >= MIN_SAMPLES:
                chosen = tagged[:MAX_SAMPLES - 1]
            else:
                rest = [p for p in pool if p not in roots[:1] and not p["needs_browser"]["needs_browser"]]
                rest += [p for p in pool if p not in roots[:1] and p not in rest]
                chosen = roots[:1] + rest[:MAX_SAMPLES - len(roots[:1])]
            if len(chosen) < MIN_SAMPLES:
                skipped.append({"domain": d, "item": i + 1, "why": f"only {len(chosen)} other saved pages for samples"})
                continue
            outs = [capture.outline(store.read_bytes(p["cache"]), p["url"], d) for p in chosen]
            flags = [p["needs_browser"]["needs_browser"] for p in chosen]
            nb = engine.site_needs_browser(flags)
            reg = evalkit.registrable_domain(chosen[0]["url"])
            items.append({
                "id": f"source_plan-{d}-{i + 1}", "source": source_label(d), "kind": evalkit.domain_kind(reg),
                "domain": reg,
                "input": {"domain": d, "landing": outs[0], "samples": outs[1:]},
                "expected": {"held": held,
                             "samples": [{"url": p["url"], "cache": p["cache"],
                                          "needs_browser": p["needs_browser"]["needs_browser"]} for p in chosen],
                             "needs_browser": nb,
                             "needs_browser_reason": next((p["needs_browser"]["reason"] for p in chosen
                                                           if p["needs_browser"]["needs_browser"]), None) if nb else None},
                "tags": ["needs_browser"] if nb else []})
    split = {"dev": [], "test": []}
    for it in items:
        split[split_of(it["domain"] or it["input"]["domain"])].append(it["id"])
    return {"items": items, "split": split, "skipped": skipped}


def write(got: dict) -> None:
    store.write_bytes(f"{OUT}/items.jsonl",
                      "".join(json.dumps(it, ensure_ascii=False) + "\n" for it in got["items"]).encode())
    store.write_json(f"{OUT}/split.json", got["split"])
    store.write_json(f"{OUT}/skipped.json", {"skipped": got["skipped"]})


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m research.agents.source_plan.gold")
    ap.add_argument("--dry-run", action="store_true", help="count only, write nothing")
    a = ap.parse_args(argv)
    got = build()
    if not a.dry_run:
        write(got)
    by = {}
    for it in got["items"]:
        side = "dev" if it["id"] in got["split"]["dev"] else "test"
        by.setdefault((side, it["domain"], it["source"], it["kind"]), []).append(it["id"])
    for (side, d, src, kind), xs in sorted(by.items()):
        print(f"{side:<5} {d:<20} {src:<24} {kind:<10} {len(xs)} items")
    print(f"{len(got['items'])} items ({len(got['split']['dev'])} dev, {len(got['split']['test'])} test); "
          f"skipped {len(got['skipped'])}")
    return got


if __name__ == "__main__":
    main()

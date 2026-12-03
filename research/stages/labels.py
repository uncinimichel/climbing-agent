"""Ask for labels when a site becomes important (rule 2 of the "source not measured" pair).

Actions: labels.request (humans and agents: it only ASKS, it blocks nothing),
leads.set_kind (human only: a person says what kind of source a lead is).

When one registrable domain supplies more than sources.LABEL_THRESHOLD current native
records written by the extraction agent in a research, and that domain is not "measured"
in the latest extraction TEST report, a request is stored in
research/<id>/label-requests.json, one per domain, never twice. inbox.list shows each
open request as its own item: "Label 15 pages from <domain> so it gets its own score".
A request stops showing once the domain is measured. normalise.run calls check() too.

Sampler (no agent, no fetching; reads captures already on disk):

    python -m research.stages.labels sample <domain> [--research RID] [--n 15] [--seed 0]

picks N captured pages of that domain (stable: sorted capture ids, seeded by seed and
domain) and writes DRAFT label items to the git-ignored data root,
_gold/extraction/requests/<domain>/drafts.jsonl, one JSON object per line:
    {"id", "source", "domain", "kind", "url", "capture", "text",
     "expected": {"routes": [{"name": null, "grade": null, "length_m": null,
                              "pitches": null, "pitch_grades": null}]},
     "status": "draft"}
Items already in the file are never changed (a person may have filled them in).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter

from research import sources
from research.core import ids, lineage, store
from research.core.actions import action, require_human
from research.core.schemas import validate

EMPTY_ROUTE = {"name": None, "grade": None, "length_m": None, "pitches": None, "pitch_grades": None}


def requests_key(rid: str) -> str:
    return f"{ids.research_prefix(rid)}/label-requests.json"


def load_requests(rid: str) -> dict:
    k = requests_key(rid)
    return store.read_json(k) if store.exists(k) else {"research_id": rid, "requests": []}


def title(domain: str, n: int = sources.LABEL_PAGES) -> str:
    return f"Label {n} pages from {domain} so it gets its own score"


def domain_counts(rid: str) -> Counter:
    """Current native records written by the extraction agent, by registrable domain."""
    from research.stages import extract
    c = Counter()
    for k, rec in extract.current_records(rid).items():
        d = sources.registrable_domain(rec.get("source_url"))
        if d and sources.is_agent_record(k):
            c[d] += 1
    return c


def check(rid: str, actor: dict, *, threshold: int | None = None, table: dict | None = None,
          counts: Counter | None = None) -> dict:
    """Create one request per domain over the threshold and not measured; idempotent."""
    threshold = sources.LABEL_THRESHOLD if threshold is None else threshold
    table = sources.measured_table() if table is None else table
    counts = domain_counts(rid) if counts is None else counts
    doc = load_requests(rid)
    have = {r["domain"] for r in doc["requests"]}
    marker = sources.Marker(rid, table=table)
    created = []
    for d, n in sorted(counts.items()):
        if n <= threshold or d in have:
            continue
        kind, _ = marker.kind(d, None)
        st = sources.state_of(d, kind, table)
        if st["state"] == sources.MEASURED:
            continue
        doc["requests"].append({"domain": d, "kind": kind, "records": n, "threshold": threshold,
                                "state_when_asked": st["state"], "title": title(d), "pages": sources.LABEL_PAGES,
                                "command": f"python -m research.stages.labels sample {d} --research {rid}",
                                "created_at": lineage.now(), "created_by": actor})
        created.append(d)
    if created:
        store.write_json(requests_key(rid), doc)
    return {"research_id": rid, "threshold": threshold, "created": created, "already_asked": sorted(have),
            "counts": dict(counts.most_common())}


def open_requests(rid: str, table: dict | None = None) -> list[dict]:
    """Stored requests whose domain is still not measured (for the inbox)."""
    reqs = load_requests(rid)["requests"]
    if not reqs:
        return []
    table = sources.measured_table() if table is None else table
    return [r for r in reqs if sources.state_of(r["domain"], r.get("kind"), table)["state"] != sources.MEASURED]


@action("labels.request", stage="extract",
        summary="Ask for 15 labelled pages from every site that supplies more than the threshold of extracted records and has no score of its own (creates inbox items; blocks nothing)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def request(actor, research_id):
    return check(research_id, actor)


@action("leads.set_kind", stage="survey",
        summary="Say what kind of source a lead is (database, blog, guidebook, forum, scan); used by the 'source not measured' mark",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "lead_id"],
                "properties": {"research_id": {"type": "string"}, "lead_id": {"type": "string"},
                               "kind": {"enum": list(sources.KINDS) + [None]}}})
def set_kind(actor, research_id, lead_id, kind=None):
    require_human(actor, "saying what kind of source a lead is")
    k = f"{ids.research_prefix(research_id)}/leads.json"
    doc = store.read_json(k)
    lead = next((x for x in doc["leads"] if x["id"] == lead_id), None)
    if lead is None:
        raise LookupError(f"no lead {lead_id!r}")
    lead["source_kind"] = kind
    validate("leads", doc)
    store.write_json(k, doc)
    return {"research_id": research_id, "lead_id": lead_id, "source_kind": kind}


# -- the sampler --------------------------------------------------------------------------

def pages_of(domain: str, research_id: str | None = None) -> list[tuple[str, dict]]:
    """(research id, capture manifest entry) of every captured text page of that domain,
    one per capture id, sorted by capture id."""
    from research.stages import extract
    rids = [research_id] if research_id else _all_researches()
    seen = {}
    for rid in rids:
        for cid, e in extract.manifest(rid).items():
            if cid in seen or sources.registrable_domain(e.get("url")) != domain:
                continue
            if extract._text_key(e):
                seen[cid] = (rid, e)
    return [seen[c] for c in sorted(seen)]


def _all_researches() -> list[str]:
    return sorted({k[len("research/"):-len("/brief.json")] for k in store.list_keys("research")
                   if k.endswith("/brief.json")})


def sample(domain: str, *, research_id: str | None = None, n: int = sources.LABEL_PAGES, seed: int = 0) -> list[tuple[str, dict]]:
    pages = pages_of(domain, research_id)
    if len(pages) <= n:
        return pages
    picked = random.Random(f"{seed}:{domain}").sample(range(len(pages)), n)
    return [pages[i] for i in sorted(picked)]


def write_drafts(domain: str, *, research_id: str | None = None, n: int = sources.LABEL_PAGES, seed: int = 0) -> dict:
    from research.stages import extract
    key = f"_gold/extraction/requests/{domain}/drafts.jsonl"
    have = {x["id"] for x in store.read_jsonl(key)} if store.exists(key) else set()
    markers: dict[str, sources.Marker] = {}
    added = []
    picked = sample(domain, research_id=research_id, n=n, seed=seed)
    for rid, e in picked:
        item_id = f"req-{domain}-{e['capture_id']}"
        if item_id in have:
            continue
        m = markers.setdefault(rid, sources.Marker(rid, table={"domains": {}, "kinds": {}}))
        kind, _ = m.kind(domain, e.get("lead_id"))
        store.append_jsonl(key, {"id": item_id, "source": domain, "domain": domain, "kind": kind, "url": e["url"],
                                 "capture": e.get("raw_key"),
                                 "text": store.read_bytes(extract._text_key(e)).decode("utf-8", "replace"),
                                 "expected": {"routes": [dict(EMPTY_ROUTE)]}, "status": "draft"})
        added.append(item_id)
    return {"domain": domain, "key": key, "pages_found": len(pages_of(domain, research_id)),
            "sampled": len(picked), "added": added, "kept": sorted(have)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m research.stages.labels")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="write draft label items for N captured pages of a domain")
    s.add_argument("domain")
    s.add_argument("--research", default=None)
    s.add_argument("--n", type=int, default=sources.LABEL_PAGES)
    s.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    out = write_drafts(sources.registrable_domain(a.domain) or a.domain, research_id=a.research, n=a.n, seed=a.seed)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

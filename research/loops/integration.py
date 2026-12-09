"""The integration check (spec "Self-improvement loops": a separate integration agent runs
the whole chain and checks that stages still fit together and lineage survives).

    python -m research.loops.integration [research_id ...] [--no-e2e]

1. Runs the fixture-driven end-to-end test (research/tests/test_integration.py: the whole
   chain through dispatch with fake web and fake agents, no network, no model).
2. Checks lineage over each real research given (default: every research on disk):
   - every draft field candidate's evidence walks back to a capture that exists
     (the native record exists, its lineage reaches a capture, and every evidence
     capture key it cites exists);
   - every artefact validates against its schema (brief, leads, roster, capture
     manifests, current native records, match groups, drafts, curated records);
   - no descent fact without a quote (or picture) or a human actor: native descent
     fields need evidence, draft descent fields are never pre-chosen, decisions on
     descent fields were made by a human.
Writes research-data/_loops/integration/<date>[-n]/report.md and report.json. It changes
nothing else and calls no model.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

from research.core import ids, lineage, store
from research.core.schemas import SchemaError, validate
from research.stages import extract, match, normalise

REPO = store.REPO_ROOT
SHOW = 10


def run_e2e() -> dict:
    proc = subprocess.run([sys.executable, "-m", "pytest", "research/tests/test_integration.py", "-q",
                           "-p", "no:cacheprovider"], cwd=REPO, capture_output=True, text=True, timeout=900)
    tail = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr.strip()[-300:]
    return {"passed": proc.returncode == 0, "summary": tail}


class Problems:
    def __init__(self):
        self.by_kind: dict[str, list[str]] = {}
        self.checked: dict[str, int] = {}

    def add(self, kind: str, msg: str) -> None:
        self.by_kind.setdefault(kind, []).append(msg)

    def count(self, what: str, n: int = 1) -> None:
        self.checked[what] = self.checked.get(what, 0) + n


def _evidence(o):
    if isinstance(o, dict):
        for e in o.get("evidence") or []:
            if isinstance(e, dict):
                yield e
        for k, v in o.items():
            if k not in ("evidence", "lineage"):
                yield from _evidence(v)
    elif isinstance(o, list):
        for v in o:
            yield from _evidence(v)


def _check_schemas(rid: str, p: Problems) -> None:
    pre = ids.research_prefix(rid)

    def check(kind, key, doc=None):
        p.count(f"schema:{kind}")
        try:
            validate(kind, store.read_json(key) if doc is None else doc)
        except SchemaError as e:
            p.add("schema", f"{kind} {key}: {str(e)[:160]}")
    for name, kind in (("brief.json", "brief"), ("leads.json", "leads"), ("roster.json", "roster")):
        if store.exists(f"{pre}/{name}"):
            check(kind, f"{pre}/{name}")
    for k in store.list_keys(f"{pre}/capture"):
        if k.endswith(".capture.json"):
            check("capture", k)
    for k, doc in extract.current_records(rid, valid_only=False).items():
        check("native-record", k, doc)
    for k in match._current(rid) + match._crag_current(rid):
        if store.exists(k):
            check("match-group", k)
        else:
            p.add("schema", f"match group listed but missing: {k}")
    for k in normalise.draft_keys(rid):
        check("draft", k)
    for k in store.list_keys("record"):
        if k.endswith(".json") and not k.endswith(lineage.SIDECAR):
            doc = store.read_json(k)
            if isinstance(doc, dict) and (doc.get("lineage") or {}).get("research_id") == rid:
                check("curated-record", k, doc)


def _walks_to_capture(key: str, cache: dict) -> bool:
    if key not in cache:
        caps = lineage.captures(key)
        cache[key] = bool(caps) and all(store.exists(c) for c in caps)
    return cache[key]


def _check_drafts(rid: str, p: Problems) -> None:
    cache: dict[str, bool] = {}
    for dk in normalise.draft_keys(rid):
        d = store.read_json(dk)
        fields = [(f, df) for f, df in d["fields"].items()]
        fields += [(f"p{pt['number']}:{f}", df) for pt in d["pitches"] for f, df in pt["fields"].items()]
        for f, df in fields:
            for c in df["candidates"]:
                p.count("draft candidates")
                rk = c["record"]
                if not store.exists(rk):
                    p.add("lineage", f"{dk} {f}: native record missing {rk}")
                    continue
                if not _walks_to_capture(rk, cache) and not _walks_to_capture(dk, cache):
                    p.add("lineage", f"{dk} {f}: {rk} does not walk back to an existing capture")
                for e in _evidence(c.get("original")):
                    cap = e.get("capture") or e.get("picture")
                    if cap and not store.exists(cap):
                        p.add("lineage", f"{dk} {f}: evidence cites a missing capture {cap}")
            if normalise.is_descent(f.split(":")[-1]) and df.get("best") is not None:
                p.add("descent", f"{dk} {f}: a descent field has a pre-chosen value")
        dec_k = dk[:-5] + ".decisions.json"
        if store.exists(dec_k):
            for t, entry in (store.read_json(dec_k).get("fields") or {}).items():
                if normalise.is_descent(t.split(":")[-1]) and (entry.get("actor") or {}).get("kind") != "human":
                    p.add("descent", f"{dec_k} {t}: descent decision not made by a human")


def _check_descent_records(rid: str, p: Problems) -> None:
    for k, rec in extract.current_records(rid, valid_only=False).items():
        d = rec.get("descent") or {}

        def need(field, what):
            if not field:
                return
            p.count("descent facts")
            ev = [e for e in field.get("evidence") or [] if e.get("quote") or e.get("picture")]
            actor = (field.get("actor") or {}).get("kind")
            if not ev and actor != "human":
                p.add("descent", f"{k} {what}: no quote, picture or human actor")
        for name in ("method", "text", "abseil_count", "rope_length"):
            need(d.get(name), f"descent.{name}")
        for s in d.get("steps") or []:
            need(s.get("text"), f"descent.step.{s.get('number')}")
        for i, m in enumerate(d.get("methods") or [], 1):       # a way down's own numbers
            for name in ("abseil_count", "rope_length", "time"):
                need(m.get(name), f"descent.methods.{i}.{name}")
            for a in m.get("abseils") or []:
                need(a.get("length"), f"descent.methods.{i}.abseil.{a.get('number')}.length")
        for a in d.get("abseils") or []:
            need(a.get("length"), f"descent.abseil.{a.get('number')}.length")
            need(a.get("anchor"), f"descent.abseil.{a.get('number')}.anchor")
        for f in d.get("map_features") or []:
            p.count("descent facts")
            if not f.get("evidence"):
                p.add("descent", f"{k} descent map feature {f.get('kind')}: no evidence")


def check_research(rid: str) -> dict:
    p = Problems()
    _check_schemas(rid, p)
    _check_drafts(rid, p)
    _check_descent_records(rid, p)
    return {"research_id": rid, "checked": p.checked,
            "problems": {k: {"count": len(v), "first": v[:SHOW]} for k, v in p.by_kind.items()},
            "ok": not p.by_kind}


def researches() -> list[str]:
    return sorted({k[len("research/"):].rsplit("/", 1)[0] for k in store.list_keys("research")
                   if k.endswith("/brief.json") and k.count("/") == 4})


def report_md(r: dict) -> str:
    lines = ["# Integration check", "", f"- at: {r['at']}"]
    if r.get("e2e"):
        lines.append(f"- end-to-end fixture test: {'PASS' if r['e2e']['passed'] else 'FAIL'} ({r['e2e']['summary']})")
    for x in r["researches"]:
        lines += ["", f"## {x['research_id']}: {'ok' if x['ok'] else 'PROBLEMS'}", "",
                  "Checked: " + ", ".join(f"{k} {v}" for k, v in sorted(x["checked"].items()))]
        for kind, v in x["problems"].items():
            lines += ["", f"### {kind}: {v['count']}"] + [f"- {m}" for m in v["first"]]
    return "\n".join(lines) + "\n"


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="python -m research.loops.integration")
    ap.add_argument("research_ids", nargs="*")
    ap.add_argument("--no-e2e", action="store_true")
    a = ap.parse_args(argv)
    r = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "e2e": None if a.no_e2e else run_e2e(),
         "researches": [check_research(rid) for rid in (a.research_ids or researches())]}
    day = time.strftime("%Y-%m-%d")
    folder, n = f"_loops/integration/{day}", 1
    while store.list_keys(folder):
        n += 1
        folder = f"_loops/integration/{day}-{n}"
    store.write_json(f"{folder}/report.json", r)
    store.write_bytes(f"{folder}/report.md", report_md(r).encode())
    print(report_md(r))
    print(f"report: {store.root() / folder}/report.md")
    return {"folder": folder, **r}


if __name__ == "__main__":
    main()

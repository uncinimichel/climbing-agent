"""Eval harness: a hard gate on every agent.

Gold set (paths from agent.json "gold"; relative paths resolve against the
agent folder, "~" is expanded, so private gold can live in another repo):

    items  jsonl, one {"id": str, "input": ..., "expected": ...} per line
    split  json  {"dev": [ids], "test": [ids]}

Rule: only this harness reads the test split. `load_gold()` serves dev only;
tuning loops call it. `run_eval(..., split="test")` is the gate.

A scorer is scorer(expected, output) -> {metric: float in [0, 1], ...}. It may
add "hard_fail": True (e.g. one invented descent fact): the run then fails
whatever its scores. Item metrics are averaged and compared with
agent.json "pass_marks" ({metric: minimum}); every mark must be met.

Sources and kinds (one site must not decide a gate). Every gold item may carry three
top-level labels (`labels()`): "source", a site slug ("camptocamp", "costa-blanca",
"synthetic"...); "kind", one of KINDS (database, blog, guidebook, forum, scan,
synthetic); "domain", the registrable domain of its page or null. Missing = "unknown".
`judge()` decides a run:
  - zero-tolerance marks (pass mark >= 1.0) and hard fails apply to every item;
  - any other mark must be met on every source AND every kind with at least
    `min_source_items` items reporting it (agent.json, default 15); smaller groups are
    listed as "too few items to judge" and do not gate; a mark no source can judge is
    not met;
  - when one source is more than `max_source_share` of the split (default 1/3) the
    run is "dominated_by" it and passes only if at least two sources pass on their own;
  - a kind is "covered" when its items come from at least `min_kind_sources` sources
    (default 2; "unknown" never is); a one-site kind is "one site only: not covered"
    and the run passes only if at least one covered kind passes (0 switches this off).
The overall average is reported but no longer decides.
A zero-tolerance mark that no item reports is NOT met (it was never measured), except
the marks an agent.json lists in "met_when_unreported": marks that judge only what the
agent returned ("coordinates_backed": every coordinate returned is printed on the page),
which are met when the agent returned nothing of that kind (Michel, 2026-12-06).
agent.json "holdout_sources": items from those sources are always test, never dev
(except the few ids in "holdout_seen": pages already read by hand, which are tuning items).
`measured(agent)` answers, from the latest test report, which domains and kinds were
measured and passed (for the review screen).

The report goes to the store at _evals/<agent>/<date>-<model>-<split>.md
(numbered, never overwritten), with the per-item results (id, expected, output,
metrics, error) beside it as <same stem>.items.jsonl. Tuning reads dev files only.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Callable

from research.core import agents, models, store, trace

NO_GOLD = "no gold yet"
WORKERS = 1   # gold items scored at the same time in one eval run (each is an independent agent call)
UNKNOWN = "unknown"
MIN_SOURCE_ITEMS = 15
MAX_SOURCE_SHARE = 1 / 3
MIN_KIND_SOURCES = 2
TOO_FEW = "too few items to judge"
ONE_SITE = "one site only: not covered"
KINDS = ("database", "blog", "guidebook", "forum", "scan", "synthetic")
# {"domains": {domain: kind}}, git-ignored, written by a person; research/sources.py reads it too
DOMAIN_KINDS = "_sources/domain-kinds.json"
# second-level public suffixes (same list as research/sources.py, so gold domains and
# pipeline domains are keyed alike)
_SECOND_LEVEL = {"co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "ltd.uk", "plc.uk", "co.nz", "org.nz",
                 "com.au", "net.au", "org.au", "co.za", "com.br", "com.ar", "com.mx", "co.jp", "or.jp",
                 "com.cn", "com.tw", "co.kr", "co.in", "co.at", "or.at", "com.es", "org.es", "com.pl",
                 "co.il", "com.tr", "com.sg", "com.hk", "gv.at", "co.it"}


def source_of(item: dict) -> str:
    s = item.get("source")
    return s if isinstance(s, str) and s else UNKNOWN


def kind_of(item: dict) -> str:
    k = item.get("kind")
    return k if k in KINDS else UNKNOWN


def labels(item: dict) -> dict:
    """{"source", "kind", "domain"} of a gold item (contract: missing = "unknown" / None)."""
    d = item.get("domain")
    return {"source": source_of(item), "kind": kind_of(item), "domain": d if isinstance(d, str) and d else None}


def registrable_domain(url: str | None) -> str | None:
    """"https://www.camptocamp.org/routes/1" -> "camptocamp.org"; "x.blogspot.com" ->
    "blogspot.com"; None for anything without a host (local paths, synthetic items)."""
    from urllib.parse import urlsplit
    host = (urlsplit(url).hostname or "") if isinstance(url, str) and "://" in url else ""
    parts = host.lower().strip(".").split(".")
    if len(parts) < 2:
        return None
    return ".".join(parts[-(3 if ".".join(parts[-2:]) in _SECOND_LEVEL else 2):])


def domain_kind(domain: str | None) -> str:
    """Kind of a domain from the git-ignored table DOMAIN_KINDS; "unknown" when the table
    or the entry is missing."""
    if not domain or not store.exists(DOMAIN_KINDS):
        return UNKNOWN
    doc = store.read_json(DOMAIN_KINDS)
    k = (doc.get("domains", doc) if isinstance(doc, dict) else {}).get(domain)
    return k if k in KINDS else UNKNOWN


def _gold_paths(agent: str, agents_dir: Path | None) -> tuple[Path | None, Path | None]:
    a = agents.load(agent, agents_dir)
    gold = a["config"].get("gold") or {}

    def resolve(p):
        if not p:
            return None
        p = Path(p).expanduser()
        return p if p.is_absolute() else a["dir"] / p
    return resolve(gold.get("items")), resolve(gold.get("split"))


def _load(agent: str, split: str, agents_dir: Path | None, amend: bool = True) -> list[dict] | None:
    """Items of one split. Items of a held-out source (agent.json "holdout_sources") are
    always test, whatever the split file says: never dev, always test. The one exception
    is agent.json "holdout_seen": ids of held-out items a person or a tuner has already
    read (a builder's debugging pages). A page that was read is no longer unseen, so it
    is a tuning item and is never scored in the test.

    A person's verdicts on disputed answers (research/evaldisputes.py) are applied to the
    gold of the app's own agents unless amend=False."""
    items_p, split_p = _gold_paths(agent, agents_dir)
    if not items_p or not split_p or not items_p.exists() or not split_p.exists():
        return None
    cfg = agents.load(agent, agents_dir)["config"]
    held = set(cfg.get("holdout_sources") or [])
    seen = set(cfg.get("holdout_seen") or [])
    wanted = set(json.loads(split_p.read_text()).get(split, []))
    items = [json.loads(line) for line in items_p.read_text().splitlines() if line.strip()]
    if split == "test":
        items = [it for it in items if (it["id"] in wanted or source_of(it) in held) and it["id"] not in seen]
    else:
        items = [it for it in items if it["id"] in seen or (it["id"] in wanted and source_of(it) not in held)]
    if amend and agents_dir is None:
        from research import evaldisputes
        items = evaldisputes.amended(agent, items)
    return items


def load_gold(agent: str, split: str = "dev", *, agents_dir: Path | None = None) -> list[dict] | None:
    """Gold items for tuning. Only the dev split; None when there is no gold yet."""
    if split != "dev":
        raise PermissionError("only the eval harness reads the test split; use run_eval()")
    return _load(agent, split, agents_dir)


def run_eval(agent: str, scorer: Callable[[object, object], dict], *, split: str = "test",
             fn: Callable[[object], object] | None = None, model: str | None = None,
             agents_dir: Path | None = None, call=None) -> dict:
    """Score `fn` (default: run_agent(agent, ...)) on a gold split and gate it.

    Returns {"agent", "split", "model", "status": "pass"|"fail"|"no gold yet"|"no pass marks",
             "passed": bool, "metrics", "hard_fails", "errors", "n", "report"}.
    """
    cfg = agents.load(agent, agents_dir)["config"]
    model = model or cfg.get("model", "unknown")
    marks = cfg.get("pass_marks") or {}
    result = {"agent": agent, "split": split, "model": models.label(model), "pass_marks": marks,
              "metrics": {}, "hard_fails": [], "errors": [], "n": 0, "passed": False}
    items = _load(agent, split, agents_dir)
    if not items:
        result["status"] = NO_GOLD
        result["report"] = _report(result)
        return result
    if fn is None:
        def fn(inp):
            return agents.run_agent(agent, inp, model=model, agents_dir=agents_dir, call=call)

    def one(it):
        output, error = None, None
        try:
            output = fn(it["input"])
            scores = scorer(it["expected"], output)
        except agents.UsageLimitError:
            raise
        except Exception as e:  # a crash scores zero on every mark
            error = f"{type(e).__name__}: {e}"
            scores = {m: 0.0 for m in marks}
        hard = bool(scores.pop("hard_fail", False))
        return {"id": it["id"], **labels(it), "expected": it["expected"], "output": output,
                "metrics": dict(scores), "hard_fail": hard, "error": error}

    rows = []
    try:
        with trace.sealed(split == "test"), trace.about(action=f"test of {agent}, {'held-back' if split == 'test' else 'tuning'} half"):
            if WORKERS > 1:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=WORKERS) as pool:   # results come back in the items' order
                    for row in pool.map(trace.in_context(one), items):
                        rows.append(row)
            else:
                for it in items:
                    rows.append(one(it))
    except agents.UsageLimitError as e:
        # the usage limit is not a wrong answer: stop, write no report, leave the gate as it was
        raise agents.UsageLimitError(
            f"{agent} eval stopped at item {len(rows) + 1} of {len(items)}; no report written. {e}") from e
    result["errors"] += [f"{r['id']}: {r['error']}" for r in rows if r["error"]]
    result.update(_judge_cfg(rows, cfg))
    result["versions"] = {"reader": reader_version(agent, model, agents_dir), "judge": judge_version(agent, agents_dir)}
    result["report"] = _report(result)
    result["items_file"] = _items(result["report"], rows)
    return result


def _mean(rows: list[dict]) -> tuple[dict, dict]:
    """Each metric averaged over the rows that report it (a recall over topo pictures is
    not reported for non-topo items; a crash reports 0 on every mark), and those counts."""
    sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    for r in rows:
        for m, v in r["metrics"].items():
            sums[m] = sums.get(m, 0.0) + float(v)
            counts[m] = counts.get(m, 0) + 1
    return {m: round(v / counts[m], 4) for m, v in sums.items()}, counts


def _groups(rows: list[dict], field: str, marks: dict, min_items: int) -> dict:
    """Rows grouped by one label: {value: {"n", "share", "metrics", "judged", "failed",
    "verdict", "sources"}}. A group judges a mark when at least min_items of its rows
    report it; zero-tolerance marks and hard fails count on any group."""
    n = len(rows)
    zero = {m for m, v in marks.items() if v >= 1.0}
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r.get(field) or UNKNOWN, []).append(r)
    out = {}
    for g, rs in sorted(groups.items()):
        sm, counts = _mean(rs)
        judged = sorted(m for m in marks if counts.get(m, 0) >= min_items)
        failed = [m for m in judged if sm.get(m, 0.0) < marks[m]]
        failed += [m for m in sorted(zero) if m in sm and sm[m] < 1.0 and m not in failed]
        if any(r.get("hard_fail") for r in rs):
            failed.append("hard_fail")
        verdict = ("fail" if failed else "pass") if len(rs) >= min_items and judged else TOO_FEW
        out[g] = {"n": len(rs), "share": round(len(rs) / n, 4) if n else 0.0, "metrics": sm,
                  "judged": judged, "failed": failed, "verdict": verdict,
                  "sources": sorted({r.get("source") or UNKNOWN for r in rs})}
    return out


# --- versions: what an eval report was made with -------------------------------------------
# A gate opened by a report says "this agent, as it is now, passed". That only holds while
# what produced the answers (prompt, schemas, model: the READER version) and what judged
# them (scorer, gold, verdicts, pass marks and judging rules: the JUDGE version) are the
# same as when the report was written. Both are short hashes written into every report;
# research.core.gate closes a gate whose latest report carries another one.
_HASHED: dict = {}
_SHARED_SCORERS = ("routes_gold/scorer.py", "_base.py")
_VERSION_LINE = re.compile(r"^- (reader|judge) version: ([0-9a-f]{12})$", re.M)


def _file_hash(p: Path) -> str:
    try:
        st = p.stat()
    except OSError:
        return "-"
    sig = (str(p), st.st_mtime_ns, st.st_size)
    if sig not in _HASHED:
        if len(_HASHED) > 500:
            _HASHED.clear()
        _HASHED[sig] = hashlib.sha256(p.read_bytes()).hexdigest()
    return _HASHED[sig]


def _digest(parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:12]


def reader_version(agent: str, model: str | None = None, agents_dir: Path | None = None) -> str:
    """What produces the agent's answers: its prompt, its schemas, its model, and how
    prompts are put together."""
    a = agents.load(agent, agents_dir)
    d = a["dir"]
    names = ("prompt.md", "input.schema.json", "output.schema.json")
    parts = {"render": agents.RENDER_VERSION, "model": models.label(model or a["config"].get("model")),
             "files": {f: _file_hash(d / f) for f in names}}
    if models.backend() == "bedrock":
        parts["bedrock"] = models.in_force()
    others = [n for n in agents.companions(agent, agents_dir, model) if n != agent]
    if others:      # asked in one call with others: their rules stand in the same prompt, so they count too
        parts["together"] = {"version": agents.TOGETHER_VERSION,
                             "files": {n: {f: _file_hash(d.parent / n / f) for f in names} for n in others}}
    return _digest(parts)


def judge_version(agent: str, agents_dir: Path | None = None) -> str:
    """What judges the answers: the agent's scorer (and the scorers it builds on), its
    gold and split files, a person's verdicts on disputed answers, its pass marks and the
    judging rules."""
    a = agents.load(agent, agents_dir)
    d, cfg = a["dir"], a["config"]
    items, split = _gold_paths(agent, agents_dir)
    files = {"scorer.py": _file_hash(d / "scorer.py"), **{f: _file_hash(d.parent / f) for f in _SHARED_SCORERS},
             "items": _file_hash(items) if items else "-", "split": _file_hash(split) if split else "-",
             "verdicts": _file_hash(store.root() / "_gold" / "disputes.json")}
    rules = {k: cfg.get(k) for k in ("pass_marks", "min_source_items", "max_source_share", "min_kind_sources",
                                     "met_when_unreported", "holdout_sources", "holdout_seen")}
    rules.update(shared=[MIN_SOURCE_ITEMS, MAX_SOURCE_SHARE, MIN_KIND_SOURCES])
    return _digest({"files": files, "rules": rules})


def report_versions(report_key: str) -> dict:
    """{"reader": hash or None, "judge": hash or None} as written in a report (None: the
    report is older than version recording)."""
    out = {"reader": None, "judge": None}
    if store.exists(report_key):
        out.update(dict(_VERSION_LINE.findall(store.read_bytes(report_key).decode("utf-8", "replace"))))
    return out


def _judge_cfg(rows: list[dict], cfg: dict) -> dict:
    return judge(rows, cfg.get("pass_marks") or {}, min_items=cfg.get("min_source_items", MIN_SOURCE_ITEMS),
                 max_share=cfg.get("max_source_share", MAX_SOURCE_SHARE),
                 min_kind_sources=cfg.get("min_kind_sources", MIN_KIND_SOURCES),
                 holdout=cfg.get("holdout_sources") or (),
                 met_when_unreported=cfg.get("met_when_unreported") or ())


def judge(rows: list[dict], marks: dict, *, min_items: int = MIN_SOURCE_ITEMS,
          max_share: float = MAX_SOURCE_SHARE, min_kind_sources: int = MIN_KIND_SOURCES,
          holdout=(), met_when_unreported=()) -> dict:
    """Decide a run from per-item rows {"id", "source", "kind", "metrics", "hard_fail"}
    (rules in the module docstring). Returns {"n", "metrics", "hard_fails", "by_source",
    "by_kind", "dominated_by", "reasons", "passed", "status", "min_source_items",
    "max_source_share", "min_kind_sources"}."""
    n = len(rows)
    metrics, _ = _mean(rows)
    zero = {m for m, v in marks.items() if v >= 1.0}
    by_source = _groups(rows, "source", marks, min_items)
    by_kind = _groups(rows, "kind", marks, min_items)
    for k, b in by_kind.items():
        b["covered"] = k != UNKNOWN and min_kind_sources > 0 and len(b["sources"]) >= min_kind_sources
        b["held_out"] = [s for s in b["sources"] if s in set(holdout)]
        if not b["covered"] and k != UNKNOWN and len(b["sources"]) == 1:
            b["note"] = ONE_SITE
    top = max(by_source, key=lambda s: by_source[s]["n"]) if by_source else None
    dominated = top if top and by_source[top]["n"] > max_share * n else None
    reasons = []
    hard = [r["id"] for r in rows if r.get("hard_fail")]
    if hard:
        reasons.append(f"{len(hard)} hard fail(s)")
    for m in sorted(zero):
        if m not in metrics and m in met_when_unreported:
            continue       # a mark on what the agent RETURNS (a coordinate): it returned none, so it invented none
        if metrics.get(m, 0.0) < 1.0:
            reasons.append(f"{m} is zero-tolerance and {metrics.get(m, 'not reported')} < 1.0 over all items")
    for m in sorted(set(marks) - zero):
        if not any(m in b["judged"] for b in by_source.values()):
            reasons.append(f"{m}: no source has {min_items} items reporting it")
        for what, groups in (("source", by_source), ("kind", by_kind)):
            for g, b in groups.items():
                if m in b["judged"] and b["metrics"].get(m, 0.0) < marks[m]:
                    reasons.append(f"{m} on {what} {g}: {b['metrics'].get(m)} < {marks[m]} ({b['n']} items)")
    if dominated:
        ok = [s for s, b in by_source.items() if b["verdict"] == "pass"]
        if len(ok) < 2:
            reasons.append(f"{dominated} is {by_source[dominated]['share']:.0%} of the split and "
                           f"{len(ok)} source(s) pass on their own; two are needed")
    if min_kind_sources > 0 and not any(b["covered"] and b["verdict"] == "pass" for b in by_kind.values()):
        reasons.append(f"no kind is covered (gold from {min_kind_sources}+ sources) and passing on its own")
    out = {"n": n, "metrics": metrics, "hard_fails": hard, "by_source": by_source, "by_kind": by_kind,
           "dominated_by": dominated, "reasons": reasons, "min_source_items": min_items,
           "max_source_share": max_share, "min_kind_sources": min_kind_sources, "passed": False}
    if not marks:
        out["status"] = "no pass marks"
    else:
        out["passed"] = not reasons
        out["status"] = "pass" if out["passed"] else "fail"
    return out


def _gold_labels(agent: str, agents_dir: Path | None) -> dict[str, dict]:
    """id -> labels() for every gold item (both splits: harness use only)."""
    items_p, _ = _gold_paths(agent, agents_dir)
    out = {}
    if items_p and items_p.exists():
        for line in items_p.read_text().splitlines():
            if line.strip():
                it = json.loads(line)
                out[it["id"]] = labels(it)
    return out


def _rows_with_labels(agent: str, items_key: str, agents_dir: Path | None) -> list[dict]:
    """A per-item results file, each row labelled from the current gold (else its own labels)."""
    gold = _gold_labels(agent, agents_dir)
    rows = [json.loads(x) for x in store.read_bytes(items_key).decode().splitlines() if x.strip()]
    return [{**r, **gold.get(r["id"], labels(r))} for r in rows]


def rescore(agent: str, items_key: str, *, agents_dir: Path | None = None, write: bool = True,
            scorer: Callable[[object, object], dict] | None = None) -> dict:
    """Judge an earlier run's per-item results file (<stem>.items.jsonl) again under the
    current rules, with no agent call: the stored metrics are kept, each row's source is
    taken from the current gold by id. With write=True a new report is written (the gate
    reads it like any other). With `scorer`, each stored answer is also scored again
    against the gold as it is now (after a person's verdicts on disputed answers); a row
    whose item left the split, or that crashed, keeps its stored metrics."""
    cfg = agents.load(agent, agents_dir)["config"]
    m = re.match(r"^\d{4}-\d{2}-\d{2}-(.+)-(dev|test)(?:-\d+)?\.items\.jsonl$", items_key.rsplit("/", 1)[1])
    if not m:
        raise ValueError(f"not a per-item results file: {items_key}")
    model, split = m.groups()
    rows = _rows_with_labels(agent, items_key, agents_dir)
    if scorer is not None:
        gold = {it["id"]: it for it in (_load(agent, split, agents_dir) or [])}
        rows = [r for r in rows if r["id"] in gold]        # an item moved out of this split is not scored in it
        for r in rows:
            if r.get("error") or r.get("output") is None:
                continue
            scores = dict(scorer(gold[r["id"]]["expected"], r["output"]))
            r["hard_fail"] = bool(scores.pop("hard_fail", False))
            r["metrics"], r["expected"] = scores, gold[r["id"]]["expected"]
    result = {"agent": agent, "split": split, "model": model, "pass_marks": cfg.get("pass_marks") or {},
              "errors": [f"{r['id']}: {r['error']}" for r in rows if r.get("error")],
              "rescored_from": items_key}
    result.update(_judge_cfg(rows, cfg))
    # the answers are the stored ones: they keep the reader version of the run that made
    # them (none when that run is older than version recording); the judging is today's
    result["versions"] = {"reader": report_versions(items_key[:-len(".items.jsonl")] + ".md")["reader"],
                          "judge": judge_version(agent, agents_dir)}
    if scorer is not None:
        unanswered = len(gold) - len(rows)
        if unanswered > 0:      # pages added to this half since the run: nothing stored to score
            result["status"], result["passed"] = "fail", False
            result["reasons"] = list(result.get("reasons") or []) + [
                f"{unanswered} page(s) of this half have no stored answer (added after the run): run the test again"]
    if write:
        result["report"] = _report(result)
        result["items_file"] = _items(result["report"], rows)
    return result


_MEASURED: dict = {}


def measured(agent: str, *, agents_dir: Path | None = None) -> dict:
    """What the latest TEST report measured, for marking pipeline output whose source was
    never measured:
        {"domains": {domain: {"n", "kind", "measured", "passed"}},
         "kinds":   {kind: {"n", "sources", "covered", "passed"}}}
    A domain is measured with at least min_source_items scored test items; passed = it
    was measured and met every mark it could be judged on. Per-item results are joined
    with the gold by id. Cached per report; empty dicts when there is no test report or
    its per-item file is missing."""
    from research.core import gate
    r = gate.latest_test(agent)
    key = r["key"][:-3] + ".items.jsonl" if r else None
    if not key or not store.exists(key):
        return {"domains": {}, "kinds": {}}
    ck = (str(store.root()), agent, key)
    if ck not in _MEASURED:
        cfg = agents.load(agent, agents_dir)["config"]
        rows = _rows_with_labels(agent, key, agents_dir)
        marks, n_min = cfg.get("pass_marks") or {}, cfg.get("min_source_items", MIN_SOURCE_ITEMS)
        j = _judge_cfg(rows, cfg)
        doms = _groups([r for r in rows if r.get("domain")], "domain", marks, n_min)
        kind_of_dom = {}
        for x in rows:
            if x.get("domain"):
                kind_of_dom.setdefault(x["domain"], {}).setdefault(x["kind"], 0)
                kind_of_dom[x["domain"]][x["kind"]] += 1
        _MEASURED[ck] = {
            "domains": {d: {"n": b["n"], "kind": max(kind_of_dom[d], key=kind_of_dom[d].get),
                            "measured": b["n"] >= n_min, "passed": b["verdict"] == "pass"}
                        for d, b in doms.items()},
            "kinds": {k: {"n": b["n"], "sources": b["sources"], "covered": b["covered"],
                          "passed": b["verdict"] == "pass"} for k, b in j["by_kind"].items()}}
    return _MEASURED[ck]


def _items(report_key: str, rows: list[dict]) -> str:
    """Per-item results beside the report: <report stem>.items.jsonl. A test-split file
    is written for the record; tuning loops must not read it."""
    key = report_key[:-3] + ".items.jsonl"
    data = "".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows).encode()
    return store.write_bytes(key, data)


def _report(r: dict) -> str:
    lines = [f"# Eval: {r['agent']} on {r['split']}", "",
             f"- date: {time.strftime('%Y-%m-%d %H:%M')}", f"- model: {r['model']}",
             f"- items: {r['n']}", f"- status: **{r['status']}**"]
    if r.get("rescored_from"):
        lines.append(f"- rescored from: {r['rescored_from']} (stored per-item metrics, no agent call)")
    for which in ("reader", "judge"):
        if (r.get("versions") or {}).get(which):
            lines.append(f"- {which} version: {r['versions'][which]}")
    lines.append("")
    if r.get("dominated_by"):
        b = r["by_source"][r["dominated_by"]]
        lines += [f"**WARNING: one source dominates: {r['dominated_by']} is {b['n']} of {r['n']} items "
                  f"({b['share']:.0%} > {r['max_source_share']:.0%}). The gate opens only if at least two "
                  f"sources pass on their own.**", ""]
    if r.get("reasons"):
        lines += ["Not met:", ""] + [f"- {x}" for x in r["reasons"]] + [""]
    if r["metrics"] or r["pass_marks"]:
        lines += ["| metric | overall (not deciding) | pass mark |", "|---|---|---|"]
        for m in sorted(set(r["metrics"]) | set(r["pass_marks"])):
            lines.append(f"| {m} | {r['metrics'].get(m, '-')} | {r['pass_marks'].get(m, '-')} |")
        lines.append("")
    if r.get("by_source"):
        ms = sorted(set(r["pass_marks"]) | {m for b in r["by_source"].values() for m in b["metrics"]})
        lines += [f"## By source (judged at {r['min_source_items']}+ items reporting a mark)", "",
                  "| source | items | share | verdict | " + " | ".join(ms) + " |",
                  "|---|---|---|---|" + "---|" * len(ms)]
        for src, b in r["by_source"].items():
            v = b["verdict"] + (f" ({', '.join(b['failed'])})" if b["failed"] else "")
            lines.append(f"| {src} | {b['n']} | {b['share']:.0%} | {v} | "
                         + " | ".join(str(b["metrics"].get(m, "-")) for m in ms) + " |")
        lines.append("")
    if r.get("by_kind"):
        ms = sorted(set(r["pass_marks"]) | {m for b in r["by_kind"].values() for m in b["metrics"]})
        lines += [f"## By kind (covered = gold from {r['min_kind_sources']}+ sources)", "",
                  "| kind | items | sources | covered | held out | verdict | " + " | ".join(ms) + " |",
                  "|---|---|---|---|---|---|" + "---|" * len(ms)]
        for k, b in r["by_kind"].items():
            v = b["verdict"] + (f" ({', '.join(b['failed'])})" if b["failed"] else "")
            cov = "yes" if b["covered"] else b.get("note", "no")
            lines.append(f"| {k} | {b['n']} | {', '.join(b['sources'])} | {cov} | "
                         f"{', '.join(b['held_out']) or '-'} | {v} | "
                         + " | ".join(str(b["metrics"].get(m, "-")) for m in ms) + " |")
        lines.append("")
    if r["hard_fails"]:
        lines += ["## Hard fails (descent rule or other zero-tolerance)", ""] + [f"- {i}" for i in r["hard_fails"]] + [""]
    if r["errors"]:
        lines += ["## Errors", ""] + [f"- {e}" for e in r["errors"]] + [""]
    stem = f"{time.strftime('%Y-%m-%d')}-{r['model']}-{r['split']}"
    data = "\n".join(lines).encode()
    try:
        return store.write_bytes(f"_evals/{r['agent']}/{stem}.md", data, overwrite=False)
    except FileExistsError:  # same day, model and split again: <stem>-2.md, -3.md ...
        return store.write_bytes_numbered(f"_evals/{r['agent']}", stem, data, ext="md", start=2)

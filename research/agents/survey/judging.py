"""The survey agent's judging test: recorded search results in, keep or drop out.

Proposed 2026-12-28, not in force: agent.json still names the old gold, and no label here
is a person's yet. The old test asks one place for a share of the 92 sites a two-day study
listed; that measures the search engine. What the AGENT decides is whether each result it
is shown is kept, so that is what this test asks, on the results a real survey recorded.
No search is run: the same input gives the same question on any day.

    call    one judging call exactly as survey.run makes it (survey.JUDGE_CHUNK results of
            one language of one place), rebuilt from the survey's report and its captures
    item    one result of a call: {"id", "source": the place, "kind", "domain",
            "input": {"call", "url"}, "expected": {"label": "keep" | "drop"}}
            One call answers all its items, so 40 items cost one model call.

score(expected, output):
    recall     reported on results labelled keep: 1.0 when the agent kept it
    precision  reported on results the agent kept: 1.0 when it is labelled keep
A result labelled "either" is no item: a second address of a page or a second shop of a
book already in the same call (dropping it loses nothing: in the trial of 2026-12-28 that was
8 of the agent's 11 misses), a trip a guide sells, or a title and snippet too thin to tell. A result the agent did not judge counts as dropped.

    python -m research.agents.survey.judging calls <research id>...   write the calls and the sheet to label
    python -m research.agents.survey.judging items                    labelled sheets -> items.jsonl
All files are under _gold/survey_judging/ (git-ignored: titles and snippets are other people's).
"""
from __future__ import annotations

import hashlib
import json
import sys

from research.core import evalkit, ids, store

OUT = "_gold/survey_judging"
CALLS_PER_PLACE = 2
LABELS = ("keep", "drop", "either")


def _place(brief: dict) -> dict:
    from research.stages.survey import place_names
    names, p = place_names(brief), brief["place"]
    return {"name": names[0], "names": names[1:], **{k: p.get(k) for k in ("region", "country", "country_code", "lat", "lon")}}


def _rows(rid: str, search: dict) -> list[dict]:
    key = (search.get("capture") or "").rsplit(".", 1)[0] + ".results.json"
    return store.read_json(key)["results"] if store.exists(key) else []


def recorded_calls(rid: str, report_key: str) -> list[dict]:
    """The judging calls of one recorded survey, as survey._run_survey makes them."""
    from research.stages.survey import JUDGE_CHUNK
    brief = store.read_json(f"{ids.research_prefix(rid)}/brief.json")
    by_lang: dict[str, dict] = {}
    for s in store.read_json(report_key)["searches"]:
        have = by_lang.setdefault(s["lang"], {})
        for r in _rows(rid, s):
            row = {k: v for k, v in r.items() if k in ("url", "title", "snippet", "site", "date")}
            have.setdefault(ids.normalise_url(r["url"]), {**row, "query": s["query"], "lang": s["lang"], "lens": s["lens"]})
    out = []
    for lang, rows in by_lang.items():
        rows = list(rows.values())
        for i in range(0, len(rows), JUDGE_CHUNK):
            out.append({"id": f"{rid.rsplit('/', 1)[1]}-{lang}-{i // JUDGE_CHUNK + 1}", "source": rid.rsplit("/", 1)[1],
                        "input": {"place": _place(brief), "languages": [lang], "results": rows[i:i + JUDGE_CHUNK], "max_extra_searches": 0}})
    return out


def fullest_report(rid: str) -> str | None:
    """The report of the research's largest recorded survey (most searches)."""
    keys = [k for k in store.list_keys(f"{ids.research_prefix(rid)}/survey") if k.endswith(".json")]
    return max(keys, key=lambda k: len(store.read_json(k).get("searches") or []), default=None)


def choose(calls: list[dict], n: int = CALLS_PER_PLACE) -> list[dict]:
    """n calls of a place by a hash of their id, full calls first, one language each while
    there are languages: chosen by code, never by what is in them."""
    order = sorted(calls, key=lambda c: (len(c["input"]["results"]) < 20, hashlib.sha256(c["id"].encode()).hexdigest()))
    out, langs = [], set()
    for want_new in (True, False):
        for c in order:
            lang = c["input"]["languages"][0]
            if len(out) < n and c not in out and (not want_new or lang not in langs):
                out.append(c)
                langs.add(lang)
    return out


def write_calls(rids: list[str]) -> dict:
    """The chosen calls of each place, and a sheet to label (existing labels are kept)."""
    done = {}
    for rid in rids:
        report = fullest_report(rid)
        calls = choose(recorded_calls(rid, report)) if report else []
        slug = rid.rsplit("/", 1)[1]
        key = f"{OUT}/sheets/{slug}.json"
        old = {(r["call"], r["url"]): r for r in store.read_json(key)["rows"]} if store.exists(key) else {}
        rows = [old.get((c["id"], r["url"])) or {"call": c["id"], "url": r["url"], "title": r["title"], "snippet": r.get("snippet") or "",
                                                 "label": None, "by": None, "suggested": None}
                for c in calls for r in c["input"]["results"]]
        store.write_json(f"{OUT}/calls/{slug}.json", {"research_id": rid, "report": report, "calls": calls})
        store.write_json(key, {"research_id": rid, "rows": rows})
        done[slug] = {"calls": len(calls), "results": len(rows)}
    return done


def items(*, suggested: bool = False) -> list[dict]:
    """Gold items from the labelled sheets. suggested=True also takes an agent's suggestion
    where no person has labelled: for trying the test, never for a gate."""
    out = []
    for key in sorted(k for k in store.list_keys(f"{OUT}/sheets") if k.endswith(".json")):
        slug = key.rsplit("/", 1)[1].removesuffix(".json")
        for n, r in enumerate(store.read_json(key)["rows"]):
            label = r["label"] or (r["suggested"] if suggested else None)
            if label not in ("keep", "drop"):
                continue
            dom = evalkit.registrable_domain(r["url"])
            out.append({"id": f"{r['call']}#{n}", "source": slug, "kind": evalkit.domain_kind(dom), "domain": dom,
                        "input": {"call": r["call"], "url": r["url"]}, "expected": {"label": label}})
    return out


def score(expected: dict, output: dict) -> dict:
    kept = bool(output.get("keep"))
    m = {}
    if expected["label"] == "keep":
        m["recall"] = float(kept)
    if kept:
        m["precision"] = float(expected["label"] == "keep")
    return m


def answerer(call=None, model: str | None = None):
    """fn(item input) -> {"keep", "judged"} for evalkit.run_eval: each recorded call is asked
    once, with no search tool, and its answer serves every item of it."""
    from concurrent.futures import Future
    from threading import Lock

    from research.core import agents
    inputs = {c["id"]: c["input"] for k in store.list_keys(f"{OUT}/calls") if k.endswith(".json") for c in store.read_json(k)["calls"]}
    asked: dict[str, Future] = {}
    lock = Lock()
    ask = call or agents.claude_call

    def fn(inp):
        with lock:
            mine = inp["call"] not in asked
            fut = asked.setdefault(inp["call"], Future())
        if mine:
            try:
                leads = agents.run_agent("survey", inputs[inp["call"]], call=lambda p, m, _tools: ask(p, m, []), model=model)["leads"]
                fut.set_result({ids.normalise_url(x["url"]): bool(x["keep"]) for x in leads if x.get("url")})
            except BaseException as e:
                fut.set_exception(e)
        got = fut.result()
        u = ids.normalise_url(inp["url"])
        return {"keep": got.get(u, False), "judged": u in got}
    return fn


if __name__ == "__main__":
    if sys.argv[1:2] == ["calls"] and sys.argv[2:]:
        print(json.dumps(write_calls(sys.argv[2:]), indent=2))
    elif sys.argv[1:] == ["items"]:
        its = items()
        store.write_bytes(f"{OUT}/items.jsonl", "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in its).encode())
        print(len(its), "items; the split by place is a person's choice")
    else:
        sys.exit(__doc__)

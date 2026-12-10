"""Survey agent scorer and gold builder.

Gold item: {"id", "input": <survey input>, "expected": {"good": [domains], "junk": [domains]}}.

score(expected, output):
    recall     share of known-good domains the agent kept
    precision  of the kept domains that the gold knows about, the share that are not junk
               (1.0 when the agent kept nothing the gold knows)

build_gold() converts ingest/research/costa-blanca/evals.json (124 domains judged
live in 2026-09) into research-data/_gold/survey/{items.jsonl,split.json}. Run it
before an eval; the converted gold is never committed.

    agent/.venv/bin/python -m research.agents.survey.scorer
"""
from __future__ import annotations

import json

from research.core import store
from research.search import domain_of

EVALS = store.REPO_ROOT / "ingest" / "research" / "costa-blanca" / "evals.json"
GOOD = {"build-adapter", "metadata-only", "ask-first", "prose-only"}
JUNK = {"reject", "reject-after-verify"}
PLACE = {"name": "Puig Campana", "names": ["Costa Blanca", "Finestrat"], "region": "Valencian Community",
         "country": "Spain", "country_code": "es", "lat": 38.5975, "lon": -0.2156}
# One place, three language sets: the same expected domains, judged from different
# starting languages. Thin on purpose until a second place has gold.
ITEMS = [("cb-puig-campana-es-en", ["es", "en"], "dev"),
         ("cb-puig-campana-ca-es-en", ["ca", "es", "en"], "dev"),
         ("cb-puig-campana-es-ca-de-en", ["es", "ca", "de", "en"], "test")]


def kept_domains(output: dict) -> set[str]:
    return {domain_of(l["url"]) for l in output.get("leads", []) if l.get("keep") and l.get("url")}


def score(expected: dict, output: dict) -> dict:
    good, junk = set(expected["good"]), set(expected["junk"])
    kept = kept_domains(output)
    known = kept & (good | junk)
    return {"recall": round(len(kept & good) / len(good), 4) if good else 0.0,
            "precision": round(1 - len(kept & junk) / len(known), 4) if known else 1.0}


def build_gold() -> dict:
    evals = json.loads(EVALS.read_text())["evals"]
    good = sorted({domain_of(e["domain"]) for e in evals if e["verdict"] in GOOD})
    junk = sorted({domain_of(e["domain"]) for e in evals if e["verdict"] in JUNK} - set(good))
    lines, split = [], {"dev": [], "test": []}
    for iid, langs, part in ITEMS:
        item = {"id": iid, "source": "costa-blanca",
                "input": {"place": PLACE, "languages": langs, "results": [], "max_extra_searches": 8},
                "expected": {"good": good, "junk": junk}}
        lines.append(json.dumps(item, ensure_ascii=False))
        split[part].append(iid)
    store.write_bytes("_gold/survey/items.jsonl", ("\n".join(lines) + "\n").encode())
    store.write_json("_gold/survey/split.json", split)
    return {"items": len(lines), "good": len(good), "junk": len(junk), "split": split}


def stage_output(inp: dict) -> dict:
    """The survey as it really runs, for the eval (rebuilt 2026-12-10, Michel's decision): the
    stage's own searches in each language, then the agent judging what they return, on a
    research opened for the gold place and archived afterwards. The earlier eval gave the
    agent no results to judge and eight searches of its own, which is not the stage: it
    scored recall 0.05. Leads the code adds by default are not counted: they are not found."""
    from research.core import actions
    actor = {"kind": "agent", "name": "survey-eval"}
    pl = inp["place"]
    rid = actions.dispatch("brief.open", actor, place=pl["name"], radius_km=5, languages=inp["languages"], lat=pl["lat"], lon=pl["lon"],
                           display_name=", ".join(x for x in (pl["name"], pl.get("region"), pl.get("country")) if x),
                           country_code=pl.get("country_code"), country=pl.get("country"), region=pl.get("region"))["research_id"]
    try:
        actions.dispatch("survey.run", actor, research_id=rid, languages=inp["languages"], ungated=True)
        leads = store.read_json(f"research/{rid}/leads.json")["leads"]
        return {"research_id": rid, "leads": [{"url": l["url"], "keep": True} for l in leads
                                              if l.get("url") and (l.get("found_via") or {}).get("backend") != "default"]}
    finally:
        actions.dispatch("research.archive", actor, research_id=rid, reason="opened by the survey agent's eval; kept for its searches")


def evaluate(split: str = "dev") -> dict:
    from research.core import evalkit
    return evalkit.run_eval("survey", score, split=split, fn=stage_output)


if __name__ == "__main__":
    print(json.dumps(build_gold(), indent=2))

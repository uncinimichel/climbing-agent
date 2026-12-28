"""Source study: turning a site we have never seen into one the cheap agents are proven on.

Run once per new site (decided 2026-12-04), not in the line of stages:

    study.run     sample the site's captured pages; a frontier model (the source-study
                  agent, the only place one is used) writes a PROFILE of how the site
                  writes things; code checks it and stores it
    study.get     the profile, and the verdict per topic agent for this site
    study.list    every studied or seen site with its verdicts

A profile describes the site, never a route: where each kind of fact sits, the site's own
labels, its grading systems, its clutter, each with example quotes. Code checks every
example quote against the sampled page it cites and REJECTS a profile whose descriptions
carry a route's length or height (a profile must not become a second, unchecked source of
route facts).

The verdict is per site AND per topic agent, from that agent's latest held-back eval:

    proven         the site has its own score (at least MIN_PAGES pages; MIN_SAFETY_PAGES
                   for a safety topic) and met every pass mark it was judged on
    not proven     it has its own score and missed a mark
    too few pages  the agent has gold for the site, but too little to judge it
    no gold        nothing from this site is in the agent's gold: unproven

Safety topics (descent, protection) are proven only with their zero-tolerance marks met.
An unproven site is still read; its facts carry the mark, and a safety fact from it needs
a person's explicit decision before publishing (the Verify stage).

Files (under the data root, shared by every research):
    _sources/profiles/<domain>.json
"""
from __future__ import annotations

import re

from research import sources
from research.core import agents, gate, lineage, store
from research.core.actions import ActionError, action
from research.stages import extract, topics

CALL = None
STAGE = "study"
AGENT = "source-study"
PROFILES = "_sources/profiles"
SAMPLE_PAGES = 18           # pages of a site shown to the frontier model
PAGE_CHARS = 6000           # each page's text is cut to this many characters
MIN_PAGES = 15              # held-back pages a topic needs on a site to be judged
MIN_SAFETY_PAGES = 15       # ... for a safety topic
SAFETY_TOPICS = ("descent", "protection")
# a route's size written in a description: forbidden outside example quotes
ROUTE_FACT = re.compile(r"(?<![\w.])\d{1,4}(?:[.,]\d+)?\s?(?:m|mt|mts|metres?|meters?|metros?|metri|ft|feet)\b", re.I)


def profile_key(domain: str) -> str:
    return f"{PROFILES}/{domain}.json"


def sample(research_id: str, domain: str, pages: int = SAMPLE_PAGES) -> list[dict]:
    """Captured pages of the site in this research that have readable text: the lead's own
    pages first, then the longest, so the sample covers its page types."""
    out = []
    for e in extract.manifest(research_id).values():
        if sources.registrable_domain(e.get("url")) != domain:
            continue
        tk = extract._text_key(e)
        if not tk:
            continue
        text = store.read_bytes(tk).decode("utf-8", "replace")
        if len(text.strip()) > 200:
            out.append({"url": e["url"], "text": text, "_len": len(text), "_key": tk})
    return cut(spread(out, pages))


def descriptions(profile: dict):
    """(where it is, text) for every free-text description of the profile (not the quotes)."""
    for i, t in enumerate(profile.get("page_types") or []):
        yield f"page_types[{i}].how_to_tell", t.get("how_to_tell") or ""
    for topic, f in (profile.get("facts") or {}).items():
        yield f"facts.{topic}.where", f.get("where") or ""
    for i, c in enumerate(profile.get("clutter") or []):
        yield f"clutter[{i}].what", c.get("what") or ""
    yield "notes", profile.get("notes") or ""


def check_profile(profile: dict, pages: list[dict]) -> tuple[dict, dict]:
    """(profile with only the example quotes found in the page they cite, checks).
    checks: examples_total, examples_kept, dropped (where and why), route_facts (the
    descriptions that carry a route's size: a profile with any is rejected)."""
    texts = {p["url"]: extract.ws(p["text"]) for p in pages}
    dropped, total, kept = [], 0, 0

    def ok(ex, where):
        nonlocal total, kept
        total += 1
        t = texts.get(ex.get("url"))
        if t is None:
            dropped.append(f"{where}: {ex.get('url')!r} is not a sampled page")
            return False
        if extract.ws(ex.get("quote") or "") not in t:
            dropped.append(f"{where}: quote not in the page: {str(ex.get('quote'))[:60]!r}")
            return False
        kept += 1
        return True
    out = {**profile, "facts": {}, "clutter": [], "page_types": []}
    for t in profile.get("page_types") or []:
        if t.get("example_url") in texts:
            out["page_types"].append(t)
        else:
            dropped.append(f"page type {t.get('name')!r}: {t.get('example_url')!r} is not a sampled page")
    for topic, f in (profile.get("facts") or {}).items():
        out["facts"][topic] = {**f, "examples": [e for e in f.get("examples") or [] if ok(e, f"facts.{topic}")]}
    for c in profile.get("clutter") or []:
        ex = c.get("example")
        out["clutter"].append({**c, "example": ex if ex and ok(ex, "clutter") else None})
    leaks = [f"{where}: {m.group(0)!r}" for where, text in descriptions(profile) for m in [ROUTE_FACT.search(text)] if m]
    return out, {"examples_total": total, "examples_kept": kept, "dropped": dropped, "route_facts": leaks}


def verdicts(domain: str, measured=None) -> dict:
    """Per topic agent: proven, not proven, too few pages or no gold, for this site."""
    from research.core import evalkit
    measured = measured or evalkit.measured
    out = {}
    for t in topics.TOPICS:
        try:
            d = (measured(t) or {}).get("domains", {}).get(domain)
        except (KeyError, FileNotFoundError, ValueError, agents.AgentError):
            d = None
        need = MIN_SAFETY_PAGES if t in SAFETY_TOPICS else MIN_PAGES
        if not d:
            v = {"verdict": "no gold", "pages": 0}
        elif not d.get("measured") or d.get("n", 0) < need:
            v = {"verdict": "too few pages", "pages": d.get("n", 0)}
        else:
            v = {"verdict": "proven" if d.get("passed") else "not proven", "pages": d["n"]}
        v.update(needs=need, safety=t in SAFETY_TOPICS)
        out[t] = v
    return out


def status_of(v: dict) -> str:
    kinds = {x["verdict"] for x in v.values()}
    if kinds == {"proven"}:
        return "proven"
    return "partly proven" if "proven" in kinds else "unproven"


def is_proven(domain: str | None, topic: str, measured=None) -> bool:
    return bool(domain) and verdicts(domain, measured).get(topic, {}).get("verdict") == "proven"


def stored_sample(domain: str, pages: int = SAMPLE_PAGES, folder: str = "_gold/source_plan/site-cache") -> list[dict]:
    """Pages of the site from the copies a crawl already stored under the data root (no
    fetching): cleaned the way Capture cleans, the longest first."""
    import json as _json

    from research.stages.capture import clean_html
    out = []
    root = store.root() / folder
    for meta in sorted(root.glob("*.json")) if root.exists() else []:
        m = _json.loads(meta.read_text())
        url = m.get("final_url") or m.get("url")
        body = meta.with_suffix(".html")
        if not m.get("ok") or not body.exists() or sources.registrable_domain(url) != domain:
            continue
        try:
            text = clean_html(body.read_bytes(), url, mode="minimal")
        except Exception:  # noqa: BLE001  one unreadable copy must not stop the study
            continue
        if len(text.strip()) > 400:
            out.append({"url": url, "text": text, "_len": len(text), "_key": f"{folder}/{body.name}"})
    return cut(spread(out, pages))


def spread(found: list[dict], pages: int) -> list[dict]:
    """A sample across the site's page sizes, not only its longest pages: list pages are
    long and route pages short, and a profile needs to see both."""
    found = sorted(found, key=lambda p: -p["_len"])
    if len(found) <= pages:
        return found
    step = len(found) / pages
    return [found[int(i * step)] for i in range(pages)]


MENU_LEFT_OUT = "(the menu every page of the site starts with is left out here)"
MENU_LINES = 10             # lines of it the first page keeps


def cut(found: list[dict]) -> list[dict]:
    """Each page cut to PAGE_CHARS, without the menu the site's pages all start with. A long
    menu used the whole cut (17 of 18 sampled pages of one database held nothing else, seen
    2026-12-28), so the study never saw a route. The first page keeps the menu's first lines, so
    the study can still name it as clutter. Only the run of lines at the top that more than half of the
    pages hold is left out: a shared line further down may be a label of the fact box."""
    lines = [p["text"].split("\n") for p in found]
    held: dict[str, int] = {}
    for ls in lines:
        for x in {x.strip() for x in ls if x.strip()}:
            held[x] = held.get(x, 0) + 1
    out = []
    for n, (p, ls) in enumerate(zip(found, lines)):
        top = next((i for i, x in enumerate(ls) if x.strip() and not x.startswith(("Title:", "URL:"))), 0)
        end = top
        while end < len(ls) and (not ls[end].strip() or held[ls[end].strip()] > len(found) / 2):
            end += 1
        keep = min(end, top + MENU_LINES) if n == 0 else top
        trim = len(found) > 2 and end > keep and end < len(ls)
        text = "\n".join([*ls[:keep], MENU_LEFT_OUT, "", *ls[end:]]) if trim else p["text"]
        out.append({**p, "text": text[:PAGE_CHARS]})
    return out


def study_stored(domain: str, actor: dict, *, pages: int = SAMPLE_PAGES, model: str | None = None, call=None) -> dict:
    """Source study from stored copies, outside any research (the profile is shared anyway).
    The source-study agent has no passing eval yet, so the profile is stamped ungated."""
    picked = stored_sample(domain, pages)
    if not picked:
        raise ActionError(f"no stored page of {domain}")
    inp = {"domain": domain, "pages": [{"url": p["url"], "text": p["text"]} for p in picked]}
    raw = agents.run_agent(AGENT, inp, call=call or CALL, model=model)
    profile, checks = check_profile(raw, inp["pages"])
    if checks["route_facts"]:
        raise ActionError("profile rejected: its descriptions carry a route's size (" + "; ".join(checks["route_facts"][:3]) + ")")
    doc = {"domain": domain, "studied_at": lineage.now(), "studied_by": actor, "run": None, "gate": gate.UNGATED,
           "sampled": [p["url"] for p in picked], "profile": profile, "checks": checks, "from": "stored copies"}
    store.write_json(profile_key(domain), doc)
    return {"domain": domain, "key": profile_key(domain), "pages_sampled": len(picked), "examples_kept": checks["examples_kept"],
            "examples_dropped": len(checks["dropped"]), "status": status_of(verdicts(domain))}


@action("study.run", stage=STAGE,
        summary="Source study of one site: a frontier model reads a sample of its captured pages and writes a profile of how the site writes things (never a route's facts); code checks every example quote and rejects a profile that carries route numbers",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "domain"],
                "properties": {"research_id": {"type": "string"}, "domain": {"type": "string", "minLength": 3},
                               "pages": {"type": "integer", "minimum": 1, "maximum": 40},
                               "model": {"type": "string"},
                               "ungated": {"type": "boolean", "description": "run although the source-study agent has not passed its eval; the profile is stamped gate=ungated"}}})
def run(actor, research_id, domain, pages=SAMPLE_PAGES, model=None, ungated=False):
    g = gate.check(AGENT, ungated)
    picked = sample(research_id, domain, pages)
    if not picked:
        raise ActionError(f"no captured page of {domain} with readable text in this research: capture some first")
    inp = {"domain": domain, "pages": [{"url": p["url"], "text": p["text"]} for p in picked]}
    raw = agents.run_agent(AGENT, inp, call=CALL, model=model)
    profile, checks = check_profile(raw, inp["pages"])
    if checks["route_facts"]:
        raise ActionError("profile rejected: its descriptions carry a route's size (" + "; ".join(checks["route_facts"][:3])
                          + "). A profile describes the site, never a route. Nothing was stored.")
    run_id = lineage.start_run(research_id, STAGE, actor, {"domain": domain, "pages": len(picked), "gate": g})
    doc = {"domain": domain, "studied_at": lineage.now(), "studied_by": actor, "run": run_id, "gate": g,
           "sampled": [p["url"] for p in picked], "profile": profile, "checks": checks}
    lineage.write_json(profile_key(domain), doc, research_id=research_id, run=run_id, stage=STAGE, actor=actor,
                       derived_from=[p["_key"] for p in picked], gate=g)
    v = verdicts(domain)
    return {"domain": domain, "run": run_id, "gate": g, "key": profile_key(domain), "pages_sampled": len(picked),
            "examples_kept": checks["examples_kept"], "examples_dropped": len(checks["dropped"]),
            "status": status_of(v), "verdicts": v,
            "next": "label pages of this site for the topics with no gold, then tune and score the topic agents on them"}


@action("study.get", stage=STAGE, summary="The profile of one site (if it was studied) and, per topic agent, whether the site is proven for it",
        params={"type": "object", "additionalProperties": False, "required": ["domain"],
                "properties": {"domain": {"type": "string", "minLength": 3}}})
def get(actor, domain):
    doc = store.read_json(profile_key(domain)) if store.exists(profile_key(domain)) else None
    v = verdicts(domain)
    return {"domain": domain, "studied": doc is not None, "status": status_of(v), "verdicts": v,
            **({k: doc[k] for k in ("studied_at", "sampled", "profile", "checks", "gate")} if doc else {})}


@action("study.list", stage=STAGE, summary="Every site with a profile, with its status and its verdict per topic agent",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def list_(actor):
    out = []
    for k in sorted(store.list_keys(PROFILES)):
        if not k.endswith(".json"):
            continue
        d = store.read_json(k)
        v = verdicts(d["domain"])
        out.append({"domain": d["domain"], "studied_at": d.get("studied_at"), "pages_sampled": len(d.get("sampled") or []),
                    "status": status_of(v), "verdicts": {t: x["verdict"] for t, x in v.items()}})
    return {"sites": out}

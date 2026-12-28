"""Source-study scorer: what code can measure of a site profile, on a site whose layout is known.

expected  {"grade_systems": [...]            the systems the site uses
           "pages": [{"url", "text"}]        the sample the agent was shown (gold.py)
           "may", "present", "labels", "types"   the known layout (gold.py), all optional}
output    the agent's profile, or {"profile", "checks"} as study.check_profile returns it

quotes_verbatim  share of the profile's example quotes found in the page they cite; 0 when it
                 gives none (a profile without examples shows nothing)
no_route_facts   1.0 when no description carries a route's length or height
systems          1.0 when every expected grading system is named

Not marks yet, proposed 2026-12-28:
systems_only     1.0 when no system is named that the site does not use (naming all eight would
                 otherwise pass `systems`)
labels_known     of the site's labels we know and that stand in the sample, the share it names
labels_on_page   of the labels it gives, the share that stand on a sampled page as written
present_right    of the kinds of fact we know the site states, the share it says are present
types_right      of its page types with a known address, the share with the right number of routes

The real measure of a study is downstream: the cheap agents' scores on that site's
held-back pages.
"""
from __future__ import annotations

from research.stages import study
from research.stages.extract import ws


def _share(oks: list[bool]) -> float:
    return sum(1 for x in oks if x) / len(oks)


def score(expected: dict, output) -> dict:
    out = output or {}
    raw = out.get("profile") if "checks" in out else out
    raw = raw or {}
    pages = expected.get("pages") or []
    if "checks" in out:
        checks = out["checks"] or {}
    else:       # the agent's own answer, as the harness gives it: checked here as study.run checks it
        _, checks = study.check_profile(raw, pages)
    total = checks.get("examples_total") or 0
    want, got = set(expected.get("grade_systems") or []), set(raw.get("grade_systems") or [])
    m = {"quotes_verbatim": (checks.get("examples_kept", 0) / total) if total else 0.0,
         "no_route_facts": 0.0 if checks.get("route_facts") else 1.0,
         "systems": 1.0 if want <= got else 0.0,
         "hard_fail": bool(checks.get("route_facts"))}
    if "may" in expected:
        m["systems_only"] = 1.0 if got <= want | set(expected["may"]) else 0.0
    facts = raw.get("facts") or {}
    named = {t: [ws(x).casefold().strip(" :") for x in (f or {}).get("labels") or []] for t, f in facts.items()}
    groups = [(t, [ws(x).casefold() for x in g]) for t, gs in (expected.get("labels") or {}).items() for g in gs]
    if groups:      # under its own topic: a label filed under another kind of fact misleads the reader
        m["labels_known"] = _share([any(x == n or f"{x} " in f"{n} " for x in g for n in named.get(t, [])) for t, g in groups])
    given = [x for f in facts.values() for x in (f or {}).get("labels") or []]
    if given and pages:
        texts = [ws(p["text"]).casefold() for p in pages]
        m["labels_on_page"] = _share([any(ws(x).casefold().strip(" :") in t for t in texts) for x in given])
    if expected.get("present"):
        m["present_right"] = _share([(facts.get(t) or {}).get("present") is v for t, v in expected["present"].items()])
    types = [(t.get("routes_per_page"), v) for t in raw.get("page_types") or [] for k, v in (expected.get("types") or {}).items()
             if k in (t.get("example_url") or "")]
    if types:
        m["types_right"] = _share([a == b for a, b in types])
    return m

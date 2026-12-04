"""Source-study scorer: what code can measure of a site profile.

expected  {"grade_systems": [...]}          the systems a person says the site uses
output    {"profile": <agent output after study.check_profile>, "checks": {...}}

quotes_verbatim  share of the profile's example quotes found in the page they cite
no_route_facts   1.0 when no description carries a route's length or height
systems          1.0 when every expected grading system is named

The real measure of a study is downstream: the cheap agents' scores on that site's
held-back pages.
"""
from __future__ import annotations


def score(expected: dict, output) -> dict:
    checks = (output or {}).get("checks") or {}
    prof = (output or {}).get("profile") or {}
    total = checks.get("examples_total") or 0
    want = set(expected.get("grade_systems") or [])
    return {"quotes_verbatim": (checks.get("examples_kept", 0) / total) if total else 1.0,
            "no_route_facts": 0.0 if checks.get("route_facts") else 1.0,
            "systems": 1.0 if want <= set(prof.get("grade_systems") or []) else 0.0,
            "hard_fail": bool(checks.get("route_facts"))}

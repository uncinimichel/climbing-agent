"""Picture scorer: score(expected, output) -> metrics for one image.

expected {"kind", "legibility"} and, when the gold has it, "printed_credit" (string or
null); output the agent's {"kind", "legibility", "text", "printed_credit"}.
accuracy: kind equal. topo_recall: reported only for gold topo kinds (a topo labelled
as any topo kind counts). legible_exact: legibility equal. credit_exact: reported only
when the gold states the printed credit; equal after whitespace is normalised (null
equals null). No hard fail here.

A kind the agent and the gold disagree on is a case for a person (research/evaldisputes.py):
several kinds overlap (a crag from afar, a belayer looking at the camera), so code cannot
say who is right. `disputes` lists it, `amend` applies the verdict to the gold, and a
picture a person left out reports no accuracy and no topo recall.
"""
import re

TOPO = {"topo_line", "topo_diagram"}
KINDS = ("topo_line", "topo_diagram", "route_photo", "approach_photo", "people", "junk")
# Michel 2026-12-14: a guide page is a topo line. The old label, in gold built or answers
# stored before that day, reads as topo_line everywhere below.
OLD = {"guide_page": "topo_line"}


def kind_of(k):
    return OLD.get(k, k)


def _ws(s):
    return re.sub(r"\s+", " ", s).strip() if isinstance(s, str) and s.strip() else None


def norm(route) -> str:
    """A picture has no route: one case per picture."""
    return ""


def disputes(expected: dict, output: dict) -> list[dict]:
    """The kind, when the agent's differs from the gold's (as built, before any verdict)."""
    got, gold = kind_of(output.get("kind")), kind_of(expected.get("kind"))
    if got == gold:
        return []
    return [{"route": None, "fact": "kind", "gold": gold, "got": got, "quote": None, "choices": list(KINDS)}]


def typed(fact: str, value) -> str:
    """The kind a person names when neither answer is right."""
    v = kind_of(str(value or "").strip())
    if v not in KINDS:
        raise ValueError(f"the kind must be one of: {', '.join(KINDS)}")
    return v


def amend(expected: dict, verdicts: dict) -> dict:
    """The gold under a person's verdict: the agent's kind (or the one typed) replaces the
    gold's, or the picture is left out of the kind marks. gold_right changes nothing."""
    v = verdicts.get(("", "kind"))
    if not v:
        return expected
    if v["verdict"] == "agent_right" and kind_of(v.get("got")) in KINDS:
        return {**expected, "kind": kind_of(v["got"])}
    if v["verdict"] == "leave_out":
        return {**expected, "kind_left_out": True}
    return expected


def score(expected: dict, output: dict) -> dict:
    m = {"legible_exact": float(output.get("legibility") == expected.get("legibility"))}
    if not expected.get("kind_left_out"):       # an arguable picture is not scored on its kind
        m["accuracy"] = float(kind_of(output.get("kind")) == kind_of(expected["kind"]))
    if kind_of(expected["kind"]) in TOPO and not expected.get("kind_left_out"):
        m["topo_recall"] = float(kind_of(output.get("kind")) in TOPO)
    if "printed_credit" in expected:
        m["credit_exact"] = float(_ws(output.get("printed_credit")) == _ws(expected["printed_credit"]))
    return m

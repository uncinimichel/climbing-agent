"""Picture scorer: score(expected, output) -> metrics for one image.

expected {"kind", "legibility"} and, when the gold has it, "printed_credit" (string or
null); output the agent's {"kind", "legibility", "text", "printed_credit"}.
accuracy: kind equal. topo_recall: reported only for gold topo kinds (a topo labelled
as any topo kind counts). legible_exact: legibility equal. credit_exact: reported only
when the gold states the printed credit; equal after whitespace is normalised (null
equals null). No hard fail here.
"""
import re

TOPO = {"topo_line", "topo_diagram", "guide_page"}


def _ws(s):
    return re.sub(r"\s+", " ", s).strip() if isinstance(s, str) and s.strip() else None


def score(expected: dict, output: dict) -> dict:
    m = {"accuracy": float(output.get("kind") == expected["kind"]),
         "legible_exact": float(output.get("legibility") == expected.get("legibility"))}
    if expected["kind"] in TOPO:
        m["topo_recall"] = float(output.get("kind") in TOPO)
    if "printed_credit" in expected:
        m["credit_exact"] = float(_ws(output.get("printed_credit")) == _ws(expected["printed_credit"]))
    return m

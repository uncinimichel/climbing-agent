"""Picture scorer: score(expected, output) -> metrics for one image.

expected {"kind", "legibility"}; output the agent's {"kind", "legibility", "text"}.
accuracy: kind equal. topo_recall: reported only for gold topo kinds (a topo labelled
as any topo kind counts). legible_exact: legibility equal. No hard fail here.
"""
TOPO = {"topo_line", "topo_diagram", "guide_page"}


def score(expected: dict, output: dict) -> dict:
    m = {"accuracy": float(output.get("kind") == expected["kind"]),
         "legible_exact": float(output.get("legibility") == expected.get("legibility"))}
    if expected["kind"] in TOPO:
        m["topo_recall"] = float(output.get("kind") in TOPO)
    return m

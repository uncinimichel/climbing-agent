"""The split-baseline experiment harness: joins, line picking, and each approach end to end
with a fake model (no network, no real agent)."""
import json

import pytest

from research.experiments import split_baseline as X

PAGE = "Sector Sur\nAproximación: 20 min desde el parking.\nVia Uno 6a 120 m 4 largos\nL1 V+\nVia Dos 6b+ (6a obl.) 90 m\nPublicidad"
ITEM = {"id": "p1", "source": "test", "input": {"capture": "c", "url": "https://x.example/p", "language_hint": None,
                                                 "text": PAGE, "pictures": []},
        "expected": {"routes": [{"name": "Via Uno", "grade": "6a", "length_m": 120, "pitches": 4, "pitch_grades": {"1": "V+"}},
                                {"name": "Via Dos", "grade": "6b+", "length_m": 90, "pitches": None, "pitch_grades": {}}]}}


def g(v, q, **parts):
    return {"value": v, "system": None, "original": v, "quote": q, "parts": {"free": [{"value": v, "system": None}], **parts}}


UNO_G = {"name": "Via Uno", "name_quote": "Via Uno 6a", "grade": g("6a", "Via Uno 6a"),
         "pitches": [{"number": 1, "grade": g("V+", "L1 V+")}]}
DOS_G = {"name": "Via Dos", "name_quote": "Via Dos 6b+", "grade": g("6b+", "Via Dos 6b+"), "pitches": []}
UNO_S = {"name": "Via Uno", "name_quote": "Via Uno 6a", "length": {"value": 120, "unit": "m", "quote": "6a 120 m"},
         "heights": None, "pitch_count": {"value": 4, "quote": "4 largos"}, "pitches": []}
DOS_S = {"name": "Via Dos", "name_quote": "Via Dos 6b+", "length": {"value": 90, "unit": "m", "quote": "90 m"},
         "heights": None, "pitch_count": None, "pitches": []}


def fake(text, model):
    """Answers by which experimental agent the prompt belongs to and which route it is about."""
    use = {"cost": 0.01, "seconds": 1.0, "tokens_in": 100, "tokens_out": 10}
    one = '"route": "Via Uno"' in text and "Uno" or '"route": "Via Dos"' in text and "Dos" or None
    if text.startswith("# Routes on one"):
        out = {"routes": [{"value": "Via Uno", "quote": "Via Uno 6a"}, {"value": "Via Dos", "quote": "Via Dos 6b+"}]}
    elif text.startswith("# Split one"):
        out = {"routes": [{"name": "Via Uno", "name_quote": "Via Uno 6a", "lines": [[3, 4]]},
                          {"name": "Via Dos", "name_quote": "Via Dos 6b+", "lines": [[5, 5]]}], "shared": [[1, 2]]}
    elif text.startswith("# Grades"):
        out = {"routes": [x for x in (UNO_G, DOS_G) if one is None or one in x["name"]]}
    else:
        out = {"routes": [x for x in (UNO_S, DOS_S) if one is None or one in x["name"]]}
    return json.dumps(out), use


def test_line_picking_and_numbering():
    shown, lines = X.numbered("a\nb\nc\nd")
    assert shown.splitlines()[2] == "3| c"
    assert X.pick(lines, [[3, 4], [1, 1], [4, 9]]) == "a\nc\nd"       # page order, no repeats, clipped


def test_join_by_name_counts_routes_only_one_agent_named():
    rows, lonely = X.join_by_name({"grades": [UNO_G, DOS_G], "sizes": [dict(UNO_S, name="VIA  UNO")]})
    assert len(rows) == 2 and lonely == 1
    uno = next(r for r in rows if r[0]["value"] == "Via Uno")
    assert uno[1] is UNO_G and uno[2]["length"]["value"] == 120


def test_prompts_reuse_the_extraction_rules_word_for_word():
    r = X.rules()
    assert "`grade.original`" in r["grade"] and "A height difference or an altitude is" in r["size"]
    assert "never the length" in X.prompt("sizes", "D") and "ONE route" in X.prompt("sizes", "D")
    assert "What counts as a route" in X.prompt("grades", "B") and "What counts as a route" not in X.prompt("grades", "C")
    assert "point at line numbers" in X.prompt("splitter", "D")


@pytest.mark.parametrize("approach", ["B", "C", "D"])
def test_each_split_approach_scores_the_same_page(approach, tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    res = X.run(["haiku"], [approach], workers=1, call=fake, items=[ITEM])
    r = res["results"][f"{approach}/haiku"]
    m = r["marks"]["all"]
    assert r["errors"] == [] and m["name"] == m["grade"] == m["length"] == m["pitches"] == m["pitch_grade"] == 1.0
    assert r["marks"]["several routes on the page"]["pages"] == 1
    assert r["usage"]["calls"] == {"B": 2, "C": 3, "D": 5}[approach]      # D: splitter + 2 topics x 2 routes
    again = X.run(["haiku"], [approach], workers=1, call=lambda *a: pytest.fail("not cached"), items=[ITEM])
    assert again["results"][f"{approach}/haiku"]["marks"]["all"]["grade"] == 1.0
    assert "| " + X.NAMES[approach] in X.report(res)

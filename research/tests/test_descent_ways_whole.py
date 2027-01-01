"""A way down keeps its condition, a number without a unit gets none, and the labelled
obligatory grade is read (found on Sonnet 4.6's answers, 2026-12-31). Invented pages."""
import pytest

from research.stages import extract as E

PAGE = """# Blue Wall
Global rating: D Rock climbing free rating: 5b+ Rock climbing required rating: 5b+

### Descent

5 abseils on the Red route which is adjacent.

## Remarks

- L1 is long.

- If you are in a hurry extend L5 10m and belay on the chains of Red, descend in 4 raps from there

- Walk off to the east. Nice views.
"""


def way(value, **kw):
    return {"value": value, "quote": kw.pop("quote", value), **kw}


def read(page, *ways, **d):
    ck = E.Checker(page, "x")
    out, problems = ck.descent({"text": None, "methods": list(ways), **d})
    return out, problems, ck


def test_a_shortcut_keeps_its_condition_and_its_starting_point():
    full = "If you are in a hurry extend L5 10m and belay on the chains of Red, descend in 4 raps from there"
    out, problems, _ = read(PAGE, way("5 abseils on the Red route which is adjacent."),
                            way("descend in 4 raps from there", quote=full, abseil_count={"value": 4, "quote": "descend in 4 raps from there"}))
    assert not problems
    assert [m["value"] for m in out["methods"]] == ["5 abseils on the Red route which is adjacent.", full]
    assert out["methods"][1]["abseil_count"]["value"] == 4 and out["methods"][1]["tag"]["value"] == "abseil"
    assert out["methods"][1]["evidence"][0]["quote"] == full


def test_a_way_without_a_condition_is_left_as_it_was():
    out, _, _ = read(PAGE, way("Walk off to the east"))
    assert out["methods"][0]["value"] == "Walk off to the east"


@pytest.mark.parametrize("sentence, words, want", [
    ("Wenn es nass ist, 3 Mal abseilen.", "3 Mal abseilen", "Wenn es nass ist, 3 Mal abseilen"),
    ("Tirer 30 m à gauche et de là 2 rappels.", "de là 2 rappels", "Tirer 30 m à gauche et de là 2 rappels"),
    ("Abseil the route if the gully is wet.", "Abseil the route", "Abseil the route if the gully is wet."),
    ("Le sentier de la crête mène au col, 2 rappels de la vire.", "2 rappels de la vire", "2 rappels de la vire"),
])
def test_conditions_in_other_languages(sentence, words, want):
    assert E.whole_way(words, "First line.\n" + sentence) == want


def test_another_way_is_never_drawn_in():
    s = "Walk down the path, or if it is wet abseil the route."
    assert E.whole_way("abseil the route", s, ["Walk down the path"]) == "abseil the route"


def test_a_number_without_a_unit_gets_none_and_the_descent_stands():
    page = "# X\n\nreach the line of Red, one rappel of 2*60 compulsory"
    words = "reach the line of Red, one rappel of 2*60 compulsory"
    out, problems, ck = read(page, way(words, rope_length={"value": 60, "unit": "m", "quote": "rappel of 2*60 compulsory"}))
    assert not problems and out["methods"][0]["value"] == words and "rope_length" not in out["methods"][0]
    assert any("without a unit" in n for n in ck.notes)


def test_a_number_that_is_not_on_the_page_still_rejects_the_descent():
    out, problems, _ = read("# X\n\nabseil with 60 m ropes", way("abseil with 60 m ropes", rope_length={"value": 50, "unit": "m", "quote": "60 m ropes"}))
    assert out is None and problems


@pytest.mark.parametrize("quote, yes", [("two 60 m ropes", True), ("60-metre rope", True), ("corde de 60 mètres", True), ("2x60m", True),
                                        ("30, 60 and 50 m", True), ("60mts", True), ("due mezze corde da 60", False), ("2*60 mejor", False), ("160 m", False)])
def test_the_unit_must_stand_with_the_number(quote, yes):
    assert E.unit_beside(60, "m", quote) is yes


def test_the_labelled_obligatory_grade_is_read():
    line = "Global rating: D Rock climbing free rating: 5b+ Rock climbing required rating: 5b+"
    f = {"value": "5b+", "system": "French", "original": line, "quote": line,
         "parts": {"free": [{"value": "5b+", "system": "French"}], "alpine": "D", "obligatory": None}}
    got = E.Checker(PAGE, "x").grade(f, "grade")["value"]
    assert got["parts"]["obligatory"] == "5b+"
    plain = {**f, "original": "Global rating: D Rock climbing free rating: 5b+"}
    assert E.Checker(PAGE, "x").grade(plain, "grade")["value"]["parts"]["obligatory"] is None

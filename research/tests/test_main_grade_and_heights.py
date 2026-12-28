"""Two slips a reader makes, put right by code from the page's own words: the overall alpine
grade given as the main grade, and a labelled height filed as the route's length."""
from research import height_labels
from research.agents.routes_gold import gold_c2c
from research.stages import extract
from research.stages.roster import C2C_HEIGHTS

BOX = "Global rating: TD- Rock climbing free rating: 6b Rock climbing required rating: 5c"


def grade(value, parts, original=BOX, quote=None):
    ck = extract.Checker(original, "cap")
    return ck.grade({"value": value, "system": None, "original": original, "parts": parts,
                     "quote": quote or original}, "grade"), ck


def free(*values):
    return [{"value": v, "system": "french"} for v in values]


def test_the_free_grade_is_the_main_grade_when_the_overall_grade_was_given():
    f, ck = grade("TD-", {"alpine": "TD-", "free": free("6b"), "obligatory": "5c"}, quote="Global rating: TD-")
    assert f["value"]["value"] == "6b" and f["value"]["system"] == "french"
    assert f["value"]["parts"]["alpine"] == "TD-" and f["value"]["original"] == BOX
    assert "6b" in f["evidence"][0]["quote"] and ck.repairs == 0


def test_a_main_grade_is_never_guessed():
    assert grade("AD", {"alpine": "AD", "free": []}, "Global rating: AD")[0]["value"]["value"] == "AD"
    assert grade("TD", {"alpine": "TD", "free": free("6a", "6c")}, "TD 6a 6c")[0]["value"]["value"] == "TD"
    # a free grade the page does not print is dropped, so it cannot become the main one
    assert grade("TD", {"alpine": "TD", "free": free("7a")}, "TD 6b")[0]["value"]["value"] == "TD"
    assert grade("E2 5b", {"british_adjectival": "E2", "free": free("5b")}, "E2 5b")[0]["value"]["value"] == "E2 5b"


PAGE = """# Via Finta
Globale Schwierigkeit: TD
Aufstieg: 400 m
Höhenunterschied der Schwierigkeiten: 150 m
"""


def sizes(page, number, quote, heights=None):
    ck = extract.Checker(page, "cap")
    return (*ck.length_and_heights({"value": number, "unit": "m", "quote": quote}, heights, "Via Finta"), ck)


def test_a_labelled_height_is_never_the_length():
    for quote in ("Aufstieg: 400 m", "400 m", "Aufstieg: 400 m Höhenunterschied der Schwierigkeiten: 150 m"):
        length, heights, ck = sizes(PAGE, 400, quote)
        assert length is None and heights["elevation_gain"]["value"] == {"value": 400, "unit": "m"}, quote
        assert heights["elevation_gain"]["evidence"][0]["quote"] == "Aufstieg: 400 m" and ck.repairs == 1


def test_a_label_with_two_meanings_drops_the_length_and_names_no_height():
    length, heights, ck = sizes(PAGE, 150, "Höhenunterschied der Schwierigkeiten: 150 m")
    assert length is None and heights == {} and "not clear" in ck.notes[-1]


def test_a_height_the_reader_gave_is_kept():
    given = {"elevation_gain": {"value": 150, "unit": "m", "quote": "150 m"}}
    assert sizes(PAGE, 400, "Aufstieg: 400 m", given)[1]["elevation_gain"]["value"]["value"] == 150


def test_a_real_length_stays():
    for page, quote in (("Länge: 400 m\nAufstieg: 400 m", "Länge: 400 m"), ("Länge: 400 m\nAufstieg: 400 m", "400 m"),
                        ("Die Route ist 400 m lang.\nAufstieg: 400 m", "400 m"), ("Sviluppo: 400 m", "Sviluppo: 400 m"),
                        ("Abstieg: 400 m zu Fuss, 8 SL 400 m", "8 SL 400 m")):
        length, heights, _ = sizes(page, 400, quote)
        assert length["value"]["value"] == 400 and heights == {}, page


def test_the_labels_are_the_sites_own():
    want = {}
    for words in gold_c2c.LABELS.values():
        for k in gold_c2c.HEIGHTS:
            want.setdefault(words[k], set()).add(C2C_HEIGHTS[k])
    assert height_labels.LABELS == {w: next(iter(k)) if len(k) == 1 else None for w, k in want.items()}

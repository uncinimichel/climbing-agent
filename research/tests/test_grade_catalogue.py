"""The grade catalogue (research/grades.py): which scales a printed symbol could belong to.
Samples are notations as climbing sites and guidebooks print them, system by system."""
import pytest

from research import grades

# (printed passage, {symbol: a scale it must be readable as})
SAMPLES = [
    # Camptocamp list line and its parts
    ("TD+ II/X2 P2/E1 A1/7a>6a", {"TD+": "alpine", "II": "commitment", "X2": "objective_danger", "P2": "equipment",
                                  "E1": "exposure", "A1": "aid", "7a": "french", "6a": "french"}),
    ("D+ 6a>5b+ A0 II P1+ E1", {"D+": "alpine", "6a": "french", "5b+": "french", "A0": "aid", "P1+": "equipment"}),
    ("ED2 7c>7a", {"ED2": "alpine", "7c": "french"}),
    # French and Spanish topo sites
    ("6b+ (6a obl.)", {"6b+": "french", "6a": "french"}),
    ("V+/6a", {"V+": "uiaa", "6a": "french"}),
    ("6a+/A0", {"6a+": "french", "A0": "aid"}),
    ("MD+ 6c", {"6c": "french"}),
    ("V+ 6a 6b", {"V+": "french_roman", "6a": "french"}),      # a Spanish sport list: V, V+, then 6a
    ("V-", {"V-": "french_roman"}),
    ("V", {"V": "uiaa"}),                                       # the same symbol is also UIAA: never decided by code
    ("5º+", {"5º+": "french"}),
    ("4°, 5°+", {"4°": "french", "5°+": "french"}),
    ("IX-A0", {"IX": "uiaa", "A0": "aid"}),
    ("7b+ (6c obligado)", {"7b+": "french", "6c": "french"}),
    # Italian and German alpine guides (UIAA)
    ("VI+ A1", {"VI+": "uiaa", "A1": "aid"}),
    ("IV, pass. V-", {"IV": "uiaa", "V-": "uiaa"}),
    ("VII- (VI A0)", {"VII-": "uiaa", "VI": "uiaa", "A0": "aid"}),
    ("7- (6+ A0)", {"7-": "uiaa_arabic", "6+": "uiaa_arabic", "A0": "aid"}),
    ("ZS+ IV", {"ZS+": "alpine_german", "IV": "uiaa"}),
    ("WS, II", {"WS": "alpine_german", "II": "uiaa"}),
    ("SS- VI A2", {"SS-": "alpine_german", "A2": "aid"}),
    # British
    ("E2 5b", {"E2": "british_adjectival", "5b": "uk_technical"}),
    ("HVS 5a", {"HVS": "british_adjectival", "5a": "uk_technical"}),
    ("VS 4c", {"VS": "british_adjectival", "4c": "uk_technical"}),
    ("VD", {"VD": "british_adjectival"}),
    ("HS 4b", {"HS": "british_adjectival", "4b": "uk_technical"}),
    ("E5 6a", {"E5": "british_adjectival", "6a": "uk_technical"}),
    ("S 4a", {"S": "british_adjectival", "4a": "uk_technical"}),
    ("D", {"D": "british_adjectival"}),
    # North America
    ("5.10a", {"5.10a": "yds"}),
    ("5.11+ R", {"5.11+": "yds", "R": "yds_protection"}),
    ("5.9 A2", {"5.9": "yds", "A2": "aid"}),
    ("5.10b/c PG13", {"5.10b/c": "yds", "PG13": "yds_protection"}),
    ("5.12a C1", {"5.12a": "yds", "C1": "aid"}),
    ("V4", {"V4": "v_scale"}),
    # Australia, New Zealand, South Africa
    ("22", {"22": "ewbank"}),
    ("18 M1", {"18": "ewbank", "M1": "mixed"}),
    # Saxony, Scandinavia, Brazil
    ("VIIIb", {"VIIIb": "saxon"}),
    ("6-", {"6-": "nordic"}),
    ("VIsup", {"VIsup": "brazilian"}),
    # boulder, ice, mixed, ferrata, hiking
    ("7A+", {"7A+": "font"}),
    ("WI4", {"WI4": "ice"}),
    ("M6 WI5", {"M6": "mixed", "WI5": "ice"}),
    ("AI3", {"AI3": "ice"}),
    ("K4", {"K4": "via_ferrata"}),
    ("T5", {"T5": "hiking"}),
    ("C2+", {"C2+": "aid"}),
]


@pytest.mark.parametrize("passage,expect", SAMPLES, ids=[s[0] for s in SAMPLES])
def test_every_sample_symbol_is_identified(passage, expect):
    found = {x["symbol"]: set(x["scales"]) for x in grades.identify(passage)}
    for symbol, scale in expect.items():
        assert symbol in found, f"{symbol!r} not identified in {passage!r}: {found}"
        assert scale in found[symbol], f"{symbol!r} should be readable as {scale}, got {found[symbol]}"


def test_shared_symbols_are_reported_as_ambiguous_never_decided():
    assert {"exposure", "british_adjectival"} <= grades.scales_of("E1")
    assert {"alpine", "british_adjectival"} <= grades.scales_of("D")
    assert {"alpine_german", "british_adjectival"} <= grades.scales_of("S")
    assert {"commitment", "uiaa"} <= grades.scales_of("II")
    assert {"french", "uk_technical"} <= grades.scales_of("5b")
    assert {"objective_danger"} <= grades.scales_of("X2")


def test_words_are_not_grades():
    for w in ("the", "route", "pitch", "m", "150", "Via", "Normalweg", "obl", "pass"):
        assert grades.scales_of(w) == set() or w == "m", w
    assert [x["symbol"] for x in grades.identify("Via Normale, difficoltà IV+")] == ["IV+"]


def test_a_part_the_catalogue_rules_out_is_refused_an_unknown_one_is_allowed():
    assert grades.part_allowed("alpine", "TD+") and grades.part_allowed("alpine", "ZS")
    assert not grades.part_allowed("alpine", "6a")
    assert not grades.part_allowed("aid", "TD")
    assert not grades.part_allowed("exposure", "P2")
    assert not grades.part_allowed("free", "A0") and not grades.part_allowed("obligatory", "TD")
    assert grades.part_allowed("free", "6a/6a+") and grades.part_allowed("free", "V+/VI-")
    assert grades.part_allowed("british_adjectival", "E1") and grades.part_allowed("exposure", "E1")
    assert grades.part_allowed("alpine", "MD+")          # Spanish "muy difícil": not in the catalogue yet, kept
    assert grades.part_allowed("other", "anything")


def test_closed_scales_refuse_a_symbol_that_is_not_on_them_and_words_are_not_grades():
    assert not grades.part_allowed("exposure", "E") and grades.part_allowed("exposure", "E3")     # "E" is East
    assert not grades.part_allowed("equipment", "good") and not grades.part_allowed("aid", "artif")
    assert grades.part_allowed("alpine", "MD+")                      # an open scale still lets a new notation through
    assert grades.looks_like_a_grade("V/V+") and grades.looks_like_a_grade("6a (5c obl.)") and grades.looks_like_a_grade("5º+")
    assert not grades.looks_like_a_grade("Marche") and not grades.looks_like_a_grade("facile") and not grades.looks_like_a_grade("easy")
    assert grades.looks_like_a_grade("MD") and grades.looks_like_a_grade("IV,5")     # unknown notations are not thrown away


def test_a_symbol_from_another_scale_is_shown_never_decided():
    """ "V+ y 6a+" labelled French: V+ is French written in roman, or UIAA. The screen says
    so; nothing picks one (Michel 2026-12-04: V is not 5)."""
    out = grades.outside_system("V+ y 6a+", "French")
    assert [o["symbol"] for o in out] == ["V+"]
    assert len(out[0]["could_be"]) == 2 and any("UIAA" in c for c in out[0]["could_be"])
    assert [o["symbol"] for o in grades.outside_system("6a+ (V+ obl.)", "french")] == ["V+"]
    assert grades.outside_system("6a+", "French") == []
    assert grades.outside_system("6b+ A0", "French") == []            # aid is its own scale, not a doubt
    assert grades.outside_system("VI+", "UIAA") == []
    assert grades.outside_system("V+ y 6a+", "a system nobody knows") == []
    assert grades.outside_system(None, "French") == []

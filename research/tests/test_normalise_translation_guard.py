"""Normalise translation guard and descent protection (fixes from the translation eval)."""
import pytest

from research import numwords
from research.stages import normalise


# ------------------------------------------------------------ 1. bounded grade tokens

@pytest.mark.parametrize("text,want", [
    ("6a+", ["6a+"]), ("5c/6a", ["5c", "6a"]), ("VI+", ["VI+"]), ("A2", ["A2"]), ("E3 5c", ["5c", "E3"]),
    ("VI/A0", ["A0", "VI"]), ("IV-", ["IV-"]), ("5.10a", ["5.10a"]), ("6b>5cA0", ["5c", "6b", "A0"]),
    ("C1+", ["C1+"]), ("I+", ["I+"]),
])
def test_real_grades_still_tokenise(text, want):
    assert sorted(normalise.tokens(text)) == want


@pytest.mark.parametrize("text,want", [
    ("1baumschlinge", ["1"]),       # no 1b inside a word
    ("4cm Keil", ["4"]),             # no 4c in a unit
    ("10b", ["10"]),                 # no 0b after a digit
    ("2X50", ["2", "50"]),           # X between numbers is a times sign, not UIAA X
    ("BA2", ["2"]),                  # no aid grade inside a word (the digit is a number)
    ("E33x", ["33"]),                # no E grade glued to letters
    ("VIP", []),                     # no UIAA inside a word
])
def test_grade_tokens_need_boundaries(text, want):
    assert sorted(normalise.tokens(text)) == want


def test_good_translation_with_glued_word_is_kept():
    assert normalise.check_translation("(Bohrhaken+1baumschlinge)", "(bolts+1 tree sling)", "de") == []


# ------------------------------------------------------------ 2. numbers by value, words included

@pytest.mark.parametrize("src,eng,lang,want", [
    ("tre doppie", "two abseils", "it", ["tre"]),
    ("tre doppie", "three abseils", "it", []),
    ("tre doppie", "3 abseils", "it", []),
    ("3 doppie", "three abseils", "it", []),
    ("zweimal abseilen", "abseil twice", "de", []),
    ("deux rappels de 25 m", "three 25 m abseils", "fr", ["deux"]),
    ("dos rápeles", "two abseils", "es", []),
    ("1 doppia da 50 m", "one 50 m abseil", "it", []),
    ("Due doppie da 30 m", "Two abseils of 25 m", "it", ["30"]),
    ("passo di VI-, 6a+", "a VI move, 6a", "it", ["6a+", "VI-"]),
])
def test_check_translation_by_value(src, eng, lang, want):
    assert normalise.check_translation(src, eng, lang) == want


def test_unknown_language_uses_every_table():
    assert normalise.check_translation("trois rappels", "two abseils") == ["trois"]


def test_number_word_tables_are_shared():
    from research.tests.test_translation_scorer import S
    assert S.WORDS is numwords.WORDS
    assert numwords.word_numbers("secondo la guida, tre doppie", "it") == {"3": 1}   # "according to"


# ------------------------------------------------------------ 3. descent wording protects the original

@pytest.mark.parametrize("text", [
    "In discesa tre calate da 25 m", "Corda doppia dalla sosta", "Abstieg zu Fuß", "2x abseilen",
    "Abseilstelle am Baum", "Descente en rappel", "descenso con dos rápeles", "rapel de 30 m",
    "abseil from the tree",
])
def test_descent_words_found(text):
    assert numwords.mentions_descent(text)


@pytest.mark.parametrize("text", ["Bella via di VI", "Schöne Platte", "Belle dalle", "Placa bonita",
                                  "rapsodia in blu"])
def test_no_descent_words(text):
    assert not numwords.mentions_descent(text)


def _cand(fid, text, eng, lang="it"):
    return normalise._candidate("k", fid, "prose", {"value": text}, lang, {fid: (eng, None)})


def test_text_mentioning_abseil_keeps_original_as_value():
    c = _cand("pitch.3.description", "Dalla sosta calata di 20 m", "From the belay a 20 m abseil")
    assert c["value"] == "Dalla sosta calata di 20 m"
    assert c["english"] == "From the belay a 20 m abseil" and c["english_note"] == normalise.READING_AID


def test_other_text_unchanged():
    c = _cand("description", "Bella via di VI", "Beautiful route of VI")
    assert c["value"] == "Beautiful route of VI" and c["english_note"] is None


def test_descent_field_still_protected():
    c = _cand("descent.text", "A piedi verso est", "On foot towards the east")
    assert c["value"] == "A piedi verso est" and c["english_note"] == normalise.READING_AID


def test_english_source_with_abseil_unchanged():
    c = _cand("description", "Abseil 25 m", None, lang="en")
    assert c["value"] == "Abseil 25 m" and c["english"] == "Abseil 25 m" and c["english_note"] is None


# -- descent text: the app itself throws away an English that states anything else (2026-12-28) ----

def _aid(monkeypatch, orig, eng, fid="descent.text", lang="it"):
    field = {"value": orig, "as_written": orig, "evidence": []}
    monkeypatch.setattr(normalise, "_fields", lambda rec: {fid: ("prose", field)})
    monkeypatch.setattr(normalise, "_pitch_fields", lambda rec: {})
    monkeypatch.setattr(normalise, "TRANSLATE", lambda language, fields: {f["id"]: eng for f in fields})
    return normalise._translations({"r": {"language": lang}})[("r", fid)]


def test_a_descent_aid_with_an_added_count_or_direction_is_discarded(monkeypatch):
    src = "Discesa in doppia con due doppie da 60 m verso nord"
    assert _aid(monkeypatch, src, "Abseil descent with two 60 m abseils to the north")[1] is None
    for bad in ("Descent by two abseils with two 60 m abseils to the north",      # a count added
                "Abseil descent with two 60 m abseils to the north-east",          # a direction added
                "Abseil descent with two 60 m abseils of 60 m to the north"):      # a length added
        eng, note = _aid(monkeypatch, src, bad)
        assert eng is None and note.startswith("translation discarded: descent"), bad


def test_the_rule_covers_any_text_that_mentions_abseiling_and_no_other(monkeypatch):
    assert _aid(monkeypatch, "Bella placca verso nord", "Nice slab to the north-east", fid="description")[0]
    assert _aid(monkeypatch, "Calata verso nord", "Abseil to the north-east", fid="description")[0] is None

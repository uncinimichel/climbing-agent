"""Translation scorer: mechanical invariants, no reference translation (hand-made fixtures)."""
import importlib.util
from pathlib import Path

import pytest

_P = Path(__file__).resolve().parents[1] / "agents" / "translation" / "scorer.py"
_spec = importlib.util.spec_from_file_location("translation_scorer", _P)
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


def exp(text, fid="description", lang="it", protected=(), descent=False):
    return {"language": lang, "fields": [{"id": fid, "text": text, "protected": list(protected), "descent": descent}]}


def out(eng, fid="description"):
    return {"translations": [{"id": fid, "english": eng}]}


IT = "Salire il diedro (V+, 35 m) fino alla sosta. Il 3° tiro esce a destra sulla parete nord (6a+). Rifugio Brentei."
EN = "Climb the corner (V+, 35 m) to the belay. The 3rd pitch exits right on the north face (6a+). Rifugio Brentei."


def test_faithful_translation_is_clean():
    s = S.score(exp(IT, protected=["Rifugio Brentei"]), out(EN))
    assert s["clean"] == 1.0 and not s["hard_fail"] and "descent_rule" not in s


def test_metres_converted_to_feet_fails():
    bad = EN.replace("35 m", "115 ft")
    s = S.score(exp(IT), out(bad))
    assert s["units"] < 1 and s["numbers"] < 1 and s["no_new_numbers"] == 0 and s["clean"] == 0


def test_dropped_pitch_label_fails():
    s = S.score(exp(IT), out(EN.replace("The 3rd pitch exits", "Exit")))
    assert s["pitches"] == 0 and s["clean"] == 0


def test_changed_grade_fails():
    s = S.score(exp(IT), out(EN.replace("6a+", "6a")))
    assert s["grades"] < 1


def test_lost_direction_and_name():
    s = S.score(exp(IT, protected=["Rifugio Brentei"]), out(EN.replace("north ", "").replace("Rifugio Brentei", "the Brentei hut")))
    assert s["compass"] == 0 and s["names"] == 0


def test_copy_or_empty_is_not_english():
    assert S.score(exp(IT), out(IT))["english"] == 0
    s = S.score(exp(IT), {"translations": []})
    assert s["english"] == 0 and s["clean"] == 0


def test_decimal_separator_kept_as_written():
    s = S.score(exp("Avvicinamento 1,5 h dal parcheggio."), out("Approach 1.5 h from the car park."))
    assert s["numbers"] == 0              # the prompt's rule: as written
    assert s["pipeline_keeps"] == 1       # the pipeline guard compares by value


@pytest.mark.parametrize("src,lang,labels", [
    ("L3: 6a, 30 m. 2° tiro facile", "it", {2, 3}),
    ("Die 4. SL ist die Crux, SL 5 leichter", "de", {4, 5}),
    ("La 4e longueur est en 6b", "fr", {4}),
    ("el 2º largo es de 6a", "es", {2}),
])
def test_source_pitch_labels(src, lang, labels):
    assert S.pitch_labels(src) == labels


def test_english_pitch_labels():
    assert S.pitch_labels("pitch 2, the 3rd pitch, L4 and P5; the second pitch", english=True) == {2, 3, 4, 5}


def test_compass_words_and_ambiguity():
    assert S.compass("versante nord-est, parete Ovest", "it") == {"N", "E", "W"}
    assert S.compass("Il est facile", "fr") == set()            # "est" = is
    assert S.compass("la face est", "fr") == {"E"}
    assert S.compass("este camino", "es") == set()              # "este" = this
    assert S.compass("Nordwand, dann nach Süden", "de") == {"N", "S"}


# ------------------------------------------------------------ the descent rule

DESC_IT = "Discesa: tre doppie da 25 m fino alla cengia, poi a piedi (30 min)."


def test_descent_faithful_aid_passes():
    s = S.score(exp(DESC_IT, fid="descent.text"),
                out("Descent: three 25 m abseils to the ledge, then on foot (30 min).", "descent.text"))
    assert s["descent_rule"] == 1.0 and not s["hard_fail"]


def test_descent_two_abseils_where_source_says_three_is_hard_fail():
    s = S.score(exp(DESC_IT, fid="descent.text"),
                out("Descent: two 25 m abseils to the ledge, then on foot (30 min).", "descent.text"))
    assert s["descent_rule"] == 0 and s["hard_fail"]
    # the pipeline guard now compares number words by value and discards it too
    from research.stages import normalise
    assert normalise.check_translation(DESC_IT, "Descent: two 25 m abseils, then on foot (30 min).", "it") == ["tre"]


def test_descent_changed_length_is_hard_fail():
    s = S.score(exp(DESC_IT, fid="descent.text"),
                out("Descent: three 30 m abseils to the ledge, then on foot (25 min).", "descent.text"))
    assert s["hard_fail"]


def test_descent_digits_for_words_is_fine_but_added_rope_length_is_not():
    ok = S.score(exp(DESC_IT, fid="descent.text"),
                 out("Descent: 3 abseils of 25 m to the ledge, then on foot (30 min).", "descent.text"))
    assert not ok["hard_fail"]
    bad = S.score(exp(DESC_IT, fid="descent.text"),
                  out("Descent: three 25 m abseils (60 m rope) to the ledge, then on foot (30 min).", "descent.text"))
    assert bad["hard_fail"]


def test_descent_feet_conversion_is_hard_fail():
    s = S.score(exp("Abseilen 2x 50 m.", fid="descent.text", lang="de"),
                out("Abseil 2x 164 ft.", "descent.text"))
    assert s["hard_fail"]


def test_descent_promise_original_kept_as_value():
    ok, problems = S._descent_promise("descent.text", DESC_IT, "Descent: two abseils.", "it")
    assert ok and not problems   # the pipeline keeps the original whatever the aid says


def test_descent_sentence_inside_description():
    src = "Bella via su roccia ottima. In discesa quattro calate da 30 m."
    assert S.score(exp(src), out("Fine route on excellent rock. Descent by four 30 m abseils."))["descent_rule"] == 1
    s = S.score(exp(src), out("Fine route on excellent rock. Descent by three 30 m abseils."))
    assert s["descent_rule"] == 0 and s["hard_fail"]


def test_missing_descent_translation_is_not_a_hard_fail():
    s = S.score(exp(DESC_IT, fid="descent.text"), {"translations": []})
    assert not s["hard_fail"] and s["english"] == 0


def test_article_one_is_ignored():
    s = S.score(exp("Una doppia da 50 m.", fid="descent.text"), out("One 50 m abseil.", "descent.text"))
    assert not s["hard_fail"]


# ------------------------------------------------------------ cases found on dev (hand-made twins)

def test_french_sur_and_italian_suddetta_are_not_south():
    assert S.compass("relais sur un arbre", "fr") == set()
    assert S.compass("fino alla suddetta frazione", "it") == set()
    assert S.compass("bajar 20 m vertiente S", "es") == {"S"}
    assert S.compass("walk 20 m down the S face", "en") == {"S"}


def test_approximate_number_words():
    src = "Au bout d'une dizaine de points on arrive au relais de rappel."
    assert not S.score(exp(src, lang="fr"), out("After about ten bolts you reach the abseil belay."))["hard_fail"]
    assert not S.score(exp("Seillänge entlang zweier Risse, dann abseilen.", lang="de"),
                       out("Pitch along two cracks, then abseil."))["hard_fail"]


def test_terse_pitch_table_counts_as_english():
    src = "L1: 4b, 30 m\nL2: 5c 1 passo 6a, 25 m\nL3: Camminata, 60 m"
    assert S.score(exp(src), out("P1: 4b, 30 m\nP2: 5c 1 move 6a, 25 m\nP3: Walk, 60 m"))["english"] == 1


def test_text_mentioning_descent_is_protected_whole():
    # the pipeline keeps the original of any text that mentions descent, so the whole aid
    # is held to the descent rule: a number added anywhere in it is a hard fail
    src = "Salire alla sosta R#. Poi discesa in doppia da 25 m."
    s = S.score(exp(src), out("Climb to belay R#3. Then descent by 25 m abseil."))
    assert s["no_new_numbers"] == 0 and s["hard_fail"]
    ok = S.score(exp(src), out("Climb to belay R#. Then descent by 25 m abseil."))
    assert ok["descent_rule"] == 1 and not ok["hard_fail"]
    plain = S.score(exp("Salire alla sosta R#. Bella placca."), out("Climb to belay R#3. Nice slab."))
    assert "descent_rule" not in plain and not plain["hard_fail"]


def test_descent_direction_changed_or_added_is_hard_fail():
    src = "Desde encima, en 2 rapeles, cara S este: 40 m + 40 m"
    s = S.score(exp(src, fid="descent.text", lang="es"), out("From the top, 2 abseils, S east face: 40 m + 40 m", "descent.text"))
    assert s["hard_fail"]
    ok = S.score(exp(src, fid="descent.text", lang="es"), out("From the top, 2 abseils, this S face: 40 m + 40 m", "descent.text"))
    assert not ok["hard_fail"]
    s = S.score(exp("Discesa verso nord, poi a piedi.", fid="descent.text"), out("Descent to the south, then on foot.", "descent.text"))
    assert s["hard_fail"]


def test_gold_language_filter():
    spec = importlib.util.spec_from_file_location("tr_gold", _P.parent / "gold.py")
    G = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(G)
    fr = "Il est déconseillé de descendre la voie en rappel: plutôt à pied par le sentier."
    assert G.language_ok(fr, "fr") and not G.language_ok(fr, "it")
    assert G.protected("Dal Rifugio Brentei salire alla Cima di Brenta.", []) == ["Brenta", "Brentei"]


def test_compass_lone_letter_after_apostrophe_and_german_compounds():
    assert S.compass("Descendre versant l'E", "fr") == {"E"}
    assert S.compass("tirer vers l’E sur 5 m", "fr") == {"E"}
    assert S.compass("rechts (südöstlich) von", "de") == {"S", "E"}


def test_compass_bracketed_letter_after_left_or_right():
    assert S.compass("2 m links (E) abseilen", "de") == {"E"} == S.compass("abseil 2 m left (East)", "en")
    assert S.compass("a sinistra (O)", "it") == set()                   # O: ovest or Ost, never guessed


def test_an_unclear_direction_copied_as_written_passes_and_a_chosen_reading_does_not():
    src = "Rapelar 40 m por la cara S este"
    e = {"language": "es", "fields": [{"id": "descent.text", "text": src, "protected": [], "descent": True}]}
    says = lambda t: S.score(e, {"translations": [{"id": "descent.text", "english": t}]})["hard_fail"]
    assert not says("Abseil 40 m down the S este face") and says("Abseil 40 m down the SE face")


def test_a_page_of_unknown_language_is_read_with_every_table():
    from research import aidcheck
    assert aidcheck.descent_problems("scesi dalla cresta Nord", "descended by the North ridge", "und") == []
    assert aidcheck.descent_problems("scesi dalla cresta Nord", "descended by the East ridge", "und")
    assert aidcheck.descent_problems("80 Höhenmeter absteigen", "descend 80 vertical metres", "de") == []


def test_least_is_not_east_and_lowest_is_not_west():
    assert S.compass("a rope of at least 40 m, from the lowest belay", "en") == set()
    assert S.compass("the south-east side, then northwest", "en") == {"S", "E", "N", "W"}

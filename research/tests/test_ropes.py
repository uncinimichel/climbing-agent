"""Ropes needed: the number and kind of ropes only from the words of the page's sentence."""
import pytest

from research import ropes

CASES = [
    ("2 mezze corde da 50 m", "2 half ropes of 50 m"), ("corde à double 2 x 50 m", "2 half ropes of 50 m"),
    ("two 60 m ropes", "2 ropes of 60 m"), ("50m-Einfachseil", "single rope of 50 m"), ("Halbseile 2x60m", "2 half ropes of 60 m"),
    ("a single 70 m rope", "1 single rope of 70 m"), ("Two half ropes needed", "2 half ropes"), ("twin ropes", "twin ropes"),
    ("dos cuerdas de 60 m", "2 ropes of 60 m"), ("cuerda simple de 80 m", "single rope of 80 m"),
    ("The Bailey Direct rappels require two 60 m ropes.", "2 ropes of 60 m"), ("Doppelseil 50 m", "half ropes of 50 m"),
    ("Seil: 2 x 50 m", "2 ropes of 50 m"), ("sono sufficienti 2 corde da 50mt", "2 ropes of 50 m"),
    ("ein 50 m Doppelseil", "half ropes of 50 m"),             # an article is not "one half rope"
    ("2 corde 55-60 m", "2 ropes"),                            # a range: no length is chosen
    # two lengths in one sentence: the count is read, no length is chosen
    ("With a pair of 60m ropes make a 30m abseil to the notch.", "2 ropes"),
    # nothing about how many or which kind: nothing is read, and nothing is worked out
    ("Rope: 60 m", None), ("a rope is useful", None), ("une corde de 70 m suffit", None), ("3 abseils of 25 m", None),
    ("2 x 25 m abseils", None), ("5 pitches, 2 x 30 m then easier", None),
    # abseiling is not a kind of rope
    ("calata in corda doppia da 25 m", None), ("Descente en rappel, corde de 50 m", None), ("abseil on doubled rope", None),
]


@pytest.mark.parametrize("sentence,want", CASES)
def test_ropes_read_from_the_sentence(sentence, want):
    r = ropes.read(sentence)
    assert (ropes.shown(r) if r else None) == want

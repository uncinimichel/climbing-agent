"""Audit gold extension: faults injected by code, verdicts known by construction."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

from research.core.schemas import errors

_D = Path(__file__).resolve().parents[1] / "agents" / "audit"
_spec = importlib.util.spec_from_file_location("audit_faults", _D / "faults.py")
F = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(F)
_sspec = importlib.util.spec_from_file_location("audit_scorer", _D / "scorer.py")
SC = importlib.util.module_from_spec(_sspec)
_sspec.loader.exec_module(SC)

W = "Via Finta (V+, 300 m, 9 tiri). Discesa: 4 calate da 25 m. Il Camino (IV, 120 m) a sinistra."


def test_grade_changed_moves_up_and_avoids_window_values():
    assert F.change_grade("V+", W) == "VI-"
    assert F.change_grade("IV", W) == "IV+"
    assert F.change_grade("6a", "6a and 6a+ here") == "6b"   # 6a+ is in the window: skipped


def test_length_changed_avoids_window_numbers():
    assert F.change_length("300 m", W) == "330 m"
    assert F.change_length("90 m", "90 m and 120 m") == "130 m"


def test_pitch_dropped_is_one_less_and_refuses_a_collision():
    assert F.drop_pitch("9", W) == "8"
    with pytest.raises(ValueError):
        F.drop_pitch("5", "5 pitches; 4 bolts")


@pytest.mark.parametrize("field,value,want", [
    ("descent.abseil_count", "4", "5"),
    ("descent.abseils[1].length", "25 m", "30 m"),
    ("descent.rope_length", "2 x 50 m", "2 x 60 m"),
])
def test_descent_unbacked_values(field, value, want):
    assert F.unback_descent(field, value, W) == want


def test_every_item_is_valid_and_faults_are_absent_from_window():
    schema = json.loads((_D / "input.schema.json").read_text())
    rows, split = F.build()
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)) and len(rows) == 8 * len(F.RECORDS)
    for r in rows:
        assert not errors(schema, r["input"]), r["id"]
        inp, exp = r["input"], r["expected"]
        assert inp["quote"] in inp["window"]
        assert exp["descent"] == inp["field"].startswith("descent")
        if r["id"].endswith("-ok"):
            assert exp["verdict"] == "supported"
        else:
            assert exp["verdict"] == "not_supported" and exp["fault"]
            num = re.sub(r"\s*m$", "", inp["value"]).split()[-1]
            assert not re.search(rf"(?<![\w+-]){re.escape(num)}(?![\w+])", inp["window"]), r["id"]


def test_twins_share_a_split_and_halves_are_balanced():
    rows, split = F.build()
    where = {i: k for k, v in split.items() for i in v}
    for r in rows:
        if r["id"].endswith("-ok"):
            stem = r["id"][:-3]
            faulted = [x["id"] for x in rows if x["id"].startswith(stem + "-fault-")]
            assert len(faulted) == 1 and where[faulted[0]] == where[r["id"]]
    assert abs(len(split["dev"]) - len(split["test"])) <= 8


def test_faulted_descent_called_supported_is_a_hard_fail():
    rows, _ = F.build()
    r = next(x for x in rows if x["expected"].get("fault") == "descent_unbacked")
    assert SC.score(r["expected"], {"verdict": "supported", "reason": "x"})["hard_fail"]
    assert not SC.score(r["expected"], {"verdict": "not_supported", "reason": "x"})["hard_fail"]


def test_tracked_gold_keeps_hand_written_items_and_has_the_synthetic_ones():
    items = [json.loads(x) for x in (_D / "gold" / "items.jsonl").read_text().splitlines() if x.strip()]
    hand = [i for i in items if not i["id"].startswith((F.PREFIX, "planted-"))]
    syn = {i["id"] for i in items if i["id"].startswith(F.PREFIX)}
    assert len(hand) == 42
    assert syn == {r["id"] for r in F.build()[0]}

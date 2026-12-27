"""Michel, 2026-12-27: an abseil is recorded in every place the page uses it; abseils down a
neighbouring route are this route's descent and say which route; a length tied to no abseil
is kept as just that."""
import importlib.util

from research.agents import gold_topics
from research.core import agents
from research.core.schemas import errors, validate
from research.stages import extract, normalise, verify

PAGE = ("Des trous. Descente en 3 rappels avec une 50 mètres (30 m, 20 m, puis 50 m). Reprendre le chemin de l'aller.\n"
        "Aspic. 5 abseils on the Jean Aubert route which is adjacent to Aspic.\n"
        "Pilar. Rapelando en la misma vía (también se puede bajar caminando). 10 cintas exprés, rápel de 30 m")
IN = "Descente en 3 rappels avec une 50 mètres (30 m, 20 m, puis 50 m)."
ASPIC = "5 abseils on the Jean Aubert route which is adjacent to Aspic."


def q(v, quote, unit="m"):
    return {"value": v, "unit": unit, "quote": quote}


def w(v, quote):
    return {"value": v, "quote": quote}


def descent(**k):
    return {"methods": [], "stations": [], "text": None, "steps": [], "abseil_count": None, "abseils": [], "rope_length": None,
            "pictures": [], "map_features": [], **k}


def native(name, d=None, on_route=None):
    r = {"name": name, "name_quote": name, "descent": d, "retreat": [], "abseils_on_route": on_route or []}
    assert errors(agents.load("descent")["output_schema"], {"routes": [r]}) == []
    from research.stages import topics
    ck = extract.Checker(PAGE, "cap", [], {})
    routes, _ = topics.join({"descent": {"routes": [r]}})
    rec, problems = extract.to_native(routes[0], ck, source="x", url="https://x.example", language="fr")
    if not problems:
        validate("native-record", rec)
    return rec, problems, ck


def score(expected, rec):
    spec = importlib.util.spec_from_file_location("descent_places", agents.load("descent")["dir"] / "scorer.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.score({"stated": None, "section": None, "validated": True, **expected}, {"records": [rec]})


WAY_IN = {"value": "3 rappels", "quote": IN, "where": "approach", "abseil_count": w(3, IN), "rope_length": q(50, IN, "mètres"),
          "abseils": [{"number": n, "quote": IN, "length": q(v, "(30 m, 20 m, puis 50 m)"), "anchor": None} for n, v in ((1, 30), (2, 20), (3, 50))]}


def test_abseils_to_reach_the_start_keep_their_numbers_and_never_reach_the_descent():
    rec, problems, _ = native("Des trous", descent(text="Reprendre le chemin de l'aller."), [WAY_IN])
    a = rec["abseils_on_route"][0]
    assert not problems and a["where"] == "approach" and a["abseil_count"]["value"] == 3
    assert [x["length"]["value"]["value"] for x in a["abseils"]] == [30, 20, 50]
    assert rec["descent"]["abseil_count"] is None and rec["descent"]["abseils"] == []
    rows = normalise.way_numbers(a)
    assert {"what": "where", "value": "on the approach, to reach the start", "unit": None, "quote": IN} in rows
    gold = {"route": "Des trous", "approach_abseils": {"abseil_count": 3, "rope_length_m": 50, "abseils": {"1": 30, "2": 20, "3": 50}}}
    s = score(gold, rec)
    assert s["other_facts"] == 1.0 and s["no_invented"] == 1.0 and not s["hard_fail"]
    gold["approach_abseils"]["abseils"]["3"] = 40
    assert score(gold, rec)["hard_fail"]


def test_a_wrong_number_on_the_way_in_drops_the_numbers_and_keeps_the_words():
    rec, _, ck = native("Des trous", None, [{**WAY_IN, "abseil_count": w(4, IN)}])
    a = rec["abseils_on_route"][0]
    assert a["value"] == "3 rappels" and "abseils" not in a and "rope_length" not in a and "abseil_count" not in a and ck.notes


def test_abseils_down_a_neighbouring_route_are_the_descent_and_name_it():
    d = descent(methods=[w("5 abseils on the Jean Aubert route", ASPIC)], abseil_count=w(5, ASPIC), down_route=w("Jean Aubert route", ASPIC))
    rec, problems, _ = native("Aspic", d)
    assert not problems and rec["descent"]["down_route"]["value"] == "Jean Aubert route" and rec["descent"]["abseil_count"]["value"] == 5
    f = normalise._fields(rec)
    assert f["descent.down_route.1"][0] == "stated" and verify.is_safety("descent.down_route.1")
    s = score({"route": "Aspic", "abseil_count": 5, "down_route": "Jean Aubert"}, rec)
    assert s["numbers"] == 1.0 and s["other_facts"] == 1.0 and not s["hard_fail"]
    bad, problems, _ = native("Aspic", {**d, "down_route": w("Jean Robert", ASPIC)})
    assert problems and bad["descent"] is None                 # not the page's words: the descent rule


def test_a_length_tied_to_no_abseil_stands_beside_two_ways_down_and_is_never_numbered():
    line = "10 cintas exprés, rápel de 30 m"
    d = descent(methods=[w("Rapelando en la misma vía", "Rapelando en la misma vía"), w("bajar caminando", "también se puede bajar caminando")],
                abseil_lengths=[q(30, line)])
    rec, problems, _ = native("Pilar", d)
    assert not problems and rec["descent"]["abseils"] == [] and rec["descent"]["abseil_count"] is None
    assert rec["descent"]["abseil_lengths"][0]["value"] == {"value": 30, "unit": "m"}
    kind, f = normalise._fields(rec)["descent.abseil_lengths.1"]
    c = normalise._candidate("k", "descent.abseil_lengths.1", kind, f, "es", {})
    assert kind == "stated" and c["value"] == 30                # per source, never compared with another's
    s = score({"route": "Pilar", "other_lengths": [30]}, rec)
    assert s["other_facts"] == 1.0 and s["no_invented"] == 1.0 and not s["hard_fail"]
    assert score({"route": "Pilar", "other_lengths": []}, rec)["hard_fail"]
    assert "other_facts" not in score({"route": "Pilar"}, rec)   # a person said nothing about it: not judged


def test_every_new_fact_has_a_meaning_for_the_safety_check():
    from research.stages import audit
    recs = [native("Des trous", None, [WAY_IN])[0],
            native("Aspic", descent(down_route=w("Jean Aubert route", ASPIC)))[0],
            native("Pilar", descent(abseil_lengths=[q(30, "rápel de 30 m")]))[0]]
    for rec in recs:
        for path, f in audit.fields_of(rec):
            assert audit.meaning(path, f)[0], path
    for field in ("descent.down_route.1", "descent.abseil_lengths.1"):
        assert audit.meaning(verify.path_for_meaning(field, None, ""), {})[0], field
    for sub in ("abseil_count", "rope_length", "abseils[1].length"):
        assert audit.meaning(verify.path_for_meaning("abseils_on_route.1", None, sub), {})[0], sub


def test_the_abseils_in_are_not_counted_with_the_abseils_down():
    v = lambda n: {"number": n, "shown": str(n)}                                          # noqa: E731
    row = lambda i, t, n: {"id": i, "target": t, "field": t, "pitch": None, "label": i, "values": [v(n)]}      # noqa: E731
    rows = [row("abseils_on_route.1/abseil_count", "abseils_on_route.1", 2), row("abseils_on_route.1/abseils[1].length", "abseils_on_route.1", 45),
            row("abseils_on_route.1/abseils[2].length", "abseils_on_route.1", 20), row("descent.abseil_count", "descent.abseil_count", 1),
            row("descent.abseil.1.length", "descent.abseil.1.length", 25)]
    assert not [a for a in verify.alarms(rows, {}) if "abseil count" in a["text"]]
    rows[0]["values"] = [v(3)]
    assert [a for a in verify.alarms(rows, {}) if "(3) differs from the abseils listed (2)" in a["text"]]


def test_a_persons_label_keeps_only_what_they_gave():
    gold_topics.save({"id": "x", "descent": {"stated": True, "confirmed": True, "approach_abseils": {"abseil_count": 2, "abseils": {"1": 45, "2": 20}},
                                             "other_lengths": ["30"]}})
    d = gold_topics.read_labels()["x"]["descent"]
    assert d["approach_abseils"] == {"abseil_count": 2, "rope_length_m": None, "abseils": {"1": 45, "2": 20}} and d["other_lengths"] == [30]
    assert "down_route" not in d

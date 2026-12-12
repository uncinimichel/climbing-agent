"""The multi-pitch.com fields the record had no place for (Michel 2026-12-12: "Everything, you
fill the rest"): flags, compass face, approach difficulty, British grade parts, guidebooks,
references. Filled only from a page's words with the quote, or a person's entry. Made-up data."""
import importlib.util
from pathlib import Path

import pytest

from research import conditions as K
from research.core.actions import ActionError
from research.export import multipitch as mp
from research.stages import extract, normalise, review, topics
from research.tests.test_export_multipitch import HUMAN, NAT, cf, record, val

PAGE = ("Non-tidal at the base. The crux is polished. Reached by boat from the harbour. "
        "Usually dry. Easy approach. Orientación Sur. Seeps after rain.")


def checker():
    return extract.Checker(PAGE, "research/x/capture/a.html")


def flag(code, stated, value, quote=None):
    return {"flag": code, "stated": stated, "value": value, "quote": quote or value}


# -- the words catalogue ---------------------------------------------------------------------

def test_flag_words_come_from_the_vocabulary_and_traverse_and_boat_wait_for_a_person():
    assert set(K.FLAGS) == set(K.FLAG_AGENT) and set(K.FLAGS) <= set(K.HAZARDS) | set(K.PROPOSED_FLAG_WORDS)
    assert K.flag_tag("tidal", "accessible at low tide") == {"value": "tidal", "by": "keyword", "keyword": "low tide"}
    assert K.flag_tag("boat", "reached by boat")["proposed"] is True
    assert K.flag_tag("loose", "solid rock throughout") is None
    assert K.says_not("non-tidal") and K.says_not("sin roca suelta") and not K.says_not("low tide only")
    assert K.negated_word("tidal", "non-tidal") and not K.negated_word("polished", "the crux is polished")


# -- the reading check ------------------------------------------------------------------------

def test_a_stated_yes_and_a_stated_no_stand_with_their_quote():
    ck = checker()
    got = ck.flags([flag("polished", "yes", "The crux is polished"), flag("tidal", "no", "Non-tidal", "Non-tidal at the base.")], "R")
    assert [(f["flag"], f["stated"], f["tag"]["keyword"]) for f in got] == [("polished", "yes", "polished"), ("tidal", "no", "tidal")]
    assert got[1]["evidence"] == [{"capture": "research/x/capture/a.html", "quote": "Non-tidal at the base."}]


def test_no_without_a_negation_and_a_negated_yes_are_dropped():
    ck = checker()
    assert ck.flags([flag("seepage", "no", "Usually dry")], "R") == []                 # no catalogue word: dropped
    assert ck.flags([flag("tidal", "yes", "Non-tidal", "Non-tidal at the base.")], "R") == []
    assert ck.flags([flag("polished", "no", "The crux is polished")], "R") == []        # a no needs a negation
    assert ck.flags([flag("loose", "yes", "loose rock", "Loose rock everywhere.")], "R") == []   # not on the page
    assert ck.flags([flag("windy", "yes", "Easy approach")], "R") == []                 # not a flag
    assert len(ck.notes) == 5


def test_a_word_waiting_for_a_person_is_kept_and_marked():
    got = checker().flags([flag("boat", "yes", "Reached by boat", "Reached by boat from the harbour.")], "R")
    assert got[0]["tag"] == {"value": "boat", "by": "keyword", "keyword": "by boat", "proposed": True}


def test_the_approach_difficulty_is_the_pages_words():
    sec = checker().section({"text": None, "time": None, "steps": [], "pictures": [], "map_features": [],
                             "difficulty": {"value": "Easy", "quote": "Easy approach."}}, "R approach")
    assert sec["difficulty"]["value"] == "Easy" and sec["difficulty"]["evidence"][0]["quote"] == "Easy approach."
    assert checker().section({"text": None, "time": None, "steps": [], "pictures": [], "map_features": [],
                              "difficulty": {"value": "Hard", "quote": "Hard approach."}}, "R") is None


def test_two_agents_flags_are_joined_never_replaced():
    a = {"routes": [{"name": "Via X", "name_quote": "Via X", "conditions": None, "flags": [flag("tidal", "no", "Non-tidal")]}]}
    b = {"routes": [{"name": "Via X", "name_quote": "Via X", "approach": None, "parking": None,
                     "flags": [flag("boat", "yes", "Reached by boat")]}]}
    routes, _ = topics.join({"conditions": a, "approach": b})
    assert sorted(f["flag"] for f in routes[0]["flags"]) == ["boat", "tidal"]


def test_a_stated_flag_becomes_its_own_draft_field_with_its_flag():
    native = {"flags": [{"value": "Non-tidal", "as_written": "Non-tidal", "flag": "tidal", "stated": "no",
                         "evidence": [{"capture": "c", "quote": "Non-tidal"}],
                         "tag": {"value": "tidal", "by": "keyword", "keyword": "tidal"}}],
              "approach": {"text": None, "steps": [], "pictures": [], "map_features": [],
                           "difficulty": {"value": "Easy", "as_written": "Easy", "evidence": [{"capture": "c", "quote": "Easy"}]}}}
    fields = normalise._fields(native)
    assert fields["flags.1"][0] == "stated" and fields["approach.difficulty.1"][0] == "stated"
    c = normalise._candidate("k", "flags.1", "stated", fields["flags.1"][1], "en", {})
    assert c["flag"] == {"code": "tidal", "stated": "no", "keyword": "tidal", "proposed": False}


# -- the converter ----------------------------------------------------------------------------

def flag_val(words, code, stated, keyword=None, proposed=False):
    v = val(words)
    v["flag"] = {"code": code, "stated": stated, "keyword": keyword if keyword is not None else code, "proposed": proposed}
    return v


def mine(value):
    return {"value": value, "attribution": {"kind": "curator", "record": None, "evidence": [], "actor": HUMAN}}


def cd(fields, **kw):
    return mp.convert(record(fields), **kw)["climbData"]


def test_face_only_through_the_table_of_printed_words():
    es = {NAT: {"url": "https://example.org/v", "language": "es"}}
    assert cd({"conditions.aspect.1": cf(val("South", original="Sur"))}, pages=es)["face"]["value"] == "S"
    assert cd({"conditions.aspect.1": cf(val("NW", original="NO"))}, pages=es)["face"]["value"] == "NW"
    assert cd({"conditions.aspect.1": cf(val("NO", original="NO"))})["face"]["value"] is None   # es north-west, de north-east
    got = cd({"conditions.aspect.1": cf(val("SE, S", original="SE, S"))})["face"]
    assert got["value"] is None and "not in the table" in got["note"] and got["values"][0]["text"] == "SE, S"
    got = cd({"conditions.aspect.1": cf(val("S")), "conditions.aspect.2": cf(val("SE"))}, pages={NAT: {"language": "en"}})["face"]
    assert got["value"] is None and "differ" in got["note"]
    # a translation is never read as printed words
    assert cd({"conditions.aspect.1": cf(val("South"))}, pages=es)["face"]["value"] is None
    assert cd({})["face"] is None


def test_approach_difficulty_only_through_the_table():
    en = {NAT: {"language": "en"}}
    got = cd({"approach.difficulty.1": cf(val("easy"))}, pages=en)
    assert got["approachDifficulty"]["value"] == 1 and got["approachDifficulty"]["values"][0]["level"] == "easy"
    long = cd({"approach.difficulty.1": cf(val("a long and tiring slog"))}, pages=en)["approachDifficulty"]
    assert long["value"] is None and long["values"][0]["text"] == "a long and tiring slog"


def test_flags_yes_no_silence_and_a_word_that_waits():
    got = cd({"flags.1": cf(flag_val("tidal at the base", "tidal", "yes")),
              "flags.2": cf(flag_val("never seeps", "seepage", "no")),
              "flags.3": cf(flag_val("reached by boat", "boat", "yes", "by boat", proposed=True))})
    assert got["tidal"]["value"] is True and got["seepage"]["value"] is False
    assert got["boat"]["value"] is None and "waits for a person" in got["boat"]["note"]
    assert got["loose"] is None and got["polished"] is None                  # silence: not stated, never no
    both = cd({"flags.1": cf(flag_val("tidal", "tidal", "yes")), "flags.2": cf(flag_val("non-tidal", "tidal", "no"))})
    assert both["tidal"]["value"] is None and "differ" in both["tidal"]["note"]


def test_a_persons_entry_comes_first_and_is_marked():
    got = cd({"flags.1": cf(flag_val("tidal", "tidal", "yes")), "site.tidal": cf(mine("no")), "site.face": cf(mine("NE")),
              "site.approachDifficulty": cf(mine("involved"))})
    assert got["tidal"]["value"] is False and got["tidal"]["values"][0]["source"]["kind"] == "curator"
    assert got["face"]["value"] == "NE" and got["approachDifficulty"]["value"] == 3


def test_abseil_from_the_descent_the_record_holds():
    assert cd({"descent.abseil_count": cf(val(3))})["abseil"]["value"] is True
    assert cd({"abseils_on_route.1": cf(val("abseil into the gully"))})["abseil"]["value"] is True
    assert cd({"descent.abseil_count": cf(val(0))})["abseil"] is None        # never a no worked out from a count
    assert cd({"site.abseil": cf(mine("no"))})["abseil"]["value"] is False


def grade_val(original, parts):
    base = {"free": [], "obligatory": None, "aid": None, "alpine": None, "british_adjectival": None, "commitment": None,
            "objective_danger": None, "equipment": None, "exposure": None, "other": [], "unassigned": []}
    return val({"value": original, "system": None, "original": original, "parts": {**base, **parts}})


def test_british_split_only_when_printed_with_both_parts():
    got = cd({"grade": cf(grade_val("HVS 5a", {"british_adjectival": "HVS", "free": [{"value": "5a", "system": "uk_technical"}]}))})
    assert got["tradGrade"]["value"] == "HVS" and got["techGrade"]["value"] == "5a"
    adj_only = cd({"grade": cf(grade_val("HVS", {"british_adjectival": "HVS"}))})
    assert adj_only["tradGrade"] is None and adj_only["techGrade"] is None
    french = cd({"grade": cf(grade_val("6a+", {"free": [{"value": "6a+", "system": "french"}], "exposure": "E1"}))})
    assert french["tradGrade"] is None and french["techGrade"] is None
    many = val({"value": "5.10b", "system": "YDS", "original": "5.10b 6a+ VII- E2 5b",
                "parts": {"free": [{"value": "5.10b", "system": "yds"}, {"value": "5b", "system": "uk_technical"}],
                          "british_adjectival": "E2"}})
    assert cd({"grade": cf(many)})["tradGrade"] is None          # a site's line in many systems is not the route's grade
    assert cd({})["dataGrade"] is None and "conversion" in mp.NO_PLACE["dataGrade"]


def test_guidebooks_and_references_as_recorded():
    pages = {NAT: {"url": "https://example.org/via-prova", "language": "it"}}
    got = cd({"name": cf(val("Via Prova")), "site.guideBooks": cf(mine({"title": "A Made Up Guide", "year": "2019"})),
              "site.references": cf(mine({"site": "made.example", "url": None}))},
             pages=pages, guide_books=[{"title": "Another Made Up Guide (2021)", "isbn": None, "lead": "B-1"}])
    assert [(b["title"], b["year"], b["isbn"]) for b in got["guideBooks"]] == [("A Made Up Guide", "2019", None),
                                                                               ("Another Made Up Guide (2021)", None, None)]
    assert "not checked to cover this route" in got["guideBooks"][1]["from"]
    assert got["references"][0] == {"site": "example.org", "url": "https://example.org/via-prova", "record": NAT,
                                    "values": 1, "from": "the pages the values came from"}
    assert got["references"][1]["site"] == "made.example" and "entered by" in got["references"][1]["from"]


def test_every_empty_website_field_says_why():
    out = mp.convert(record({}))
    web = out["empty"]["website"]
    assert web["tidal"] == "not stated" and web["face"] == "not stated" and "guideBooks" in web and "references" in web
    assert set(mp.NO_PLACE) == {"dataGrade", "incline", "weatherData", "timeZone", "mapImg", "topoData"}


# -- review: a person's own value ---------------------------------------------------------------

def test_site_field_values_are_checked():
    for field, bad in (("site.face", "South"), ("site.tidal", "maybe"), ("site.approachDifficulty", "hard"),
                       ("site.guideBooks", {"author": "X"}), ("site.references", {}), ("site.tradGrade", " ")):
        with pytest.raises(ActionError):
            review.check_site_value(field, "type", bad, None)
    review.check_site_value("site.face", "type", "SW", None)
    review.check_site_value("site.tidal", "type", "no", None)
    empty = review.site_field({"fields": {}}, "site.face", None, "type")
    assert empty == {"candidates": [], "best": None, "agree": 0, "disputed": False}
    with pytest.raises(ActionError, match="choice=type"):
        review.site_field({"fields": {}}, "site.face", None, "accept")
    with pytest.raises(ActionError, match="route"):
        review.site_field({"fields": {}}, "site.face", 2, "type")


# -- scorers: new fields scored only when gold has them ----------------------------------------

def _scorer(agent):
    p = Path(__file__).resolve().parents[1] / "agents" / agent / "scorer.py"
    spec = importlib.util.spec_from_file_location(f"{agent}_scorer_t", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.score


def test_scorers_ignore_flags_without_gold_and_score_them_with_it():
    rec = {"name": {"value": "Via X"}, "conditions": None,
           "flags": [{"flag": "tidal", "stated": "no"}], "approach": {"difficulty": {"value": "Easy"}}}
    cond = _scorer("conditions")
    assert "flags_right" not in cond({"route": "Via X"}, {"records": [rec]})
    assert cond({"route": "Via X", "flags": {"tidal": "no"}}, {"records": [rec]})["flags_right"] == 1.0
    bad = cond({"route": "Via X", "flags": {}}, {"records": [rec]})
    assert bad["flags_right"] == 0.0 and bad["hard_fail"] is True
    appr = _scorer("approach")
    assert "difficulty" not in appr({"route": "Via X"}, {"records": [rec]})
    assert appr({"route": "Via X", "difficulty": "easy"}, {"records": [rec]})["difficulty"] == 1.0
    assert appr({"route": "Via X", "boat": None}, {"records": [rec]})["boat_flag"] == 1.0

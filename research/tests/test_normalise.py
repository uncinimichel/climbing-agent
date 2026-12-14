
import pytest

from research import grades
from research.core import actions, store
from research.core.schemas import validate
from research.stages import match, normalise
from research.tests.conftest import AGENT, HUMAN
from research.tests.test_match import F, RID, fake_agent, out, put, rec

ADJECTIVAL = {"M", "D", "VD", "HVD", "S", "HS", "MVS", "VS", "HVS"} | {f"E{n}" for n in range(1, 12)}


# ------------------------------------------------------------ the ladder

@pytest.mark.parametrize("table", ["uiaa", "french", "yds", "uk_technical", "uk_adjectival_typical", "ewbank"])
def test_ladder_tables_are_monotonic(table):
    tab = grades.ladder()["free"][table]
    if table == "yds":
        tab = {k: v for k, v in tab.items() if k[-1] in "abcd" or k in {f"5.{n}" for n in range(10)}}
    if table == "french":
        tab = {k: v for k, v in tab.items() if len(k) > 1 and k[1] in "abc"}
    vals = list(tab.values())
    assert vals == sorted(vals) and len(set(vals)) == len(vals), table


# rows of the published comparison tables (grades_ladder.json "sources"): one difficulty per row
TABLE_ROWS = [  # (yds, british technical, british adjectival, french, uiaa, ewbank)
    ("5.4", None, "VD", "4a", "IV", "10"),
    ("5.6", "4b", "HS", "4c", "V", "13"),
    ("5.7", "4c", "VS", "5a", "V+", None),
    ("5.8", None, "HVS", "5b", "VI-", "16"),
    ("5.9", "5a", None, "5c", "VI", "17"),
    ("5.10a", None, "E1", "6a", "VI+", "18"),
    ("5.10b", "5b", None, "6a+", "VII-", "19"),
    ("5.10c", None, "E2", "6b", "VII", "20"),
    ("5.10d", "5c", None, "6b+", "VII+", None),
    ("5.11d", None, None, "7a", "VIII", None),
    ("5.12a", None, "E5", "7a+", "VIII+", "24"),
    ("5.12c", None, "E6", "7b+", "IX-", "26"),
    ("5.12d", None, None, "7c", "IX", "27"),
    ("5.13a", "6c", None, "7c+", "IX+", "28"),
    ("5.13d", None, "E8", "8b", "X", "31"),
    ("5.14d", None, "E10", "9a", "XI+", "35"),
    ("5.15d", None, None, "9c", "XII+", "39"),
]


@pytest.mark.parametrize("row", TABLE_ROWS, ids=[r[0] for r in TABLE_ROWS])
def test_ladder_matches_the_published_tables_row_by_row(row):
    yds, tech, adj, french, uiaa, ewbank = row
    p = grades.position
    want = p(uiaa, "uiaa")
    assert p(yds, "yds") == p(french, "french") == want
    if tech:
        assert p(tech, "uk_technical") == want
    if adj:
        assert p(adj, "uk_adjectival") == want
    if ewbank:
        assert p(ewbank, "ewbank") == want


def test_ladder_cross_system_agreement():
    p = grades.position
    assert p("VI+", "uiaa") == p("6a", "french") == p("5.10a", "yds") == p("18", "ewbank")
    assert p("VI", "uiaa") != p("6a", "french")                          # 6a is VI+, a third harder than VI
    assert abs(p("VII", "UIAA") - p("6b", "FS")) < 0.01
    assert p("E1 5b", "uk_adjectival_tech") == p("5b", "uk_technical")   # technical part wins


def test_systems_stay_distinct_a_roman_numeral_is_never_read_as_a_figure():
    p = grades.position
    assert p("V+", "uiaa") == 5.33
    assert p("V+", "french") is None and p("V", "french") is None        # a French-style roman grade: not placed
    assert p("5+", "french") != p("V+", "uiaa")                          # V is not 5
    assert p("V+/6a", "french") == p("6a", "french")                     # only the part its own table knows
    assert p("5c", "french") != p("5c", "uk_technical")                  # the same symbol, two difficulties
    assert p("6a", "french") < p("6a", "uk_technical")


def test_ladder_round_trip_british_technical():
    for g, pos in grades.ladder()["free"]["uk_technical"].items():
        assert grades.british_tech_equivalent(pos) == g + grades.APPROX
        assert grades.position(g, "uk_technical") == pos


def test_no_adjectival_invented():
    for table in ("uiaa", "french", "yds", "ewbank"):
        for g in grades.ladder()["free"][table]:
            eq = grades.british_tech_equivalent(grades.position(g, table))
            assert eq.endswith("(approx.)")
            assert eq.split()[0] not in ADJECTIVAL


def test_ranges_aid_and_unknowns():
    assert grades.position("6a+/6b", "french") == round((6.67 + 7.0) / 2, 2)
    assert grades.position("V+ A0", "uiaa") == grades.position("V+", "uiaa")
    assert grades.position("A2+", "aid") is None and grades.aid_position("6b/A2+") == 2.5
    assert grades.position("5c", None) is None            # French or British? never guessed
    assert grades.position("TD", "alpine") is None        # overall grade, not difficulty
    assert grades.position("VI-", None) is None            # roman with no system named: UIAA or French-style? not placed
    assert grades.position("VI-", "uiaa") == 5.67
    assert grades.british_tech_equivalent(None) is None


# ------------------------------------------------------------ translation check

def test_translation_number_and_grade_check():
    ok = normalise.check_translation("Calata in doppia da 25 m, poi 2 tiri di V+ e A0.",
                                     "Abseil 25 m, then 2 pitches of V+ and A0.")
    assert ok == []
    assert normalise.check_translation("Due doppie da 30 m", "Two abseils of 25 m") == ["30"]
    assert normalise.check_translation("passo di VI-, 6a+", "a VI move, 6a") == ["6a+", "VI-"]
    assert normalise.check_translation("corda da 2x50", "50 m ropes") == ["2"]
    assert normalise.check_translation("I tiri sono belli", "The pitches are nice") == []


# ------------------------------------------------------------ normalise.run

def descent(text, n_abseils=None, length=None):
    return {"method": F("abseil", "calata"), "text": F(text), "steps": [],
            "abseil_count": F(n_abseils) if n_abseils else None, "abseils": [],
            "rope_length": F({"value": length, "unit": "m"}, f"{length} m") if length else None,
            "pictures": [], "map_features": []}


def fake_translate(bad_ids=()):
    table = {"Calata in doppia da 25 m dalla sosta": "Abseil 25 m from the belay",
             "Abseilen 30 m vom Stand": "Abseil 30 m from the belay",
             "Bella via di VI": "Beautiful route of VI",
             "Schöne Route": "Nice route",
             "Primo tiro 40 m": "First pitch 40 m"}

    def tr(language, fields):
        tr.calls.append(language)
        return {f["id"]: ("Abseil 20 m" if f["id"] in bad_ids else table.get(f["text"], f["text"])) for f in fields}
    tr.calls = []
    return tr


def _setup(monkeypatch, translate):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID})
    pitch = {"number": 1, "length": F({"value": 40, "unit": "m"}, "40 m"),
             "grade": F({"value": "VI", "system": "uiaa"}, "VI"), "description": F("Primo tiro 40 m"), "pictures": []}
    keys = [put(rec("c2c", "Spigolo Giallo", grade="VI", length=350, pitches=12, description="Bella via di VI",
                    descent=descent("Calata in doppia da 25 m dalla sosta", 3, 50), pitch_list=[pitch])),
            put(rec("thecrag", "Gelbe Kante", grade="5c", system="french", length=1100, pitches=12, lang="de",
                    description="Schöne Route", descent=descent("Abseilen 30 m vom Stand", 4, 50))),
            put(rec("ukc", "Via Cassin", crag="Cima Ovest", grade="VII", lang="en", length=500))]
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("same", 0.93)))
    monkeypatch.setattr(normalise, "TRANSLATE", translate)
    actions.dispatch("match.run", AGENT, research_id=RID)
    return keys


def test_only_confirmed_groups_and_singles_are_drafted(monkeypatch):
    _setup(monkeypatch, fake_translate())
    r = actions.dispatch("normalise.run", AGENT, research_id=RID)
    assert [k.split("/draft/")[1] for k in r["drafts"]] == ["cima-ovest/via-cassin.json"]   # proposed: not yet
    gid = actions.dispatch("match.list", AGENT, research_id=RID, state="proposed")["groups"][0]["id"]
    actions.dispatch("match.confirm", HUMAN, research_id=RID, group_id=gid)
    r = actions.dispatch("normalise.run", AGENT, research_id=RID)
    assert len(r["drafts"]) == 2
    listed = actions.dispatch("draft.get", AGENT, research_id=RID)["drafts"]
    assert sorted(listed) == sorted(r["drafts"])


def test_a_running_normalise_says_what_it_is_doing_and_stops_saying_it_when_it_ends(monkeypatch):
    """research.status "now" holds the step while drafts are written (read at each draft check
    and inside the translation call), and nothing once the run has ended, also when it failed."""
    tr = fake_translate()
    _setup(monkeypatch, tr)
    gid = actions.dispatch("match.list", AGENT, research_id=RID, state="proposed")["groups"][0]["id"]
    actions.dispatch("match.confirm", HUMAN, research_id=RID, group_id=gid)
    now = lambda: actions.dispatch("research.status", AGENT, research_id=RID)["now"].get("normalise")  # noqa: E731
    seen, real_validate = [], normalise.validate

    def translate_and_look(language, fields):
        seen.append(("translate", now()))
        return tr(language, fields)

    def validate_and_look(name, doc):
        seen.append(("draft", now()))
        return real_validate(name, doc)
    monkeypatch.setattr(normalise, "TRANSLATE", translate_and_look)
    monkeypatch.setattr(normalise, "validate", validate_and_look)
    actions.dispatch("normalise.run", AGENT, research_id=RID)
    drafts = [s for w, s in seen if w == "draft"]
    assert [s["step"] for s in drafts] == ["Writing drafts"] * 2
    assert sorted((s["done"], s["total"]) for s in drafts) == [(0, 2), (1, 2)]
    assert {s["detail"] for s in drafts} >= {"Via Cassin"}
    translating = [s for w, s in seen if w == "translate"]
    assert translating and all(s["step"] == "Translating" and s["total"] == 2 for s in translating)
    assert {s["detail"] for s in translating} == {"Spigolo Giallo: Italian into English",
                                                    "Spigolo Giallo: German into English"}
    assert actions.dispatch("research.status", AGENT, research_id=RID)["now"] == {}

    def broken(name, doc):
        raise KeyboardInterrupt
    monkeypatch.setattr(normalise, "validate", broken)
    with pytest.raises(KeyboardInterrupt):
        actions.dispatch("normalise.run", AGENT, research_id=RID)
    assert actions.dispatch("research.status", AGENT, research_id=RID)["now"] == {}


def _confirmed_draft(monkeypatch, translate):
    keys = _setup(monkeypatch, translate)
    gid = actions.dispatch("match.list", AGENT, research_id=RID, state="proposed")["groups"][0]["id"]
    actions.dispatch("match.confirm", HUMAN, research_id=RID, group_id=gid)
    r = actions.dispatch("normalise.run", AGENT, research_id=RID)
    key = next(k for k in r["drafts"] if "cima-grande" in k)
    return keys, store.read_json(key), r


def test_draft_fields_side_by_side(monkeypatch):
    keys, d, _ = _confirmed_draft(monkeypatch, fake_translate())
    validate("draft", d)
    assert d["lineage"]["derived_from"][1:] == sorted(keys[:2])
    g = d["fields"]["grade"]
    assert [c["original"]["value"] for c in g["candidates"]] == [{"value": "VI", "system": "uiaa"},
                                                                 {"value": "5c", "system": "french"}]
    assert g["agree"] == 2 and not g["disputed"] and g["best"] == 0
    assert all(c["approx_uk_tech"] == "5a (approx.)" for c in g["candidates"])
    ln = d["fields"]["length"]
    assert [c["value"] for c in ln["candidates"]] == [350, 1100] and ln["disputed"] and ln["best"] is None
    assert d["fields"]["pitch_count"]["agree"] == 2 and d["fields"]["pitch_count"]["best"] == 0
    desc = d["fields"]["description"]["candidates"]
    assert desc[0]["english"] == "Beautiful route of VI" and desc[0]["value"] == "Beautiful route of VI"
    assert desc[0]["original"]["value"] == "Bella via di VI"
    assert d["pitches"][0]["number"] == 1
    p1 = d["pitches"][0]["fields"]
    assert p1["length"]["candidates"][0]["value"] == 40 and p1["description"]["candidates"][0]["english"] == "First pitch 40 m"


def test_descent_never_suggested_original_first(monkeypatch):
    _, d, _ = _confirmed_draft(monkeypatch, fake_translate())
    descent_fields = {k: v for k, v in d["fields"].items() if k.startswith("descent")}
    assert set(descent_fields) >= {"descent.method", "descent.text", "descent.abseil_count", "descent.rope_length"}
    for fid, f in descent_fields.items():
        assert f["best"] is None, fid
    assert d["fields"]["descent.rope_length"]["agree"] == 2   # agreement is still counted
    t = d["fields"]["descent.text"]["candidates"][0]
    assert t["value"] == t["original"]["value"] == "Calata in doppia da 25 m dalla sosta"
    assert t["english"] == "Abseil 25 m from the belay" and "reading aid" in t["english_note"]


def test_numeric_mismatch_discards_translation(monkeypatch):
    _, d, r = _confirmed_draft(monkeypatch, fake_translate(bad_ids={"descent.text", "description"}))
    t = d["fields"]["descent.text"]["candidates"][0]
    assert t["english"] is None and t["english_note"].startswith("translation discarded")
    assert t["value"] == "Calata in doppia da 25 m dalla sosta"
    desc = d["fields"]["description"]["candidates"][0]
    assert desc["english"] is None and desc["value"] == "Bella via di VI"   # 'VI' missing from 'Abseil 20 m'
    assert r["translations_discarded"] >= 3


def test_translation_failure_keeps_originals(monkeypatch):
    def broken(language, fields):
        raise RuntimeError("model down")
    _, d, _ = _confirmed_draft(monkeypatch, broken)
    c = d["fields"]["description"]["candidates"][0]
    assert c["english"] is None and c["value"] == "Bella via di VI" and "failed" in c["english_note"]


def test_translation_agent_config():
    from research.core import agents
    a = agents.load("translation")
    assert a["config"]["model"] == "haiku" and a["config"]["tools"] == []
    assert "exactly as written" in a["prompt"]


# ------------------------------------------------------------ confirmed crag groups

def _two_crag_names(monkeypatch):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID})
    put(rec("c2c", "Via Comici", crag="Cima Grande", grade="VII", lang="en"))
    put(rec("thecrag", "Via Normale Inventata", crag="Cima Grande", grade="III", lang="en"))
    put(rec("ukc", "Spigolo Finto", crag="Tre Cime di Lavaredo - Cima Grande", grade="IV", lang="en"))
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("different", 0.05)))
    actions.dispatch("match.run", AGENT, research_id=RID)
    return actions.dispatch("match.list", AGENT, research_id=RID, kind="crag")["groups"]


def test_proposed_crag_group_changes_nothing(monkeypatch):
    crags = _two_crag_names(monkeypatch)
    assert [g["state"] for g in crags] == ["proposed"]
    r = actions.dispatch("normalise.run", AGENT, research_id=RID)
    folders = sorted({k.split("/draft/")[1].split("/")[0] for k in r["drafts"]})
    assert folders == ["cima-grande", "tre-cime-di-lavaredo-cima-grande"]
    for k in r["drafts"]:
        d = store.read_json(k)
        assert "crag_group" not in d and "crag_alternates" not in d


def test_confirmed_crag_group_moves_draft_with_its_review_files(monkeypatch):
    from research.core import lineage
    from research.stages import review
    crags = _two_crag_names(monkeypatch)
    actions.dispatch("normalise.run", AGENT, research_id=RID)
    old = dict(research_id=RID, crag="tre-cime-di-lavaredo-cima-grande", route="spigolo-finto")
    actions.dispatch("review.decide", HUMAN, **old, op="field", field="grade", choice="accept")
    actions.dispatch("review.suggest", AGENT, **old, field="name", reasons="only one source", choice="accept")
    old_keys = review.keys(**old)
    dec_before = store.read_json(old_keys["decisions"])

    actions.dispatch("match.confirm", HUMAN, research_id=RID, group_id=crags[0]["id"])   # a human, in the test
    r = actions.dispatch("normalise.run", AGENT, research_id=RID)
    assert sorted(k.split("/draft/")[1] for k in r["drafts"]) == [
        "cima-grande/spigolo-finto.json", "cima-grande/via-comici.json", "cima-grande/via-normale-inventata.json"]
    new = review.keys(RID, "cima-grande", "spigolo-finto")
    d = store.read_json(new["draft"])
    assert d["crag"] == "Cima Grande" and d["crag_alternates"] == ["Tre Cime di Lavaredo - Cima Grande"]
    assert d["crag_group"] == crags[0]["key"] and crags[0]["key"] in d["lineage"]["derived_from"]
    validate("draft", d)
    # the review files moved with it; nothing left behind
    for k in old_keys.values():
        assert not store.exists(k)
    dec = store.read_json(new["decisions"])
    assert dec["fields"] == dec_before["fields"] and dec["version"] == dec_before["version"]
    assert dec["lineage"] == dec_before["lineage"]                      # its own lineage kept
    assert dec["draft"] == new["draft"] and dec["history"][-1]["op"] == "move"
    assert store.read_jsonl(new["suggestions"])
    assert review.load_decisions(RID, "cima-grande", "spigolo-finto")["fields"]["grade"]
    log = store.read_jsonl(f"research/{RID}/draft/_moves.jsonl")
    assert log[0]["from"] == old_keys["draft"] and log[0]["to"] == new["draft"]
    assert lineage.read(new["draft"])["actor"] == AGENT
    assert sorted(normalise.draft_keys(RID)) == sorted(r["drafts"])
    # a second run is quiet: nothing more to move
    assert actions.dispatch("normalise.run", AGENT, research_id=RID)["moved"] == []


def test_move_never_overwrites_review_work_at_the_target(monkeypatch):
    from research.stages import review
    crags = _two_crag_names(monkeypatch)
    actions.dispatch("normalise.run", AGENT, research_id=RID)
    old = dict(research_id=RID, crag="tre-cime-di-lavaredo-cima-grande", route="spigolo-finto")
    actions.dispatch("review.decide", HUMAN, **old, op="field", field="grade", choice="accept")
    store.write_json(review.keys(RID, "cima-grande", "spigolo-finto")["decisions"], {"stray": True})
    actions.dispatch("match.confirm", HUMAN, research_id=RID, group_id=crags[0]["id"])
    r = actions.dispatch("normalise.run", AGENT, research_id=RID)
    assert r["move_conflicts"] and r["moved"] == []
    assert store.exists(review.keys(**old)["decisions"]) and store.exists(review.keys(**old)["draft"])


def _pitch(n, grade):
    return {"number": n, "length": None, "grade": F({"value": grade, "system": "uiaa"}, f"L{n} {grade}"),
            "description": None, "pictures": []}


def test_pitch_count_derived_from_a_complete_list_only(monkeypatch):
    monkeypatch.setattr(normalise, "TRANSLATE", fake_translate())
    listed = rec("ukc", "Via Lista", lang="en", pitch_list=[_pitch(1, "IV"), _pitch(2, "V"), _pitch(3, "IV+")],
                 descent=descent("Abseil from the top", 2, 50))
    stated = rec("c2c", "Via Lista", lang="en", pitches=4, pitch_list=[_pitch(1, "IV")])
    partial = rec("thecrag", "Via Lista", lang="en", pitch_list=[_pitch(4, "VI")])
    recs = {"k/listed.json": listed, "k/stated.json": stated, "k/partial.json": partial}
    d = normalise.build(RID, {"id": "g-abcdef12", "records": list(recs)}, recs, crag_map={})
    validate("draft", d)
    pc = d["fields"]["pitch_count"]
    by = {c["record"]: c for c in pc["candidates"]}
    assert set(by) == {"k/listed.json", "k/stated.json"}            # a partial list gives no count
    got = by["k/listed.json"]
    assert got["value"] == 3 and got["derived"] is True
    assert got["derived_note"] == "counted from the 3 pitches the source lists; the source states no total"
    assert [e["quote"] for e in got["original"]["evidence"]] == ["L1 IV", "L2 V", "L3 IV+"]
    assert by["k/stated.json"]["value"] == 4 and "derived" not in by["k/stated.json"]
    assert pc["disputed"]                                            # stated 4 vs counted 3: for the human
    # descent is never derived: no descent field carries a derived mark
    for fid, f in d["fields"].items():
        if fid.startswith("descent"):
            assert not any(c.get("derived") for c in f["candidates"]), fid
    # the review screen gets the mark
    from research.stages import review
    v = review.candidate_view(0, got)
    assert v["derived"] and v["derived_note"] == got["derived_note"] and len(v["evidence"]) == 3


def test_labels_for_filtering_are_made_by_code_and_say_where_they_came_from():
    def f(v):
        return {"value": v, "as_written": str(v), "evidence": [{"capture": "c", "quote": str(v)}]}
    members = {
        "a": {"source": "blog", "climbing_type": f("vía deportiva de varios largos"), "rock_type": f("caliza"),
              "gear": f("12 cintas"), "length": f({"value": 180, "unit": "m"}), "pitch_count": f(5), "pitches": []},
        "b": {"source": "camptocamp", "climbing_type": f("multi"), "rock_type": f("calcaire"),
              "gear": f("jeu de friends et coinceurs"),
              "protection": {"style": [], "fixed_gear": [], "belays": [f("relais sur deux spits avec chaîne")]},
              "length": f({"value": 220, "unit": "m"}), "pitch_count": None,
              "pitches": [{"number": 1}, {"number": 2}, {"number": 3}, {"number": 4}, {"number": 5}, {"number": 6}]},
        "c": {"source": "guide", "pitches": []},
    }
    lab = normalise.labels(members)
    kinds = {(x["code"], x["record"], x["how"]) for x in lab["kinds"]}
    assert ("sport", "a", "words") in kinds                      # the page's own word
    assert ("trad", "b", "derived") in kinds                     # Michel's rule: it says to bring friends and nuts
    assert next(x for x in lab["kinds"] if x["how"] == "derived")["words"] == ["friends", "coinceurs"]
    assert {(x["code"], x["how"]) for x in lab["forms"]} == {("multi-pitch", "words"), ("multi-pitch", "site value")}
    assert {x["code"] for x in lab["rocks"]} == {"limestone"}
    assert [(x["code"], x["record"]) for x in lab["protection_style"]] == [("mixed", "b")]      # gear to bring and bolts in place
    assert lab["length_m"] == 220 and lab["pitches"] == 6        # the largest stated; a complete pitch list counts
    empty = normalise.labels({"c": members["c"]})
    assert empty["kinds"] == [] and empty["length_m"] is None    # nothing stated: nothing assumed

import json

import pytest

from research.agents.matching import scorer
from research.core import actions, agents, ids, store
from research.core.actions import PermissionDenied
from research.core.schemas import validate
from research.stages import match
from research.tests.conftest import AGENT, HUMAN

RID = "italy/veneto/tre-cime-test-0a0a"


def F(value, quote=None, cap="research/x/capture/a/1.html"):
    return {"value": value, "as_written": str(quote or value), "evidence": [{"capture": cap, "quote": str(quote or value)}]}


def rec(source, name, *, crag="Cima Grande", url=None, grade=None, system="uiaa", length=None, pitches=None,
        fa=None, lang="it", descent=None, description=None, link_up=None, pitch_list=()):
    cap = f"research/{RID}/capture/{source}/{ids.slug(name)}.html"
    r = {"source": source, "source_url": url or f"https://{source}.example/{ids.slug(name)}", "capture": cap,
         "language": lang, "name": F(name), "crag": F(crag) if crag else None, "sector": None,
         "grade": F({"value": grade, "system": system}, grade) if grade else None,
         "length": F({"value": length, "unit": "m"}, f"{length} m") if length else None,
         "pitch_count": F(pitches) if pitches else None, "pitches": list(pitch_list), "gear": None,
         "approach": None, "parking": None, "descent": descent, "access_text": None, "restriction_text": None,
         "first_ascent": F(fa) if fa else None, "description": F(description) if description else None,
         "pictures": []}
    if link_up:
        r["link_up"] = F(link_up, " + ".join(link_up))
    validate("native-record", r)
    return r


def put(r, n=0):
    key = f"research/{RID}/extract/{r['source']}/{ids.slug(r['name']['value'])}-{n}.json"
    store.write_json(key, r)
    return key


def fake_agent(fn):
    """call(prompt, model, tools): reads the records out of the prompt and answers with fn(records)."""
    def call(prompt, model, tools):
        body = prompt.split("## Records", 1)[1].split("```json", 1)[1].split("```", 1)[0]
        call.calls.append(json.loads(body)["records"])
        return json.dumps(fn(json.loads(body)["records"]))
    call.calls = []
    return call


@pytest.fixture
def research(monkeypatch):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID})
    return RID


# ------------------------------------------------------------ names and candidates

@pytest.mark.parametrize("a,b", [
    ("Spigolo Giallo", "Gelbe Kante"),
    ("Via Comici-Dimai", "Comici"),
    ("Voie Cassin", "Via Cassin"),
    ("Spigolo Dibona", "Dibona-Kante"),
    ("Diedro Nord", "Nord Verschneidung"),
    ("Pilastro di Mezzo", "Pfeiler di Mezzo"),
    ("Via Casin", "Cassin"),
    ("Fessura Dülfer", "FESSURA DUELFER"),
])
def test_name_similarity_survives_language(a, b):
    assert match.name_similarity(a, b) >= 0.85


@pytest.mark.parametrize("a,b", [("Spigolo Giallo", "Via Cassin"), ("Comici-Dimai", "Dülfer")])
def test_name_similarity_keeps_different_names_apart(a, b):
    assert match.name_similarity(a, b) < 0.55


def test_candidates_multilingual_and_cross_source_only():
    recs = {"a": rec("c2c", "Spigolo Giallo", grade="VI", length=350, pitches=12),
            "b": rec("thecrag", "Gelbe Kante", grade="6a+", system="french", length=330, pitches=11, lang="de"),
            "c": rec("c2c", "Spigolo Giallo variante", grade="VI"),
            "d": rec("ukc", "Via Comici-Dimai", crag="Cima Grande", grade="VII"),
            "e": rec("thecrag", "Comici", crag="Cima Grande", grade="VI+"),
            "f": rec("thecrag", "Comici", crag="Cima Ovest", grade="VI+")}
    pairs = {(a, b) for a, b, _ in match.candidates(recs)}
    assert ("a", "b") in pairs                     # language
    assert ("d", "e") in pairs                     # shortened first-ascensionist name
    assert not any("f" in p for p in pairs)        # same name, other crag
    assert not any("c" in p for p in pairs)        # a variation pairs only with variations
    assert all(recs[a]["source"] != recs[b]["source"] for a, b in pairs)


def test_linkups_pair_only_with_linkups_of_same_routes():
    recs = {"dib": rec("guide", "Dibona", grade="V+"),
            "dib2": rec("ukc", "Dibona", grade="V+"),
            "esp": rec("ukc", "Spigolo Nord", grade="V+"),
            "blog": rec("blog", "Spigolo Nord", url="https://blog.example/2011/cima-dibona-spigolo-nord.html", grade="V+"),
            "lu1": rec("blog2", "Dibona + Spigolo Nord", grade="V+"),
            "lu2": rec("c2c", "Dibona - Spigolo Nord", link_up=["Dibona", "Spigolo Nord"], grade="V+")}
    assert match.kind(recs["blog"], ["dibona", "arete north"])[0] == "linkup"
    pairs = {frozenset((a, b)) for a, b, _ in match.candidates(recs)}
    assert frozenset(("dib", "dib2")) in pairs
    assert not any("blog" in p and ("esp" in p or "dib" in p or "dib2" in p) for p in pairs)
    assert frozenset(("lu1", "lu2")) in pairs or frozenset(("lu1", "blog")) in pairs


def test_variation_top_pitch_kept_apart():
    recs = {"a": rec("guide", "Preuss", length=134, pitches=5, grade="6a", system="french"),
            "b": rec("ukc", "Preuss", url="https://ukc.example/crags/toix/preuss_tp-1", length=30, pitches=1,
                     grade="6a", system="french")}
    assert match.kind(recs["b"], [])[0] == "variation"
    assert match.candidates(recs) == []


def test_loose_figures_needed_for_weaker_names():
    assert 0.55 <= match.name_similarity("Spigolo Giallo", "Spigolo Nord") < 0.85
    a = rec("x", "Spigolo Giallo", grade="VI", length=200, pitches=6)
    b = rec("y", "Spigolo Nord", grade="VI+", length=220, pitches=7)
    c = rec("y", "Spigolo Nord", grade="IV", length=600, pitches=18)
    assert len(match.candidates({"a": a, "b": b})) == 1      # figures agree: the agent decides
    assert match.candidates({"a": a, "c": c}) == []          # figures far apart: not a candidate
    assert match.name_similarity("Via del Camino", "Kamin") >= 0.85


# ------------------------------------------------------------ routing

def out(verdict, score, exclude=()):
    return {"verdict": verdict, "score": score, "exclude": list(exclude), "reasons": ["r1 and r2: test"]}


def test_route_thresholds():
    assert match.route(out("same", 0.9), 2, 0.85) == ("propose", [0, 1])
    assert match.route(out("same", 0.8), 2, 0.85)[0] == "human"
    assert match.route(out("unsure", 0.5), 2, 0.85)[0] == "human"
    assert match.route(out("different", 0.1), 2, 0.85)[0] == "separate"
    assert match.route(out("different", 0.3), 2, 0.85)[0] == "human"
    assert match.route(out("same", 0.95, ["r3"]), 3, 0.85) == ("propose", [0, 1])
    assert match.route(out("same", 0.95, ["r2"]), 2, 0.85)[0] == "separate"


def _three(research):
    keys = [put(rec("c2c", "Spigolo Giallo", grade="VI", length=350)),
            put(rec("thecrag", "Gelbe Kante", grade="VI", length=350, lang="de")),
            put(rec("ukc", "Via Cassin", crag="Cima Ovest", grade="VII"))]
    return keys


def test_run_threshold_routing_and_nothing_confirmed(research, monkeypatch):
    keys = _three(research)
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("same", 0.93)))
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    assert r["proposed"] == 1 and r["single"] == 1 and r["agent_calls"] == 1 and r["threshold"] == 0.85
    groups = actions.dispatch("match.list", AGENT, research_id=RID)["groups"]
    assert sorted(g["state"] for g in groups) == ["proposed", "single"]
    prop = next(g for g in groups if g["state"] == "proposed")
    assert prop["lineage"]["derived_from"] == sorted(keys[:2]) and prop["score"] == 0.93
    assert prop["decided_by"] is None and prop["proposed_by"] == {"kind": "agent", "name": "matching"}
    for g in groups:
        validate("match-group", {k: v for k, v in g.items() if k != "key"})

    store.write_json(f"research/{RID}/match/config.json", {"threshold": 0.95})
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    assert r["needs_mapping"] == 1 and r["proposed"] == 0
    assert [g["state"] for g in actions.dispatch("match.list", AGENT, research_id=RID, state="needs_mapping")["groups"]] == ["needs_mapping"]


def test_human_only_actions(research, monkeypatch):
    _three(research)
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("same", 0.93)))
    actions.dispatch("match.run", AGENT, research_id=RID)
    gid = actions.dispatch("match.list", AGENT, research_id=RID, state="proposed")["groups"][0]["id"]
    for name, kw in (("match.confirm", {"group_id": gid}), ("match.reject", {"group_id": gid}),
                     ("match.map", {"records": ["a", "b"]})):
        with pytest.raises(PermissionDenied):
            actions.dispatch(name, AGENT, research_id=RID, **kw)
    with pytest.raises(PermissionDenied):  # the stage checks too, not only the table
        match.confirm(AGENT, RID, gid)
    assert store.read_jsonl(match.HUMAN_GOLD) == []


def test_confirm_grows_gold_and_survives_rerun(research, monkeypatch):
    _three(research)
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("same", 0.93)))
    actions.dispatch("match.run", AGENT, research_id=RID)
    gid = actions.dispatch("match.list", AGENT, research_id=RID, state="proposed")["groups"][0]["id"]
    r = actions.dispatch("match.confirm", HUMAN, research_id=RID, group_id=gid)
    g = store.read_json(r["group"])
    assert g["state"] == "confirmed" and g["decided_by"] == HUMAN
    gold = store.read_jsonl(match.HUMAN_GOLD)
    assert len(gold) == 1 and gold[0]["expected"] == {"label": "same", "clusters": [["r1", "r2"]]}
    validate_with_agent_input(gold[0]["input"])
    # re-running does not re-ask about confirmed records, and keeps the decision
    match.CALL.calls.clear()
    actions.dispatch("match.run", AGENT, research_id=RID)
    assert match.CALL.calls == []
    assert store.read_json(r["group"])["state"] == "confirmed"


def validate_with_agent_input(doc):
    from research.core.schemas import validate_with
    validate_with(agents.load("matching")["input_schema"], doc)


def test_reject_removing_the_linkup(research, monkeypatch):
    keys = [put(rec("c2c", "Spigolo Giallo", grade="VI", length=350)),
            put(rec("thecrag", "Gelbe Kante", grade="VI", length=350, lang="de")),
            put(rec("ukc", "Spigolo Giallo", grade="VI", length=340, lang="en"))]
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("same", 0.95)))
    actions.dispatch("match.run", AGENT, research_id=RID)
    gid = actions.dispatch("match.list", AGENT, research_id=RID, state="proposed")["groups"][0]["id"]
    r = actions.dispatch("match.reject", HUMAN, research_id=RID, group_id=gid, remove=keys[2],
                         reason="that is the link-up, not this route")
    assert store.read_json(r["group"])["state"] == "rejected"
    states = sorted(g["state"] for g in actions.dispatch("match.list", HUMAN, research_id=RID)["groups"])
    assert states == ["proposed", "single"]   # the remaining pair still needs a human
    gold = store.read_jsonl(match.HUMAN_GOLD)[-1]
    assert gold["expected"]["label"] == "different"
    refs = {r_["url"]: r_["ref"] for r_ in gold["input"]["records"]}
    assert len(gold["expected"]["clusters"]) == 2 and len(refs) == 3


def test_map_by_hand(research, monkeypatch):
    keys = _three(research)
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("unsure", 0.5)))
    actions.dispatch("match.run", AGENT, research_id=RID)
    assert actions.dispatch("match.list", AGENT, research_id=RID, state="needs_mapping")["groups"]
    r = actions.dispatch("match.map", HUMAN, research_id=RID, records=keys[:2], reason="same line, two languages")
    states = sorted(g["state"] for g in actions.dispatch("match.list", HUMAN, research_id=RID)["groups"])
    assert states == ["manual", "single"]
    assert store.read_json(r["group"])["score"] is None
    assert store.read_jsonl(match.HUMAN_GOLD)[-1]["expected"]["label"] == "same"


# ------------------------------------------------------------ scorer and converter

def test_scorer_strict_wrong_merge_and_missed_merge():
    refs = ["r1", "r2", "r3"]
    linkup = {"label": "different", "refs": refs, "clusters": [["r1", "r2"], ["r3"]], "main": ["r1", "r2"]}
    s = scorer.score(linkup, out("same", 0.9), 0.85)
    assert s["wrong_merge_rate"] == 1.0 and s["no_wrong_merge"] == 0.0 and s["missed_merge_rate"] == 0.0
    s = scorer.score(linkup, out("same", 0.9, ["r3"]), 0.85)
    assert s["wrong_merge_rate"] == 0.0 and s["missed_merge_rate"] == 0.0
    s = scorer.score(linkup, out("unsure", 0.5), 0.85)
    assert s == {"human_share": 1.0, "wrong_merge_rate": 0.0, "no_wrong_merge": 1.0,
                 "missed_merge_rate": 0.0, "no_missed_merge": 1.0}
    unsure = {"label": "unsure", "refs": refs, "clusters": None, "main": None}
    assert scorer.score(unsure, out("same", 0.9), 0.85)["wrong_merge_rate"] == 1.0   # strict
    same = {"label": "same", "refs": refs, "clusters": [refs], "main": refs}
    assert scorer.score(same, out("different", 0.05), 0.85)["missed_merge_rate"] == 1.0
    assert "wrong_merge_rate" not in scorer.score(same, out("same", 0.9), 0.85)


def test_converter_from_private_shape(tmp_path):
    p = tmp_path / "audit"
    p.mkdir()
    src = lambda s, u, g="V", ln=100: {"source": s, "grade": g, "length_m": ln, "pitches": 3, "url": u}
    (p / "match-merged.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"id": "m-1", "kind": "merged", "crag": "C", "sector": None, "name": "A", "names": ["A"], "fa": None,
         "sources": [src("s1", "u1"), src("s2", "u2"), src("s3", "u3-a-b")]},
        {"id": "m-2", "kind": "merged", "crag": "C", "sector": None, "name": "B", "names": ["B"], "fa": None,
         "sources": [src("s1", "u4"), src("s2", "u5")]}]))
    (p / "match-pairs.jsonl").write_text(json.dumps(
        {"id": "p-1", "kind": "pair", "crag": "C", "a": {"name": "D", "sector": None, "fa": None, "sources": [src("s1", "u6")]},
         "b": {"name": "E", "sector": None, "fa": None, "sources": [src("s2", "u7")]}}))
    (p / "match-labels.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"id": "m-1", "label": "wrong_merge", "bad_sources": ["s3:u3-a-b"]},
        {"id": "m-2", "label": "ok", "bad_sources": []},
        {"id": "p-1", "label": "different", "bad_sources": []}]))
    store.append_jsonl(match.HUMAN_GOLD, {"id": "h-1", "input": {"records": []},
                                          "expected": {"label": "same", "clusters": [["r1", "r2"]]}})
    r = scorer.convert(p)
    assert r["items"] == 4 and r["human"] == 1 and r["dev"] + r["test"] == 4
    items = {x["id"]: x for x in store.read_jsonl(scorer.ITEMS)}
    assert items["m-1"]["expected"]["clusters"] == [["r1", "r2"], ["r3"]]
    assert items["p-1"]["expected"]["clusters"] == [["r1"], ["r2"]]
    for x in items.values():
        if x["input"]["records"]:
            validate_with_agent_input(x["input"])
    split = store.read_json(scorer.SPLIT)
    assert set(split["dev"]).isdisjoint(split["test"])
    assert scorer.convert(p)["dev"] == r["dev"]   # fixed split


def test_matching_agent_config():
    cfg = agents.load("matching")["config"]
    assert cfg["model"] == "sonnet" and cfg["tools"] == [] and cfg["pass_marks"]["no_wrong_merge"] >= 0.98
    assert "costa-blanca" not in json.dumps(cfg["gold"])   # gold is built under research-data, never copied here


# ------------------------------------------------------------ current records, gate, limits, crags

def point_rec(r, lon, lat):
    r["approach"] = {"text": None, "steps": [], "pictures": [], "map_features": [
        {"kind": "route_start", "geometry": {"type": "Point", "coordinates": [lon, lat]},
         "evidence": [{"capture": r["capture"], "quote": f"{lat} {lon}"}]}]}
    validate("native-record", r)
    return r


def test_load_records_only_latest_extraction(research):
    base = f"research/{RID}/extract/blog/abcd1234abcd1234"
    old, new = f"{base}/extract-1/spigolo-giallo.json", f"{base}/extract-2/spigolo-giallo.json"
    store.write_json(old, rec("blog", "Spigolo Giallo", grade="VI"))
    store.write_json(new, rec("blog", "Spigolo Giallo", grade="VI+"))
    store.write_json(f"{base}/extract-1/_summary.json", {"records": [old]})
    store.write_json(f"{base}/extract-2/_summary.json", {"records": [new]})
    flat = put(rec("c2c", "Gelbe Kante", grade="VI"))
    assert sorted(match.load_records(RID)) == sorted([new, flat])


def test_gate_closed_refuses_and_ungated_stamps(research, monkeypatch):
    from research.core import gate, lineage
    _three(research)
    store.write_bytes("_evals/matching/2026-12-31-sonnet-test.md", b"# Eval\n\n- status: **fail**\n")
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("same", 0.93)))
    with pytest.raises(gate.GateClosed):
        actions.dispatch("match.run", AGENT, research_id=RID)
    assert match._current(RID) == [] and match.CALL.calls == []
    r = actions.dispatch("match.run", AGENT, research_id=RID, ungated=True)
    assert r["gate"] == "ungated"
    for g in actions.dispatch("match.list", AGENT, research_id=RID)["groups"]:
        judged = g["state"] != "single"
        assert (lineage.read(g["key"]).get("gate") == "ungated") == judged, g["reasons"]


def test_generic_names_need_the_same_crag():
    gr = rec("c2c", "Via Normale", crag="Cima Grande", length=400)
    gp = rec("ukc", "Normalweg", crag="Cima Piccola", length=400)
    g2 = rec("ukc", "Normal Route", crag="Tre Cime di Lavaredo - Cima Grande", length=400)
    nocrag = rec("blog", "Via Normale", crag=None, length=400)
    assert match.is_generic("Via Normale") and match.is_generic("Spigolo Nord") and not match.is_generic("Spigolo Giallo")
    mass = {match.crag_tokens("Tre Cime di Lavaredo")}
    index = match.CragIndex({"a": gr, "b": g2}, mass)
    cmap = match.CragMap(index)
    assert match.candidates({"a": gr, "b": gp}, cmap) == []
    assert match.candidates({"a": gr, "n": nocrag}, cmap) == []
    assert match.candidates({"a": gr, "b": g2}, cmap) == []     # crag variants, not confirmed: no
    confirmed = match.CragMap(index, confirmed=[["Cima Grande", "Tre Cime di Lavaredo - Cima Grande"]])
    assert len(match.candidates({"a": gr, "b": g2}, confirmed)) == 1


def test_no_crag_needs_distinctive_name_and_one_figure():
    a = rec("c2c", "Spigolo Giallo", length=350, pitches=12)
    a2 = rec("c2c", "Spigolo Rossi", length=350, pitches=12)
    b = rec("blog", "Spigolo Giallo", crag=None, length=340)
    c = rec("blog2", "Spigolo Rossi", crag=None)                        # not distinctive, nothing agrees
    d = rec("blog3", "Gelbe Kante", crag=None, fa="Comici, Varale, Zanutti")
    e = rec("ukc", "Spigolo Giallo", fa="E. Comici, R. Varale, R. Zanutti")
    assert len(match.candidates({"a": a, "b": b})) == 1
    assert match.candidates({"a": a2, "c": c}) == []
    assert len(match.candidates({"d": d, "e": e})) == 1


def test_group_cap_splits_by_crag_then_needs_mapping(research, monkeypatch):
    calls = fake_agent(lambda rs: out("unsure", 0.5))
    monkeypatch.setattr(match, "CALL", calls)
    for i, src in enumerate("abcd"):
        put(rec(f"s{src}", "Spigolo Giallo", crag="Cima Grande", length=350))
        put(rec(f"t{src}", "Spigolo Giallo", crag="Cima Piccola", length=350))
    put(rec("blog", "Spigolo Giallo", crag=None, length=350))   # links both crags
    r = actions.dispatch("match.run", AGENT, research_id=RID, max_group=3)
    assert r["agent_calls"] == 0 and r["not_checked_too_big"] == 2
    groups = actions.dispatch("match.list", AGENT, research_id=RID, state="needs_mapping")["groups"]
    assert all(g["score"] is None and "group cap of 3" in g["reasons"][0] for g in groups)
    r = actions.dispatch("match.run", AGENT, research_id=RID, max_group=4)   # unchecked groups are retried
    assert r["agent_calls"] == 2 and all(len(c) == 4 for c in calls.calls)
    assert r["not_checked_too_big"] == 0


def test_a_running_match_says_what_it_is_doing_and_stops_saying_it_when_it_ends(research, monkeypatch):
    """research.status "now" holds the step while match runs (read at each group written and
    inside the matching agent's call), and nothing once it has ended, also when it failed."""
    _three(research)
    now = lambda: actions.dispatch("research.status", AGENT, research_id=RID)["now"].get("match")  # noqa: E731
    agent, real_write, written = fake_agent(lambda rs: out("same", 0.93)), match._write_group, []

    def call_and_look(prompt, model, tools):
        written.append(("agent", now()))
        return agent(prompt, model, tools)

    def write_and_look(*a, **kw):
        written.append(("write", now()))
        return real_write(*a, **kw)
    monkeypatch.setattr(match, "CALL", call_and_look)
    monkeypatch.setattr(match, "_write_group", write_and_look)
    actions.dispatch("match.run", AGENT, research_id=RID)
    comparing = [s for _, s in written if s["step"] == "Comparing records"]
    assert {(s["done"], s["total"]) for s in comparing} == {(0, 2), (1, 2)}   # two groups: the pair, Via Cassin
    asked = [s for w, s in written if w == "agent"]
    assert len(asked) == 1 and "matching agent" in asked[0]["detail"] and "2 records" in asked[0]["detail"]
    assert actions.dispatch("research.status", AGENT, research_id=RID)["now"] == {}

    def broken(*a, **kw):
        raise KeyboardInterrupt
    monkeypatch.setattr(match, "_write_group", broken)
    store.write_json(f"research/{RID}/match/config.json", {"threshold": 0.95})   # nothing reused: groups are written again
    with pytest.raises(KeyboardInterrupt):
        actions.dispatch("match.run", AGENT, research_id=RID)
    assert actions.dispatch("research.status", AGENT, research_id=RID)["now"] == {}


def test_call_cap_writes_needs_mapping(research, monkeypatch):
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("same", 0.95)))
    put(rec("a", "Spigolo Giallo", length=350))
    put(rec("b", "Gelbe Kante", length=350))
    put(rec("a", "Via Cassin", crag="Cima Ovest", length=500))
    put(rec("b", "Cassin", crag="Cima Ovest", length=500))
    r = actions.dispatch("match.run", AGENT, research_id=RID, max_calls=1)
    assert r["agent_calls"] == 1 and r["proposed"] == 1 and r["not_checked_call_cap"] == 1
    nm = actions.dispatch("match.list", AGENT, research_id=RID, state="needs_mapping")["groups"]
    assert [g["reasons"] for g in nm] == [[match.CALL_CAP]] and len(nm[0]["records"]) == 2


def test_crag_identity_groups(research, monkeypatch):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID, "place": {"query": "Tre Cime di Lavaredo",
                                                                                   "name": "Tre Cime di Lavaredo"}})
    calls = fake_agent(lambda rs: out("same", 0.95))
    monkeypatch.setattr(match, "CALL", calls)
    k1 = put(rec("c2c", "Spigolo Ferrandi", crag="Cima Piccola", length=350))
    k2 = put(rec("ukc", "Spigolo Ferrandi", crag="Tre Cime di Lavaredo - Cima Piccola", length=340))
    put(rec("c2c", "Camino", crag="Monte Paterno (Paternkofel)"))
    put(rec("thecrag", "Route D", crag="Paternkofel"))
    put(point_rec(rec("osm", "Route A", crag="Torre Toblin"), 12.300, 46.630))
    put(point_rec(rec("x", "Route B", crag="Toblinger Knoten"), 12.303, 46.631))
    put(rec("y", "Via Comici", crag="Cima Grande"))
    put(rec("z", "Route C", crag="Tre Cime di Lavaredo"))      # the massif alone: no crag group
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    crags = actions.dispatch("match.list", AGENT, research_id=RID, kind="crag")["groups"]
    assert sorted((g["relation"], tuple(g["crags"])) for g in crags) == [
        ("part_of", ("Torre Toblin", "Toblinger Knoten")),                      # points 240 m apart
        ("part_of", ("Tre Cime di Lavaredo - Cima Piccola", "Tre Cime di Lavaredo")),   # parent stated
        ("same", ("Cima Piccola", "Tre Cime di Lavaredo - Cima Piccola")),
        ("same", ("Monte Paterno (Paternkofel)", "Paternkofel"))]
    assert r["crag_groups_proposed"] == 4 and all(g["state"] == "proposed" and g["kind"] == "crag" for g in crags)
    for g in crags:
        validate("match-group", {k: v for k, v in g.items() if k != "key"})
    assert sorted(calls.calls[0][i]["crag"] for i in range(2)) == ["Cima Piccola", "Tre Cime di Lavaredo - Cima Piccola"]
    assert len(calls.calls) == 1   # crags cost no agent call; the route pair across crag names does
    piccola = next(g for g in crags if "Cima Piccola" in g["crags"] and g["relation"] == "same")
    with pytest.raises(PermissionDenied):
        actions.dispatch("match.confirm", AGENT, research_id=RID, group_id=piccola["id"])
    # a human says no: the route pair is no longer a candidate on the next run
    actions.dispatch("match.reject", HUMAN, research_id=RID, group_id=piccola["id"], reason="two summits")
    calls.calls.clear()
    actions.dispatch("match.run", AGENT, research_id=RID)
    assert calls.calls == []
    states = {tuple(g["crags"]): g["state"] for g in actions.dispatch("match.list", HUMAN, research_id=RID, kind="crag")["groups"]}
    assert states[("Cima Piccola", "Tre Cime di Lavaredo - Cima Piccola")] == "rejected"
    paterno = next(g for g in crags if "Paternkofel" in g["crags"])
    assert actions.dispatch("match.confirm", HUMAN, research_id=RID, group_id=paterno["id"])["state"] == "confirmed"
    assert all(k1 not in g["records"] or g["state"] == "single" for g in actions.dispatch("match.list", HUMAN, research_id=RID)["groups"])
    assert store.read_jsonl(match.HUMAN_GOLD) == []   # crag decisions are not route gold
    assert k2


# ------------------------------------------------------------ place-name crags, tower words, distinctive names

def test_tower_words_fold_to_one_crag_name():
    t = match.crag_tokens
    assert t("Vajolettürme") == t("Torri del Vajolet") == t("Vajolet Towers") == t("Tour du Vajolet")
    assert t("Grünspitze") == frozenset({"grun", "#"})
    assert t("Cima Grande") != t("Cima Piccola")


def test_place_name_crag_is_kept_as_a_crag():
    mass = {match.crag_tokens("Rocca Alta Towers")}
    ix = match.CragIndex(mass=mass)
    assert ix.parent_only("Torri di Rocca Alta") and ix.parent_only("Rocca Alta Türme")
    assert not ix.parent_only("Torre Brambilla")
    cmap = match.CragMap(ix)
    assert cmap.key("Rocca Alta Towers") == cmap.key("Torri di Rocca Alta") is not None   # a crag, the parent
    assert cmap.key("Torre Brambilla") != cmap.key("Rocca Alta Towers") and cmap.key(None) is None


def test_distinctive_names_pair_despite_clashing_figures():
    mass = {match.crag_tokens("Rocca Alta Towers")}
    recs = {"a": rec("c2c", "Spigolo Brambilla", crag="Rocca Alta Towers", length=180, pitches=6),
            "b": rec("ukc", "Brambillakante", crag="Rocca-Alta-Türme", length=420, pitches=12, lang="de"),
            "c": rec("blog", "Spigolo Brambilla", crag="Torri di Rocca Alta", length=90),
            "d": rec("thecrag", "Brambilla Kante", crag="Torre Brambilla", length=600),
            "e": rec("guide", "Spigolo Nord", crag="Rocca Alta Towers", length=180),         # generic
            "f": rec("osm", "Spigolo Nord", crag="Torre Brambilla", length=180)}
    assert match.is_distinctive("Brambillakante") and not match.is_distinctive("Spigolo Nord")
    assert match.name_similarity("Brambillakante", "Spigolo Brambilla") >= 0.85
    cmap = match.CragMap(match.CragIndex(recs, mass))
    got = {frozenset((a, b)) for a, b, _ in match.candidates(recs, cmap)}
    for x, y in (("a", "b"), ("a", "c"), ("b", "c"), ("a", "d"), ("b", "d"), ("c", "d")):
        assert frozenset((x, y)) in got, (x, y)
    assert frozenset(("e", "f")) not in got          # generic name on a sub-tower: needs the same crag


def test_sub_feature_crag_proposed_as_part_of(research, monkeypatch):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID, "place": {"query": "Rocca Alta Towers",
                                                                                   "name": "Rocca Alta Towers"}})
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("unsure", 0.5)))
    put(point_rec(rec("c2c", "Spigolo Brambilla", crag="Rocca Alta Towers", length=180), 11.600, 46.450))
    put(point_rec(rec("ukc", "Brambillakante", crag="Torre Brambilla", length=420), 11.602, 46.451))
    put(rec("blog", "Via Fantasia", crag="Rocca Alta Towers - Torre Fantasia"))
    put(rec("guide", "Spigolo Fantasia", crag="Torre Fantasia"))
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    crags = actions.dispatch("match.list", AGENT, research_id=RID, kind="crag")["groups"]
    rel = sorted((g["relation"], tuple(g["crags"])) for g in crags)
    assert ("part_of", ("Torre Brambilla", "Rocca Alta Towers")) in rel                    # 190 m apart
    assert ("part_of", ("Rocca Alta Towers - Torre Fantasia", "Rocca Alta Towers")) in rel  # parent stated
    assert all(g["state"] == "proposed" for g in crags) and r["agent_calls"] >= 1
    with pytest.raises(PermissionDenied):
        actions.dispatch("match.confirm", AGENT, research_id=RID, group_id=crags[0]["id"])


# ------------------------------------------------------------ re-extraction: groups follow their pages

def page(source, capture, run, records):
    """Write one extraction run of one captured page (extract/<source>/<capture>/<run>/...)."""
    folder = f"research/{RID}/extract/{source}/{capture}/{run}"
    keys = []
    for r in records:
        k = f"{folder}/{ids.slug(r['name']['value'])}.json"
        store.write_json(k, r)
        keys.append(k)
    store.write_json(f"{folder}/_summary.json", {"capture_id": capture, "records": keys})
    return keys


def test_identity_is_stable_across_runs():
    a = f"research/{RID}/extract/blog/c0ffee00c0ffee00/extract-1/spigolo-verde.json"
    b = f"research/{RID}/extract/blog/c0ffee00c0ffee00/extract-4/spigolo-verde.json"
    assert match.identity(a) == match.identity(b) == "blog/c0ffee00c0ffee00/spigolo-verde"
    assert match.identity(f"research/{RID}/extract/osm/node-17.json") == "osm/node-17"


def _confirmed_pair(monkeypatch):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID})
    calls = fake_agent(lambda rs: out("same", 0.95))
    monkeypatch.setattr(match, "CALL", calls)
    old = page("blog", "c0ffee00c0ffee00", "extract-1", [rec("blog", "Spigolo Verde", length=300)])[0]
    db = put(rec("c2c", "Spigolo Verde", length=300))
    actions.dispatch("match.run", AGENT, research_id=RID)
    gid = actions.dispatch("match.list", AGENT, research_id=RID, state="proposed")["groups"][0]["id"]
    actions.dispatch("match.confirm", HUMAN, research_id=RID, group_id=gid)
    return calls, gid, old, db


def test_remap_keeps_a_confirmed_group_confirmed(monkeypatch):
    calls, gid, old, db = _confirmed_pair(monkeypatch)
    d = descent("Calata 2x30 m")
    new = page("blog", "c0ffee00c0ffee00", "extract-2", [rec("blog", "Spigolo Verde", length=300, descent=d)])[0]
    calls.calls.clear()
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    assert r["remap"]["remapped"] == 1 and r["agent_calls"] == 0 and calls.calls == []
    g = match._load_group(RID, gid)
    assert g["state"] == "confirmed" and g["decided_by"] == HUMAN and g["id"] == gid
    assert sorted(g["records"]) == sorted([new, db])
    assert g["identities"] == [match.identity(k) for k in sorted([new, db])]
    assert g["remaps"][-1]["old"] == old and g["remaps"][-1]["new"] == new
    validate("match-group", g)


def test_vanished_route_needs_recheck_and_a_human(monkeypatch):
    calls, gid, old, db = _confirmed_pair(monkeypatch)
    page("blog", "c0ffee00c0ffee00", "extract-2", [rec("blog", "Pilastro Viola", length=200)])
    r = actions.dispatch("match.remap", AGENT, research_id=RID)
    assert r["needs_recheck"] == 1 and r["remapped"] == 0
    g = match._load_group(RID, gid)
    assert g["state"] == "needs_recheck" and old in g["records"] and "no longer in the latest run" in g["reasons"][-1]
    assert [x["id"] for x in actions.dispatch("match.list", AGENT, research_id=RID, state="needs_recheck")["groups"]] == [gid]
    with pytest.raises(PermissionDenied):
        actions.dispatch("match.confirm", AGENT, research_id=RID, group_id=gid)
    with pytest.raises(ValueError):       # the superseded record has to be mapped away by hand first
        match.confirm(HUMAN, RID, gid)
    # the new route on the page is a new record: candidate generation sees it, the recheck group is left alone
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    assert match._load_group(RID, gid)["state"] == "needs_recheck"


def test_new_route_on_the_page_also_needs_recheck(monkeypatch):
    calls, gid, old, db = _confirmed_pair(monkeypatch)
    page("blog", "c0ffee00c0ffee00", "extract-2", [rec("blog", "Spigolo Verde", length=300),
                                                    rec("blog", "Diedro Blu", length=150)])
    assert match.remap(RID, AGENT)["needs_recheck"] == 1
    assert "now also holds blog/c0ffee00c0ffee00/diedro-blu" in match._load_group(RID, gid)["reasons"][-1]


def test_unchanged_components_spend_no_calls(research, monkeypatch):
    calls = fake_agent(lambda rs: out("unsure", 0.5))
    monkeypatch.setattr(match, "CALL", calls)
    put(rec("a", "Spigolo Giallo", length=350))
    put(rec("b", "Gelbe Kante", length=350))
    put(rec("a", "Via Cassin", crag="Cima Ovest", length=500))
    put(rec("b", "Cassin", crag="Cima Ovest", length=500))
    assert actions.dispatch("match.run", AGENT, research_id=RID)["agent_calls"] == 2
    calls.calls.clear()
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    assert r["agent_calls"] == 0 and r["unchanged"] == 2 and r["needs_mapping"] == 0
    assert len(actions.dispatch("match.list", AGENT, research_id=RID, state="needs_mapping")["groups"]) == 2
    put(rec("c", "Spigolo Giallo", length=340))       # something new joins one component
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    assert r["agent_calls"] == 1 and len(calls.calls[0]) == 3 and r["unchanged"] == 1


def test_normalise_drafts_follow_the_reextraction(monkeypatch):
    from research.stages import normalise
    calls, gid, old, db = _confirmed_pair(monkeypatch)
    new = page("blog", "c0ffee00c0ffee00", "extract-2", [rec("blog", "Spigolo Verde", length=300, lang="en",
                                                              descent=descent("Abseil 2x30 m"))])[0]
    monkeypatch.setattr(normalise, "TRANSLATE", lambda lang, fields: {f["id"]: f["text"] for f in fields})
    r = actions.dispatch("normalise.run", AGENT, research_id=RID, ungated=True, max_translation_calls=0)
    assert r["remap"]["remapped"] == 1
    d = next(store.read_json(k) for k in r["drafts"] if store.read_json(k)["match_group"].endswith(f"{gid}.json"))
    assert any(c["record"] == new for c in d["fields"]["descent.text"]["candidates"])


def descent(text):
    return {"method": F("abseil", "abseil"), "text": F(text), "steps": [], "abseil_count": None, "abseils": [],
            "rope_length": None, "pictures": [], "map_features": []}


# ------------------------------------------------------------ alternate names from database sources

def alt(r, value, of="route", lang=None):
    r.setdefault("alternate_names", []).append(
        {"of": of, "value": value, "language": lang, "as_written": value,
         "evidence": [{"capture": r["capture"], "quote": value}]})
    validate("native-record", r)
    return r


def test_alternate_route_names_make_a_name_match():
    a = alt(rec("osm", "Via Normale", crag="Torre Bianca", length=300), "Voie normale Ferrandi", lang="fr")
    b = rec("blog", "Ferrandiweg", crag=None, length=250)            # crag not stated, same distinctive route
    c = rec("ukc", "Normal Route", crag="Torre Rossa", length=300)
    assert match.candidates({"a": rec("osm", "Via Normale", crag="Torre Bianca"), "b": b}) == []
    assert len(match.candidates({"a": a, "b": b})) == 1              # "Voie normale Ferrandi" ~ "Ferrandiweg"
    assert match.candidates({"a": a, "c": c}) == []                  # generic on another crag: still no


def test_generic_alternate_name_needs_the_same_crag():
    a = alt(rec("osm", "Spigolo Ferrandi", crag="Torre Bianca"), "Normalweg", lang="de")
    b = rec("blog", "Normalweg", crag="Torre Rossa")
    c = rec("blog2", "Normalweg", crag="Torre Bianca", length=300)
    assert match.candidates({"a": a, "b": b}) == []
    assert len(match.candidates({"a": a, "c": c})) == 1


def test_alternate_crag_names_feed_crag_groups():
    a = alt(rec("osm", "Spigolo Ferrandi", crag="Torre Bianca"), "Weissturm", of="crag", lang="de")
    b = rec("blog", "Diedro Verde", crag="Weissturm")
    pairs = match.crag_pairs({"a": a, "b": b}, set())
    assert [(x, y, how) for x, y, how in pairs] == [("Torre Bianca", "Weissturm", "name")]
    assert match._same_crag(a, b, match.CragMap(match.CragIndex({"a": a, "b": b}))) == "variant"


def test_alternate_names_listed_in_drafts(monkeypatch):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID})
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("same", 0.95)))
    k = put(alt(alt(rec("osm", "Via Normale", crag="Torre Bianca", lang="en"), "Normalweg", lang="de"),
                "Weissturm", of="crag", lang="de"))
    actions.dispatch("match.run", AGENT, research_id=RID)
    r = actions.dispatch("normalise.run", AGENT, research_id=RID)
    f = store.read_json(r["drafts"][0])["fields"]["alternate_names"]
    assert f["best"] is None and f["candidates"][0]["record"] == k
    assert [x["value"] for x in f["candidates"][0]["value"]] == ["Normalweg", "Weissturm"]


def test_components_merged_by_a_new_link_are_judged_again(research, monkeypatch):
    calls = fake_agent(lambda rs: out("different", 0.05))
    monkeypatch.setattr(match, "CALL", calls)
    a = rec("osm", "Via Normale", crag="Torre Bianca", length=300)
    put(a, 1)
    put(rec("blog", "Voie Ferrandi", crag="Torre Bianca", length=300), 1)
    put(rec("ukc", "Ferrandi", crag="Torre Bianca", length=310), 1)
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    first = r["agent_calls"]
    assert actions.dispatch("match.run", AGENT, research_id=RID)["agent_calls"] == 0   # nothing new
    put(alt(a, "Voie normale Ferrandi", lang="fr"), 1)     # the database now gives another name
    calls.calls.clear()
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    assert r["agent_calls"] == 1 and len(calls.calls[0]) == 3 and first >= 1


# ------------------------------------------------------------ parent names never make two crags the same

FOUR = [("Cima Alba", "Weisse Zacke", "Pointe Blanche"), ("Cima Nera", "Schwarze Zacke", "Pointe Noire"),
        ("Cima Rossa", "Rote Zacke", "Pointe Rouge"), ("Cima Verde", "Grüne Zacke", "Pointe Verte")]


def _four_towers():
    """Four towers under one massif ('Quattro Punte' / 'Vier Zacken' / 'Quatre Pointes'), each with
    database alternate names in three languages that all carry the massif name too."""
    recs = {}
    for i, (it, de, fr) in enumerate(FOUR):
        r = rec("osm", f"Route {i}", crag=f"Quattro Punte - {it}")
        for v, lang in ((f"Vier Zacken - {de}", "de"), (f"Quatre Pointes - {fr}", "fr"),
                        (f"{it} delle Quattro Punte", "it"), ("Vier Zacken", "de")):
            alt(r, v, of="crag", lang=lang)
        recs[f"o{i}"] = r
        recs[f"b{i}"] = rec("blog", f"Via {i}", crag=it)
    return recs


def test_four_towers_never_one_crag():
    recs = _four_towers()
    mass = {match.crag_tokens("Quattro Punte")}
    ix = match.CragIndex(recs, mass)
    assert match.crag_tokens("Vier Zacken") in ix.parents       # shared by 4 towers, and before ' - '
    same = [(a, b) for a, b, how in match.crag_pairs(recs, mass, ix) if how == "name"]
    assert sorted(same) == sorted((f"Quattro Punte - {it}", it) if f"Quattro Punte - {it}" < it else
                                  (it, f"Quattro Punte - {it}") for it, _, _ in FOUR)
    for a, b in same:                                           # each tower only with its own variants
        assert a.split(" - ")[-1] == b.split(" - ")[-1]


def test_four_towers_crag_groups_and_supersede(research, monkeypatch):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID, "place": {"query": "Quattro Punte"}})
    monkeypatch.setattr(match, "CALL", fake_agent(lambda rs: out("unsure", 0.5)))
    # an old, wrong proposal from an earlier run: all four towers as one crag
    wrong = match._write_group(RID, "match-1", AGENT, ["x"], "proposed", None, ["old"], None,
                               crags=[it for it, _, _ in FOUR], relation="same")
    match._set_crag_current(RID, [wrong], "match-1", AGENT)
    for k, r in _four_towers().items():
        put(r, int(k[1:]))
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    groups = actions.dispatch("match.list", AGENT, research_id=RID, kind="crag")["groups"]
    same = [g for g in groups if g["relation"] == "same"]
    assert len(same) == 4 and all(len(g["crags"]) == 2 for g in same)
    assert r["crag_groups_superseded"] == 1 and wrong not in {g["key"] for g in groups}
    old = actions.dispatch("match.list", AGENT, research_id=RID, kind="crag", state="superseded")["groups"]
    assert [g["key"] for g in old] == [wrong] and store.exists(wrong)


def test_distinguishing_names_and_distance():
    ix = match.CragIndex(mass={match.crag_tokens("Quattro Punte")})
    assert ix.same("Cima Alba", "Quattro Punte - Cima Alba")
    assert ix.same("Cima Alba", "Cima Alba delle Quattro Punte")
    assert ix.same("Cima Albina o Albaturm", "Cima Albina")
    assert not ix.same("Cima Alba", "Cima Nera", ["Quattro Punte"], ["Quattro Punte"])
    far = {"a": point_rec(rec("osm", "R1", crag="Cima Alba"), 12.0, 46.0),
           "b": point_rec(rec("osm2", "R2", crag="Cima Alba (Weisse Zacke)"), 12.003, 46.0)}   # ~230 m
    assert not match.CragIndex(far).same("Cima Alba", "Cima Alba (Weisse Zacke)")


def test_proposed_crag_group_does_not_pair_generic_routes(research, monkeypatch):
    calls = fake_agent(lambda rs: out("same", 0.95))
    monkeypatch.setattr(match, "CALL", calls)
    put(rec("osm", "Via Normale", crag="Cima Alba", length=300))
    put(rec("blog", "Normalweg", crag="Quattro Punte - Cima Alba", length=300))
    r = actions.dispatch("match.run", AGENT, research_id=RID)
    assert r["crag_groups_proposed"] == 1 and r["agent_calls"] == 0     # proposed only: no route pair
    gid = actions.dispatch("match.list", AGENT, research_id=RID, kind="crag")["groups"][0]["id"]
    actions.dispatch("match.confirm", HUMAN, research_id=RID, group_id=gid)
    assert actions.dispatch("match.run", AGENT, research_id=RID)["agent_calls"] == 1   # confirmed: now a pair


def test_parent_segment_must_name_the_parent():
    recs = {"a": rec("osm", "R1", crag="Rocca Alta Towers"), "b": rec("osm", "R2", crag="Altro Gruppo - Cima Centrale")}
    pairs = match.crag_pairs(recs, {match.crag_tokens("Rocca Alta Towers")})
    assert pairs == []        # 'Altro Gruppo' is some other parent, not this research's massif

"""Extract stage: quote checks, descent rule, link-ups, names_only, resumability, scorers.
No network and no model: the agent call is a fake. All page text here is invented."""
import importlib.util
import json
from pathlib import Path

import jsonschema
import pytest

from research.core import actions, evalkit, ids, store
from research.core.schemas import validate
from research.stages import extract, topics
from research.tests.conftest import AGENT, HUMAN, as_topics

RID = "italy/veneto/test-crag-ab12"
AGENTS = Path(__file__).resolve().parents[1] / "agents"

PAGE = """Torre Finta - Parete Sud
Via dei Sogni, 6b+ (6a obl.), 180 m, 5 tiri.
L1 40 m V+ placca grigia. L2 35 m 6a diedro.
Materiale: 12 rinvii, friends medi.
Avvicinamento: dal parcheggio di Malga Nera seguire il sentiero 101 per 30 min.
Discesa: 3 doppie da 30 m su soste attrezzate, corde da 60 m.
Concatenamento Sogni + Incubi: 9 tiri, 6b+.
Altre vie: Spigolo Rosso, Via Lunga.
La parete è all'ombra dopo le 14.
"""


def q(value, quote, **extra):
    return {"value": value, "quote": quote, **extra}


def route(name, quote, **kw):
    r = {"name": q(name, quote), "link_up": None, "crag": None, "sector": None, "grade": None,
         "length": None, "pitch_count": None, "pitches": [], "gear": None, "approach": None,
         "parking": None, "descent": None, "access_text": None, "restriction_text": None,
         "first_ascent": None, "description": None, "pictures": []}
    r.update(kw)
    return r


def descent(**kw):
    d = {"methods": [q("3 doppie", "Discesa: 3 doppie")], "stations": [], "text": "Discesa: 3 doppie da 30 m su soste attrezzate, corde da 60 m.",
         "steps": [], "abseil_count": q(3, "3 doppie da 30 m"), "abseils": [],
         "rope_length": {"value": 60, "unit": "m", "quote": "corde da 60 m"}, "pictures": [], "map_features": []}
    d.update(kw)
    return d


def sogni(**kw):
    base = dict(crag=q("Torre Finta", "Torre Finta - Parete Sud"), sector=q("Parete Sud", "Torre Finta - Parete Sud"),
                grade={"value": "6b+", "system": None, "original": "6b+ (6a obl.)",
                       "parts": {"free": [{"value": "6b+", "system": None}], "obligatory": "6a"},
                       "quote": "Via dei Sogni, 6b+ (6a obl.)"},
                length={"value": 180, "unit": "m", "quote": "6b+ (6a obl.), 180 m"},
                pitch_count=q(5, "180 m, 5 tiri"),
                pitches=[{"number": 1, "length": {"value": 40, "unit": "m", "quote": "L1 40 m V+"},
                          "grade": {"value": "V+", "system": None, "original": "V+", "parts": {}, "quote": "L1 40 m V+"},
                          "description": "placca grigia", "pictures": ["pic/a.jpg"]},
                         {"number": 2, "length": None, "grade": {"value": "6a", "system": None, "original": "6a", "parts": {}, "quote": "L2 35 m 6a diedro"},
                          "description": None, "pictures": []}],
                gear="Materiale: 12 rinvii, friends medi.",
                approach={"text": "dal parcheggio di Malga Nera seguire il sentiero 101 per 30 min.",
                          "time": q("30 min", "sentiero 101 per 30 min"), "steps": [], "pictures": [], "map_features": []},
                descent=descent())
    base.update(kw)
    return route("Via dei Sogni", "Via dei Sogni, 6b+", **base)


def reply(routes, names=None):
    return json.dumps({"language": "it", "routes": routes,
                       "names_only": names if names is not None else
                       [q("Spigolo Rosso", "Altre vie: Spigolo Rosso, Via Lunga."), q("Via Lunga", "Spigolo Rosso, Via Lunga")]})


LEFT = json.dumps({"leftovers": [{"fact": "shade: in shade after 2pm", "quote": "all'ombra dopo le 14", "route": None},
                                 {"fact": "made up", "quote": "not on the page", "route": None}]})


def read(inp_, *, source, call):
    return topics.process(inp_, source=source, call=as_topics(call))


def fake(extraction_reply):
    calls = []

    def call(prompt, model, tools):
        calls.append(prompt[:40])
        if prompt.startswith("# Leftovers check"):
            return LEFT
        if prompt.startswith("# Picture"):
            return '{"kind": "topo_line", "legibility": 3, "text": null, "printed_credit": null}'
        return extraction_reply
    call.calls = calls
    return call


def add_capture(source, url, text, pictures=()):
    cid = ids.capture_id(url)
    base = f"{ids.research_prefix(RID)}/capture/{source}"
    raw = f"{base}/{cid}.html"
    store.write_bytes(raw, b"<html>raw</html>")
    store.write_bytes(f"{base}/{cid}" + extract.TEXT_SUFFIX, text.encode())
    store.write_json(f"{base}/{cid}" + extract.MANIFEST_SUFFIX, {"capture_id": cid, "source": source, "url": url, "status": "ok",
                                            "fetched_at": "2026-12-01", "content_type": "text/html", "raw_key": raw})
    for name in pictures:
        pid = ids.capture_id(url + "/" + name)
        pk = f"{base}/{pid}.jpg"
        store.write_bytes(pk, b"jpg")
        store.write_json(f"{base}/{pid}" + extract.MANIFEST_SUFFIX, {"capture_id": pid, "source": source, "url": url + "/" + name,
                                                "status": "ok", "fetched_at": "x", "content_type": "image/jpeg",
                                                "raw_key": pk, "parent": cid})
    return cid, raw


def inp(text=PAGE, pics=("pic/a.jpg",)):
    return {"capture": "cap/page.html", "url": "https://example.invalid/sogni", "language_hint": "it",
            "text": text, "pictures": [{"picture": p} for p in pics]}


# --- quote checks ------------------------------------------------------------------

def test_good_record_keeps_every_field_and_is_valid():
    got = read(inp(), source="ex", call=fake(reply([sogni()])))
    assert got["repairs"] == 0 and got["descent_rejected"] == []
    r = got["records"][0]
    validate("native-record", r)
    g = r["grade"]["value"]   # the passage as printed is kept, then its parts
    assert (g["value"], g["original"]) == ("6b+", "6b+ (6a obl.)") and r["grade"]["as_written"] == "6b+ (6a obl.)"
    assert g["parts"]["free"] == [{"value": "6b+", "system": None}] and g["parts"]["obligatory"] == "6a"
    assert g["parts"]["aid"] is None and g["parts"]["alpine"] is None
    assert r["length"]["value"] == {"value": 180, "unit": "m"}
    assert r["pitch_count"]["value"] == 5 and r["pitches"][0]["pictures"][0]["picture"] == "pic/a.jpg"
    assert r["descent"]["abseil_count"]["value"] == 3 and r["descent"]["rope_length"]["value"]["value"] == 60
    assert all(e["capture"] == "cap/page.html" for e in r["name"]["evidence"])


def test_quote_check_is_whitespace_normalised():
    r = sogni(gear="Materiale:\n  12 rinvii,   friends medi.")
    got = read(inp(), source="ex", call=fake(reply([r])))
    assert got["repairs"] == 0 and got["records"][0]["gear"] is not None


def test_unfound_quotes_are_dropped_and_counted():
    r = sogni(length={"value": 200, "unit": "m", "quote": "200 m di parete"},            # quote not in text
              grade={"value": "7a", "system": None, "original": "7a", "parts": {}, "quote": "Via dei Sogni, 6b+ (6a obl.)"},  # value not in quote
              gear="Materiale: 14 rinvii.",                                               # paraphrase
              pitches=[{"number": 1, "length": None, "grade": None, "description": None, "pictures": ["pic/zz.jpg"]}])
    got = read(inp(), source="ex", call=fake(reply([r])))
    rec = got["records"][0]
    assert rec["length"] is None and rec["grade"] is None and rec["gear"] is None
    assert rec["pitches"][0]["pictures"] == []
    assert got["repairs"] == 4
    assert rec["descent"] is not None  # untouched


def test_record_without_a_supported_name_is_dropped():
    got = read(inp(), source="ex", call=fake(reply([route("Ghost Route", "Ghost Route, 7a")])))
    assert got["records"] == [] and got["repairs"] == 1


# --- descent rule ------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    {"rope_length": {"value": 50, "unit": "m", "quote": "corde da 60 m"}},             # altered number
    {"abseil_count": q(4, "3 doppie da 30 m")},                                       # count not in quote
    {"abseils": [{"number": 1, "quote": "prima doppia dal pino", "length": None, "anchor": None}]},  # no quote
    {"abseils": [{"number": 1, "quote": "3 doppie da 30 m", "length": {"value": 35, "unit": "m", "quote": "3 doppie da 30 m"}, "anchor": None}]},
    {"abseils": [{"number": n, "quote": "3 doppie da 30 m", "length": None, "anchor": None} for n in (1, 2, 3, 4)]},  # more than the count
    {"text": "Discesa a piedi per il sentiero."},                                      # invented line
])
def test_descent_rejected_whole_on_any_bad_fact(bad):
    got = read(inp(), source="ex", call=fake(reply([sogni(descent=descent(**bad))])))
    rec = got["records"][0]
    assert rec["descent"] is None
    assert got["descent_rejected"] and got["descent_rejected"][0]["route"] == "Via dei Sogni"
    assert rec["grade"] is not None  # the rest of the record stays


def test_descent_with_quoted_abseils_is_kept():
    ab = [{"number": n, "quote": "3 doppie da 30 m", "anchor": "soste attrezzate",
           "length": {"value": 30, "unit": "m", "quote": "3 doppie da 30 m"}} for n in (1, 2, 3)]
    got = read(inp(), source="ex", call=fake(reply([sogni(descent=descent(abseils=ab))])))
    d = got["records"][0]["descent"]
    assert [a["number"] for a in d["abseils"]] == [1, 2, 3] and d["abseils"][0]["length"]["value"]["value"] == 30


# --- link-ups and names_only -------------------------------------------------------

def test_link_up_is_its_own_flagged_record():
    lu = route("Sogni + Incubi", "Concatenamento Sogni + Incubi: 9 tiri",
               link_up={"of": ["Via dei Sogni", "Incubi"], "quote": "Concatenamento Sogni + Incubi"},
               pitch_count=q(9, "Sogni + Incubi: 9 tiri"))
    got = read(inp(), source="ex", call=fake(reply([sogni(), lu])))
    recs = {r["name"]["value"]: r for r in got["records"]}
    assert recs["Sogni + Incubi"]["link_up"]["value"] == ["Via dei Sogni", "Incubi"]
    assert recs["Via dei Sogni"]["link_up"] is None
    assert recs["Via dei Sogni"]["pitch_count"]["value"] == 5  # not folded


def test_link_up_without_found_quote_is_not_kept_as_a_plain_route():
    lu = route("Sogni + Incubi", "Concatenamento Sogni + Incubi", link_up={"of": ["A", "B"], "quote": "a link-up of A and B"})
    got = read(inp(), source="ex", call=fake(reply([lu])))
    assert got["records"] == []


def test_names_only_verified():
    names = [q("Spigolo Rosso", "Altre vie: Spigolo Rosso"), q("Via Fantasma", "Altre vie: Spigolo Rosso")]
    got = read(inp(), source="ex", call=fake(reply([], names)))
    assert [n["name"] for n in got["names_only"]] == ["Spigolo Rosso"]


# --- the stage actions -------------------------------------------------------------

@pytest.fixture
def research(monkeypatch):
    monkeypatch.setattr(extract, "CALL", as_topics(fake(reply([sogni()]))))
    store.write_json(f"{ids.research_prefix(RID)}/brief.json", {"research_id": RID, "languages": ["it", "en"]})
    a = add_capture("example", "https://example.invalid/sogni", PAGE, pictures=["a.jpg"])
    b = add_capture("example", "https://example.invalid/other", PAGE)
    return a, b


def test_run_writes_records_names_leftovers_and_is_resumable(research):
    (ca, raw_a), (cb, _) = research
    out = actions.dispatch("extract.run", HUMAN, research_id=RID, limit=1)
    assert out["pages"] == 1 and out["left_for_later"] == 1 and len(out["records"]) == 1
    rec = store.read_json(out["records"][0])
    assert rec["lineage"]["derived_from"] and rec["lineage"]["stage"] == "extract"
    p = ids.research_prefix(RID)
    assert len(store.read_jsonl(f"{p}/extract/_names_only.jsonl")) == 2
    left = store.read_jsonl(f"{p}/extract/_leftovers.jsonl")
    assert [x["quote"] for x in left] == ["all'ombra dopo le 14"]

    out2 = actions.dispatch("extract.run", HUMAN, research_id=RID)
    assert out2["pages"] == 1 and out2["left_for_later"] == 0
    out3 = actions.dispatch("extract.run", HUMAN, research_id=RID)
    assert out3["pages"] == 0 and out3["run"] is None

    # an explicit list re-extracts into a new run; get returns only the latest
    out4 = actions.dispatch("extract.run", HUMAN, research_id=RID, captures=[ca], leftovers=False)
    assert out4["pages"] == 1
    got = actions.dispatch("extract.get", HUMAN, research_id=RID, capture_id=ca)
    assert len(got["pages"]) == 1 and got["pages"][0]["records"] == out4["records"]
    assert len(actions.dispatch("extract.get", HUMAN, research_id=RID)["records"]) == 2
    # a database scraper's flat record is returned too
    store.write_json(f"{ids.research_prefix(RID)}/extract/osm/node-1.json", {"name": "x"})
    assert len(actions.dispatch("extract.get", HUMAN, research_id=RID)["records"]) == 3


def test_run_page_input_lists_the_page_pictures(research):
    (ca, _), _ = research
    entries = extract.manifest(RID)
    page = extract.page_input(RID, entries[ca], entries)
    assert page["language_hint"] == "it" and len(page["pictures"]) == 1
    assert "Via dei Sogni" in page["text"]


def test_run_records_agent_failure_and_retries_later(research, monkeypatch):
    monkeypatch.setattr(extract, "CALL", lambda p, m, t: "not json")
    out = actions.dispatch("extract.run", HUMAN, research_id=RID)
    assert out["pages"] == 0 and len(out["failed"]) == 2
    monkeypatch.setattr(extract, "CALL", as_topics(fake(reply([sogni()]))))
    assert actions.dispatch("extract.run", HUMAN, research_id=RID)["pages"] == 2


def test_a_running_extract_says_what_it_is_doing_and_stops_saying_it_when_it_ends(research, monkeypatch):
    """research.status "now" holds the page being read (read from inside each model call),
    and nothing once the run has ended, also when it failed."""
    real, seen = extract.CALL, []

    def call_and_look(prompt, model, tools):
        seen.append((prompt[:20], actions.dispatch("research.status", HUMAN, research_id=RID)["now"].get("extract")))
        return real(prompt, model, tools)
    monkeypatch.setattr(extract, "CALL", call_and_look)
    actions.dispatch("extract.run", HUMAN, research_id=RID)
    reading = [s for p, s in seen if not p.startswith("# Leftovers check")]
    assert {s["step"] for s in reading} == {"Reading page 1 of 2", "Reading page 2 of 2"}
    assert sorted({(s["done"], s["total"]) for s in reading}) == [(0, 2), (1, 2)]
    assert all("example" in s["detail"] and "description" in s["detail"] for s in reading)
    left = [s for p, s in seen if p.startswith("# Leftovers check")]
    assert left and all(s["step"].startswith("Checking what the readers left out") for s in left)
    assert actions.dispatch("research.status", HUMAN, research_id=RID)["now"] == {}

    def broken(prompt, model, tools):
        raise KeyboardInterrupt
    monkeypatch.setattr(extract, "CALL", broken)
    with pytest.raises(KeyboardInterrupt):
        actions.dispatch("extract.run", HUMAN, research_id=RID, captures=[research[0][0]])
    assert actions.dispatch("research.status", HUMAN, research_id=RID)["now"] == {}


# --- schemas and scorers -----------------------------------------------------------

def _module(path):
    spec = importlib.util.spec_from_file_location(path.parent.name + "_" + path.stem, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_agent_schemas_are_valid():
    for name in ("description", "leftovers", "picture"):
        d = AGENTS / name
        for f in d.glob("*.schema.json"):
            jsonschema.Draft202012Validator.check_schema(json.loads(f.read_text()))
        cfg = json.loads((d / "agent.json").read_text())
        assert (cfg["pass_marks"] or name == "leftovers") and (d / "prompt.md").read_text().count("{{input}}") == 1
    assert "Read" in json.loads((AGENTS / "picture" / "agent.json").read_text())["tools"]


def test_extraction_scorer_arithmetic():
    sc = _module(AGENTS / "routes_gold" / "scorer.py")
    got = read(inp(), source="ex", call=fake(reply([sogni()])))
    expected = {"routes": [{"name": "Via dei Sogni", "grade": "6b+", "length_m": 180, "pitches": 5,
                            "pitch_grades": {"1": "V+", "2": "6a"}},
                           {"name": "Via Lunga", "grade": "5c", "length_m": None, "pitches": None, "pitch_grades": {}}]}
    m = sc.score(expected, got)
    assert m["name"] == 0.5 and m["grade"] == 0.5 and m["length"] == 1.0 and m["pitches"] == 1.0
    assert m["pitch_grade"] == 1.0 and m["invented"] == 0 and m["no_invented"] == 1.0 and not m["hard_fail"]
    # gold without length: a predicted length is invented
    expected["routes"][0]["length_m"] = None
    m = sc.score(expected, got)
    assert m["invented"] == 1 and m["no_invented"] == 0.0 and m["length"] == 1.0
    # gold with a descent count: a different count is a hard fail
    expected["routes"][0]["descent"] = {"abseil_count": 2}
    assert sc.score(expected, got)["hard_fail"]


def test_extraction_scorer_hard_fails_on_unquoted_descent():
    sc = _module(AGENTS / "routes_gold" / "scorer.py")
    rec = read(inp(), source="ex", call=fake(reply([sogni()])))["records"][0]
    rec["descent"]["rope_length"]["value"]["value"] = 50  # altered after the fact
    m = sc.score({"routes": [{"name": "Via dei Sogni", "grade": None, "length_m": None, "pitches": None}]},
                 {"records": [rec]})
    assert m["hard_fail"]


def test_picture_scorer_and_eval_averaging(tmp_path):
    sc = _module(AGENTS / "picture" / "scorer.py")
    assert sc.score({"kind": "topo_line", "legibility": 2}, {"kind": "topo_diagram", "legibility": 2}) == \
        {"accuracy": 0.0, "legible_exact": 1.0, "topo_recall": 1.0}
    # a guide page is a topo line (Michel 2026-12-14): the old label reads as topo_line on both sides
    assert sc.score({"kind": "guide_page", "legibility": 2}, {"kind": "topo_line", "legibility": 2})["accuracy"] == 1.0
    assert sc.score({"kind": "topo_line", "legibility": 2}, {"kind": "guide_page", "legibility": 2})["accuracy"] == 1.0
    assert sc.disputes({"kind": "guide_page"}, {"kind": "topo_line"}) == [] and "guide_page" not in sc.KINDS
    # the printed credit is scored only where the gold states it (null: none printed)
    assert sc.score({"kind": "people", "legibility": 3, "printed_credit": "© A  Name"},
                    {"kind": "people", "legibility": 3, "printed_credit": " © A Name"})["credit_exact"] == 1.0
    assert sc.score({"kind": "people", "legibility": 3, "printed_credit": None},
                    {"kind": "people", "legibility": 3, "printed_credit": "www.example.com"})["credit_exact"] == 0.0
    assert sc.score({"kind": "people", "legibility": 3, "printed_credit": None},
                    {"kind": "people", "legibility": 3, "printed_credit": None})["credit_exact"] == 1.0
    assert "topo_recall" not in sc.score({"kind": "people", "legibility": 3}, {"kind": "people", "legibility": 3})
    # evalkit averages topo_recall over topo items only
    root = tmp_path / "agents"
    d = root / "picture"
    d.mkdir(parents=True)
    for f in ("prompt.md", "input.schema.json", "output.schema.json"):
        (d / f).write_text((AGENTS / "picture" / f).read_text())
    rows = [{"id": "a", "input": {"image_path": "/x/a.jpg"}, "expected": {"kind": "topo_line", "legibility": 3}},
            {"id": "b", "input": {"image_path": "/x/b.jpg"}, "expected": {"kind": "people", "legibility": 3}}]
    (tmp_path / "g.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    (tmp_path / "s.json").write_text(json.dumps({"dev": ["a", "b"], "test": []}))
    (d / "agent.json").write_text(json.dumps({"name": "picture", "model": "fake", "tools": ["Read"],
                                              "pass_marks": {"accuracy": 0.9, "topo_recall": 0.97},
                                              "gold": {"items": str(tmp_path / "g.jsonl"), "split": str(tmp_path / "s.json")}}))
    r = evalkit.run_eval("picture", sc.score, split="dev", agents_dir=root,
                         call=lambda p, m, t: '{"kind": "topo_line", "legibility": 3, "text": null, "printed_credit": null}')
    assert r["metrics"]["topo_recall"] == 1.0 and r["metrics"]["accuracy"] == 0.5 and r["status"] == "fail"


def test_gold_converters_on_a_fake_private_repo(tmp_path):
    ev = tmp_path / "evals"
    (ev / "extract").mkdir(parents=True)
    (ev / "extract" / "items.jsonl").write_text(json.dumps({"id": "e1", "source_url": "u", "text": PAGE}) + "\n")
    (ev / "extract" / "gold-dev.jsonl").write_text(json.dumps({"id": "e1", "routes": [
        {"name": "Via dei Sogni", "grade": {"value": "6b+", "system": "x"}, "length_m": 180, "pitches": 5,
         "pitch_list": [{"n": 1, "grade": "V+"}]}]}) + "\n")
    (ev / "extract" / "gold-test.jsonl").write_text("")
    (ev / "extract" / "split.json").write_text(json.dumps({"dev": ["e1"], "test": []}))
    (ev / "images").mkdir()
    (ev / "images" / "items.jsonl").write_text(json.dumps({"id": "img-1", "key": "http://k", "view": "img/1.jpg"}) + "\n")
    (ev / "images" / "items.jsonl").write_text("\n".join(json.dumps(x) for x in (
        {"id": "img-1", "key": "http://k", "view": "img/1.jpg"}, {"id": "img-2", "key": "http://k2", "view": "img/2.jpg"})) + "\n")
    (ev / "images" / "gold-dev.jsonl").write_text(json.dumps({"key": "http://k", "kind": "approach", "legible": 3}) + "\n"
                                                  + json.dumps({"key": "http://k2", "kind": "people", "legible": 3,
                                                                "printed_credit": "© Made Up"}) + "\n")
    (ev / "images" / "gold-test.jsonl").write_text("")
    (ev / "images" / "split.json").write_text(json.dumps({"dev": ["http://k"], "test": []}))
    _module(AGENTS / "routes_gold" / "gold.py").convert(ev)
    _module(AGENTS / "picture" / "gold.py").convert(ev)
    e = json.loads(store.read_bytes("_gold/routes/items.jsonl").decode().splitlines()[0])
    assert e["expected"]["routes"][0] == {"name": "Via dei Sogni", "grade": "6b+", "length_m": 180, "pitches": 5,
                                          "pitch_grades": {"1": "V+"}}
    jsonschema.validate(e["input"], json.loads((AGENTS / "description" / "input.schema.json").read_text()))
    p = json.loads(store.read_bytes("_gold/picture/items.jsonl").decode().splitlines()[0])
    assert p["expected"] == {"kind": "approach_photo", "legibility": 3} and p["input"]["image_path"].endswith("img/1.jpg")
    p2 = json.loads(store.read_bytes("_gold/picture/items.jsonl").decode().splitlines()[1])
    assert p2["expected"] == {"kind": "people", "legibility": 3, "printed_credit": "© Made Up"}
    assert store.read_json("_gold/picture/split.json")["dev"] == ["img-1"]


def test_run_can_label_the_page_pictures(research):
    (ca, raw), _ = research
    out = actions.dispatch("extract.run", HUMAN, research_id=RID, captures=[ca], leftovers=False, label_pictures=True)
    s = actions.dispatch("extract.get", HUMAN, research_id=RID, capture_id=ca)["pages"][0]
    label = {"kind": "topo_line", "legibility": 3, "text": None, "printed_credit": None}
    assert out["pages"] == 1 and list(s["picture_labels"].values()) == [label]
    # kept by picture too: a re-extraction without labelling no longer hides it
    actions.dispatch("extract.run", HUMAN, research_id=RID, captures=[ca], leftovers=False)
    assert actions.dispatch("extract.get", HUMAN, research_id=RID, capture_id=ca)["pages"][0]["picture_labels"] == {}
    kept = extract.picture_labels(RID)
    assert [v["label"] for v in kept.values()] == [label]
    from research.stages import webread
    assert [p["label"] for p in webread.pictures(HUMAN, RID, raw)["pictures"]] == [label]


def _labelling(monkeypatch, replies):
    """A research with one page and three pictures (one an SVG the agent cannot open);
    the picture agent answers from `replies` in turn."""
    store.write_json(f"{ids.research_prefix(RID)}/brief.json", {"research_id": RID, "languages": ["en"]})
    cid, raw = add_capture("example", "https://example.invalid/page", PAGE, pictures=["a.jpg", "b.jpg"])
    base = f"{ids.research_prefix(RID)}/capture/example"
    store.write_bytes(f"{base}/svg1.svg", b"<svg/>")
    store.write_json(f"{base}/svg1" + extract.MANIFEST_SUFFIX, {"capture_id": "svg1", "source": "example", "url": "u/s.svg",
                                                                "status": "ok", "content_type": "image/svg+xml",
                                                                "raw_key": f"{base}/svg1.svg", "parent": cid})
    calls = []

    def call(prompt, model, tools):
        calls.append(model)
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(extract, "CALL", call)
    return raw, calls


def test_label_pictures_labels_every_picture_once_and_resumes(monkeypatch):
    from research.core import agents
    ok = '{"kind": "topo_diagram", "legibility": 2, "text": "V+", "printed_credit": "© Made Up Guides"}'
    raw, calls = _labelling(monkeypatch, [ok, agents.UsageLimitError("usage limit: resets 5pm")])
    first = actions.dispatch("extract.label_pictures", HUMAN, research_id=RID)
    assert first["labelled"] == 1 and first["remaining"] == 1 and first["stopped"].startswith("usage limit")
    assert len(first["not_readable"]) == 1 and first["not_readable"][0].endswith(".svg")
    assert calls == ["haiku", "haiku"] and first["kinds"] == {"topo_diagram": 1} and first["printed_credit"] == 1
    kept = extract.picture_labels(RID)
    (pic, entry), = kept.items()
    assert entry["label"]["printed_credit"] == "© Made Up Guides" and entry["page"] == raw
    assert entry["agent_version"] and entry["model"] == "haiku" and entry["gate"] is None
    # resumed: only the picture left is asked about
    calls.clear()
    monkeypatch.setattr(extract, "CALL", lambda p, m, t: '{"kind": "junk", "legibility": 1, "text": null, "printed_credit": null}')
    again = actions.dispatch("extract.label_pictures", HUMAN, research_id=RID)
    assert again["labelled"] == 1 and again["already_labelled"] == 1 and again["remaining"] == 0 and not again["stopped"]
    assert extract.picture_labels(RID)[pic] == entry                      # the first label is untouched
    done = actions.dispatch("extract.label_pictures", HUMAN, research_id=RID)
    assert done["run"] is None and done["labelled"] == 0 and done["already_labelled"] == 2


def test_label_pictures_redoes_labels_of_an_older_agent_and_follows_the_gate(monkeypatch):
    from research.core import gate
    ok = '{"kind": "route_photo", "legibility": 3, "text": null, "printed_credit": null}'
    _labelling(monkeypatch, [ok] * 4)
    actions.dispatch("extract.label_pictures", HUMAN, research_id=RID, limit=1)
    doc = store.read_json(extract.labels_key(RID))
    for v in doc["labels"].values():
        v["agent_version"] = "older"
    store.write_json(extract.labels_key(RID), doc)
    out = actions.dispatch("extract.label_pictures", HUMAN, research_id=RID)
    assert out["already_labelled"] == 0 and out["labelled"] == 2
    # gate closed: refused unless ungated, and then every label says so
    store.delete("_evals/picture/2026-01-01-haiku-test.md")
    with pytest.raises(gate.GateClosed):
        actions.dispatch("extract.label_pictures", HUMAN, research_id=RID)
    doc = store.read_json(extract.labels_key(RID))
    for v in doc["labels"].values():
        v["agent_version"] = "older"
    store.write_json(extract.labels_key(RID), doc)
    _labelling(monkeypatch, [ok] * 2)
    out = actions.dispatch("extract.label_pictures", AGENT, research_id=RID, ungated=True)
    assert out["gate"] == "ungated" and out["labelled"] == 2
    assert {v["gate"] for v in extract.picture_labels(RID).values()} == {"ungated"}
    assert store.read_json(extract.labels_key(RID))["lineage"]["gate"] == "ungated"


# --- descent methods: the source's words, keyword tags only ------------------------

PAGE_DE = """Westwand, Via Erfunden, IV+, 200 m.
Abstieg: zu Fuß über das Band nach Norden, dann 2 x abseilen über die Schlucht.
Gut machbar dank vieler Abseilstellen.
Kein Abseilen über die Nordseite nötig.
Abseilstelle am großen Baum.
"""


def de_route(desc):
    return route("Via Erfunden", "Via Erfunden, IV+", descent=desc)


def de_descent(**kw):
    d = {"methods": [], "stations": [], "text": None, "steps": [], "abseil_count": None, "abseils": [],
         "rope_length": None, "pictures": [], "map_features": []}
    d.update(kw)
    return d


def run_de(desc):
    return read(inp(PAGE_DE, ()), source="ex", call=fake(reply([de_route(desc)], [])))


def test_interpreted_category_rejects_the_descent():
    # "mixed" (or "abseil") as a value: the page never says those words
    for word in ("mixed", "abseil"):
        got = run_de(de_descent(methods=[q(word, "zu Fuß über das Band nach Norden, dann 2 x abseilen")]))
        assert got["records"][0]["descent"] is None and got["descent_rejected"]


def test_two_stated_ways_down_are_two_tagged_facts():
    got = run_de(de_descent(methods=[q("zu Fuß über das Band nach Norden", "Abstieg: zu Fuß über das Band nach Norden"),
                                     q("2 x abseilen über die Schlucht", "dann 2 x abseilen über die Schlucht")]))
    d = got["records"][0]["descent"]
    assert d["method"] is None
    assert [(m["value"], m["tag"]["value"], m["tag"]["keyword"]) for m in d["methods"]] == [
        ("zu Fuß über das Band nach Norden", "walk_off", "zu fuss"),
        ("2 x abseilen über die Schlucht", "abseil", "abseilen")]
    assert all(m["tag"]["by"] == "keyword" for m in d["methods"])
    validate("native-record", got["records"][0])


def test_stations_are_not_an_abseil_method():
    # given as a station: kept as written, no method
    got = run_de(de_descent(stations=[q("dank vieler Abseilstellen", "Gut machbar dank vieler Abseilstellen.")]))
    d = got["records"][0]["descent"]
    assert d["methods"] == [] and d["stations"][0]["value"] == "dank vieler Abseilstellen"
    # given as a method anyway: the words stay, untagged
    got = run_de(de_descent(methods=[q("dank vieler Abseilstellen", "Gut machbar dank vieler Abseilstellen.")]))
    assert got["records"][0]["descent"]["methods"][0]["tag"] is None


def test_negated_method_is_untagged():
    got = run_de(de_descent(methods=[q("Kein Abseilen über die Nordseite nötig", "Kein Abseilen über die Nordseite nötig.")]))
    assert got["records"][0]["descent"]["methods"][0]["tag"] is None


@pytest.mark.parametrize("words,tag", [
    ("si scende in doppia lungo la via", "abseil"), ("3 doppie da 25 m", "abseil"), ("discesa a piedi", "walk_off"),
    ("rappel the route", "abseil"), ("walk off to the east", "walk_off"), ("lower off the chains", "lower_off"),
    ("descente en rappel", "abseil"), ("retour à pied par le sentier", "walk_off"),
    ("bajada destrepando por la canal", "scramble_down"), ("descens a peu pel camí", "walk_off"),
    ("baixada amb dos ràpels", "abseil"), ("spust po vrvi", "abseil"), ("über den Klettersteig", "via_ferrata"),
    ("abklettern über den Grat", "scramble_down"), ("dort seilen wir uns 20 m ab", "abseil"),
    ("Abstieg über den Normalweg", None), ("soste attrezzate per la calata", None), ("relais de rappel équipés", None),
    ("in doppia, poi a piedi", None),   # two methods in one phrase: left as written
])
def test_method_keywords(words, tag):
    t = extract.method_tag(words)
    assert (t and t["value"]) == tag
    assert "mixed" not in json.dumps(t)


def test_descent_map_feature_kind_comes_from_words():
    feats = [{"label": "Abseilstelle am großen Baum", "geometry": None, "quote": "Abseilstelle am großen Baum."},
             {"label": "großer Baum", "geometry": None, "quote": "Abseilstelle am großen Baum."}]
    d = run_de(de_descent(map_features=feats))["records"][0]["descent"]
    assert [f["kind"] for f in d["map_features"]] == ["abseil_anchor", "abseil_anchor"]  # quote says Abseilstelle
    feats = [{"label": "Band", "geometry": None, "quote": "über das Band nach Norden"}]
    d = run_de(de_descent(map_features=feats))["records"][0]["descent"]
    assert d["map_features"][0]["kind"] == "other"


def test_scorer_hard_fails_on_category_or_unbacked_tag():
    sc = _module(AGENTS / "routes_gold" / "scorer.py")
    rec = run_de(de_descent(methods=[q("zu Fuß über das Band nach Norden", "zu Fuß über das Band nach Norden")]))["records"][0]
    gold = {"routes": [{"name": "Via Erfunden", "grade": None, "length_m": None, "pitches": None}]}
    assert not sc.score(gold, {"records": [rec]})["hard_fail"]
    bad = json.loads(json.dumps(rec))
    bad["descent"]["methods"][0]["tag"] = {"value": "abseil", "by": "keyword", "keyword": "abseilen"}
    assert sc.score(gold, {"records": [bad]})["hard_fail"]
    bad = json.loads(json.dumps(rec))
    bad["descent"]["method"] = {"value": "mixed", "as_written": "x", "evidence": [{"capture": "c", "quote": "x"}]}
    assert sc.score(gold, {"records": [bad]})["hard_fail"]


# --- pitch count worked out in code ------------------------------------------------

def _pl(*nums):
    return [{"number": n} for n in nums]


@pytest.mark.parametrize("pitches,want", [
    (_pl(1, 2, 3, 4), 4),          # contiguous
    (_pl(3, 1, 2), 3),             # order does not matter
    (_pl(1), 1),                   # single pitch
    (_pl(1, 2, 5), None),          # gap
    (_pl(1, 2, 2, 3), None),       # duplicate
    (_pl(4), None),                # partial list: only "pitch 4 crux"
    (_pl(2, 3), None),             # partial: does not start at 1
    ([], None), (None, None),      # nothing listed
])
def test_derived_pitch_count(pitches, want):
    assert extract.derived_pitch_count(pitches) == want


def test_extraction_scorer_counts_pitches_only_from_a_complete_list():
    sc = _module(AGENTS / "routes_gold" / "scorer.py")
    rec = {"pitch_count": None, "pitches": _pl(1, 2, 3)}
    assert sc.pitch_count(rec) == 3
    assert sc.pitch_count({"pitch_count": None, "pitches": _pl(4)}) is None     # was max() = 4
    assert sc.pitch_count({"pitch_count": None, "pitches": _pl(1, 2, 5)}) is None
    assert sc.pitch_count({"pitch_count": {"value": 7}, "pitches": _pl(1, 2)}) == 7   # stated wins


# --- grades: the original first, then parts named for their own scale ---------------

def _grade(text, g):
    ck = extract.Checker(extract.ws(text), "cap", [], {})
    return ck.grade(g, "grade"), ck


def test_camptocamp_grade_line_keeps_every_part_under_its_own_key():
    line = "TD+ II/X2 P2/E1 A1/7a>6a"
    f, ck = _grade(f"La Voie {line} 300 m", {
        "value": "7a", "system": "french", "original": line, "quote": line,
        "parts": {"free": [{"value": "7a", "system": "french"}], "obligatory": "6a", "aid": "A1",
                  "alpine": "TD+", "commitment": "II", "objective_danger": "X2", "equipment": "P2",
                  "exposure": "E1"}})
    v = f["value"]
    assert v["original"] == line and v["value"] == "7a"
    assert v["parts"] == {"free": [{"value": "7a", "system": "french"}], "obligatory": "6a", "aid": "A1",
                          "alpine": "TD+", "british_adjectival": None, "commitment": "II",
                          "objective_danger": "X2", "equipment": "P2", "exposure": "E1", "other": [],
                          "unassigned": []}
    from research import grades
    assert grades.position_of(v) == grades.position("7a", "french")   # never the alpine or commitment grade


def test_two_systems_on_one_page_do_not_collide():
    """E1 is exposure on a Camptocamp line and the adjectival grade on a British one;
    a page printing both systems keeps both, each under its own key."""
    line = "E1 5b (French 6a, UIAA VI+)"
    f, _ = _grade(line, {"value": "E1 5b", "system": "british", "original": line, "quote": line,
                         "parts": {"british_adjectival": "E1",
                                   "free": [{"value": "5b", "system": "uk_technical"},
                                            {"value": "6a", "system": "french"},
                                            {"value": "VI+", "system": "uiaa"}]}})
    p = f["value"]["parts"]
    assert p["british_adjectival"] == "E1" and p["exposure"] is None
    assert [g["system"] for g in p["free"]] == ["uk_technical", "french", "uiaa"]
    alpine, _ = _grade("D 5a", {"value": "5a", "system": None, "original": "D 5a", "quote": "D 5a",
                               "parts": {"alpine": "D", "free": [{"value": "5a", "system": None}]}})
    assert alpine["value"]["parts"]["alpine"] == "D" and alpine["value"]["parts"]["british_adjectival"] is None


def test_grade_part_not_printed_is_dropped_never_filled_in():
    f, ck = _grade("Spigolo 6b+ 200 m", {
        "value": "6b+", "system": None, "original": "6b+", "quote": "Spigolo 6b+",
        "parts": {"free": [{"value": "6b+", "system": None}], "obligatory": "6b", "alpine": "TD", "aid": "A0"}})
    p = f["value"]["parts"]
    assert p["free"] == [{"value": "6b+", "system": None}]
    assert p["obligatory"] is None and p["alpine"] is None and p["aid"] is None   # "6b" is not a token of "6b+"
    assert ck.repairs == 3


def test_grade_passage_not_in_the_page_falls_back_to_the_grade_as_written():
    f, _ = _grade("Spigolo 6b+ 200 m", {"value": "6b+", "system": None, "original": "TD 6b+", "quote": "Spigolo 6b+",
                                        "parts": {"alpine": "TD", "free": [{"value": "6b+", "system": None}]}})
    assert f["value"]["original"] == "6b+" and f["value"]["parts"]["alpine"] is None


def test_scorer_counts_grade_parts_and_invented_parts():
    scorer = _module(AGENTS / "routes_gold" / "scorer.py")
    parts = {"free": [{"value": "6a", "system": None}], "obligatory": "5c", "aid": None, "alpine": "TD",
             "british_adjectival": None, "commitment": None, "objective_danger": None, "equipment": None,
             "exposure": "E1", "other": []}
    rec = {"name": {"value": "Voie"}, "grade": {"value": {"value": "6a", "system": None, "original": "x", "parts": parts}}}
    gold = {"routes": [{"name": "Voie", "grade": "6a", "grade_parts": {"free": "6a", "obligatory": "5c", "alpine": "TD+"}}]}
    m = scorer.score(gold, {"records": [rec]})
    assert m["grade"] == 1.0 and abs(m["grade_parts"] - 2 / 3) < 1e-9   # alpine TD != TD+
    assert m["invented"] == 1.0                                        # exposure, which gold does not print


def test_heights_are_kept_under_their_own_names_with_their_quotes():
    text = "Voie Test Dénivelé des difficultés: 200 m Dénivelé positif: 1072 m Altitude maximale: 2923 m"
    r = route("Voie Test", "Voie Test", heights={
        "climbing_height": {"value": 200, "unit": "m", "quote": "Dénivelé des difficultés: 200 m"},
        "elevation_gain": {"value": 1072, "unit": "m", "quote": "Dénivelé positif: 1072 m"},
        "elevation_max": {"value": 999, "unit": "m", "quote": "Altitude maximale: 2923 m"}})   # number not in its quote
    got = read(inp(text, pics=()), source="ex", call=fake(reply([r])))
    rec = got["records"][0]
    validate("native-record", rec)
    assert rec["length"] is None                                  # never filled from a height
    assert rec["heights"]["climbing_height"]["value"] == {"value": 200, "unit": "m"}
    assert rec["heights"]["elevation_gain"]["value"]["value"] == 1072
    assert rec["heights"]["elevation_max"] is None                # dropped: 999 is not in its quote


def test_ukc_gold_grade_parts_come_from_the_sites_own_grade_type():
    from research.agents.routes_gold import gold_ukc as U
    trad = {"gradetype": 2, "gradesystem": 2, "techgrade": "5a"}
    assert U.grade_parts(trad, "HVS 5a") == {"british_adjectival": "HVS", "free": "5a"}
    assert U.grade_parts({"gradetype": 2, "gradesystem": 2, "techgrade": None}, "VD") == {"british_adjectival": "VD"}
    assert U.grade_parts({"gradetype": 3, "gradesystem": 6, "techgrade": None}, "6b+") == {"free": "6b+"}
    assert U.grade_parts({"gradetype": 2, "gradesystem": 4, "techgrade": None}, "V+") is None   # a UIAA route filed under trad
    assert U.grade_parts({"gradetype": 12, "gradesystem": 17, "techgrade": None}, "AD+") is None
    assert U.grade_parts(trad, "HVS 5b") is None                                               # heading disagrees with the row


def test_hand_labelled_grade_parts_apply_only_when_confirmed():
    from research.agents.routes_gold import gold_parts as P
    assert P.symbols("6b/A2") == ["6b", "A2"] and P.symbols("V+, A0") == ["V+", "A0"] and P.symbols("6b+ (6a obl.)") == ["6b+", "6a", "obl"]
    assert [P.propose(s)["part"] for s in P.symbols("III, PD")] == ["free", "alpine"]
    assert P.propose("A2") == {"symbol": "A2", "part": "aid", "system": None}
    assert P.propose("6b")["system"] == "french" and P.propose("V+")["system"] == "uiaa" and P.propose("obl")["part"] == "not_a_grade"
    items = [{"source": "costa-blanca", "id": "x", "input": {"text": ""},
              "expected": {"routes": [{"name": "A", "grade": "6b/A2"}, {"name": "B", "grade": "V"},
                                                                {"name": "C", "grade": None}]}},
             {"source": "ukc", "expected": {"routes": [{"name": "D", "grade": "6b/A2"}]}}]
    labels = {"6b/A2": {"confirmed": True, "symbols": [{"symbol": "6b", "part": "free", "system": "french"},
                                                       {"symbol": "A2", "part": "aid", "system": None}]},
              "V": {"confirmed": False, "symbols": [{"symbol": "V", "part": "free", "system": "uiaa"}]}}
    assert P.apply(items, labels) == 1
    a, b, c = items[0]["expected"]["routes"]
    assert a["grade_parts"] == {"free": "6b", "aid": "A2"}
    assert "grade_parts" not in b and "grade_parts" not in c            # unconfirmed or no grade: not scored
    assert "grade_parts" not in items[1]["expected"]["routes"][0]        # another source is never touched
    assert P.parts_of({"symbols": [{"symbol": "6a", "part": "obligatory"}, {"symbol": "obl", "part": "not_a_grade"}]}) == {"obligatory": "6a"}


def test_a_route_whose_page_prints_more_than_the_gold_grade_gets_its_own_label():
    from research.agents.routes_gold import gold_parts as P
    page = "Vía Arad\nFicha\nGrado (guía)\n6b+ (6a obl.)\nLibre\n6b+\nObligado\n6a\nLongitud 200 m"
    plain = "Diables\nGrado\n6b+\nLongitud 150 m"
    assert "obl" in P.says_more(page, "Vía Arad", "6b+") and P.says_more(plain, "Diables", "6b+") == []
    items = [{"source": "costa-blanca", "id": "ext-a", "input": {"text": page}, "expected": {"routes": [{"name": "Vía Arad", "grade": "6b+"}]}},
             {"source": "costa-blanca", "id": "ext-b", "input": {"text": plain}, "expected": {"routes": [{"name": "Diables", "grade": "6b+"}]}}]
    shared = {"6b+": {"confirmed": True, "symbols": [{"symbol": "6b+", "part": "free", "system": "french"}]}}
    assert P.apply(items, shared) == 1                                   # the shared label never reaches the richer page
    assert "grade_parts" not in items[0]["expected"]["routes"][0]
    assert items[1]["expected"]["routes"][0]["grade_parts"] == {"free": "6b+"}
    own = dict(shared, **{P.route_key("ext-a", "Vía Arad"): {"confirmed": True, "symbols": [
        {"symbol": "6b+", "part": "free", "system": "french"}, {"symbol": "6a", "part": "obligatory", "system": None}]}})
    assert P.apply(items, own) == 2
    assert items[0]["expected"]["routes"][0]["grade_parts"] == {"free": "6b+", "obligatory": "6a"}


def test_every_grade_printed_must_be_listed_what_is_left_over_is_recorded():
    """The Via Arad mistake: the page prints "6b+ (6a obl.)" and a reading that keeps only
    6b+ is incomplete. Code lists what was left out; it never assigns it."""
    line = "6b+ (6a obl.)"
    f, ck = _grade(line, {"value": "6b+", "system": None, "original": line, "quote": line,
                          "parts": {"free": [{"value": "6b+", "system": None}]}})
    assert f["value"]["parts"]["unassigned"] == ["6a"] and f["value"]["parts"]["obligatory"] is None
    assert any("not listed" in n for n in ck.notes)
    full, _ = _grade(line, {"value": "6b+", "system": None, "original": line, "quote": line,
                            "parts": {"free": [{"value": "6b+", "system": None}], "obligatory": "6a"}})
    assert full["value"]["parts"]["unassigned"] == []
    c2c = "TD+ II/X2 P2/E1 A1/7a>6a"
    part, _ = _grade(c2c, {"value": "7a", "system": None, "original": c2c, "quote": c2c,
                           "parts": {"free": [{"value": "7a", "system": None}], "alpine": "TD+"}})
    assert part["value"]["parts"]["unassigned"] == ["II", "X2", "P2", "E1", "A1", "6a"]
    from research import grades
    assert grades.unassigned("6a/6a+", {"free": [{"value": "6a/6a+", "system": None}]}) == []
    assert grades.unassigned("Grado 6b+ 200 m 4 largos", {"free": [{"value": "6b+", "system": None}]}) == []


def test_gold_audit_flags_routes_whose_page_prints_more_grades_than_the_gold_lists():
    from research.agents.routes_gold import gold_parts as P
    rich = "Vía Arad\nGrado (guía)\n6b+ (6a obl.)\nLibre\n6b+\nObligado\n6a"
    items = [{"id": "a", "source": "ukc", "input": {"text": rich},
              "expected": {"routes": [{"name": "Vía Arad", "grade": "6b+", "grade_parts": {"free": "6b+"}}]}},
             {"id": "b", "source": "ukc", "input": {"text": "Diables\nGrado\n6b+"},
              "expected": {"routes": [{"name": "Diables", "grade": "6b+", "grade_parts": {"free": "6b+"}}]}},
             {"id": "c", "source": "camptocamp", "input": {"text": rich},
              "expected": {"routes": [{"name": "Vía Arad", "grade": "6b+", "grade_parts": {"free": "6b+", "obligatory": "6a"}}]}}]
    rep = P.audit(items)
    assert rep["by_source"]["ukc"] == {"routes": 2, "flagged": 1, "parts_dropped": 1}
    assert "grade_parts" not in items[0]["expected"]["routes"][0]        # not scored until a person lists them all
    assert items[1]["expected"]["routes"][0]["grade_parts"] == {"free": "6b+"}
    assert items[2]["expected"]["routes"][0]["grade_parts"]["obligatory"] == "6a"   # site data lists every part: kept
    assert [f["id"] for f in rep["flagged"]] == ["a"]


def test_sheet_prefills_grades_a_fact_box_gives_on_their_own_rows():
    from research.agents.routes_gold import gold_parts as P
    box = "Ficha\nGrado (guía)\nV/A2\nLibre\nV\nArtificial\nA2\nObligado\n6a\nLongitud\n110 m"
    have = [P.propose(s) for s in P.symbols("V")]
    assert P.labelled_rows(box, have) == [{"symbol": "6a", "part": "obligatory", "system": None},
                                          {"symbol": "A2", "part": "aid", "system": None}]
    assert P.labelled_rows("Artificial\nno", have) == []            # a word is not a grade


def test_scorer_reads_a_combined_gold_grade_against_the_printed_passage():
    """Gold "6b/A2" and a record with value "6b", original "6b/A2" are the same reading."""
    sc = _module(AGENTS / "routes_gold" / "scorer.py")

    def rec(value, original):
        return {"name": {"value": "Voie"}, "grade": {"value": {"value": value, "system": None, "original": original}}}
    gold = lambda g: {"routes": [{"name": "Voie", "grade": g}]}  # noqa: E731
    assert sc.score(gold("6b/A2"), {"records": [rec("6b", "6b/A2")]})["grade"] == 1.0
    assert sc.score(gold("V/A2"), {"records": [rec("V", "Grado (guía) V/A2 Libre V Artificial A2")]})["grade"] == 1.0
    assert sc.score(gold("III, PD"), {"records": [rec("IIIº", "IIIº, PD")]})["grade"] == 1.0
    assert sc.score(gold("6b/A2"), {"records": [rec("6a", "6a 6b/A2")]})["grade"] == 0.0      # value is not one of the gold's symbols
    assert sc.score(gold("6b/A2"), {"records": [rec("6b", "6b")]})["grade"] == 0.0            # the aid grade was never read
    assert sc.score(gold("6b"), {"records": [rec("6b+", "6b+")]})["grade"] == 0.0
    assert sc.score(gold("6b"), {"records": [{"name": {"value": "Voie"}, "grade": {"value": {"value": "6b", "system": None}}}]})["grade"] == 1.0


def test_multi_route_gold_sheet_saves_cleans_and_builds_confirmed_pages_only(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    from research.agents.routes_gold import gold_multi as M
    from research.core import store
    a, b = M.page_id("https://blog.example/a"), M.page_id("https://blog.example/b")
    store.write_json(M.PAGES, {a: {"url": "https://blog.example/a", "domain": "blog.example", "text": "Via Uno 6a 120 m",
                                   "proposal": [{"name": "Via Uno", "grade": "6a", "length_m": 120, "pitches": None}]},
                               b: {"url": "https://blog.example/b", "domain": "blog.example", "text": "x", "proposal": []}})
    assert [c["routes"][0]["name"] for c in M.cards() if c["routes"]] == ["Via Uno"]          # the proposal, until a label exists
    M.save({"id": a, "confirmed": True, "note": "", "routes": [
        {"name": " Via Uno ", "grade": "6a", "length_m": "120", "pitches": ""},
        {"name": "Via Dos", "grade": "", "length_m": "abc", "pitches": "4"}, {"name": "  ", "grade": "7a"}]})
    M.save({"id": b, "confirmed": False, "routes": [{"name": "Nope", "grade": "5"}]})
    with pytest.raises(ValueError):
        M.save({"id": "other", "routes": []})
    assert M.build() == {"items": 1, "routes": 2}
    item = json.loads(store.read_bytes(f"{M.OUT}/multi-items.jsonl").decode().splitlines()[0])
    assert item["source"] == "web-multi" and item["expected"]["routes"] == [
        {"name": "Via Uno", "grade": "6a", "length_m": 120, "pitches": None, "pitch_grades": None},
        {"name": "Via Dos", "grade": None, "length_m": None, "pitches": 4, "pitch_grades": None}]
    assert store.read_json(f"{M.OUT}/multi-split.json") == {"dev": [a], "test": []}     # never a held-back case


def test_scorer_does_not_score_or_count_pitch_grades_the_gold_did_not_label():
    sc = _module(AGENTS / "routes_gold" / "scorer.py")
    rec = {"name": {"value": "Voie"}, "pitches": [{"number": 1, "grade": {"value": {"value": "6a", "system": None}}}]}
    assert sc.score({"routes": [{"name": "Voie", "pitches": 1, "pitch_grades": None}]}, {"records": [rec]})["invented"] == 0.0
    assert sc.score({"routes": [{"name": "Voie", "pitches": 1, "pitch_grades": {}}]}, {"records": [rec]})["invented"] == 1.0


def test_scorer_calls_only_a_stated_pitch_count_invented():
    """Code works a count out from a complete pitch list. Where the gold has no count,
    that derived count is not the agent's claim; a count the agent stated is."""
    sc = _module(AGENTS / "routes_gold" / "scorer.py")
    listed = {"name": {"value": "Voie"}, "pitches": [{"number": 1}, {"number": 2}]}
    stated = {**listed, "pitch_count": {"value": 2}}
    gold = {"routes": [{"name": "Voie", "pitches": None, "pitch_grades": None}]}
    assert sc.score(gold, {"records": [listed]})["invented"] == 0.0
    assert sc.score(gold, {"records": [stated]})["invented"] == 1.0
    # and a gold count is still met by the derived one
    assert sc.score({"routes": [{"name": "Voie", "pitches": 2, "pitch_grades": None}]}, {"records": [listed]})["pitches"] == 1.0


def test_a_word_is_never_kept_as_a_grade_and_an_extra_height_is_not_called_invented():
    f, ck = _grade("L4 Marche vers le relais", {"value": "Marche", "system": None, "original": "Marche", "quote": "L4 Marche", "parts": {}})
    assert f is None and any("not a grade" in n for n in ck.notes)
    f, ck = _grade("Esposizioni: E 6a", {"value": "6a", "system": None, "original": "E 6a", "quote": "Esposizioni: E 6a",
                                          "parts": {"free": [{"value": "6a", "system": None}], "exposure": "E"}})
    assert f["value"]["parts"]["exposure"] is None                   # East is not an exposure grade
    sc = _module(AGENTS / "routes_gold" / "scorer.py")
    rec = {"name": {"value": "Voie"}, "heights": {"climbing_height": {"value": {"value": 480, "unit": "m"}},
                                                  "climbing_start_elevation": {"value": {"value": 3100, "unit": "m"}}}}
    m = sc.score({"routes": [{"name": "Voie", "heights_m": {"climbing_height": 480}}]}, {"records": [rec]})
    assert m["heights"] == 1.0 and m["invented"] == 0.0 and m["extra_heights"] == 1.0


# --- a number the page says is approximate (accepted by Michel, 2026-12-07) ----------------

@pytest.mark.parametrize("value, quote, text, want", [
    (7, "circa 7 tiri", "", True),
    (250, "ca. 250 m", "", True),
    (45, "about 45 minutes", "", True),
    (30, "env. 30 m", "", True),
    (7, "7 tiri", "La via ha circa 7 tiri di corda.", True),        # the word stands on the page just before the quote
    (7, "7 tiri", "La via ha 7 tiri di corda.", False),
    (30, "3 doppie da 30 m", "circa 3 doppie da 30 m", False),       # "circa" belongs to the 3, not to the 30
    (3, "3 doppie da 30 m", "circa 3 doppie da 30 m", True),
    (200, "200 m", "", False),                                       # a round number is not approximate
    (60, "corde da 60 m, circa", "", False),                         # only a word right before the number counts
])
def test_approximate_is_read_from_the_word_beside_the_number(value, quote, text, want):
    assert extract.approximate(value, quote, text) is want


def test_checker_marks_an_approximate_number_and_the_record_stays_valid():
    ck = extract.Checker("Sviluppo circa 180 m. Discesa: circa 3 doppie da 30 m, corde da 60 m.", "cap/x.html", [], {})
    length = ck.quantity({"value": 180, "unit": "m", "quote": "180 m"}, "length")
    assert length["approximate"] is True
    assert ck.count({"value": 3, "quote": "3 doppie"}, "abseils")["approximate"] is True      # never dropped on a descent number
    assert "approximate" not in ck.quantity({"value": 60, "unit": "m", "quote": "corde da 60 m"}, "rope")
    rec = read(inp(), source="ex", call=fake(reply([sogni()])))["records"][0]
    rec["length"] = {**rec["length"], "approximate": True}
    validate("native-record", rec)


# --- a route nobody has climbed yet (accepted by Michel, 2026-12-07) -----------------------

PAGE_PROJ = """Sector Imaginario
11. Vía Clara 6b 25 m
12. Proyecto 8a? 30 m
13. Project X 7a 20 m
14. Línea Nueva (proyecto) 7c+? 28 m
"""


def _proj(name, grade, quote):
    r = route(name, quote)
    r["grade"] = {"value": grade, "system": None, "original": grade, "parts": {}, "quote": quote}
    return r


def test_a_project_is_marked_by_code_and_its_grade_is_only_proposed():
    rows = [_proj("Vía Clara", "6b", "11. Vía Clara 6b 25 m"), _proj("Proyecto", "8a?", "12. Proyecto 8a? 30 m"),
            _proj("Project X", "7a", "13. Project X 7a 20 m"), _proj("Línea Nueva", "7c+?", "14. Línea Nueva (proyecto) 7c+? 28 m")]
    got = read(inp(PAGE_PROJ, ()), source="ex", call=fake(reply(rows)))
    by = {r["name"]["value"]: r for r in got["records"]}
    assert by["Vía Clara"].get("status") is None and by["Vía Clara"]["grade"]["value"]["value"] == "6b"
    p = by["Proyecto"]
    assert p["status"]["value"] == "project" and p["status"]["as_written"] == "Proyecto" and p["grade"] is None
    assert p["proposed_grade"]["value"]["value"] == "8a?" and "Proyecto" in p["status"]["evidence"][0]["quote"]
    assert by["Project X"].get("status") is None and by["Project X"]["grade"] is not None      # a name, not a status
    n = by["Línea Nueva"]
    assert n["status"]["value"] == "project" and n["grade"] is None and n["proposed_grade"] is not None
    for r in got["records"]:
        validate("native-record", r)


def test_a_pitch_the_page_calls_the_crux_is_marked_by_code():
    """Accepted by Michel 2026-12-07. From a fixed word list, with the quote; never when the
    page says the crux is somewhere else; code never picks between two."""
    def p(grade_quote=None, text=None):
        f = lambda q: {"value": q, "as_written": q, "evidence": [{"capture": "c", "quote": q}]}
        return {"number": 1, "grade": f(grade_quote) if grade_quote else None, "description": f(text) if text else None}
    m = extract.crux_mark(p(grade_quote="L6 4b (crux)"))
    assert m == {"value": "crux", "as_written": "crux", "evidence": [{"capture": "c", "quote": "L6 4b (crux)"}]}
    assert extract.crux_mark(p(text="L2 5c corto, un Paso Clave explosivo"))["as_written"] == "Paso Clave"
    assert extract.crux_mark(p(text="Die Schlüsselstelle am Überhang."))["as_written"] == "Schlüsselstelle"
    assert extract.crux_mark(p(text="Le pas clé, en dalle."))["as_written"] == "pas clé"
    assert extract.crux_mark(p(text="Il passo chiave è protetto da un chiodo."))["as_written"] == "passo chiave"
    for elsewhere in ("Easier than the crux.", "Not the crux but sustained.", "The crux is on pitch 4, this is a warm-up.",
                      "Le pas clé est en L3.", "Cruxifix corner, steep.", "A fine crack pitch."):
        assert extract.crux_mark(p(text=elsewhere)) is None, elsewhere
    assert extract.crux_mark(p()) is None


def test_ropes_needed_are_read_by_code_from_the_records_own_sentences():
    """Accepted by Michel 2026-12-07: "yes 50 but also you have to have 2, climbing with half rope"."""
    f = lambda v: {"value": v, "as_written": v, "evidence": [{"capture": "cap", "quote": v}]}
    rec = {"capture": "cap", "language": "it", "gear": f("Normale dotazione alpinistica. 2 mezze corde da 50 m."),
           "descent": {"rope_length": {"value": {"value": 50, "unit": "m"}, "as_written": "50 m",
                                       "evidence": [{"capture": "cap", "quote": "2 mezze corde da 50 m"}]},
                       "text": f("Calata in corda doppia da 25 m fino alla cengia."), "steps": []},
           "protection": None}
    got = extract.ropes_needed(rec)
    assert len(got) == 1                                  # the gear sentence repeats the rope length's quote: once
    r = got[0]
    assert (r["value"], r["count"], r["kind"], r["length_m"]) == ("2 mezze corde da 50 m", 2, "half", 50.0)
    assert r["tag"] == {"value": "2 half ropes of 50 m", "by": "keyword", "keyword": "2 mezze corde"}
    assert r["evidence"] == [{"capture": "cap", "quote": "2 mezze corde da 50 m"}]
    assert extract.ropes_needed({"capture": "cap", "gear": f("Rope: 60 m. Ten quickdraws."), "descent": None}) == []


def test_a_usage_limit_stops_the_run_and_leaves_the_pages_waiting(monkeypatch):
    """The usage limit is not a fault of a page: the run stops, nothing is marked failed,
    and the next run reads the same pages (found on the Altea end-to-end run, 2026-12-11)."""
    from research.core import agents
    add_capture("ex", "https://example.invalid/a", PAGE)
    add_capture("ex", "https://example.invalid/b", PAGE)

    def limited(prompt, model, tools):
        raise agents.UsageLimitError("usage limit: resets 12:50pm")
    monkeypatch.setattr(extract, "CALL", limited)
    r = actions.dispatch("extract.run", HUMAN, research_id=RID, leftovers=False)
    assert r["stopped"].startswith("usage limit") and r["pages"] == 0 and r["failed"] == []
    monkeypatch.setattr(extract, "CALL", as_topics(fake(reply([sogni()]))))
    assert actions.dispatch("extract.run", HUMAN, research_id=RID, leftovers=False)["pages"] == 2


def test_label_pictures_says_where_it_is_while_it_runs_and_stops_when_it_ends(monkeypatch):
    from research.core import progress
    ok = '{"kind": "topo_diagram", "legibility": 2, "text": null, "printed_credit": null}'
    _labelling(monkeypatch, [ok, ok])
    seen = []

    def call(p, m, t):
        seen.append(actions.dispatch("research.status", HUMAN, research_id=RID)["now"].get("extract"))
        return ok
    monkeypatch.setattr(extract, "CALL", call)
    actions.dispatch("extract.label_pictures", HUMAN, research_id=RID)
    assert seen and seen[0]["step"] == "Labelling pictures" and seen[0]["total"] == len(seen)
    assert progress.get(RID) == {}

"""The whole chain through `dispatch` only: brief -> survey -> leads -> roster -> capture ->
extract -> match -> confirm -> normalise -> review -> publish -> lineage.trace.

No network and no model: a fake geocoder, fake search backend, fake HTTP client (two small
climbing sites), fake ingest run, and fake `claude` calls returning canned agent outputs.
No agent has a passing eval here, so every agent-backed stage runs with ungated=true and
publishing needs a human's accept_ungated=true.
"""
import json
import re
from pathlib import Path

import httpx
import pytest

from ingest import runstore
from research import fetch, mcp_server, search
from research.core import actions, gate, ids, lineage, store
from research.core.actions import PermissionDenied
from research.core.schemas import validate
from research.stages import brief, capture, extract, match, normalise, roster, survey
from research.tests.conftest import AGENT, HUMAN, as_topics, clear_safety
from research.tests.test_brief import fake_geocoder

FIX = Path(__file__).parent / "fixtures"
C2C = json.loads((FIX / "camptocamp_summit.json").read_text())
C2C_ITEM = {"kind": "crag", "id": "40595", "name": "Cima Grande di Lavaredo",
            "lat": 46.6195, "lon": 12.3024, "wtyp": "summit"}

SITE_A = "https://alpi.example/vie/spigolo-giallo"        # Italian, states the descent
SITE_B = "https://climbs.example/routes/yellow-edge"      # English, other length and grade
SHOP = "https://shop.example/guidebooks"
PAGES = {
    SITE_A: b"""<html><head><title>Spigolo Giallo</title></head><body><nav>Menu</nav><main>
<h1>Spigolo Giallo</h1>
<p>Cima Piccola. Difficolt\xc3\xa0 VI-, sviluppo 330 m, 12 tiri.</p>
<p>Parcheggio al Rifugio Auronzo, 46\xc2\xb036'44"N 12\xc2\xb017'44"E.</p>
<p>Discesa: in doppia lungo la via normale, 8 doppie.</p>
<p>Soste di calata attrezzate con anelli.</p>
<figure><img src="/img/topo.jpg" width="400" alt="Topo dello Spigolo Giallo">
<figcaption>Topo: lo Spigolo Giallo sulla Cima Piccola</figcaption></figure>
<img src="/img/flag-it.png" width="16" height="11">
<table class="infobox"><tr><td><img src="/img/dolomites_location_map.png" width="300"></td></tr></table>
</main></body></html>""",
    SITE_B: b"""<html><head><title>Yellow Edge</title></head><body><main>
<h1>Yellow Edge</h1><p>Cima Piccola. Grade VI, 350 m, 12 pitches.</p>
</main></body></html>""",
    "https://alpi.example/img/topo.jpg": b"\xff\xd8topo-jpeg",
}
TYPES = {"jpg": "image/jpeg", "png": "image/png"}


# -- fakes -----------------------------------------------------------------------------

def _input(prompt: str) -> dict:
    return json.loads(prompt.split("```json\n", 1)[1].split("\n```", 1)[0])


def judge_leads(prompt, model, tools):
    inp = _input(prompt)
    return json.dumps({"leads": [
        {"url": r["url"], "title": r["title"], "keep": "shop" not in r["url"], "kind": "website",
         "language": r["lang"], "topic": "crags_routes", "reason": "route page", "from_results": True}
        for r in inp["results"]]})


SEEN = {}


def _route(name, grade, grade_q, length, length_q, pitches_q, descent=None, parking=None, pictures=()):
    return {"name": {"value": name, "quote": name}, "link_up": None,
            "crag": {"value": "Cima Piccola", "quote": "Cima Piccola."}, "sector": None,
            "grade": {"value": grade, "system": "UIAA", "original": grade, "parts": {}, "quote": grade_q},
            "length": {"value": length, "unit": "m", "quote": length_q},
            "pitch_count": {"value": 12, "quote": pitches_q}, "pitches": [], "gear": None,
            "approach": None, "parking": parking, "descent": descent, "access_text": None,
            "restriction_text": None, "first_ascent": None, "description": None, "pictures": list(pictures)}


def extraction(prompt, model, tools):
    inp = _input(prompt)
    if "records" in inp:                          # the leftovers check
        return json.dumps({"leftovers": []})
    SEEN[inp["url"]] = inp
    if inp["url"] == SITE_A:
        topo = [p["picture"] for p in inp["pictures"] if (p.get("caption") or "").startswith("Topo")]
        parking = {"text": None, "time": None, "steps": [], "pictures": [], "map_features": [
            {"kind": "parking", "label": "Rifugio Auronzo", "geometry": {"type": "Point", "coordinates": [12.29556, 46.61222]},
             "quote": "Parcheggio al Rifugio Auronzo, 46°36'44\"N 12°17'44\"E."}]}
        descent = {"methods": [{"value": "in doppia lungo la via normale",
                                "quote": "Discesa: in doppia lungo la via normale, 8 doppie."}],
                   "stations": [{"value": "Soste di calata attrezzate con anelli",
                                 "quote": "Soste di calata attrezzate con anelli."}],
                   "text": "Discesa: in doppia lungo la via normale, 8 doppie.", "steps": [],
                   "abseil_count": {"value": 8, "quote": "8 doppie"}, "abseils": [], "rope_length": None,
                   "pictures": [], "map_features": []}
        r = _route("Spigolo Giallo", "VI-", "Difficoltà VI-", 330, "sviluppo 330 m", "12 tiri",
                   descent, parking, topo)
        return json.dumps({"language": "it", "routes": [r], "names_only": []})
    r = _route("Yellow Edge", "VI", "Grade VI", 350, "350 m", "12 pitches")
    return json.dumps({"language": "en", "routes": [r], "names_only": []})


def matcher(prompt, model, tools):
    recs = _input(prompt)["records"]
    ours = [r["ref"] for r in recs if r["url"] in (SITE_A, SITE_B)]
    return json.dumps({"verdict": "same", "score": 0.95, "exclude": [r["ref"] for r in recs if r["ref"] not in ours],
                       "reasons": [f"{' and '.join(ours)}: Spigolo Giallo is the Yellow Edge, same crag and pitches"]})


def translate(language, fields):
    return {f["id"]: f"(en) {f['text']}" for f in fields}


@pytest.fixture
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(brief, "GEOCODER", fake_geocoder)
    monkeypatch.setattr(search, "ROBOTS_FETCH", lambda url: (404, ""))
    monkeypatch.setitem(search.BACKENDS, "fake", lambda q, lang, num: (b"raw", "txt", [
        {"title": "Spigolo Giallo", "url": SITE_A, "snippet": "", "date": None},
        {"title": "Yellow Edge", "url": SITE_B, "snippet": "", "date": None},
        {"title": "Shop", "url": SHOP, "snippet": "", "date": None}]))
    monkeypatch.setattr(survey, "AGENT_CALL", judge_leads)
    monkeypatch.setattr(runstore, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(roster, "LEGACY_DIR", tmp_path / "absent")

    def fake_ingest(bbox, sources, caps):
        run = runstore.Run.create(bbox, list(sources), caps, {})
        run.save_raw("camptocamp", C2C_ITEM, C2C)
        for s in sources:
            run.set_status(s, "done")
        return run.run_id
    monkeypatch.setattr(roster, "INGEST", fake_ingest)

    requests = []

    def handler(request: httpx.Request):
        url = str(request.url)
        requests.append(url)
        if url.endswith("/robots.txt") or url not in PAGES:
            return httpx.Response(404)
        ct = TYPES.get(url.rsplit(".", 1)[-1], "text/html")
        return httpx.Response(200, headers={"content-type": ct}, content=PAGES[url])
    monkeypatch.setattr(capture, "CLIENT", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(capture, "PERMISSION", lambda url: {"status": "allowed", "reason": "test"})
    monkeypatch.setattr(capture, "SEARCH_API", None)
    monkeypatch.setenv("RESEARCH_SOURCE_PLANS_DIR", str(tmp_path / "source_plans"))
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    monkeypatch.setattr(extract, "CALL", as_topics(extraction))
    monkeypatch.setattr(match, "CALL", matcher)
    monkeypatch.setattr(normalise, "TRANSLATE", translate)
    SEEN.clear()
    return requests


# -- checks ----------------------------------------------------------------------------

RUN = re.compile(r"^[a-z]+-[0-9]+$")


def kind_of(key: str, rid: str) -> str | None:
    p = f"research/{rid}/"
    if key.startswith("record/"):
        return "curated-record"
    rest = key[len(p):]
    if rest in ("brief.json", "leads.json", "roster.json"):
        return rest[:-5]
    if key.endswith(".capture.json"):
        return "capture"
    if rest.startswith("extract/") and not key.rsplit("/", 1)[1].startswith("_"):
        return "native-record"
    if rest.startswith("match/groups/"):
        return "match-group"
    if rest.startswith("draft/") and normalise.is_draft_key(key):
        return "draft"
    return None


def check_artefacts(rid: str) -> dict:
    """Every artefact validates and carries the research id and its run."""
    counts = {}
    keys = store.list_keys(f"research/{rid}") + store.list_keys("record")
    for k in keys:
        if k.endswith((lineage.SIDECAR, ".jsonl")) or "/runs/" in k or k.endswith(("/match/current.json", "/match/config.json")):
            continue
        env = lineage.read(k)   # JSON artefacts carry it; raw bytes (even raw .json payloads) have a sidecar
        assert env, f"{k} has no lineage"
        kind = None if store.exists(k + lineage.SIDECAR) else kind_of(k, rid)
        if kind:
            validate(kind, store.read_json(k))
            counts[kind] = counts.get(kind, 0) + 1
        assert env["research_id"] == rid and RUN.match(env["run"]), (k, env)
    return counts


def human_only() -> list[str]:
    return [n for n, who in actions.permissions().items() if who == ["human"]]


# -- the chain -------------------------------------------------------------------------

def test_whole_chain_through_dispatch(offline):
    requests = offline
    d = actions.dispatch

    # 1 brief
    rid = d("brief.open", AGENT, place="Tre Cime di Lavaredo", radius_km=6)["research_id"]

    # 2 survey: the gate is closed (no agent passed its eval): refused unless ungated
    with pytest.raises(gate.GateClosed):
        d("survey.run", AGENT, research_id=rid, backend="fake", lenses=["crags"])
    s = d("survey.run", AGENT, research_id=rid, backend="fake", lenses=["crags"], ungated=True)
    assert s["gate"] == "ungated" and lineage.read(s["report"])["gate"] == "ungated"
    leads = {x["url"]: x for x in d("leads.list", AGENT, research_id=rid)["leads"]}
    assert SITE_A in leads and SITE_B in leads and SHOP not in leads
    for url in (SITE_A, SITE_B):
        d("leads.approve", AGENT, research_id=rid, lead_id=leads[url]["id"])

    # inbox: before capture, the search queue waits for a budget, nothing else for a human yet
    box = d("inbox.list", AGENT, research_id=rid)
    assert {i["kind"] for i in box["waiting_for_human"]} <= {"search_budget", "books_to_buy", "sites_by_hand",
                                                              "vocabulary_to_approve",
                                                              "test_answers_to_judge",
                                                              "gold_to_label"}   # shared by every research, block nothing

    # 3 roster from a fake ingest run
    r = d("roster.build", AGENT, research_id=rid)
    assert r["routes"] > 0

    # 4 capture: two sites; the topo is captured with its caption, the flag and the infobox map are not
    c = d("capture.run", AGENT, research_id=rid)
    assert c["fetched_leads"] == 2 and c["failed_leads"] == 0
    assert not any("flag" in u or "location_map" in u for u in requests)
    topo = next(m for m in capture.manifests(rid) if m["url"].endswith("/img/topo.jpg"))
    assert topo["caption"] == "Topo: lo Spigolo Giallo sulla Cima Piccola" and topo["alt"] == "Topo dello Spigolo Giallo"
    assert "Discesa" in topo["nearby"] or "Parcheggio" in topo["nearby"]

    # 5 extract: picture context reaches the agent; DMS coordinates survive the quote check
    with pytest.raises(gate.GateClosed):
        d("extract.run", AGENT, research_id=rid)
    e = d("extract.run", AGENT, research_id=rid, ungated=True)
    assert e["pages"] == 2 and e["repairs"] == 0 and e["descent_rejected"] == [], e
    assert SEEN[SITE_A]["pictures"][0]["caption"].startswith("Topo")
    recs = extract.current_records(rid)
    rec_a = next(k for k, v in recs.items() if v["source_url"] == SITE_A)
    rec_b = next(k for k, v in recs.items() if v["source_url"] == SITE_B)
    a = recs[rec_a]
    feat = a["parking"]["map_features"][0]
    assert feat["geometry"]["coordinates"] == [12.29556, 46.61222]
    assert "46°36'44\"" in feat["evidence"][0]["note"]
    assert a["pictures"][0]["caption"].startswith("Topo")
    assert lineage.read(rec_a)["gate"] == "ungated"

    # 6 match: the agent proposes the pair; an agent cannot confirm it; a human does
    with pytest.raises(gate.GateClosed):
        d("match.run", AGENT, research_id=rid)
    m = d("match.run", AGENT, research_id=rid, ungated=True)
    assert m["proposed"] == 1
    group = d("match.list", AGENT, research_id=rid, state="proposed")["groups"][0]
    assert sorted(group["records"]) == sorted([rec_a, rec_b])
    assert lineage.read(group["key"])["gate"] == "ungated"
    assert "matches_to_confirm" in {i["kind"] for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"]}
    with pytest.raises(PermissionDenied):
        d("match.confirm", AGENT, research_id=rid, group_id=group["id"])
    d("match.confirm", HUMAN, research_id=rid, group_id=group["id"])

    # 7 normalise: Italian prose needs the translation agent, so the gate applies
    with pytest.raises(gate.GateClosed):
        d("normalise.run", AGENT, research_id=rid)
    n = d("normalise.run", AGENT, research_id=rid, ungated=True)
    draft_key = next(k for k in n["drafts"] if store.read_json(k)["match_group"] == group["key"])
    crag, route = draft_key.rsplit("/", 2)[1], draft_key.rsplit("/", 1)[1][:-5]
    args = dict(research_id=rid, crag=crag, route=route)

    # 8 review: disputed name, grade and length; descent from one source, never suggested
    view = d("review.get", AGENT, **args)
    assert view["ungated"] and view["gate_warning"]
    disputed = {v["field"] for v in view["disputed"]}
    assert {"name", "length"} <= disputed
    assert all(v["suggestion"] is None for v in view["agreed"] + view["disputed"] if v["descent"])
    park = view["sections"]["parking"]["map_features"]
    assert [(f["kind"], f["origin"], f["geometry"]["coordinates"]) for f in park] == \
        [("parking", "from_source", [12.29556, 46.61222])]
    cands = {v["field"]: v["candidates"] for v in view["disputed"] + view["agreed"]}
    idx = {f: {c["record"]: c["index"] for c in cs} for f, cs in cands.items()}
    with pytest.raises(PermissionDenied):   # agents never suggest a descent value
        d("review.suggest", AGENT, **args, field="descent.abseil_count", choice="pick", candidate=0, reasons="x")
    d("review.suggest", AGENT, **args, field="descent.abseil_count", candidate=0, quote="8 doppie",
      reasons="the source states eight abseils")
    decide = lambda **kw: d("review.decide", HUMAN, **args, op="field", **kw)  # noqa: E731
    decide(field="name", choice="pick", candidate=idx["name"][rec_a])
    if "grade" in disputed:
        decide(field="grade", choice="pick", candidate=idx["grade"][rec_a])
    decide(field="length", choice="several",            # the two-value field: 330 m per A, 350 m per B
           values=[{"candidate": idx["length"][rec_a]}, {"candidate": idx["length"][rec_b]}])
    # the new descent shape: each stated way down and each station fact, per source, as written
    desc = {v["field"]: v for v in view["agreed"] + view["disputed"] if v["descent"]}
    assert "descent.method" not in desc
    meth, stat = desc["descent.methods.1"], desc["descent.stations.1"]
    assert [c["value"] for c in meth["candidates"]] == ["in doppia lungo la via normale"]
    assert meth["candidates"][0]["tag"]["value"] == "abseil" and meth["candidates"][0]["tag"]["by"] == "keyword"
    for v in desc.values():
        for c in v["candidates"]:
            if c.get("tag"):   # a keyword tag never travels without its matched word, found in the words
                assert c["tag"]["keyword"] and c["tag"]["keyword"] in extract.fold(c["value"]), c
            assert not c["legacy"]
    assert [c["value"] for c in stat["candidates"]] == ["Soste di calata attrezzate con anelli"]
    assert stat["candidates"][0]["tag"] is None and not any(k.startswith("descent.methods.") and
        "Soste" in v["candidates"][0]["value"] for k, v in desc.items())   # a station never becomes a method
    assert extract.method_tag("Soste di calata attrezzate con anelli") is None
    assert all(v["suggestion"] is None and v["sources"] == 1 for k, v in desc.items() if k.startswith(normalise.STATED))
    decide(field="descent.methods.1", choice="pick", candidate=0)
    decide(field="descent.stations.1", choice="pick", candidate=0)
    decide(field="descent.abseil_count", choice="pick", candidate=0)
    decide(field="descent.text", choice="type", value="Abseil down the normal route: eight abseils.")  # curator-entered
    for f in ("descent.text", "length"):
        with pytest.raises(PermissionDenied):
            d("review.decide", AGENT, **args, op="field", field=f, choice="pick", candidate=0)

    # 9 publish: human only; the ungated chain needs accept_ungated
    natives_before = {k: store.read_bytes(k) for k in store.list_keys(f"research/{rid}/extract")}
    captures_before = {k: store.read_bytes(k) for k in store.list_keys(f"research/{rid}/capture")}
    with pytest.raises(PermissionDenied):
        d("publish.route", AGENT, **args, accept_ungated=True)
    # 9a verify: the safety check must have run and its red rows be cleared by a person
    assert "safety" in [p["target"] for p in d("publish.route", HUMAN, **args, check=True)["problems"]]
    clear_safety(**args)
    chk = d("publish.route", HUMAN, **args, check=True)
    assert not chk["ready"] and [p["target"] for p in chk["problems"]] == ["gate"] and chk["ungated"]
    with pytest.raises(actions.ActionError, match="ungated"):
        d("publish.route", HUMAN, **args)
    pub = d("publish.route", HUMAN, **args, accept_ungated=True)
    rec = store.read_json(pub["key"])
    assert rec["lineage"]["gate"] == "ungated" and rec["version"] == 1
    assert len(rec["fields"]["length"]["values"]) == 2 and rec["fields"]["length"]["decision"] == "several"
    assert [(f["kind"], f["origin"], f["record"]) for f in rec["map_features"]] == [("parking", "from_source", rec_a)]
    assert "routes_to_publish" not in {i["kind"] for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"]} \
        or draft_key not in next(i for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"]
                                 if i["kind"] == "routes_to_publish")["items"]

    # nothing in the descent section exists without a source quote or a human actor
    for f, cf in rec["fields"].items():
        if f.startswith("descent"):
            assert cf["decided_by"]["kind"] == "human"
            for v in cf["values"]:
                a_ = v["attribution"]
                assert (a_["kind"] == "source" and a_["evidence"] and all(ev.get("quote") for ev in a_["evidence"])) \
                    or (a_["kind"] == "curator" and a_["actor"]["kind"] == "human"), (f, v)
    for k, nat in extract.current_records(rid).items():
        dn = nat.get("descent") or {}
        for part in ("text", "abseil_count", "rope_length"):
            fld = dn.get(part)
            if fld:
                assert all(ev.get("quote") or ev.get("picture") for ev in fld["evidence"]), (k, part)
        assert dn.get("method") is None
        for fld in dn.get("methods", []) + dn.get("stations", []):
            assert fld["evidence"] and all(ev.get("quote") for ev in fld["evidence"])
            assert extract.words_in(fld["value"], fld["evidence"][0]["quote"])
            tag = fld.get("tag")
            assert tag is None or (tag["by"] == "keyword" and tag["keyword"])
    assert [m["tag"] for m in recs[rec_a]["descent"]["methods"]][0]["keyword"] == "in doppia"
    assert "tag" not in recs[rec_a]["descent"]["stations"][0]
    assert rec["fields"]["descent.methods.1"]["values"][0]["attribution"]["kind"] == "source"

    # uncurated records (and captures) untouched by publish
    assert {k: store.read_bytes(k) for k in natives_before} == natives_before
    assert {k: store.read_bytes(k) for k in captures_before} == captures_before

    # lineage.trace: a curated field back to its captures, and the curator entry
    t = d("lineage.trace", AGENT, key=pub["key"], field="length")["trace"]
    caps = [s for s in t if s["level"] == "capture"]
    assert {s["url"] for s in caps} == {SITE_A, SITE_B} and all(s["quote"] for s in caps)
    assert any(s["level"] == "native" and s["key"] == rec_a for s in t)
    assert any(s["level"] == "draft" for s in t) and any(s["level"] == "decision" for s in t)
    t2 = d("lineage.trace", AGENT, key=pub["key"], field="descent.text")["trace"]
    assert any(s["level"] == "curator" and s["actor"]["kind"] == "human" for s in t2)
    anc = lineage.walk(pub["key"])
    assert any(k.endswith(".html") and "/capture/alpi-example/" in k for k in anc)

    # every artefact valid, with research id and run
    counts = check_artefacts(rid)
    assert {"brief", "leads", "roster", "capture", "native-record", "match-group", "draft", "curated-record"} <= set(counts)

    # an agent is refused on every human-only action (permission checked before params)
    for name in human_only():
        with pytest.raises(PermissionDenied):
            d(name, AGENT, research_id=rid)


def test_mcp_tools_are_exactly_the_agent_actions():
    actions.load_stages()
    allowed = {n for n, who in actions.permissions().items() if "agent" in who}
    assert allowed <= set(actions.REGISTRY), "every agent action in permissions.json is implemented"
    assert {t["name"] for t in mcp_server.tools_list()} == {mcp_server.tool_name(n) for n in allowed}
    assert not {mcp_server.tool_name(n) for n in human_only()} & {t["name"] for t in mcp_server.tools_list()}
    assert "ungated" in mcp_server.agent_tools()["match_run"]["params"]["properties"]

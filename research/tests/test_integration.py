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
from research.export import multipitch
from research.stages import brief, capture, extract, match, normalise, publish, review, roster, survey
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
<p>Primo tiro: diedro giallo.</p>
<figure><img src="/img/tiro1.jpg" width="400"><figcaption>Il primo tiro</figcaption></figure>
<figure><img src="/img/calata.jpg" width="400"><figcaption>La calata</figcaption></figure>
<img src="/img/flag-it.png" width="16" height="11">
<table class="infobox"><tr><td><img src="/img/dolomites_location_map.png" width="300"></td></tr></table>
</main></body></html>""",
    SITE_B: b"""<html><head><title>Yellow Edge</title></head><body><main>
<h1>Yellow Edge</h1><p>Cima Piccola. Grade VI, 350 m, 12 pitches.</p>
<figure><img src="/img/edge.jpg" width="400"><figcaption>Topo of the Yellow Edge</figcaption></figure>
<p>From the Auronzo hut walk to the foot of the edge. Easy approach.</p>
<p>South facing. Non-tidal at the base. The crux is polished.</p>
<figure><img src="/img/path.jpg" width="400"><figcaption>The path from the hut</figcaption></figure>
<p>Pitch 2 follows the yellow corner.</p>
<figure><img src="/img/corner.jpg" width="400"><figcaption>The corner</figcaption></figure>
<figure><img src="/img/crag.jpg" width="400"><figcaption>The crag from the road</figcaption></figure>
</main></body></html>""",
    "https://alpi.example/img/topo.jpg": b"\xff\xd8topo-jpeg",
    "https://alpi.example/img/tiro1.jpg": b"\xff\xd8pitch-jpeg",
    "https://alpi.example/img/calata.jpg": b"\xff\xd8abseil-jpeg",
    "https://climbs.example/img/edge.jpg": b"\xff\xd8edge-jpeg",
    "https://climbs.example/img/path.jpg": b"\xff\xd8path-jpeg",
    "https://climbs.example/img/corner.jpg": b"\xff\xd8corner-jpeg",
    "https://climbs.example/img/crag.jpg": b"\xff\xd8crag-jpeg",     # on the page, linked by no reader
}
# picture file name -> (page, where the fake reader links it, caption on the page)
LINKED = {"topo.jpg": (SITE_A, "pictures", "Topo: lo Spigolo Giallo sulla Cima Piccola"),
          "tiro1.jpg": (SITE_A, "p1:pictures", "Il primo tiro"),
          "calata.jpg": (SITE_A, "descent.pictures", "La calata"),
          "edge.jpg": (SITE_B, "pictures", "Topo of the Yellow Edge"),
          "path.jpg": (SITE_B, "approach.pictures", "The path from the hut"),
          "corner.jpg": (SITE_B, "p2:pictures", "The corner")}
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


def _pic(inp, name):
    """The page's picture key whose address ends with this file name."""
    return next(p["picture"] for p in inp["pictures"] if SEEN_URLS.get(p["picture"], "").endswith("/" + name))


SEEN_URLS = {}
LENGTH_B = []     # set to [n] when a test changes SITE_B's stated length


# picture file name -> what the fake picture agent sees on it (made-up credits)
PICTURE_LABELS = {"path.jpg": ("approach_photo", "© Made Up Guides 2020"), "crag.jpg": ("route_photo", "climbs.example")}


def extraction(prompt, model, tools):
    inp = _input(prompt)
    if "records" in inp:                          # the leftovers check
        return json.dumps({"leftovers": []})
    if "image_path" in inp:                       # the picture agent
        name = next((u.rsplit("/", 1)[1] for k, u in SEEN_URLS.items() if inp["image_path"].endswith(k)), "")
        kind, credit = PICTURE_LABELS.get(name, ("route_photo", None))
        return json.dumps({"kind": kind, "legibility": 3, "text": None, "printed_credit": credit})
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
                   "pictures": [_pic(inp, "calata.jpg")], "map_features": []}
        r = _route("Spigolo Giallo", "VI-", "Difficoltà VI-", 330, "sviluppo 330 m", "12 tiri",
                   descent, parking, topo)
        r["pitches"] = [{"number": 1, "length": None, "grade": None, "description": "Primo tiro: diedro giallo.",
                         "pictures": [_pic(inp, "tiro1.jpg")]}]
        return json.dumps({"language": "it", "routes": [r], "names_only": []})
    r = _route("Yellow Edge", "VI", "Grade VI", 350, "350 m", "12 pitches", pictures=[_pic(inp, "edge.jpg")])
    r["approach"] = {"text": "From the Auronzo hut walk to the foot of the edge.", "time": None, "steps": [],
                     "pictures": [_pic(inp, "path.jpg")], "map_features": [],
                     "difficulty": {"value": "Easy", "quote": "Easy approach."}}
    # website fields stated in words (2026-12-12): a facing, a stated no, a stated yes
    r["conditions"] = {"aspect": [{"value": "South facing", "quote": "South facing."}], "sun": [], "wind": [],
                       "tide": [{"value": "Non-tidal", "quote": "Non-tidal at the base."}], "seepage": [], "season": [],
                       "hazards": [{"value": "The crux is polished", "quote": "The crux is polished."}]}
    r["flags"] = [{"flag": "tidal", "stated": "no", "value": "Non-tidal", "quote": "Non-tidal at the base."},
                  {"flag": "polished", "stated": "yes", "value": "The crux is polished", "quote": "The crux is polished."}]
    r["pitches"] = [{"number": 2, "length": None, "grade": None, "description": "Pitch 2 follows the yellow corner.",
                     "pictures": [_pic(inp, "corner.jpg")]}]
    if LENGTH_B:      # the page was read again and now gives another length (made up)
        r["length"] = {"value": LENGTH_B[0], "unit": "m", "quote": f"{LENGTH_B[0]} m"}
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
    SEEN_URLS.clear()
    LENGTH_B.clear()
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
    d("leads.approve", AGENT, research_id=rid, lead_id=leads[SITE_A]["id"])     # copyrighted, the default
    d("leads.approve", HUMAN, research_id=rid, lead_id=leads[SITE_B]["id"],      # its pictures may be published
      permission="test: the site allows reuse", rights="open_licence")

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
    SEEN_URLS.update({m["raw_key"]: m["url"] for m in capture.manifests(rid)})
    pic_key = {u.rsplit("/", 1)[1]: k for k, u in SEEN_URLS.items() if "/img/" in u}
    assert set(LINKED) <= set(pic_key)
    rights = {m["url"].rsplit("/", 1)[1]: m["rights"] for m in capture.manifests(rid) if "/img/" in m["url"]}
    assert {n: rights[n] for n in LINKED} == {n: "copyrighted" if LINKED[n][0] == SITE_A else "open_licence" for n in LINKED}

    # 5 extract: picture context reaches the agent; DMS coordinates survive the quote check
    with pytest.raises(gate.GateClosed):
        d("extract.run", AGENT, research_id=rid)
    e = d("extract.run", AGENT, research_id=rid, ungated=True)
    assert e["pages"] == 2 and e["repairs"] == 0 and e["descent_rejected"] == [], e
    assert any((p["caption"] or "").startswith("Topo") for p in SEEN[SITE_A]["pictures"])
    recs = extract.current_records(rid)
    rec_a = next(k for k, v in recs.items() if v["source_url"] == SITE_A)
    rec_b = next(k for k, v in recs.items() if v["source_url"] == SITE_B)
    a = recs[rec_a]
    feat = a["parking"]["map_features"][0]
    assert feat["geometry"]["coordinates"] == [12.29556, 46.61222]
    assert "46°36'44\"" in feat["evidence"][0]["note"]
    assert a["pictures"][0]["caption"].startswith("Topo")
    assert lineage.read(rec_a)["gate"] == "ungated"
    b = recs[rec_b]
    native_at = {"topo.jpg": a["pictures"], "tiro1.jpg": a["pitches"][0]["pictures"], "calata.jpg": a["descent"]["pictures"],
                 "edge.jpg": b["pictures"], "path.jpg": b["approach"]["pictures"], "corner.jpg": b["pitches"][0]["pictures"]}
    for n, refs in native_at.items():
        assert [(r["picture"], r["caption"]) for r in refs] == [(pic_key[n], LINKED[n][2])], n

    # 5b every captured picture labelled, kept by picture; the gate applies as for any agent
    with pytest.raises(gate.GateClosed):
        d("extract.label_pictures", AGENT, research_id=rid)
    lab = d("extract.label_pictures", AGENT, research_id=rid, ungated=True)
    assert lab["labelled"] == lab["pictures"] == len(LINKED) + 1 and lab["remaining"] == 0 and lab["gate"] == "ungated"
    assert lab["printed_credit"] == 2 and lab["kinds"] == {"approach_photo": 1, "route_photo": len(LINKED)}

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
    dpics = {(p["picture"], p["target"]): p for p in store.read_json(draft_key)["pictures"]}
    for n, (site, target, caption) in LINKED.items():
        p = dpics[(pic_key[n], target)]
        assert p["record"] == (rec_a if site == SITE_A else rec_b) and p["caption"] == caption, n
    assert len(dpics) == len(LINKED)

    # 8 review: disputed name, grade and length; descent from one source, never suggested
    view = d("review.get", AGENT, **args)
    assert view["ungated"] and view["gate_warning"]
    disputed = {v["field"] for v in view["disputed"]}
    assert not any("picture" in t for t in view["open_disputes"])
    assert sorted(p["picture"] for p in view["pictures"]) == sorted(pic_key[n] for n in LINKED)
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
    # website fields: the stated flags travel with their words; a person enters one by hand
    flagged = {c["flag"]["code"]: c["flag"] for v in view["agreed"] + view["disputed"] if v["field"].startswith("flags.")
               for c in v["candidates"]}
    assert flagged["tidal"]["stated"] == "no" and flagged["polished"]["stated"] == "yes" and "loose" not in flagged
    assert [r_["field"] for r_ in view["site_fields"]][:2] == ["site.face", "site.approachDifficulty"]
    with pytest.raises(actions.ActionError, match="yes or no"):
        decide(field="site.loose", choice="type", value="maybe")
    with pytest.raises(PermissionDenied):
        d("review.decide", AGENT, **args, op="field", field="site.loose", choice="type", value="no")
    decide(field="site.loose", choice="type", value="no")          # a person's own no, with their name
    d("leads.add", HUMAN, research_id=rid, kind="book_to_buy", title="Made Up Dolomites Guide (2020)")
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
    free = {n for n, v in LINKED.items() if v[0] == SITE_B}
    got_pub = {(p["picture"], p["target"], p["caption"], p["rights"], p["capture"]) for p in rec["pictures"]}
    got_priv = {(p["picture"], p["target"], p["caption"], p["rights"], p["capture"]) for p in rec["private_evidence"]}
    page_of = {SITE_A: a["capture"], SITE_B: b["capture"]}
    assert got_pub == {(pic_key[n], LINKED[n][1], LINKED[n][2], "open_licence", page_of[SITE_B]) for n in free}
    assert got_priv == {(pic_key[n], LINKED[n][1], LINKED[n][2], "copyrighted", page_of[SITE_A]) for n in set(LINKED) - free}
    assert (pub["pictures_attached"], pub["pictures_private"]) == (3, 3)

    # the Published screen and the multi-pitch.com view: every picture in its place, each tagged
    row = next(r for r in d("web.published_map", AGENT, research_id=rid)["routes"] if r["route"] == route and r["crag"] == crag)
    # the website fields from a fake page to the converter: stated words and a person's entry only
    cd = row["climb"]["climbData"]
    assert cd["face"]["value"] == "S" and cd["face"]["values"][0]["text"] == "South facing"
    assert cd["approachDifficulty"]["value"] == 1 and row["climb"]["card"]["approachDifficulty"]["value"] == 1
    assert cd["tidal"]["value"] is False and cd["polished"]["value"] is True
    assert cd["loose"]["value"] is False and cd["loose"]["values"][0]["source"]["kind"] == "curator"
    assert cd["seepage"] is None and row["climb"]["empty"]["website"]["seepage"] == "not stated"   # silence is never no
    assert cd["abseil"]["value"] is True                                            # from the stated 8 abseils
    assert cd["tradGrade"] is None and cd["techGrade"] is None                      # a UIAA grade is never split
    assert [b["title"] for b in cd["guideBooks"]] == ["Made Up Dolomites Guide (2020)"]
    assert {r_["url"] for r_ in cd["references"]} >= {SITE_A, SITE_B}
    assert "face" not in row["climb"]["empty"]["no_place"] and "dataGrade" in row["climb"]["empty"]["no_place"]
    for climb in (row["climb"], multipitch.convert(rec)):
        assert "private" not in climb
        cd = climb["climbData"]
        assert {p["picture"] for p in cd["pictures"]} == {pic_key[n] for n in LINKED}
        tags = {p["picture"]: (p["rights"], p["free"], p["credit"]["site"], p["tag"]) for p in cd["pictures"]}
        for n, (site, _t, _c) in LINKED.items():
            host = site.split("/")[2].removeprefix("www.")
            if n in free:
                assert tags[pic_key[n]][:2] == ("open_licence", True) and tags[pic_key[n]][3].endswith("· open licence")
            else:
                assert tags[pic_key[n]][:2] == ("copyrighted", False) and tags[pic_key[n]][3].startswith("© ")
                assert tags[pic_key[n]][3].endswith("· copyrighted")
            assert host.split(".")[0] in (tags[pic_key[n]][2] or ""), (n, tags[pic_key[n]])
        assert climb["card"]["tileImage"]["picture"] == pic_key["edge.jpg"]
        assert cd["topo"]["picture"] == pic_key["edge.jpg"] and "caption" in cd["topo"]["topo_by"]
        assert pic_key["topo.jpg"] in [p["picture"] for p in cd["pictures"] if p["place"] == "route"]
        assert [p["picture"] for p in cd["approachPictures"]] == [pic_key["path.jpg"]]
        assert [p["picture"] for p in cd["descentPictures"]] == [pic_key["calata.jpg"]]
        assert {p["number"]: [x["picture"] for x in p["pictures"]] for p in cd["pitchInfo"]} == \
            {1: [pic_key["tiro1.jpg"]], 2: [pic_key["corner.jpg"]]}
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

    # the picture agent's label and the credit printed on the picture reach the Published page;
    # a printed credit that does not name the page's site is said and listed, the rights unchanged
    pm = d("web.published_map", AGENT, research_id=rid)
    row = next(r for r in pm["routes"] if r["route"] == route and r["crag"] == crag)
    path = next(p for p in row["climb"]["climbData"]["pictures"] if p["picture"] == pic_key["path.jpg"])
    assert path["label"] == "approach_photo" and path["rights"] == "open_licence" and path["free"]
    assert path["credit"]["printed"] == "© Made Up Guides 2020" and path["credit"]["printed_differs"]
    assert "printed on the picture: © Made Up Guides 2020" in path["tag"] and "does not name the page's site" in path["tag"]
    assert "picture credit to check" in row["flags"]
    assert [(c["route"], c["picture"]) for c in pm["credit_checks"]] == [(route, pic_key["path.jpg"])]

    # a picture on the route's own page that no reader linked: offered in review, never linked
    off = d("web.route_pictures", AGENT, **args)
    assert [p["picture"] for p in off["pictures"]] == [pic_key["crag.jpg"]]
    crag_pic = off["pictures"][0]
    assert crag_pic["label"]["kind"] == "route_photo" and crag_pic["caption"] == "The crag from the road"
    assert crag_pic["site"] == "climbs.example" and crag_pic["attached"] == [] and not crag_pic["folded"]
    with pytest.raises(PermissionDenied):     # a person's decision only
        d("review.attach_picture", AGENT, **args, picture=pic_key["crag.jpg"], place="approach")
    with pytest.raises(actions.ActionError):  # only a picture of the route's own pages
        d("review.attach_picture", HUMAN, **args, picture=pic_key["edge.jpg"], place="approach")
    d("review.attach_picture", HUMAN, **args, picture=pic_key["crag.jpg"], place="approach")
    d("normalise.run", AGENT, research_id=rid, ungated=True)        # the attachment survives a re-run
    att = d("web.route_pictures", AGENT, **args)["pictures"][0]["attached"]
    assert [(a["target"], a["actor"]["name"]) for a in att] == [("approach.pictures", HUMAN["name"])]
    clear_safety(**args)
    pub2 = d("publish.route", HUMAN, **args, accept_ungated=True)
    rec2 = store.read_json(pub2["key"])
    got = [p for p in rec2["pictures"] if p["picture"] == pic_key["crag.jpg"]]
    assert [(p["target"], p["rights"], p["attached_by"]) for p in got] == [("approach.pictures", "open_licence", HUMAN)]
    assert not any(p.get("attached_by") for p in rec2["pictures"] + rec2["private_evidence"] if p["picture"] != pic_key["crag.jpg"])
    row = next(r for r in d("web.published_map", AGENT, research_id=rid)["routes"] if r["route"] == route and r["crag"] == crag)
    ap = {p["picture"]: p for p in row["climb"]["climbData"]["approachPictures"]}
    assert set(ap) == {pic_key["path.jpg"], pic_key["crag.jpg"]}
    assert ap[pic_key["crag.jpg"]]["attached_by"] == HUMAN["name"] and f"attached by {HUMAN['name']} · open licence" in ap[pic_key["crag.jpg"]]["tag"]
    assert ap[pic_key["crag.jpg"]]["credit"]["printed"] == "climbs.example" and not ap[pic_key["crag.jpg"]]["credit"]["printed_differs"]
    assert ap[pic_key["path.jpg"]]["attached_by"] is None and ap[pic_key["path.jpg"]]["credit"]["printed_differs"]

    # 10 out of date (Michel 2026-12-12, "Mark both"): the yellow edge page now gives another
    # length; the stages run again. Marks appear, nothing is rewritten, a republish clears them.
    published_now = lambda: next(r for r in d("web.published_map", AGENT, research_id=rid)["routes"]   # noqa: E731
                                 if r["route"] == route and r["crag"] == crag)
    assert published_now()["currency"]["state"] == "current" and published_now()["climb"]["currency"]["state"] == "current"
    d("normalise.run", AGENT, research_id=rid, ungated=True)          # a rebuild that changes nothing marks nothing
    assert published_now()["currency"]["state"] == "current"
    assert not {"decisions_out_of_date", "published_out_of_date"} & {i["kind"] for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"]}
    mb = next(m for m in capture.manifests(rid) if m["url"] == SITE_B)
    for k in (mb["raw_key"], mb.get("text_key")):
        if k and store.exists(k):
            store.write_bytes(k, store.read_bytes(k).replace(b"350 m", b"380 m"))
    LENGTH_B.append(380)
    rec_bytes, dec_key = store.read_bytes(pub2["key"]), review.keys(rid, crag, route)["decisions"]
    dec_bytes = store.read_bytes(dec_key)
    d("extract.run", AGENT, research_id=rid, captures=[mb["capture_id"]], ungated=True)
    n2 = d("normalise.run", AGENT, research_id=rid, ungated=True)
    assert n2["remap"]["remapped"] == 1 and draft_key in n2["drafts"]
    mark = d("review.get", AGENT, **args)["out_of_date"]["targets"]["length"]
    assert mark["state"] == "out_of_date"
    assert [(c["old"], c["new"], c["source"]) for c in mark["changes"]] == [(350, 380, "climbs-example")]
    cur = published_now()["currency"]
    assert cur["state"] == "out_of_date" and any("length" in t for t in cur["changes"])
    assert published_now()["climb"]["currency"]["banner"].startswith("Out of date.")
    box = {i["kind"]: i for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"]}
    assert box["decisions_out_of_date"]["items"] == [draft_key] and box["published_out_of_date"]["items"] == [pub2["key"]]
    assert box["decisions_out_of_date"]["who"] == box["published_out_of_date"]["who"] == "human"
    assert store.read_bytes(pub2["key"]) == rec_bytes and store.read_bytes(dec_key) == dec_bytes   # nothing rewritten
    chk = d("publish.route", HUMAN, **args, check=True, accept_ungated=True)
    assert {p["target"] for p in chk["problems"]} == {"safety"}         # the length is a safety fact: the safety check asks again
    assert "length" in chk["out_of_date"]["decisions"]                   # a mark, never a blocker
    assert chk["out_of_date"]["record"]["state"] == "out_of_date"
    with pytest.raises(PermissionDenied):
        d("review.decide", AGENT, **args, op="reconfirm", field="length")
    d("review.decide", HUMAN, **args, op="reconfirm", field="length")    # a person looked again
    assert d("review.get", AGENT, **args)["out_of_date"]["targets"]["length"]["state"] == "current"
    assert published_now()["currency"]["state"] == "out_of_date"           # until it is published again
    clear_safety(**args)
    pub3 = d("publish.route", HUMAN, **args, accept_ungated=True)
    assert 380 in [v["value"] for v in store.read_json(pub3["key"])["fields"]["length"]["values"]]
    assert published_now()["currency"]["state"] == "current"
    assert not {"decisions_out_of_date", "published_out_of_date"} & {i["kind"] for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"]}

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


# -- the questions before publishing (Michel, 2026-12-12) ---------------------------------
# A copyrighted page states a long route name, a description and the descent; a second
# copyrighted page states a route of the same name with no crag. Made-up pages only.

LONG = "Spigolo Giallo della Cima Piccola per la via dei Comici"     # ten words
DESC_A = "Una via classica che sale lo spigolo giallo per fessure e diedri fino alla cima."
SITE_C = "https://alpi.example/vie/spigolo-giallo-bis"                 # same site as A: never matched with it
# made-up sentences of A's copyrighted page, eight words or more each (Michel 2026-12-12, second round)
STEP_A = "Dal rifugio seguire il sentiero segnato fino alla base dello spigolo."
PARK_A = "Parcheggiare nel grande piazzale sterrato subito dopo il terzo tornante."
GEAR_A = "Dodici rinvii e due cordini lunghi bastano per tutti i tiri."
BELAY_A = "Tutte le soste sono attrezzate con due spit e una catena."
HAZARD_A = "Blocchi instabili cadono dalle cenge alte dopo ogni forte temporale autunnale."
ACCESS_A = "Il proprietario chiede di tenere i cani al guinzaglio attraverso la fattoria."
PITCH_A = "Salire la fessura strapiombante oltre tre vecchi chiodi fino a una sosta appesa."
PAGES_Q = {
    SITE_A: f"""<html><head><title>{LONG}</title></head><body><main>
<h1>{LONG}</h1>
<p>Cima Piccola. Difficoltà VI-, sviluppo 330 m, 12 tiri.</p>
<p>{DESC_A}</p>
<p>{STEP_A} {PARK_A}</p>
<p>{GEAR_A} {BELAY_A}</p>
<p>{HAZARD_A} {ACCESS_A}</p>
<p>{PITCH_A}</p>
<p>Discesa: in doppia lungo la via normale, 8 doppie.</p>
<p>Soste di calata attrezzate con anelli.</p>
</main></body></html>""".encode(),
    SITE_C: f"""<html><head><title>{LONG}</title></head><body><main>
<h1>{LONG}</h1><p>Difficoltà VI, sviluppo 300 m, 12 tiri.</p>
</main></body></html>""".encode(),
}


def extraction_q(prompt, model, tools):
    inp = _input(prompt)
    if "records" in inp or inp.get("url") not in (SITE_A, SITE_C):
        return extraction(prompt, model, tools)
    if inp["url"] == SITE_C:   # no crag stated
        r = _route(LONG, "VI", "Difficoltà VI", 300, "sviluppo 300 m", "12 tiri")
        r["crag"] = None
        return json.dumps({"language": "it", "routes": [r], "names_only": []})
    descent = {"methods": [{"value": "in doppia lungo la via normale", "quote": "Discesa: in doppia lungo la via normale, 8 doppie."}],
               "stations": [{"value": "Soste di calata attrezzate con anelli", "quote": "Soste di calata attrezzate con anelli."}],
               "text": "Discesa: in doppia lungo la via normale, 8 doppie.", "steps": [],
               "abseil_count": {"value": 8, "quote": "8 doppie"}, "abseils": [], "rope_length": None,
               "pictures": [], "map_features": []}
    r = _route(LONG, "VI-", "Difficoltà VI-", 330, "sviluppo 330 m", "12 tiri", descent)
    r["description"] = DESC_A
    r["approach"] = {"text": None, "time": None, "steps": [STEP_A], "pictures": [], "map_features": []}
    r["parking"] = {"text": PARK_A, "time": None, "steps": [], "pictures": [], "map_features": []}
    r["gear"] = GEAR_A
    r["protection"] = {"style": [], "fixed_gear": [], "belays": [{"value": BELAY_A, "quote": BELAY_A}], "own_gear": []}
    r["conditions"] = {"aspect": [], "sun": [], "wind": [], "tide": [], "seepage": [], "season": [],
                       "hazards": [{"value": HAZARD_A, "quote": HAZARD_A}]}
    r["access_text"] = ACCESS_A
    r["pitches"] = [{"number": 1, "length": None, "grade": None, "description": PITCH_A, "pictures": []}]
    return json.dumps({"language": "it", "routes": [r], "names_only": []})


def _decide_from(d, args, prefer):
    """Decide every open field the way a person would in this test: the descent and each
    disagreement from the preferred source's own words."""
    view = d("review.get", HUMAN, **args)
    for v in view["disputed"] + view["agreed"] + [f for p in view["pitches"] for f in p["disputed"] + p["agreed"]]:
        cands = [c for c in v["candidates"] if not c["legacy"]]
        if not cands or v["decision"] or (not v["descent"] and not v["disputed"]) or v["field"].endswith("map_features"):
            continue
        pick = next((c for c in cands if c["record"] == prefer), cands[0])
        d("review.decide", HUMAN, **args, op="field", field=v["field"], choice="pick", candidate=pick["index"],
          **({"pitch": v["pitch"]} if v["pitch"] else {}))
    return view


def test_publish_questions_through_dispatch(offline, monkeypatch):
    """Quote with credit, names left out of the copied text check, warn and ask on a same
    name, and a route no source places at a crag: all through `dispatch`."""
    d = actions.dispatch
    monkeypatch.setitem(search.BACKENDS, "fake", lambda q, lang, num: (b"raw", "txt", [
        {"title": LONG, "url": SITE_A, "snippet": "", "date": None},
        {"title": "Yellow Edge", "url": SITE_B, "snippet": "", "date": None},
        {"title": LONG, "url": SITE_C, "snippet": "", "date": None}]))

    def handler(request: httpx.Request):
        url = str(request.url)
        page = PAGES_Q.get(url) or PAGES.get(url)
        if url.endswith("/robots.txt") or page is None:
            return httpx.Response(404)
        return httpx.Response(200, headers={"content-type": TYPES.get(url.rsplit(".", 1)[-1], "text/html")}, content=page)
    monkeypatch.setattr(capture, "CLIENT", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(extract, "CALL", as_topics(extraction_q))

    rid = d("brief.open", AGENT, place="Tre Cime di Lavaredo", radius_km=6)["research_id"]
    d("survey.run", AGENT, research_id=rid, backend="fake", lenses=["crags"], ungated=True)
    if SITE_C not in {x["url"] for x in d("leads.list", AGENT, research_id=rid)["leads"]}:   # one page per site from a search
        d("leads.add", AGENT, research_id=rid, kind="website", title=LONG, url=SITE_C, language="it")
    leads = {x["url"]: x for x in d("leads.list", AGENT, research_id=rid)["leads"]}
    for url in (SITE_A, SITE_C):
        d("leads.approve", AGENT, research_id=rid, lead_id=leads[url]["id"])          # copyrighted, the default
    d("leads.approve", HUMAN, research_id=rid, lead_id=leads[SITE_B]["id"], permission="test: reuse allowed", rights="open_licence")
    d("roster.build", AGENT, research_id=rid)
    d("capture.run", AGENT, research_id=rid)
    SEEN_URLS.update({m["raw_key"]: m["url"] for m in capture.manifests(rid)})
    d("extract.run", AGENT, research_id=rid, ungated=True)
    recs = extract.current_records(rid)
    rec_a = next(k for k, v in recs.items() if v["source_url"] == SITE_A)
    rec_c = next(k for k, v in recs.items() if v["source_url"] == SITE_C)
    d("match.run", AGENT, research_id=rid, ungated=True)
    for g in d("match.list", AGENT, research_id=rid, state="proposed")["groups"]:
        d("match.confirm", HUMAN, research_id=rid, group_id=g["id"])
    drafts = d("normalise.run", AGENT, research_id=rid, ungated=True)["drafts"]
    route_of = lambda rec: next(k for k in drafts if any(c["record"] == rec for _f, _p, df in review.all_targets(store.read_json(k))  # noqa: E731
                                                       for c in df["candidates"]))
    ka, kc = route_of(rec_a), route_of(rec_c)
    a = dict(research_id=rid, crag=ka.rsplit("/", 2)[1], route=ka.rsplit("/", 1)[1][:-5])
    c = dict(research_id=rid, crag=kc.rsplit("/", 2)[1], route=kc.rsplit("/", 1)[1][:-5])
    assert a["crag"] == "cima-piccola" and c["crag"] == "unknown-crag"

    # A: the long name is never refused; the copied description, conditions, access and pitch
    # text are; the descent, approach, parking, gear and protection are quoted with credit
    _decide_from(d, a, rec_a)
    d("review.decide", HUMAN, **a, op="field", field="name", choice="pick",
      candidate=next(x["index"] for x in d("review.get", HUMAN, **a)["disputed"] + d("review.get", HUMAN, **a)["agreed"]
                     if x["field"] == "name" for x in x["candidates"] if x["record"] == rec_a))
    clear_safety(**a)
    probs = d("publish.route", HUMAN, **a, check=True)["problems"]
    copied = {p["target"] for p in probs if "verbatim" in p["problem"]}
    assert copied == {"description", "conditions.hazards.1", "access_text", "p1:description"}, probs   # not the name, not the safety facts
    # a person who types the approach in the page's words is still refused
    d("review.decide", HUMAN, **a, op="field", field="approach.step.1", choice="type", value=STEP_A)
    assert "approach.step.1" in {p["target"] for p in d("publish.route", HUMAN, **a, check=True)["problems"]}
    d("review.decide", HUMAN, **a, op="field", field="approach.step.1", choice="pick", candidate=0)
    for f, pitch, words in (("description", None, "A classic line up the yellow edge."),
                            ("conditions.hazards.1", None, "Loose blocks after storms."),
                            ("access_text", None, "Dogs on a lead on the farm."),
                            ("description", 1, "Up the steep crack to a hanging stance.")):
        d("review.decide", HUMAN, **a, op="field", field=f, choice="type", value=words, **({"pitch": pitch} if pitch else {}))
    assert [p["target"] for p in d("publish.route", HUMAN, **a, check=True)["problems"]] == ["gate"]
    rec = store.read_json(d("publish.route", HUMAN, **a, accept_ungated=True)["key"])
    assert rec["fields"]["name"]["values"][0]["value"] == LONG
    text = rec["fields"]["descent.text"]["values"][0]
    assert text["quoted_from"] == {"site": "alpi.example", "url": SITE_A}
    assert text["attribution"]["kind"] == "source" and text["attribution"]["record"] == rec_a and text["attribution"]["evidence"]
    for f in ("approach.step.1", "parking.text", "gear", "protection.belays.1"):
        v = rec["fields"][f]["values"][0]
        assert v["quoted_from"] == {"site": "alpi.example", "url": SITE_A}, f
        assert v["attribution"]["kind"] == "source" and v["attribution"]["record"] == rec_a
    assert all("quoted_from" not in v for f, cf in rec["fields"].items() if not publish.may_quote(f) for v in cf["values"])
    climb = multipitch.convert(rec)
    shown = next(x for x in climb["climbData"]["descent"] if x["field"] == "descent.text")["values"][0]
    assert shown["quote"] == {"site": "alpi.example"} and shown["text"] == text["value"]
    on_page = {x["field"]: x["values"][0] for x in climb["climbData"]["approach"] + climb["more"]}
    for f in ("approach.step.1", "parking.text", "gear", "protection.belays.1"):
        assert on_page[f]["quote"] == {"site": "alpi.example"}, f
    assert on_page["conditions.hazards.1"]["quote"] is None and on_page["access_text"]["quote"] is None

    # C: no crag and the same name as A: two questions, both block, both person only
    d("review.decide", HUMAN, **c, op="descent_not_stated", note="the page says nothing about it")
    chk = d("publish.route", HUMAN, **c, check=True)
    assert {"crag", "same_name"} <= {p["target"] for p in chk["problems"]}
    assert chk["same_name"][0]["records"] == [rec["key"]] and chk["same_name"][0]["existing"]["name"] == LONG
    with pytest.raises(actions.ActionError, match="crag"):
        d("publish.route", HUMAN, **c, accept_ungated=True)
    box = {i["kind"]: i for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"]}
    assert box["crags_to_place"]["items"] == [kc] and box["crags_to_place"]["who"] == "human"
    assert [x["draft"] for x in box["same_names"]["details"]] == [kc]
    for name, kw in (("review.place_crag", dict(choice="picked", to_crag="Cima Piccola")),
                     ("publish.same_name", dict(existing=rec["key"], answer="different_route", note="another line on the face"))):
        with pytest.raises(PermissionDenied):
            d(name, AGENT, **c, **kw)
    placed = d("review.place_crag", HUMAN, **c, choice="picked", to_crag="Cima Piccola")
    c = dict(research_id=rid, crag=placed["crag"], route=placed["route"])

    assert c["crag"] == "cima-piccola"
    chk = d("publish.route", HUMAN, **c, check=True)
    assert "crag" not in {p["target"] for p in chk["problems"]} and "same_name" in {p["target"] for p in chk["problems"]}
    d("publish.same_name", HUMAN, **c, existing=rec["key"], answer="different_route", note="another line on the same face")
    clear_safety(**c)
    rec_c2 = store.read_json(d("publish.route", HUMAN, **c, accept_ungated=True)["key"])
    assert rec_c2["key"].startswith("record/italy/") and "/cima-piccola/" in rec_c2["key"]
    assert rec_c2["crag_placement"]["choice"] == "picked" and rec_c2["crag_placement"]["actor"] == HUMAN
    assert rec_c2["same_name_answers"][0]["existing"] == rec["key"]
    # a new version of A is not asked again for that pair
    assert "same_name" not in {p["target"] for p in d("publish.route", HUMAN, **a, check=True)["problems"]}
    check_artefacts(rid)
    # 10 left behind (Michel 2026-12-12): C's draft moves to another crag after publishing.
    # The record under the old crag stays and is marked, nothing deleted, a person is asked.
    kc2 = review.keys(rid, c["crag"], c["route"])["draft"]
    moved = normalise.move_draft(rid, kc2, "cima-ovest", HUMAN, "move-test")
    row_c = next(r for r in d("web.published_map", AGENT, research_id=rid)["routes"] if r["published"] and r["published"]["key"] == rec_c2["key"])
    assert row_c["currency"]["state"] == "left_behind" and row_c["currency"]["now"] == moved["to"]
    assert row_c["climb"]["currency"]["banner"].startswith("Left behind.") and store.exists(rec_c2["key"])
    box = {i["kind"]: i for i in d("inbox.list", AGENT, research_id=rid)["waiting_for_human"]}
    assert box["published_left_behind"]["items"] == [rec_c2["key"]] and box["published_left_behind"]["who"] == "human"

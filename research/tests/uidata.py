"""A made-up research of realistic size, built by the real pipeline through `dispatch` with
fakes for everything outside (geocoder, search, web pages, database scraper, model calls).
Used by the speed and screen tests (test_ui_speed.py, test_perf_reads.py).

Made-up data only: places, crags, routes and sites are invented ("Test Crag 3", "Route 3-2",
site7.example). No network and no model: nothing leaves the machine.

    build(data_dir) -> {"rid", "crag", "route", "published": [(crag, route)], ...}
"""
from __future__ import annotations

import json
import zlib
from pathlib import Path

import httpx
import pytest

FIX = Path(__file__).parent / "fixtures"
HUMAN = {"kind": "human", "name": "tester"}
AGENT = {"kind": "agent", "name": "bot"}

CRAGS, ROUTES_PER_CRAG = 20, 5          # 100 routes in the roster
PAGES = 80                              # approved leads, captured and read
RESULTS_PER_QUERY = 110                 # search results per survey query: about 300 leads in all


def place(query):
    return {"name": "Testplace", "display_name": "Testplace, Testregion, Testland",
            "lat": 45.5, "lon": 11.5, "country": "Testland", "country_code": "tl",
            "region": "Testregion", "address_parts": ["Testregion", "Testland"], "osm": {"type": "node", "id": 1}}


SYL = ("ka", "lo", "mi", "tu", "re", "sa", "ve", "no", "pi", "da", "go", "zu", "fe", "bo", "ri", "xa", "wy", "qe", "ju", "hi")


def _word(i: int, salt: int) -> str:
    """An invented word, unlike its neighbours (the name matcher is fuzzy)."""
    w = SYL[(i * 7 + salt) % 20] + SYL[(i * 13 + 3 * salt + 5) % 20] + SYL[(i // 20 * 11 + salt + 9) % 20]
    return w.capitalize()


def route_name(i: int) -> tuple[str, str]:
    """(crag name, route name) of roster route i (0..99): made-up words."""
    c = i // ROUTES_PER_CRAG
    return f"Punta {_word(c, 1)}", f"Via {_word(i, 2)}"


def page_url(n: int) -> str:
    return f"https://site{n % 12}.example/climbs/page-{n}"


def page_routes(n: int) -> list[int]:
    """Two roster routes per page; pages 0..19 and 40..59 share routes, so pairs of pages
    and the database record describe the same route."""
    return [(2 * n) % 100, (2 * n + 1) % 100]


def _html(n: int) -> bytes:
    parts = []
    for i in page_routes(n):
        crag, name = route_name(i)
        parts.append(f"<h2>{name}</h2><p>{crag}. Grade V+, length {200 + i} m, {4 + i % 5} pitches.</p>"
                     f"<p>Descent: abseil the route, {2 + i % 4} abseils.</p>")
    return (f"<html><head><title>Climbs page {n}</title></head><body><main><h1>Climbs page {n}</h1>"
            + "".join(parts) + "<p>" + "Some words about the rock. " * 40 + "</p></main></body></html>").encode()


def _input(prompt: str) -> dict:
    return json.loads(prompt.split("```json\n", 1)[1].split("\n```", 1)[0])


def judge(prompt, model, tools):
    inp = _input(prompt)
    return json.dumps({"leads": [
        {"url": r["url"], "title": r["title"], "keep": True, "kind": "website", "language": r.get("lang") or "en",
         "topic": "crags_routes", "reason": "route page", "from_results": True} for r in inp["results"]]})


def _field(value, quote):
    return {"value": value, "quote": quote}


def extraction(prompt, model, tools):
    inp = _input(prompt)
    if "records" in inp:                    # the leftovers check
        return json.dumps({"leftovers": []})
    n = int(inp["url"].rsplit("-", 1)[1])
    routes = []
    for i in page_routes(n):
        crag, name = route_name(i)
        pitches = 4 + i % 5
        ab = 2 + i % 4
        descent = {"methods": [{"value": "abseil the route", "quote": f"Descent: abseil the route, {ab} abseils."}],
                   "stations": [], "text": f"Descent: abseil the route, {ab} abseils.", "steps": [],
                   "abseil_count": {"value": ab, "quote": f"{ab} abseils"}, "abseils": [], "rope_length": None,
                   "pictures": [], "map_features": []}
        routes.append({"name": _field(name, name), "link_up": None, "crag": _field(crag, f"{crag}."), "sector": None,
                       "grade": {"value": "V+", "system": "UIAA", "original": "V+", "parts": {}, "quote": "Grade V+"},
                       "length": {"value": 200 + i, "unit": "m", "quote": f"length {200 + i} m"},
                       "pitch_count": _field(pitches, f"{pitches} pitches"), "pitches": [], "gear": None,
                       "approach": None, "parking": None, "descent": descent, "access_text": None,
                       "restriction_text": None, "first_ascent": None, "description": None, "pictures": []})
    return json.dumps({"language": "en", "routes": routes, "names_only": []})


def matcher(prompt, model, tools):
    """Same route when the names agree: the records with the commonest name are kept."""
    recs = _input(prompt)["records"]
    names = [str(r.get("name")) for r in recs]
    top = max(set(names), key=names.count)
    keep = [r["ref"] for r, n in zip(recs, names) if n == top]
    if len(keep) < 2:
        return json.dumps({"verdict": "different", "score": 0.02, "exclude": [], "reasons": ["the names differ"]})
    return json.dumps({"verdict": "same", "score": 0.95, "exclude": [r["ref"] for r in recs if r["ref"] not in keep],
                       "reasons": [f"{' and '.join(keep)}: same name, crag and length"]})


def _c2c_items():
    """20 made-up summits, five routes each, in camptocamp's shape (fixture as the template)."""
    tpl = json.loads((FIX / "camptocamp_summit.json").read_text())
    out = []
    for c in range(CRAGS):
        doc = json.loads(json.dumps(tpl))
        crag = route_name(c * ROUTES_PER_CRAG)[0]
        doc["waypoint"].update(document_id=900000 + c, locales=[{"lang": "en", "title": crag, "summary": None}],
                               geometry={"geom": json.dumps({"type": "Point", "coordinates": [1280000.0 + 400 * c, 5707000.0 + 300 * c]})})
        routes = []
        for r in range(ROUTES_PER_CRAG):
            i = c * ROUTES_PER_CRAG + r
            rt = json.loads(json.dumps(tpl["routes"][0]))
            rt.update(document_id=950000 + i, locales=[{"lang": "en", "title": route_name(i)[1], "summary": None}],
                      height_diff_difficulties=200 + i)
            routes.append(rt)
        doc["routes"] = routes
        out.append(({"kind": "crag", "id": str(900000 + c), "name": crag, "lat": 45.5 + 0.002 * c,
                     "lon": 11.5 + 0.003 * c, "wtyp": "summit"}, doc))
    return out


def fakes(mp: pytest.MonkeyPatch, tmp: Path) -> None:
    """Everything outside the app, replaced. mp: a MonkeyPatch the caller undoes."""
    from ingest import runstore
    from research import fetch, search
    from research.stages import brief, capture, extract, match, normalise, roster, survey
    from research.tests.conftest import as_topics

    mp.setattr(brief, "GEOCODER", place)
    mp.setattr(search, "ROBOTS_FETCH", lambda url: (404, ""))
    mp.setattr(search, "HELD_ON_ALL", None)

    def backend(q, lang, num):
        h = zlib.crc32(q.encode())
        return (b"raw", "txt", [{"title": f"Climbs page {(h + k) % 1000}", "url": page_url((h + k) % 1000),
                                 "snippet": "", "date": None} for k in range(RESULTS_PER_QUERY)])
    for name in list(search.BACKENDS):     # every backend, so no lens can reach the network
        mp.setitem(search.BACKENDS, name, backend)
    mp.setitem(search.BACKENDS, "fake", backend)
    mp.setattr(search, "SLEEP", lambda s: None)
    mp.setattr(survey, "AGENT_CALL", judge)
    mp.setattr(runstore, "RUNS_DIR", tmp / "runs")
    mp.setattr(roster, "LEGACY_DIR", tmp / "absent")

    def fake_ingest(bbox, sources, caps):
        run = runstore.Run.create(bbox, list(sources), caps, {})
        for item, doc in _c2c_items():
            run.save_raw("camptocamp", item, doc)
        for s in sources:
            run.set_status(s, "done")
        return run.run_id
    mp.setattr(roster, "INGEST", fake_ingest)

    def handler(request: httpx.Request):
        url = str(request.url)
        if "/climbs/page-" in url:
            return httpx.Response(200, headers={"content-type": "text/html"}, content=_html(int(url.rsplit("-", 1)[1])))
        return httpx.Response(404)
    mp.setattr(capture, "CLIENT", httpx.Client(transport=httpx.MockTransport(handler)))
    mp.setattr(capture, "PERMISSION", lambda url: {"status": "allowed", "reason": "test"})
    mp.setattr(capture, "SEARCH_API", None)
    mp.setenv("RESEARCH_SOURCE_PLANS_DIR", str(tmp / "source_plans"))
    mp.setattr(fetch.time, "sleep", lambda s: None)
    mp.setattr(extract, "CALL", as_topics(extraction))
    mp.setattr(match, "CALL", matcher)
    mp.setattr(normalise, "TRANSLATE", lambda language, fields: {f["id"]: f"(en) {f['text']}" for f in fields})


def build(data_dir: Path) -> dict:
    """Write the research under data_dir (RESEARCH_DATA_DIR is set to it while building)."""
    from research.core import actions, store
    from research.tests.conftest import clear_safety

    tmp = Path(data_dir).parent
    d = actions.dispatch
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("RESEARCH_DATA_DIR", str(data_dir))
        store.set_backend(store.DiskBackend())
        fakes(mp, tmp)
        rid = d("brief.open", AGENT, place="Testplace", radius_km=6)["research_id"]
        d("survey.run", AGENT, research_id=rid, backend="fake", lenses=["crags"], ungated=True)
        leads = d("leads.list", AGENT, research_id=rid)["leads"]
        by_url = {x["url"]: x for x in leads}
        for n in range(PAGES):
            lead = by_url.get(page_url(n))
            if lead is None:       # every page is a lead, found by the survey or added by hand
                lead = d("leads.add", HUMAN, research_id=rid, kind="website", url=page_url(n), title=f"Climbs page {n}", language="en")
                lead = lead.get("lead", lead)
            d("leads.approve", AGENT, research_id=rid, lead_id=lead["id"])
        n = len(d("leads.list", AGENT, research_id=rid)["leads"])
        for k in range(1000, 1000 + max(0, 300 - n)):    # about 300 leads, most still to be judged
            d("leads.add", HUMAN, research_id=rid, kind="search_result", url=page_url(k), title=f"Climbs page {k}", language="en")
        d("roster.build", AGENT, research_id=rid)
        for _ in range(6):        # a run fetches a share of the approved leads: run until all are in
            d("capture.run", AGENT, research_id=rid)
            if not [x for x in d("leads.list", AGENT, research_id=rid)["leads"] if x["state"] == "approved"]:
                break
        d("extract.run", AGENT, research_id=rid, ungated=True)
        d("match.run", AGENT, research_id=rid, ungated=True)
        groups = d("match.list", AGENT, research_id=rid, state="proposed")["groups"]
        confirmed = groups[: max(1, len(groups) - 10)]     # ten stay proposed: they wait in the inbox
        for g in confirmed:
            d("match.confirm", HUMAN, research_id=rid, group_id=g["id"])
        d("normalise.run", AGENT, research_id=rid, ungated=True)
        drafts = d("web.drafts", AGENT, research_id=rid)["drafts"]
        decided = 0
        for row in drafts[:30]:     # some drafts carry decisions
            args = dict(research_id=rid, crag=row["crag"], route=row["route"])
            view = d("review.get", AGENT, **args)
            for v in view["disputed"][:2] + [v for v in view["agreed"] if not v["descent"]][:2]:
                try:
                    d("review.decide", HUMAN, **args, op="field", field=v["field"], choice="pick", candidate=v["candidates"][0]["index"])
                    decided += 1
                except Exception:
                    pass
        published = []
        for row in drafts:
            if len(published) == 2:
                break
            args = dict(research_id=rid, crag=row["crag"], route=row["route"])
            view = d("review.get", AGENT, **args)
            for v in view["agreed"] + view["disputed"]:
                if v["field"] not in (view.get("decisions") or {}).get("fields", {}):
                    try:
                        d("review.decide", HUMAN, **args, op="field", field=v["field"], choice="pick", candidate=v["candidates"][0]["index"])
                    except Exception:
                        pass
            clear_safety(**args)
            try:
                d("publish.route", HUMAN, **args, accept_ungated=True)
            except Exception:
                continue
            published.append((row["crag"], row["route"]))
        info = {"rid": rid, "leads": len(d("leads.list", AGENT, research_id=rid)["leads"]),
                "groups": len(d("match.list", AGENT, research_id=rid)["groups"]), "drafts": len(drafts),
                "decided_fields": decided, "published": published,
                "crag": drafts[0]["crag"] if drafts else None, "route": drafts[0]["route"] if drafts else None}
        return info


_BUILT: dict = {}


def built(tmp_path_factory) -> tuple[Path, dict]:
    """The made-up research, built once per test session (about 50 s) and shared."""
    if "info" not in _BUILT:
        data = tmp_path_factory.mktemp("uidata") / "data"
        _BUILT["info"] = build(data)
        _BUILT["dir"] = data
    return _BUILT["dir"], _BUILT["info"]

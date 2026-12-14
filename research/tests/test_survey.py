import json

import pytest

from research import search
from research.agents.survey import scorer
from research.core import actions, agents, store
from research.core.actions import PermissionDenied
from research.core.schemas import validate
from research.stages import brief, survey
from research.tests.conftest import AGENT, HUMAN

RESULTS = {
    "it": [{"title": "Tre Cime vie", "url": "https://www.climb-it.example/tre-cime", "snippet": "", "date": None},
           {"title": "Tre Cime parete nord", "url": "https://www.climb-it.example/nord", "snippet": "", "date": None},
           {"title": "Hotel", "url": "https://hotel.example/", "snippet": "", "date": None},
           {"title": "Gruppo FB", "url": "https://www.facebook.com/groups/tc", "snippet": "", "date": None},
           {"title": "27crags", "url": "https://www.vertical-life.info/crags/tre-cime", "snippet": "", "date": None},
           {"title": "lezec", "url": "https://vimeo.com/tre-cime", "snippet": "", "date": None},
           {"title": "theCrag area", "url": "https://www.thecrag.com/en/climbing/tre-cime", "snippet": "", "date": None}],
}


def judge(prompt, model, tools):
    """Fake survey agent: keeps everything but the hotel, adds one guidebook."""
    inp = json.loads(prompt.split("```json\n", 1)[1].split("\n```", 1)[0])
    leads = []
    for r in inp["results"]:
        keep = "hotel" not in r["url"]
        kind = "website"
        leads.append({"url": r["url"], "title": r["title"], "keep": keep, "kind": kind,
                      "language": r["lang"], "topic": "crags_routes", "reason": "test", "from_results": True})
    leads.append({"url": None, "title": "Dolomiti di Sesto guida", "keep": True, "kind": "book_to_buy",
                  "language": inp["languages"][0], "topic": "guidebook", "isbn": "9788800000000",
                  "reason": "test", "from_results": False})
    return json.dumps({"leads": leads})


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(brief, "GEOCODER", lambda q: {
        "name": "Tre Cime di Lavaredo - Drei Zinnen", "display_name": "x", "lat": 46.6, "lon": 12.3,
        "country": "Italy", "country_code": "it", "region": "Veneto", "address_parts": ["Veneto"],
        "osm": {"type": "way", "id": 1}})
    monkeypatch.setattr(search, "ROBOTS_FETCH", lambda url: (404, ""))
    calls = []

    def fake_backend(query, lang, num):
        calls.append((query, lang))
        return b"raw", "txt", [dict(r) for r in RESULTS.get(lang, [])]
    monkeypatch.setitem(search.BACKENDS, "fake", fake_backend)
    # the Reddit lens asks the public archive whatever backend the survey uses: never the real one here
    monkeypatch.setitem(search.BACKENDS, "arctic", lambda query, lang, num: (calls.append((query, "arctic")) or b"{}", "json", []))
    monkeypatch.setattr(survey, "AGENT_CALL", judge)
    return calls


def new_research():
    return actions.dispatch("brief.open", HUMAN, place="Tre Cime di Lavaredo", radius_km=6)["research_id"]


def leads(rid):
    doc = store.read_json(f"research/{rid}/leads.json")
    validate("leads", doc)
    return {l["url"] or l["title"]: l for l in doc["leads"]}


def by_title(rid, frag):
    return next(l for l in leads(rid).values() if frag in (l["url"] or l["title"]))


def test_survey_run(offline):
    rid = new_research()
    r = actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["crags"])
    assert offline == [('"Tre Cime di Lavaredo" OR "Drei Zinnen" arrampicata vie relazione', "it")]
    L = leads(rid)
    defaults = [l for l in L.values() if l["default_database"]]
    assert {l["title"] for l in defaults} >= {"theCrag", "Camptocamp topoguide", "falesia.it"}
    assert all(l["state"] == "approved" for l in defaults)
    assert not any("climbing.ie" in (l["url"] or "") for l in L.values())  # irishwiki is not for Italy
    site = L["https://www.climb-it.example/tre-cime"]
    assert site["state"] == "found" and site["permission"]["status"] == "allowed"
    assert "also: https://www.climb-it.example/nord" in site["notes"]  # deduped by domain
    assert site["found_via"]["backend"] == "fake" and site["found_via"]["capture"].endswith(".txt")
    assert site["found_in_run"] == r["run"] == "survey-1"
    assert "https://hotel.example/" not in L and r["junk"] == 1
    fb = L["https://www.facebook.com/groups/tc"]
    assert fb["kind"] == "social" and fb["permission"]["status"] == "blocked"
    assert L["https://www.vertical-life.info/crags/tre-cime"]["permission"]["status"] == "blocked"
    lz = L["https://vimeo.com/tre-cime"]
    assert lz["permission"]["status"] == "ask_first" and lz["state"] == "parked"
    assert "https://www.thecrag.com/en/climbing/tre-cime" not in L  # merged into the default database
    book = L["Dolomiti di Sesto guida"]
    assert book["kind"] == "book_to_buy" and book["isbn"] == "9788800000000"
    assert store.exists(r["report"])


def test_rerun_keeps_state_and_dedupes(offline):
    rid = new_research()
    actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["crags"])
    site = by_title(rid, "climb-it.example/tre-cime")
    actions.dispatch("leads.reject", HUMAN, research_id=rid, lead_id=site["id"], reason="thin")
    n = len(leads(rid))
    r = actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["crags"])
    assert r["new"] == 0 and len(leads(rid)) == n
    after = by_title(rid, "climb-it.example/tre-cime")
    assert after["state"] == "rejected" and after["notes"].count("also: ") == 1


def test_state_transitions_and_permission_rules(offline):
    rid = new_research()
    actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["crags"])
    site, fb, lz = (by_title(rid, s)["id"] for s in ("climb-it.example/tre-cime", "facebook", "vimeo"))

    def go(name, actor, lid, **kw):
        return actions.dispatch(name, actor, research_id=rid, lead_id=lid, **kw)

    assert go("leads.approve", AGENT, site)["lead"]["state"] == "approved"
    assert go("leads.approve", AGENT, site)["changed"] is False
    assert go("leads.park", AGENT, site, reason="later")["lead"]["state"] == "parked"
    assert go("leads.reject", HUMAN, site)["lead"]["state"] == "rejected"
    assert go("leads.approve", HUMAN, site)["lead"]["state"] == "approved"

    with pytest.raises(PermissionDenied, match="blocked"):
        go("leads.approve", HUMAN, fb)
    with pytest.raises(PermissionDenied, match="blocked"):
        go("leads.approve", HUMAN, fb, permission="they said yes")
    assert go("leads.reject", AGENT, fb)["lead"]["state"] == "rejected"

    with pytest.raises(PermissionDenied, match="ask first"):
        go("leads.approve", AGENT, lz)
    with pytest.raises(PermissionDenied, match="human only"):
        go("leads.approve", AGENT, lz, permission="email from the owner")
    assert by_title(rid, "vimeo")["permission"]["status"] == "ask_first"
    assert go("leads.reject", AGENT, lz)["lead"]["state"] == "rejected"
    assert go("leads.park", AGENT, lz)["lead"]["state"] == "parked"
    out = go("leads.approve", HUMAN, lz, permission="email from the owner, 2026-12-01", contact="site form",
             rights="permission_held")["lead"]
    assert out["state"] == "approved" and out["permission"]["status"] == "allowed"
    assert "tester" in out["permission"]["basis"] and out["rights"] == "permission_held"

    # captured leads belong to Capture now
    doc = store.read_json(f"research/{rid}/leads.json")
    next(l for l in doc["leads"] if l["id"] == site)["state"] = "captured"
    store.write_json(f"research/{rid}/leads.json", doc)
    with pytest.raises(ValueError, match="Capture"):
        go("leads.park", HUMAN, site)

    log = store.read_jsonl(f"research/{rid}/log.jsonl")
    changes = [e for e in log if e["action"].startswith("leads.") and e["params"].get("lead_id") == lz]
    assert [e["outcome"] for e in changes] == ["denied", "denied", "ok", "ok", "ok"]
    assert changes[-1]["actor"] == HUMAN

    with pytest.raises(LookupError):
        go("leads.park", HUMAN, "L-nope")


def test_leads_add_and_list(offline):
    rid = new_research()
    a = actions.dispatch("leads.add", HUMAN, research_id=rid, kind="website", title="A blog",
                         url="https://blog.example.org/tre-cime/")
    assert a["outcome"] == "new" and a["lead"]["state"] == "found" and a["lead"]["language"] == "it"
    assert actions.dispatch("leads.add", AGENT, research_id=rid, kind="website", title="Same",
                            url="https://blog.example.org/tre-cime")["outcome"] == "same"
    actions.dispatch("leads.add", HUMAN, research_id=rid, kind="book_owned", title="Dolomiti Est", isbn="123")
    actions.dispatch("leads.add", HUMAN, research_id=rid, kind="book_to_buy", title="Sextener Dolomiten", language="de")
    n = actions.dispatch("leads.add", HUMAN, research_id=rid, kind="note", title="Hut warden tip",
                         notes="North face wet until July")
    assert n["lead"]["kind"] == "upload" and n["lead"]["rights"] == "own"
    with pytest.raises(ValueError):
        actions.dispatch("leads.add", HUMAN, research_id=rid, kind="website", title="no url")
    with pytest.raises(actions.ActionError):
        actions.dispatch("leads.add", HUMAN, research_id=rid, kind="tweet", title="x")
    books = actions.dispatch("leads.list", AGENT, research_id=rid, kind="book_to_buy")
    assert [l["title"] for l in books["leads"]] == ["Sextener Dolomiten"]
    assert actions.dispatch("leads.list", AGENT, research_id=rid)["counts"]["by_kind"]["book_owned"] == 1


def test_input_add(offline, tmp_path):
    rid = new_research()
    f = tmp_path / "page12.jpg"
    f.write_bytes(b"\xff\xd8fake-jpeg")
    r = actions.dispatch("input.add", HUMAN, research_id=rid, path=str(f), title="Guide p.12 Spigolo Giallo",
                         rights="copyrighted", route="spigolo-giallo")
    assert store.read_bytes(r["capture"]) == b"\xff\xd8fake-jpeg"
    validate("capture", {k: v for k, v in store.read_json(r["capture"].rsplit(".", 1)[0] + ".capture.json").items()
                         if k != "lineage"})
    lead = r["lead"]
    assert lead["kind"] == "upload" and lead["state"] == "captured" and lead["rights"] == "copyrighted"
    assert lead["route"] == "spigolo-giallo" and lead["found_via"]["capture"] == r["capture"]
    again = actions.dispatch("input.add", AGENT, research_id=rid, path=str(f), title="dup", rights="own")
    assert again["outcome"] == "same"
    with pytest.raises(FileNotFoundError):
        actions.dispatch("input.add", HUMAN, research_id=rid, path=str(tmp_path / "missing.pdf"),
                         title="x", rights="own")


def test_unknown_backend_and_budget_refusal_is_reported(offline, monkeypatch):
    rid = new_research()
    with pytest.raises(ValueError):
        actions.dispatch("survey.run", AGENT, research_id=rid, backend="bing")

    def broke(query, lang, num):
        raise search.SearchBudgetError("daily search limit reached")
    monkeypatch.setitem(search.BACKENDS, "fake", broke)
    r = actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["en"])
    web = [k for k in survey.LENS_ORDER if not k.endswith("_crags") and k != "reddit"]
    assert len(r["refusals"]) == len(web)                     # the Reddit lens asks the archive, which has no budget
    assert r["searches"] == 2 * len(survey.SUBREDDITS)        # two names of the place, no roster yet: one question per name and subreddit


def test_survey_agent_folder_and_scorer():
    a = agents.load("survey")
    assert a["config"]["model"] == "sonnet" and a["config"]["tools"] == ["WebSearch"]
    inp = {"place": {"name": "Puig Campana"}, "languages": ["es"], "results": []}
    out = agents.run_agent("survey", inp, call=lambda p, m, t: json.dumps({"leads": [
        {"url": "https://multilargo.com/x", "title": "m", "keep": True, "kind": "website", "language": "es",
         "topic": "crags_routes", "reason": "r"}]}))
    exp = {"good": ["multilargo.com", "camptocamp.org"], "junk": ["hotel.example"]}
    assert scorer.score(exp, out) == {"recall": 0.5, "precision": 1.0}
    out["leads"].append({**out["leads"][0], "url": "https://www.hotel.example/"})
    assert scorer.score(exp, out)["precision"] == 0.5
    g = scorer.build_gold()
    assert g["items"] == 3 and g["good"] > 80 and g["junk"] > 20 and len(g["split"]["dev"]) == 2
    first = json.loads(store.read_bytes("_gold/survey/items.jsonl").decode().splitlines()[0])
    agents_input_errors = __import__("research.core.schemas", fromlist=["errors"]).errors(a["input_schema"], first["input"])
    assert agents_input_errors == []


def test_the_survey_asks_for_sources_books_and_each_social_platform(offline):
    """Michel, 2026-12-05: "it is missing sources and books, also no research to the social"."""
    rid = new_research()
    r = actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"])
    asked = [q for q, _ in offline]
    by_crag = [k for k in survey.LENS_ORDER if k.endswith("_crags")]
    # no roster yet: nothing to name by crag; the Reddit lens is one question per subreddit, to the archive
    assert r["searches"] == len(survey.LENS_ORDER) - len(by_crag) - 1 + 2 * len(survey.SUBREDDITS) == len(asked)
    names = '"Tre Cime di Lavaredo" OR "Drei Zinnen"'
    for site in ("youtube.com", "instagram.com", "facebook.com"):
        assert f"site:{site} {names} arrampicata" in asked
    assert "r/alpinism Tre Cime di Lavaredo" in asked and not any("site:reddit.com" in q for q in asked)
    assert any("Versante Sud" in q for q in asked) and any("relazione salita" in q for q in asked)
    assert set(survey.LENS_ORDER) == {x for g in survey.LENS_GROUPS.values() for x in g}
    for lang, lenses in survey.LENSES.items():        # every language asks every question
        assert list(lenses) == list(survey.LENS_ORDER), lang
    # a group name runs that group only (the searches themselves are already recorded, so none is made again)
    r = actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["social"])
    assert r["searches"] == len(survey.LENS_GROUPS["social"]) - 2 + 2 * len(survey.SUBREDDITS) and len(asked) == len(offline)
    # with a roster, the biggest crags are asked for by their own names
    store.write_json(f"research/{rid}/roster.json", {"research_id": rid, "crags": [
        {"id": "a", "name": "Tre Cime di Lavaredo - Cima Ovest", "routes": [{}] * 10}, {"id": "b", "name": "Cima Grande", "routes": [{}] * 11},
        {"id": "c", "name": "Empty Tower", "routes": []}]})
    assert survey.crag_names(rid) == ["Cima Grande", "Cima Ovest"]
    actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=by_crag)
    assert 'site:youtube.com "Cima Grande" OR "Cima Ovest" arrampicata' in [q for q, _ in offline]
    assert '"Cima Grande" OR "Cima Ovest" relazione salita via alpinismo' in [q for q, _ in offline]


def test_one_lead_per_book_and_two_books_of_one_shop_stay_two(offline):
    doc = {"research_id": "x", "leads": []}

    def book(title, url, isbn=None):
        return survey.new_lead(kind="book_to_buy", title=title, url=url, language="de", actor=AGENT, isbn=isbn)
    assert survey.merge(doc, book("Drei Zinnen (Versante Sud)", "https://shop-a.example/drei-zinnen")) == "new"
    # the same book in another shop is the same lead, with the other address noted
    assert survey.merge(doc, book("Drei Zinnen (Versante Sud) - jetzt kaufen | shop-b", "https://shop-b.example/x", "9788855470000")) == "merged"
    assert "also: https://shop-b.example/x" in doc["leads"][0]["notes"] and doc["leads"][0]["isbn"] == "9788855470000"
    # another book of the first shop is another lead (it used to be folded into the first by its site)
    assert survey.merge(doc, book("Dolomiten Sextener Dolomiten (Rother, 1988)", "https://shop-a.example/sexten")) == "new"
    assert len(doc["leads"]) == 2


def test_many_results_are_judged_in_parts_and_only_the_last_part_may_search(offline, monkeypatch):
    monkeypatch.setattr(survey, "JUDGE_CHUNK", 3)
    seen = []

    def counting(prompt, model, tools):
        inp = json.loads(prompt.split("```json\n", 1)[1].split("\n```", 1)[0])
        seen.append((len(inp["results"]), inp["max_extra_searches"]))
        return judge(prompt, model, tools)
    monkeypatch.setattr(survey, "AGENT_CALL", counting)
    rid = new_research()
    r = actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["crags"])
    total = len(RESULTS["it"])
    assert sum(n for n, _ in seen) == total and all(n <= 3 for n, _ in seen) and len(seen) > 1
    assert [x for _, x in seen] == [0] * (len(seen) - 1) + [3]
    assert not r["errors"] and "https://www.climb-it.example/tre-cime" in leads(rid)


def test_reddit_is_asked_through_its_public_archive(monkeypatch):
    """reddit.com refuses crawlers; its open archive answers by subreddit and title
    (Michel, 2026-12-06: public archives are fine). One subreddit per question, a pause
    between questions, one more try when the archive says to slow down."""
    assert survey.reddit_queries(["Tre Cime di Lavaredo", "Drei Zinnen"], ["Cima Grande", "Cima Ovest", "Cima Piccola"]) == [
        f"r/{sub} {t}" for t in ("Tre Cime di Lavaredo", "Drei Zinnen", "Cima Grande") for sub in survey.SUBREDDITS]
    asked, slept = [], []
    answers = [json.dumps({"data": None, "error": "Timeout. Maybe slow down a bit"}).encode(),
               json.dumps({"data": [
                   {"title": "Comici on Cima Grande", "permalink": "/r/alpinism/comments/abc/comici/", "selftext": "Did it  in\nJuly.", "created_utc": 1662130594},
                   {"title": "removed", "permalink": "/r/alpinism/comments/x/y/", "removed_by_category": "moderator"}]}).encode()]
    monkeypatch.setattr(search, "HTTP_GET", lambda url: asked.append(url) or answers[len(asked) - 1])
    monkeypatch.setattr(search, "SLEEP", slept.append)
    monkeypatch.setattr(search, "_arctic_last", [0.0])
    raw, ext, rows = search.arctic_backend("r/alpinism Cima Grande", "en", 8)
    assert len(asked) == 2 and "subreddit=alpinism" in asked[0] and "title=Cima+Grande" in asked[0] and "after=2015-01-01" in asked[0]
    assert search.ARCTIC_RETRY_AFTER in slept and any(0 < x <= search.ARCTIC_PAUSE for x in slept)       # slowed down, then paced
    assert rows == [{"title": "Comici on Cima Grande", "url": "https://www.reddit.com/r/alpinism/comments/abc/comici/",
                     "snippet": "Did it in July.", "date": "2022-09-02"}]
    assert search.site_permission(rows[0]["url"])["status"] == "blocked"       # a lead to open by hand: never fetched
    with pytest.raises(ValueError):
        search.arctic_backend("Cima Grande", "en", 8)


def test_the_reddit_lens_runs_once_and_not_per_language(offline):
    rid = new_research()
    actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it", "en"], lenses=["reddit"])
    assert [q for q, via in offline if via == "arctic"] == [f"r/{sub} {t}" for t in ("Tre Cime di Lavaredo", "Drei Zinnen") for sub in survey.SUBREDDITS]
    assert not [q for q, via in offline if via != "arctic"]


def test_sites_the_app_cannot_read_are_listed_with_links_to_search_by_hand(monkeypatch):
    """Michel, 2026-12-10: blocked or refusing sites stay in plain sight so a person can search them."""
    from research.stages import survey
    leads = [
        {"id": "L1", "kind": "social", "title": "a video", "url": "https://www.youtube.com/watch?v=x", "state": "found",
         "permission": {"status": "blocked", "basis": "terms forbid automated reading"}},
        {"id": "L2", "kind": "website", "title": "a page", "url": "https://www.example.org/a", "state": "failed",
         "state_reason": "HTTP 403: access refused; not retried", "permission": {"status": "allowed"}},
        {"id": "L3", "kind": "database", "title": "UKClimbing logbook", "url": "https://www.ukclimbing.com/logbook/",
         "state": "approved", "default_database": True, "permission": {"status": "allowed"}},
        {"id": "L4", "kind": "website", "title": "fine", "url": "https://ok.example/", "state": "captured", "permission": {"status": "allowed"}},
    ]
    monkeypatch.setattr(survey, "_load", lambda rid: {"leads": leads})
    monkeypatch.setattr(survey.store, "read_json", lambda k: {"place": {"query": "Tre Cime"}} if k.endswith("brief.json") else {"crags": []})
    monkeypatch.setattr(survey.store, "exists", lambda k: True)
    out = survey.unread_sites(AGENT, "italy/veneto/tre-cime-di-lavaredo-2e80")
    by = {s["site"]: s for s in out["sites"]}
    assert set(by) == {"youtube.com", "example.org", "ukclimbing.com"}
    assert (by["youtube.com"]["why"], by["example.org"]["why"], by["ukclimbing.com"]["why"]) == ("blocked", "refused", "not_read")
    assert out["sites"][0]["site"] == "ukclimbing.com"          # unread databases first
    assert any("Tre+Cime" in k["url"] for k in by["youtube.com"]["look"])
    assert by["example.org"]["pages"][0]["lead_id"] == "L2" and "403" in by["example.org"]["detail"]


def test_recheck_permissions_unparks_a_site_that_is_now_allowed(offline, monkeypatch):
    rid = new_research()
    actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["crags"])
    lz = by_title(rid, "vimeo")
    assert (lz["permission"]["status"], lz["state"]) == ("ask_first", "parked")
    real = search.site_permission
    monkeypatch.setattr(search, "site_permission", lambda url: {**real(url), "status": "allowed", "basis": "permission held", "rights": "permission_held"}
                        if "vimeo" in url else real(url))
    out = actions.dispatch("leads.recheck_permissions", AGENT, research_id=rid)
    assert out["changed"] == 1
    lz = by_title(rid, "vimeo")
    assert (lz["permission"]["status"], lz["state"], lz["rights"]) == ("allowed", "found", "permission_held")


def test_leads_added_while_the_survey_runs_are_kept(offline, monkeypatch):
    rid = new_research()
    real = survey.merge
    state = {"done": False}

    def merge_and_add_meanwhile(doc, lead, **kw):
        if not state["done"]:   # another stage writes a lead while the survey is working
            state["done"] = True
            actions.dispatch("leads.add", AGENT, research_id=rid, kind="website", title="added meanwhile", url="https://meanwhile.example/x")
        return real(doc, lead, **kw)
    monkeypatch.setattr(survey, "merge", merge_and_add_meanwhile)
    actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["crags"])
    assert "https://meanwhile.example/x" in leads(rid)


def test_a_running_survey_says_what_it_is_doing_and_stops_saying_it_when_it_ends(offline, monkeypatch):
    """The run card shows more than seconds: research.status "now" holds the step while the
    survey runs (here read at the moment a lead is merged), and nothing once it has ended,
    also when it failed."""
    rid = new_research()
    real, seen = survey.merge, []

    def merge_and_look(doc, lead, **kw):
        seen.append(actions.dispatch("research.status", AGENT, research_id=rid)["now"].get("survey"))
        return real(doc, lead, **kw)
    monkeypatch.setattr(survey, "merge", merge_and_look)
    actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["crags"])
    assert seen[0]["step"].startswith("Starting")                       # the standard sources come first
    assert "survey agent is reading" in seen[-1]["step"] and "language 1 of 1" in seen[-1]["step"]
    assert seen[-1]["total"] >= 1 and seen[-1]["seconds_ago"] < 60
    assert actions.dispatch("research.status", AGENT, research_id=rid)["now"] == {}

    def broken(doc, lead, **kw):
        raise KeyboardInterrupt
    monkeypatch.setattr(survey, "merge", broken)
    with pytest.raises(KeyboardInterrupt):
        actions.dispatch("survey.run", AGENT, research_id=rid, backend="fake", languages=["it"], lenses=["crags"])
    assert actions.dispatch("research.status", AGENT, research_id=rid)["now"] == {}


def test_the_irish_wiki_is_a_standard_database_only_where_it_covers(offline, monkeypatch):
    """It was added to an English research (Peak District, 2026-12-14) because the table said
    "gb". It covers Ireland and Northern Ireland only."""
    def titles(cc, region):
        doc = {"research_id": "x", "leads": []}
        survey.add_defaults(doc, {"research_id": "x", "place": {"country_code": cc, "region": region}}, AGENT, None)
        return {l["title"] for l in doc["leads"]}
    assert "Irish climbing wiki" in titles("ie", "Leinster")
    assert "Irish climbing wiki" in titles("gb", "Northern Ireland")
    assert "Irish climbing wiki" not in titles("gb", "England")
    assert "Irish climbing wiki" not in titles("gb", "Scotland")
    assert "UKClimbing logbook" in titles("gb", "England")

"""The "source not measured" mark (research/sources.py) and the labelling requests
(research/stages/labels.py)."""
import copy
import json
from collections import Counter

import pytest

from research import sources
from research.core import actions, evalkit, store
from research.core.schemas import validate
from research.stages import extract, labels, normalise, publish, review
from research.tests.conftest import AGENT, HUMAN
from research.tests.test_match import F, RID, rec
from research.tests.test_normalise import descent

TABLE = {"domains": {"camptocamp.org": {"n": 40, "kind": "database", "measured": True, "passed": True},
                     "tiny.org": {"n": 3, "kind": "blog", "measured": False, "passed": False}},
         "kinds": {"blog": {"n": 60, "sources": ["a", "b"], "covered": True, "passed": True},
                   "forum": {"n": 20, "sources": ["c"], "covered": False, "passed": False}}}
EMPTY = {"domains": {}, "kinds": {}}
CID = "0123456789abcdef"


def akey(source, name, cid=CID):
    """Where the extraction agent writes a record: extract/<source>/<capture>/<run>/<stem>.json"""
    return f"research/{RID}/extract/{source}/{cid}/extract-1/{name}.json"


@pytest.fixture
def research(monkeypatch):
    store.write_json(f"research/{RID}/brief.json", {"research_id": RID})
    store.write_json(sources.KIND_TABLE, {"domains": {"someblog.it": "blog", "aforum.de": "forum"}})
    monkeypatch.setattr(sources, "measured_table", lambda agent=sources.AGENT, fn=None: copy.deepcopy(TABLE))
    return RID


# -- the three states ---------------------------------------------------------------------

def test_registrable_domain():
    rd = sources.registrable_domain
    assert rd("https://it.wikipedia.org/wiki/Tre_Cime") == "wikipedia.org"
    assert rd("https://www.ukclimbing.co.uk/logbook/c.php?i=1") == "ukclimbing.co.uk"
    assert rd("https://www.camptocamp.org/routes/1") == evalkit.registrable_domain("https://www.camptocamp.org/routes/1")
    assert rd("upload:topo.pdf") is None and rd(None) is None


def test_three_states(research):
    m = sources.Marker(RID)
    st = lambda url, key=None: m.for_record(key or akey("x", "r"), {"source_url": url})
    assert st("https://www.camptocamp.org/routes/1")["state"] == sources.MEASURED
    k = st("https://someblog.it/spigolo")
    assert (k["state"], k["kind"], k["kind_from"]) == (sources.KIND_MEASURED, "blog", "table")
    assert st("https://aforum.de/t/1")["state"] == sources.NOT_MEASURED        # forum: one site only
    assert st("https://nobody.example/x")["state"] == sources.NOT_MEASURED     # kind unknown
    assert st("https://nobody.example/x")["kind"] is None                      # never guessed
    assert st("https://tiny.org/x")["state"] == sources.NOT_MEASURED           # too few items to count
    # a database scraper's record: the extraction agent never read it
    flat = f"research/{RID}/extract/camptocamp/123.json"
    assert st("https://nobody.example/x", flat)["state"] == sources.BY_SCRAPER
    for chk in (st("https://aforum.de/t/1"), st("https://www.camptocamp.org/routes/1")):
        validate("draft", {"research_id": RID, "crag": "c", "route": "r", "match_group": "k", "pitches": [],
                           "fields": {"name": {"candidates": [{"record": "k", "value": 1, "original": {},
                                                               "source_check": chk}],
                                               "best": 0, "agree": 1, "disputed": False}}})


def test_lead_kind_wins_over_table(research):
    store.write_json(f"research/{RID}/leads.json", {"research_id": RID, "leads": [
        {"id": "L-1", "kind": "website", "title": "forum thread", "url": "https://aforum.de/t/1", "language": "de",
         "permission": {"status": "allowed", "basis": "robots"}, "rights": "copyrighted", "state": "captured",
         "found_by": AGENT, "source_kind": "blog"}]})
    validate("leads", store.read_json(f"research/{RID}/leads.json"))
    store.write_json(f"research/{RID}/capture/aforum-de/{CID}.capture.json",
                     {"capture_id": CID, "source": "aforum-de", "url": "https://aforum.de/t/1", "status": "ok",
                      "lead_id": "L-1", "raw_key": f"research/{RID}/capture/aforum-de/{CID}.html"})
    got = sources.Marker(RID).for_record(akey("aforum-de", "r"), {"source_url": "https://aforum.de/t/1",
                                                                  "capture": f"research/{RID}/capture/aforum-de/{CID}.html"})
    assert (got["state"], got["kind"], got["kind_from"]) == (sources.KIND_MEASURED, "blog", "lead")


def test_set_kind_is_a_persons_call(research):
    store.write_json(f"research/{RID}/leads.json", {"research_id": RID, "leads": [
        {"id": "L-1", "kind": "website", "title": "t", "url": "https://aforum.de/t/1", "language": "de",
         "permission": {"status": "allowed", "basis": "robots"}, "rights": "copyrighted", "state": "found",
         "found_by": AGENT}]})
    with pytest.raises(actions.PermissionDenied):
        actions.dispatch("leads.set_kind", AGENT, research_id=RID, lead_id="L-1", kind="forum")
    actions.dispatch("leads.set_kind", HUMAN, research_id=RID, lead_id="L-1", kind="forum")
    assert store.read_json(f"research/{RID}/leads.json")["leads"][0]["source_kind"] == "forum"


def test_measured_table_lazy_and_empty(monkeypatch):
    assert sources.measured_table(fn=lambda a: {}) == EMPTY
    assert sources.measured_table(fn=lambda a: TABLE)["domains"]["camptocamp.org"]["n"] == 40
    monkeypatch.delattr(evalkit, "measured", raising=False)
    assert sources.measured_table() == EMPTY


# -- stored with the candidate, shown in review, carried to publish ------------------------------

def _group_recs():
    a = rec("camptocamp", "Spigolo Giallo", url="https://www.camptocamp.org/routes/1", grade="VI", length=350,
            descent=descent("Calata in doppia da 25 m dalla sosta", 3, 50))
    b = rec("aforum-de", "Spigolo Giallo", url="https://aforum.de/t/1", grade="VI", length=400, lang="de",
            descent=descent("Abseilen 30 m vom Stand", 4, 50))
    return {akey("camptocamp", "spigolo-giallo"): a, akey("aforum-de", "spigolo-giallo", "fedcba9876543210"): b}


def _build(table):
    recs = _group_recs()
    for k, r in recs.items():
        store.write_json(k, r)
    normalise.TRANSLATE, old = (lambda lang, fields: {}), normalise.TRANSLATE
    try:
        return normalise.build(RID, {"id": "g-1", "records": list(recs)}, recs, crag_map={},
                               marker=sources.Marker(RID, table=table))
    finally:
        normalise.TRANSLATE = old


def _strip(doc):
    d = copy.deepcopy(doc)
    for _f, _p, df in review.all_targets(d):
        for c in df["candidates"]:
            c.pop("source_check", None)
    return d


def test_stored_with_candidate(research):
    d = _build(TABLE)
    validate("draft", d)
    states = {c["record"].split("/extract/")[1].split("/")[0]: c["source_check"]["state"]
              for c in d["fields"]["length"]["candidates"]}
    assert states == {"camptocamp": sources.MEASURED, "aforum-de": sources.NOT_MEASURED}
    assert all("source_check" in c for _f, _p, df in review.all_targets(d) for c in df["candidates"])


def _write_draft(doc):
    k = review.keys(RID, "cima-grande", "spigolo-giallo")["draft"]
    store.write_json(k, doc)
    return k


def test_review_shows_stored_or_computed_mark_and_carries_it(research):
    d = _build(TABLE)
    _write_draft(d)
    v = actions.dispatch("review.get", AGENT, research_id=RID, crag="cima-grande", route="spigolo-giallo")
    length = next(f for f in v["disputed"] if f["field"] == "length")
    marks = [c["source_check"] for c in length["candidates"]]
    assert all(m["stored"] for m in marks)
    nm = next(m for m in marks if m["state"] == sources.NOT_MEASURED)
    assert nm["title"] == sources.NOT_MEASURED_TITLE and nm["domain"] == "aforum.de"
    # an older draft without marks: computed at review time, said so, file untouched
    k = _write_draft(_strip(d))
    v = actions.dispatch("review.get", AGENT, research_id=RID, crag="cima-grande", route="spigolo-giallo")
    length = next(f for f in v["disputed"] if f["field"] == "length")
    assert {c["source_check"]["stored"] for c in length["candidates"]} == {False}
    assert "source_check" not in json.dumps(store.read_json(k)["fields"])
    # a human decision carries the mark into the decisions and the publish sign-off list
    i = next(c["index"] for c in length["candidates"] if c["source_check"]["state"] == sources.NOT_MEASURED)
    actions.dispatch("review.decide", HUMAN, research_id=RID, crag="cima-grande", route="spigolo-giallo",
                     op="field", field="length", choice="pick", candidate=i)
    dec = review.load_decisions(RID, "cima-grande", "spigolo-giallo")
    assert dec["fields"]["length"]["values"][0]["source_check"]["state"] == sources.NOT_MEASURED
    chk = actions.dispatch("publish.route", HUMAN, research_id=RID, crag="cima-grande", route="spigolo-giallo",
                           check=True)
    assert {"target": "length", "state": sources.NOT_MEASURED, "domain": "aforum.de"}.items() <= \
        next(x for x in chk["source_checks"] if x["target"] == "length").items()
    rec_, _p, _n, _d = publish.build(HUMAN, RID, "cima-grande", "spigolo-giallo")
    assert rec_["fields"]["length"]["values"][0]["attribution"]["source_check"]["state"] == sources.NOT_MEASURED


def test_descent_section_unchanged_by_the_mark(research):
    measured_all = {"domains": {"camptocamp.org": {"n": 40, "measured": True}, "aforum.de": {"n": 40, "measured": True}},
                    "kinds": {}}
    a, b = _build(measured_all), _build(EMPTY)
    assert _strip(a) == _strip(b)       # the mark changes nothing else in the draft
    for f, df in a["fields"].items():
        if f.startswith("descent"):
            assert df["best"] is None and review.suggestion_of(f, df) is None
    _write_draft(a)
    v = actions.dispatch("review.get", AGENT, research_id=RID, crag="cima-grande", route="spigolo-giallo")
    assert v["sections"]["descent"]["human_only"]
    assert all(f["suggestion"] is None for f in v["disputed"] + v["agreed"] if f["descent"])


# -- rule 2: ask for labels ------------------------------------------------------------------

def test_threshold_creates_one_request_per_domain_idempotent(research, monkeypatch):
    counts = Counter({"big.org": sources.LABEL_THRESHOLD + 1, "edge.org": sources.LABEL_THRESHOLD,
                      "camptocamp.org": 99})
    r = labels.check(RID, AGENT, counts=counts, table=TABLE)
    assert r["created"] == ["big.org"]        # over the threshold, not measured; measured ones are never asked
    assert labels.check(RID, AGENT, counts=counts, table=TABLE)["created"] == []
    assert len(labels.load_requests(RID)["requests"]) == 1
    box = actions.dispatch("inbox.list", AGENT, research_id=RID)["waiting_for_human"]
    asks = [i for i in box if i["kind"] == "label_request"]
    assert len(asks) == 1 and asks[0]["title"] == "Label 15 pages from big.org so it gets its own score"
    assert asks[0]["items"] == ["big.org"] and asks[0]["blocks"] is False
    # once the site has its own score the request leaves the inbox
    monkeypatch.setattr(sources, "measured_table", lambda agent=sources.AGENT, fn=None:
                        {"domains": {"big.org": {"n": 20, "measured": True}}, "kinds": {}})
    box = actions.dispatch("inbox.list", AGENT, research_id=RID)["waiting_for_human"]
    assert not [i for i in box if i["kind"] == "label_request"]


def test_labels_request_action_counts_agent_records_only(research, monkeypatch):
    recs = {akey("bigsite", f"r{i}", f"{i:016x}"): {"source_url": f"https://www.big.org/{i}"} for i in range(31)}
    recs.update({f"research/{RID}/extract/osm/{i}.json": {"source_url": f"https://osm.org/{i}"} for i in range(40)})
    monkeypatch.setattr(extract, "current_records", lambda rid, **kw: recs)
    r = actions.dispatch("labels.request", AGENT, research_id=RID)
    assert r["created"] == ["big.org"] and r["counts"] == {"big.org": 31}
    assert actions.dispatch("labels.request", AGENT, research_id=RID)["created"] == []


def _pages(n, domain="x.org"):
    for i in range(n):
        cid = f"{i:016x}" if domain == "x.org" else f"{i + 1000:016x}"
        base = f"research/{RID}/capture/{domain}/{cid}"
        store.write_bytes(base + ".html", b"<p>page</p>")
        store.write_bytes(base + ".clean.txt", f"page {i} of {domain}".encode())
        store.write_json(base + ".capture.json", {"capture_id": cid, "source": domain, "url": f"https://www.{domain}/{i}",
                                                  "status": "ok", "raw_key": base + ".html",
                                                  "content_type": "text/html", "lead_id": None})


def test_sampler_is_stable_and_writes_drafts(research):
    _pages(40)
    _pages(5, "other.org")
    a = [e["capture_id"] for _r, e in labels.sample("x.org")]
    assert len(a) == 15 and a == [e["capture_id"] for _r, e in labels.sample("x.org")]
    assert a != [e["capture_id"] for _r, e in labels.sample("x.org", seed=1)]
    out = labels.write_drafts("x.org", research_id=RID)
    assert out["key"] == "_gold/extraction/requests/x.org/drafts.jsonl" and len(out["added"]) == 15
    items = store.read_jsonl(out["key"])
    assert {i["status"] for i in items} == {"draft"} and {i["domain"] for i in items} == {"x.org"}
    assert items[0]["text"].startswith("page ") and items[0]["expected"] == {"routes": [labels.EMPTY_ROUTE]}
    assert set(items[0]) >= {"id", "source", "domain", "kind", "url", "text", "expected", "status"}
    # a rerun keeps what is there (a person may be filling it in) and adds nothing
    again = labels.write_drafts("x.org", research_id=RID)
    assert again["added"] == [] and len(store.read_jsonl(out["key"])) == 15
    assert len(labels.sample("other.org")) == 5

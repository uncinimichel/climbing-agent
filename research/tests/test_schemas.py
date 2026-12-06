import copy

import pytest

from research.core.schemas import KINDS, SchemaError, validate

H = {"kind": "human", "name": "michel"}
A = {"kind": "agent", "name": "survey"}
CAP = "research/italy/veneto/tre-cime-ab12/capture/c2c/0123456789abcdef.html"
PIC = "research/italy/veneto/tre-cime-ab12/capture/c2c/fedcba9876543210.jpg"
LIN = {"research_id": "italy/veneto/tre-cime-ab12", "run": "extract-2", "stage": "extract",
       "created_at": "2026-12-01T10:00:00+0000", "actor": A, "derived_from": [CAP]}


def f(value, as_written, quote=None, picture=None):
    ev = {"capture": CAP}
    if quote:
        ev["quote"] = quote
    if picture:
        ev["picture"] = picture
    return {"value": value, "as_written": as_written, "evidence": [ev]}


NATIVE = {
    "lineage": LIN, "source": "camptocamp", "source_url": "https://www.camptocamp.org/routes/1",
    "capture": CAP, "language": "it",
    "name": f("Spigolo Giallo", "Spigolo Giallo", quote="Spigolo Giallo"),
    "crag": f("Cima Piccola", "Cima Piccola di Lavaredo", quote="Cima Piccola di Lavaredo"),
    "sector": None,
    "grade": f({"value": "VI", "system": "uiaa"}, "VI", quote="difficoltà VI"),
    "length": f({"value": 350, "unit": "m"}, "350 m", quote="sviluppo 350 m"),
    "pitch_count": f(12, "12 tiri", quote="12 tiri"),
    "pitches": [{"number": 1, "length": f({"value": 30, "unit": "m"}, "30 m", quote="L1 30 m"),
                 "grade": None, "description": None,
                 "pictures": [{"picture": PIC, "capture": CAP, "caption": "topo"}]}],
    "gear": None,
    "approach": {"text": f("Dal rifugio Auronzo...", "Dal rifugio Auronzo...", quote="Dal rifugio Auronzo"),
                 "steps": [], "pictures": [],
                 "map_features": [{"kind": "parking", "label": "Rifugio Auronzo",
                                   "geometry": {"type": "Point", "coordinates": [12.29, 46.61]},
                                   "evidence": [{"capture": CAP, "quote": "parcheggio Auronzo"}]}]},
    "parking": None,
    "descent": {"method": f("abseil", "in doppia", quote="discesa in doppia"),
                "text": None, "steps": [],
                "abseil_count": f(8, "8 doppie", quote="8 doppie"),
                "abseils": [{"number": 1, "length": f({"value": 25, "unit": "m"}, "25 m", picture=PIC),
                             "anchor": None}],
                "rope_length": None, "pictures": [], "map_features": []},
    "access_text": None, "restriction_text": None, "first_ascent": None, "description": None,
    "pictures": [],
}

VALID = {
    "brief": {"lineage": {**LIN, "run": "brief-1", "stage": "brief", "derived_from": []},
              "research_id": "italy/veneto/tre-cime-ab12",
              "place": {"query": "Tre Cime", "name": "Tre Cime di Lavaredo", "lat": 46.62, "lon": 12.30,
                        "country": "Italy", "country_code": "it", "region": "Veneto"},
              "radius_km": 6, "bbox": [46.5, 12.2, 46.7, 12.4], "languages": ["it", "de", "en"],
              "route_filter": {"min_pitches": 2}},
    "lead": {"id": "l1", "kind": "website", "title": "Blog", "url": "https://x.it", "language": "it",
             "permission": {"status": "allowed", "basis": "robots.txt allows"},
             "rights": "copyrighted", "state": "found", "found_by": A},
    "leads": {"research_id": "italy/veneto/tre-cime-ab12", "leads": [
        {"id": "b1", "kind": "book_to_buy", "title": "Dolomiti Est", "language": "it",
         "permission": {"status": "ask_first", "basis": "publisher", "contact": "x@y.it"},
         "rights": "copyrighted", "state": "parked", "found_by": H}]},
    "roster": {"research_id": "italy/veneto/tre-cime-ab12", "crags": [
        {"id": "cima-piccola", "name": "Cima Piccola", "sources": [{"source": "camptocamp", "source_id": "1"}],
         "routes": [{"id": "spigolo-giallo", "name": "Spigolo Giallo", "grade": {"value": "VI", "system": "uiaa"},
                     "pitches": 12, "sources": [{"source": "camptocamp"}], "ticked": False, "search": True}]}]},
    "capture": {"capture_id": "0123456789abcdef", "source": "c2c", "url": "https://www.camptocamp.org/routes/1",
                "status": "ok", "fetched_at": "2026-12-01T10:00:00+0000", "raw_key": CAP, "rights": "open_licence"},
    "native-record": NATIVE,
    "match-group": {"id": "g1", "research_id": "italy/veneto/tre-cime-ab12", "records": [CAP],
                    "score": 0.92, "reasons": ["same name"], "state": "confirmed", "proposed_by": A,
                    "decided_by": H, "decided_at": "2026-12-01"},
    "draft": {"research_id": "italy/veneto/tre-cime-ab12", "crag": "cima-piccola", "route": "spigolo-giallo",
              "match_group": "research/italy/veneto/tre-cime-ab12/match/g1.json",
              "fields": {"length": {"candidates": [{"record": CAP, "value": 350, "original": NATIVE["length"]}],
                                    "best": 0, "agree": 1, "disputed": False}},
              "pitches": []},
    "curated-record": {"key": "record/italy/veneto/cima-piccola/spigolo-giallo.json", "version": 2,
                       "derived_from": [CAP], "map_features": [], "pitches": [],
                       "fields": {"length": {"values": [
                           {"value": 100, "attribution": {"kind": "source", "record": CAP}},
                           {"value": 150, "attribution": {"kind": "curator", "actor": H}}],
                           "decision": "several", "decided_by": H, "decided_at": "2026-12-01"}},
                       "published_by": H, "published_at": "2026-12-01"},
}


def _break(kind, doc):
    d = copy.deepcopy(doc)
    if kind == "brief":
        d["languages"] = ["it"]                         # English is always included
    elif kind == "lead":
        d["state"] = "approved"; d["permission"]["status"] = "blocked"
    elif kind == "leads":
        d["leads"][0]["kind"] = "magazine"
    elif kind == "roster":
        del d["crags"][0]["routes"][0]["ticked"]
    elif kind == "capture":
        d["status"] = "failed"                          # failed needs a reason
    elif kind == "native-record":
        d["descent"]["abseil_count"]["evidence"] = []   # a descent fact with no evidence
    elif kind == "match-group":
        d["decided_by"] = A                             # only a human confirms
    elif kind == "draft":
        d["fields"]["length"]["agree"] = -1
    elif kind == "curated-record":
        d["published_by"] = A                           # humans publish
    return d


def test_every_kind_has_examples():
    assert set(VALID) == set(KINDS)


@pytest.mark.parametrize("kind", sorted(VALID))
def test_valid(kind):
    validate(kind, VALID[kind])


@pytest.mark.parametrize("kind", sorted(VALID))
def test_invalid(kind):
    with pytest.raises(SchemaError):
        validate(kind, _break(kind, VALID[kind]))


def test_native_field_needs_as_written():
    d = copy.deepcopy(NATIVE)
    del d["grade"]["as_written"]
    with pytest.raises(SchemaError, match="as_written"):
        validate("native-record", d)


def test_unknown_kind():
    with pytest.raises(SchemaError, match="unknown schema kind"):
        validate("nope", {})


# -- optional "source not measured" fields (research/sources.py) ---------------------------------

CHECK = {"state": "source not measured", "domain": "aforum.de", "kind": None, "kind_from": None,
         "domain_n": None, "kind_sources": None, "agent": "description", "at": "2026-12-03T10:00:00+0000"}


def test_source_check_on_draft_candidate_and_curated_value():
    d = copy.deepcopy(VALID["draft"])
    d["fields"]["length"]["candidates"][0]["source_check"] = CHECK
    validate("draft", d)
    c = copy.deepcopy(VALID["curated-record"])
    c["fields"]["length"]["values"][0]["attribution"]["source_check"] = {**CHECK, "state": "kind measured", "kind": "blog"}
    validate("curated-record", c)
    for bad in ({**CHECK, "state": "probably fine"}, {**CHECK, "kind": "magazine"}, {"domain": "x.org"}):
        d["fields"]["length"]["candidates"][0]["source_check"] = bad
        with pytest.raises(SchemaError):
            validate("draft", d)


def test_lead_source_kind_optional_and_closed():
    lead = copy.deepcopy(VALID["lead"])
    validate("lead", lead)
    for k in ("database", "blog", "guidebook", "forum", "scan", None):
        validate("lead", {**lead, "source_kind": k})
    with pytest.raises(SchemaError):
        validate("lead", {**lead, "source_kind": "guessed"})


def test_capture_cleaning_mode_and_needs_browser_optional():
    cap = copy.deepcopy(VALID["capture"])
    validate("capture", cap)   # older captures have none of the new fields
    for mode in ("minimal", "trimmed", "fallback", None):
        validate("capture", {**cap, "text_mode": mode})
    validate("capture", {**cap, "text_status": "needs_browser", "needs_browser": True,
                         "needs_browser_reason": "an empty app root (#app)"})
    validate("capture", {**cap, "needs_browser": False, "needs_browser_reason": None})
    for bad in ({"text_mode": "everything"}, {"needs_browser": "yes"}, {"text_status": "browser"},
                {"needs_browser_reason": "x" * 501}):
        with pytest.raises(SchemaError):
            validate("capture", {**cap, **bad})


def test_lead_needs_browser_roll_up_optional():
    lead = copy.deepcopy(VALID["lead"])
    validate("lead", {**lead, "needs_browser": True, "needs_browser_reason": "1 of 3 captured pages ..."})
    validate("lead", {**lead, "needs_browser": None})
    with pytest.raises(SchemaError):
        validate("lead", {**lead, "needs_browser": "maybe"})

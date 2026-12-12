"""Pictures travel from the native records to the draft, the published record and the
multi-pitch.com view: per source, with their place, sorted by rights, never decided.
Small made-up records only."""
import json

import pytest

from research.core import actions, store
from research.core.schemas import validate
from research.export import multipitch as mp
from research.stages import normalise
from research.tests.conftest import HUMAN
from research.tests.test_match import F, RID, rec
from research.tests.test_publish import decide_everything, pub
from research.tests import test_review as tr

CAP = f"research/{RID}/capture"


def pic(source, n, caption=None):
    return {"picture": f"{CAP}/{source}/{n:016x}.jpg", "capture": f"{CAP}/{source}/page.html", "caption": caption}


def section(pictures=(), steps=()):
    return {"text": F("Walk up the path"), "steps": [{"number": i, "text": F(f"step {i}"), "pictures": list(p)}
                                                    for i, p in enumerate(steps, 1)],
            "pictures": list(pictures), "map_features": []}


def descent_section(pictures=(), steps=()):
    d = {"method": None, "text": F("Abseil the face"), "abseil_count": None, "abseils": [], "rope_length": None,
         "map_features": [], "pictures": list(pictures),
         "steps": [{"number": i, "text": F(f"down {i}"), "pictures": list(p)} for i, p in enumerate(steps, 1)]}
    return d


def source_a():
    r = rec("sitea", "Spigolo", lang="en", grade="VI")
    r["pictures"] = [pic("sitea", 1, "The face")]
    r["pitches"] = [{"number": 1, "length": None, "grade": F({"value": "VI", "system": "uiaa"}, "VI"),
                     "description": None, "pictures": [pic("sitea", 2)]},
                    {"number": 2, "length": None, "grade": None, "description": F("a slab"),
                     "pictures": [pic("sitea", 3, "topo of pitch 2")]}]
    r["approach"] = section([pic("sitea", 4)], steps=[[pic("sitea", 5)]])
    r["parking"] = section([pic("sitea", 6)])
    r["descent"] = descent_section([pic("sitea", 7)], steps=[[], [pic("sitea", 8)]])
    validate("native-record", r)
    return r


def source_b():
    r = rec("siteb", "Spigolo", lang="en", grade="VI")
    r["pictures"] = [pic("siteb", 1, "Same face, other site")]
    r["pitches"] = [{"number": 1, "length": None, "grade": None, "description": F("a crack"),
                     "pictures": [pic("siteb", 2)]}]
    validate("native-record", r)
    return r


# ------------------------------------------------------------ normalise


def test_normalise_carries_every_place_per_source_without_merging():
    a, b = source_a(), source_b()
    recs = {f"{RID}/a.json": a, f"{RID}/b.json": b}
    doc = normalise.build(RID, {"id": "g-1", "records": list(recs)}, recs, crag_map={})
    validate("draft", doc)
    got = [(p["record"], p["place"], p["pitch"], p["step"], p["target"], p["picture"].rsplit("/", 2)[1])
           for p in doc["pictures"]]
    ka, kb = list(recs)
    assert got == [
        (ka, "route", None, None, "pictures", "sitea"),
        (ka, "pitch", 1, None, "p1:pictures", "sitea"),
        (ka, "pitch", 2, None, "p2:pictures", "sitea"),
        (ka, "approach", None, None, "approach.pictures", "sitea"),
        (ka, "approach", None, 1, "approach.step.1", "sitea"),
        (ka, "parking", None, None, "parking.pictures", "sitea"),
        (ka, "descent", None, None, "descent.pictures", "sitea"),
        (ka, "descent", None, 2, "descent.step.2", "sitea"),
        (kb, "route", None, None, "pictures", "siteb"),
        (kb, "pitch", 1, None, "p1:pictures", "siteb")]
    # each keeps its own capture and caption; two sources' route pictures stay two entries
    assert doc["pictures"][2]["caption"] == "topo of pitch 2"
    assert doc["pictures"][0]["capture"] == f"{CAP}/sitea/page.html"
    # no field and no decision is made from a picture
    assert "pictures" not in doc["fields"] and not any("picture" in f for f in doc["fields"])
    assert all("pictures" not in p["fields"] for p in doc["pitches"])


def test_old_native_records_without_pictures_still_draft():
    r = rec("sitea", "Spigolo", lang="en", grade="VI")
    del r["pictures"]                       # an old record that never listed pictures
    r["approach"] = {"text": F("Walk"), "steps": [{"number": 1, "text": F("go")}], "map_features": []}
    recs = {f"{RID}/old.json": r}
    doc = normalise.build(RID, {"id": "g-1", "records": list(recs)}, recs, crag_map={})
    validate("draft", doc)
    assert doc["pictures"] == []


# ------------------------------------------------------------ publish

P = tr.P
PLACES = {  # picture -> (rights, target, caption)
    f"{P}/capture/thecrag/1000000000000001.jpg": ("open_licence", "pictures", "the face"),
    f"{P}/capture/thecrag/1000000000000002.jpg": ("permission_held", "p2:pictures", None),
    f"{P}/capture/ukc/1000000000000003.jpg": ("copyrighted", "approach.pictures", "the path"),
    f"{P}/capture/thecrag/1000000000000004.jpg": ("own", "approach.step.1", None),
    f"{P}/capture/thecrag/1000000000000005.jpg": ("open_licence", "parking.pictures", "car park"),
    f"{P}/capture/thecrag/1000000000000006.jpg": ("open_licence", "descent.pictures", "abseil line"),
    f"{P}/capture/ukc/1000000000000007.jpg": (None, "descent.step.2", "gully"),
    f"{P}/capture/ukc/1000000000000008.jpg": ("copyrighted", "p1:pictures", "topo"),
}


@pytest.fixture
def draft_with_pictures():
    tr.make_fixture()
    for key, (rights, _t, _c) in PLACES.items():
        store.write_bytes(key, b"raw")
        store.write_json(key.rsplit(".", 1)[0] + ".capture.json", {
            "capture_id": key.rsplit("/", 1)[1][:16], "source": "x", "url": f"https://example.org/{key[-8:]}",
            "status": "ok", "content_type": "image/jpeg", "raw_key": key, "rights": rights})
    k = f"{P}/draft/{tr.CRAG}/{tr.ROUTE}.json"
    d = store.read_json(k)
    d["pictures"] = []
    for key, (_r, target, caption) in PLACES.items():
        place, pitch = mp.picture_place(target)
        cap = tr.CAP_B if "/thecrag/" in key else tr.CAP_A
        d["pictures"].append({"picture": key, "capture": cap, "caption": caption,
                              "record": tr.NAT_B if cap == tr.CAP_B else tr.NAT_A, "place": place,
                              "pitch": pitch, "step": None, "target": target})
    # the same picture linked at a second place is kept at both
    first = next(iter(PLACES))
    d["pictures"].append({**d["pictures"][0], "target": "p1:pictures", "place": "pitch", "pitch": 1})
    validate("draft", d)
    store.write_json(k, d)
    return first


def test_pictures_need_no_decision_and_never_block(draft_with_pictures):
    v = actions.dispatch("review.get", HUMAN, **tr.ROUTE_ARGS)
    assert v["open_disputes"] == ["length", "p1:grade"]          # the same as without pictures
    assert len(v["pictures"]) == len(PLACES) + 1
    assert {p["place"] for p in v["pictures"]} == {"route", "pitch", "approach", "parking", "descent"}
    assert sum(p["private"] for p in v["pictures"]) == 3
    decide_everything()
    r = pub(check=True)
    assert r["ready"], r["problems"]
    assert not any("picture" in json.dumps(p) for p in r["problems"])


def test_publish_sorts_pictures_by_rights_and_keeps_their_place(draft_with_pictures):
    decide_everything()
    r = pub()
    rec_ = store.read_json(r["key"])
    validate("curated-record", rec_)
    attached = {(p["picture"], p["target"]): p for p in rec_["pictures"]}
    private = {(p["picture"], p["target"]): p for p in rec_["private_evidence"]}
    for key, (rights, target, caption) in PLACES.items():
        p = (attached if rights in ("own", "open_licence", "permission_held") else private)[(key, target)]
        assert (p["rights"], p["caption"]) == (rights, caption)
        assert p["capture"] in (tr.CAP_A, tr.CAP_B)              # the source page it was linked on
    assert (draft_with_pictures, "pictures") in attached and (draft_with_pictures, "p1:pictures") in attached
    assert not set(attached) & set(private)
    assert r["pictures_attached"] == len(attached) and r["pictures_private"] == len(private)


# ------------------------------------------------------------ the multi-pitch.com view


def ref(n, rights, target, caption=None):
    return {"picture": f"research/x/capture/sitea/{n:016x}.jpg", "capture": "research/x/capture/sitea/page.html",
            "caption": caption, "rights": rights, "url": None, "target": target}


def record(pictures=(), private=()):
    return {"key": "record/spain/region/crag/route.json", "version": 1, "fields": {}, "pitches": [
        {"number": 1, "fields": {}}, {"number": 2, "fields": {}}], "map_features": [],
        "pictures": list(pictures), "private_evidence": list(private), "published_by": HUMAN, "published_at": "t"}


def test_converter_fills_tile_pictures_and_places():
    got = mp.convert(record([ref(1, "own", "p2:pictures"), ref(2, "open_licence", "pictures", "the crag"),
                             ref(3, "permission_held", "approach.step.1"), ref(4, "own", "parking.pictures"),
                             ref(5, "own", "descent.pictures")]))
    d = got["climbData"]
    assert got["card"]["tileImage"]["picture"].endswith("2.jpg")      # a route picture first
    assert len(d["pictures"]) == 5
    assert [p["picture"][-5:] for p in d["pitchInfo"][1]["pictures"]] == ["1.jpg"] and d["pitchInfo"][0]["pictures"] == []
    assert [p["place"] for p in d["approachPictures"]] == ["approach", "parking"]
    assert [p["place"] for p in d["descentPictures"]] == ["descent"]
    assert d["topo"] is None                                            # nothing says topo


def test_topo_only_when_stated():
    pics = [ref(1, "own", "pictures", "the north face"), ref(2, "own", "pictures"), ref(3, "own", "pictures", "Topo de la vía")]
    assert mp.convert(record(pics[:2]))["climbData"]["topo"] is None
    # the caption says so in words
    t = mp.convert(record(pics))["climbData"]["topo"]
    assert t["picture"].endswith("3.jpg") and "caption" in t["topo_by"]
    # the picture agent's label says so
    info = {pics[1]["picture"]: {"label": {"kind": "topo_line", "legibility": 3, "text": None}}}
    t = mp.convert(record(pics[:2]), picture_info=info)["climbData"]["topo"]
    assert t["picture"].endswith("2.jpg") and "picture agent" in t["topo_by"]
    # both stated: the one the agent labels a topo fills the topo place first
    t = mp.convert(record(pics), picture_info=info)["climbData"]["topo"]
    assert t["picture"].endswith("2.jpg")
    # the alt text says so; a label of another kind or a failed label says nothing
    assert mp.convert(record(pics[:1]), picture_info={pics[0]["picture"]: {"alt": "croquis"}})["climbData"]["topo"]
    for lab in ({"kind": "route_photo"}, {"error": "failed"}):
        assert mp.convert(record(pics[:2]), picture_info={pics[1]["picture"]: {"label": lab}})["climbData"]["topo"] is None


def test_pictures_without_held_rights_fill_their_places_with_a_tag():
    closed = [ref(7, "copyrighted", "pictures", "topo"), ref(8, None, "p1:pictures")]
    got = mp.convert(record([ref(1, "own", "pictures")], closed))
    d = got["climbData"]
    assert "private" not in got
    assert [p["picture"][-5:] for p in d["pictures"]] == ["1.jpg", "7.jpg", "8.jpg"]     # nothing dropped
    assert got["card"]["tileImage"]["picture"].endswith("1.jpg")
    assert d["topo"]["picture"].endswith("7.jpg") and d["topo"]["free"] is False        # its caption says topo
    assert d["topo"]["tag"] == "© sitea · copyrighted"
    assert [p["picture"][-5:] for p in d["pitchInfo"][0]["pictures"]] == ["8.jpg"]
    assert d["pitchInfo"][0]["pictures"][0]["tag"] == "sitea · rights not recorded"
    assert [p["free"] for p in d["pictures"]] == [True, False, False]
    only = mp.convert(record([], closed))
    assert only["card"]["tileImage"]["picture"].endswith("7.jpg") and only["card"]["tileImage"]["free"] is False
    assert only["climbData"]["topo"]["picture"].endswith("7.jpg")


def test_order_in_a_place_keeps_the_record_order():
    # a copyrighted picture listed first stays first: freeness only breaks ties between the lists
    got = mp.convert(record([ref(2, "copyrighted", "pictures"), ref(3, "own", "pictures")]))
    assert [p["picture"][-5:] for p in got["climbData"]["pictures"]] == ["2.jpg", "3.jpg"]
    assert got["card"]["tileImage"]["picture"].endswith("2.jpg")


def test_published_map_reads_labels_and_site_names():
    from research.stages import publish
    rid = "spain/region/test-ab12"
    pp = f"research/{rid}"
    page, img = f"{pp}/capture/site-a/aaaaaaaaaaaaaaaa.html", f"{pp}/capture/site-a/bbbbbbbbbbbbbbbb.jpg"
    store.write_json(f"{pp}/brief.json", {"research_id": rid})
    store.write_json(f"{pp}/capture/site-a/aaaaaaaaaaaaaaaa.capture.json",
                     {"capture_id": "aaaaaaaaaaaaaaaa", "source": "site-a", "url": "https://www.site-a.example/route", "rights": "own"})
    store.write_json(f"{pp}/capture/site-a/bbbbbbbbbbbbbbbb.capture.json",
                     {"capture_id": "bbbbbbbbbbbbbbbb", "source": "site-a", "parent": "aaaaaaaaaaaaaaaa", "raw_key": img,
                      "content_type": "image/jpeg", "status": "ok", "rights": "own", "alt": None})
    store.write_json(f"{pp}/extract/site-a/aaaaaaaaaaaaaaaa/extract-3/_summary.json",
                     {"picture_labels": {img: {"kind": "topo_diagram", "legibility": 2, "text": None}}})
    key = publish.record_key(rid, "crag", "route")
    r = record([{"picture": img, "capture": page, "caption": None, "rights": "own", "url": None, "target": "pictures"}])
    store.write_json(key, {**r, "key": key, "research_id": rid, "legacy": False, "derived_from": []})
    row = actions.dispatch("web.published_map", HUMAN, research_id=rid)["routes"][0]
    t = row["climb"]["climbData"]["topo"]
    assert t["picture"] == img and t["label"] == "topo_diagram" and t["site"] == "site-a.example"


def test_a_picture_too_big_to_send_comes_as_a_smaller_copy(monkeypatch):
    from io import BytesIO

    from PIL import Image

    from research.stages import webread
    rid = "spain/region/test-ab12"
    raw = f"research/{rid}/capture/site-a/cccccccccccccccc.png"
    buf = BytesIO()
    Image.new("RGBA", (400, 900), (200, 30, 30, 255)).save(buf, "PNG")
    store.write_bytes(raw, buf.getvalue())
    store.write_json(f"research/{rid}/capture/site-a/cccccccccccccccc.capture.json",
                     {"capture_id": "cccccccccccccccc", "raw_key": raw, "content_type": "image/png", "status": "ok", "rights": "own"})
    got = actions.dispatch("web.picture", HUMAN, research_id=rid, key=raw)
    assert got["content_type"] == "image/png" and "scaled" not in got
    monkeypatch.setattr(webread, "PICTURE_CAP", 100)
    monkeypatch.setattr(webread, "SCALE_SIDE", 300)
    got = actions.dispatch("web.picture", HUMAN, research_id=rid, key=raw)
    assert got["content_type"] == "image/jpeg" and got["scaled"]["from_size"] == [400, 900]
    assert got["scaled"]["size"] == [133, 300]
    assert store.read_bytes(raw) == buf.getvalue()                      # the stored file is unchanged
    monkeypatch.setattr(webread, "SCALE_CAP", 100)
    with pytest.raises(ValueError):
        actions.dispatch("web.picture", HUMAN, research_id=rid, key=raw)

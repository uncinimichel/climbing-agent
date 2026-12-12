"""Pictures on a route's own pages that no reader linked: offered in review with their label,
caption and site; attached only by a person; a page with several routes offers to each.
Made-up records and tiny files only."""
import pytest

from research.core import actions, ids, store
from research.core.actions import ActionError, PermissionDenied
from research.stages import extract, picturereview, publish, review
from research.tests.conftest import AGENT, HUMAN

RID = "italy/veneto/pics-ab12"
P = ids.research_prefix(RID)
CAP = f"{P}/capture/site-example"
RUN = f"{P}/extract/site-example/page1/extract-1"


def _pic(n, caption=None):
    k = f"{CAP}/pic{n}.jpg"
    store.write_bytes(k, b"\xff\xd8x")
    store.write_json(f"{CAP}/pic{n}.capture.json", {"capture_id": f"pic{n}", "source": "site-example",
                                                    "url": f"https://site.example/img/{n}.jpg", "status": "ok",
                                                    "content_type": "image/jpeg", "raw_key": k, "parent": "page1",
                                                    "rights": "open_licence", "caption": caption})
    return k


def _rec(name, pictures=()):
    return {"name": {"value": name}, "capture": f"{CAP}/page1.html", "source_url": "https://site.example/routes",
            "pictures": [{"picture": p, "capture": f"{CAP}/page1.html", "caption": None} for p in pictures]}


@pytest.fixture
def page():
    """One page that holds two routes. The reader linked pic1 to Alpha and pic2 to Beta;
    pic3 to pic6 it linked to none."""
    store.write_bytes(f"{CAP}/page1.html", b"<html></html>")
    store.write_json(f"{CAP}/page1.capture.json", {"capture_id": "page1", "source": "site-example", "status": "ok",
                                                   "url": "https://site.example/routes", "content_type": "text/html",
                                                   "raw_key": f"{CAP}/page1.html", "rights": "open_licence"})
    pics = {n: _pic(n, f"caption {n}") for n in range(1, 7)}
    store.write_json(f"{RUN}/alpha.json", _rec("Alpha", [pics[1]]))
    store.write_json(f"{RUN}/beta.json", _rec("Beta", [pics[2]]))
    store.write_json(f"{RUN}/_summary.json", {"records": [f"{RUN}/alpha.json", f"{RUN}/beta.json"]})
    for n, kind in ((3, "topo_line"), (4, "junk"), (5, "people")):
        extract.save_label(RID, pics[n], {"kind": kind, "legibility": 3, "text": None, "printed_credit": None},
                           page=f"{CAP}/page1.html", version="v", model="haiku", g=None, run="extract-9", actor=AGENT)
    mg = f"{P}/match/groups/g-1.json"
    store.write_json(mg, {"records": [f"{RUN}/alpha.json"]})
    store.write_json(review.keys(RID, "crag", "alpha")["draft"],
                     {"research_id": RID, "crag": "Crag", "route": "Alpha", "match_group": mg, "fields": {}, "pitches": [],
                      "pictures": [{"picture": pics[1], "capture": f"{CAP}/page1.html", "caption": None,
                                    "record": f"{RUN}/alpha.json", "place": "route", "target": "pictures"}]})
    return pics


ARGS = dict(research_id=RID, crag="crag", route="alpha")


def test_offers_the_page_pictures_no_reader_linked_to_this_route(page):
    got = actions.dispatch("web.route_pictures", AGENT, **ARGS)
    rows = {r["picture"]: r for r in got["pictures"]}
    assert set(rows) == {page[n] for n in (2, 3, 4, 5, 6)}            # pic1 is linked to Alpha: not offered
    assert rows[page[2]]["linked_elsewhere"] == ["Beta"]             # linked to the other route, offered here
    assert all(r["page_routes"] == 2 for r in rows.values())
    assert {n for n in range(2, 7) if rows[page[n]]["folded"]} == {4, 5}   # junk and people folded, still listed
    assert rows[page[3]]["label"]["kind"] == "topo_line" and rows[page[6]]["label"] is None
    assert rows[page[3]]["caption"] == "caption 3" and rows[page[3]]["site"] == "site.example"
    assert got["counts"] == {"offered": 5, "folded": 2, "attached": 0}
    # nothing was attached by offering: the draft and the decisions are as they were
    assert review.load_decisions(RID, "crag", "alpha")["version"] == 0


def test_only_a_person_attaches_and_it_reaches_publish(page):
    with pytest.raises(PermissionDenied):
        actions.dispatch("review.attach_picture", AGENT, **ARGS, picture=page[3], place="route")
    with pytest.raises(ActionError, match="no reader linked"):
        actions.dispatch("review.attach_picture", HUMAN, **ARGS, picture=page[1], place="route")   # already linked
    with pytest.raises(ActionError, match="pitch number"):
        actions.dispatch("review.attach_picture", HUMAN, **ARGS, picture=page[3], place="pitch")
    actions.dispatch("review.attach_picture", HUMAN, **ARGS, picture=page[3], place="pitch", pitch=2, note="the topo of pitch 2")
    actions.dispatch("review.attach_picture", HUMAN, **ARGS, picture=page[2], place="descent")
    with pytest.raises(ActionError, match="already attached"):
        actions.dispatch("review.attach_picture", HUMAN, **ARGS, picture=page[3], place="pitch", pitch=2)
    dec = review.load_decisions(RID, "crag", "alpha")
    a = dec["pictures"][f"{page[3]}|p2:pictures"]
    assert (a["actor"], a["place"], a["pitch"], a["target"], a["note"]) == (HUMAN, "pitch", 2, "p2:pictures", "the topo of pitch 2")
    assert a["at"] and [h["op"] for h in dec["history"]] == ["attach_picture", "attach_picture"]
    rows = {r["picture"]: r for r in actions.dispatch("web.route_pictures", AGENT, **ARGS)["pictures"]}
    assert [x["target"] for x in rows[page[3]]["attached"]] == ["p2:pictures"]
    # publish takes it like a linked picture, sorted by rights, marked as a person's attachment
    attached, private = publish.sort_pictures(publish.draft_pictures(review.load_draft(RID, "crag", "alpha"))
                                              + picturereview.attached_refs(dec))
    by = {(p["picture"], p["target"]): p.get("attached_by") for p in attached + private}
    assert by == {(page[1], "pictures"): None, (page[3], "p2:pictures"): HUMAN, (page[2], "descent.pictures"): HUMAN}
    # taken off again by a person
    actions.dispatch("review.attach_picture", HUMAN, **ARGS, op="detach", picture=page[2], place="descent")
    assert list(review.load_decisions(RID, "crag", "alpha")["pictures"]) == [f"{page[3]}|p2:pictures"]


def test_one_list_of_every_route_with_pictures_to_place(page):
    got = actions.dispatch("web.pictures_to_place", AGENT, research_id=RID)
    row = next(r for r in got["routes"] if (r["crag"], r["route"]) == ("crag", "alpha"))
    assert (row["waiting"], row["folded"], row["attached"]) == (3, 2, 0)      # junk and people do not wait
    assert got["totals"]["waiting"] == sum(r["waiting"] for r in got["routes"])
    actions.dispatch("review.attach_picture", HUMAN, **ARGS, picture=page[3], place="route")
    again = actions.dispatch("web.pictures_to_place", AGENT, research_id=RID)
    row = next(r for r in again["routes"] if (r["crag"], r["route"]) == ("crag", "alpha"))
    assert (row["waiting"], row["attached"]) == (2, 1)                        # an attached picture no longer waits


def test_each_picture_once_under_its_page_with_the_routes_of_that_page(page):
    got = actions.dispatch("web.page_pictures", AGENT, research_id=RID)
    pics = [p for pg in got["pages"] for p in pg["pictures"]]
    assert len(pics) == len({p["picture"] for p in pics}) == got["totals"]["pictures"]      # each once
    per_route = sum(len(actions.dispatch("web.route_pictures", AGENT, research_id=RID, crag=r["crag"], route=r["route"])["pictures"])
                    for r in actions.dispatch("web.pictures_to_place", AGENT, research_id=RID)["routes"])
    assert per_route >= len(pics)                                   # the per-route lists repeat them
    three = next(p for p in pics if p["picture"] == page[3])
    assert {"crag": "crag", "route": "alpha", "name": "Alpha"} in three["routes"] and three["attached"] == []
    before = got["totals"]["waiting"]
    actions.dispatch("review.attach_picture", HUMAN, **ARGS, picture=page[3], place="route")
    again = actions.dispatch("web.page_pictures", AGENT, research_id=RID)
    three = next(p for pg in again["pages"] for p in pg["pictures"] if p["picture"] == page[3])
    assert [(a["route"], a["place"]) for a in three["attached"]] == [("alpha", "route")]
    assert again["totals"]["waiting"] == before - 1                 # attached to one route: it no longer waits anywhere

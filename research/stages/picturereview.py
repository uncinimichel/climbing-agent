"""Pictures on a route's own pages that no reading agent linked to the route (decision of
2026-12-12, "Label all and add credit everything").

Actions: web.route_pictures (read only), review.attach_picture (person only).

The pages a draft's sources came from often hold more pictures than the readers linked.
They are offered in review, each with the picture agent's label, its caption and its
site. Nothing is attached by the app: a person attaches one to a place (the route, a
pitch, the approach, the parking or the descent) or leaves it. A page that holds several
routes offers its pictures to each of them; that never makes them linked to any.

An attachment is a review decision, kept beside the draft in <route>.decisions.json under
"pictures": {"<picture>|<target>": {picture, capture, caption, place, pitch, target,
actor, at, note}}. Normalise never rewrites that file, so it survives a re-run. Publish
adds the attached pictures after the sources' links, sorted by rights like every other
picture, each with `attached_by`.
"""
from __future__ import annotations

import posixpath

from research.core import ids, lineage, store
from research.core.actions import ActionError, action, require_human
from research.stages import review

PLACES = ("route", "pitch", "approach", "parking", "descent")
FOLDED = ("junk", "people")      # shown folded away, still one click from view


def target_of(place: str, pitch: int | None = None) -> str:
    """The place in publish's terms (see normalise.picture_links)."""
    if place == "route":
        return "pictures"
    if place == "pitch":
        if not isinstance(pitch, int) or pitch < 1:
            raise ActionError("a picture attached to a pitch needs the pitch number")
        return f"p{pitch}:pictures"
    if place in ("approach", "parking", "descent"):
        return f"{place}.pictures"
    raise ActionError(f"unknown place {place!r}")


def attached_refs(dec: dict) -> list[dict]:
    """The pictures a person attached, as publish's picture refs."""
    return [{"picture": a["picture"], "capture": a["capture"], "caption": a.get("caption"),
             "target": a["target"], "attached_by": a["actor"]}
            for a in (dec.get("pictures") or {}).values() if isinstance(a, dict) and a.get("picture")]


def _records(research_id: str, draft: dict) -> list[str]:
    """The native records behind a draft: its match group's, its candidates' and its links'."""
    keys = []
    mg = draft.get("match_group")
    if isinstance(mg, str) and store.exists(mg):
        keys += store.read_json(mg).get("records") or []
    for _f, _p, df in review.all_targets(draft):
        keys += [c["record"] for c in df["candidates"]]
    keys += [p["record"] for p in draft.get("pictures") or [] if isinstance(p, dict) and p.get("record")]
    return list(dict.fromkeys(k for k in keys if isinstance(k, str)))


def _page_routes(rec_key: str) -> list[tuple[str, dict]]:
    """Every native record the same extraction run made from the same page."""
    folder = posixpath.dirname(rec_key)
    if "/extract/" not in folder or len(folder.split("/extract/", 1)[1].split("/")) != 3:
        return []     # not extract/<source>/<capture>/<run>/: a database's flat record stands alone
    out = []
    for k in store.list_keys(folder):
        if posixpath.dirname(k) == folder and k.endswith(".json") and not posixpath.basename(k).startswith("_") \
                and not k.endswith(".lineage.json"):
            doc = store.read_json(k)
            if isinstance(doc, dict) and "name" in doc:
                out.append((k, doc))
    return out


def _name(rec: dict) -> str | None:
    n = rec.get("name")
    return n.get("value") if isinstance(n, dict) else n if isinstance(n, str) else None


def offered(research_id: str, crag: str, route: str) -> dict:
    """The pictures on the route's pages that no reader linked to this route, and those a
    person attached. Rows like web.pictures, plus page, site, the routes the page holds
    and which other route a reader linked the picture to."""
    from research.stages import normalise, webread
    draft = review.load_draft(research_id, crag, route)
    dec = review.load_decisions(research_id, crag, route)
    mine = _records(research_id, draft)
    linked = {p["picture"] for p in draft.get("pictures") or [] if isinstance(p, dict)}
    pages: dict[str, dict] = {}       # page raw key -> {"records": [...], "others": {picture: [route names]}}
    for k in mine:
        if not store.exists(k):
            continue
        rec = store.read_json(k)
        page = rec.get("capture") if isinstance(rec, dict) else None
        if not isinstance(page, str) or not page.startswith(f"{ids.research_prefix(research_id)}/capture/"):
            continue
        info = pages.setdefault(page, {"routes": set(), "others": {}})
        for ok, other in _page_routes(k):
            info["routes"].add(ok)
            if ok in mine:
                continue
            for link in normalise.picture_links(ok, other):
                names = info["others"].setdefault(link["picture"], [])
                if _name(other) and _name(other) not in names:
                    names.append(_name(other))
    by_pic: dict[str, list] = {}
    for a in (dec.get("pictures") or {}).values():
        by_pic.setdefault(a["picture"], []).append(a)
    rows, seen = [], set()
    for page, info in pages.items():
        try:
            got = webread.pictures(None, research_id, page)
        except (LookupError, ValueError):
            continue
        site = webread._site(got.get("page_url"), page.split("/capture/", 1)[1].split("/", 1)[0])
        for p in got["pictures"]:
            raw = p.get("raw_key")
            if not raw or raw == page or raw in linked or raw in seen or p.get("status") != "ok":
                continue
            seen.add(raw)
            kind = (p.get("label") or {}).get("kind")
            rows.append({**p, "picture": raw, "capture": page, "site": site, "page_url": got.get("page_url"),
                         "page_routes": max(1, len(info["routes"])),
                         "linked_elsewhere": info["others"].get(raw, []),
                         "attached": by_pic.get(raw, []), "folded": kind in FOLDED})
    return {"research_id": research_id, "crag": crag, "route": route, "version": dec["version"],
            "pages": len(pages), "pictures": rows,
            "counts": {"offered": len(rows), "folded": sum(1 for r in rows if r["folded"]),
                       "attached": sum(1 for r in rows if r["attached"])}}


@action("web.route_pictures", stage="web",
        summary="The pictures on a draft's own source pages that no reading agent linked to this route, with the picture "
                "agent's label, caption, site and any attachment a person made (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route"],
                "properties": review._ROUTE})
def route_pictures(actor, research_id, crag, route):
    return offered(research_id, crag, route)


@action("review.attach_picture", stage="review",
        summary="A person attaches a picture from the route's own pages to the route, a pitch, the approach, the parking "
                "or the descent (op=detach takes it off again); stored beside the draft with their name and time",
        params={"type": "object", "additionalProperties": False,
                "required": ["research_id", "crag", "route", "picture", "place"],
                "properties": {**review._ROUTE,
                               "op": {"enum": ["attach", "detach"]},
                               "picture": {"type": "string", "minLength": 1},
                               "place": {"enum": list(PLACES)},
                               "pitch": {"type": "integer", "minimum": 1},
                               "note": {"type": "string"},
                               "seen_version": {"type": "integer", "minimum": 0}}})
def attach_picture(actor, research_id, crag, route, picture, place, op="attach", pitch=None, note=None,
                   seen_version=None):
    require_human(actor, "attaching a picture to a route")
    target = target_of(place, pitch)
    dec = review.load_decisions(research_id, crag, route)
    pics = dec.setdefault("pictures", {})
    pid = f"{picture}|{target}"
    if op == "detach":
        if pid not in pics:
            raise ActionError("that picture is not attached there")
        del pics[pid]
        return {**review._save(actor, research_id, crag, route, dec, "detach_picture", target, seen_version), "id": pid}
    row = next((r for r in offered(research_id, crag, route)["pictures"] if r["picture"] == picture), None)
    if row is None:
        raise ActionError("only a picture on this route's own pages that no reader linked to it can be attached")
    if pid in pics:
        raise ActionError("that picture is already attached there")
    pics[pid] = {"picture": picture, "capture": row["capture"], "caption": row.get("caption"), "place": place,
                 "pitch": pitch if place == "pitch" else None, "target": target, "actor": actor,
                 "at": lineage.now(), "note": note}
    return {**review._save(actor, research_id, crag, route, dec, "attach_picture", target, seen_version), "id": pid}

"""Read-only views for the web prototype (research/web/). Nothing here writes.

Actions:
    web.drafts     every draft of a research with its review state (one row each)
    web.records    compact summaries of native records (given keys, or every current one)
    web.capture    one capture's manifest and its text, for showing as ESCAPED text only
    web.published  the curated record of a draft's route, if one was published
    web.pictures   the pictures captured with a page: caption, alt, rights, private flag, agent label
    web.picture    one picture's bytes (raster types only, inside the data root, base64)
    web.gates      eval gate status of every agent, and which stage runs behind which agent
    web.rules           every rule and setting with its current value (the Rules screen)
    web.system          how the whole system works (the System screen, research/system_map.py)
    web.stage_plan what starting a stage would do and cost, with its gate (nothing runs)
    web.geocode    the brief's geocoder on a place name, without minting a research
    web.overview   drafts and published routes, for the stage strip
    web.audit      open citation-audit findings, each placed on the draft field it concerns
    web.stage_runs the latest finished starts of the startable stages (from the action log)
    web.published_map  every drafted or published route with its crag position and its multi-pitch.com view

They only read through the shared store and the other stages' readers; they never
change a draft, a decision, a lead or a capture.
"""
from __future__ import annotations

import base64
import json
import posixpath
import re

from research import grades
from research.core import ids, lineage, store
from research.core.actions import action
from research.stages import topics

TEXT_CAP = 400_000  # characters of capture text returned at most
_RID = {"research_id": {"type": "string"}}
SLUG = "^[a-z0-9][a-z0-9-]*$"


def _v(f):
    """The value of a native field, or None."""
    return f.get("value") if isinstance(f, dict) else None


def _draft_parts(key: str) -> tuple[str, str]:
    crag, route = key.split("/draft/", 1)[1][:-5].split("/")
    return crag, route


# -- web.drafts --------------------------------------------------------------------

def _label_view(lab: dict | None) -> dict:
    """A draft's code-made labels, flat, for the list and its filters. `kinds` is empty when
    no source names a kind: shown as "not stated", never assumed."""
    lab = lab or {}
    uniq = lambda f: sorted({x["code"] for x in lab.get(f) or []})          # noqa: E731
    return {"kinds": uniq("kinds"), "forms": uniq("forms"), "rocks": uniq("rocks"), "protection": uniq("protection_style"),
            "derived_kinds": sorted({x["code"] for x in lab.get("kinds") or [] if x.get("how") == "derived"}),
            "aspects": uniq("aspects"), "hazards": uniq("hazards"), "terrain": uniq("terrain"),
            "warnings": [w for x in lab.get("warnings") or [] for w in x.get("words") or []],
            "length_m": lab.get("length_m"), "pitches": lab.get("pitches")}


@action("web.drafts", stage="web", summary="Every draft of a research with its review state (read only, for the web app)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": _RID})
def drafts(actor, research_id):
    from research.stages import normalise, review, publish
    if not store.exists(f"{ids.research_prefix(research_id)}/brief.json"):
        raise LookupError(f"no research {research_id!r}")
    rows = []
    seen_lineage: dict = {}   # drafts share their records' and pages' lineage: read each once
    from research.stages import outofdate
    ood = outofdate.Context(research_id)   # marks only (Michel 2026-12-12, "Mark both")
    for k in normalise.draft_keys(research_id):
        d = store.read_json(k)
        crag, route = _draft_parts(k)
        dec = review.load_decisions(research_id, crag, route)
        targets = list(review.all_targets(d))
        disputed = [review.target_key(f, n) for f, n, df in targets if df["disputed"]]
        open_ = [t for t in disputed if t not in dec.get("fields", {})]
        sources = sorted({c["record"] for _, _, df in targets for c in df["candidates"]})
        descent_fields = [f for f, df in d["fields"].items() if review.is_descent(f) and df["candidates"]]
        if dec.get("descent_not_stated"):
            descent = "marked_not_stated"
        elif descent_fields:
            descent = "decided" if all(f in dec.get("fields", {}) for f in descent_fields) else "stated_open"
        else:
            descent = "not_decided"
        rk = publish.record_key(research_id, crag, route)
        pub = store.read_json(rk) if store.exists(rk) else None
        rows.append({"key": k, "crag": crag, "route": route,
                     "name": d.get("route"), "crag_name": d.get("crag"),
                     "sources": len(sources), "fields": len(d["fields"]), "pitches": len(d["pitches"]),
                     "disputed": len(disputed), "open_disputes": len(open_), "decided": len(dec.get("fields", {})),
                     "descent": descent, "ungated": bool(lineage.ungated(k, seen_lineage)),
                     "decisions_version": dec.get("version", 0), "run": (d.get("lineage") or {}).get("run"),
                     "labels": _label_view(d.get("labels")),
                     "published": {"key": rk, "version": pub.get("version")} if pub else None})
        rows[-1].update(_marks_row(research_id, k, dec, rk if pub else None, ood))
    return {"research_id": research_id, "drafts": rows}


def _marks_row(research_id: str, draft_key: str, dec: dict, record_key: str | None, ctx) -> dict:
    """A draft's out-of-date marks for the list: its decisions, and its published record."""
    from research.stages import outofdate
    m = ctx.marks(draft_key, dec)
    rec = outofdate.record_state(record_key, ctx) if record_key else None
    return {"out_of_date": {"state": m["state"], "needs_a_look": m["needs_a_look"],
                            "counts": {s: n for s, n in m["counts"].items() if s != "current"},
                            "upstream": [n["text"] for n in m["upstream"]]},
            "published_state": rec["state"] if rec else None}


# -- web.records -------------------------------------------------------------------

def summary(key: str, rec: dict) -> dict:
    grade = rec.get("grade") or {}
    gv = _v(grade)
    length = _v(rec.get("length"))
    cap = rec.get("capture")
    return {"key": key, "source": rec.get("source"), "source_url": rec.get("source_url"),
            "language": rec.get("language"),
            "name": _v(rec.get("name")), "crag": _v(rec.get("crag")), "sector": _v(rec.get("sector")),
            "grade": (grade.get("as_written") if isinstance(grade, dict) else None)
                     or (gv.get("value") if isinstance(gv, dict) else gv),
            "grade_system": gv.get("system") if isinstance(gv, dict) else None,
            # symbols in the written grade that are not on the named scale (shown, never decided)
            "grade_other_scales": grades.outside_system(
                (grade.get("as_written") if isinstance(grade, dict) else None) or (gv.get("value") if isinstance(gv, dict) else gv),
                gv.get("system")) if isinstance(gv, dict) and gv.get("system") else [],
            "length_m": length.get("value") if isinstance(length, dict) else length,
            "length_written": (rec.get("length") or {}).get("as_written") if isinstance(rec.get("length"), dict) else None,
            "pitch_count": _v(rec.get("pitch_count")),
            "pitches_listed": len(rec.get("pitches") or []),
            "link_up": rec.get("link_up"),
            "name_quote": next((e.get("quote") for e in (rec.get("name") or {}).get("evidence", []) if e.get("quote")), None)
                          if isinstance(rec.get("name"), dict) else None,
            "capture": cap, "capture_id": posixpath.basename(cap).split(".", 1)[0] if cap else None,
            "other_stated": [{"key": o.get("key"), "label": o.get("label"), "value": o.get("value"),
                              "as_written": o.get("as_written"), "evidence": o.get("evidence") or []}
                             for o in (rec.get("other_stated") or []) if isinstance(o, dict)],
            "run": (rec.get("lineage") or {}).get("run"), "gate": (rec.get("lineage") or {}).get("gate")}


@action("web.records", stage="web", summary="Compact summaries of native records: the given keys, or every current record (read only); keys outside this research's extract/ are listed as missing, never read",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**_RID, "keys": {"type": "array", "items": {"type": "string"}, "maxItems": 500}}})
def records(actor, research_id, keys=None):
    from research.stages import extract
    prefix = f"{ids.research_prefix(research_id)}/extract/"
    if keys is None:
        keys = extract.current_record_keys(research_id)
    out, missing = [], []
    for k in keys:
        if not k.startswith(prefix) or ".." in k.split("/") or not store.exists(k):
            missing.append(k)
            continue
        doc = store.read_json(k)
        if isinstance(doc, dict) and "name" in doc:
            out.append(summary(k, doc))
    return {"research_id": research_id, "records": out, "missing": missing}


# -- web.capture -------------------------------------------------------------------

TEXTUAL = ("text/", "application/json", "application/xml", "application/geo+json")


def _manifest_for(key: str) -> tuple[str | None, dict]:
    """The capture manifest beside a raw, text or manifest key."""
    base = posixpath.basename(key)
    cid = base.split(".", 1)[0]
    mk = f"{posixpath.dirname(key)}/{cid}.capture.json"
    return (mk, store.read_json(mk)) if store.exists(mk) else (None, {})


@action("web.capture", stage="web",
        summary="One capture's manifest and text (cleaned text, or the raw bytes when they are text); the web app shows it escaped, never as live HTML",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "key"],
                "properties": {**_RID, "key": {"type": "string", "minLength": 1}}})
def capture(actor, research_id, key):
    prefix = f"{ids.research_prefix(research_id)}/capture/"
    if not key.startswith(prefix) or ".." in key.split("/"):
        raise ValueError(f"not a capture of this research: {key!r}")
    mk, m = _manifest_for(key)
    if not mk and not store.exists(key):
        raise LookupError(f"no capture {key!r}")
    text, text_from = None, None
    text_key = m.get("text_key")
    if text_key and store.exists(text_key):
        text, text_from = store.read_bytes(text_key).decode("utf-8", "replace"), "cleaned text"
    else:
        raw_key = m.get("raw_key") or key
        ctype = (m.get("content_type") or "").lower()
        if store.exists(raw_key) and (ctype.startswith(TEXTUAL) or raw_key.endswith((".json", ".txt"))) \
                and not raw_key.endswith(".html"):
            raw = store.read_bytes(raw_key).decode("utf-8", "replace")
            text_from = "raw (text)"
            if raw_key.endswith(".json") or "json" in ctype:
                try:
                    raw = json.dumps(json.loads(raw), indent=1, ensure_ascii=False)
                    text_from = "raw JSON, re-indented"
                except ValueError:
                    pass
            text = raw
    truncated = bool(text and len(text) > TEXT_CAP)
    is_picture = (m.get("content_type") or "").startswith("image/") or \
        key.rsplit(".", 1)[-1].lower() in ("jpg", "jpeg", "png", "webp", "gif")
    keep = ("capture_id", "source", "url", "lead_id", "rights", "status", "reason", "fetched_at",
            "content_type", "bytes", "raw_key", "text_key", "text_status", "alt", "caption", "nearby", "parent",
            "text_mode", "needs_browser", "needs_browser_reason")
    return {"research_id": research_id, "key": key, "manifest_key": mk,
            "manifest": {k: m.get(k) for k in keep if k in m},
            "picture": is_picture, "text": text[:TEXT_CAP] if text else None,
            "text_from": text_from, "truncated": truncated}


# -- web.published -----------------------------------------------------------------

@action("web.published", stage="web", summary="The curated record published from a draft's route, if any: version, fields and versions (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "crag", "route"],
                "properties": {**_RID, "crag": {"type": "string", "pattern": SLUG},
                               "route": {"type": "string", "pattern": SLUG}}})
def published(actor, research_id, crag, route):
    from research.stages import publish
    key = publish.record_key(research_id, crag, route)
    if not store.exists(key):
        return {"research_id": research_id, "key": key, "published": False}
    rec = store.read_json(key)
    vdir = f"{posixpath.dirname(key)}/versions/"
    versions = [k for k in store.list_keys(vdir) if posixpath.basename(k).startswith(f"{route}-")
                and k.endswith(".json") and not k.endswith(lineage.SIDECAR)]
    fields = [{"field": f, "pitch": None, "values": [v.get("value") for v in cf.get("values", [])]}
              for f, cf in rec.get("fields", {}).items()]
    for p in rec.get("pitches", []):
        fields += [{"field": f, "pitch": p["number"], "values": [v.get("value") for v in cf.get("values", [])]}
                   for f, cf in p.get("fields", {}).items()]
    return {"research_id": research_id, "key": key, "published": True, "version": rec.get("version"),
            "published_by": rec.get("published_by"), "published_at": rec.get("published_at"),
            "fields": fields, "map_features": len(rec.get("map_features", [])), "versions": versions,
            "currency": _currency(research_id, key)}


def _currency(research_id: str, key: str) -> dict:
    from research.stages import outofdate
    return outofdate.record_state(key, outofdate.Context(research_id))


# == second pass: pictures, gates, stage plans, geocode preview, overview ==========

# Raster types only: an SVG can carry script, so it is listed but never served.
IMAGE_TYPES = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",),
               "image/gif": (b"GIF87a", b"GIF89a"), "image/webp": (b"RIFF",)}
IMAGE_EXT = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}
PICTURE_CAP = 12_000_000  # bytes served whole at most
SCALE_CAP = 60_000_000    # bigger stored files than PICTURE_CAP up to this are sent as a smaller copy
SCALE_SIDE = 3000         # pixels on the longer side of that copy
PUBLISHABLE_RIGHTS = ("own", "open_licence", "permission_held")
AGENTS = ("survey", *topics.TOPICS, "picture", "matching", "translation")
# which agent(s) each startable stage runs behind; extract adds "picture" only with label_pictures
STAGE_AGENTS = {"survey.run": ["survey"], "roster.build": [], "capture.run": [],
                "extract.run": list(topics.TOPICS), "extract.label_pictures": ["picture"], "match.run": ["matching"], "normalise.run": ["translation"]}


# Every number a run accepts, offered where the stage is started (Michel 2026-12-14). The
# dialog draws one input per row and sends what the person typed. default None: nothing is
# sent unless a number is typed, and the stage uses its own setting. Kept honest by
# research/tests/test_stage_limits.py: a row must be a real parameter inside the action's own
# bounds, and a new integer parameter must be listed here. Roster's limits come with its
# database list (roster.databases).
def _lim(param, label, default, lo, hi, help_):
    return {"param": param, "label": label, "default": default, "min": lo, "max": hi, "help": help_}


STAGE_LIMITS = {
    "survey.run": [
        _lim("num", "Results per search", 8, 1, 20, "How many results each web search brings back for the survey agent to judge."),
        _lim("max_extra_searches", "Extra searches by the agent", 3, 0, 20, "How many more searches the survey agent may run by itself, per language, to look for what is missing.")],
    "capture.run": [
        _lim("site_pages", "Pages per site", 500, 1, 5000, "Most pages fetched from one site. Set it to 1 to fetch only the lead pages themselves."),
        _lim("site_depth", "Link steps", 2, 0, 6, "How many links away from a lead page the app follows on the same site."),
        _lim("max_fetches", "Fetches this run", 500, 0, 2000, "Most requests in this run, over all sites. The next run carries on where this one stopped."),
        _lim("max_site_searches", "Site searches", 500, 0, 5000, "Used only when the name searches are on and a site's own page list gives nothing."),
        _lim("max_agent_searches", "Agent searches", 20, 0, 500, "Most name searches run with the agent's web search in this run. Each is one model call on your subscription.")],
    "extract.run": [
        _lim("limit", "Pages to read", None, 1, 5000, "Read only this many pages in this run. Empty: every page that is waiting.")],
    "extract.label_pictures": [
        _lim("limit", "Pictures to label", None, 1, 5000, "Label only this many pictures in this run. Empty: every captured picture that has no label yet.")],
    "match.run": [
        _lim("max_calls", "Agent calls", 40, 0, 500, "Most calls of the matching agent in this run. Groups it does not reach wait for you to map by hand."),
        _lim("max_group", "Records per call", None, 2, 12, "Largest group of records sent to the agent in one call. Empty: the app's own setting (6).")],
    "normalise.run": [
        _lim("max_translation_calls", "Translation calls", None, 0, 5000, "Most calls of the translation agent in this run. Past it, text stays untranslated with a note. Empty: no cap.")],
}


def _in_capture(research_id: str, key: str) -> None:
    prefix = f"{ids.research_prefix(research_id)}/capture/"
    if not isinstance(key, str) or not key.startswith(prefix) or ".." in key.split("/") or "\\" in key:
        raise ValueError(f"not a capture of this research: {key!r}")


def private_rights(rights) -> bool:
    """A picture whose rights are copyrighted, unknown or unlabelled is private evidence only."""
    return rights not in PUBLISHABLE_RIGHTS


def _image_type(m: dict, raw_key: str | None) -> str | None:
    ct = (m.get("content_type") or "").split(";")[0].strip().lower()
    if ct in IMAGE_TYPES:
        return ct
    if not ct and raw_key:
        return IMAGE_EXT.get(raw_key.rsplit(".", 1)[-1].lower())
    return None


def _labels_for(research_id: str, source: str, page_cid: str) -> dict:
    """Picture-agent labels from the latest extraction run of a page: {picture raw key: label}."""
    base = f"{ids.research_prefix(research_id)}/extract/{ids.slug(source)}/{page_cid}/"
    best = None
    for k in store.list_keys(base):
        if k.endswith("/_summary.json"):
            run = k[len(base):].split("/", 1)[0]
            try:
                n = int(run.rsplit("-", 1)[1])
            except (IndexError, ValueError):
                continue
            if best is None or n > best[0]:
                best = (n, k)
    if not best:
        return {}
    labels = store.read_json(best[1]).get("picture_labels") or {}
    return labels if isinstance(labels, dict) else {}


def picture_row(m: dict, mk: str, labels: dict) -> dict:
    raw = m.get("raw_key")
    itype = _image_type(m, raw)
    rights = m.get("rights")
    label = labels.get(raw) if raw else None
    return {"capture_id": m.get("capture_id"), "key": mk, "raw_key": raw, "url": m.get("url"),
            "status": m.get("status"), "reason": m.get("reason"),
            "content_type": m.get("content_type"), "bytes": m.get("bytes"),
            "servable": bool(itype) and m.get("status") == "ok",
            "alt": m.get("alt"), "caption": m.get("caption"), "nearby": m.get("nearby"),
            "rights": rights, "private": private_rights(rights),
            "label": label if isinstance(label, dict) else None}


def _site(url: str | None, slug: str | None) -> str | None:
    """A site's name for display, from its page address (no link) or its folder slug."""
    m = re.match(r"https?://([^/:?#]+)", url or "")
    return m.group(1).removeprefix("www.") if m else slug


def kept_labels(research_id: str) -> dict:
    """{picture raw key: label} from the picture labels file (extract.label_pictures)."""
    from research.stages import extract
    return {k: v["label"] for k, v in extract.picture_labels(research_id).items()
            if isinstance(v, dict) and isinstance(v.get("label"), dict)}


def linked_pictures(research_id: str, refs: list, kept: dict | None = None) -> list[dict]:
    """Rows like web.pictures for pictures a draft or record links (refs carry picture,
    capture, caption and place). Adds the site name of the page and the picture agent's
    label when one exists (the labels file first, then the page's extraction summary).
    A missing manifest gives a row that is not servable. kept: kept_labels, when the
    caller has read it already."""
    out, labels, pages = [], {}, {}
    if kept is None:
        kept = kept_labels(research_id) if refs else {}
    for r in refs or []:
        mk, m = _manifest_for(r["picture"])
        page = r.get("capture") or ""
        if page not in pages:
            pages[page] = _manifest_for(page)[1] if page else {}
        pm = pages[page]
        src, cid = m.get("source") or pm.get("source") or "", m.get("parent") or pm.get("capture_id")
        if (src, cid) not in labels:
            labels[(src, cid)] = {**(_labels_for(research_id, src, cid) if cid else {}), **kept}
        row = picture_row(m, mk, labels[(src, cid)]) if mk else {
            "key": None, "raw_key": r["picture"], "servable": False, "status": "missing",
            "reason": "no capture manifest", "rights": None, "private": True, "label": None}
        out.append({**row, "picture": r["picture"], "capture": page,
                    "caption": r.get("caption") or row.get("caption"),
                    "site": _site(pm.get("url"), pm.get("source") or m.get("source")), "page_url": pm.get("url"),
                    **{k: r.get(k) for k in ("record", "place", "pitch", "step", "target") if k in r}})
    return out


@action("web.pictures", stage="web",
        summary="The pictures captured with one page (or the page itself when it is a picture): caption, alt, rights, private flag and the picture agent's label (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "key"],
                "properties": {**_RID, "key": {"type": "string", "minLength": 1}}})
def pictures(actor, research_id, key):
    _in_capture(research_id, key)
    mk, m = _manifest_for(key)
    if not mk:
        raise LookupError(f"no capture manifest beside {key!r}")
    folder = posixpath.dirname(mk)
    cid = m.get("capture_id")
    labels = {**(_labels_for(research_id, m.get("source") or "", cid) if cid else {}), **kept_labels(research_id)}
    out = []
    if (m.get("content_type") or "").startswith("image/"):
        out.append(picture_row(m, mk, labels))
    for k in store.list_keys(folder):
        if not k.endswith(".capture.json") or k == mk or posixpath.dirname(k) != folder:
            continue
        c = store.read_json(k)
        if isinstance(c, dict) and c.get("parent") == cid and (c.get("content_type") or "").startswith("image/"):
            out.append(picture_row(c, k, labels))
    return {"research_id": research_id, "page": mk, "page_url": m.get("url"), "page_rights": m.get("rights"),
            "pictures": out}


@action("web.picture", stage="web",
        summary="One captured picture's bytes (base64) for showing in the app: raster images inside the data root only, never SVG or any other type; a file over 12 MB comes as a smaller JPEG copy marked scaled (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "key"],
                "properties": {**_RID, "key": {"type": "string", "minLength": 1}}})
def picture(actor, research_id, key):
    _in_capture(research_id, key)
    mk, m = _manifest_for(key)
    if not mk:
        raise LookupError(f"no capture manifest beside {key!r}")
    raw = m.get("raw_key")
    if not isinstance(raw, str) or not raw.startswith("research/") or ".." in raw.split("/") or "\\" in raw:
        raise ValueError("the picture's stored file is not inside the research data")
    itype = _image_type(m, raw)
    if not itype or raw.rsplit(".", 1)[-1].lower() not in IMAGE_EXT:
        raise ValueError(f"not a servable picture (type {m.get('content_type')!r}); only JPEG, PNG, GIF and WebP are shown")
    backend = store.get_backend()
    if isinstance(backend, store.DiskBackend):
        root = store.root().resolve()
        path = (store.root() / raw).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("the picture's file is outside the research data root")
        if path.stat().st_size > SCALE_CAP:
            raise ValueError("picture too large to show")
    data = store.read_bytes(raw)
    if len(data) > SCALE_CAP:
        raise ValueError("picture too large to show")
    if not data.startswith(IMAGE_TYPES[itype]) or (itype == "image/webp" and data[8:12] != b"WEBP"):
        raise ValueError("the stored bytes are not the picture type the manifest says")
    out = {"research_id": research_id, "key": mk, "content_type": itype, "bytes": len(data),
           "rights": m.get("rights"), "private": private_rights(m.get("rights"))}
    if len(data) > PICTURE_CAP:     # too big to send whole: a smaller copy for the screen, the stored file unchanged
        data, out["content_type"], out["scaled"] = _scaled(data, itype)
    return {**out, "data": base64.b64encode(data).decode("ascii")}


def _scaled(data: bytes, itype: str) -> tuple[bytes, str, dict]:
    """A JPEG copy at most SCALE_SIDE pixels on its longer side, made in memory for showing."""
    try:
        from io import BytesIO
        from PIL import Image
    except ImportError:
        raise ValueError("picture too large to show") from None
    with Image.open(BytesIO(data)) as im:
        if Image.MIME.get(im.format) != itype:
            raise ValueError("the stored bytes are not the picture type the manifest says")
        size = im.size
        im.thumbnail((SCALE_SIDE, SCALE_SIDE))
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        buf = BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=88)
    return buf.getvalue(), "image/jpeg", {"from_bytes": len(data), "from_size": list(size), "size": list(im.size)}


# -- gates and stage plans ----------------------------------------------------------

def _gate(agent: str) -> dict:
    from research.core import gate
    try:
        return gate.status(agent)
    except Exception as e:  # an agent folder that cannot be read counts as closed
        return {"agent": agent, "open": False, "reason": f"{type(e).__name__}: {e}", "report": None}


@action("web.gates", stage="web", summary="Eval gate status of every agent and which startable stage runs behind which agent (read only)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def gates(actor):
    return {"agents": {a: _gate(a) for a in AGENTS}, "stages": STAGE_AGENTS}


@action("web.rules", stage="web",
        summary="Every rule and setting of the app in one place: the rules that never bend, each setting with its "
                "current value and how it is changed, each agent's pass marks and gate, who may call which action, "
                "site permissions and search templates (read only)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def rules(actor):
    from research import rulebook
    return rulebook.build()


@action("web.system", stage="web",
        summary="How the whole system works: the setup on the Mac and the one on AWS, the stages, the agents with their "
                "models and gates, the data folders and the API (read only)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def system(actor):
    from research import system_map
    return system_map.build()


def _stage_plan(research_id: str, stage: str) -> dict:
    from research.stages import capture as cap, extract, match, normalise, survey
    p = ids.research_prefix(research_id)
    brief = store.read_json(f"{p}/brief.json")
    if stage == "survey.run":
        langs = brief.get("languages") or []
        n = sum(len(survey.LENSES.get(lang, survey.LENSES["en"])) for lang in langs)
        return {"does": "Searches the web for the place in each language, then the survey agent judges the results and merges them into the leads. Nothing is fetched or captured.",
                "cost": [f"about {n} web searches ({len(langs)} languages: {', '.join(langs)}) with the agent's own web search (the default backend: model calls, no paid search quota)",
                         f"{len(langs)} survey-agent calls, each may search up to 3 more times"],
                "todo": len(langs)}
    if stage == "roster.build":
        from research.stages import roster
        return {"does": "Reads the climbing databases for every crag and route inside the circle you set for this place, and writes the route list. Code only: no model is used.",
                "cost": [f"web fetches from {', '.join(roster.DEFAULT_SOURCES)} over a {brief.get('radius_km')} km box",
                         "can take several minutes"], "todo": 1,
                "sources": list(roster.DEFAULT_SOURCES), "radius_km": brief.get("radius_km")}
    if stage == "capture.run":
        pl = cap.plan({"kind": "human", "name": "web"}, research_id)
        return {"does": "Fetches the approved leads and, from each one, the other pages of its site about this research's crags and routes (the site crawl). When you tick it, also runs the confirmed searches with the backend you choose. Pages and pictures are stored privately, verbatim.",
                "cost": [f"{pl['fetch_jobs']} approved leads to fetch, each followed by its site crawl up to the limits below",
                         "one request per second per site; a run stops at its fetch limit and the next run carries on where it stopped",
                         f"{pl['searches']} searches waiting ({pl['crag_searches']} crag, {pl['route_searches']} route)"],
                "todo": pl["fetch_jobs"] + pl["searches"], "plan": pl}
    if stage == "extract.run":
        entries = extract.manifest(research_id)
        waiting = extract.waiting(research_id, entries)
        return {"does": "One reader takes every captured page that has not been extracted yet and answers seven separate jobs, one per kind of fact; code joins the answers into native records, every value with its quote.",
                "cost": [f"{len(waiting)} pages waiting", f"about {2 * len(waiting)} agent calls (the reader and the leftovers check on each page)"],
                "todo": len(waiting)}
    if stage == "extract.label_pictures":
        pics, current, unreadable, todo = extract.pictures_to_label(research_id, extract.manifest(research_id))
        return {"does": "The picture agent looks at every captured picture that has no label yet and says what kind it is, how legible it is, and what text and credit are printed on it. Each label is saved as it is made, so a stopped run carries on.",
                "cost": [f"{len(todo)} pictures to label, one agent call each", f"{len(current)} of {len(pics)} pictures are labelled already"]
                        + ([f"{len(unreadable)} pictures are in a format the agent cannot open"] if unreadable else []),
                "todo": len(todo)}
    if stage == "match.run":
        recs = extract.current_records(research_id)
        return {"does": "Pairs records from different sources and asks the matching agent whether they are one route. Above the threshold a group is proposed for you to confirm; below, you map by hand.",
                "cost": [f"{len(recs)} current native records", f"at most {match.DEFAULT_MAX_CALLS} matching-agent calls"],
                "todo": len(recs)}
    if stage == "normalise.run":
        recs = extract.current_records(research_id)
        groups = [store.read_json(k) for k in match._current(research_id)]
        groups = [g for g in groups if g.get("state") in ("confirmed", "manual", "single")]
        tr = [g for g in groups if any(normalise._needs_translation(recs[k]) for k in g["records"] if k in recs)]
        return {"does": "Writes a draft for every confirmed, hand-mapped and single-source route: metres, grade ladder, and an English reading aid beside the original wording.",
                "cost": [f"{len(groups)} drafts to write (existing drafts are rewritten; your decisions are kept beside them)",
                         f"{len(tr)} of them need the translation agent ({len(tr)} calls)"],
                "todo": len(groups), "agents_needed": ["translation"] if tr else []}
    raise ValueError(f"not a stage the app can start: {stage!r}")


@action("web.stage_plan", stage="web",
        summary="What starting a stage would do and cost, and whether the agent behind it has passed its eval gate (read only; nothing runs)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "stage"],
                "properties": {**_RID, "stage": {"enum": list(STAGE_AGENTS)}}})
def stage_plan(actor, research_id, stage):
    if not store.exists(f"{ids.research_prefix(research_id)}/brief.json"):
        raise LookupError(f"no research {research_id!r}")
    plan = _stage_plan(research_id, stage)
    need = plan.pop("agents_needed", STAGE_AGENTS[stage])
    gs = [_gate(a) for a in need]
    return {"research_id": research_id, "stage": stage, **plan, "limits": STAGE_LIMITS.get(stage, []),
            "gates": gs, "gated": all(g["open"] for g in gs), "needs_ungated": any(not g["open"] for g in gs)}


@action("web.usage", stage="web",
        summary="This app's own calls of the claude command in the last 5 hours and today, by model, and the last time the subscription's limit was hit (read only; the account's total is not known)",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def app_usage(actor):
    from research.core import usage
    from research.core import models
    return {**usage.summary(), "backend": models.backend()}


# -- geocode preview (no research is minted) ---------------------------------------------

@action("web.geocode", stage="web",
        summary="Look a place up with the same geocoder brief.open uses, without minting a research: point, region, default languages and the box for a radius (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["place"],
                "properties": {"place": {"type": "string", "minLength": 1, "maxLength": 200},
                               "radius_km": {"type": "number", "exclusiveMinimum": 0, "maximum": 500}}})
def geocode(actor, place, radius_km=6):
    from research.stages import brief
    hit = brief.GEOCODER(place)
    if not hit:
        return {"place": place, "found": False}
    langs = brief.default_languages(hit["country_code"], hit.get("address_parts") or [hit["region"]])
    return {"place": place, "found": True, "hit": {k: hit.get(k) for k in
            ("name", "display_name", "lat", "lon", "country", "country_code", "region", "osm")},
            "languages": langs, "radius_km": radius_km, "bbox": brief.bbox(hit["lat"], hit["lon"], radius_km),
            "research_id_preview": ids.research_id(hit["country"], hit["region"], place).rsplit("-", 1)[0] + "-…"}


# -- overview for the stage strip ------------------------------------------------------------

@action("web.overview", stage="web", summary="Counts the stage strip needs that research.status does not give: drafts and published routes (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": _RID})
def overview(actor, research_id):
    from research.stages import normalise, publish
    if not store.exists(f"{ids.research_prefix(research_id)}/brief.json"):
        raise LookupError(f"no research {research_id!r}")
    dk = normalise.draft_keys(research_id)
    published = 0
    for k in dk:
        crag, route = _draft_parts(k)
        if store.exists(publish.record_key(research_id, crag, route)):
            published += 1
    return {"research_id": research_id, "drafts": len(dk), "published": published}


# -- citation audit findings, placed on drafts -----------------------------------------------

def _quotes(c: dict) -> set:
    """Every quote in a candidate's native field, path evidence of database records included."""
    out = set()

    def walk(o):
        if isinstance(o, dict):
            if "capture" in o and isinstance(o.get("quote"), str):
                out.add(o["quote"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(c.get("original"))
    return out


@action("web.audit", stage="web",
        summary="Open findings of the latest citation audit (verdict other than supported), each with the draft and field it concerns; an agent's remark, never a decision (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": _RID})
def audit_findings(actor, research_id):
    from research.stages import audit, normalise, review
    if not store.exists(f"{ids.research_prefix(research_id)}/brief.json"):
        raise LookupError(f"no research {research_id!r}")
    found = audit.findings(research_id)
    run = audit.latest(research_id)
    drafts = []
    for k in normalise.draft_keys(research_id):
        d = store.read_json(k)
        drafts.append((k, d, list(review.all_targets(d))))
    import re as _re
    stable = lambda key: _re.sub(r"/extract-\d+/", "/", key or "")  # the same page and route in any extraction run
    out = []
    for f in found:
        place = None
        for k, d, targets in drafts:
            hits = [(fld, n, df) for fld, n, df in targets if any(c["record"] == f["record"] for c in df["candidates"])]
            earlier = False
            if not hits:
                hits = [(fld, n, df) for fld, n, df in targets
                        if any(stable(c["record"]) == stable(f["record"]) for c in df["candidates"])]
                earlier = bool(hits)
            if not hits:
                continue
            crag, route = _draft_parts(k)
            exact = [review.target_key(fld, n) for fld, n, df in hits
                     if any(stable(c["record"]) == stable(f["record"]) and f.get("quote") in _quotes(c) for c in df["candidates"])]
            same = [t for t in exact if t == f["field"] or t.startswith(f["field"].split("[")[0])]
            target = (same or exact or [None])[0]
            if f["field"].startswith("other_stated"):   # a fact with no field: shown beside its record
                target = f["field"]
            place = {"draft": k, "crag": crag, "route": route, "target": target,
                     "earlier_extraction": earlier}
            break
        out.append({**{x: f.get(x) for x in ("record", "route", "crag", "field", "value", "quote", "capture",
                                              "descent", "verdict", "reason")}, "draft": place})
    counts = {}
    for f in out:
        counts[f["verdict"]] = counts.get(f["verdict"], 0) + 1
    return {"research_id": research_id, "run": run, "findings": out, "counts": counts}


# -- finished stage runs, so a progress card can survive a page reload ----------------------

@action("web.stage_runs", stage="web",
        summary="The latest finished starts of the startable stages (from the action log: when, by whom, ok or error), so the app can tell when a run it started has ended (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**_RID, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}})
def stage_runs(actor, research_id, limit=20):
    p = ids.research_prefix(research_id)
    if not store.exists(f"{p}/brief.json"):
        raise LookupError(f"no research {research_id!r}")
    done = [{"action": e.get("action"), "at": e.get("at"), "outcome": e.get("outcome"), "error": e.get("error"),
             "actor": e.get("actor")}
            for e in store.read_jsonl(f"{p}/log.jsonl") if e.get("action") in STAGE_AGENTS]
    return {"research_id": research_id, "finished": done[-limit:][::-1]}


# -- the Published screen: every drafted or published route, on a map and in a list --------

HASH_SUFFIX = re.compile(r"-[0-9a-f]{6}$")


def _roster_points(research_id: str) -> dict:
    """crag slug -> the roster's point for that crag. Matched on the crag id, or on the slug of
    one of its names, exactly. Never a guess: a crag with no such match has no position."""
    k = f"{ids.research_prefix(research_id)}/roster.json"
    if not store.exists(k):
        return {}
    out = {}
    for c in store.read_json(k).get("crags") or []:
        if c.get("lat") is None or c.get("lon") is None:
            continue
        pt = {"lat": c["lat"], "lon": c["lon"], "from": "roster", "roster_crag": c.get("id"), "roster_name": c.get("name")}
        for s in [c.get("id"), *(ids.slug(n) for n in [c.get("name"), *(c.get("other_names") or [])] if n)]:
            if s:
                out.setdefault(s, pt)
    return out


def _first_text(f) -> str | None:
    return ((f or {}).get("values") or [{}])[0].get("text")


def _one_letter_apart(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    s, t = (a, b) if len(a) < len(b) else (b, a)
    return any(t[:i] + t[i + 1:] == s for i in range(len(t)))


@action("web.published_map", stage="web",
        summary="Every route of a research with a draft or a published record: crag, the crag's roster position "
                "if it has one, published or not (and version), and for published ones the multi-pitch.com "
                "export view of the curated record (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": _RID})
def published_map(actor, research_id):
    from research.export import multipitch
    from research.stages import normalise, publish
    if not store.exists(f"{ids.research_prefix(research_id)}/brief.json"):
        raise LookupError(f"no research {research_id!r}")
    country, region, _ = research_id.split("/")
    points = _roster_points(research_id)
    rows = {}
    for k in normalise.draft_keys(research_id):
        d = store.read_json(k)
        crag, route = _draft_parts(k)
        rows[(crag, route)] = {"crag": crag, "route": route, "name": d.get("route"), "crag_name": d.get("crag"),
                               "has_draft": True, "draft_key": k}
    base = f"record/{country}/{region}/"
    for k in store.list_keys(base):
        parts = k[len(base):].split("/")
        if len(parts) != 2 or not k.endswith(".json") or k.endswith(lineage.SIDECAR):
            continue
        rec = store.read_json(k)
        if not isinstance(rec, dict) or rec.get("research_id") != research_id:
            continue
        crag, route = parts[0], parts[1][:-5]
        rows.setdefault((crag, route), {"crag": crag, "route": route, "name": None, "crag_name": None,
                                        "has_draft": False, "draft_key": None})["record"] = (k, rec)
    out, kept, credit_checks = [], kept_labels(research_id), []
    from research.stages import outofdate
    ood = outofdate.Context(research_id)   # is each published route still current? (marks only)
    books, page_cache = multipitch.research_books(research_id), {}   # the research's own guidebook list
    for (crag, route), r in sorted(rows.items()):
        pos = points.get(crag)
        k, rec = r.pop("record", (publish.record_key(research_id, crag, route), None))
        row = {**r, "position": pos, "published": None, "climb": None,
               "grade": None, "grade_system": None, "length_m": None, "length_approximate": False, "project": False}
        if rec is not None:
            info = {p["picture"]: p for p in linked_pictures(
                research_id, [*(rec.get("pictures") or []), *(rec.get("private_evidence") or [])], kept)}
            state = outofdate.record_state(k, ood)
            row["currency"] = {"state": state["state"], "label": outofdate.STATE_TEXT[state["state"]],
                               "changes": [c["text"] for c in state.get("changes") or []], "now": state.get("now")}
            climb = multipitch.convert(rec, crag_position=pos, picture_info=info,
                                       pages=multipitch.source_pages(rec, page_cache), guide_books=books,
                                       currency=outofdate.for_export(state))
            card = climb["card"]
            g = (card["grade"] or {}).get("values") or [{}]
            ln = (card["length"] or {}).get("values") or [{}]
            row.update(published={"key": k, "version": rec.get("version"), "published_at": rec.get("published_at"),
                                  "published_by": (rec.get("published_by") or {}).get("name")},
                       climb=climb, name=_first_text(card["routeName"]) or row["name"],
                       crag_name=_first_text(card["cliff"]) or row["crag_name"],
                       grade=g[0].get("text"), grade_system=(g[0].get("grade") or {}).get("system"),
                       length_m=ln[0].get("value"), length_approximate=bool(ln[0].get("approximate")),
                       project=card["project"] is not None)
        flags = []
        checks = [p for p in (row["climb"] or {}).get("climbData", {}).get("pictures", []) if p["credit"].get("printed_differs")]
        if checks:   # listed for a person to look at; the recorded rights stay as they are
            flags.append("picture credit to check")
            credit_checks += [{"crag": crag, "route": route, "picture": p["picture"], "site": p["site"],
                               "printed": p["credit"]["printed"], "rights": p["rights"]} for p in checks]
        if crag == "unknown-crag":
            flags.append("crag not known")
        if HASH_SUFFIX.search(route):
            flags.append("slug has a hash suffix")
        if not pos:
            flags.append("no position")
        row["flags"] = flags
        out.append(row)
    # two published routes with the same crag and name: shown as they are, flagged
    seen = {}
    for row in out:
        if row["published"] and row["name"]:
            seen.setdefault((row["crag"], row["name"].strip().lower()), []).append(row)
    for group in seen.values():
        if len(group) > 1:
            for row in group:
                row["possible_duplicate_of"] = [x["route"] for x in group if x is not row]
                row["flags"].append("possible duplicate")
    crags = sorted({r["crag"] for r in out})
    similar = [[a, b] for i, a in enumerate(crags) for b in crags[i + 1:]
               if _one_letter_apart(a, b) or a.startswith(b + "-") or b.startswith(a + "-")]
    return {"research_id": research_id, "routes": out, "similar_crags": similar, "credit_checks": credit_checks,
            "counts": {"routes": len(out), "published": sum(1 for r in out if r["published"]),
                       "with_position": sum(1 for r in out if r["position"]),
                       **{f"published_{s}": sum(1 for r in out if (r.get("currency") or {}).get("state") == s)
                          for s in ("current", "out_of_date", "left_behind", "not_known")}}}

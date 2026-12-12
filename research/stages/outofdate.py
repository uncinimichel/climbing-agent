"""Is it still current? Marks only, never changes (Michel, 2026-12-12: "Mark both").

A review decision is marked when the value behind it changed after it was made. A
published route is marked when what it was built from changed after publishing. Nothing
here writes: a person looks again, confirms or changes the decision, and publishes a new
version. No mark blocks publishing.

Everything is compared by content, the way verify.stamp is: a rebuild that changes
nothing marks nothing. A source is known by its identity (match.identity), because a
record's key changes with every extraction run. Capture keys, source checks, reading aids
and code tags are left out of every fingerprint.

Review decision states:  current, new_information (candidates added since), out_of_date
(the value behind it changed), orphaned (the field or the chosen candidate is gone).
How each kind of decision is checked:
  accept / pick / several   each chosen value's snapshot (value, wording, evidence quotes,
                            numbers, approximate) against the same source's candidate now;
                            and the candidates it was shown (`basis`) against those now
  type (curator)            only the sources it sat beside (`basis`, and the cited one):
                            "sources changed since you entered this"
  descent "not stated"      new information when a source now states the descent
  map feature keep/move/delete   the source feature's content then (`basis`) and now;
                            gone when its place in the draft is gone
  crag placement            new information when the draft now sits under another folder
  same-name answer          the other record's version then (`basis`) and now; gone with it
  attached picture          gone when its page is no longer behind the draft
A decision saved before this check has no `basis`: its snapshot is still compared, but
added candidates cannot be known (basis_known false).

Published record states: current, out_of_date, left_behind (its draft is gone or now
lives under another crag or key), not_known (published before this check existed). At
publish the record keeps `built_from` (see built_from()), compared on read.
"""
from __future__ import annotations

import hashlib
import json
import re

from research.core import ids, store
from research.stages import match, review

RANK = {"current": 0, "new_information": 1, "out_of_date": 2, "orphaned": 3}
LIVE = ("confirmed", "manual", "single")
CHECK = 1          # the built_from format
WHAT = "outofdate-v1"   # store.derived names: change when a reading changes


def _h(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def _strip(o):
    """o without capture keys: a page read again gets a new capture key, same words."""
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items() if k != "capture"}
    if isinstance(o, list):
        return [_strip(v) for v in o]
    return o


def ident(record: str | None) -> str | None:
    return match.identity(record) if record else None


def source_of(record: str | None) -> str:
    m = re.search(r"/extract/([^/]+)/", record or "")
    return m.group(1) if m else (record or "a source")


def _cid(key: str | None) -> str | None:
    """The page's capture id in an extract or capture key."""
    m = re.search(r"/(?:extract|capture)/[^/]+/([0-9a-f]{16})(?:[./]|-\d)", key or "")
    return m.group(1) if m else None


# -- fingerprints ------------------------------------------------------------------------

def pick_fp(c: dict) -> str:
    """What a decision keeps of a candidate (review._from_candidate), by content."""
    orig = c.get("original")
    return _h([ident(c.get("record")), _strip(c.get("value")), review.wording_of(orig),
               _strip(review.evidence_of(orig)), _strip(c.get("numbers") or None),
               bool(isinstance(orig, dict) and orig.get("approximate"))])


def value_fp(v: dict) -> str:
    """The same for a value stored in a decision."""
    return _h([ident(v.get("record")), _strip(v.get("value")), v.get("original"), _strip(v.get("evidence") or []),
               _strip(v.get("numbers") or None), bool(v.get("approximate"))])


def cand_fp(c: dict) -> str:
    """All a record can carry of a candidate, its map features included."""
    return _h([pick_fp(c), _strip(review.features_in(c.get("original")))])


def basis_of(df: dict) -> dict:
    """What a field decision was made on: every candidate it was shown, by content."""
    return {"seen": sorted([ident(c["record"]), pick_fp(c)] for c in df["candidates"])}


def _feature_fp(c: dict, mf: dict) -> str:
    return _h([ident(c.get("record")), _strip(mf)])


def index(draft: dict) -> dict:
    """One draft, read for these checks (kept by the store while the file is unchanged)."""
    fields = {}
    for f, n, df in review.all_targets(draft):
        cands = df.get("candidates") or []
        fields[review.target_key(f, n)] = {
            "fp": _h(sorted(cand_fp(c) for c in cands)),
            "seen": sorted([ident(c["record"]), pick_fp(c)] for c in cands),
            "values": [[ident(c["record"]), pick_fp(c), c.get("value"), c["record"]] for c in cands]}
    feats = {}
    for f, df in draft["fields"].items():
        if review.section_of(f) is None:
            continue
        for ci, c in enumerate(df["candidates"]):
            for fi, mf in enumerate(review.features_in(c.get("original"))):
                feats[f"src:{f}:{ci}:{fi}"] = _feature_fp(c, mf)
    records = [c["record"] for _f, _n, df in review.all_targets(draft) for c in df["candidates"]]
    records += [p["record"] for p in draft.get("pictures") or [] if isinstance(p, dict) and p.get("record")]
    pages = sorted({(source_of(r), _cid(r)) for r in records if _cid(r)})
    pics = sorted([p.get("picture"), p.get("target"), ident(p.get("record")), p.get("caption")]
                  for p in draft.get("pictures") or [] if isinstance(p, dict))
    return {"fields": fields, "features": feats, "match_group": draft.get("match_group"),
            "identities": sorted({ident(r) for r in records}),
            "pages": [list(p) for p in pages],
            "descent_stated": sorted(f for f, df in draft["fields"].items()
                                     if review.is_descent(f) and df["candidates"] and not review.is_legacy(f, df)),
            "names": _h([draft.get("crag"), draft.get("route"), draft.get("crag_group")]),
            "pictures": _h(pics)}


def index_of(draft_key: str) -> dict:
    return store.derived(draft_key, WHAT, index)


def decisions_core(dec: dict) -> dict:
    """What a record takes from the decisions file: values and answers, never who or when."""
    pl = dec.get("crag_placement") or {}
    return {"fields": {t: [d.get("choice"), [[_strip(v.get("value")), ident(v.get("record")), bool(v.get("entered_by_curator")),
                                              v.get("cites")] for v in d.get("values") or []], d.get("note")]
                       for t, d in (dec.get("fields") or {}).items()},
            "features": {fid: [ch.get("op"), ch.get("geometry"), ch.get("kind"), ch.get("label"), ch.get("section")]
                         for fid, ch in (dec.get("features") or {}).items()},
            "descent_not_stated": bool(dec.get("descent_not_stated")),
            "crag_placement": [pl.get("choice"), pl.get("crag")] if pl else None,
            "same_name": {k: (a or {}).get("answer") for k, a in (dec.get("same_name") or {}).items()},
            "pictures": sorted(dec.get("pictures") or {})}


def _derived(key: str, what: str, fn):
    """store.derived, None when the file is not there."""
    try:
        return store.derived(key, what, fn)
    except KeyError:
        return None


def _group_reading(g: dict) -> dict:
    ids_ = sorted({match.identity(k) for k in g.get("records") or []})
    return {"state": g.get("state"), "identities": ids_, "fp": _h(ids_)}


def _safety_reading(doc: dict) -> list:
    return [doc.get("stamp"), sorted([r.get("id"), r.get("status"), r.get("fingerprint")] for r in doc.get("rows") or [])]


def _safety_dec_reading(dec: dict) -> list:
    return [sorted([k, (c or {}).get("fingerprint")] for k, c in (dec.get("cleared") or {}).items()),
            [[r.get("row"), r.get("value"), r.get("climbed_on")] for r in dec.get("rock_reports") or []]]


def safety_fp(research_id: str, crag: str, route: str) -> str | None:
    from research.stages import verify
    k = verify.keys(research_id, crag, route)
    doc = _derived(k["check"], WHAT, _safety_reading)
    if doc is None:
        return None
    return _h([doc, _derived(k["decisions"], WHAT, _safety_dec_reading)])


def built_from(research_id: str, crag: str, route: str, draft: dict, dec: dict) -> dict:
    """What a published record was built from, by content (stored with the record)."""
    idx = index(draft)
    g = _derived(idx["match_group"], WHAT, _group_reading) if idx["match_group"] else None
    return {"check": CHECK, "draft": review.keys(research_id, crag, route)["draft"],
            "match_group": idx["match_group"], "group": (g or {}).get("fp"),
            "fields": {t: e["fp"] for t, e in idx["fields"].items()},
            "names": idx["names"], "pictures": idx["pictures"],
            "decisions": _h(decisions_core(dec)), "safety": safety_fp(research_id, crag, route)}


# -- what a research's checks share --------------------------------------------------------

class Context:
    """What the checks of one research read once (each file through the store's cache)."""

    def __init__(self, research_id: str):
        from research.stages import normalise
        self.rid = research_id
        self.prefix = ids.research_prefix(research_id)
        self.drafts = set(normalise.draft_keys(research_id))
        self._cur = None
        self._leads = None
        self._roster = None
        self._moves = None
        self._marks = {}

    def marks(self, draft_key: str, dec: dict | None = None) -> dict:
        """review_marks of one draft, worked out once per context."""
        if draft_key not in self._marks:
            if dec is None:
                dec = _derived(draft_key[:-5] + ".decisions.json", WHAT + "-doc", lambda d: d) or {}
            self._marks[draft_key] = review_marks(self.rid, draft_key, dec, self)
        return self._marks[draft_key]

    def current_groups(self) -> set:
        if self._cur is None:
            self._cur = set(_derived(f"{self.prefix}/match/current.json", WHAT, lambda d: d.get("groups") or []) or [])
        return self._cur

    def leads(self) -> dict:
        if self._leads is None:
            self._leads = _derived(f"{self.prefix}/leads.json", WHAT, lambda d: {
                x["id"]: [x.get("state"), x.get("route"), x.get("url")] for x in d.get("leads") or []}) or {}
        return self._leads

    def roster_routes(self) -> set | None:
        if self._roster is None:
            got = _derived(f"{self.prefix}/roster.json", WHAT, lambda d: sorted(
                r["id"] for c in d.get("crags") or [] for r in c.get("routes") or [] if isinstance(r, dict) and r.get("id")))
            self._roster = set(got) if got is not None else False
        return self._roster if self._roster is not False else None

    def moves(self) -> dict:
        if self._moves is None:
            self._moves = {}
            for e in store.read_jsonl(f"{self.prefix}/draft/_moves.jsonl"):
                if e.get("from") and e.get("to"):
                    self._moves[e["from"]] = e["to"]
        return self._moves


# -- review decisions --------------------------------------------------------------------

def _mark(state: str, changes: list, basis_known: bool = True) -> dict:
    return {"state": state, "changes": changes, "basis_known": basis_known}


def _worst(*states) -> str:
    return max(states or ("current",), key=lambda s: RANK[s])


def field_mark(d: dict, entry: dict | None) -> dict:
    """One field decision against the draft field as it is now (entry: index()['fields'][target])."""
    if entry is None:
        return _mark("orphaned", [{"what": "field_gone", "text": "This field is no longer in the draft."}])
    now = {}
    for i, fp, value, record in entry["values"]:
        now.setdefault(i, []).append((fp, value, record))
    state, changes, chosen = "current", [], set()
    curator_only = all(v.get("entered_by_curator") for v in d.get("values") or [])
    for v in d.get("values") or []:
        if v.get("entered_by_curator"):
            continue
        i = ident(v.get("record"))
        chosen.add(i)
        hits = now.get(i)
        if not hits:
            state = _worst(state, "orphaned")
            changes.append({"what": "source_gone", "source": source_of(v.get("record")), "old": v.get("value"),
                            "text": f"{source_of(v.get('record'))} no longer states this value."})
        elif value_fp(v) not in [h[0] for h in hits]:
            state = _worst(state, "out_of_date")
            changes.append({"what": "value_changed", "source": source_of(hits[0][2]), "old": v.get("value"), "new": hits[0][1],
                            "text": f"{source_of(hits[0][2])} changed what it states."})
    basis = d.get("basis")
    if not basis:
        cited = [v for v in d.get("values") or [] if v.get("entered_by_curator") and v.get("cited_record")]
        for v in cited:   # the source a curator rewrote from: still there?
            if ident(v["cited_record"]) not in now:
                state = _worst(state, "out_of_date")
                changes.append({"what": "sources_changed", "source": source_of(v["cited_record"]),
                                "text": f"Sources changed since you entered this: {source_of(v['cited_record'])} no longer states it."})
        return _mark(state, changes, basis_known=False)
    then, cur = {tuple(x) for x in basis.get("seen") or []}, {tuple(x) for x in entry["seen"]}
    gone_ids, new_ids = {i for i, _ in then - cur}, {i for i, _ in cur - then}
    for i in sorted((gone_ids | new_ids) - chosen, key=str):
        src = source_of(next((h[2] for h in now.get(i, [])), None) or i)
        new_val = next((h[1] for h in now.get(i, [])), None)
        if i in gone_ids and i in new_ids:
            what, s, text = "source_changed", "out_of_date", f"{src} changed what it states."
        elif i in gone_ids:
            what, s, text = "source_left", "out_of_date", f"{src} no longer states this field."
        else:
            what, s, text = "source_added", "new_information", f"{src} now states this field too."
        if curator_only and s == "out_of_date":
            text = "Sources changed since you entered this: " + text[0].lower() + text[1:]
        state = _worst(state, s)
        changes.append({"what": what, "source": src, **({"new": new_val} if i in new_ids else {}), "text": text})
    return _mark(state, changes)


def review_marks(research_id: str, draft_key: str, dec: dict, ctx: Context | None = None, idx: dict | None = None) -> dict:
    """Every decision on one draft, marked; and what changed upstream of the draft."""
    ctx = ctx or Context(research_id)
    idx = idx or index_of(draft_key)
    out = {"targets": {}, "features": {}, "descent": None, "crag": None, "same_name": {}, "pictures": {}}
    typed_only = getattr(review, "is_site_field", lambda f: False)   # a value a person types where no source has the field
    for t, d in (dec.get("fields") or {}).items():
        entry = idx["fields"].get(t)
        if entry is None and typed_only(t):
            entry = {"values": [], "seen": []}
        out["targets"][t] = field_mark(d, entry)
    for fid, ch in (dec.get("features") or {}).items():
        if not fid.startswith("src:"):
            continue      # placed by a person: no source behind it
        now = idx["features"].get(fid)
        if now is None:
            m = _mark("orphaned", [{"what": "feature_gone", "text": "The source no longer states this map feature."}])
        elif ch.get("basis") is None:
            m = _mark("current", [], basis_known=False)
        elif ch["basis"] != now:
            m = _mark("out_of_date", [{"what": "feature_changed", "text": "The source changed this map feature."}])
        else:
            m = _mark("current", [])
        out["features"][fid] = m
    if dec.get("descent_not_stated") and idx["descent_stated"]:
        out["descent"] = _mark("new_information", [{"what": "descent_stated", "fields": idx["descent_stated"],
                                                    "text": "A source now states the descent. Decide what it says."}])
    pl = dec.get("crag_placement")
    if pl:
        folder = draft_key.rsplit("/", 2)[1]
        want = ids.slug(pl["crag"]) if pl.get("choice") == "picked" and pl.get("crag") else "unknown-crag"
        out["crag"] = _mark("current", []) if folder == want else _mark(
            "new_information", [{"what": "crag_stated", "folder": folder,
                                 "text": f"The draft now sits under {folder}: a source states its crag."}])
    for k, a in (dec.get("same_name") or {}).items():
        v = _derived(k, WHAT + "-version", lambda r: r.get("version"))
        then = ((a or {}).get("basis") or {}).get("version")
        if v is None:
            m = _mark("orphaned", [{"what": "record_gone", "text": "The published route it was compared with is gone."}])
        elif then is None:
            m = _mark("current", [], basis_known=False)
        elif then != v:
            m = _mark("out_of_date", [{"what": "record_republished", "old": then, "new": v,
                                       "text": f"The other route was published again (version {then} then, {v} now)."}])
        else:
            m = _mark("current", [])
        out["same_name"][k] = m
    pages = {p[1] for p in idx["pages"]}
    for k, a in (dec.get("pictures") or {}).items():
        cid = _cid((a or {}).get("capture"))
        out["pictures"][k] = _mark("current", []) if cid in pages else _mark(
            "orphaned", [{"what": "page_gone", "text": "The page this picture is on is no longer behind this draft."}])
    out["upstream"] = upstream(ctx, idx)
    marks = [m for part in ("targets", "features", "same_name", "pictures") for m in out[part].values()]
    marks += [m for m in (out["descent"], out["crag"]) if m]
    counts = {}
    for m in marks:
        counts[m["state"]] = counts.get(m["state"], 0) + 1
    out["counts"] = counts
    out["state"] = _worst(*(m["state"] for m in marks))
    out["needs_a_look"] = sum(n for s, n in counts.items() if s != "current") + len(out["upstream"])
    return out


def upstream(ctx: Context, idx: dict) -> list[dict]:
    """What changed above the draft: its match, the leads its pages came from, the route list."""
    notes = []
    gk = idx.get("match_group")
    g = _derived(gk, WHAT, _group_reading) if gk else None
    if gk and g is None:
        notes.append({"what": "match_gone", "text": "The match this draft was written from is gone."})
    elif g:
        if g["state"] == "rejected":
            notes.append({"what": "match_rejected", "text": "The match this draft was written from was rejected."})
        elif g["state"] == "needs_recheck":
            notes.append({"what": "match_recheck", "text": "The match this draft was written from waits to be checked again: its pages changed."})
        elif gk not in ctx.current_groups():
            notes.append({"what": "match_replaced", "text": "The match this draft was written from was replaced by another."})
        elif set(g["identities"]) != set(idx["identities"]) - {None}:
            notes.append({"what": "match_changed", "text": "The match now holds other sources than this draft. Write the drafts again (normalise)."})
    leads, roster = None, False
    for src, cid in idx["pages"]:
        lid = _derived(f"{ctx.prefix}/capture/{src}/{cid}.capture.json", WHAT, lambda m: m.get("lead_id"))
        if not lid:
            continue
        leads = leads if leads is not None else ctx.leads()
        lead = leads.get(lid)
        if lead is None:
            continue
        if lead[0] == "rejected":
            notes.append({"what": "lead_rejected", "source": src,
                          "text": f"A page from {src} was rejected as a lead after it was read."})
        if lead[1]:
            roster = roster if roster is not False else ctx.roster_routes()
            if roster is not None and lead[1] not in roster:
                notes.append({"what": "route_left_roster", "source": src,
                              "text": f"The route a page from {src} was found for is no longer in the route list."})
    return notes


# -- published records -----------------------------------------------------------------------

def _rec_reading(rec: dict) -> dict:
    snap = next((k for k in rec.get("derived_from") or [] if ".decisions-v" in k), None)
    return {"research_id": rec.get("research_id"), "version": rec.get("version"), "built_from": rec.get("built_from"),
            "identities": sorted({match.identity(k) for k in rec.get("derived_from") or [] if "/extract/" in k}),
            "frozen": snap}


def _parts(record_key: str) -> tuple[str, str]:
    crag, route = record_key.rsplit("/", 2)[1:]
    return crag, route[:-5]


def _where_now(ctx: Context, draft_key: str, reading: dict) -> str | None:
    k, seen = draft_key, set()
    while k in ctx.moves() and k not in seen:
        seen.add(k)
        k = ctx.moves()[k]
    if k in ctx.drafts and k != draft_key:
        return k
    mine = set(reading["identities"])
    if mine:
        for dk in sorted(ctx.drafts):
            if set(index_of(dk)["identities"]) & mine:
                return dk
    return None


def _diff_core(old: dict | None, new: dict) -> list[str]:
    if old is None:
        return []
    out = []
    for part in ("fields", "features", "same_name"):
        a, b = old.get(part) or {}, new.get(part) or {}
        out += [k if part == "fields" else f"{part}:{k}" for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
    for part in ("descent_not_stated", "crag_placement", "pictures"):
        if old.get(part) != new.get(part):
            out.append(part)
    return out


def record_state(record_key: str, ctx: Context, reading: dict | None = None) -> dict:
    """Is a published record still what publishing now would produce? Reads, never writes."""
    reading = reading or store.derived(record_key, WHAT, _rec_reading)
    rid = ctx.rid
    crag, route = _parts(record_key)
    dk = review.keys(rid, crag, route)["draft"]
    bf = reading.get("built_from")
    base = {"key": record_key, "version": reading.get("version"), "draft": dk}
    if dk not in ctx.drafts:
        now = _where_now(ctx, dk, reading)
        text = (f"Its draft now lives under {now.split('/draft/', 1)[1][:-5]}." if now
                else "Its draft no longer exists.")
        return {**base, "state": "left_behind", "now": now,
                "changes": [{"what": "moved" if now else "draft_gone", "now": now, "text": text}]}
    idx = index_of(dk)
    if bf and bf.get("match_group") and idx["match_group"] != bf["match_group"] \
            and not set(reading["identities"]) & set(idx["identities"]):
        return {**base, "state": "left_behind", "now": None,
                "changes": [{"what": "key_taken", "text": "Its place now holds the draft of another route."}]}
    notes = upstream(ctx, idx)
    if not bf or bf.get("check") != CHECK:
        return {**base, "state": "not_known", "changes": [],
                "notes": [n["text"] for n in notes],
                "text": "Not known: published before this check existed."}
    changes = []
    old, new = bf.get("fields") or {}, {t: e["fp"] for t, e in idx["fields"].items()}
    fields = [t for t in sorted(set(old) | set(new)) if old.get(t) != new.get(t)]
    if fields:
        srcs = sorted({source_of(v[3]) for t in fields for v in (idx["fields"].get(t) or {}).get("values", [])})
        changes.append({"what": "fields", "targets": fields, "sources": srcs,
                        "text": f"What the sources say changed: {', '.join(fields[:8])}" + (" and more" if len(fields) > 8 else "") + "."})
    then_ids, now_ids = set(reading["identities"]), set(idx["identities"]) - {None}
    added, gone = sorted(now_ids - then_ids, key=str), sorted(then_ids - now_ids, key=str)
    if added or gone:
        changes.append({"what": "sources", "added": [source_of("/extract/" + i + "/") for i in added],
                        "removed": [source_of("/extract/" + i + "/") for i in gone],
                        "text": "The sources behind it changed: " + ", ".join(
                            [f"{source_of('/extract/' + i + '/')} added" for i in added] +
                            [f"{source_of('/extract/' + i + '/')} gone" for i in gone]) + "."})
    g = _derived(idx["match_group"], WHAT, _group_reading) if idx["match_group"] else None
    if idx["match_group"] != bf.get("match_group") or (g or {}).get("fp") != bf.get("group"):
        changes.append({"what": "group", "text": "The match it was built from changed."})
    changes += [{"what": n["what"], "text": n["text"]} for n in notes]
    if idx["names"] != bf.get("names"):
        changes.append({"what": "names", "text": "The draft's route or crag name changed."})
    if idx["pictures"] != bf.get("pictures"):
        changes.append({"what": "pictures", "text": "The pictures the sources link changed."})
    dec_key = review.keys(rid, crag, route)["decisions"]
    core = _derived(dec_key, WHAT, decisions_core) or decisions_core({})
    if _h(core) != bf.get("decisions"):
        old_core = _derived(reading["frozen"], WHAT, decisions_core) if reading.get("frozen") else None
        which = _diff_core(old_core, core)
        changes.append({"what": "decisions", "targets": which,
                        "text": "Review decisions changed after publishing" + (f": {', '.join(which[:8])}." if which else ".")})
    if safety_fp(rid, crag, route) != bf.get("safety"):
        changes.append({"what": "safety", "text": "The safety check changed after publishing."})
    stale = ctx.marks(dk)
    bad = sorted(t for t, m in stale["targets"].items() if m["state"] != "current")
    if bad:
        changes.append({"what": "decisions_out_of_date", "targets": bad,
                        "text": f"A review decision behind it is out of date: {', '.join(bad[:8])}."})
    return {**base, "state": "out_of_date" if changes else "current", "changes": changes}


def records(research_id: str, ctx: Context | None = None) -> list[dict]:
    """Every published record of this research, with its state."""
    from research.core import lineage
    ctx = ctx or Context(research_id)
    country, region, _ = research_id.split("/")
    base = f"record/{country}/{region}/"
    out = []
    for k in store.list_keys(base, max_depth=1):
        parts = k[len(base):].split("/")
        if len(parts) != 2 or not k.endswith(".json") or k.endswith(lineage.SIDECAR):
            continue
        r = _derived(k, WHAT, _rec_reading)
        if not r or r["research_id"] != research_id:
            continue
        out.append(record_state(k, ctx, r))
    return out


STATE_TEXT = {"current": "current", "out_of_date": "out of date", "left_behind": "left behind",
              "not_known": "not known"}
BANNER = {"out_of_date": "Out of date. What it was built on changed after publishing. Look again and publish a new version.",
          "left_behind": "Left behind. Its draft moved or is gone since publishing. Look again and publish the route where it lives now.",
          "not_known": "Not known whether it is current: it was published before this check existed. Look again and publish a new version."}


def for_export(state: dict | None) -> dict:
    """The state as the converter carries it: the website can refuse a route not current."""
    if not state:
        return {"state": "not_known", "label": STATE_TEXT["not_known"], "banner": BANNER["not_known"], "changes": []}
    s = state["state"]
    return {"state": s, "label": STATE_TEXT[s], "banner": BANNER.get(s),
            "changes": [c["text"] for c in state.get("changes") or []]}


def waiting(research_id: str) -> dict:
    """What the inbox lists: drafts with a decision to look at again, published routes out of
    date, and published routes left behind."""
    ctx = Context(research_id)
    drafts = []
    for dk in sorted(ctx.drafts):
        m = ctx.marks(dk)
        if m["needs_a_look"]:
            drafts.append({"draft": dk, "counts": {s: n for s, n in m["counts"].items() if s != "current"},
                           "upstream": [n["text"] for n in m["upstream"]]})
    recs = records(research_id, ctx)
    def row(r):
        return {"key": r["key"], "version": r["version"], "now": r.get("now"),
                "changes": [c["text"] for c in r.get("changes") or []][:6]}
    return {"drafts": drafts, "out_of_date": [row(r) for r in recs if r["state"] == "out_of_date"],
            "left_behind": [row(r) for r in recs if r["state"] == "left_behind"],
            "not_known": sum(1 for r in recs if r["state"] == "not_known")}

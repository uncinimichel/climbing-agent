"""The inbox: everything in one research that waits for a human, across all stages,
plus what is running or paused. It feeds the home screen of the interface.

Action: inbox.list (humans and agents; read only).

Each item: {stage, kind, title, count, unblocks, action, who, items: [first ids]}.
`who` is "human" when only a human may resolve it (permissions.json), else "human or agent".
"""
from __future__ import annotations

from research.core import actions, ids, lineage, store
from research.core.actions import action
from research.stages import capture, extract, match, names, normalise, publish, review, survey

SHOW = 20  # ids listed per item


def _who(name: str) -> str:
    return "human" if actions.permissions().get(name, []) == ["human"] else "human or agent"


def _item(stage, kind, title, ids_, unblocks, act, extra=None):
    out = {"stage": stage, "kind": kind, "title": title, "count": len(ids_), "unblocks": unblocks,
           "action": act, "who": _who(act.split(" ")[0]), "items": ids_[:SHOW]}
    out.update(extra or {})
    return out


def _leads(rid):
    k = f"{ids.research_prefix(rid)}/leads.json"
    return store.read_json(k)["leads"] if store.exists(k) else []


def _drafts(rid, actor):
    """(to review [(draft key, open problems)], ready to publish [draft key])."""
    to_review, ready = [], []
    for k in normalise.draft_keys(rid):
        crag, route = k.rsplit("/", 2)[1], k.rsplit("/", 1)[1][:-5]
        rk = publish.record_key(rid, crag, route)
        dec_version = review.load_decisions(rid, crag, route)["version"]
        if dec_version and store.exists(rk) and any(
                x.endswith(f".decisions-v{dec_version}.json") and "/draft/" in x
                for x in store.read_json(rk).get("derived_from", [])):
            continue  # published with the decisions as they stand
        try:
            _rec, problems, natives, _dec = publish.build(actor, rid, crag, route)
        except Exception as e:  # a broken draft is itself something to look at
            to_review.append((k, [f"cannot build: {type(e).__name__}: {e}"]))
            continue
        ungated = any(lineage.ungated(x) for x in [k] + natives)
        if problems:
            to_review.append((k, [p["problem"] for p in problems]))
        else:
            ready.append((k, ungated))
    return to_review, ready


@action("inbox.list", stage="inbox",
        summary="Everything waiting for a human in one research (leads, permissions, search budget, matches, drafts, publishing) and what is running or paused",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def inbox(actor, research_id):
    rid = research_id
    p = ids.research_prefix(rid)
    if not store.exists(f"{p}/brief.json"):
        raise LookupError(f"no research {rid!r}")
    items = []
    leads = _leads(rid)

    found = [x["id"] for x in leads if x["state"] == "found" and x.get("url") and x["permission"]["status"] == "allowed"]
    if found:
        items.append(_item("survey", "leads_to_approve", "Leads waiting for approval", found,
                           "capture of those pages", "leads.approve (or leads.park / leads.reject)"))
    asks = [x["id"] for x in leads if x["state"] in ("found", "parked") and x["permission"]["status"] == "ask_first"]
    if asks:
        contacts = sorted({x["permission"].get("contact") for x in leads if x["id"] in asks} - {None})
        items.append(_item("survey", "permission_to_record", "Parked sites waiting for permission (ask first)", asks,
                           "capture of sites that ask to be asked first",
                           "leads.approve permission=... (after asking the site)",
                           {"contacts": contacts[:SHOW], "who": "human"}))  # recording a permission is human only
    books = [x["id"] for x in leads if x["kind"] == "book_to_buy" and x["state"] in ("found", "approved")]
    if books:
        items.append(_item("survey", "books_to_buy", "Guidebooks to buy", books,
                           "checking the climbing against a guidebook", "input.add (once you have it)"))

    unread = survey.unread_sites(actor, rid)["sites"]
    if unread:   # informational: blocks nothing, but a person can search these sites by hand
        items.append(_item("survey", "sites_by_hand", "Sites the app cannot read: search them by hand",
                           [s["site"] for s in unread],
                           "sources the app would otherwise miss (add what you find as a link, a note or a file)",
                           "leads.add (or attach a file)",
                           {"blocks": False, "sites": [{k: s[k] for k in ("site", "why")} for s in unread[:SHOW]]}))

    waiting_names = [x["id"] for x in names.list_(actor, rid)["proposals"] if not x["decision"]]
    if waiting_names:
        items.append(_item("roster", "names_to_decide", "Other names and missing routes to accept or reject", waiting_names,
                           "searching each route under every name it goes by", "names.decide"))

    browser = capture.browser_pages(rid)
    if browser:   # informational: blocks nothing; a later deployment fetches them with a headless browser
        items.append(_item("capture", "needs_browser", "Pages that need a browser (drawn by script: text not trusted, not extracted)",
                           [b["capture_id"] for b in browser],
                           "nothing now: a later deployment can fetch these with a headless browser",
                           "capture.status (no action yet)",
                           {"blocks": False, "domains": capture.browser_domains(rid),
                            "pages": [{k: b[k] for k in ("capture_id", "url", "reason")} for b in browser[:SHOW]]}))

    q = capture._load_queue(rid)
    done = {j["id"] for j in q["jobs"] if j["state"] != "pending"}
    searches = [j["id"] for j in capture._wanted_jobs(rid, searches=True)
                if j["kind"] == "search" and j["id"] not in done]
    if searches:
        items.append(_item("capture", "search_budget", "Search queue waiting for budget confirmation", searches,
                           "searching every crag (and ticked routes) by name for more leads",
                           "capture.plan, then capture.run search=true"))

    groups = [store.read_json(k) for k in match._current(rid)]
    proposed = [g["id"] for g in groups if g["state"] == "proposed"]
    if proposed:
        items.append(_item("match", "matches_to_confirm", "Proposed matches to confirm or reject", proposed,
                           "drafts for those routes", "match.confirm (or match.reject)"))
    recheck = [g["id"] for g in groups if g["state"] == "needs_recheck"]
    if recheck:
        items.append(_item("match", "matches_to_recheck", "Confirmed matches whose pages were re-extracted and changed", recheck,
                           "drafts for those routes", "match.confirm (or match.map / match.reject)"))
    mapping = [g["id"] for g in groups if g["state"] == "needs_mapping"]
    if mapping:
        items.append(_item("match", "records_to_map", "Records the matching agent could not settle: map by hand", mapping,
                           "drafts for those routes", "match.map (or match.confirm / match.reject)"))

    from research.stages import audit
    found = audit.findings(rid)
    if found:
        items.append(_item("audit", "audit_findings", "Citation audit findings: quotes that may not support their value",
                           [f"{f['record']}#{f['field']}" for f in found],
                           "trust in those native record fields", "review.decide (or re-extract the page)",
                           {"verdicts": {v: sum(1 for f in found if f["verdict"] == v)
                                         for v in sorted({f["verdict"] for f in found})}, "who": "human"}))

    from research.stages import labels
    for r in labels.open_requests(rid):   # one item per domain: asks for labels, blocks nothing
        items.append(_item("extract", "label_request", r["title"], [r["domain"]],
                           f"a score of the reading agents on {r['domain']} ({r['records']} records here rest on other sites' scores)",
                           "labels.sample (command line)",
                           {"who": "human", "domain": r["domain"], "records": r["records"], "source_kind": r.get("kind"),
                            "command": r["command"], "blocks": False}))

    from research import vocabulary
    words = vocabulary.waiting()
    if words:   # the same in every research: the vocabulary is shared. Blocks nothing here.
        items.append(_item("rules", "vocabulary_to_approve", "Proposed climbing words to approve", words,
                           "those words in the data dictionary and on the public vocabulary page",
                           "vocabulary.decide", {"blocks": False}))

    from research import evaldisputes
    cases = evaldisputes.waiting()
    if cases:   # shared too: an agent's gate stays closed until a person has judged these
        # the keys name held-back routes: the inbox, which agents read too, lists only the agent of each case
        cases = [k.split("|", 1)[0] for k in cases]
        items.append(_item("rules", "test_answers_to_judge", "Test answers only a person can judge", cases,
                           "the gates of the grades, sizes and descent agents (each case counts as a failure until judged)",
                           "disputes.decide", {"blocks": False}))

    from research import training
    try:
        gold = training.waiting_gold()
    except Exception:   # a broken gold file must not take the inbox down
        gold = []
    if gold:    # shared too: pages a person labels so the agents have known answers. Blocks nothing here.
        items.append(_item("agents", "gold_to_label", "Pages to label so the agents have known answers", gold,
                           "the gates of the agents those pages test (see the Agents screen)",
                           "training.facts_save (and the other gold queues on the Agents screen)",
                           {"blocks": False, "queues": {q: sum(1 for x in gold if x.startswith(q + ":")) for q in training.GOLD_QUEUES}}))

    to_review, ready = _drafts(rid, actor)
    if to_review:
        items.append(_item("review", "drafts_to_review", "Drafts with open decisions", [k for k, _ in to_review],
                           "publishing those routes", "review.decide",
                           {"open": {k: probs[:5] for k, probs in to_review[:SHOW]}}))
    if ready:
        items.append(_item("publish", "routes_to_publish", "Routes ready to publish", [k for k, _ in ready],
                           "the curated record the trip planner reads", "publish.route",
                           {"need_accept_ungated": [k for k, u in ready if u][:SHOW]}))

    # running or paused
    jobs = {}
    for j in q["jobs"]:
        jobs.setdefault(j["kind"], {}).setdefault(j["state"], 0)
        jobs[j["kind"]][j["state"]] += 1
    entries = extract.manifest(rid)
    waiting = [e["capture_id"] for e in extract.waiting(rid, entries)]
    last = {}
    for k in store.list_keys(f"{p}/runs"):
        r = store.read_json(k)
        n = int(r["run"].rsplit("-", 1)[1])
        if r["stage"] not in last or n > int(last[r["stage"]]["run"].rsplit("-", 1)[1]):
            last[r["stage"]] = {"run": r["run"], "started_at": r.get("started_at"), "actor": r.get("actor"),
                                "gate": (r.get("params") or {}).get("gate")}
    activity = {"capture_queue": {"jobs": jobs, "stopped": q.get("stopped"),
                                  "paused": bool(any(s.get("pending") for s in jobs.values()))},
                "pages_waiting_for_extraction": {"count": len(waiting), "items": waiting[:SHOW],
                                                 "action": "extract.run", "who": _who("extract.run")},
                "pages_needing_browser": {"count": len(browser), "items": [b["capture_id"] for b in browser][:SHOW],
                                          "note": "not extracted: their saved HTML is drawn by script"},
                "last_runs": last}
    return {"research_id": rid, "waiting_for_human": items,
            "total": sum(i["count"] for i in items), "activity": activity}

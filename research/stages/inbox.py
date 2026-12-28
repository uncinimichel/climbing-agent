"""The inbox: everything in one research that waits for a human, across all stages,
plus what is running or paused. It feeds the home screen of the interface.

Action: inbox.list (humans and agents; read only).

Each item: {stage, kind, title, count, unblocks, action, who, scope, items: [first ids], details?}.
`who` is "human" when only a human may resolve it (permissions.json), else "human or agent".
`unblocks` is a plain sentence: what the person is asked to do and what happens when they do it.
`scope` is "this research" or "all researches" (work on the agents' test sets belongs to no place);
`details` says what a person needs to judge each id (title, url, site; for names the name and route).
`waiting_here` is the total of the items whose scope is "this research"; `total` counts everything.
"""
from __future__ import annotations

from urllib.parse import urlparse

from research.core import actions, ids, lineage, store
from research.core.actions import action
from research.stages import capture, extract, match, names, normalise, placing, publish, review, survey

SHOW = 20  # ids listed per item
HERE, EVERYWHERE = "this research", "all researches"


def _who(name: str) -> str:
    return "human" if actions.permissions().get(name, []) == ["human"] else "human or agent"


def _item(stage, kind, title, ids_, unblocks, act, extra=None):
    out = {"stage": stage, "kind": kind, "title": title, "count": len(ids_), "unblocks": unblocks,
           "action": act, "who": _who(act.split(" ")[0]), "scope": HERE, "items": ids_[:SHOW]}
    out.update(extra or {})
    return out


def _site(url):
    host = (urlparse(url or "").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _lead_details(leads_):
    return [{"id": x["id"], "title": x.get("title"), "url": x.get("url"), "site": _site(x.get("url")),
             "route": x.get("route")} for x in leads_[:SHOW]]


def _route_of_search_job(job_id):
    """search:route:<route id>:<template> -> the route id (None for a crag search)."""
    if not job_id.startswith("search:route:"):
        return None
    return job_id[len("search:route:"):].rsplit(":", 1)[0]


def _leads(rid):
    k = f"{ids.research_prefix(rid)}/leads.json"
    return store.read_json(k)["leads"] if store.exists(k) else []


def _drafts(rid, actor):
    """(to review [(draft key, open problems)], ready to publish [draft key])."""
    to_review, ready = [], []
    seen_lineage: dict = {}   # drafts share their records' and pages' lineage: read each once
    ctx = placing.context(rid)   # the published names and crag folders: read once for every draft
    for k in normalise.draft_keys(rid):
        crag, route = k.rsplit("/", 2)[1], k.rsplit("/", 1)[1][:-5]
        rk = publish.record_key(rid, crag, route)
        dec_version = review.load_decisions(rid, crag, route)["version"]
        if dec_version and store.exists(rk) and any(
                x.endswith(f".decisions-v{dec_version}.json") and "/draft/" in x
                for x in store.read_json(rk).get("derived_from", [])):
            continue  # published with the decisions as they stand
        try:
            _rec, problems, natives, _dec = publish.build(actor, rid, crag, route, ctx=ctx)
        except Exception as e:  # a broken draft is itself something to look at
            to_review.append((k, [f"cannot build: {type(e).__name__}: {e}"]))
            continue
        ungated = any(lineage.ungated(x, seen_lineage) for x in [k] + natives)
        if problems:
            to_review.append((k, [p["problem"] for p in problems]))
            same = [{"draft": k, "existing": p["records"][0], "name": p["existing"]["name"], "answer": (p.get("answer") or {}).get("answer")}
                    for p in problems if p["target"] == "same_name"]
            ctx.setdefault("same_name", []).extend(same)
        else:
            ready.append((k, ungated))
    return to_review, ready, ctx.get("same_name", [])


@action("inbox.list", stage="inbox",
        summary="Everything waiting for a human in one research (leads, permissions, search budget, matches, drafts, publishing) and what is running or paused",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def inbox(actor, research_id):
    return _inbox(actor, research_id)


def _shared() -> dict:
    """The queues every research shares (they belong to no place)."""
    from research import evaldisputes, training, vocabulary
    try:
        gold = training.waiting_gold()
    except Exception:   # a broken gold file must not take the inbox down
        gold = []
    return {"words": vocabulary.waiting(), "cases": evaldisputes.waiting(), "gold": gold}


def _inbox(actor, research_id, shared: dict | None = None):
    rid = research_id
    p = ids.research_prefix(rid)
    shared = shared or _shared()
    if not store.exists(f"{p}/brief.json"):
        raise LookupError(f"no research {rid!r}")
    items = []
    leads = _leads(rid)

    book_leads = [x for x in leads if x["kind"] == "book_to_buy" and x["state"] in ("found", "approved")]
    book_ids = {x["id"] for x in book_leads}   # a book is counted once, under books, never under leads or sites
    found_l = [x for x in leads if x["state"] == "found" and x.get("url") and x["permission"]["status"] == "allowed"
               and x["id"] not in book_ids]
    if found_l:
        items.append(_item("survey", "leads_to_approve", "Web pages found for this place: approve the ones worth reading",
                           [x["id"] for x in found_l],
                           "Approving a page lets the app download it and read it for routes and facts. Parking it keeps it for later; rejecting it drops it.",
                           "leads.approve (or leads.park / leads.reject)", {"details": _lead_details(found_l)}))
    ask_l = [x for x in leads if x["state"] in ("found", "parked") and x["permission"]["status"] == "ask_first"
             and x["id"] not in book_ids]
    if ask_l:
        contacts = sorted({x["permission"].get("contact") for x in ask_l} - {None})
        items.append(_item("survey", "permission_to_record", "Sites that want to be asked before the app reads them",
                           [x["id"] for x in ask_l],
                           "Ask the site for permission, then record it with the approval. Until you do, the app will not download these pages.",
                           "leads.approve permission=... (after asking the site)",
                           {"contacts": contacts[:SHOW], "who": "human", "details": _lead_details(ask_l)}))  # recording a permission is human only
    if book_leads:
        items.append(_item("survey", "books_to_buy", "Guidebooks to buy", [x["id"] for x in book_leads],
                           "Once you own a guidebook, photograph or scan the pages and add them, and the app checks the climbing against it.",
                           "input.add (once you have it)",
                           {"details": [{"id": x["id"], "title": x.get("title"), "url": x.get("url"), "site": _site(x.get("url")),
                                         "isbn": x.get("isbn")} for x in book_leads[:SHOW]]}))

    unread = survey.unread_sites(actor, rid)["sites"]
    if unread:   # informational: blocks nothing, but a person can search these sites by hand
        items.append(_item("survey", "sites_by_hand", "Sites the app cannot read: look at them yourself",
                           [s["site"] for s in unread],
                           "Search these sites yourself and add what you find as a link, a note or a file. Otherwise their information is missing from this research.",
                           "leads.add (or attach a file)",
                           {"blocks": False, "sites": [{k: s[k] for k in ("site", "why")} for s in unread[:SHOW]]}))

    waiting_names = [x["id"] for x in names.list_(actor, rid)["proposals"] if not x["decision"]]
    if waiting_names:
        wn = [x for x in names.list_(actor, rid)["proposals"] if not x["decision"]]
        items.append(_item("roster", "names_to_decide", "Other names and missing routes to accept or reject", waiting_names,
                           "Accepting a name adds it to the route (or adds the missing route to the list), and the app then searches for the route under that name too.",
                           "names.decide",
                           {"details": [{"id": x["id"], "kind": x["kind"], "name": x["name"], "route": x.get("route"),
                                         "crag": x.get("crag"), "sites": x.get("sites")} for x in wn[:SHOW]]}))

    from research.stages import roster
    rkey = f"{ids.research_prefix(rid)}/roster.json"
    same = roster.same_name_waiting(rid, store.read_json(rkey)) if store.exists(rkey) else []
    if same:
        items.append(_item("roster", "same_name_routes", "Routes of the same name: one route or two?", [x["old"] for x in same],
                           "Joining puts both records on one route, so it is searched and curated once.",
                           "roster.join", {"details": same[:SHOW]}))

    ms = capture.manifests(rid)   # read once: three helpers below need them
    browser = capture.browser_pages(rid, ms)
    if browser:   # informational: blocks nothing; a later deployment fetches them with a headless browser
        items.append(_item("capture", "needs_browser", "Pages the app could not read because they are drawn by a script",
                           [b["capture_id"] for b in browser],
                           "Nothing to do now. These pages are saved but not read. A later version of the app will open them in a real browser.",
                           "capture.status (nothing to do yet)",
                           {"blocks": False, "domains": capture.browser_domains(rid, ms),
                            "pages": [{k: b[k] for k in ("capture_id", "url", "reason")} for b in browser[:SHOW]]}))

    q = capture._load_queue(rid)
    done = {j["id"] for j in q["jobs"] if j["state"] != "pending"}
    searches = [j["id"] for j in capture._wanted_jobs(rid, searches=True)
                if j["kind"] == "search" and j["id"] not in done]
    if searches:
        from research.stages import routesearch
        route_jobs = {j: _route_of_search_job(j) for j in searches}
        covered = [j for j, r in route_jobs.items() if r and routesearch._searched(rid, r)]
        rest = len(searches) - len(covered)
        partial = [j for j, r in route_jobs.items() if r and j not in covered
                   and store.exists(f"{routesearch._base(rid, r)}/result.json")]   # searched, but only in part
        said = (f"{len(searches)} web searches are waiting for your go-ahead, {len(covered)} of them for routes the route search already covered "
                f"and {rest} for something else (whole crags, or routes not yet searched). ") if covered else \
               f"{len(searches)} web searches are waiting for your go-ahead. "
        if partial:
            said += (f"{len(partial)} of them are for routes the route search ran only in part (it could not use its index), "
                     "so some of those may repeat it. ")
        items.append(_item("capture", "search_budget", "Web searches waiting for your go-ahead (they use the search allowance)", searches,
                           said + "Confirming runs them and adds the pages they find as leads for you to approve.",
                           "capture.plan, then capture.run search=true",
                           {"covered_by_route_search": len(covered), "remaining": rest, "partly_covered": len(partial)}))

    groups = [store.read_json(k) for k in match._current(rid)]
    proposed = [g["id"] for g in groups if g["state"] == "proposed"]
    if proposed:
        items.append(_item("match", "matches_to_confirm", "Proposed matches to confirm or reject", proposed,
                           "Confirming a match tells the app these records describe the same route, so it can write a draft of the route from them. Rejecting it keeps them apart.",
                           "match.confirm (or match.reject)"))
    recheck = [g["id"] for g in groups if g["state"] == "needs_recheck"]
    if recheck:
        items.append(_item("match", "matches_to_recheck", "Confirmed matches whose pages were read again and now say something different", recheck,
                           "Look at the changed pages and confirm the match again, map it by hand, or reject it. Until then the app does not update the route's draft.", "match.confirm (or match.map / match.reject)"))
    mapping = [g["id"] for g in groups if g["state"] == "needs_mapping"]
    if mapping:
        items.append(_item("match", "records_to_map", "Records the matching agent could not settle: match them by hand", mapping,
                           "Say which route each record belongs to (or that it belongs to none). Then the app can write a draft of that route.", "match.map (or match.confirm / match.reject)"))

    from research.stages import audit
    found = audit.findings(rid)
    if found:
        items.append(_item("audit", "audit_findings", "Citation audit findings: quotes that may not support their value",
                           [f"{f['record']}#{f['field']}" for f in found],
                           "A checker doubts that the quoted text supports these values. Look at each one and keep it, change it, or read the page again.", "review.decide (or re-extract the page)",
                           {"verdicts": {v: sum(1 for f in found if f["verdict"] == v)
                                         for v in sorted({f["verdict"] for f in found})}, "who": "human"}))

    from research.stages import labels
    for r in labels.open_requests(rid):   # one item per domain: asks for labels, blocks nothing
        items.append(_item("extract", "label_request", r["title"], [r["domain"]],
                           f"Label some pages from {r['domain']} so the app can measure how well it reads that site ({r['records']} records here come from it and are not yet checked)",
                           "labels.sample (command line)",
                           {"who": "human", "domain": r["domain"], "records": r["records"], "source_kind": r.get("kind"),
                            "command": r["command"], "blocks": False}))

    words = shared["words"]
    if words:   # the same in every research: the vocabulary is shared. Blocks nothing here.
        items.append(_item("rules", "vocabulary_to_approve", "Proposed climbing words to approve", words,
                           "Approving a word adds it to the climbing dictionary and the public vocabulary page. This list is the same in every research.",
                           "vocabulary.decide", {"blocks": False}))

    cases = shared["cases"]
    if cases:   # shared too: an agent's gate stays closed until a person has judged these
        # the keys name held-back routes: the inbox, which agents read too, lists only the agent of each case
        cases = [k.split("|", 1)[0] for k in cases]
        items.append(_item("rules", "test_answers_to_judge", "Test answers only a person can judge", cases,
                           "Say whether each answer was right. Until you do, it counts against the reading agent that gave it, and that agent stays held back. This list is the same in every research.",
                           "disputes.decide", {"blocks": False}))

    from research import training
    gold = shared["gold"]
    if gold:    # shared too: pages a person labels so the agents have known answers. Blocks nothing here.
        items.append(_item("agents", "gold_to_label", "Pages to label so the agents have known answers", gold,
                           "Labelling a page gives the reading agents a known right answer to be tested against. This is work on the agents' test sets, not on this place (see the Agents screen).",
                           "training.facts_save (and the other gold queues on the Agents screen)",
                           {"blocks": False, "scope": EVERYWHERE, "queues": {q: sum(1 for x in gold if x.startswith(q + ":")) for q in training.GOLD_QUEUES}}))

    to_review, ready, same = _drafts(rid, actor)
    crag_q = placing.questions(rid)
    if crag_q["unplaced"]:
        items.append(_item("review", "crags_to_place", "Routes no source places at a crag: pick the crag",
                           [x["key"] for x in crag_q["unplaced"]],
                           "No source states the crag of these routes in a way the app could match. Pick the crag from the list, or mark it not known with a note. Until you do, the route is not published.",
                           "review.place_crag", {"details": [{k: x[k] for k in ("key", "route", "name", "sites")} for x in crag_q["unplaced"][:SHOW]]}))
    if crag_q["twins"]:
        items.append(_item("review", "crag_twins", "Crag folders with nearly the same name: one crag or two?",
                           [t["id"] for t in crag_q["twins"]],
                           "Say whether each pair is one crag. If it is, pick the name to publish under and the routes of both go there. Until you answer, their routes are not published.",
                           "review.same_crag", {"details": crag_q["twins"][:SHOW]}))
    if same:
        items.append(_item("publish", "same_names", "Routes with the same name as a published route",
                           [f"{x['draft']}|{x['existing']}" for x in same],
                           "A published route already has this name. Say whether it is the same route (then merge them in Match) or a different route with the same name, with a note. Until you answer, the route is not published.",
                           "publish.same_name", {"details": same[:SHOW]}))
    if to_review:
        items.append(_item("review", "drafts_to_review", "Drafts with open decisions", [k for k, _ in to_review],
                           "Settle each open question on the draft. Then the route can be published.", "review.decide",
                           {"open": {k: probs[:5] for k, probs in to_review[:SHOW]}}))
    if ready:
        items.append(_item("publish", "routes_to_publish", "Routes ready to publish", [k for k, _ in ready],
                           "Publishing saves the route as a finished record that the trip planner reads.", "publish.route",
                           {"need_accept_ungated": [k for k, u in ready if u][:SHOW]}))
    items += _out_of_date(rid)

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
            "total": sum(i["count"] for i in items),
            "waiting_here": sum(i["count"] for i in items if i["scope"] == HERE), "activity": activity}


def _out_of_date(rid) -> list[dict]:
    """Marks, never blockers (Michel 2026-12-12, "Mark both"): decisions whose basis changed,
    published routes whose basis changed, and published routes whose draft moved or is gone."""
    from research.stages import outofdate
    w = outofdate.waiting(rid)
    out = []
    if w["drafts"]:
        out.append(_item("review", "decisions_out_of_date", "Review decisions out of date", [x["draft"] for x in w["drafts"]],
                         "What these decisions were made on changed: a source changed or left, a new source came, or the match "
                         "behind the draft changed. Look again, then confirm each decision or change it. Nothing changes by itself.",
                         "review.decide op=reconfirm (or decide again)", {"blocks": False, "details": w["drafts"][:SHOW]}))
    if w["out_of_date"]:
        out.append(_item("publish", "published_out_of_date", "Published routes out of date", [x["key"] for x in w["out_of_date"]],
                         "What these published routes were built on changed after publishing. Look again and publish a new "
                         "version. Until then they stay as published, marked out of date.",
                         "publish.route", {"blocks": False, "details": w["out_of_date"][:SHOW]}))
    if w["left_behind"]:
        out.append(_item("publish", "published_left_behind", "Published routes left behind", [x["key"] for x in w["left_behind"]],
                         "The draft of each of these published routes moved to another crag or key, or is gone. Look again and "
                         "publish the route where it lives now. Nothing is deleted.",
                         "publish.route", {"blocks": False, "details": w["left_behind"][:SHOW]}))
    return out


@action("inbox.counts", stage="inbox",
        summary="For every research in the list (or the ones named), how many kinds of decision wait for a human: one call for the home screen instead of one inbox.list each (read only)",
        params={"type": "object", "additionalProperties": False,
                "properties": {"research_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 200}}})
def counts(actor, research_ids=None):
    from research.stages import brief
    rids = research_ids if research_ids is not None else [r["research_id"] for r in brief.list_research(actor)["research"]]
    shared = _shared()     # the same for every research: worked out once
    out = {}
    for rid in rids:
        try:
            ib = _inbox(actor, rid, shared)
        except Exception as e:   # one broken research must not hide the others' counts
            out[rid] = {"error": f"{type(e).__name__}: {e}"}
            continue
        w = ib["waiting_for_human"]
        out[rid] = {"kinds_here": sum(1 for i in w if i["scope"] != EVERYWHERE),
                    "kinds_blocking": sum(1 for i in w if i.get("blocks") is not False),
                    "waiting_here": ib["waiting_here"]}
    return {"counts": out}


# what the inbox and the stage strip read: the research's own folder, its published records,
# and the folders of the queues every research shares
SHARED_PREFIXES = ("_gold", "_vocabulary", "_evals", "_settings", "_proposals", "_reviews")


@action("inbox.stamp", stage="inbox",
        summary="A short text that changes when files of this research (or the shared queues) change: the screens ask it to know when to read the inbox again. A hint only (read only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {"research_id": {"type": "string"}}})
def stamp(actor, research_id):
    country, region, _ = research_id.split("/")
    return {"research_id": research_id,
            "stamp": store.tree_stamp([ids.research_prefix(research_id), f"record/{country}/{region}", *SHARED_PREFIXES])}

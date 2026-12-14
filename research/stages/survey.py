"""Stage 2, Survey: a brief -> leads (sources to capture), with permission and rights.

Actions: survey.run, leads.list, leads.add, input.add, leads.approve, leads.park,
leads.reject. Leads live in research/<id>/leads.json (schema "leads").

States: found -> approved | parked | rejected; "captured" and "failed" are set by
Capture. Rules:
- default databases are added approved;
- a blocked lead can never be approved;
- an ask_first lead starts parked and can only be parked or rejected until a human
  records permission (leads.approve permission="..."), which makes it allowed;
- re-running the survey never changes an existing lead's state.
Every state change goes through dispatch, so log.jsonl holds it with the actor.

Search goes through research.search (recorded captures); the survey agent
(research/agents/survey/) judges what each result is and its language. Module
attribute AGENT_CALL replaces the `claude` call in tests.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
from pathlib import Path

from research import search
from research.core import agents, gate, ids, lineage, progress, store
from research.core.actions import PermissionDenied, action, require_human
from research.core.schemas import validate

AGENT_CALL = None  # None = the claude command

# The searches of one survey, per language. Each lens is one search; {names} is the place's
# names joined with OR. Widened on 2026-12-05 after Michel's look at Tre Cime ("it is
# missing sources and books, also no research to the social"): the first survey asked one
# generic question per topic, found one video and folded two books of one shop into one lead.
#   sources   crags, topos, reports, clubs, forums, access
#   books     guidebooks, publishers (the guidebook publishers of that language, by name), old_guides
#   social    social (video), youtube, instagram, facebook, reddit: a search engine's results
#             for that platform. Nothing is fetched from a platform that needs a login or
#             forbids it (site_permissions.json): the result itself is the lead.
_WORDS = {
    "it": {"climb": "arrampicata", "crags": "arrampicata vie relazione", "topos": "arrampicata schizzo tracciato via topo",
           "reports": "relazione salita via alpinismo", "clubs": "guide alpine OR CAI relazioni vie",
           "forums": "arrampicata forum", "access": "arrampicata chiusura divieto frana",
           "guidebooks": "guida arrampicata libro", "old_guides": "guida alpinistica monti d'Italia vie storiche",
           "publishers": "guida arrampicata Versante Sud OR Idea Montagna OR Tabacco OR \"Guida dei Monti d'Italia\"",
           "social": "arrampicata video"},
    "de": {"climb": "Klettern", "crags": "Klettern Route Topo Beschreibung", "topos": "Klettern Topo Routenskizze Anstiegsblatt",
           "reports": "Tourenbericht Klettertour", "clubs": "Bergführer OR Alpenverein Kletterrouten",
           "forums": "Klettern Forum Tourenbericht", "access": "Klettern Sperrung Felssturz",
           "guidebooks": "Kletterführer", "old_guides": "Alpenvereinsführer Kletterführer Auflage",
           "publishers": "Kletterführer Panico OR Rother OR Lobo OR Alpinverlag OR Versante Sud",
           "social": "Klettern Video"},
    "fr": {"climb": "escalade", "crags": "escalade voies topo", "topos": "escalade topo croquis tracé voie",
           "reports": "récit sortie grande voie compte rendu", "clubs": "bureau des guides OR club alpin voies escalade",
           "forums": "escalade forum", "access": "escalade interdiction fermeture éboulement",
           "guidebooks": "topo guide escalade livre", "old_guides": "topo guide alpinisme ancien édition",
           "publishers": "topo escalade Glénat OR Olizane OR Vamos OR FFME OR \"JMEditions\"",
           "social": "escalade vidéo"},
    "es": {"climb": "escalada", "crags": "escalada vías croquis reseña", "topos": "escalada croquis reseña vía trazado",
           "reports": "reseña ascensión vía larga actividad", "clubs": "guías de montaña OR club alpino vías escalada",
           "forums": "escalada foro", "access": "escalada prohibido cierre regulación",
           "guidebooks": "guía escalada libro", "old_guides": "guía de escalada edición antigua",
           "publishers": "guía escalada Desnivel OR Supercrack OR \"Ediciones Sua\" OR Rockfax",
           "social": "escalada vídeo"},
    "en": {"climb": "climbing", "crags": "rock climbing routes topo", "topos": "climbing topo route line diagram",
           "reports": "climbing trip report", "clubs": "mountain guides OR alpine club climbing routes",
           "forums": "climbing forum trip report", "access": "climbing access closure rockfall",
           "guidebooks": "climbing guidebook", "old_guides": "climbing guide book out of print edition",
           "publishers": "climbing guidebook Rockfax OR Cicerone OR \"Alpine Club\" OR \"Versante Sud\" OR Vertebrate",
           "social": "climbing video"},
}
PLATFORMS = {"youtube": "youtube.com", "instagram": "instagram.com", "facebook": "facebook.com", "reddit": "reddit.com"}
# Two more once the research has a roster: the same questions asked with the names of its
# biggest crags ({crags}) instead of the place. The place name alone brings back holiday
# and hiking videos (Tre Cime, 2026-12-05: 22 of 30 YouTube results); a tower's own name
# brings back the climbs on it.
LENS_GROUPS = {"sources": ("crags", "topos", "reports", "clubs", "forums", "access", "reports_crags"),
               "books": ("guidebooks", "publishers", "old_guides"),
               "social": ("social", *PLATFORMS, "youtube_crags")}
MAX_CRAG_NAMES = 4
# Reddit through its public archive (Arctic Shift), allowed by Michel on 2026-12-06 ("public
# archives and search are fine"): the climbing subreddits, asked for threads whose title
# holds a name of the place or of one of its biggest crags.
SUBREDDITS = ("climbing", "alpinism", "tradclimbing", "Mountaineering")
REDDIT_MAX_TERMS = 3
LENS_ORDER = tuple(x for g in LENS_GROUPS.values() for x in g)


def _lenses(words: dict) -> dict:
    out = {k: "{names} " + words[k] for k in LENS_ORDER if k in words}
    out.update({k: f"site:{site} {{names}} {words['climb']}" for k, site in PLATFORMS.items()})
    out["reports_crags"] = "{crags} " + words["reports"]
    out["youtube_crags"] = "site:youtube.com {crags} " + words["climb"]
    return {k: out[k] for k in LENS_ORDER}


LENSES = {lang: _lenses(w) for lang, w in _WORDS.items()}
JUDGE_CHUNK = 40      # search results the survey agent judges in one call
URL_KINDS = ("database", "website", "social", "search_result")
OPEN = ("found", "approved", "parked", "rejected", "failed")
MAX_ALSO = 8


# --- leads file --------------------------------------------------------------

def _key(rid: str) -> str:
    return f"{ids.research_prefix(rid)}/leads.json"


def _brief(rid: str) -> dict:
    k = f"{ids.research_prefix(rid)}/brief.json"
    if not store.exists(k):
        raise LookupError(f"no research {rid!r}")
    return store.read_json(k)


def _load(rid: str) -> dict:
    _brief(rid)
    return store.read_json(_key(rid)) if store.exists(_key(rid)) else {"research_id": rid, "leads": []}


def _save(doc: dict, actor: dict, run: str | None = None, gate_: str | None = None) -> None:
    rid = doc["research_id"]
    run = run or (doc.get("lineage") or {}).get("run") or lineage.start_run(rid, "survey", actor, {"for": "leads"})
    body = {k: v for k, v in doc.items() if k != "lineage"}
    validate("leads", {**body, "lineage": lineage.envelope(research_id=rid, run=run, stage="survey", actor=actor,
                                                           gate=gate_)})
    lineage.write_json(_key(rid), body, research_id=rid, run=run, stage="survey", actor=actor, gate=gate_)


def _find(doc: dict, lead_id: str) -> dict:
    for lead in doc["leads"]:
        if lead["id"] == lead_id:
            return lead
    raise LookupError(f"no lead {lead_id!r}")


def lead_id(url: str | None = None, title: str = "", prefix: str = "L") -> str:
    basis = ids.normalise_url(url) if url else ids.slug(title)
    return f"{prefix}-{hashlib.sha1(basis.encode()).hexdigest()[:12]}"


def _defaults() -> list[dict]:
    return json.loads(search.PERMISSIONS_FILE.read_text())["default_databases"]


def new_lead(*, kind, title, url, language, actor, run=None, found_via=None, route=None,
             isbn=None, notes="", rights=None) -> dict:
    """A lead with its permission looked up. ask_first starts parked."""
    if url:
        p = search.site_permission(url)
        perm = {"status": p["status"], "basis": p["basis"], "contact": p.get("contact")}
        if p.get("social") and kind in URL_KINDS:
            kind = "social"
        rights = rights or p["rights"]
    else:
        perm = {"status": "allowed", "basis": "no web address: nothing is fetched", "contact": None}
        rights = rights or "copyrighted"
    lead = {"id": lead_id(url, title, "B" if kind.startswith("book") else "L"), "kind": kind,
            "title": title, "url": url, "language": language, "permission": perm, "rights": rights,
            "state": "parked" if perm["status"] == "ask_first" else "found",
            "state_reason": f"ask first: {perm['basis']}" if perm["status"] == "ask_first" else None,
            "found_by": dict(actor), "found_in_run": run, "found_via": found_via,
            "default_database": False, "route": route, "isbn": isbn, "notes": notes or ""}
    validate("lead", lead)
    return lead


_BOOK_NOISE = ("jetzt kaufen", "buy now", "acquista", "acheter", "comprar", "guidebook", "climbing guide", "kletterfuhrer",
               "guida", "topo", "guide", "book", "libro", "buch", "livre")


def _book_key(title: str) -> str:
    """A book's title without the shop's words, so the same book in two shops is one lead."""
    t = ids.slug(title.split("|")[0])
    for w in _BOOK_NOISE:
        t = t.replace(ids.slug(w), " ")
    return "-".join(x for x in t.replace("-", " ").split() if x)


def merge(doc: dict, lead: dict, *, by_domain: bool = True) -> str:
    """Add lead unless it is already there. Returns "new", "same" or "merged" (the URL
    noted on the existing lead of the same site). Existing leads keep their state."""
    url = lead.get("url")
    for old in doc["leads"]:
        if old["id"] == lead["id"] or (url and old.get("url") and ids.normalise_url(old["url"]) == ids.normalise_url(url)):
            return "same"
        if lead.get("isbn") and old.get("isbn") == lead["isbn"]:
            return "same"
    if lead["kind"].startswith("book"):   # one lead per BOOK: a shop sells many, and many shops sell one
        key = _book_key(lead["title"])
        for old in doc["leads"]:
            if old["kind"].startswith("book") and _book_key(old["title"]) == key:
                line = f"also: {url}" if url else ""
                notes = old.get("notes") or ""
                if line and line not in notes and notes.count("also: ") < MAX_ALSO:
                    old["notes"] = (notes + "\n" + line).strip()
                if lead.get("isbn") and not old.get("isbn"):
                    old["isbn"] = lead["isbn"]
                return "merged"
        doc["leads"].append(lead)
        return "new"
    if url and by_domain and lead["kind"] != "social":
        dom = search.domain_of(url)
        for old in doc["leads"]:
            if old.get("url") and old["kind"] != "social" and search.domain_of(old["url"]) == dom:
                line = f"also: {url}"
                notes = old.get("notes") or ""
                if line not in notes and notes.count("also: ") < MAX_ALSO:
                    old["notes"] = (notes + "\n" + line).strip()
                return "merged"
    doc["leads"].append(lead)
    return "new"


def covers(d: dict, country_code, region) -> bool:
    """Whether a standard database is one for this place: its countries, and inside a country
    its regions when the table names them (the Irish wiki: all of Ireland, and of the United
    Kingdom only Northern Ireland)."""
    cc = (country_code or "").lower()
    if d.get("countries") and cc not in d["countries"]:
        return False
    regions = (d.get("regions") or {}).get(cc)
    return not regions or any(r in (region or "").lower() for r in regions)


def add_defaults(doc: dict, brief: dict, actor: dict, run: str | None) -> int:
    n = 0
    for d in _defaults():
        if not covers(d, brief["place"].get("country_code"), brief["place"].get("region")):
            continue
        lead = new_lead(kind="database", title=d["title"], url=d["url"], language="en", actor=actor,
                        run=run, found_via={"backend": "default", "query": None, "lang": None, "capture": None})
        lead["default_database"] = True
        if lead["permission"]["status"] != "blocked":
            lead["state"], lead["state_reason"] = "approved", "default database"
        n += merge(doc, lead, by_domain=False) == "new"
    return n


def _counts(leads: list[dict]) -> dict:
    out = {"by_kind": {}, "by_permission": {}, "by_state": {}}
    for lead in leads:
        for k, v in (("by_kind", lead["kind"]), ("by_permission", lead["permission"]["status"]),
                     ("by_state", lead["state"])):
            out[k][v] = out[k].get(v, 0) + 1
    return out


# --- actions: list, add, input ----------------------------------------------

RID = {"research_id": {"type": "string"}}


@action("leads.list", stage="survey", summary="List a research's leads, optionally by state or kind",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID, "state": {"type": "string"}, "kind": {"type": "string"}}})
def list_leads(actor, research_id, state=None, kind=None):
    leads = [l for l in _load(research_id)["leads"]
             if (state is None or l["state"] == state) and (kind is None or l["kind"] == kind)]
    return {"research_id": research_id, "leads": leads, "counts": _counts(leads)}


# --- sites the app cannot read: shown to a person, who can look by hand -------------------
# Michel, 2026-12-10: a site the app may not or cannot read must stay in plain sight, with a
# way to search it by hand; what the person finds comes back as a link, a note or a file.
SITE_SEARCH = {  # the site's own search page, where one is known; else a web search of the site
    "youtube.com": "https://www.youtube.com/results?search_query={q}",
    "youtu.be": "https://www.youtube.com/results?search_query={q}",
    "summitpost.org": "https://www.summitpost.org/object_list.php?search_in=name_only&search_text={q}",
    "ukclimbing.com": "https://www.ukclimbing.com/logbook/search/?name={q}",
    "thecrag.com": "https://www.thecrag.com/en/climbing/world/search?S={q}",
    "27crags.com": "https://27crags.com/site/search?qs={q}",
    "reddit.com": "https://www.reddit.com/search/?q={q}",
}
BROWSER_DATABASES = {"ukc": "ukclimbing.com", "thecrag": "thecrag.com"}


def _site(url: str) -> str:
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _short_place(place: str) -> str:
    """The place's short name: the part before the first comma ("Fair Head, Northern Ireland" -> "Fair Head")."""
    return (place or "").split(",", 1)[0].strip() or (place or "")


def _look_links(site: str, place: str) -> list[dict]:
    from urllib.parse import quote_plus
    place = _short_place(place)
    q = quote_plus(place)
    base = next((v for k, v in SITE_SEARCH.items() if site == k or site.endswith("." + k)), None)
    out = [{"label": "open the site", "url": f"https://{site}/"}]
    if base:
        out.append({"label": "search the site", "url": base.format(q=q)})
    out.append({"label": "web search of the site", "url": f"https://www.google.com/search?q={quote_plus('site:' + site + ' ' + place)}"})
    return out


@action("leads.unread", stage="survey",
        summary="Sites the app cannot read for this research (blocked by policy, refused the request, or a database read only in a browser), each with why and links for a person to search it by hand",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": {**RID}})
def unread_sites(actor, research_id):
    rid = research_id
    brief = store.read_json(f"{ids.research_prefix(rid)}/brief.json")
    place = (brief.get("place") or {}).get("query") or (brief.get("place") or {}).get("name") or ""
    leads = _load(rid)["leads"]
    sites: dict[str, dict] = {}

    def add(site, why, detail, lead=None):
        s = sites.setdefault(site, {"site": site, "why": why, "detail": detail, "pages": [], "look": _look_links(site, place)})
        if lead:
            s["pages"].append({"lead_id": lead["id"], "title": lead["title"], "url": lead["url"], "kind": lead["kind"],
                               "route": lead.get("route")})

    for l in leads:
        if not l.get("url"):
            continue
        if l["permission"]["status"] == "blocked":
            add(_site(l["url"]), "blocked", l["permission"].get("basis") or "the site's terms or robots file forbid reading it", l)
        elif l["state"] == "failed":
            add(_site(l["url"]), "refused", l.get("state_reason") or "the request failed", l)
    rk = f"{ids.research_prefix(rid)}/roster.json"
    read = {s.get("source") for c in (store.read_json(rk)["crags"] if store.exists(rk) else [])
            for r in c.get("routes") or [] for s in r.get("sources") or []}
    for src, site in BROWSER_DATABASES.items():
        if src in read:
            continue
        on_site = [l for l in leads if l.get("url") and _site(l["url"]) == site and l["state"] != "rejected"]
        if not any(l.get("default_database") for l in on_site):
            continue
        known = [l for l in on_site if not l.get("default_database") and l["state"] in ("found", "approved", "parked", "failed")]
        n = len(known)
        detail = ("this site is read only in a browser and only when asked, so no routes from it are in this research's route list. "
                  + (f"The research already knows {n} page{'s' if n != 1 else ''} on it (found by searches); the app has not read "
                     f"{'it' if n == 1 else 'them'}. Open {'it' if n == 1 else 'them'} by hand and note what you find."
                     if n else "The research knows no page on it yet."))
        add(site, "not_read", detail)
        for l in known:
            add(site, "not_read", detail, l)
    order = {"not_read": 0, "refused": 1, "blocked": 2}
    out = sorted(sites.values(), key=lambda s: (order[s["why"]], -len(s["pages"]), s["site"]))
    return {"research_id": rid, "place": place, "sites": out,
            "counts": {w: sum(1 for s in out if s["why"] == w) for w in order}}


@action("leads.recheck_permissions", stage="survey",
        summary="Look up again the permission of leads not yet captured (after the site table changed); a lead parked only because its site asked to be asked first goes back to found",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": {**RID}})
def recheck_permissions(actor, research_id):
    doc = _load(research_id)
    changed = []
    for l in doc["leads"]:
        if not l.get("url") or l["state"] not in ("found", "parked"):
            continue
        p = search.site_permission(l["url"])
        if p["status"] == l["permission"]["status"]:
            continue
        was = l["permission"]["status"]
        l["permission"] = {"status": p["status"], "basis": p["basis"], "contact": p.get("contact")}
        l["rights"] = p["rights"] if was != "allowed" and p["status"] == "allowed" else l["rights"]
        if l["state"] == "parked" and was == "ask_first" and p["status"] == "allowed":
            l["state"], l["state_reason"] = "found", None
        elif p["status"] == "ask_first" and l["state"] == "found":
            l["state"], l["state_reason"] = "parked", f"ask first: {p['basis']}"
        changed.append({"id": l["id"], "was": was, "now": p["status"]})
    if changed:
        _save(doc, actor)
    return {"research_id": research_id, "changed": len(changed), "leads": changed[:50]}


@action("leads.add", stage="survey", summary="Add a lead by hand: a link, a book owned, a book to buy, or a note",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "kind", "title"],
                "properties": {**RID,
                               "kind": {"enum": ["database", "website", "social", "search_result",
                                                 "book_owned", "book_to_buy", "note"]},
                               "title": {"type": "string", "minLength": 1},
                               "url": {"type": "string"},
                               "language": {"type": "string", "pattern": "^[a-z]{2,3}$"},
                               "rights": {"enum": ["own", "open_licence", "permission_held", "copyrighted"]},
                               "isbn": {"type": "string"}, "notes": {"type": "string"},
                               "route": {"type": "string"},
                               "found_via": {"type": "object", "additionalProperties": False,
                                             "required": ["backend"],
                                             "description": "for a search result: the search that found it (backend, query, lang, capture, template); default: added by hand",
                                             "properties": {"backend": {"type": "string"},
                                                            "query": {"type": ["string", "null"]},
                                                            "lang": {"type": ["string", "null"]},
                                                            "capture": {"type": ["string", "null"]},
                                                            "template": {"type": ["string", "null"]}}}}})
def add_lead(actor, research_id, kind, title, url=None, language=None, rights=None, isbn=None,
             notes=None, route=None, found_via=None):
    doc = _load(research_id)
    language = language or _brief(research_id)["languages"][0]
    if kind in URL_KINDS and not url:
        raise ValueError(f"a {kind} lead needs a url")
    if kind == "note":
        if not notes:
            raise ValueError("a note needs notes=...")
        kind, url, rights = "upload", None, rights or "own"
    via = ({"query": None, "lang": None, "capture": None, **found_via} if found_via
           else {"backend": "manual", "query": None, "lang": None, "capture": None})
    lead = new_lead(kind=kind, title=title, url=url, language=language, actor=actor, found_via=via,
                    route=route, isbn=isbn, notes=notes or "", rights=rights)
    if kind == "upload":
        lead["id"] = lead_id(None, title + (notes or ""), "N")
    outcome = merge(doc, lead, by_domain=False)
    _save(doc, actor)
    return {"research_id": research_id, "outcome": outcome, "lead": lead if outcome == "new" else None}


@action("input.add", stage="survey", summary="Attach a local file (guidebook photo, PDF, sketch) as an upload with a rights label",
        params={"type": "object", "additionalProperties": False,
                "required": ["research_id", "path", "title", "rights"],
                "properties": {**RID, "path": {"type": "string", "minLength": 1},
                               "title": {"type": "string", "minLength": 1},
                               "rights": {"enum": ["own", "open_licence", "permission_held", "copyrighted"]},
                               "input_type": {"enum": ["pdf", "photo", "sketch"],
                                              "description": "default: from the file type (pdf or photo)"},
                               "language": {"type": "string", "pattern": "^[a-z]{2,3}$"},
                               "notes": {"type": "string"}, "route": {"type": "string"}}})
def add_input(actor, research_id, path, title, rights, input_type=None, language=None, notes=None, route=None):
    """One path for uploads: the capture stage stores the file (capture.capture_upload), this
    adds the lead of kind upload that points at it (state captured)."""
    from research.stages import capture
    p = Path(path).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"no file {path!r}")
    data = p.read_bytes()
    cid = hashlib.sha256(data).hexdigest()[:16]   # capture.capture_upload's capture id
    doc = _load(research_id)
    lid = f"U-{cid[:12]}"
    if any(l["id"] == lid for l in doc["leads"]):
        return {"research_id": research_id, "outcome": "same", "lead_id": lid}
    input_type = input_type or capture.upload_input_type(p.name, mimetypes.guess_type(p.name)[0])
    m = capture.capture_upload(research_id, actor, p.name, data, input_type, lead={"id": lid}, rights=rights,
                               content_type=mimetypes.guess_type(p.name)[0])
    run = m["lineage"]["run"]
    lead = {"id": lid, "kind": "upload", "title": title, "url": None,
            "language": language or _brief(research_id)["languages"][0],
            "permission": {"status": "allowed", "basis": f"uploaded by {actor['kind']}:{actor['name']}", "contact": None},
            "rights": rights, "state": "captured", "state_reason": None, "found_by": dict(actor),
            "found_in_run": run, "found_via": {"backend": "upload", "query": None, "lang": None, "capture": m["raw_key"]},
            "default_database": False, "route": route, "isbn": None, "notes": notes or ""}
    doc["leads"].append(lead)
    _save(doc, actor)
    return {"research_id": research_id, "outcome": "new", "lead": lead, "capture": m["raw_key"],
            "capture_id": cid, "text_status": m["text_status"]}


# --- actions: state changes --------------------------------------------------

def _transition(actor, research_id, lead_id_, to, reason):
    doc = _load(research_id)
    lead = _find(doc, lead_id_)
    if lead["state"] == to:
        return {"research_id": research_id, "lead": lead, "changed": False}
    if lead["state"] not in OPEN:
        raise ValueError(f"lead {lead_id_} is {lead['state']}; only Capture changes it now")
    before = lead["state"]
    lead["state"], lead["state_reason"] = to, reason
    _save(doc, actor)
    return {"research_id": research_id, "lead": lead, "changed": True, "from": before}


@action("leads.approve", stage="survey", summary="Approve a lead for capture; a human may record a site's permission here",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "lead_id"],
                "properties": {**RID, "lead_id": {"type": "string"},
                               "permission": {"type": "string", "minLength": 3,
                                              "description": "human only: the permission received (who, when, terms)"},
                               "contact": {"type": "string"},
                               "rights": {"enum": ["own", "open_licence", "permission_held", "copyrighted"]}}})
def approve(actor, research_id, lead_id, permission=None, contact=None, rights=None):
    doc = _load(research_id)
    lead = _find(doc, lead_id)
    status = lead["permission"]["status"]
    if status == "blocked":
        raise PermissionDenied(f"lead {lead_id} is blocked ({lead['permission']['basis']}); it cannot be approved")
    if permission is not None:
        require_human(actor, "recording a site permission")
        lead["permission"] = {"status": "allowed",
                              "basis": f"permission recorded by {actor['name']} on {lineage.now()[:10]}: {permission}",
                              "contact": contact or lead["permission"].get("contact")}
        if rights:
            lead["rights"] = rights
        _save(doc, actor)
    elif status == "ask_first":
        raise PermissionDenied(f"lead {lead_id} is ask first ({lead['permission']['basis']}): "
                               "park or reject it, or a human approves it with permission=...")
    return _transition(actor, research_id, lead_id, "approved", None)


@action("leads.park", stage="survey", summary="Park a lead (keep it, do not capture yet)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "lead_id"],
                "properties": {**RID, "lead_id": {"type": "string"}, "reason": {"type": "string"}}})
def park(actor, research_id, lead_id, reason=None):
    return _transition(actor, research_id, lead_id, "parked", reason)


@action("leads.reject", stage="survey", summary="Reject a lead",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "lead_id"],
                "properties": {**RID, "lead_id": {"type": "string"}, "reason": {"type": "string"}}})
def reject(actor, research_id, lead_id, reason=None):
    return _transition(actor, research_id, lead_id, "rejected", reason)


# --- survey.run --------------------------------------------------------------

def place_names(brief: dict) -> list[str]:
    p = brief["place"]
    names = [n.strip() for n in (p.get("name") or "").split(" - ") if n.strip()]
    if p.get("query") and p["query"] not in names:
        names.insert(0, p["query"])
    return list(dict.fromkeys(names)) or [p["query"]]


def reddit_queries(names: list[str], crags: list[str]) -> list[str]:
    """The archive questions of one survey: "r/<subreddit> <title words>", for each name
    of the place (a thread is titled in one language: "Tre Cime di Lavaredo" or "Drei
    Zinnen") and then its biggest crags, REDDIT_MAX_TERMS names in all, in each subreddit."""
    terms = list(dict.fromkeys(list(names) + list(crags)))[:REDDIT_MAX_TERMS]
    return [f"r/{sub} {t}" for t in terms for sub in SUBREDDITS]


def crag_names(research_id: str) -> list[str]:
    """The roster's biggest crags by their own short name ("Tre Cime di Lavaredo - Cima
    Ovest" -> "Cima Ovest"), most routes first. Empty before the roster is built."""
    k = f"{ids.research_prefix(research_id)}/roster.json"
    if not store.exists(k):
        return []
    def size(c):   # the roster holds each crag's routes as a list
        r = c.get("routes") or 0
        return len(r) if isinstance(r, list) else r
    crags = sorted(store.read_json(k).get("crags") or [], key=lambda c: -size(c))
    out = []
    for c in crags:
        n = (c.get("name") or "").split(" - ")[-1].strip()
        if n and size(c) and n.lower() not in {x.lower() for x in out}:
            out.append(n)
    return out[:MAX_CRAG_NAMES]


@action("survey.run", stage="survey", summary="Search for leads in each language, judge them with the survey agent, merge into leads.json",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**RID,
                               "backend": {"type": "string", "description": "search backend: agent (default) or serpapi"},
                               "languages": {"type": "array", "items": {"type": "string", "pattern": "^[a-z]{2,3}$"}},
                               "lenses": {"type": "array", "items": {"enum": list(LENS_ORDER) + list(LENS_GROUPS)},
                                          "description": "which searches to run (default all): a lens, or a group: sources, books, social"},
                               "num": {"type": "integer", "minimum": 1, "maximum": 20},
                               "max_extra_searches": {"type": "integer", "minimum": 0, "maximum": 20},
                               "ungated": {"type": "boolean", "description": "run although the survey agent has not passed its test-split eval; output is stamped gate=ungated"}}})
def run_survey(actor, research_id, backend="agent", languages=None, lenses=None, num=8, max_extra_searches=3,
               ungated=False):
    try:
        return _run_survey(actor, research_id, backend, languages, lenses, num, max_extra_searches, ungated)
    finally:
        progress.clear(research_id, "survey")     # what it was doing is shown only while it runs


def _run_survey(actor, research_id, backend, languages, lenses, num, max_extra_searches, ungated):
    brief = _brief(research_id)
    if backend not in search.BACKENDS:
        raise ValueError(f"unknown search backend {backend!r} (have: {', '.join(search.BACKENDS)})")
    g = gate.check("survey", ungated)
    langs = list(dict.fromkeys(languages or brief["languages"]))
    names = place_names(brief)
    run = lineage.start_run(research_id, "survey", actor,
                            {"backend": backend, "languages": langs, "lenses": lenses, "num": num, "gate": g})
    progress.say(research_id, "survey", "Starting: adding the standard sources")
    doc = _load(research_id)
    defaults = add_defaults(doc, brief, actor, run)
    name_q = " OR ".join(f'"{n}"' for n in names)
    wanted = {x for l in (lenses or []) for x in LENS_GROUPS.get(l, (l,))}
    crag_q = " OR ".join(f'"{n}"' for n in crag_names(research_id))

    searches, refusals, judged_all, errors = [], [], [], []
    tally = {"new": 0, "same": 0, "merged": 0, "junk": 0}
    where = lambda lang: f"{lang}, language {langs.index(lang) + 1} of {len(langs)}"  # noqa: E731
    for lang in langs:
        results, seen = [], set()
        progress.say(research_id, "survey", f"Searching the web ({where(lang)})", detail=f"{len(searches)} searches done")
        for lens, tmpl in LENSES.get(lang, LENSES["en"]).items():
            if wanted and lens not in wanted:
                continue
            if "{crags}" in tmpl and not crag_q:
                continue          # no roster yet: nothing to name
            if lens == "reddit":
                # Reddit refuses crawlers and a web search for site:reddit.com brings back
                # other sites. Its public archive answers by subreddit and title, so the
                # questions are asked there, once (not once per language).
                if lang != langs[0]:
                    continue
                asks = [(q, "arctic") for q in reddit_queries(names, crag_names(research_id))]
            else:
                asks = [(tmpl.format(names=name_q, crags=crag_q), backend)]
            for q, via in asks:
                try:
                    rows = search.search(q, lang=lang, num=num, backend=via, research_id=research_id,
                                         run=run, actor=actor)
                except search.SearchBudgetError as e:
                    refusals.append(f"{lang}/{lens}: {e}")
                    continue
                except Exception as e:  # one failed search does not stop the survey
                    errors.append(f"search {lang}/{lens}: {type(e).__name__}: {e}")
                    continue
                cap = search.capture_of(research_id, via, q, lang, num)
                searches.append({"lang": lang, "lens": lens, "query": q, "results": len(rows), "capture": cap})
                progress.say(research_id, "survey", f"Searching the web ({where(lang)})",
                             detail=f"{len(searches)} searches done, last: {lens.replace('_', ' ')}, {len(rows)} results")
                for r in rows:
                    n = ids.normalise_url(r["url"])
                    if n not in seen:
                        seen.add(n)
                        results.append({**r, "query": q, "lang": lang, "lens": lens, "_capture": cap})
        place = {"name": names[0], "names": names[1:], "region": brief["place"].get("region"),
                 "country": brief["place"].get("country"), "country_code": brief["place"].get("country_code"),
                 "lat": brief["place"].get("lat"), "lon": brief["place"].get("lon")}
        rows = [{k: v for k, v in r.items() if k != "_capture"} for r in results]
        chunks = [rows[i:i + JUDGE_CHUNK] for i in range(0, len(rows), JUDGE_CHUNK)] or [[]]
        out = {"leads": []}
        for n, chunk in enumerate(chunks):   # the agent looks for what is missing only once it has seen the last part
            inp = {"place": place, "languages": [lang], "results": chunk,
                   "max_extra_searches": max_extra_searches if n == len(chunks) - 1 else 0}
            progress.say(research_id, "survey", f"The survey agent is reading {len(rows)} search results ({where(lang)})",
                         done=n, total=len(chunks), detail=f"{len(out['leads'])} judged so far in this language")
            try:
                out["leads"] += agents.run_agent("survey", inp, call=AGENT_CALL)["leads"]
            except agents.UsageLimitError:
                raise
            except Exception as e:
                errors.append(f"survey agent {lang} part {n + 1} of {len(chunks)}: {type(e).__name__}: {e}")
        by_url = {ids.normalise_url(r["url"]): r for r in results}
        for j in out["leads"]:
            judged_all.append({**j, "search_lang": lang})
            if not j["keep"]:
                tally["junk"] += 1
                continue
            r = by_url.get(ids.normalise_url(j["url"])) if j.get("url") else None
            via = ({"backend": backend, "query": r["query"], "lang": r["lang"], "capture": r["_capture"]} if r
                   else {"backend": "survey-agent", "query": None, "lang": lang, "capture": None})
            try:
                lead = new_lead(kind=j["kind"], title=j["title"], url=j.get("url"), language=j["language"],
                                actor=actor, run=run, found_via=via, isbn=j.get("isbn"),
                                notes=f"{j['topic']}: {j['reason']}")
            except Exception as e:
                errors.append(f"lead {j.get('url')}: {type(e).__name__}: {e}")
                continue
            tally[merge(doc, lead)] += 1

    progress.say(research_id, "survey", "Saving the leads", detail=f"{tally['new']} new, {tally['merged']} merged, {tally['junk']} set aside")
    report_key = f"{ids.research_prefix(research_id)}/survey/{run}.json"
    lineage.write_json(report_key, {"searches": searches, "refusals": refusals, "errors": errors,
                                    "judged": judged_all},
                       research_id=research_id, run=run, stage="survey", actor=actor,
                       derived_from=[s["capture"] for s in searches if s["capture"]], gate=g)
    # the survey takes minutes: leads another stage added meanwhile (seen 2026-12-10: 244 route
    # search leads overwritten) are kept
    have = {x["id"] for x in doc["leads"]}
    doc["leads"] += [x for x in _load(research_id)["leads"] if x["id"] not in have]
    _save(doc, actor, run, g)
    return {"research_id": research_id, "run": run, "gate": g, "languages": langs, "searches": len(searches),
            "refusals": refusals, "errors": errors, "defaults_added": defaults, **tally,
            "report": report_key, "counts": _counts(doc["leads"])}

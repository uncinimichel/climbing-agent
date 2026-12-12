"""Site labels: a person says, for each website the app has seen for a place, whether it is
good, junk or unsure. The labels become the known answers ("gold") the survey agent is tested
on. They change nothing else.

The app shows what it already knows about each site as a suggestion (never saved by itself).
Only a person saves a label: an agent is refused.

    sitelabels.list        every site seen for a research, with the suggestion and the saved label
    sitelabels.save        label one site (person only)
    sitelabels.save_many   label several sites at once (person only)

Sites are read from three places: the leads (leads.json), every stored route search result
(all pages, whatever the verdict) and the survey reports (judged results with an address).
Labels are stored at _gold/survey/labels/<research id, "/" as "--">.json.
"""
from __future__ import annotations

from research import search
from research.core import ids, lineage, store
from research.core.actions import action, require_human

RID = {"research_id": {"type": "string"}}
VALUES = ("good", "junk", "unsure")
ZERO = {"leads": 0, "route_pages": 0, "mentions_pages": 0, "other_pages": 0, "survey_kept": 0, "survey_junk": 0}


def _label_key(rid: str) -> str:
    return f"_gold/survey/labels/{rid.replace('/', '--')}.json"


def _labels(rid: str) -> dict:
    k = _label_key(rid)
    return store.read_json(k).get("labels", {}) if store.exists(k) else {}


def _site(url) -> str:
    try:
        return search.domain_of(url) if isinstance(url, str) and url.strip() else ""
    except Exception:
        return ""


def _read(key: str):
    try:
        return store.read_json(key) if store.exists(key) else None
    except Exception:
        return None


def _pages(rid: str) -> dict[str, dict]:
    """site -> {urls: {url: {title, signals: set}}, leads: n}. A page is one distinct address."""
    pre = ids.research_prefix(rid)
    sites: dict[str, dict] = {}

    def add(url, title, signal):
        s = _site(url)
        if not s:
            return
        d = sites.setdefault(s, {"urls": {}, "leads": 0})
        e = d["urls"].setdefault(ids.normalise_url(url).replace("://www.", "://", 1), {"url": url, "title": "", "signals": set()})
        e["title"] = e["title"] or (title or "")
        e["signals"].add(signal)
        if signal == "lead":
            d["leads"] += 1

    for lead in (_read(f"{pre}/leads.json") or {}).get("leads", []):
        add(lead.get("url"), lead.get("title"), "lead")
    for k in store.list_keys(f"{pre}/routesearch"):
        if not k.endswith("/result.json"):
            continue
        for p in (_read(k) or {}).get("pages", []):
            v = p.get("verdict")
            add(p.get("url"), p.get("title"), {"route": "route", "mentions": "mentions", "other": "other"}.get(v, "unclear"))
    for k in store.list_keys(f"{pre}/survey"):
        if k.rsplit("/", 1)[-1].startswith("survey-") and k.endswith(".json"):
            for j in (_read(k) or {}).get("judged", []):
                add(j.get("url"), j.get("title"), "kept" if j.get("keep") else "junk")
    return sites


def _entry(site: str, d: dict) -> dict:
    urls = list(d["urls"].values())
    sig = lambda *names: sum(1 for u in urls if u["signals"] & set(names))   # noqa: E731
    seen = {"leads": d["leads"], "route_pages": sig("route"), "mentions_pages": sig("mentions"),
            "other_pages": sig("other"), "survey_kept": sig("kept"), "survey_junk": sig("junk")}
    n = len(urls)
    good_pages = sig("route", "kept")
    plural = lambda c, w: f"{c} {w}{'' if c == 1 else 's'}"   # noqa: E731
    if d["leads"] or good_pages:
        suggestion = "good"
        bits = []
        if d["leads"]:
            bits.append(f"{plural(d['leads'], 'lead')} kept")
        if seen["route_pages"]:
            bits.append(f"{plural(seen['route_pages'], 'page')} judged about a route")
        if seen["survey_kept"]:
            bits.append(f"{plural(seen['survey_kept'], 'page')} kept by the survey")
        why = ", ".join(bits)
    elif all(u["signals"] <= {"other", "junk"} for u in urls):
        suggestion = "junk"
        why = f"all {n} pages judged not about climbing here" if n > 1 else "its one page was judged not about climbing here"
    else:
        suggestion = "unsure"
        why = "only pages that mention a route or could not be judged" if seen["mentions_pages"] or seen["other_pages"] or seen["survey_junk"] else "no page was judged"
    ranked = sorted(urls, key=lambda u: (0 if u["signals"] & {"route", "kept"} else 1 if "lead" in u["signals"] else 2, u["url"] or ""))
    examples = [{"title": u["title"] or u["url"], "url": u["url"]} for u in ranked[:3]]
    status = None
    for u in examples:
        try:
            status = search.site_permission(u["url"], fetch=False).get("status")   # a screen read: never the network
            break
        except Exception:
            continue
    return {"site": site, "pages": n, "examples": examples, "seen_as": seen, "permission": status,
            "suggestion": suggestion, "why": why}


def _totals(sites: list[dict], labels: dict) -> dict:
    mine = {s["site"] for s in sites}
    vals = [v["value"] for k, v in labels.items() if k in mine]
    return {"sites": len(sites), "labelled": len(vals), **{v: vals.count(v) for v in VALUES}}


@action("sitelabels.list", stage="survey",
        summary="Every website seen for a research, with what the app knows about it, its suggestion and the label a person saved",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": {**RID}})
def list_(actor, research_id):
    labels = _labels(research_id)
    sites = [_entry(s, d) for s, d in _pages(research_id).items()]
    sites.sort(key=lambda e: (-e["pages"], e["site"]))
    for e in sites:
        e["label"] = labels.get(e["site"])
        if e["label"]:
            e["label"] = {k: v for k, v in e["label"].items() if k != "history"}
    return {"research_id": research_id, "sites": sites, "totals": _totals(sites, labels)}


def _store(rid: str, sites: list[str], value: str, note, actor) -> dict:
    labels_doc = {"research_id": rid, "labels": _labels(rid)}
    note = (note or "").strip() or None
    at = lineage.now()
    saved = {}
    for s in dict.fromkeys(x.strip().lower() for x in sites if x and x.strip()):
        old = labels_doc["labels"].get(s)
        entry = {"value": value, "note": note, "by": actor.get("name"), "at": at}
        hist = list((old or {}).get("history") or [])
        if old:
            hist.append({k: old.get(k) for k in ("value", "note", "by", "at")})
        if hist:
            entry["history"] = hist
        labels_doc["labels"][s] = saved[s] = entry
    store.write_json(_label_key(rid), labels_doc)
    return saved


def _answer(rid: str, saved: dict) -> dict:
    sites = [{"site": s} for s in _pages(rid)]
    return {"research_id": rid, "saved": saved, "totals": _totals(sites, _labels(rid))}


@action("sitelabels.save", stage="survey", summary="Label one website good, junk or unsure (person only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "site", "value"],
                "properties": {**RID, "site": {"type": "string", "minLength": 1}, "value": {"enum": list(VALUES)}, "note": {"type": "string"}}})
def save(actor, research_id, site, value, note=None):
    require_human(actor, "labelling a website")
    saved = _store(research_id, [site], value, note, actor)
    out = _answer(research_id, saved)
    out["entry"] = next(iter(saved.values()), None)
    return out


@action("sitelabels.save_many", stage="survey", summary="Label several websites at once (person only)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "sites", "value"],
                "properties": {**RID, "sites": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                               "value": {"enum": list(VALUES)}, "note": {"type": "string"}}})
def save_many(actor, research_id, sites, value, note=None):
    require_human(actor, "labelling websites")
    return _answer(research_id, _store(research_id, sites, value, note, actor))

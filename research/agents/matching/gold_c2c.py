"""Multilingual hard cases for the matching gold, built mechanically from camptocamp.org.

camptocamp (api.camptocamp.org, collaborative content, CC BY-SA) keeps ONE document per
route with a title per language, attached to a summit or crag whose name is also given per
language (the locale's `title_prefix`). That gives labels with no human in the loop:

    same document id, two or more locales  -> the same route    (positives)
    different document ids                 -> different routes  (negatives)

Positives keep only locales whose titles really differ (more than accents, case, word order
or generic words such as "Via"/"Voie"/"Weg"). Negatives are documents on the same summit
(same main waypoint) or a neighbouring one (route points within NEIGHBOUR_KM) whose names
are identical or near-identical, both normal routes, one the other plus a variant part,
or that share first ascensionists. Guard against duplicate documents in the source: a
negative whose names AND grade AND length all agree on the same waypoint is dropped and
counted. Nothing is converted: grades and lengths are the source's own fields, as written.

Every record carries only its own locale's route name and summit/crag name. No URL is
given (a camptocamp URL holds the document id, which IS the label) and the source is a
neutral `site<n>-<lang>` label.

Excluded: every route of the Tre Cime di Lavaredo, Vajolet and Sella (a separate
integration check uses them), by distance and by name.

    python -m research.agents.matching.gold_c2c build [--target 300] [--offline]
    python -m research.agents.matching.gold_c2c stats

`build` writes _gold/matching/c2c.jsonl and merges it into _gold/matching/items.jsonl and
split.json (scorer.convert() appends c2c.jsonl too, so a re-convert keeps these items).
Requests: through ingest.sources.camptocamp (its User-Agent and one-per-second throttle),
cached under _gold/c2c-cache/. A 403 or 429 stops the build.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import math
import random
import re
import sys
import unicodedata
import urllib.error
from collections import Counter, defaultdict

from research.core import store

CACHE = "_gold/c2c-cache"
C2C_GOLD = "_gold/matching/c2c.jsonl"
ITEMS, SPLIT = "_gold/matching/items.jsonl", "_gold/matching/split.json"
STATS = "_gold/matching/c2c-stats.json"
PREFIX = "c2c-"

AREAS = {  # camptocamp range ids, Alps and Pyrenees
    14410: "Mont-Blanc", 14456: "Dolomites centrales", 14455: "Dolomites orientales",
    14454: "Alpes Juliennes", 14436: "Valais E", 14437: "Valais W", 14442: "Alpes Bernoises",
    14422: "Alpes Tessinoises", 14466: "Mercantour - Argentera", 14403: "Ecrins",
    294790: "Bigorre - Ordesa", 14412: "Luchon - Posets - Maladeta", 294786: "Haute Ariege - Andorre",
}
ACTS = "rock_climbing,mountain_climbing"
LANGS = ("fr", "it", "de", "en", "es", "ca", "sl", "eu")
NEIGHBOUR_KM = 3.0

# (lat, lon, radius km, label): the integration check's places, never in this gold
EXCLUDE_ZONES = ((46.6187, 12.3047, 3.0, "Tre Cime di Lavaredo"),
                 (46.4617, 11.6225, 3.0, "Vajolet"),
                 (46.5097, 11.8167, 7.0, "Sella"))
EXCLUDE_WORDS = {"sella", "boe"}   # whole words
EXCLUDE_PHRASES = ("lavaredo", "zinne", "vajolet", "ciavazes", "pordoi", "sellatur", "sellagrup",
                   "tre cime", "tri cine")   # anywhere in a name

# words that do not name a route: articles, "route", "via"
GENERIC = {"via", "voie", "route", "weg", "vía", "la", "le", "les", "il", "lo", "l", "el", "los",
           "las", "der", "die", "das", "the", "de", "del", "della", "dello", "dei", "degli", "di",
           "du", "des", "d", "a", "al", "alla", "au", "aux", "of", "von", "vom", "zum", "zur",
           "et", "y", "und", "and", "i", "per", "par", "por", "pel", "dal", "dalla", "ai", "agli"}
NORMAL = {"normale", "normal", "normalweg", "normalroute", "normalanstieg", "normalna", "normalni",
          "ordinaria", "ordinary"}
VARIANT = {"variante", "variant", "variation", "diretta", "direct", "directe", "direkt", "direkte",
           "directa", "integrale", "integral", "integrala", "superdirect", "superdiretta",
           "direttissima", "directissime", "direttissimo", "variazione", "sortie", "uscita", "attacco",
           "einstieg", "ausstieg", "sinistra", "destra", "gauche", "droite", "links", "rechts", "bis"}
MONTHS = {"janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre",
          "novembre", "decembre", "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
          "agosto", "settembre", "ottobre", "dicembre", "januar", "februar", "juni", "juli", "august",
          "oktober", "dezember", "january", "february", "march", "april", "june", "july", "september",
          "october", "november", "december", "enero", "febrero", "abril", "mayo", "junio", "julio",
          "septiembre", "octubre", "noviembre", "diciembre", "maggio", "avec", "with", "mit", "con",
          # first-ascent boilerplate in the languages of the source
          "premiere", "premier", "ascension", "ascensions", "parcours", "ouverture", "probablement", "hiver",
          "primera", "primer", "ascension", "apertura", "abierta", "prima", "salita", "invernale", "prvi",
          "vzpon", "prvenstvena", "erstbegehung", "erste", "begehung", "first", "ascent", "winter",
          "reequipement", "reequipada", "equipement", "unknown", "inconnu", "inconnus", "desconocido",
          "guide", "guia", "guida", "fuhrer", "compagnons", "companeros", "compagni", "lle", "mlle"}
SHARED_FA_MIN = 2   # shared name words (e.g. first name + surname) to call two first ascents the same party


class Blocked(RuntimeError):
    pass


# ---------------------------------------------------------------- fetch (cached, polite)

def _cache_key(path: str, params: dict | None) -> str:
    raw = path + "?" + json.dumps(params or {}, sort_keys=True)
    return f"{CACHE}/{hashlib.sha1(raw.encode()).hexdigest()[:20]}.json"


def get(path: str, params: dict | None = None, *, offline: bool = False) -> dict:
    """GET through the camptocamp adapter (its UA and 1 req/s throttle), cached."""
    key = _cache_key(path, params)
    if store.exists(key):
        return store.read_json(key)["body"]
    if offline:
        raise KeyError(f"not cached: {path} {params}")
    from ingest.sources import camptocamp as c2c
    try:
        body = c2c._get(path, params)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429):
            raise Blocked(f"camptocamp answered {e.code} for {path}: stopping") from e
        raise
    store.write_json(key, {"path": path, "params": params, "body": body})
    return body


def area_routes(area: int, *, offline: bool = False) -> list[dict]:
    out, offset = [], 0
    while True:
        d = get("/routes", {"a": area, "act": ACTS, "limit": 100, "offset": offset}, offline=offline)
        docs = d.get("documents") or []
        out += docs
        offset += len(docs)
        if offset >= (d.get("total") or 0) or not docs:
            return out


def full_doc(doc_id: int, *, offline: bool = False) -> dict:
    return get(f"/routes/{doc_id}", None, offline=offline)


# ---------------------------------------------------------------- names

def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = s.replace("ß", "ss")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def core(s: str | None) -> frozenset:
    """The words of a name that name the route: accents, case, order and generic words gone."""
    return frozenset(t for t in norm(s).split() if t not in GENERIC)


def compact(s: str | None) -> str:
    """The route words run together: "Gloggen Turmli" == "Gloggentürmli"."""
    return "".join(t for t in norm(s).split() if t not in GENERIC)


def really_differ(a: str, b: str) -> bool:
    return core(a) != core(b) and compact(a) != compact(b)


def is_normal(s: str) -> bool:
    toks = set(norm(s).split())
    return bool(toks & NORMAL) or "voie normale" in norm(s)


def name_relation(a: str, b: str) -> str | None:
    """How two DIFFERENT routes' names look alike: same-name, normal-route, variant, near-name, or None."""
    ca, cb = core(a), core(b)
    if not ca or not cb:
        return None
    if is_normal(a) and is_normal(b):
        return "normal-route"
    if ca == cb:
        return "same-name"
    small, big = (ca, cb) if len(ca) <= len(cb) else (cb, ca)
    if small < big and (big - small) & VARIANT:
        return "variant"
    if small < big and len(small) >= 1 and len(big - small) <= 2:
        return "variant"
    ja, jb = " ".join(sorted(ca)), " ".join(sorted(cb))
    if min(len(ja), len(jb)) >= 6 and difflib.SequenceMatcher(None, ja, jb).ratio() >= 0.85:
        return "near-name"
    return None


def fa_people(text: str | None) -> set[str]:
    """Surnames-ish tokens of a first-ascent text: capitalised words of 4+ letters, not months."""
    out = set()
    for w in re.findall(r"[A-ZÀ-ÖØ-Þ][\wÀ-ÿ'’-]{3,}", text or ""):
        n = norm(w)
        if n and n not in MONTHS and not n.isdigit() and n not in GENERIC:
            out.add(n)
    return out


# ---------------------------------------------------------------- documents

def locales(doc: dict) -> dict[str, dict]:
    return {l["lang"]: l for l in doc.get("locales") or []
            if l.get("lang") in LANGS and (l.get("title") or "").strip()}


def point(doc: dict) -> tuple[float, float] | None:
    try:
        x, y = json.loads(doc["geometry"]["geom"])["coordinates"]
    except Exception:
        return None
    r = 6378137.0
    return math.degrees(2 * math.atan(math.exp(y / r)) - math.pi / 2), math.degrees(x / r)


def km(p, q) -> float:
    if not p or not q:
        return float("inf")
    la1, lo1, la2, lo2 = map(math.radians, (*p, *q))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def excluded(doc: dict) -> str | None:
    p = point(doc)
    for lat, lon, r, label in EXCLUDE_ZONES:
        if km(p, (lat, lon)) <= r:
            return label
    for l in doc.get("locales") or []:
        text = norm(f"{l.get('title') or ''} {l.get('title_prefix') or ''}")
        if set(text.split()) & EXCLUDE_WORDS or any(ph in text for ph in EXCLUDE_PHRASES):
            return "name"
    return None


def waypoint_key(doc: dict) -> str:
    """The main waypoint id when known (full document), else the summit name in the first locale."""
    if doc.get("main_waypoint_id"):
        return f"w{doc['main_waypoint_id']}"
    for l in doc.get("locales") or []:
        if l.get("title_prefix"):
            return "n:" + norm(l["title_prefix"])
    return f"d{doc['document_id']}"


def first_line(text: str | None, limit: int = 160) -> str | None:
    if not text:
        return None
    t = re.sub(r"\[\[[^|\]]*\|([^\]]*)\]\]", r"\1", text)  # c2c wiki links -> their text
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)             # markdown links -> their text
    t = re.sub(r"<[^>]*>", "", t)                                  # html tags (<sup>er</sup>)
    t = re.sub(r"[#*>_`]+", " ", t)
    t = next((x.strip() for x in t.splitlines() if x.strip()), "")
    t = re.sub(r"\s+", " ", t)
    return t[:limit] or None


def record(doc: dict, lang: str, i: int, *, grade: str = "free", length: bool = True,
           fa: bool = False) -> dict:
    """One matching-agent record from one locale of a document: that locale's names only."""
    loc = locales(doc)[lang]
    g = None
    if grade == "free":
        g = doc.get("rock_free_rating") or doc.get("global_rating")
    elif grade == "global":
        g = doc.get("global_rating") or doc.get("rock_free_rating")
    ln = doc.get("height_diff_difficulties") if length else None
    return {"ref": f"r{i}", "source": f"site{i}-{lang}", "url": "", "name": loc["title"].strip(),
            "crag": (loc.get("title_prefix") or "").strip() or None, "sector": None,
            "grade": g, "length": f"{ln:g} m" if ln else None, "pitches": None,
            "first_ascent": first_line(loc.get("route_history")) if fa else None,
            "description": None}


def likely_duplicate(a: dict, b: dict) -> bool:
    """Two documents that may be one route entered twice: same waypoint, a shared-language
    name that agrees, and the same grade and length."""
    if waypoint_key(a) != waypoint_key(b):
        return False
    la, lb = locales(a), locales(b)
    names = any(core(la[x]["title"]) == core(lb[y]["title"]) for x in la for y in lb)
    shared = [f for f in ("rock_free_rating", "global_rating") if a.get(f) and b.get(f)]
    grade = bool(shared) and all(a[f] == b[f] for f in shared)   # every grade both give agrees
    ha, hb = a.get("height_diff_difficulties"), b.get("height_diff_difficulties")
    return names and grade and (ha == hb or not ha or not hb)


# ---------------------------------------------------------------- items

def _id(kind: str, *parts) -> str:
    return PREFIX + hashlib.sha1("|".join([kind, *map(str, parts)]).encode()).hexdigest()[:12]


def positive_langs(doc: dict) -> list[str]:
    """Locales whose titles really differ from each other: one per distinct core name."""
    kept, out = [], []
    for lang, l in sorted(locales(doc).items(), key=lambda kv: LANGS.index(kv[0])):
        t = l["title"]
        if core(t) and all(really_differ(t, k) for k in kept):
            kept.append(t)
            out.append(lang)
    return out


LANG_WEIGHT = {"es": 0.25}   # Spanish locales are the most common on camptocamp: keep them from dominating


def pick_langs(langs: list[str], k: int, rng: random.Random) -> list[str]:
    pool, out = list(langs), []
    while pool and len(out) < k:
        w = [LANG_WEIGHT.get(x, 1.0) for x in pool]
        x = rng.choices(pool, weights=w)[0]
        pool.remove(x)
        out.append(x)
    return out


def lang_rank(doc: dict) -> int:
    """0 when the document has a really-differing locale beyond fr/es (it, de, sl, en, ca), else 1."""
    return 0 if set(positive_langs(doc)) - {"fr", "es"} else 1


def positive(doc: dict, langs: list[str], rng: random.Random, area: str) -> dict:
    """Same route, 2-3 locales. Vary what each record carries as real sources do."""
    both = bool(doc.get("rock_free_rating") and doc.get("global_rating"))
    recs = []
    for i, lang in enumerate(langs, 1):
        grade = "free" if i == 1 else rng.choice(["free", "global", None] if both else ["free", "free", None])
        recs.append(record(doc, lang, i, grade=grade, length=(i == 1 or rng.random() < 0.7),
                           fa=(i == 1 and rng.random() < 0.6)))
    refs = [r["ref"] for r in recs]
    return {"id": _id("pos", doc["document_id"], *langs), "source": "camptocamp", "kind": "database",
            "domain": "camptocamp.org", "input": {"records": recs},
            "expected": {"label": "same", "refs": refs, "clusters": [refs], "main": refs},
            "tags": {"source": "camptocamp", "kind": f"same-route-{len(langs)}lang", "langs": langs,
                     "area": area, "docs": [doc["document_id"]]}}


def negative(a: dict, la: str, b: dict, lb: str, relation: str, where: str, area: str,
             rng: random.Random, extra_a: str | None = None) -> dict:
    """Different routes. With extra_a, record 2 is document a in another locale (a 3-record
    item: two records that ARE one route plus a look-alike that is not)."""
    fa = relation == "same-fa"
    recs = [record(a, la, 1, fa=fa or rng.random() < 0.3)]
    if extra_a:
        recs.append(record(a, extra_a, 2, grade=rng.choice(["free", None]), length=rng.random() < 0.7))
    recs.append(record(b, lb, len(recs) + 1, fa=fa or rng.random() < 0.3, length=rng.random() < 0.85))
    refs = [r["ref"] for r in recs]
    clusters = [refs[:-1], refs[-1:]]
    langs = [la] + ([extra_a] if extra_a else []) + [lb]
    return {"id": _id("neg", a["document_id"], b["document_id"], *langs), "source": "camptocamp",
            "kind": "database", "domain": "camptocamp.org", "input": {"records": recs},
            "expected": {"label": "different", "refs": refs, "clusters": clusters,
                         "main": refs[:-1] if extra_a else None},
            "tags": {"source": "camptocamp", "kind": f"different-{relation}" + ("+same-pair" if extra_a else ""),
                     "where": where, "langs": langs, "area": area,
                     "docs": [a["document_id"], b["document_id"]]}}


def best_pair(a: dict, b: dict, rng: random.Random, relation_of=name_relation):
    """The locale pair (la, lb) where the two names look most alike; a cross-language pair
    is preferred half the time when one qualifies."""
    la_, lb_ = locales(a), locales(b)
    same, cross = [], []
    for x in la_:
        for y in lb_:
            rel = relation_of(la_[x]["title"], lb_[y]["title"])
            if rel:
                (same if x == y else cross).append((x, y, rel))
    if cross and (not same or rng.random() < 0.5):
        return rng.choice(sorted(cross))
    return rng.choice(sorted(same)) if same else None


def candidates(docs: list[dict]) -> tuple[list[tuple], int]:
    """Look-alike pairs of different documents on the same or a neighbouring summit (list data).
    Returns ([(a, b, where)], n compared)."""
    by_wp = defaultdict(list)
    for d in docs:
        by_wp[waypoint_key(d)].append(d)
    pts = [(d, point(d)) for d in docs]
    out, n = [], 0
    seen = set()
    for i, (a, pa) in enumerate(pts):
        for b, pb in pts[i + 1:]:
            same = waypoint_key(a) == waypoint_key(b)
            if not same and km(pa, pb) > NEIGHBOUR_KM:
                continue
            n += 1
            ta = [l["title"] for l in locales(a).values()]
            tb = [l["title"] for l in locales(b).values()]
            if any(name_relation(x, y) for x in ta for y in tb):
                k = tuple(sorted((a["document_id"], b["document_id"])))
                if k not in seen:
                    seen.add(k)
                    out.append((a, b, "same-summit" if same else "neighbour"))
    return out, n


# ---------------------------------------------------------------- build

def build(target: int = 300, neg_share: float = 0.45, seed: int = 41, offline: bool = False,
          log=print) -> dict:
    rng = random.Random(seed)
    stats = Counter({"dropped_likely_duplicates": 0, "likely_duplicates_in_candidates": 0})
    pools = {}
    for area_id, area in AREAS.items():
        docs, seen = [], set()
        for d in area_routes(area_id, offline=offline):
            if d["document_id"] in seen:
                continue
            seen.add(d["document_id"])
            why = excluded(d)
            if why:
                stats[f"excluded:{why}"] += 1
                continue
            if locales(d):
                docs.append(d)
        pools[area] = docs
        log(f"{area}: {len(docs)} routes")
    n_area = len(pools)
    per_area_pos = math.ceil(target * (1 - neg_share) / n_area) + 4
    per_area_neg = math.ceil(target * neg_share / n_area) + 6

    pos_by_area, neg_by_area = {}, {}
    for area, docs in pools.items():
        # positives: documents with 2+ really-differing locales
        multi = [d for d in docs if len(positive_langs(d)) >= 2]
        stats["pos_candidates"] += len(multi)
        rng.shuffle(multi)
        multi.sort(key=lang_rank)   # documents with locales beyond fr/es first
        pos_by_area[area] = multi[:per_area_pos * 2][::-1]   # popped from the end
        # negatives: look-alike pairs nearby
        pairs, _ = candidates(docs)
        stats["neg_candidates"] += len(pairs)
        stats["likely_duplicates_in_candidates"] += sum(1 for x, y, _w in pairs if likely_duplicate(x, y))
        rng.shuffle(pairs)
        neg_by_area[area] = pairs[:per_area_neg * 3]

    n_pos, n_neg = round(target * (1 - neg_share)), target - round(target * (1 - neg_share))
    items: list[dict] = []

    # negatives first (they decide which full documents are needed)
    negs = []
    fulls: dict[int, dict] = {}

    def full(d):
        if d["document_id"] not in fulls:
            fulls[d["document_id"]] = full_doc(d["document_id"], offline=offline)
        return fulls[d["document_id"]]

    quota = {a: 0 for a in pools}
    order = [(a, p) for a in pools for p in neg_by_area[a]]
    rng.shuffle(order)
    rr = defaultdict(list)
    for a, p in order:
        rr[a].append(p)
    want_mixed = round(n_neg * 0.2)
    while len(negs) < n_neg and any(rr.values()):
        for area in list(rr):
            if not rr[area] or len(negs) >= n_neg:
                continue
            if quota[area] >= per_area_neg:
                rr[area] = []
                continue
            a0, b0, where = rr[area].pop()
            a, b = full(a0), full(b0)
            if excluded(a) or excluded(b):
                stats["excluded:full"] += 1
                continue
            where = ("same-summit" if a.get("main_waypoint_id") and a.get("main_waypoint_id") == b.get("main_waypoint_id")
                     else "neighbour" if km(point(a), point(b)) <= NEIGHBOUR_KM else None)
            if where is None:
                continue
            if likely_duplicate(a, b):
                stats["dropped_likely_duplicates"] += 1
                continue
            bp = best_pair(a, b, rng)
            if not bp:
                continue
            la, lb, rel = bp
            extra = None
            if len(negs) % 5 == 0 and sum(1 for x in negs if "+same-pair" in x["tags"]["kind"]) < want_mixed:
                others = [x for x in positive_langs(a) if x != la and really_differ(locales(a)[x]["title"], locales(a)[la]["title"])]
                extra = rng.choice(others) if others else None
            negs.append(negative(a, la, b, lb, rel, where, area, rng, extra))
            quota[area] += 1
    stats["negatives_name"] = len(negs)

    # same first ascensionists, different lines (full documents already fetched, same or near summit)
    fa_negs = []
    fdocs = [d for d in fulls.values() if not excluded(d)]
    area_of = {}
    for area, docs in pools.items():
        for d in docs:
            area_of[d["document_id"]] = area
    for i, a in enumerate(fdocs):
        for b in fdocs[i + 1:]:
            if km(point(a), point(b)) > NEIGHBOUR_KM and waypoint_key(a) != waypoint_key(b):
                continue
            pa = set().union(*[fa_people(l.get("route_history")) for l in locales(a).values()] or [set()])
            pb = set().union(*[fa_people(l.get("route_history")) for l in locales(b).values()] or [set()])
            if len(pa & pb) < SHARED_FA_MIN or likely_duplicate(a, b):
                continue
            # a language whose shown first-ascent lines both name the shared party
            common = [x for x in locales(a) if x in locales(b)
                      and len(fa_people(first_line(locales(a)[x].get("route_history")))
                              & fa_people(first_line(locales(b)[x].get("route_history")))) >= SHARED_FA_MIN]
            if not common:
                continue
            lang = rng.choice(sorted(common))
            where = "same-summit" if waypoint_key(a) == waypoint_key(b) else "neighbour"
            fa_negs.append(negative(a, lang, b, lang, "same-fa", where, area_of.get(a["document_id"], "?"), rng))
    rng.shuffle(fa_negs)
    have = {x["id"] for x in negs}
    fa_take = [x for x in fa_negs if x["id"] not in have][:max(0, round(n_neg * 0.15))]
    negs = negs[:n_neg - len(fa_take)] + fa_take
    stats["negatives_same_fa"] = len(fa_take)

    # positives, round-robin over areas
    poss = []
    rr = {a: list(v) for a, v in pos_by_area.items()}
    pq = {a: 0 for a in pools}
    n_pos = max(n_pos, target - len(negs))
    while len(poss) < n_pos and any(rr.values()):
        for area in list(rr):
            if not rr[area] or len(poss) >= n_pos:
                continue
            if pq[area] >= per_area_pos:
                rr[area] = []
                continue
            d = full(rr[area].pop())
            if excluded(d):
                continue
            langs = positive_langs(d)
            if len(langs) < 2:
                continue
            k = 3 if len(langs) >= 3 and rng.random() < 0.4 else 2
            pick = pick_langs(langs, k, rng)
            poss.append(positive(d, pick, rng, area))
            pq[area] += 1
    items = negs + poss
    # dedupe ids, keep order
    seen_ids, out = set(), []
    for it in items:
        if it["id"] not in seen_ids:
            seen_ids.add(it["id"])
            out.append(it)
    store.write_bytes(C2C_GOLD, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in out).encode())
    merged = merge()
    summary = describe(out)
    summary.update({"stats": dict(stats), "merged": merged})
    store.write_json(STATS, summary)
    return summary


def describe(items: list[dict]) -> dict:
    kinds = Counter(x["tags"]["kind"] for x in items)
    labels = Counter(x["expected"]["label"] for x in items)
    areas = Counter(x["tags"]["area"] for x in items)
    langs = Counter("+".join(sorted(set(x["tags"]["langs"]))) for x in items)
    cross = sum(1 for x in items if len(set(x["tags"]["langs"])) > 1)
    from research.agents.matching.scorer import in_dev
    return {"items": len(items), "labels": dict(labels), "kinds": dict(kinds), "areas": dict(areas),
            "lang_sets": dict(langs.most_common()), "cross_language": cross,
            "dev": sum(1 for x in items if in_dev(x["id"])), "test": sum(1 for x in items if not in_dev(x["id"]))}


def merge() -> dict:
    """items.jsonl = every non-c2c item already there + c2c.jsonl; split by the scorer's stable hash."""
    from research.agents.matching.scorer import in_dev
    old = [x for x in store.read_jsonl(ITEMS) if not x["id"].startswith(PREFIX)] if store.exists(ITEMS) else []
    new = store.read_jsonl(C2C_GOLD) if store.exists(C2C_GOLD) else []
    items = old + new
    store.write_bytes(ITEMS, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items).encode())
    split = {"dev": [x["id"] for x in items if in_dev(x["id"])],
             "test": [x["id"] for x in items if not in_dev(x["id"])]}
    store.write_json(SPLIT, split)
    return {"old": len(old), "c2c": len(new), "dev": len(split["dev"]), "test": len(split["test"])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m research.agents.matching.gold_c2c")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--target", type=int, default=300)
    b.add_argument("--offline", action="store_true", help="cache only, no requests")
    sub.add_parser("stats")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        try:
            print(json.dumps(build(a.target, offline=a.offline), indent=1, ensure_ascii=False))
        except Blocked as e:
            print(f"BLOCKED: {e}", file=sys.stderr)
            return 2
    else:
        print(json.dumps(store.read_json(STATS), indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

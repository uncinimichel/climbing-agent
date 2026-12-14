"""Stage 6, Match: native records from different sources -> scored groups that are one route.

Actions: match.run, match.list (agents and humans); match.confirm, match.reject,
match.map (human only, permissions.json). Nothing is confirmed automatically.

1. Candidates, in code (no model): records from different sources on the same crag
   (name similarity or points within 1.5 km) whose route names are similar after
   language folding (accents, articles, Via/Voie/Route, Spigolo/Kante/Arete, ...),
   with loose agreement on length, pitches and grade band. Link-ups pair only with
   link-ups of the same routes; variations only with variations.
2. Connected candidates go to the matching agent once per component.
3. Routing (threshold from research/<id>/match/config.json, default 0.85):
     same and score >= threshold         -> group "proposed"
     different and score <= 1-threshold  -> records stay apart ("single")
     anything else                       -> group "needs_mapping"
   Records with no candidate -> "single".
4. Limits: a generic name (Via Normale, Normalweg, Direct, Spigolo Nord ...) pairs only on
   the same crag by name; a record with no crag pairs only with a distinctive name and one
   agreeing figure (length, pitches or first ascent). A component above `max_group` (default 6)
   is split by crag; still too big -> "needs_mapping" without a call. After `max_calls`
   (default 40) agent calls the rest is "needs_mapping" with reason "not checked: call cap".
5. The eval gate (research.core.gate) is checked before anything runs; ungated=true runs
   anyway and stamps every agent-judged group with lineage gate "ungated".

Crag identity (code only, no agent, never merged automatically): crag names that are one
crag ("Cima Grande", "Tre Cime di Lavaredo - Cima Grande", "Monte Paterno (Paternkofel)" /
"Paternkofel", or points within 500 m) are written as match groups of kind "crag", state
"proposed", for a human to confirm or reject with match.confirm / match.reject. Route
candidates may treat a proposed (or confirmed) name-linked crag group as the same crag.

Files: match/groups/<group id>.json (route groups, lineage derived_from = members),
match/current.json (the live route group keys), match/crags/<c-id>.json and
match/crags.json (crag groups, kept apart so later stages never read them as routes).
Decided groups are never overwritten. Every human route decision is appended in gold
format to _gold/matching/human.jsonl.
"""
from __future__ import annotations

import difflib
import hashlib
import math
import re
import unicodedata

from research import grades
from research.core import agents, gate, ids, lineage, progress, store
from research.core.actions import action, require_human
from research.core.schemas import validate

DEFAULT_THRESHOLD = 0.85
DEFAULT_MAX_GROUP = 6
DEFAULT_MAX_CALLS = 40
CRAG_KM = 0.5
HUMAN_GOLD = "_gold/matching/human.jsonl"
CALL = None          # tests replace: call(prompt, model, tools) -> text
CALL_CAP = "not checked: call cap"
DECIDED = ("confirmed", "rejected", "manual")
LIVE_UNDECIDED = ("proposed", "needs_mapping", "single")

# ---------------------------------------------------------------- name folding

STOP = {"via", "voie", "route", "weg", "vía", "the", "il", "lo", "la", "le", "les", "l", "i", "gli",
        "el", "els", "los", "las", "der", "die", "das", "de", "del", "della", "delle", "dei", "degli",
        "di", "da", "du", "des", "d", "of", "a", "al", "alla", "an", "am", "per", "por", "par", "y",
        "e", "et", "und", "and", "o"}
SYNONYMS = {
    "arete": ["spigolo", "kante", "arete", "arista", "edge", "spigol"],
    "corner": ["diedro", "verschneidung", "diedre", "dihedral", "corner", "diedri"],
    "chimney": ["camino", "kamin", "cheminee", "chimenea", "chimney"],
    "pillar": ["pilastro", "pfeiler", "pilier", "pillar"],
    "spur": ["espolon", "espolom", "espero", "sperone", "spur", "eperon", "contrafforte"],
    "crack": ["fessura", "riss", "fisura", "fissure", "crack"],
    "ridge": ["cresta", "grat", "ridge", "crete"],
    "face": ["parete", "wand", "face", "pared", "paroi"],
    "north": ["nord", "north", "norte", "n"], "south": ["sud", "sued", "south", "sur", "s"],
    "east": ["est", "east", "ost", "este"], "west": ["ovest", "west", "oeste", "ouest"],
    "direct": ["direttissima", "direktissima", "directissima", "directisima", "direttissma"],
    "yellow": ["giallo", "gelbe", "jaune", "amarillo", "yellow"],
}
SYN = {w: k for k, ws in SYNONYMS.items() for w in ws}
# words that do not identify a route on their own: every tower has a "Via Normale" and a "Spigolo Nord"
GENERIC = {"normal", "normale", "normalweg", "normalroute", "normali", "normales", "normaux", "voie",
           "direct", "directa", "directe", "diretta", "diretto", "direkt", "directo", "classic", "classica",
           "classico", "classique", "klassisch", "klassiker", "sin", "nombre", "senza", "nome", "ohne",
           "name", "unnamed", "unknown", "sconosciuta", "project", "progetto", "projekt", "integral",
           "integrale", "traverse", "traversata", "uberschreitung", "gipfel", "summit", "vetta", "cima",
           *SYNONYMS["arete"], "arete", "corner", "chimney", "pillar", "spur", "crack", "ridge", "face",
           "north", "south", "east", "west", "nordwand", "sudwand", "ostwand", "westwand", "nordkante",
           "sudkante", "big", "grande", "small", "piccola", "great", "grosse", "kleine", "left", "right",
           "sinistra", "destra", "links", "rechts", "central", "centrale", "middle", "mezzo"}
LINKUP_MARKS = re.compile(r"(\s\+\s|\s&\s|link[- ]?up|ench[aâ]in|concatena|encadena|enlace|"
                          r"puente[- ]completo|verbindung|kombination|combinata)", re.I)
VARIATION_MARKS = re.compile(r"(direct start|attacco diretto|partenza diretta|direkteinstieg|"
                             r"salida directa|sortie directe|\bvariante?\b|\bvariation\b|\bvar\.|"
                             r"top pitch|\btp\b|uscita|ausstieg|\bsortie\b|\bsalida\b)", re.I)


def fold(s: str | None) -> str:
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# German compound route names: "Delagokante" = "Delago Kante", "Preussriss" = "Preuss Riss"
ROUTE_SUFFIXES = {"verschneidung": "corner", "kante": "arete", "riss": "crack", "kamin": "chimney",
                  "pfeiler": "pillar", "grat": "ridge", "weg": None}


def name_tokens(name: str | None) -> list[str]:
    out = []
    for t in fold(name).split():
        if t in STOP:
            continue
        for suf, word in ROUTE_SUFFIXES.items():
            if t.endswith(suf) and len(t) - len(suf) >= 4:
                out += [t[:-len(suf)]] + ([word] if word else [])
                break
        else:
            out.append(SYN.get(t, t))
    return out


def _tok_eq(a: str, b: str) -> bool:
    return a == b or (len(a) > 3 and len(b) > 3 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.75)


def name_similarity(a: str | None, b: str | None) -> float:
    """0..1, surviving language, spelling and shortened first-ascensionist names."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return 0.0
    whole = difflib.SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    hits = sum(1 for t in small if any(_tok_eq(t, u) for u in big))
    contain = hits / len(small)
    if len(small) == 1 and len(big) > 2:  # "Normal" vs "Normal del Dado Este": weaker
        contain *= 0.9
    return round(max(whole, contain), 3)


# ---------------------------------------------------------------- record view

def _v(field):
    return field.get("value") if isinstance(field, dict) else None


def _slug_text(url: str) -> str:
    path = re.sub(r"^[a-z]+://[^/]+", "", url or "")
    return fold(re.sub(r"\.(html?|php)$", "", path).replace("/", " "))


def point(rec: dict):
    """First stated Point (lon, lat) in the record's approach, parking or descent map features."""
    for sec in ("approach", "parking", "descent"):
        for f in (rec.get(sec) or {}).get("map_features", []):
            g = f.get("geometry") or {}
            if g.get("type") == "Point" and len(g.get("coordinates", [])) >= 2 and f.get("order") != "not_known":
                return g["coordinates"][0], g["coordinates"][1]
    return None


def km(p, q) -> float:
    (lo1, la1), (lo2, la2) = p, q
    x = math.radians(lo2 - lo1) * math.cos(math.radians((la1 + la2) / 2))
    return 6371 * math.hypot(x, math.radians(la2 - la1))


def metres(q: dict | None) -> float | None:
    if not q:
        return None
    unit = (q.get("unit") or "m").lower().strip(".")
    f = {"m": 1, "metre": 1, "metres": 1, "meter": 1, "meters": 1, "mt": 1, "mts": 1, "km": 1000,
         "ft": 0.3048, "feet": 0.3048, "foot": 0.3048, "'": 0.3048}.get(unit)
    return round(q["value"] * f, 1) if f else None


def kind(rec: dict, other_names: list[str]) -> tuple[str, frozenset]:
    """("linkup", parts) | ("variation", {}) | ("route", {})."""
    if _v(rec.get("link_up")):
        return "linkup", frozenset(" ".join(name_tokens(n)) for n in _v(rec["link_up"]))
    name = _v(rec.get("name")) or ""
    slug = _slug_text(rec.get("source_url", ""))
    if LINKUP_MARKS.search(name) or LINKUP_MARKS.search(slug):
        return "linkup", frozenset()
    # the name or URL holds another route's name beside its own, or two others: a link-up
    own = " ".join(name_tokens(name))
    hay = " " + " ".join(name_tokens(f"{name} {slug}")) + " "
    others = {n for n in other_names if len(n) >= 4 and n != own and f" {n} " in hay
              and f" {n} " not in f" {own} "}
    if len(others) >= 2 or (others and own and f" {own} " in hay):
        return "linkup", frozenset(others | ({own} if f" {own} " in hay else set()))
    if VARIATION_MARKS.search(name) or VARIATION_MARKS.search(slug):
        return "variation", frozenset()
    return "route", frozenset()


def is_generic(name: str | None) -> bool:
    toks = name_tokens(name)
    return bool(toks) and all(t in GENERIC or t.isdigit() for t in toks)


COMMON = GENERIC | set(SYN) | set(SYN.values()) | {
    "variante", "variation", "original", "originale", "escalada", "climbing", "kletterei", "arrampicata",
    "classic", "pitches", "tower", "torre", "turm", "spigolo", "camino", "fessura", "diedro"}


def is_distinctive(name: str | None) -> bool:
    """Not generic, and at least one token of 6+ letters that is not a common climbing word."""
    return not is_generic(name) and any(len(t) >= 6 and t.isalpha() and t not in COMMON
                                        for t in name_tokens(name))


# ---------------------------------------------------------------- crag identity

# tower/peak/wall words fold to one token, so "Vajolettürme", "Torri del Vajolet" and
# "Vajolet Towers" compare equal
TOWER = "#"
TOWER_WORDS = {"turm", "turme", "torre", "torri", "tour", "tours", "tower", "towers", "zinne", "zinnen",
               "cima", "cime", "spitze", "spitzen", "wand", "wande", "parete", "pareti", "paroi", "wall",
               "walls", "face", "peak", "peaks", "pic", "pico", "punta", "punte", "pizzo", "ridge", "grat",
               "cresta", "crete"}
CRAG_SUFFIXES = ("turme", "turm", "spitzen", "spitze", "wand", "zinnen", "zinne")


def crag_tokens(name: str | None) -> frozenset:
    out = set()
    for t in fold(name).split():
        if t in STOP:
            continue
        if t in TOWER_WORDS:
            out.add(TOWER)
            continue
        for suf in CRAG_SUFFIXES:
            if t.endswith(suf) and len(t) - len(suf) >= 3:
                out |= {t[:-len(suf)], TOWER}
                break
        else:
            out.add(SYN.get(t, t))
    return frozenset(out)


def massifs(rid) -> set[frozenset]:
    """Folded names of the research's place (the parent massif)."""
    k = f"{_prefix(rid)}/brief.json"
    place = (store.read_json(k).get("place") or {}) if store.exists(k) else {}
    names = [place.get("query"), place.get("name")] + (place.get("display_name") or "").split(",")[:1]
    out = set()
    for n in names:
        for p in [n] + _parts(n) if n else []:
            out.add(crag_tokens(p))
    return out - {frozenset(), frozenset({TOWER})}


def _parts(name: str | None) -> list[str]:
    return [p for p in re.split(r"\s+[-–—:]\s+|\s*/\s*|[()\[\],;]", name or "") if p.strip()]


def _segments(name: str | None) -> list[str]:
    """'Tre Cime di Lavaredo - Cima Grande' -> ['Tre Cime di Lavaredo', 'Cima Grande']"""
    return [p for p in re.split(r"\s+[-–—:]\s+", name or "") if p.strip()]


def _contains(a: frozenset, b: frozenset) -> bool:
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    words = [t for t in small if t != TOWER]
    return small < big and (len(words) >= 2 or any(len(t) >= 5 for t in words))


def _strip(t: frozenset, ptoks: set) -> frozenset:
    return frozenset(x for x in t if x == TOWER or x not in ptoks)


class CragIndex:
    """The crag names of one research, with their PARENT names worked out.

    A parent name never makes two crags the same: the research's place (massif) name, the part
    before ' - ' in 'Massif - Tower', and any name (or alternate) shared by three or more crags
    whose own distinguishing names differ. A crag's distinguishing names are its name, parts and
    alternates with the parent words removed ('Tre Cime di Lavaredo - Cima Grande',
    'Cima Grande di Lavaredo' and 'Cima Grande' all give {cima, grande})."""

    def __init__(self, recs: dict | None = None, mass=frozenset(), extra_names: dict | None = None):
        self.mass = set(mass)
        self.alts: dict[str, set] = {}
        pts: dict[str, list] = {}
        for r in (recs or {}).values():
            c = _v(r.get("crag"))
            if c:
                self.alts.setdefault(c, set()).update(crag_alt_names(r))
                if point(r):
                    pts.setdefault(c, []).append(point(r))
        for c, alts in (extra_names or {}).items():
            self.alts.setdefault(c, set()).update(alts)
        self.points = {c: (sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps)) for c, ps in pts.items()}
        allnames = {n for c, a in self.alts.items() for n in {c} | a}
        self.parents = set(self.mass) | {crag_tokens(_segments(n)[0]) for n in allnames if len(_segments(n)) >= 2}
        self.parents -= {frozenset(), frozenset({TOWER})}
        self._ptoks()
        # a name shared by 3+ crags whose own (last-segment) names differ is a parent too
        primary = {c: self._clean(crag_tokens(_segments(c)[-1] if _segments(c) else c)) for c in self.alts}
        holders: dict[frozenset, set] = {}
        for c, alts in self.alts.items():
            for n in {c} | alts:
                for p in [n] + _parts(n):
                    holders.setdefault(crag_tokens(p), set()).add(primary[c])
        shared = {v for v, prims in holders.items() if len(prims) >= 3 and v not in (frozenset(), frozenset({TOWER}))}
        if shared - self.parents:
            self.parents |= shared
            self._ptoks()

    def _ptoks(self):
        self.ptoks = {t for p in self.parents for t in p if t != TOWER}

    def _clean(self, t: frozenset) -> frozenset:
        return _strip(t, getattr(self, "ptoks", set()))

    def variants(self, name: str | None, alts=()) -> set[frozenset]:
        """Distinguishing token sets of a crag name (and given alternates). Empty = only a parent."""
        out = set()
        for n in [name] + list(alts) + sorted(self.alts.get(name, ())):
            for p in [n] + _parts(n) if n else []:
                t = crag_tokens(p)
                if t in self.parents:
                    continue
                t = self._clean(t)
                if t and t != {TOWER}:
                    out.add(t)
        return out

    def parent_only(self, name: str | None) -> bool:
        return bool(name) and not self.variants(name)

    def same(self, a: str, b: str, alts_a=(), alts_b=()) -> bool:
        """One crag: the distinguishing names match (both only the parent counts as the parent
        itself), and stated points are not more than 150 m apart."""
        if a in self.points and b in self.points and km(self.points[a], self.points[b]) > 0.15:
            return False
        va, vb = self.variants(a, alts_a), self.variants(b, alts_b)
        if not va and not vb:
            return bool(a and b)
        return bool(va & vb) or any(_contains(x, y) for x in va for y in vb)

    def stated_parent(self, child: str, parent: str) -> bool:
        """'Massif - Tower' names its parent: the first segment is the parent crag's name."""
        segs = _segments(child)
        return len(segs) >= 2 and self.parent_only(parent) and crag_tokens(segs[0]) in self.parents \
            and (crag_tokens(segs[0]) in {crag_tokens(p) for p in [parent] + _parts(parent)}
                 or (crag_tokens(segs[0]) in self.mass and crag_tokens(parent) in self.mass))


def crag_pairs(recs: dict, mass, index: CragIndex | None = None) -> list[tuple[str, str, str]]:
    """(crag name, crag name, how): "name" = one crag by distinguishing name; "part_of" = the first
    is part of the second (stated as 'Parent - Child', or points within 400 m)."""
    ix = index or CragIndex(recs, mass)
    names = sorted(ix.alts)
    out = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if ix.same(a, b):
                out.append((a, b, "name"))
                continue
            near = km(ix.points[a], ix.points[b]) if a in ix.points and b in ix.points else None
            if ix.stated_parent(a, b) or ix.stated_parent(b, a) or (near is not None and near <= 0.4):
                child, parent = (a, b) if ix.stated_parent(a, b) or ix.parent_only(b) else (b, a)
                out.append((child, parent, "part_of"))
    return out


class CragMap:
    """What route candidates may treat as one crag: identical names, crag names that are only the
    parent, and human-CONFIRMED crag groups. Proposed crag groups are never used (a wrong
    proposal must not contaminate route pairing)."""

    def __init__(self, index: CragIndex | None = None, rejected=(), confirmed=(), confirmed_parts=()):
        self.index = index or CragIndex()
        self.mass = self.index.mass
        self.rejected = [set(g) for g in rejected]
        self.parent: dict[str, str] = {}
        self.parts = {frozenset(g) for g in confirmed_parts}
        for g in confirmed:
            for x in g[1:]:
                self._union(fold(g[0]), fold(x))

    def _find(self, x):
        while self.parent.get(x, x) != x:
            x = self.parent[x]
        return x

    def _union(self, a, b):
        self.parent[self._find(a)] = self._find(b)

    def rejected_pair(self, a: str | None, b: str | None) -> bool:
        """A human said these two crag names are not one crag."""
        return bool(a and b and a != b and any({a, b} <= g for g in self.rejected))

    def key(self, crag: str | None) -> str | None:
        """None when no crag is stated; the parent itself for a name that is only the parent."""
        if not crag:
            return None
        return "#parent" if self.index.parent_only(crag) else self._find(fold(crag))

    def part_of(self, a: str, b: str) -> bool:
        return frozenset((a, b)) in self.parts or self.index.parent_only(a) != self.index.parent_only(b)


def route_names(rec: dict) -> list[str]:
    """The record's name and the other route names its source gives (alternate_names of=route)."""
    alts = [a["value"] for a in rec.get("alternate_names") or [] if a.get("of") == "route"]
    return list(dict.fromkeys([_v(rec.get("name")) or ""] + alts))


def crag_alt_names(rec: dict) -> list[str]:
    return [a["value"] for a in rec.get("alternate_names") or [] if a.get("of") == "crag"]


def summary(rec: dict, ref: str) -> dict:
    """The matching agent's view of one record."""
    g = _v(rec.get("grade"))
    ln = _v(rec.get("length"))
    desc = _v(rec.get("description"))
    return {"ref": ref, "source": rec["source"], "url": rec["source_url"], "name": _v(rec["name"]),
            "crag": _v(rec.get("crag")), "sector": _v(rec.get("sector")),
            "grade": (f"{g['value']} ({g['system']})" if g.get("system") else g["value"]) if g else None,
            "length": f"{ln['value']:g} {ln['unit']}" if ln else None,
            "pitches": _v(rec.get("pitch_count")), "first_ascent": _v(rec.get("first_ascent")),
            "description": desc[:400] if desc else None,
            "link_up": _v(rec.get("link_up")) or None}


def agent_input(keys: list[str], recs: dict) -> dict:
    return {"records": [summary(recs[k], f"r{i + 1}") for i, k in enumerate(keys)]}


# ---------------------------------------------------------------- candidates

def _same_crag(a: dict, b: dict, cmap: CragMap | None = None) -> str | bool | None:
    """"exact" (same crag name, both only the parent, or a human-confirmed crag group),
    "variant" (the distinguishing names match: may be one crag, not confirmed), "part" (one is part
    of the other), "coords" (points within 1.5 km), False (different), None (not stated)."""
    cmap = cmap or CragMap()
    na, nb = _v(a.get("crag")), _v(b.get("crag"))
    if cmap.rejected_pair(na, nb):
        return False
    if na and nb:
        if cmap.key(na) == cmap.key(nb):
            return "exact"
        if cmap.part_of(na, nb):
            return "part"
        if cmap.index.same(na, nb, crag_alt_names(a), crag_alt_names(b)):
            return "variant"
    pa, pb = point(a), point(b)
    if pa and pb:
        return "coords" if km(pa, pb) <= 1.5 else False
    if na and nb:
        return False
    return None


def soft_agree(a: dict, b: dict) -> bool:
    """At least one of length, pitch count or first ascensionists agrees."""
    la, lb = metres(_v(a.get("length"))), metres(_v(b.get("length")))
    if la and lb and max(la, lb) / min(la, lb) <= 1.5:
        return True
    pa, pb = _v(a.get("pitch_count")), _v(b.get("pitch_count"))
    if pa and pb and abs(pa - pb) <= max(2, 0.3 * max(pa, pb)):
        return True
    fa, fb = _v(a.get("first_ascent")), _v(b.get("first_ascent"))
    return bool(fa and fb and name_similarity(fa, fb) >= 0.6)


def figures(a: dict, b: dict) -> tuple[int, int, bool]:
    """(agreeing, disagreeing, strongly_off) over length, pitches, grade band."""
    agree = disagree = 0
    off = False
    la, lb = metres(_v(a.get("length"))), metres(_v(b.get("length")))
    if la and lb:
        r = max(la, lb) / min(la, lb)
        agree += r <= 1.5
        disagree += r > 1.5
        off |= r > 3
    pa, pb = _v(a.get("pitch_count")), _v(b.get("pitch_count"))
    if pa and pb:
        agree += abs(pa - pb) <= max(2, 0.3 * max(pa, pb))
        disagree += abs(pa - pb) > max(2, 0.3 * max(pa, pb))
    ga, gb = _v(a.get("grade")), _v(b.get("grade"))
    xa, xb = grades.position_of(ga), grades.position_of(gb)
    if xa is not None and xb is not None:
        agree += abs(xa - xb) <= 1.0
        disagree += abs(xa - xb) > 1.0
        off |= abs(xa - xb) > 2.5
    return agree, disagree, off


def candidates(recs: dict, cmap: CragMap | None = None) -> list[tuple[str, str, float]]:
    """Pairs (key_a, key_b, name similarity) that could be the same route."""
    keys = sorted(recs)
    kinds = {}
    for k in keys:  # other route names on the same crag (or with no crag stated)
        crag = fold(_v(recs[k].get("crag")))
        names = {" ".join(name_tokens(_v(r["name"]))) for r in recs.values()
                 if not crag or not _v(r.get("crag")) or fold(_v(r.get("crag"))) == crag} - {""}
        kinds[k] = kind(recs[k], sorted(names))
    out = []
    for i, ka in enumerate(keys):
        for kb in keys[i + 1:]:
            a, b = recs[ka], recs[kb]
            (kda, pta), (kdb, ptb) = kinds[ka], kinds[kb]
            if a["source"] == b["source"] or kda != kdb or (pta and ptb and pta != ptb):
                continue
            crag = _same_crag(a, b, cmap)
            if crag is False:
                continue
            agree, disagree, off = figures(a, b)
            soft = soft_agree(a, b)
            best = None
            for na in route_names(a):       # any name of one against any name of the other
                for nb in route_names(b):
                    ns = name_similarity(na, nb)
                    if (is_generic(na) or is_generic(nb)) and crag != "exact":
                        continue            # the generic rule applies to each name on its own
                    if ns >= 0.85 and is_distinctive(na) and is_distinctive(nb):
                        pass                # the agent decides, however the figures clash
                    elif crag == "variant":
                        continue            # unconfirmed crag variants: distinctive names only
                    elif crag in (None, "part") and (ns < 0.85 or not soft):
                        continue
                    elif not (ns >= 0.85 or (ns >= 0.55 and agree >= 1 and not off and agree >= disagree)):
                        continue
                    best = ns if best is None else max(best, ns)
            if best is not None:
                out.append((ka, kb, best))
    return out


def components(keys, pairs) -> list[list[str]]:
    parent = {k: k for k in keys}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b, _ in pairs:
        parent[find(a)] = find(b)
    comps: dict[str, list[str]] = {}
    for k in sorted(keys):
        comps.setdefault(find(k), []).append(k)
    return list(comps.values())


# ---------------------------------------------------------------- routing

def route(output: dict, n: int, threshold: float) -> tuple[str, list[int]]:
    """Agent output -> ("propose"|"separate"|"human", indices kept). Shared with the scorer."""
    keep = [i for i in range(n) if f"r{i + 1}" not in set(output.get("exclude", []))]
    if output["verdict"] == "same" and output["score"] >= threshold and len(keep) >= 2:
        return "propose", keep
    if output["verdict"] == "different" and output["score"] <= 1 - threshold:
        return "separate", []
    if len(keep) < 2 and output["verdict"] != "unsure":
        return "separate", []
    return "human", list(range(n))


# ---------------------------------------------------------------- storage

def _prefix(rid):
    return ids.research_prefix(rid)


def group_id(keys) -> str:
    return "g-" + hashlib.sha1("\n".join(sorted(keys)).encode()).hexdigest()[:12]


def _gkey(rid, gid):
    return f"{_prefix(rid)}/match/groups/{gid}.json"


def threshold(rid) -> float:
    k = f"{_prefix(rid)}/match/config.json"
    return float(store.read_json(k).get("threshold", DEFAULT_THRESHOLD)) if store.exists(k) else DEFAULT_THRESHOLD


def load_records(rid) -> dict:
    """The current native records (latest extraction run per capture) by key."""
    from research.stages import extract
    return extract.current_records(rid)


def _current(rid) -> list[str]:
    k = f"{_prefix(rid)}/match/current.json"
    return store.read_json(k)["groups"] if store.exists(k) else []


def _set_current(rid, keys) -> None:
    store.write_json(f"{_prefix(rid)}/match/current.json",
                     {"research_id": rid, "groups": sorted(dict.fromkeys(keys))})


def identity(key: str) -> str:
    """Stable identity of a native record across re-extractions: <source>/<capture id>/<route slug>
    for page records (extract/<source>/<capture>/<run>/<slug>.json), <source>/<id> for the
    database records written flat (extract/<source>/<id>.json)."""
    rest = key.split("/extract/", 1)[-1].removesuffix(".json").split("/")
    return "/".join(rest[:2] + rest[3:]) if len(rest) == 4 else "/".join(rest)


def _write_group(rid, run, actor, members, state, score, reasons, thr, *, stage_actor=None,
                 decided_by=None, gate_=None, crags=None, relation=None, gid=None, extra=None,
                 force=False) -> str:
    gid = gid or (crag_group_id(crags, relation) if crags else group_id(members))
    key = _ckey(rid, gid) if crags else _gkey(rid, gid)
    if not force and store.exists(key) and store.read_json(key)["state"] in DECIDED and decided_by is None:
        return key  # a human decision stands
    members = sorted(members)
    doc = {"id": gid, "research_id": rid, "roster_route": None, "records": members,
           "score": score, "threshold": thr, "reasons": reasons, "state": state,
           "proposed_by": stage_actor or actor, "decided_by": decided_by,
           "decided_at": lineage.now() if decided_by else None}
    if not crags:
        doc["identities"] = [identity(k) for k in members]
    doc.update(extra or {})
    if crags:
        doc.update(kind="crag", crags=list(crags) if relation == "part_of" else sorted(crags),
                   relation=relation or "same")
    validate("match-group", doc)
    return lineage.write_json(key, doc, research_id=rid, run=run, stage="match", actor=actor,
                              derived_from=sorted(members), gate=gate_)


def crag_group_id(crags, relation=None) -> str:
    tag = "part_of\n" if relation == "part_of" else ""
    return "c-" + hashlib.sha1((tag + "\n".join(sorted(crags))).encode()).hexdigest()[:12]


def _ckey(rid, gid):
    return f"{_prefix(rid)}/match/crags/{gid}.json"


def _crag_current(rid) -> list[str]:
    k = f"{_prefix(rid)}/match/crags.json"
    return store.read_json(k)["groups"] if store.exists(k) else []


def _set_crag_current(rid, keys, run, actor) -> None:
    lineage.write_json(f"{_prefix(rid)}/match/crags.json",
                       {"research_id": rid, "groups": sorted(dict.fromkeys(keys))},
                       research_id=rid, run=run, stage="match", actor=actor, derived_from=sorted(set(keys)))


def component_sig(members) -> str:
    return hashlib.sha1("\n".join(sorted(members)).encode()).hexdigest()[:16]


def _judged(rid) -> set | None:
    """Signatures of the components the last run settled (None before the first such run)."""
    k = f"{_prefix(rid)}/match/components.json"
    return set(store.read_json(k)["components"]) if store.exists(k) else None


def config(rid) -> dict:
    k = f"{_prefix(rid)}/match/config.json"
    return store.read_json(k) if store.exists(k) else {}


# ---------------------------------------------------------------- actions

_RID = {"research_id": {"type": "string"}}


def _crag_groups(rid, run_id, actor, recs, mass) -> tuple[list[str], CragMap, int]:
    """Write proposed crag groups (no agent), supersede stale proposals, and return the live crag
    group keys plus the map route candidates use (confirmed groups only)."""
    index = CragIndex(recs, mass)
    pairs = crag_pairs(recs, mass, index)
    existing = {k: store.read_json(k) for k in _crag_current(rid)}
    rejected = [g["crags"] for g in existing.values() if g["state"] == "rejected"]
    confirmed = [g["crags"] for g in existing.values() if g["state"] == "confirmed" and g.get("relation") != "part_of"]
    confirmed_parts = [g["crags"] for g in existing.values() if g["state"] == "confirmed" and g.get("relation") == "part_of"]
    keys = [k for k, g in existing.items() if g["state"] in DECIDED]
    new: set[str] = set()

    def members(names):
        return sorted(k for k, r in recs.items() if _v(r.get("crag")) in names)

    def write(names, reasons, relation):
        key = _write_group(rid, run_id, actor, members(names), "proposed", None, reasons, None,
                           crags=names, relation=relation)
        keys.append(key)
        if store.read_json(key)["state"] == "proposed":
            new.add(key)

    same = [p for p in pairs if p[2] == "name"]
    for comp in components(sorted({n for a, b, _ in same for n in (a, b)}), same):
        if len(comp) >= 2:
            how = sorted({f"{a} ~ {b}: same distinguishing name" for a, b, _ in same if a in comp and b in comp})
            write(comp, ["one crag? (code: no agent, never merged automatically)"] + how[:20], "same")
    for child, parent, _ in (p for p in pairs if p[2] == "part_of"):
        write([child, parent], [f"is {child!r} part of {parent!r}? (points within 400 m, or the name states "
                                "the parent; code: no agent, never merged automatically)"], "part_of")
    superseded = 0
    for k, g in existing.items():   # earlier proposals this run did not make again: superseded
        if g["state"] == "proposed" and k not in new:
            store.write_json(k, {**g, "state": "superseded",
                                 "reasons": g["reasons"] + [f"superseded by match run {run_id}"]})
            keys.append(k)
            superseded += 1
        elif g["state"] == "superseded":
            keys.append(k)
    _set_crag_current(rid, keys, run_id, actor)
    cmap = CragMap(index, rejected, confirmed, confirmed_parts)
    cmap.superseded = superseded
    return keys, cmap, len(new)


def remap(rid: str, actor: dict) -> dict:
    """Carry live route groups across re-extractions. A member whose record was superseded by its
    capture's latest run is replaced by the new record of the same identity, state kept, the change
    logged in the group's `remaps`. When the latest run lost that route, or holds a route the old
    run did not, a confirmed or mapped group becomes `needs_recheck` (a human re-confirms) and an
    undecided group is dropped so its records go back through candidate generation."""
    current = load_records(rid)
    by_ident = {identity(k): k for k in current}
    out = {"remapped": 0, "needs_recheck": 0, "dropped": 0, "run": None}
    live, changed = _current(rid), {}
    run = None

    def idents_of_run(key):  # identities in the extraction run folder a record key belongs to
        folder = key.rsplit("/", 1)[0]
        sk = f"{folder}/_summary.json"
        return {identity(k) for k in store.read_json(sk)["records"]} if store.exists(sk) else set()

    for gk in live:
        g = store.read_json(gk)
        stale = [k for k in g["records"] if k not in current]
        if not stale:
            continue
        run = run or lineage.start_run(rid, "match", actor, {"remap": True})
        out["run"] = run
        new = {k: by_ident.get(identity(k)) for k in stale}
        gone = [k for k, n in new.items() if n is None]
        caps = {identity(k).rsplit("/", 1)[0] for k in stale}
        group_ids = {identity(k) for k in g["records"]}
        added = sorted(i for k in stale for i in ({identity(c) for c in current
                                                   if identity(c).rsplit("/", 1)[0] in caps} - idents_of_run(k))
                       if i not in group_ids)
        log = list(g.get("remaps") or []) + [
            {"at": lineage.now(), "run": run, "old": k, "new": n,
             **({"note": "route no longer in the latest extraction"} if n is None else {})} for k, n in new.items()]
        members = sorted({new.get(k) or k for k in g["records"]})
        keep = {"remaps": log}
        if g.get("decided_at"):
            keep["decided_at"] = g["decided_at"]
        if not gone and not (added and g["state"] in ("confirmed", "manual")):
            changed[gk] = _write_group(rid, run, actor, members, g["state"], g["score"], g["reasons"],
                                       g.get("threshold"), stage_actor=g["proposed_by"],
                                       decided_by=g.get("decided_by"), gid=g["id"], extra=keep, force=True)
            out["remapped"] += 1
        elif g["state"] in ("confirmed", "manual", "needs_recheck"):
            why = (f"re-extraction: {len(gone)} member route(s) no longer in the latest run" if gone else
                   f"re-extraction: the page now also holds {', '.join(added[:3])}")
            changed[gk] = _write_group(rid, run, actor, members, "needs_recheck", g["score"],
                                       g["reasons"] + [why + "; a human re-confirms"], g.get("threshold"),
                                       stage_actor=g["proposed_by"], decided_by=g.get("decided_by"),
                                       gid=g["id"], extra=keep, force=True)
            out["needs_recheck"] += 1
        else:
            changed[gk] = None   # undecided: back through candidate generation
            out["dropped"] += 1
    if changed:
        _set_current(rid, [changed.get(k, k) for k in live if changed.get(k, k)])
    return out


@action("match.remap", stage="match", summary="Carry match groups across re-extractions (also run by match.run and normalise.run)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"], "properties": {**_RID}})
def remap_action(actor, research_id):
    return {"research_id": research_id, **remap(research_id, actor)}


@action("match.run", stage="match", summary="Pair records across sources, score them with the matching agent, write proposed / needs_mapping / single groups (and proposed crag groups); eval-gated: ungated=true to run anyway",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**_RID, "model": {"type": "string"},
                               "ungated": {"type": "boolean", "description": "run although the matching agent has not passed its test-split eval; agent-judged groups are stamped gate=ungated"},
                               "max_calls": {"type": "integer", "minimum": 0, "description": "agent calls this run may make (default 40); the rest is needs_mapping"},
                               "max_group": {"type": "integer", "minimum": 2, "description": "largest group sent to the agent in one call (default 6, or match/config.json max_group)"}}})
def run(actor, research_id, model=None, ungated=False, max_calls=DEFAULT_MAX_CALLS, max_group=None):
    try:
        return _run(actor, research_id, model, ungated, max_calls, max_group)
    finally:
        progress.clear(research_id, "match")     # what it was doing is shown only while it runs


def _run(actor, research_id, model, ungated, max_calls, max_group):
    rid = research_id
    g_ = gate.check("matching", ungated)
    cfg = config(rid)
    thr = float(cfg.get("threshold", DEFAULT_THRESHOLD))
    cap = int(max_group or cfg.get("max_group", DEFAULT_MAX_GROUP))
    progress.say(rid, "match", "Starting: following earlier groups to the latest reading of each page")
    remapped = remap(rid, actor)
    progress.say(rid, "match", "Loading the records")
    recs = load_records(rid)
    mass = massifs(rid)
    settled, kept, known = set(), [], {}
    for gk in _current(rid):
        g = store.read_json(gk)
        if g["state"] in ("confirmed", "manual", "needs_recheck"):
            settled |= set(g["records"])
            kept.append(gk)
        elif not any(r.startswith("not checked") for r in g["reasons"]) and g.get("threshold") in (thr, None):
            for k in g["records"]:
                known[k] = (gk, set(g["records"]))
    run_id = lineage.start_run(rid, "match", actor, {"records": len(recs), "gate": g_, "max_calls": max_calls})
    progress.say(rid, "match", "Finding crags that may be the same crag", detail=f"{len(recs)} records")
    crag_keys, cmap, crags_proposed = _crag_groups(rid, run_id, actor, recs, mass)
    counts_crag = {"crag_groups_superseded": cmap.superseded}
    open_recs = {k: v for k, v in recs.items() if k not in settled}
    progress.say(rid, "match", "Finding records that may be the same route", detail=f"{len(open_recs)} records")
    pairs = candidates(open_recs, cmap)
    agent = {"kind": "agent", "name": "matching"}
    written = list(kept)
    counts = {"proposed": 0, "needs_mapping": 0, "single": 0, "agent_calls": 0,
              "not_checked_call_cap": 0, "not_checked_too_big": 0, "unchanged": 0}

    seen_before = _judged(rid)
    seen_now: list[str] = []

    def unchanged(members) -> bool:
        """The same component was settled by an earlier run and its groups are all still live:
        no new call. (Without the earlier run's component list: only a component one live
        group covers exactly.)"""
        sig = component_sig(members)
        seen_now.append(sig)
        if not all(k in known for k in members):
            return False
        groups = {known[k][0] for k in members}
        if set().union(*(known[k][1] for k in members)) != set(members):
            return False
        if seen_before is None and len(groups) > 1:
            return False
        if seen_before is not None and sig not in seen_before:
            return False
        written.extend(sorted(groups))
        counts["unchanged"] += 1
        return True

    def single(k, why, judged=False):
        written.append(_write_group(rid, run_id, actor, [k], "single", None, [why], thr,
                                    gate_=g_ if judged else None))
        counts["single"] += 1

    def unchecked(members, why, key):
        written.append(_write_group(rid, run_id, actor, members, "needs_mapping", None, [why], thr))
        counts["needs_mapping"] += 1
        counts[key] += 1

    def judge(members):
        if counts["agent_calls"] >= max_calls:
            return unchecked(members, CALL_CAP, "not_checked_call_cap")
        progress.say(rid, "match", "Comparing records", done=at[0], total=at[1],
                     detail=f"the matching agent is comparing {len(members)} records")
        out = agents.run_agent("matching", agent_input(members, recs), call=CALL, model=model)
        counts["agent_calls"] += 1
        decision, keep = route(out, len(members), thr)
        reasons = list(out["reasons"])
        if decision == "propose":
            grp = [members[i] for i in keep]
            written.append(_write_group(rid, run_id, actor, grp, "proposed", out["score"], reasons, thr,
                                        stage_actor=agent, gate_=g_))
            counts["proposed"] += 1
            for k in members:
                if k not in grp:
                    single(k, f"excluded by the matching agent from {group_id(grp)}", judged=True)
        elif decision == "separate":
            for k in members:
                single(k, "matching agent: different from " + ", ".join(m for m in members if m != k), judged=True)
        else:
            written.append(_write_group(rid, run_id, actor, members, "needs_mapping", out["score"], reasons,
                                        thr, stage_actor=agent, gate_=g_))
            counts["needs_mapping"] += 1

    comps = components(open_recs, pairs)
    at = [0, len(comps)]     # for the run card: groups of records compared so far, and in all
    for i, comp in enumerate(comps):
        at[0] = i
        progress.say(rid, "match", "Comparing records", done=at[0], total=at[1],
                     detail=f"{len(pairs)} possible pairs among {len(open_recs)} records")
        if unchanged(comp):
            continue
        if len(comp) == 1:
            single(comp[0], "no candidate in other sources")
            continue
        parts = [comp]
        if len(comp) > cap:  # split by crag, keeping only candidate links inside each crag
            buckets: dict = {}
            for k in comp:
                buckets.setdefault(cmap.key(_v(recs[k].get("crag"))) or "", []).append(k)
            parts = []
            for bk in buckets.values():
                inside = set(bk)
                parts += components(bk, [p for p in pairs if p[0] in inside and p[1] in inside])
        for part in parts:
            if len(part) > 1 and unchanged(part):
                continue
            if len(part) == 1:
                single(part[0], "no candidate in other sources on its crag")
            elif len(part) > cap:
                unchecked(part, f"not checked: {len(part)} records are more than the group cap of {cap}",
                          "not_checked_too_big")
            else:
                judge(part)
    progress.say(rid, "match", "Saving the groups", detail=f"{len(written)} groups")
    _set_current(rid, written)
    lineage.write_json(f"{_prefix(rid)}/match/components.json",
                       {"research_id": rid, "components": sorted(set(seen_now))},
                       research_id=rid, run=run_id, stage="match", actor=actor)
    return {"research_id": rid, "run": run_id, "records": len(recs), "candidate_pairs": len(pairs),
            "threshold": thr, "gate": g_, "crag_groups": len(crag_keys), "crag_groups_proposed": crags_proposed,
            "remap": remapped, **counts_crag, **counts}


@action("match.list", stage="match", summary="List the live match groups (kind route, the default, or crag), optionally by state",
        params={"type": "object", "additionalProperties": False, "required": ["research_id"],
                "properties": {**_RID, "state": {"type": "string"}, "kind": {"enum": ["route", "crag"]}}})
def list_groups(actor, research_id, state=None, kind="route"):
    keys = _crag_current(research_id) if kind == "crag" else _current(research_id)
    groups = [{**store.read_json(k), "key": k} for k in keys]
    keep = [g for g in groups if (g["state"] != "superseded" if state is None else g["state"] == state)]
    labels = {}
    if kind == "route":      # what code can say about each group, for listing and filtering only; nothing is stored
        from research.stages import normalise
        recs = load_records(research_id)
        for g in keep:       # only the groups listed: labels of the others were worked out and dropped
            lab = normalise.labels({k: recs[k] for k in g.get("records", []) if k in recs})
            labels[g["id"]] = {"kinds": sorted({x["code"] for x in lab["kinds"]}), "forms": sorted({x["code"] for x in lab["forms"]})}
    # superseded crag proposals are kept on disk, shown only when asked for
    return {"research_id": research_id, "groups": keep, "labels": {g["id"]: labels[g["id"]] for g in keep if g["id"] in labels}}


def _load_group(rid, gid) -> dict:
    k = _ckey(rid, gid) if gid.startswith("c-") else _gkey(rid, gid)
    if not store.exists(k):
        raise LookupError(f"no match group {gid!r}")
    return store.read_json(k)


def _gold(actor, rid, gid, action_name, members, label, clusters) -> None:
    recs = load_records(rid)
    members = [m for m in members if m in recs]
    if len(members) < 2:
        return
    inp = agent_input(members, recs)
    refs = {k: f"r{i + 1}" for i, k in enumerate(members)}
    cl = [[refs[k] for k in c if k in refs] for c in clusters] if clusters else None
    item = {"id": "h-" + hashlib.sha1(f"{rid}|{gid}|{action_name}|{lineage.now()}|{len(store.read_jsonl(HUMAN_GOLD))}".encode()).hexdigest()[:12],
            "input": inp, "expected": {"label": label, "clusters": cl},
            "meta": {"from": "human", "action": action_name, "research_id": rid, "group": gid,
                     "actor": actor, "at": lineage.now()}}
    store.append_jsonl(HUMAN_GOLD, item)


def _replace(rid, drop: set, add: list) -> None:
    _set_current(rid, [k for k in _current(rid) if k not in drop] + add)


def _overlapping(rid, members, but=()) -> list[str]:
    return [k for k in _current(rid) if k not in but and set(store.read_json(k)["records"]) & set(members)]


def _decide_crag(actor, rid, g, state, reason=None) -> dict:
    """A human says these crag names are (confirmed) or are not (rejected) one crag."""
    if g["state"] != "proposed":
        raise ValueError(f"crag group {g['id']} is {g['state']}")
    run = lineage.start_run(rid, "match", actor, {state: g["id"]})
    key = _write_group(rid, run, actor, g["records"], state, None,
                       g["reasons"] + [f"{state} by {actor['name']}" + (f": {reason}" if reason else "")], None,
                       stage_actor=g["proposed_by"], decided_by=actor, crags=g["crags"],
                       relation=g.get("relation"))
    _set_crag_current(rid, [k for k in _crag_current(rid) if k != key] + [key], run, actor)
    return {"research_id": rid, "group": key, "state": state, "kind": "crag"}


@action("match.confirm", stage="match", summary="Human confirms a proposed or needs-mapping group as one route",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "group_id"],
                "properties": {**_RID, "group_id": {"type": "string"}}})
def confirm(actor, research_id, group_id):
    require_human(actor, "confirming a match")
    rid = research_id
    g = _load_group(rid, group_id)
    if g.get("kind") == "crag":
        return _decide_crag(actor, rid, g, "confirmed")
    if g["state"] not in ("proposed", "needs_mapping", "needs_recheck") or len(g["records"]) < 2:
        raise ValueError(f"group {group_id} is {g['state']} with {len(g['records'])} record(s); cannot confirm")
    if g["state"] == "needs_recheck":
        current = load_records(rid)
        gone = [k for k in g["records"] if k not in current]
        if gone:
            raise ValueError(f"group {group_id} still holds superseded records {gone}: map the route by hand "
                             "(match.map) or reject it")
    run = lineage.start_run(rid, "match", actor, {"confirm": group_id})
    key = _write_group(rid, run, actor, g["records"], "confirmed", g["score"],
                       g["reasons"] + [f"confirmed by {actor['name']}"], g.get("threshold"),
                       stage_actor=g["proposed_by"], decided_by=actor, gid=g["id"],
                       extra={"remaps": g["remaps"]} if g.get("remaps") else None)
    _replace(rid, set(_overlapping(rid, g["records"], but=[key])), [key])
    _gold(actor, rid, group_id, "confirm", g["records"], "same", [g["records"]])
    return {"research_id": rid, "group": key, "state": "confirmed"}


@action("match.reject", stage="match", summary="Human rejects a group, or removes one member from it ('that is the link-up, not this route')",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "group_id"],
                "properties": {**_RID, "group_id": {"type": "string"}, "remove": {"type": "string"},
                               "reason": {"type": "string"}}})
def reject(actor, research_id, group_id, remove=None, reason=None):
    require_human(actor, "rejecting a match")
    rid = research_id
    g = _load_group(rid, group_id)
    if g.get("kind") == "crag":
        if remove is not None:
            raise ValueError("a crag group is rejected whole; map routes by hand instead")
        return _decide_crag(actor, rid, g, "rejected", reason)
    if g["state"] not in ("proposed", "needs_mapping", "confirmed", "manual", "needs_recheck"):
        raise ValueError(f"group {group_id} is {g['state']}; nothing to reject")
    if remove is not None and remove not in g["records"]:
        raise ValueError(f"{remove!r} is not in group {group_id}")
    run = lineage.start_run(rid, "match", actor, {"reject": group_id, "remove": remove})
    why = [f"rejected by {actor['name']}" + (f": {reason}" if reason else "")]
    if remove:
        why.append(f"removed {remove}")
    key = _write_group(rid, run, actor, g["records"], "rejected", g["score"], g["reasons"] + why,
                       g.get("threshold"), stage_actor=g["proposed_by"], decided_by=actor, gid=g["id"])
    add = []
    if remove:
        rest = [k for k in g["records"] if k != remove]
        add.append(_write_group(rid, run, actor, [remove], "single", None, [f"removed from {group_id} by a human"], None))
        if len(rest) >= 2:
            add.append(_write_group(rid, run, actor, rest, "proposed", None,
                                    [f"what remains of {group_id} after a human removed {remove}; needs confirming"],
                                    g.get("threshold"), stage_actor=actor))
        else:
            add += [_write_group(rid, run, actor, [k], "single", None, [f"left alone after {group_id} was split"], None)
                    for k in rest]
        clusters = [rest, [remove]]
    else:
        add += [_write_group(rid, run, actor, [k], "single", None, [f"from rejected group {group_id}"], None)
                for k in g["records"]]
        clusters = None
    _replace(rid, {_gkey(rid, group_id)}, add)
    _gold(actor, rid, group_id, "reject", g["records"], "different", clusters)
    return {"research_id": rid, "group": key, "state": "rejected", "added": add}


@action("match.map", stage="match", summary="Human builds or edits a group by hand (records = native record keys)",
        params={"type": "object", "additionalProperties": False, "required": ["research_id", "records"],
                "properties": {**_RID, "records": {"type": "array", "minItems": 2, "items": {"type": "string"}},
                               "replaces": {"type": "string", "description": "group id this mapping edits"},
                               "reason": {"type": "string"}}})
def map_records(actor, research_id, records, replaces=None, reason=None):
    require_human(actor, "mapping records by hand")
    rid = research_id
    recs = load_records(rid)
    missing = [k for k in records if k not in recs]
    if missing:
        raise LookupError(f"not native records: {missing}")
    run = lineage.start_run(rid, "match", actor, {"map": records, "replaces": replaces})
    key = _write_group(rid, run, actor, records, "manual", None,
                       [f"mapped by {actor['name']}" + (f": {reason}" if reason else "")], None, decided_by=actor)
    drop = set(_overlapping(rid, records, but=[key]))
    if replaces:
        drop.add(_gkey(rid, replaces))
    # records of dropped groups that are not in the new mapping stand alone again
    leftovers = {k for d in drop if store.exists(d) for k in store.read_json(d)["records"]} - set(records)
    add = [key] + [_write_group(rid, run, actor, [k], "single", None, ["left over after a manual mapping"], None)
                   for k in sorted(leftovers)]
    _replace(rid, drop, add)
    _gold(actor, rid, group_id(records), "map", records, "same", [records])
    return {"research_id": rid, "group": key, "state": "manual"}

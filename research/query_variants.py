"""Per-route search query variants, and the mechanical checks used to measure them.

    variants(route, crag, languages, *, cfg=None, enabled_only=True) -> [variant]
        variant = {"template": "route+crag/de", "shape": "route+crag", "lang": "de",
                   "query": '"Via Comici" Grosse Zinne', "name": "Via Comici", "crag_name": "Grosse Zinne"}
    is_about(result, route, crag, cfg=None) -> (bool, why)
    guess_lang(title, snippet, url, *, ignore=(), cfg=None) -> "it" | "de" | "en" | ... | None

Pure functions: no network, no store. The templates and the local climbing words live in
research/query_templates.json (configurable by the owner; see its "_doc"). A route is a
roster route ({"name", "other_names" or "alternate_names", "grade", "first_ascent"?}); a
crag is a roster crag ({"name", "other_names"}).

Crag names per language: every crag name is cut into tower names ("Tre Cime di Lavaredo -
Cima Grande" -> "Cima Grande"; "Cima Grande di Lavaredo / Grosse Zinne" -> both halves;
"Monte Paterno (Paternkofel)" -> both) and each is given a language by the marker words of
the config ("cima" -> it, "...zinne" -> de). A language with no name of its own uses the
crag's first name. Variants with the same query text are produced once (the first language
wins), so a language with no name of its own does not repeat another language's search.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

CONFIG_FILE = Path(__file__).resolve().parent / "query_templates.json"


def load_config(path: Path | str | None = None) -> dict:
    return json.loads(Path(path or CONFIG_FILE).read_text())


def fold(s: str | None) -> str:
    """Accent- and case-folded words separated by single spaces ("Große Zinne" -> "grosse zinne")."""
    s = (s or "").replace("ß", "ss").replace("ẞ", "ss")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"[a-z0-9]+", s))


def _has(hay: str, needle: str) -> bool:
    """Whole-word phrase match on folded text."""
    return bool(needle) and f" {needle} " in f" {hay} "


def word_slug(word: str) -> str:
    return fold(word).replace(" ", "-")


# --- names ----------------------------------------------------------------------

def route_names(route: dict, cfg: dict | None = None) -> list[str]:
    """Route name then alternate names, folded duplicates dropped."""
    out, seen = [], set()
    for n in [route.get("name")] + list(route.get("alternate_names") or route.get("other_names") or []):
        if n and fold(n) and fold(n) not in seen:
            seen.add(fold(n))
            out.append(n.strip())
    return out


def tower_names(crag: dict) -> list[str]:
    """Every name of the crag cut to the tower: the part after the last " - ", each side of
    " / ", and a name in brackets on its own. Order kept, folded duplicates dropped."""
    out, seen = [], set()
    for full in [crag.get("name")] + list(crag.get("other_names") or crag.get("alternate_names") or []):
        if not full:
            continue
        parts = []
        for m in re.finditer(r"\(([^)]+)\)", full):
            parts.append(m.group(1))
        base = re.sub(r"\([^)]*\)", " ", full)
        base = base.split(" - ")[-1]
        parts = [p for p in base.split(" / ")] + parts
        for p in parts:
            p = re.sub(r"\s+", " ", p).strip(" \"'")
            if p and fold(p) not in seen:
                seen.add(fold(p))
                out.append(p)
    return out


def name_lang(name: str, cfg: dict) -> str | None:
    """The language a tower name is written in, by the config's marker words, else None."""
    toks = fold(name).split()
    for lang, lc in cfg["languages"].items():
        marks = [fold(m) for m in lc.get("name_markers") or []]
        if lc.get("name_markers_suffix"):
            if any(t.endswith(m) for t in toks for m in marks):
                return lang
        elif any(t in marks for t in toks):
            return lang
    return None


def crag_name_for(crag: dict, lang: str, cfg: dict) -> str:
    names = tower_names(crag)
    for n in names:
        if name_lang(n, cfg) == lang:
            return n
    return names[0] if names else (crag.get("name") or "")


def _grade(route: dict) -> str | None:
    g = route.get("grade")
    if isinstance(g, dict):
        return g.get("value") or None
    return g or None


def _fa(route: dict) -> str | None:
    fa = route.get("first_ascent") or route.get("first_ascensionists")
    if isinstance(fa, dict):
        fa = fa.get("value") or fa.get("who")
    if isinstance(fa, list):
        fa = ", ".join(str(x) for x in fa if x)
    return str(fa).strip() or None if fa else None


# --- variants -------------------------------------------------------------------

def disabled(template_id: str, cfg: dict, config_id: str | None = None) -> bool:
    """Off by its full id ("route+via/it"), its shape ("route+via") or its config entry's id
    ("route+word" switches off every per-word template)."""
    off = set(cfg.get("disabled") or [])
    return template_id in off or template_id.split("/")[0] in off or (config_id in off if config_id else False)


def all_template_ids(languages: list[str], cfg: dict | None = None) -> list[str]:
    """Every template id the config can produce for these languages (before routes)."""
    cfg = cfg or load_config()
    out = []
    for t in cfg["templates"]:
        langs = languages[:1] if t.get("once") else languages
        for lang in langs:
            words = (cfg["languages"].get(lang) or cfg["languages"]["en"])["words"]
            if t.get("each_word"):
                out += [f"{t['id'].replace('word', word_slug(w))}/{lang}" for w in words]
            else:
                out.append(f"{t['id']}/{lang}")
    return out


def variants(route: dict, crag: dict, languages: list[str], *, cfg: dict | None = None,
             enabled_only: bool = True) -> list[dict]:
    """Labelled query variants for one route, in config order then language order."""
    cfg = cfg or load_config()
    names = route_names(route, cfg)
    if not names:
        return []
    alts = names[1:1 + int(cfg.get("max_altnames", 2))]
    grade, fa = _grade(route), _fa(route)
    out, seen = [], set()
    for t in cfg["templates"]:
        langs = languages[:1] if t.get("once") else languages
        for lang in langs:
            lc = cfg["languages"].get(lang) or cfg["languages"]["en"]
            crag_name = crag_name_for(crag, lang, cfg)
            fill = {"route": names[0], "crag": crag_name, "words": " ".join(lc["words"]),
                    "grade": grade, "fa": fa}
            rows = []
            if "{altname}" in t["query"]:
                for i, a in enumerate(alts):
                    rows.append((t["id"], {**fill, "altname": a}, a, i))
            elif t.get("each_word"):
                for w in lc["words"]:
                    rows.append((t["id"].replace("word", word_slug(w)), {**fill, "word": w}, names[0], 0))
            else:
                rows.append((t["id"], fill, names[0], 0))
            for shape, values, used, idx in rows:
                need = re.findall(r"{(\w+)}", t["query"])
                if any(not values.get(k) for k in need):
                    continue          # no grade, no first ascent, ...: not produced
                tid = f"{shape}/{lang}"
                if enabled_only and disabled(tid, cfg, t["id"]):
                    continue
                q = t["query"].format(**{k: values.get(k) or "" for k in need})
                q = re.sub(r"\s+", " ", q).strip()
                if q.lower() in seen:
                    continue
                seen.add(q.lower())
                out.append({"template": tid, "shape": shape, "lang": lang, "query": q, "name": used,
                            "name_index": idx, "crag_name": crag_name})
    return out


# --- measuring --------------------------------------------------------------------

def core_name(name: str, cfg: dict) -> str:
    """The name without generic climbing words ("Via Comici" -> "comici", "Voie Cassin" -> "cassin")."""
    generic = {fold(w) for w in cfg.get("generic_route_words") or []}
    return " ".join(t for t in fold(name).split() if t not in generic)


def is_about(result: dict, route: dict, crag: dict, cfg: dict | None = None) -> tuple[bool, str]:
    """Mechanical: is this search result about the route? On the folded title + snippet:
    the route name or an alternate name appears whole (accent- and case-folded), or the
    name without its generic words ("comici") appears together with one of the crag's
    tower names. Returns (yes, why)."""
    cfg = cfg or load_config()
    text = fold(f"{result.get('title') or ''} {result.get('snippet') or ''}")
    for n in route_names(route, cfg):
        if _has(text, fold(n)):
            return True, f"name: {n}"
    towers = [fold(t) for t in tower_names(crag)]
    tower = next((t for t in towers if _has(text, t)), None)
    if tower:
        for n in route_names(route, cfg):
            c = core_name(n, cfg)
            if len(c) >= 4 and c != fold(n) and _has(text, c):
                return True, f"core name '{c}' with crag '{tower}'"
    return False, "no route name in title or snippet"


def guess_lang(title: str, snippet: str, url: str = "", *, ignore=(), cfg: dict | None = None) -> str | None:
    """A rough page language from title + snippet stopwords (names in `ignore` removed
    first, so "Cima Grande di Lavaredo" does not make an English page Italian) plus one
    point for a country domain. None when nothing points anywhere."""
    cfg = cfg or load_config()
    text = f" {fold(title)} {fold(snippet)} "
    for n in sorted({fold(x) for x in ignore if x}, key=len, reverse=True):
        if n:
            text = text.replace(f" {n} ", " ")
    toks = text.split()
    host = re.sub(r"^https?://", "", url or "").split("/")[0].lower()
    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    scores = {}
    for lang, lc in cfg["languages"].items():
        sw = {fold(w) for w in lc.get("stopwords") or []}
        s = sum(1 for t in toks if t in sw)
        if tld and tld in (lc.get("tlds") or []) and tld not in ("com", "org"):
            s += 1
        scores[lang] = s
    best = max(scores.values()) if scores else 0
    if best == 0:
        return None
    top = [lang for lang, s in scores.items() if s == best]
    return top[0] if len(top) == 1 else None

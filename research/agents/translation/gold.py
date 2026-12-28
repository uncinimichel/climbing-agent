"""Build the translation gold set from camptocamp.org (public API, CC BY-SA text).

No reference translations: the gold is the source passage itself plus what must survive
(scorer.py checks invariants between source and English). Everything fetched stays in the
git-ignored store:

    _gold/c2c-cache/<sha1>.json          raw API responses (one per request)
    _gold/translation/items.jsonl        {"id", "source": "camptocamp", "input": {"language", "fields": [{id, text}]},
                                          "expected": {"language", "source", "fields": [
                                              {"id", "text", "protected": [names], "descent": bool}]}}
    _gold/translation/split.json         stable-hash 50/50 {"dev": [...], "test": [...]}

Requests go through ingest/sources/camptocamp.py (its User-Agent and its one-per-second
throttle), no login; an HTTP 403 or 429 stops the run. Passages are chosen for numbers,
grades and descent wording, about 30 per language (it, de, fr, es). Routes on the Tre Cime,
the Vajolet towers and the Sella group are excluded (end-to-end gold lives there).

    agent/.venv/bin/python research/agents/translation/gold.py [--per-lang 30]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.core import store  # noqa: E402

OUT = "_gold/translation"
CACHE = "_gold/c2c-cache"
LANGS = ("it", "de", "fr", "es")
EXCLUDE = re.compile(r"tre cime|drei zinnen|lavaredo|cima grande|cima piccola|cima ovest|vajolet|"
                     r"\bsella\b|sellat|pordoi|ciavazes|fermeda", re.I)
DESCENT_WORDS = re.compile(
    r"discesa|doppi[ae]|calat[ae]|scender|abstieg|abseil|abklett|descente|rappel|descend|"
    r"d[ée]sescal|descenso|r[áa]pel|destrep|bajar|retour", re.I)
APPROACH_WORDS = re.compile(r"approche|accesso|avvicinamento|zustieg|zugang|aproximaci|acceso|access", re.I)
GRADE = re.compile(r"(?<![\w])(?:[3-9][abc][+-]?|(?:XI|IX|X|VIII|VII|VI|IV|V|III|II)[+-]?|A[0-4]\+?|"
                   r"(?:PD|AD|TD|ED)[+-]?|5\.\d{1,2}[a-d]?)(?![\w])")
NUM = re.compile(r"\d+")


def _cache_key(path: str, params: dict | None) -> str:
    raw = path + "?" + json.dumps(params or {}, sort_keys=True)
    return f"{CACHE}/{hashlib.sha1(raw.encode()).hexdigest()}.json"


OFFLINE = False  # build(offline=True): cache only, a missing response is an error


def get(path: str, params: dict | None = None) -> dict:
    """One API request, cached; stops the whole run when the site refuses us."""
    key = _cache_key(path, params)
    if store.exists(key):
        return store.read_json(key)
    if OFFLINE:
        raise KeyError(f"not cached (offline build): {path} {params}")
    from ingest.sources import camptocamp as c2c
    try:
        doc = c2c._get(path, params)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise SystemExit(f"camptocamp refused us (HTTP {e.code}); stopping")
        raise
    store.write_json(key, doc)
    return doc


# -- c2c markup to plain text ------------------------------------------------------------

def render(desc: str) -> list[tuple[str, str]]:
    """Description -> [(heading, paragraph)], markup stripped, L#/R# numbered as the site does."""
    out, heading, buf = [], "", []
    counters = {"L": 0, "R": 0}

    def flush():
        txt = "\n".join(buf).strip()
        if txt:
            out.append((heading, txt))
        buf.clear()
    for line in (desc or "").splitlines():
        s = line.strip()
        if s.startswith("#") and not re.match(r"#\s*\d", s):
            flush()
            heading = s.lstrip("#").strip()
            continue
        if not s:
            flush()
            continue
        m = re.match(r"^([LR])#([~=]?)\s*(.*)$", s)
        if m:
            k, mod, rest = m.groups()
            if mod != "=":
                counters[k] += 1
            label = f"{k}{counters[k]}"
            cells = [c.strip() for c in rest.split("|") if c.strip()]
            s = label + (": " + ", ".join(cells) if cells else "")
        s = re.sub(r"\[\[[^|\]]*\|([^\]]*)\]\]", r"\1", s)          # [[routes/1|text]]
        s = re.sub(r"\[\[([^\]]*)\]\]", r"\1", s)
        s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)              # [text](url)
        s = re.sub(r"\{#[^}]*\}|\[/?(?:url|img|b|i|u|center|color)[^\]]*\]", "", s)
        s = re.sub(r"[*_]{2,}|^[>!]+\s*|^[-*]\s+", "", s).strip()
        if s:
            buf.append(s)
    flush()
    return out


def section_id(heading: str, text: str) -> str:
    head = heading + " " + text[:40]
    if DESCENT_WORDS.search(heading) or re.match(r"\W*(discesa|abstieg|descente|descenso|r[aá]pel|rappel)", text, re.I):
        return "descent.text"
    if APPROACH_WORDS.search(head):
        return "approach.text"
    return "description"


STOP = {"it": {"il", "la", "di", "che", "per", "con", "alla", "della", "sulla", "dopo", "poi", "si", "una", "dal"},
        "de": {"der", "die", "das", "und", "zum", "zur", "mit", "dem", "den", "nach", "ist", "auf", "über", "bis"},
        "fr": {"le", "la", "les", "et", "du", "des", "sur", "puis", "au", "est", "une", "dans", "pour", "par"},
        "es": {"el", "los", "las", "y", "del", "por", "con", "hasta", "una", "para", "luego", "desde", "al", "pues"}}


def language_ok(text: str, lang: str) -> bool:
    """camptocamp locales sometimes hold another language's text: keep a passage only when
    its own language's function words outnumber every other's."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    hits = {k: sum(w in v for w in words) for k, v in STOP.items()}
    return hits[lang] > 0 and all(hits[lang] > n for k, n in hits.items() if k != lang)


def is_table(text: str) -> bool:
    return bool(re.match(r"[LR]\d+:", text))


def richness(text: str) -> float:
    return (len(NUM.findall(text)) + 2 * len(GRADE.findall(text)) + 3 * len(DESCENT_WORDS.findall(text))
            + 4 * len(PLACE.findall(text)))


# a generic place word, then the proper name; the generic word may be translated ("Rifugio
# Brentei" -> "Brentei hut"), the proper part may not
PLACE = re.compile(
    r"\b(?:Rifugio|Bivacco|Monte|Punta|Cima|Torre|Campanile|Pizzo|Piz|Passo|Forcella|Sasso|Val|Valle|Lago|"
    r"Refuge|Mont|Pointe|Pic|Aiguille|Dent|Col|Tête|Lac|Vallon|Refugio|Pico|Peña|Collado|Barranco|Sierra|"
    r"Puig|Penya|Serra|Hütte|Spitze|Joch|Scharte|Kopf|Turm|Alm|Tal)\s+"
    r"((?:(?:di|del|della|dei|delle|de|du|des|la|le|les|del|von|am|im)\s+)?"
    r"[A-ZÀ-ÖØ-Ý][\w'’-]{2,}(?:\s+[A-ZÀ-ÖØ-Ý][\w'’-]{2,})?)")


def protected(text: str, names: list[str]) -> list[str]:
    """Names the passage writes verbatim: the route title and associated waypoints, and the
    proper part of names after a generic place word."""
    found = {n.strip() for n in names if n and len(n.strip()) >= 4 and n.strip() in text}
    for m in PLACE.finditer(text):
        core = re.sub(r"^(?:di|del|della|dei|delle|de|du|des|la|le|les|von|am|im)\s+", "", m.group(1))
        found.add(core)
    seen = []
    for n in sorted(found, key=len, reverse=True):
        if not any(n in s for s in seen):
            seen.append(n)
    return sorted(seen)


def candidates(lang: str, pages: int) -> list[int]:
    ids = []
    for p in range(pages):
        d = get("/routes", {"act": "rock_climbing", "l": lang, "crtyp": "multi", "limit": 100,
                            "offset": 100 * p})
        for doc in d["documents"]:
            if lang not in (doc.get("available_langs") or []):
                continue
            titles = " ".join((loc.get("title_prefix") or "") + " " + (loc.get("title") or "")
                              for loc in doc["locales"])
            areas = " ".join(loc.get("title") or "" for a in doc.get("areas", []) for loc in a.get("locales", []))
            if EXCLUDE.search(titles) or EXCLUDE.search(areas):
                continue
            ids.append(doc["document_id"])
        if len(d["documents"]) < 100:
            break
    return ids


def passages(route: dict, lang: str) -> list[dict]:
    loc = next((x for x in route["locales"] if x["lang"] == lang), None)
    if not loc or not loc.get("description"):
        return []
    names = [loc.get("title") or "", loc.get("title_prefix") or ""]
    for w in route.get("associations", {}).get("waypoints", []):
        names += [x.get("title") or "" for x in w.get("locales", [])]
    if EXCLUDE.search(" ".join(names)):
        return []
    out = []
    for heading, text in render(loc["description"]):
        if not 120 <= len(text) <= 900 or "http" in text or not language_ok(text, lang):
            continue
        sid = section_id(heading, text)
        out.append({"route": route["document_id"], "lang": lang, "field": sid, "text": text,
                    "protected": protected(text, names), "score": richness(text),
                    "descent": sid == "descent.text" or bool(DESCENT_WORDS.search(text))})
    return out


SECOND_PER_HALF = 20


def second_site() -> tuple[list[dict], dict]:
    """Passages of a second site (Spanish descent and approach rows of the pages
    gold_topics.adopt chose), on the half those pages have there. Without them one site is
    the whole test, and the judging rules let no single site decide."""
    from research.agents import gold_topics
    rows, split = [], {"dev": [], "test": []}
    for topic in ("descent", "approach"):
        items, halves = gold_topics.second_site(topic)
        for half, ids in halves.items():
            pool = [r for r in items if r["id"] in ids and r["expected"].get("section")]
            pool.sort(key=lambda r: (-richness(r["expected"]["section"]), r["id"]))
            for r in pool[:SECOND_PER_HALF // 2]:
                text = r["expected"]["section"]
                iid = f"tr-es-{r['id']}-{topic}"
                field = {"id": f"{topic}.text", "text": text}
                rows.append({"id": iid, "source": r["source"], "kind": r["kind"], "domain": r["domain"],
                             "input": {"language": "es", "fields": [field]},
                             "expected": {"language": "es", "source": {"site": r["domain"], "license": "private", "url": r["input"]["url"]},
                                          "fields": [{**field, "protected": protected(text, [r["expected"]["route"]]), "descent": topic == "descent"}]}})
                split[half].append(iid)
    return rows, split


def extend() -> dict:
    """Put the second site's passages into the stored gold; every other item stays as it is."""
    more, halves = second_site()
    old = [x for x in store.read_bytes(f"{OUT}/items.jsonl").decode().splitlines() if x.strip()]
    old = [x for x in old if json.loads(x)["source"] == "camptocamp"]
    keep = {json.loads(x)["id"] for x in old}
    split = store.read_json(f"{OUT}/split.json")
    store.write_bytes(f"{OUT}/items.jsonl", ("\n".join(old + [json.dumps(r, ensure_ascii=False) for r in more]) + "\n").encode())
    split = {h: [i for i in split[h] if i in keep] + halves[h] for h in ("dev", "test")}
    store.write_json(f"{OUT}/split.json", split)
    return {h: len(v) for h, v in split.items()}


def build(per_lang: int = 30, max_routes: int = 100, pages: int = 3, offline: bool = False) -> dict:
    global OFFLINE
    OFFLINE = offline
    rows = []
    for lang in LANGS:
        pool = []
        for rid in candidates(lang, pages)[:max_routes]:
            route = get(f"/routes/{rid}")
            ps = sorted(passages(route, lang), key=lambda p: -p["score"])
            # per route at most one descent passage and one other, prose before pitch tables
            for want in (True, False):
                grp = [p for p in ps if p["descent"] == want and p["score"] >= 6]
                prose = [p for p in grp if not is_table(p["text"])]
                if prose or grp:
                    pool.append((prose or grp)[0])
        max_tables = per_lang // 2
        pick, tables = [], 0
        half = per_lang // 2
        for want, quota in ((True, half), (False, per_lang)):
            for p in sorted([p for p in pool if p["descent"] == want], key=lambda p: -p["score"]):
                if len(pick) >= quota or (want and sum(q["descent"] for q in pick) >= half):
                    break
                if is_table(p["text"]):
                    if tables >= max_tables:
                        continue
                    tables += 1
                pick.append(p)
        for p in pick:
            iid = f"tr-{lang}-{p['route']}-{hashlib.sha1(p['text'].encode()).hexdigest()[:6]}"
            rows.append({"id": iid, "source": "camptocamp", "kind": "database", "domain": "camptocamp.org",
                         "input": {"language": lang, "fields": [{"id": p["field"], "text": p["text"]}]},
                         "expected": {"language": lang,
                                      "source": {"site": "camptocamp.org", "license": "CC BY-SA",
                                                 "url": f"https://www.camptocamp.org/routes/{p['route']}/{lang}"},
                                      "fields": [{"id": p["field"], "text": p["text"],
                                                  "protected": p["protected"], "descent": p["descent"]}]}})
    rows.sort(key=lambda r: r["id"])
    split = {"dev": [], "test": []}
    for r in rows:   # stable hash: the same item lands in the same half on every rebuild
        h = int(hashlib.sha256(r["id"].encode()).hexdigest(), 16)
        split["dev" if h % 2 == 0 else "test"].append(r["id"])
    store.write_bytes(f"{OUT}/items.jsonl",
                      "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
    store.write_json(f"{OUT}/split.json", split)
    extend()
    by = {lang: sum(r["input"]["language"] == lang for r in rows) for lang in LANGS}
    return {"items": len(rows), "by_lang": by, "descent": sum(r["expected"]["fields"][0]["descent"] for r in rows),
            "dev": len(split["dev"]), "test": len(split["test"])}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-lang", type=int, default=30)
    ap.add_argument("--max-routes", type=int, default=100)
    ap.add_argument("--offline", action="store_true", help="cache only, no requests")
    ap.add_argument("--second-site", action="store_true", help="only add the second site's passages to the stored gold")
    a = ap.parse_args()
    print(extend() if a.second_site else build(a.per_lang, a.max_routes, offline=a.offline))

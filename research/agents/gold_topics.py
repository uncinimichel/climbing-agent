"""Gold for the descent, approach and protection agents, from sites whose own structure
marks those sections, then validated by a person.

What is mechanical truth (taken from the site's structure, no reading by hand):

    camptocamp     a route page's prose has headed sections ("Approche", "Descente",
                   "Zustieg", "Abstieg", "Avvicinamento", "Discesa" ...) and a gear
                   section of its own: the text under each heading IS that section.
    multi-pitch    the owner's record marks "Approach" and "Descent" parts of its text,
                   and gives the approach time shown in the page's box. HOLD-OUT source.

From that, each topic's gold says for one page: is the section stated, and its exact text.
A scorer can then check that an agent found the section, quoted only from inside it, and
returned nothing when the page has none (`stated` is None, not False, when the page has no
such heading but mentions the topic elsewhere: that case is not judged).

What needs a PERSON: the facts inside a section (how many abseils, how long, which rope;
what the belays are). The builder only PROPOSES them (numbers found by pattern in the
descent section; sentences with protection words), and `serve` opens a local sheet where
a person corrects and confirms each page and topic. Only confirmed values are scored.

    agent/.venv/bin/python research/agents/gold_topics.py build
    agent/.venv/bin/python research/agents/gold_topics.py translate     # English reading aids
    agent/.venv/bin/python research/agents/gold_topics.py serve [--port 8767]

build writes research-data/_gold/<topic>/items.jsonl + split.json (git-ignored) for
descent, approach and protection, with the split of the extraction gold (camptocamp) and
multi-pitch always held back. The sheet shows text of private captures: local only.
"""
from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from research.core import store  # noqa: E402
from research.stages import extract  # noqa: E402

GOLD = "_gold"
SOURCE_ITEMS = f"{GOLD}/extraction/items.jsonl"
SOURCE_SPLIT = f"{GOLD}/extraction/split.json"
LABELS = f"{GOLD}/topics-labels.json"
TOPICS = ("descent", "approach", "protection")
HEADS = {
    "approach": ("approche", "accès", "acces", "approach", "access", "avvicinamento", "accesso", "acceso",
                 "aproximación", "aproximacion", "zugang", "zustieg", "anmarsch"),
    "descent": ("descente", "retour", "descent", "return", "discesa", "rientro", "descenso", "bajada", "abstieg",
                "absteig", "rückkehr", "rückweg", "decent"),
}
MENTIONS = {
    "descent": re.compile(r"rappel|abseil|doppi[ae]|r[áa]pel|descen|discesa|scend|abstieg|bajada|bajar|rückweg|"
                          r"walk off|way down|redescen|absteig", re.I),
    "approach": re.compile(r"approche|approach|avvicinamento|aproximaci|zustieg|zugang|parking|parcheggio|parkplatz|"
                           r"aparcamiento|car park|accès|acceso|accesso", re.I),
    "protection": re.compile(r"spit|bolt|parabolt|piton|clavo|chiod|haken|friend|coinceur|nuts?\b|fisurero|"
                             r"équip|equip|attrezz|relais|sosta|soste|reuni[óo]n|belay|stand\b|stände|cordino|sangle|"
                             r"dégaine|rinvii|express|cintas", re.I),
}
GEAR_HEADS = ("matériel", "materiel", "gear", "material", "materiale", "ausrüstung", "equipment", "equipo")
NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4,
       "cinq": 5, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
       "zwei": 2, "drei": 3, "vier": 4, "fünf": 5}
ABSEIL = r"(?:abseils?|rappels?|raps?|doppie|doppia|calate|calata|r[áa]peles|r[áa]pel|abseiler|abseilstellen|abseillängen|mal abseilen)"
ROPE = r"(?:ropes?|cordes?|corde|corda|cuerdas?|seile?|doppelseil|halbseile?)"


def ws(s) -> str:
    return extract.ws(s or "")


def head_topic(heading: str) -> str | None:
    first = re.sub(r"[^\w\s]", " ", heading.lower()).split()
    for topic, words in HEADS.items():
        if first and first[0] in words:
            return topic
    return "gear" if first and first[0] in GEAR_HEADS else None


def heading_sections(text: str) -> dict[str, str]:
    """The text under each heading of the cleaned page that names a topic: {"approach",
    "descent", "gear"}. A section runs to the next heading of the same or a higher level.
    Two sections of one topic are joined (an approach in two parts)."""
    lines = text.split("\n")
    heads = [(i, len(m.group(1)), m.group(2)) for i, x in enumerate(lines) for m in [re.match(r"(#{1,6})\s+(.*)", x)] if m]
    out: dict[str, list[str]] = {}
    for n, (i, level, title) in enumerate(heads):
        topic = head_topic(title)
        if not topic:
            continue
        end = next((j for j, lv, _ in heads[n + 1:] if lv <= level), len(lines))
        body = "\n".join(lines[i + 1:end]).strip()
        if body:
            out.setdefault(topic, []).append(body)
    return {k: "\n\n".join(v) for k, v in out.items()}


def marked_sections(html: str, text: str) -> dict[str, str]:
    """multi-pitch: the parts of the owner's text marked <strong>Approach</strong> /
    <strong>Descent</strong>. A part is kept only when the page text shows it."""
    from research.integration_eval import strip_html
    parts = re.split(r"<strong>([^<]{2,60})</strong>", html or "")
    out: dict[str, list[str]] = {}
    for label, body in zip(parts[1::2], parts[2::2]):
        low = label.lower()
        topic = "descent" if re.search(r"descent|decent|abseil", low) else \
            "approach" if re.search(r"approach|approch|parking|chairlift|shuttle|hike", low) else None
        body = ws(strip_html(body)).lstrip(":–- ").strip()
        if topic and len(body) > 20 and body[:60] in ws(text):
            out.setdefault(topic, []).append(body)
    return {k: "\n\n".join(v) for k, v in out.items()}


def stated(topic: str, section: str | None, text: str) -> bool | None:
    """True with a section; False when the page never mentions the topic; None (not
    judged) when there is no section but the page mentions it somewhere."""
    if section:
        return True
    return None if MENTIONS[topic].search(text) else False


# --- coordinates (they belong with approach and parking, and with the descent) ------------
COORD = re.compile(r"(?<![\d.])-?\d{1,3}\.\d{4,}(?!\d)")


def numbers_in_text(text: str) -> list[float]:
    """Every coordinate-like number the page shows (decimal degrees). An agent that returns
    a coordinate not among them invented it."""
    return sorted({float(x) for x in COORD.findall(text or "")})


def point_of(value) -> list[float] | None:
    """"46.6189, 12.3027" or [46.6189, 12.3027] -> [lat, lng]; None when it is not a pair."""
    nums = [float(x) for x in re.findall(r"-?\d{1,3}(?:\.\d+)?", value)] if isinstance(value, str) else list(value or [])
    return [float(nums[0]), float(nums[1])] if len(nums) == 2 else None


def site_point(item: dict, text: str) -> list[float] | None:
    """The route's position from the site's own data, only when the page shows it
    (multi-pitch.com's records; its pages link the position on a map)."""
    if item.get("source") != "multi-pitch":
        return None
    rec = _mp_record(item) or {}
    pt = point_of(str((rec.get("climbData") or {}).get("geoLocation") or ""))
    shown = numbers_in_text(text)
    return pt if pt and all(any(abs(x - n) < 1e-6 for n in shown) for x in pt) else None


# --- proposals for a person (never gold until confirmed) ----------------------------------

def _n(word: str) -> int | None:
    return int(word) if word.isdigit() else NUM.get(word.lower())


def propose_descent(section: str | None) -> dict:
    """Numbers found by pattern in the descent section: a starting point for the person."""
    out = {"abseil_count": None, "rope_length_m": None, "abseils": {}}
    if not section:
        return out
    m = re.search(rf"\b(\d{{1,2}}|{'|'.join(NUM)})\s+(?:\w+\s+)?{ABSEIL}", section, re.I)
    if m:
        out["abseil_count"] = _n(m.group(1))
    m = re.search(rf"{ROPE}\s+(?:\w+\s+){{0,3}}?(?:de |da |von |of )?(\d{{2,3}})\s?m\b|(\d{{2,3}})\s?m\s+(?:\w+\s+)?{ROPE}", section, re.I)
    if m:
        out["rope_length_m"] = int(m.group(1) or m.group(2))
    lens = [int(x) for x in re.findall(rf"{ABSEIL}[^.\n]{{0,25}}?(\d{{2,3}})\s?m\b", section, re.I)]
    lens += [int(x) for x in re.findall(rf"(\d{{2,3}})\s?m\s+{ABSEIL}", section, re.I)]
    if lens and len(lens) <= 8:
        out["abseils"] = {str(i + 1): v for i, v in enumerate(lens)}
    return out


def propose_protection(text: str) -> dict:
    """Sentences that carry protection words, sorted by what they seem to speak of."""
    out = {"style": [], "fixed_gear": [], "belays": []}
    for s in re.split(r"(?<=[.!?])\s+|\n+", text):
        s = s.strip()
        if not (15 < len(s) < 260) or not (extract.protection_tags(s) or MENTIONS["protection"].search(s)):
            continue
        low = s.lower()
        part = "belays" if re.search(r"relais|sosta|soste|reuni[óo]n|belay|stand\b|stände|standplatz", low) else \
            "style" if re.search(r"équip|equip|attrezz|eingerichtet|bolted|terrain d'aventure|semi", low) else "fixed_gear"
        if s not in out[part] and len(out[part]) < 6:
            out[part].append(s)
    return out


# --- building the items ---------------------------------------------------------------------

def read_labels() -> dict:
    return store.read_json(LABELS) if store.exists(LABELS) else {}


def _mp_record(item: dict) -> dict | None:
    from research.agents.extraction import gold_multipitch as M
    cid = str((item.get("meta") or {}).get("climb_id") or "")
    return M.local_records().get(cid)


def facts_of(item: dict) -> dict | None:
    """The mechanical truth for one extraction gold item: route name, the three sections,
    and what the builder proposes inside them. None for a source without such structure."""
    text = item["input"]["text"]
    name = item["expected"]["routes"][0]["name"]
    if item.get("source") == "camptocamp":
        sec = heading_sections(text)
        time = None
    elif item.get("source") == "multi-pitch":
        rec = _mp_record(item)
        if not rec:
            return None
        cd = rec.get("climbData") or {}
        sec = marked_sections(cd.get("approach") or "", text)
        t = f"{cd.get('approachTime')}min" if str(cd.get("approachTime") or "").isdigit() else None
        time = t if t and t in text else None
    else:
        return None
    return {"route": name, "sections": {k: sec.get(k) for k in ("approach", "descent", "gear")}, "approach_time": time,
            "site_point": site_point(item, text), "numbers_in_text": numbers_in_text(text),
            "proposed": {"descent": propose_descent(sec.get("descent")), "protection": propose_protection(text)}}


def expected(topic: str, f: dict, text: str, label: dict | None) -> dict:
    """One item's expected value for one topic; a person's confirmed label fills the facts."""
    lab = (label or {}).get(topic) or {}
    ok = bool(lab.get("confirmed"))
    if topic == "descent":
        sec = f["sections"]["descent"]
        e = {"route": f["route"], "stated": stated("descent", sec, text), "section": sec, "validated": ok,
             "abseil_count": None, "rope_length_m": None, "abseils": {},
             "numbers_in_text": f.get("numbers_in_text") or [],
             "points": [p for p in (point_of(x) for x in lab.get("points") or []) if p] if ok else None}
        if ok:
            e.update({k: lab.get(k) for k in ("abseil_count", "rope_length_m")}, abseils=lab.get("abseils") or {})
            if lab.get("stated") is not None:
                e["stated"] = lab["stated"]
        return e
    if topic == "approach":
        sec = f["sections"]["approach"]
        st = stated("approach", sec, text)
        # "the page says nothing about an approach" cannot be told by pattern: an approach is
        # often plain prose with none of the usual words (found 2026-12-04: on 12 of 22 such
        # tuning pages the agent was right and the gold wrong). Only a person can say no.
        # coordinates: the site's own point when the page shows it; else only a person's
        pts = [p for p in (point_of(x) for x in lab.get("points") or []) if p] if ok else \
            ([f["site_point"]] if f.get("site_point") else None)
        e = {"route": f["route"], "stated": None if st is False else st, "section": sec, "time": f["approach_time"],
             "validated": ok, "numbers_in_text": f.get("numbers_in_text") or [], "points": pts}
        if ok and lab.get("stated") is not None:
            e["stated"] = lab["stated"]
        return e
    sec = f["sections"]["gear"]
    return {"route": f["route"], "gear_stated": True if sec else None, "gear_section": sec, "validated": ok,
            "statements": {k: lab.get(k) or [] for k in ("style", "fixed_gear", "belays")} if ok else None}


def more_multipitch(have: set[str]) -> list[dict]:
    """multi-pitch.com pages the extraction gold left out for reasons that do not touch
    these topics (a pitch numbering it could not use, a grade shown in another system).
    Read from the builder's page cache, never fetched here; all held back."""
    from research.agents.extraction import gold_multipitch as M
    from research.agents.extraction import gold_web as W
    from research.stages.capture import clean_html
    out = []
    try:
        recs, cache = M.local_records(), W.PageCache(M.SITE, max_requests=0, offline=True)
        slugs = M.local_slugs()
    except (OSError, ValueError):
        return out
    for slug in slugs:
        url = f"{M.BASE}{slug}/"
        raw = cache.get(url)
        cid = M.climb_id(raw) if raw else None
        rec = recs.get(cid) if cid else None
        if not rec or f"mp-{cid}" in have or cid in M.INTEGRATION_IDS:
            continue
        cd = rec["climbData"]
        if cd.get("status") != "publish" or W.excluded_text(cd.get("routeName"), cd.get("cliff")):
            continue
        text = clean_html(raw, url, mode="minimal")
        name = ws(cd["routeName"])
        if name not in ws(text):
            continue
        out.append({"id": f"mp-{cid}", "source": "multi-pitch", "kind": "database", "domain": "multi-pitch.com",
                    "meta": {"climb_id": cid}, "expected": {"routes": [{"name": name}]},
                    "input": {"capture": f"{GOLD}/topics/mp-{cid}", "url": url, "language_hint": None, "text": text, "pictures": []}})
    return out


def source_items() -> tuple[list[dict], dict]:
    items = [json.loads(x) for x in store.read_bytes(SOURCE_ITEMS).decode().splitlines() if x.strip()]
    split = store.read_json(SOURCE_SPLIT)
    extra = more_multipitch({i["id"] for i in items})
    return items + extra, {"dev": list(split.get("dev", [])), "test": list(split.get("test", [])) + [i["id"] for i in extra]}


def build() -> dict:
    items, split = source_items()
    labels = read_labels()
    rows = {t: [] for t in TOPICS}
    for it in items:
        f = facts_of(it)
        if f is None:
            continue
        for t in TOPICS:
            rows[t].append({"id": it["id"], "source": it.get("source"), "kind": it.get("kind"), "domain": it.get("domain"),
                            "input": it["input"], "expected": expected(t, f, it["input"]["text"], labels.get(it["id"]))})
    report = {}
    for t, rs in rows.items():
        ids = {r["id"] for r in rs}
        store.write_bytes(f"{GOLD}/{t}/items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rs).encode())
        store.write_json(f"{GOLD}/{t}/split.json", {s: [i for i in split.get(s, []) if i in ids] for s in ("dev", "test")})
        key = "gear_stated" if t == "protection" else "stated"
        report[t] = {"items": len(rs), "with_section": sum(1 for r in rs if r["expected"].get(key) is True),
                     "stated_nowhere": sum(1 for r in rs if r["expected"].get(key) is False),
                     "validated": sum(1 for r in rs if r["expected"]["validated"]),
                     "by_source": {s: sum(1 for r in rs if r["source"] == s) for s in sorted({r["source"] for r in rs})}}
    return report


# --- the sheet --------------------------------------------------------------------------------

def cards(english: bool = True) -> list[dict]:
    from research.agents import reading_aid as aid
    cache = aid._load() if english else {}
    items, split = source_items()
    labels = read_labels()
    dev = set(split.get("dev", []))
    out = []
    for it in items:
        f = facts_of(it)
        if f is None:
            continue
        lab = labels.get(it["id"]) or {}
        d, p = f["proposed"]["descent"], f["proposed"]["protection"]
        out.append({
            "id": it["id"], "source": it.get("source"), "url": it["input"]["url"], "route": f["route"],
            "half": "tuning" if it["id"] in dev else "held back", "text": it["input"]["text"], "sections": f["sections"],
            "approach_time": f["approach_time"],
            "descent": lab.get("descent") or {"stated": stated("descent", f["sections"]["descent"], it["input"]["text"]),
                                              "abseil_count": d["abseil_count"], "rope_length_m": d["rope_length_m"],
                                              "abseils": d["abseils"], "confirmed": False},
            "approach": lab.get("approach") or {"stated": stated("approach", f["sections"]["approach"], it["input"]["text"]),
                                                "points": [f"{f['site_point'][0]}, {f['site_point'][1]}"] if f.get("site_point") else [],
                                                "confirmed": False},
            "coordinates_on_page": len(f.get("numbers_in_text") or []),
            "protection": lab.get("protection") or {**p, "confirmed": False},
            "note": lab.get("note") or ""})
    if english:
        out = [with_english(c, cache) for c in out]
    return sorted(out, key=lambda c: (c["half"] != "tuning", not c["sections"]["descent"], c["id"]))


def passages_of(card: dict) -> list[str]:
    """Everything on one card a person has to read: the three sections, the proposed
    protection statements, and the page text in pieces."""
    from research.agents import reading_aid as aid
    out = [card["sections"].get(k) for k in ("descent", "approach", "gear")]
    out += [s for k in ("style", "fixed_gear", "belays") for s in card["protection"].get(k) or []]
    return [p for p in out if p] + aid.chunks(card["text"])


def language_of(card: dict) -> str | None:
    from research.agents import reading_aid as aid
    m = re.match(r"c2c-\d+-([a-z]{2})$", card["id"])
    return m.group(1) if m else aid.language_of(card["text"])


def with_english(card: dict, cache: dict) -> dict:
    """The card plus English reading aids for what is not English or Italian."""
    from research.agents import reading_aid as aid
    lang = language_of(card)
    card["language"] = lang
    if lang in aid.SKIP or lang is None:
        card["english"] = None
        return card
    one = lambda t: aid.get(t, cache)                                   # noqa: E731
    parts = [one(c) for c in aid.chunks(card["text"])]
    card["english"] = {
        "sections": {k: one(card["sections"].get(k)) for k in ("descent", "approach", "gear")},
        "statements": {s: (one(s) or {}).get("english") for k in ("style", "fixed_gear", "belays")
                       for s in card["protection"].get(k) or []},
        "text": "".join((p or {}).get("english") or "[not translated yet]\n\n" for p in parts) if any(parts) else None}
    return card


def translate(log=print) -> dict:
    """Fill the English reading aids for every card (resumable; one agent call per batch)."""
    from research.agents import reading_aid as aid
    from research.core import agents
    done = pages = 0
    for c in cards(english=False):
        lang = language_of(c)
        if lang in aid.SKIP or lang is None:
            continue
        pages += 1
        try:
            done += aid.fill(passages_of(c), lang)
        except agents.UsageLimitError as e:
            return {"pages": pages, "passages_translated": done, "stopped": str(e)}
        except (agents.AgentError, ValueError) as e:
            log(f"{c['id']}: not translated ({str(e)[:120]})")
    return {"pages": pages, "passages_translated": done, "stopped": None}


def _int(v):
    try:
        return int(float(str(v).replace(",", ".")))
    except (TypeError, ValueError):
        return None


def save(entry: dict) -> None:
    iid = entry.get("id")
    if not isinstance(iid, str) or not iid:
        raise ValueError("no item id")
    d, a, p = entry.get("descent") or {}, entry.get("approach") or {}, entry.get("protection") or {}

    def tri(v):
        return v if v in (True, False) else None

    def pts(v):
        """Coordinates a person typed, kept as "lat, lng" strings; anything else is dropped."""
        rows = re.split(r"[;\n]+", v) if isinstance(v, str) else list(v or [])
        return [f"{p[0]}, {p[1]}" for p in (point_of(str(x)) for x in rows) if p]
    labels = read_labels()
    labels[iid] = {
        "descent": {"stated": tri(d.get("stated")), "abseil_count": _int(d.get("abseil_count")),
                    "rope_length_m": _int(d.get("rope_length_m")),
                    "abseils": {str(_int(k)): _int(v) for k, v in (d.get("abseils") or {}).items() if _int(k) and _int(v)},
                    "points": pts(d.get("points")), "confirmed": bool(d.get("confirmed"))},
        "approach": {"stated": tri(a.get("stated")), "points": pts(a.get("points")), "confirmed": bool(a.get("confirmed"))},
        "protection": {**{k: [str(s).strip() for s in p.get(k) or [] if str(s).strip()] for k in ("style", "fixed_gear", "belays")},
                       "confirmed": bool(p.get("confirmed"))},
        "note": str(entry.get("note") or "")}
    store.write_json(LABELS, labels)


PAGE = (Path(__file__).resolve().parent / "gold_topics.html")


def serve(port: int = 8767) -> None:
    class H(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            if self.path == "/":
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/data":
                self._send(200, json.dumps(cards(), ensure_ascii=False).encode(), "application/json")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):  # noqa: N802
            if self.path != "/save":
                return self._send(404, b"not found", "text/plain")
            try:
                save(json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0))))
                self._send(200, b"ok", "text/plain")
            except (ValueError, KeyError, TypeError) as e:
                self._send(400, str(e).encode(), "text/plain")

        def log_message(self, *a):
            pass

    print(f"topic gold sheet: http://127.0.0.1:{port}/  (saves to research-data/{LABELS})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["build", "serve", "translate"])
    ap.add_argument("--port", type=int, default=8767)
    a = ap.parse_args()
    if a.what == "build":
        print(json.dumps(build(), indent=1))
    elif a.what == "translate":
        print(json.dumps(translate()))
    else:
        serve(a.port)

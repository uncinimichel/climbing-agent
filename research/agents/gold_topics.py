"""Gold for the descent, approach and protection agents, from sites whose own structure
marks those sections, then validated by a person.

What is mechanical truth (taken from the site's structure, no reading by hand):

    camptocamp     a route page's prose has headed sections ("Approche", "Descente",
                   "Zustieg", "Abstieg", "Avvicinamento", "Discesa" ...) and a gear
                   section of its own: the text under each heading IS that section.
    multi-pitch    the owner's record marks "Approach" and "Descent" parts of its text,
                   and gives the approach time shown in the page's box. HOLD-OUT source.
    multilargo     each route page has labelled rows: "Accesos" (Cómo llegar, Aproximación,
                   Descenso), "Logística" (approach time, abseils, rope), "Ficha" (Material).
    enlavertical   each route page has a list of labelled rows (Descenso, Material necesario).
                   No approach row: that one stands on the sector page, not the route's.
The last two give CANDIDATES (`candidates`, below); `build` takes only the pages `adopt` chose.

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
descent, approach and protection, with the split of the routes gold (camptocamp) and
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
SOURCE_ITEMS = f"{GOLD}/routes/items.jsonl"
SOURCE_SPLIT = f"{GOLD}/routes/split.json"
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


# a pair in a map link is a point however few decimals it has ("query=38.625,-0.175")
LINK_POINT = re.compile(r"(?:query=|[?&]q=|[?&]ll=|/@|destination=|/\?)(-?\d{1,2}\.\d+),(-?\d{1,3}\.\d+)")


def numbers_in_text(text: str) -> list[float]:
    """Every coordinate-like number the page shows (decimal degrees). An agent that returns
    a coordinate not among them invented it."""
    pairs = [x for m in LINK_POINT.finditer(text or "") for x in m.groups()]
    return sorted({float(x) for x in COORD.findall(text or "") + pairs})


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
    from research.agents.routes_gold import gold_multipitch as M
    cid = str((item.get("meta") or {}).get("climb_id") or "")
    return M.local_records().get(cid)


def facts_of(item: dict) -> dict | None:
    """The mechanical truth for one routes gold item: route name, the three sections,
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


# decided 2026-12-27: the neighbouring route the abseils go down, lengths the page ties to no
# abseil, and the abseils made to reach the start (never part of the descent)
EXTRA = ("down_route", "other_lengths", "approach_abseils")


def expected(topic: str, f: dict, text: str, label: dict | None) -> dict:
    """One item's expected value for one topic; a person's confirmed label fills the facts."""
    lab = (label or {}).get(topic) or {}
    ok = bool(lab.get("confirmed"))
    if topic == "descent":
        sec = f["sections"]["descent"]
        e = {"route": f["route"], "stated": stated("descent", sec, text), "section": sec, "validated": ok,
             "abseil_count": None, "rope_length_m": None, "abseils": {}, "validated_by": lab.get("by") if ok else None,
             "numbers_in_text": f.get("numbers_in_text") or [],
             "points": [p for p in (point_of(x) for x in lab.get("points") or []) if p] if ok else None}
        if ok:
            e.update({k: lab.get(k) for k in ("abseil_count", "rope_length_m")}, abseils=lab.get("abseils") or {})
            if isinstance(lab.get("ways"), list):   # a person listed every way down with its own numbers
                e["ways"] = lab["ways"]
            e.update({k: lab[k] for k in EXTRA if k in lab})      # absent: a person said nothing about it, so it is not judged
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
    # the three questions are scored only where a PERSON answered them in the new form
    # (PROTECTION_FORMAT); the free-form labels of 2026-12-04 are not used
    answered = ok and lab.get("format") == PROTECTION_FORMAT and lab.get("by") == "human"
    return {"route": f["route"], "gear_stated": True if sec else None, "gear_section": sec, "validated": answered,
            "statements": {**{k: lab.get(k) or [] for k in ("style", "fixed_gear", "belays")},
                           **({"own_gear": lab["own_gear"]} if isinstance(lab.get("own_gear"), list) else {})} if answered else None}


def more_multipitch(have: set[str]) -> list[dict]:
    """multi-pitch.com pages the routes gold left out for reasons that do not touch
    these topics (a pitch numbering it could not use, a grade shown in another system).
    Read from the builder's page cache, never fetched here; all held back."""
    from research.agents.routes_gold import gold_multipitch as M
    from research.agents.routes_gold import gold_web as W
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
        more, halves = second_site(t)
        rs += more
        ids = {r["id"] for r in rs}
        store.write_bytes(f"{GOLD}/{t}/items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rs).encode())
        store.write_json(f"{GOLD}/{t}/split.json", {s: [i for i in split.get(s, []) + halves[s] if i in ids] for s in ("dev", "test")})
        key = "gear_stated" if t == "protection" else "stated"
        report[t] = {"items": len(rs), "with_section": sum(1 for r in rs if r["expected"].get(key) is True),
                     "stated_nowhere": sum(1 for r in rs if r["expected"].get(key) is False),
                     "validated": sum(1 for r in rs if r["expected"]["validated"]),
                     "by_source": {s: sum(1 for r in rs if r["source"] == s) for s in sorted({r["source"] for r in rs})}}
    return report


# --- candidate pages of further sites (2026-12-28) ------------------------------------------
# A gate needs a second site with enough pages. These parsers read the sections from two
# more sites' own labelled rows, on the cleaned text an agent reads. They write
# CANDIDATES. `adopt` chooses some and gives them a half; `build` then adds those.

ENLA = re.compile(r"^(?:Grado|Tipo de escalada|Orientaci\S{1,3}n|Longitud|Equipamiento|Descenso|Material necesario|Aperturista|"
                  r"Enlaces externos|Rese\S{1,3}ado por)$")
FICHA = {"grado (guía)", "libre", "libre (resto de la vía)", "artificial", "obligado", "longitud", "largos", "nº en croquis",
         "1ª ascensión", "material", "cuerda", "protección", "compromiso", "consenso comunidad"}
ACCESOS = re.compile(r"^(Cómo llegar|Aproximación|Dónde empieza|Parking|Descenso)(?: ?\(.*\))?$")
BOX_LINE = re.compile(r"^\W*(?:Rápel|Andando|Mixto)\b[^\n]*")            # the icon line over a descent row
# the way down told outside its own row: which words are "the section" is then arguable
ELSEWHERE = re.compile(r"\bse baja|\bbajar\b|\bbajada|descens|rapelable|rapelando|r[áa]peles", re.I)
# an editor's note in place of the facts ("do not publish a descent until ...")
NOTE = re.compile(r"\bno publicar\b|no confirmado|sin confirmar|verificar por escrito|pendiente de confirmar", re.I)
MINUTES = re.compile(r"^(\d{1,3} min)\b(?! ?[-–/])")


def blocks(text: str) -> dict[str, str]:
    """The text under each "## " heading of a cleaned page (the first of a name counts)."""
    out: dict[str, str] = {}
    for part in re.split(r"^## ", text, flags=re.M)[1:]:
        title, _, body = part.partition("\n")
        out.setdefault(title.strip(), re.split(r"^# ", body, flags=re.M)[0])
    return out


def label_rows(block: str, is_label) -> list[tuple[str, str]]:
    """(label, value) of the rows of a block where a label stands alone on its line and its
    value follows, up to the next label."""
    rows: list[list] = []
    for line in block.split("\n"):
        if is_label(line.strip()):
            rows.append([line.strip(), []])
        elif rows:
            rows[-1][1].append(line)
    return [(k, "\n".join(v).strip()) for k, v in rows]


def page_name(text: str) -> str | None:
    m = re.search(r"^# (.+)$", text, re.M)
    return m.group(1).strip() if m else None


def multilargo_facts(text: str) -> dict | None:
    b = blocks(text)
    logi = label_rows(b.get("Logística", ""), lambda x: x in ("Aproximación", "Rápeles", "Cuerda", "Descenso"))
    acc = label_rows(b.get("Accesos", ""), lambda x: bool(ACCESOS.match(x)))
    ficha = label_rows(b.get("Ficha", ""), lambda x: x.lower() in FICHA)
    of = lambda rows, word: [v for k, v in rows if k.startswith(word) and v]          # noqa: E731
    way, down = of(acc, "Aproximación"), of(acc, "Descenso")
    # the approach needs its own row; the drive, the start and the parking row belong to it
    # but do not make one. The descent needs its own row. The site's abseil and rope boxes
    # count only when the descent row repeats them in its first line ("Rápel 3 rápeles 60 m"):
    # the rope box alone may be the rope for climbing, or for an abseil on the way in.
    # with its row labels, as printed: a passage quoted across two rows holds the label between them
    approach = [f"{k}\n{v}" for k, v in acc if v and not k.startswith("Descenso")] + \
        [f"Aproximación\n{v}" for v in of(logi, "Aproximación")] if way else []
    head = BOX_LINE.match(down[0]).group(0) if down and BOX_LINE.match(down[0]) else ""
    told = down[0][len(head):].strip() if down else ""
    way = [] if NOTE.search(" ".join(v for k, v in acc if not k.startswith("Descenso"))) else way
    if not told or NOTE.search(told) or ELSEWHERE.search(b.get("Descripción", "") + b.get("Ficha", "").partition("\nCompromiso\n")[2].partition("\n\n")[0]):
        down = []                       # an icon alone or a note is no passage; or the page tells it in two places
    descent = down + [v for v in of(logi, "Rápeles") if v.split(" ·")[0] in head] + \
        [v for v in of(ficha, "Cuerda") if re.search(r"r[áa]pel|descen|baja", v, re.I)] if down else []
    gear = []
    for i, (k, v) in enumerate(ficha):
        if k == "Material" and v:
            gear.append(v + (f"\n\nCuerda\n{ficha[i + 1][1]}" if ficha[i + 1:] and ficha[i + 1][0] == "Cuerda" else ""))
    box = MINUTES.match((of(logi, "Aproximación") or [""])[0])
    prose = re.findall(r"(\d{1,3})\s?(?:min\w*|['’′])", " ".join(way), re.I)
    # the box's time is gold only when the prose gives no other one
    time = box.group(1) if box and all(f"{int(x)} min" == box.group(1) for x in prose) else None
    n, rope = re.search(r"(\d{1,2}) rápel", head), re.search(r"🪢\s*(\d{2,3}) m\b", head)
    return {"sections": {"approach": approach, "descent": descent, "gear": gear}, "approach_time": time,
            "told": {"descent": told, "approach": " ".join(way)},
            "box": {"abseil_count": int(n.group(1)) if n else None, "rope_length_m": int(rope.group(1)) if rope else None}}


def enlavertical_facts(text: str) -> dict | None:
    name = page_name(text)
    if not name:
        return None
    rows = dict(reversed(label_rows(text[text.index(f"# {name}"):], lambda x: bool(ENLA.match(x)))))
    one = lambda k: [rows[k]] if rows.get(k) else []                    # noqa: E731
    elsewhere = ELSEWHERE.search(text[text.index(f"# {name}"):].partition("\nGrado\n")[0])
    return {"name": re.sub(r"\s*\([^()]*\)$", "", name), "approach_time": None, "box": {},
            "sections": {"approach": [], "descent": [] if elsewhere else one("Descenso"), "gear": one("Material necesario")}}


CANDIDATE_SITES = {"multilargo": ("multilargo.com", multilargo_facts), "enlavertical": ("enlavertical.com", enlavertical_facts)}


def candidate_facts(source: str, text: str) -> dict | None:
    """The same shape as `facts_of`, for a page of a candidate site. A section is kept only
    when every part of it stands on the page as the agent reads it."""
    f = CANDIDATE_SITES[source][1](text)
    name = (f or {}).get("name") or page_name(text)
    if not f or not name:
        return None
    page = ws(text)
    sec = {k: "\n\n".join(v) if v and all(ws(x) in page for x in v) else None for k, v in f["sections"].items()}
    # the pattern reads the row's prose, never the icon line above it; the site's own boxes win
    prop = propose_descent((f.get("told") or {}).get("descent") or sec["descent"] if sec["descent"] else None)
    prop.update({k: v for k, v in f["box"].items() if v is not None} if sec["descent"] else {})
    if (prop["abseil_count"] or 0) > 20:          # "cuerda de 70 m. Rapelable": a length, not a count
        prop["abseil_count"] = None
    return {"route": name, "sections": sec, "approach_time": f["approach_time"], "site_point": None, "told": f.get("told") or {},
            "numbers_in_text": numbers_in_text(text), "proposed": {"descent": prop, "protection": propose_protection(text)}}


def candidate_url(source: str, raw: bytes, stem: str) -> str | None:
    """The page's own address, proved by the file name (a hash of the address it was read from)."""
    import hashlib
    t = raw.decode("utf-8", "replace")
    if source == "enlavertical":
        urls = [f"https://www.enlavertical.com/vias/view/{i}" for i in re.findall(r"/vias/edit/(\d+)", t)[:1]]
    else:
        urls = re.findall(r'<link[^>]*rel="canonical"[^>]*href="([^"]+)"', t)[:1]
    urls += [u.rstrip("/") for u in urls]
    return next((u for u in urls if hashlib.sha256(u.encode()).hexdigest()[:24] == stem), None)


def url_id(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).split("?")[0].split("#")[0].rstrip("/").lower()


def gold_urls() -> set[str]:
    """The address of every page in any gold set. Addresses only: nothing else is kept or shown."""
    out: set[str] = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if isinstance(v, str) and "url" in k.lower() and v.startswith("http"):
                    out.add(url_id(v))
                elif k != "links":        # a page another page only links to is not in the gold
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    for p in (store.root() / GOLD).rglob("*.json*"):
        if p.suffix not in (".json", ".jsonl"):
            continue
        for part in p.read_text(errors="replace").splitlines() if p.suffix == ".jsonl" else [p.read_text(errors="replace")]:
            try:
                walk(json.loads(part))
            except ValueError:
                continue
    return out


def place_of(source: str, text: str) -> str:
    """The wall the page puts its route on: pages of one wall share their approach and
    descent words, so they must land on the same half."""
    pat = {"multilargo": r"\]\((https://multilargo\.com/(?:sector|zona)/[^)]+)\) / [^\[\n]+$",
           "enlavertical": r"\]\(\S*?(/sectors/view/\d+)\) / [^\[\n]+$"}.get(source)
    m = re.search(pat, text, re.M) if pat else None
    return m.group(1) if m else ""


def candidates(pages: Path) -> tuple[list[dict], dict]:
    """Candidate items from stored raw pages (<pages>/<domain with _>/<hash>.html), one row a
    topic. Left out: pages in any gold set, the integration places, and a section whose
    words an earlier page already gave (a wall's shared descent counts once)."""
    from research.agents.conditions.gold import aspect_of_site
    from research.agents.routes_gold import gold_web as W
    from research.core import evalkit
    from research.stages.capture import clean_html
    known, rows, report = gold_urls(), [], {}
    for source, (domain, _) in CANDIDATE_SITES.items():
        r = report[source] = {"files": 0, "route_pages": 0, "already_gold": 0, "integration_place": 0, "with": {}, "distinct": {}}
        seen: set = set()
        for p in sorted((pages / re.sub(r"\W", "_", domain)).glob("*.html")):
            r["files"] += 1
            raw = p.read_bytes()
            url = candidate_url(source, raw, p.stem)
            if not url or (source == "multilargo" and "/via/" not in url):
                continue
            if url_id(url) in known:
                r["already_gold"] += 1
                continue
            text = clean_html(raw, url, mode="minimal")
            f = candidate_facts(source, text)
            if f is None:
                continue
            r["route_pages"] += 1
            crumbs = next((x for x in text.split("\n") if " / " in x and "](" in x), "")
            if W.excluded_text(f["route"], page_name(text), text.split("\n", 1)[0], crumbs):
                r["integration_place"] += 1
                continue
            place = place_of(source, text)
            base = {"source": source, "kind": evalkit.domain_kind(domain), "domain": domain,
                    "group": f"{source}:{place or url_id(url)}",
                    "input": {"capture": f"{GOLD}/topics/{source}-{p.stem}", "url": url, "language_hint": None, "text": text, "pictures": []}}
            got = {}
            for t in TOPICS:
                sec = f["sections"]["gear" if t == "protection" else t]
                if sec:
                    got[t] = (ws(f["told"].get(t) or sec).lower(), expected(t, f, text, None))
            asp = aspect_of_site(source, text)
            if asp:
                got["conditions"] = (f"{place} {asp[0]}" if place else url, {"route": f["route"], "aspect": asp[0], "aspect_row": asp[1]})
            for t, (words, exp) in got.items():
                r["with"][t] = r["with"].get(t, 0) + 1
                if (t, words) in seen:
                    continue
                seen.add((t, words))
                r["distinct"][t] = r["distinct"].get(t, 0) + 1
                rows.append({"id": f"{source}-{p.stem}", "topic": t, **base, "expected": exp,
                             **({"proposed": f["proposed"][t]} if t in f["proposed"] else {})})
    return rows, report


SECOND = f"{GOLD}/topics/second-site.jsonl"           # the adopted rows (one a topic), private
SECOND_SPLIT = f"{GOLD}/topics/second-site-split.json"
PER_HALF, PER_WALL = 22, 4      # 15 pages a site are judged; a few more so one odd page does not decide


def adopt(rows: list[dict], seen: set[str], source: str = "multilargo") -> dict:
    """Choose candidate pages of one site and give each a half. A wall goes to one half whole
    (its pages share words), and a wall any of whose pages was read while the parser was
    built goes to the tuning half: a held-back page has been seen by nobody."""
    import hashlib
    pages: dict[str, dict] = {}
    for r in rows:
        if r["source"] == source:
            p = pages.setdefault(r["id"], {"group": r["group"], "topics": {}})
            p["topics"][r["topic"]] = r
    read = {p["group"] for i, p in pages.items() if i in seen}
    want = (*TOPICS, "conditions")
    order = sorted(pages, key=lambda i: (-len(pages[i]["topics"]), hashlib.sha256(i.encode()).hexdigest()))
    half_of = {g: "dev" if g in read else "test" for g in {p["group"] for p in pages.values()}}
    split: dict[str, list] = {"dev": [], "test": []}
    for half in split:
        have, walls = {t: 0 for t in want}, {}
        for i in order:
            p = pages[i]
            if half_of[p["group"]] != half or walls.get(p["group"], 0) >= PER_WALL:
                continue
            if any(have[t] < PER_HALF for t in p["topics"]):
                split[half].append(i)
                walls[p["group"]] = walls.get(p["group"], 0) + 1
                for t in p["topics"]:
                    have[t] += 1
    kept = [r for h in split for i in split[h] for r in pages[i]["topics"].values()]
    store.write_bytes(SECOND, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept).encode())
    store.write_json(SECOND_SPLIT, split)
    return {h: {"pages": len(ids), **{t: sum(1 for i in ids if t in pages[i]["topics"]) for t in want}} for h, ids in split.items()}


def second_site(topic: str) -> tuple[list[dict], dict]:
    """The adopted pages of the second site for one topic, and their halves."""
    if not store.exists(SECOND):
        return [], {"dev": [], "test": []}
    rows = [json.loads(x) for x in store.read_bytes(SECOND).decode().splitlines() if x.strip()]
    keep = ("id", "source", "kind", "domain", "input", "expected")
    return [{k: r[k] for k in keep} for r in rows if r["topic"] == topic], store.read_json(SECOND_SPLIT)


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


# --- a second reader, so a person only sees what is not sure ---------------------------------
# 246 pages are too many to check by hand (Michel, 2026-12-04, after confirming the first
# eight: "can you validate the others? give me the ones you are not sure of"). Each page is
# read once more by a larger model than the agents under test, with one narrow job: fill
# the same form the person fills. A topic is ACCEPTED WITHOUT A PERSON only when this
# reader says it is sure AND code agrees with it (every number stands in the descent
# section, the pattern proposal does not contradict it, every statement is word for word
# on the page). Everything else waits for the person, with the reason. One accepted page
# in ten is also shown to the person as an audit, so the error rate of this shortcut is
# measured and not assumed. Labels carry who made them: "human" or "second reader".
READS = f"{GOLD}/topics-second-reader.json"
READER_MODEL = "sonnet"
AUDIT_SHARE = 10            # one accepted page in this many is shown to the person
CHOICE = re.compile(r"\b(?:ou|or|oder|o|oppure|ou bien|either|alternativ\w*|soit|bzw)\b", re.I)
READER_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["descent", "approach", "protection"],
    "properties": {
        "descent": {"type": "object", "additionalProperties": False,
                    "required": ["stated", "abseil_count", "rope_length_m", "abseils", "sure", "why"],
                    "properties": {"stated": {"enum": ["yes", "no", "unclear"]},
                                   "abseil_count": {"type": ["integer", "null"]}, "rope_length_m": {"type": ["integer", "null"]},
                                   "abseils": {"type": "array", "items": {"type": "integer"}},
                                   "sure": {"type": "boolean"}, "why": {"type": "string"}}},
        "approach": {"type": "object", "additionalProperties": False, "required": ["stated", "sure", "why"],
                     "properties": {"stated": {"enum": ["yes", "no", "unclear"]}, "sure": {"type": "boolean"}, "why": {"type": "string"}}},
        "protection": {"type": "object", "additionalProperties": False,
                       "required": ["style", "fixed_gear", "belays", "sure", "why"],
                       "properties": {**{k: {"type": "array", "items": {"type": "string"}} for k in ("style", "fixed_gear", "belays")},
                                      "sure": {"type": "boolean"}, "why": {"type": "string"}}}}}
READER_PROMPT = """# Fill a checking form for one climbing route page

You read one page about ONE climbing route and fill a form. A wrong abseil or rope length
can kill a climber, so you write a value only when the page states it plainly for THIS
route. When you would have to choose, count, add up or assume, leave the value empty and
set `sure` to false with the reason in `why`.

- `descent.stated`: "yes" if the page tells how to get down from this route, "no" if it
  says nothing about getting down, "unclear" otherwise.
- `descent.abseil_count`: the number of abseils the page STATES. Never count a list, never
  take it from the number of pitches. Null when not stated, or when the page gives a choice
  ("2 abseils, or one of 50 m").
- `descent.rope_length_m`: the rope length the page says is NEEDED, in metres. Never the
  length of an abseil. Null when not stated.
- `descent.abseils`: the length of each abseil in metres, in order, only when the page
  gives them one by one. Empty otherwise.
- `approach.stated`: "yes" if the page tells how to reach the start of this route.
- `protection`: statements copied WORD FOR WORD from the page, each one contiguous
  passage: `style` how the route as a whole is protected, `fixed_gear` gear in place on
  the pitches, `belays` what the belays on the way up are. Nothing stated is an empty list.
- `sure`: true only when you would stake a climber's safety on that part of the form.

## The page

```json
{{input}}
```

## Output

Reply with one JSON document only, valid against this schema:

```json
{{output_schema}}
```
"""


def second_read(card: dict, call=None) -> dict | None:
    """The second reader's form for one page (cached)."""
    from research.core import agents
    from research.core.schemas import errors
    reads = store.read_json(READS) if store.exists(READS) else {}
    if card["id"] in reads:
        return reads[card["id"]]
    inp = {"route": card["route"], "descent_section": card["sections"].get("descent"),
           "approach_section": card["sections"].get("approach"), "gear_section": card["sections"].get("gear"),
           "page_text": card["text"][:14000]}
    text = (call or agents.claude_call)(agents.render(READER_PROMPT, inp, READER_SCHEMA), READER_MODEL, [])
    try:
        out = agents.parse(text)
    except (ValueError, IndexError):
        return None
    if errors(READER_SCHEMA, out):
        return None
    reads = store.read_json(READS) if store.exists(READS) else {}
    reads[card["id"]] = out
    store.write_json(READS, reads)
    return out


def triage(card: dict, read: dict | None) -> dict:
    """Per topic: {"sure": bool, "why": str, "label": the values to store}. Sure only when
    the second reader is sure AND code agrees."""
    if read is None:
        return {t: {"sure": False, "why": "the second reader gave no usable answer", "label": None} for t in TOPICS}
    page, out = ws(card["text"]), {}
    tri = {"yes": True, "no": False, "unclear": None}
    # descent
    d, sec = read["descent"], card["sections"].get("descent") or ""
    prop = propose_descent(sec or None)
    nums = [d["abseil_count"], d["rope_length_m"], *d["abseils"]]
    why = []
    # A section with no figure in it leaves nothing to get wrong: no number can be labelled,
    # and the reader's "not sure" is then only its caution about a descent without numbers
    # ("abseil the route"). Blank numbers are the right label; no person is needed.
    timeless = re.sub(r"\d+\s?(?:h\s?\d*|mn|min\w*|heures?|hours?|ore|ora|std\w*|stunden?|horas?)\b", " ", sec, flags=re.I)
    plain = bool(sec) and not re.search(r"\d", timeless) and not any(n is not None for n in nums)
    if plain:      # (a walking time is a figure, but not one that can be mistaken for an abseil)
        d = {**d, "sure": True, "stated": "yes"}
    if not sec and not any(n is not None for n in nums):
        # No descent heading and no number from the reader: there is nothing here that can
        # be scored or got wrong. The page is left "not judged", and no person is asked.
        out["descent"] = {"sure": False, "why": "", "label": None}
        d = None
    if d is not None and not d["sure"]:
        why.append(d["why"] or "the second reader is not sure")
    if d is not None and d["stated"] == "unclear":
        why.append("it is not clear whether a descent is stated")
    if d is not None:
        if (d["stated"] == "yes") != bool(sec) and d["stated"] != "unclear":
            why.append("the second reader and the page's headings disagree on whether there is a descent")
        for n in [d["rope_length_m"], *d["abseils"]]:
            if n is not None and not re.search(rf"(?<!\d){n}\s?m\b", sec):
                why.append(f"{n} m is not written in the descent section")
        if d["abseil_count"] is not None and prop["abseil_count"] not in (None, d["abseil_count"]):
            why.append(f"the pattern reads {prop['abseil_count']} abseils, the second reader {d['abseil_count']}")
        if prop["rope_length_m"] is not None and d["rope_length_m"] not in (None, prop["rope_length_m"]):
            why.append(f"the pattern reads a {prop['rope_length_m']} m rope, the second reader {d['rope_length_m']} m")
        if any(n is not None for n in nums) and CHOICE.search(sec):
            why.append("the section gives numbers and a choice (\"or\"): a person should read it")
        out["descent"] = {"sure": not why, "why": "; ".join(why),
                          "label": {"stated": tri[d["stated"]], "abseil_count": d["abseil_count"], "rope_length_m": d["rope_length_m"],
                                    "abseils": {str(i + 1): v for i, v in enumerate(d["abseils"])}, "points": []}}
    # approach
    a = read["approach"]
    why = []
    # an approach heading settles it; without one, only a sure "no" is taken, anything else
    # stays "not judged" (which needs no person: it is simply not scored)
    if card["sections"].get("approach"):
        a = {**a, "stated": "yes", "sure": True}
    elif not (a["sure"] and a["stated"] == "no"):
        a = {**a, "stated": "unclear", "sure": True}
    if card.get("coordinates_on_page") and card["source"] != "multi-pitch":
        why.append("the page shows coordinate numbers: a person should say what they locate")
    out["approach"] = {"sure": not why, "why": "; ".join(why),
                       "label": {"stated": tri[a["stated"]], "points": (card.get("approach") or {}).get("points") or []}}
    # protection
    p = read["protection"]
    why, label = [], {}
    if not p["sure"]:
        why.append(p["why"] or "the second reader is not sure")
    for k in ("style", "fixed_gear", "belays"):
        kept = [x.strip() for x in p[k] if ws(x) and ws(x) in page]
        if len(kept) != len(p[k]):
            why.append(f"{len(p[k]) - len(kept)} {k.replace('_', ' ')} statement(s) are not word for word on the page")
        label[k] = kept
    mine = propose_protection(card["text"])
    if bool(mine["belays"]) != bool(label["belays"]):
        why.append("the pattern and the second reader disagree on whether the page describes the belays")
    out["protection"] = {"sure": not why, "why": "; ".join(why), "label": label}
    return out


# --- protection as narrow questions (Michel, 2026-12-05) -------------------------------------
# "List the protection statements" was not a question two readers answer alike. It is now
# three questions with one kind of answer each, a passage of the page or "not stated":
#   belays       what the belays on the way up are ("two bolts with a chain", "build your own")
#   fixed_gear   gear in place on the pitches ("2 pegs on pitch 3")
#   style        how the route is equipped overall: the page's phrase or the site's rating (P1)
# (the gear to carry is the site's own gear section and needs no person).
# A person first answers them on a small CALIBRATION set; only when the second reader is
# seen to agree with the person there may it be trusted on the other pages.
PROTECTION_FORMAT = 2
CALIBRATION = 20
PROTECTION_READS = f"{GOLD}/topics-protection-reader.json"
PROTECTION_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["belays", "fixed_gear", "style"],
                     "properties": {k: {"type": "array", "items": {"type": "string"}} for k in ("belays", "fixed_gear", "style")}}
PROTECTION_PROMPT = """# Three questions about how one climbing route is protected

You read one page about ONE climbing route. Answer three questions by copying passages
WORD FOR WORD from the page (each one short contiguous passage). When the page does not
say, the answer is an empty list. Never answer from the grade, the area or what such routes
usually are; never write a word the page does not use.

- `belays`: what are the belays or anchors on the way UP? ("relais sur deux spits avec
  chaîne", "belays on pegs, back them up", "Stände selbst einzurichten"). A sentence that
  only mentions a belay as a place ("climb to the belay") does not answer the question.
  Abseil stations for the way down do not count.
- `fixed_gear`: what gear is in place ON THE PITCHES? ("2 clavos en el L3", "3 bolts",
  "alle Zwischenhaken stecken"). Gear to carry does not count; a first ascent does not count.
- `style`: how is the route equipped as a whole? The page's own phrase ("vía equipada",
  "fully bolted", "terrain d'aventure", "partly equipped") or the site's own rating row
  ("Qualité de l'équipement: P1").

## The page

```json
{{input}}
```

## Output

Reply with one JSON document only, valid against this schema:

```json
{{output_schema}}
```
"""


def calibration_ids() -> list[str]:
    """The pages a person answers the protection questions on first: tuning half, with the
    most protection wording, so the questions are tested where there is something to find."""
    out = []
    for c in cards(english=False):
        if c["half"] == "tuning":
            out.append((-len(MENTIONS["protection"].findall(c["text"])), c["id"]))
    return [i for _, i in sorted(out)[:CALIBRATION]]


def protection_read(card: dict, call=None) -> dict | None:
    """A focused reader's answers to the three questions, kept only where word for word on
    the page (cached). A starting point for the person, never gold."""
    from research.core import agents
    from research.core.schemas import errors
    reads = store.read_json(PROTECTION_READS) if store.exists(PROTECTION_READS) else {}
    if card["id"] not in reads:
        text = (call or agents.claude_call)(agents.render(PROTECTION_PROMPT, {"route": card["route"], "page_text": card["text"][:14000]},
                                                          PROTECTION_SCHEMA), READER_MODEL, [])
        try:
            out = agents.parse(text)
        except (ValueError, IndexError):
            return None
        if errors(PROTECTION_SCHEMA, out):
            return None
        page = ws(card["text"])
        reads = store.read_json(PROTECTION_READS) if store.exists(PROTECTION_READS) else {}
        reads[card["id"]] = {k: [x.strip() for x in out[k] if ws(x) and ws(x) in page] for k in ("belays", "fixed_gear", "style")}
        store.write_json(PROTECTION_READS, reads)
    return reads[card["id"]]


def protection_calibration(call=None) -> dict:
    """Prefill the calibration pages with the focused reader's answers and queue them for
    the person. A page the person already answered in the new form is left alone."""
    from research.core import agents
    want, done = set(calibration_ids()), 0
    for c in cards(english=False):
        if c["id"] not in want:
            continue
        labels = read_labels()
        lab = labels.get(c["id"]) or {}
        if (lab.get("protection") or {}).get("format") == PROTECTION_FORMAT and (lab["protection"].get("by") == "human"):
            continue
        try:
            read = protection_read(c, call)
        except agents.UsageLimitError as e:
            return {"pages": len(want), "prefilled": done, "stopped": str(e)}
        lab["protection"] = {**(read or {"belays": [], "fixed_gear": [], "style": []}), "confirmed": False, "format": PROTECTION_FORMAT,
                             "needs_you": "calibration: answer the three protection questions on this page", "by": None}
        lab.setdefault("note", "")
        labels[c["id"]] = lab
        store.write_json(LABELS, labels)
        done += 1
    return {"pages": len(want), "prefilled": done, "stopped": None}


def propose_ways(call=None, log=print) -> dict:
    """First guess of "every way down" for the TUNING cards whose descent a person has not
    confirmed: the descent agent reads the page and, where it returns two or more ways, they
    are written on the card unconfirmed, for the person to check way by way (Michel,
    2026-12-08: "I confirm each way"). Held-back cards are never prefilled this way: the
    agent under test must not write the first draft of the answers it is tested on."""
    from research.core import agents
    from research.stages import topics
    items, split = source_items()
    dev, by_id = set(split.get("dev", [])), {it["id"]: it for it in items}
    done = {"cards": 0, "read": 0, "with_ways": 0, "one_way": 0, "none": 0, "failed": 0, "stopped": None}
    for c in cards(english=False):
        lab = (read_labels().get(c["id"]) or {})
        d = lab.get("descent") or c["descent"]
        if c["half"] != "tuning" or not c["sections"]["descent"] or d.get("by") == "human" or d.get("confirmed") or "ways" in d:
            continue
        done["cards"] += 1
        try:
            out = topics.process(by_id[c["id"]]["input"], source="gold", call=call, topics=("descent",))
        except agents.UsageLimitError as e:
            done["stopped"] = str(e)
            break
        except agents.AgentError:
            done["failed"] += 1
            continue
        done["read"] += 1
        rec = next((r for r in out["records"] if ws(r["name"]["value"]).lower() == ws(c["route"]).lower()), None) \
            or (out["records"][0] if len(out["records"]) == 1 else None)
        methods = ((rec or {}).get("descent") or {}).get("methods") or []
        if len(methods) < 2:
            done["one_way" if methods else "none"] += 1
            continue

        def metres(f):
            v = (f or {}).get("value") or {}
            return int(v["value"]) if str(v.get("unit", "")).lower() in ("m", "mt", "metres", "meters", "metri", "metros") and float(v["value"]).is_integer() else None
        ways = [{"words": m["value"], "abseil_count": (m.get("abseil_count") or {}).get("value"), "rope_length_m": metres(m.get("rope_length")),
                 "abseils": {str(a["number"]): metres(a.get("length")) for a in m.get("abseils") or [] if metres(a.get("length"))}}
                for m in methods]
        labels = read_labels()
        lab = labels.get(c["id"]) or {}
        lab["descent"] = {**d, "ways": ways, "confirmed": False,
                          "needs_you": ((d.get("needs_you") or "") + " | the descent agent's first guess of every way down is filled in: check each way and its numbers").strip(" |")}
        lab.setdefault("approach", c["approach"])
        lab.setdefault("protection", c["protection"])
        lab.setdefault("note", c.get("note") or "")
        labels[c["id"]] = lab
        store.write_json(LABELS, labels)
        done["with_ways"] += 1
        log(f"{c['id']}: {len(ways)} ways")
    return done


def protection_agreement() -> dict:
    """How often the focused reader gave the person's answer on the calibration pages, per
    question: same = both empty, or one of the reader's passages overlaps one of the person's."""
    labels = read_labels()
    reads = store.read_json(PROTECTION_READS) if store.exists(PROTECTION_READS) else {}
    out = {k: {"same": 0, "different": 0} for k in ("belays", "fixed_gear", "style")}
    n = 0
    for i, lab in labels.items():
        p = lab.get("protection") or {}
        if p.get("format") != PROTECTION_FORMAT or p.get("by") != "human" or not p.get("confirmed") or i not in reads:
            continue
        n += 1
        for k in out:
            mine, theirs = p.get(k) or [], reads[i].get(k) or []
            same = (not mine and not theirs) or any(ws(a).lower() in ws(b).lower() or ws(b).lower() in ws(a).lower()
                                                    for a in mine for b in theirs)
            out[k]["same" if same else "different"] += 1
    return {"pages": n, "questions": out}


def in_audit(item_id: str, topic: str) -> bool:
    import hashlib
    return int(hashlib.sha256(f"audit:{item_id}:{topic}".encode()).hexdigest(), 16) % AUDIT_SHARE == 0


# The topics the second pass may accept. Protection is NOT one of them: on the eight pages a
# person confirmed first (2026-12-04) the second reader agreed with the person on 7 of 8
# descents (the eighth was a choice it rightly sent to a person) and 7 of 7 approaches, but
# on 0 of 8 protection forms. "Which sentences are protection statements" is not yet a
# question two readers answer alike, so those labels are neither accepted nor scored.
PASS_TOPICS = ("descent", "approach")


def second_pass(call=None, log=print) -> dict:
    """Read every page a person has not confirmed, accept what is sure, queue the rest."""
    from research.core import agents
    TOPICS = PASS_TOPICS                                             # noqa: N806  (protection is left alone)
    counts = {t: {"accepted": 0, "needs_you": 0, "audit": 0, "human": 0} for t in TOPICS}
    for c in cards(english=False):
        labels = read_labels()
        lab = labels.get(c["id"]) or {}
        for t in TOPICS:      # labels made before this pass have no "by": a confirmed one is the person's
            if (lab.get(t) or {}).get("confirmed") and not (lab.get(t) or {}).get("by"):
                lab[t]["by"] = "human"
        if all((lab.get(t) or {}).get("by") == "human" for t in TOPICS):
            for t in TOPICS:
                counts[t]["human"] += 1
            continue
        try:
            read = second_read(c, call)
        except agents.UsageLimitError as e:
            return {"counts": counts, "stopped": str(e)}
        except agents.AgentError as e:
            log(f"{c['id']}: second reader failed ({str(e)[:100]})")
            read = None
        tr = triage(c, read)
        # The read above can take a minute, and a person (or another run) may have saved
        # labels meanwhile: read the file again now and change only this page's two topics,
        # never writing back a stale copy of the whole file.
        labels = read_labels()
        lab = labels.get(c["id"]) or {}
        for t in TOPICS:
            if (lab.get(t) or {}).get("confirmed") and not (lab.get(t) or {}).get("by"):
                lab[t]["by"] = "human"
            if (lab.get(t) or {}).get("by") == "human":
                counts[t]["human"] += 1
                continue
            x = tr[t]
            entry = {**(x["label"] or {k: v for k, v in (c[t] or {}).items() if k != "confirmed"}),
                     "confirmed": bool(x["sure"]), "by": "second reader" if x["sure"] else None,
                     "needs_you": None if x["sure"] else (x["why"] or ("not sure" if x["label"] is not None else None)),
                     # an accepted approach rests on the page's own heading, which needs no audit;
                     # an accepted descent rests on a model's reading, so one in ten is audited
                     "audit": bool(x["sure"] and t == "descent" and in_audit(c["id"], t))}
            lab[t] = entry
            counts[t]["accepted" if x["sure"] else "needs_you"] += 1
            counts[t]["audit"] += entry["audit"]
        lab.setdefault("note", "")
        labels[c["id"]] = lab
        store.write_json(LABELS, labels)
    return {"counts": counts, "stopped": None}


def _int(v):
    try:
        return int(float(re.sub(r"\s*(m|mt|mts|metres|meters|metri|metros)\.?$", "", str(v).strip(), flags=re.I).replace(",", ".")))
    except (TypeError, ValueError):
        return None


def save(entry: dict) -> None:
    iid = entry.get("id")
    if not isinstance(iid, str) or not iid:
        raise ValueError("no item id")
    d, a, p = entry.get("descent") or {}, entry.get("approach") or {}, entry.get("protection") or {}

    def tri(v):
        return v if v in (True, False) else None

    def who(o):
        """A topic the person touched on the sheet is theirs from then on."""
        if o.get("touched") or o.get("by") == "human":
            return {"by": "human"}
        return {k: o[k] for k in ("by", "needs_you", "audit") if k in o}

    def pts(v):
        """Coordinates a person typed, kept as "lat, lng" strings; anything else is dropped."""
        rows = re.split(r"[;\n]+", v) if isinstance(v, str) else list(v or [])
        return [f"{p[0]}, {p[1]}" for p in (point_of(str(x)) for x in rows) if p]
    def ways(rows):
        """Every way down a person listed (decided 2026-12-08: each way is confirmed with its
        own numbers): the page's words for it, and only the numbers the page ties to it."""
        out = []
        for w in rows:
            words = str((w or {}).get("words") or "").strip()
            if words:
                out.append({"words": words, "abseil_count": _int(w.get("abseil_count")), "rope_length_m": _int(w.get("rope_length_m")),
                            "abseils": {str(_int(k)): _int(v) for k, v in (w.get("abseils") or {}).items() if _int(k) and _int(v)}})
        return out
    def extra(o):
        """The facts of EXTRA, each kept only when it was given."""
        out = {}
        if "down_route" in o:
            out["down_route"] = str(o["down_route"] or "").strip() or None
        if isinstance(o.get("other_lengths"), list):
            out["other_lengths"] = [n for n in map(_int, o["other_lengths"]) if n]
        if isinstance(o.get("approach_abseils"), dict):
            out["approach_abseils"] = {k: v for k, v in ways([{**o["approach_abseils"], "words": "-"}])[0].items() if k != "words"}
        return out
    labels = read_labels()
    labels[iid] = {
        "descent": {"stated": tri(d.get("stated")), "abseil_count": _int(d.get("abseil_count")),
                    "rope_length_m": _int(d.get("rope_length_m")),
                    "abseils": {str(_int(k)): _int(v) for k, v in (d.get("abseils") or {}).items() if _int(k) and _int(v)},
                    "points": pts(d.get("points")), "confirmed": bool(d.get("confirmed")), **who(d),
                    **({"ways": ways(d["ways"])} if isinstance(d.get("ways"), list) else {}), **extra(d)},
        "approach": {"stated": tri(a.get("stated")), "points": pts(a.get("points")), "confirmed": bool(a.get("confirmed")), **who(a)},
        "protection": {**{k: [str(s).strip() for s in p.get(k) or [] if str(s).strip()] for k in ("style", "fixed_gear", "belays")},
                       **({"own_gear": [str(s).strip() for s in p["own_gear"] if str(s).strip()]} if isinstance(p.get("own_gear"), list) else {}),
                       "confirmed": bool(p.get("confirmed")), **who(p),
                       **({"format": PROTECTION_FORMAT} if p.get("format") == PROTECTION_FORMAT else {})},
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
    ap.add_argument("what", choices=["build", "serve", "translate", "second-pass", "protection-calibration", "protection-agreement", "candidates", "adopt"])
    ap.add_argument("--candidates", type=Path, help="adopt: the jsonl file `candidates` wrote")
    ap.add_argument("--seen", type=Path, help="adopt: json {ids: [...]} of the pages read while building the parser")
    ap.add_argument("--pages", type=Path, help="candidates: folder of stored raw pages, one folder a site")
    ap.add_argument("--out", type=Path, help="candidates: the jsonl file to write (private text: never a tracked place)")
    ap.add_argument("--port", type=int, default=8767)
    ap.add_argument("--wait", action="store_true", help="when the usage limit stops the run, wait for the reset and resume by itself")
    a = ap.parse_args()
    if a.what == "build":
        print(json.dumps(build(), indent=1))
    elif a.what == "candidates":
        if not a.pages or not a.out:
            ap.error("candidates needs --pages and --out")
        rows_, report_ = candidates(a.pages)
        a.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows_))
        print(json.dumps(report_, indent=1))
    elif a.what == "adopt":
        if not a.candidates or not a.seen:
            ap.error("adopt needs --candidates and --seen")
        print(json.dumps(adopt([json.loads(x) for x in a.candidates.read_text().splitlines() if x.strip()],
                               set(json.loads(a.seen.read_text())["ids"])), indent=1))
    elif a.what == "protection-agreement":
        print(json.dumps(protection_agreement(), indent=1))
    elif a.what == "protection-calibration":
        from research.core import limits
        print(json.dumps(limits.until_done(protection_calibration) if a.wait else protection_calibration()))
    elif a.what in ("translate", "second-pass"):
        from research.core import limits
        step = translate if a.what == "translate" else second_pass
        print(json.dumps(limits.until_done(step) if a.wait else step()))
    else:
        serve(a.port)

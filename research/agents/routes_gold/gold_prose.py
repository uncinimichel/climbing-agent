"""Extraction gold from real PROSE pages (blogs, forum trip reports, guidebook-style
pages, magazine articles) in it, de, en, fr, es. No mechanical truth: a person approves.

Three steps, all data git-ignored under research-data/_gold/routes/:

1. drafts   `python research/agents/routes_gold/gold_prose.py drafts`
            Reads hand-written draft specs (prose-specs/*.json: one page each, every value
            with the exact quote from the page that states it) and the page text the app's
            own reader produced (prose-texts/<key>.txt: the polite fetcher + capture
            clean_html, selector "body" only where the default cleaning kept nothing).
            Checks each quote is verbatim in the text and each value is visible in its
            quote, expands pitch lines given as a pattern, and writes prose-drafts.jsonl
            ("status": "draft"). Nothing about descent is ever drafted.
2. review   `python research/agents/routes_gold/gold_prose.py page`
            Writes prose-review.html: one self-contained page (light and dark) showing each
            item's link, the page text with the quotes highlighted, every draft value with
            Approve / Correct / Not stated, the original language kept and an English
            reading aid behind a click, and an "Export decisions" button (a JSON download).
3. approve  `python research/agents/routes_gold/gold_prose.py approve decisions.json`
            Turns an exported decisions file into gold items (prose-items.jsonl +
            prose-split.json), each with "source": "prose-<domain>". Only items whose every
            value has a decision become gold; corrected values must still be in the text.

Spec format (prose-specs/<anything>.json):
    {"url", "language", "summary_en",
     "routes": [{"name": ["value", "quote"],
                 "grade": ["value", "quote"] | null, "length_m": [number, "quote"] | null,
                 "pitches": [n, "quote", "basis"?] | null,
                 "pitch_grades": [[n, "value"|null, "quote", "note"?], ...],
                 "pitch_lines": {"pattern": "<regex with (?P<n>) and (?P<g>)>"} | null,
                 "quote_en": {"<quote>": "<English reading aid>"}}]}
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.agents.routes_gold import gold_web as W  # noqa: E402
from research.core import store  # noqa: E402
from research.stages.extract import ws  # noqa: E402

OUT = W.OUT
SPECS = f"{OUT}/prose-specs"
TEXTS = f"{OUT}/prose-texts"
DRAFTS = f"{OUT}/prose-drafts.jsonl"
PAGE = f"{OUT}/prose-review.html"
FIELDS = ("name", "grade", "length_m", "pitches")
DESCENT = re.compile(r"abseil|rappel|abseilen|calat|calar|doppi|discesa|abstieg|descen|rapel|rápel|descenso", re.I)
GRADE_TOKEN = re.compile(
    r"(?<![\w.])(?:(?:XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)°?[+-]?(?:/(?:XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)[+-]?)?"
    r"|[1-9][abc][+-]?(?:/[1-9]?[abc][+-]?)?|5\.\d{1,2}[abcd]?|[1-9][+-]?(?:/[1-9][+-]?)?)(?![\w])")


def domain(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def item_id(url: str) -> str:
    return f"prose-{re.sub(r'[^a-z0-9]+', '-', domain(url))}-{hashlib.sha1(url.encode()).hexdigest()[:10]}"


def page_text(url: str) -> str:
    return store.read_bytes(f"{TEXTS}/{W.url_key(url)}.txt").decode()


def _visible(value, quote: str) -> bool:
    if value is None:
        return True
    if isinstance(value, (int, float)):
        return re.search(rf"(?<![\d.,]){int(value)}(?![\d])", quote) is not None or \
            any(w for w in re.findall(r"[a-zà-ÿäöüß]+", quote.lower())
                if w in _NUMWORDS and _NUMWORDS[w] == value)
    return ws(str(value)).lower() in ws(quote).lower()


_NUMWORDS = {}
try:
    from research.stages.extract import NUMBER_WORDS
    _NUMWORDS = {w: n for n, s in NUMBER_WORDS.items() for w in s.split()}
except ImportError:  # pragma: no cover
    pass


def check_value(field: str, value, quote: str, text: str) -> list[str]:
    """Problems with one drafted value: quote not verbatim, value not in its quote, descent."""
    out = []
    if not quote or ws(quote) not in ws(text):
        out.append(f"{field}: quote not verbatim in the page text: {quote!r}")
    elif not _visible(value, quote):
        out.append(f"{field}: value {value!r} not visible in its quote {quote!r}")
    if field != "name" and quote and DESCENT.search(quote):
        out.append(f"{field}: the quote is about descent: {quote!r}")
    return out


def expand_pitch_lines(pattern: str, text: str, whole_g: bool = False) -> list[list]:
    """Pitch lines matched by `pattern` (named groups n and g) -> [[n, grade|None, quote, note]].
    One grade token in g: that grade, quoted from the line start through the grade.
    Several: None, noted, for the reviewer."""
    rx = re.compile(pattern, re.M)
    out = []
    for m in rx.finditer(text):
        n = int(m.group("n"))
        g = m.group("g") or ""
        if whole_g and g.strip():  # the group IS the pitch grade as written ("6c/A0")
            out.append([n, g.strip(), text[m.start():m.end("g")].strip(), None])
            continue
        toks = list(GRADE_TOKEN.finditer(g))
        uniq = sorted({t.group(0) for t in toks})
        line_start = m.start()
        if len(uniq) == 1:
            end = m.start("g") + toks[0].end()
            out.append([n, uniq[0], text[line_start:end].strip(), None])
        elif not uniq:
            out.append([n, None, text[line_start:m.end()].strip(), "no grade in the pitch line"])
        else:
            out.append([n, None, text[line_start:m.end()].strip(),
                        f"several grades in the pitch line ({', '.join(uniq)}): which is the pitch grade is arguable"])
    return out


def build_draft(spec: dict, text: str) -> tuple[dict, list[str]]:
    url = spec["url"]
    problems = []
    routes = []
    for r in spec["routes"]:
        rd = {"fields": {}, "pitch_grades": []}
        for f in FIELDS:
            v = r.get(f)
            if v is None:
                rd["fields"][f] = {"value": None, "quote": None, "note": "not stated"}
                continue
            value, quote = v[0], v[1]
            note = v[2] if len(v) > 2 else None
            problems += check_value(f"{r['name'][0]}.{f}", value, quote, text)
            rd["fields"][f] = {"value": value, "quote": quote, "note": note,
                               "quote_en": (r.get("quote_en") or {}).get(quote)}
        pg = list(r.get("pitch_grades") or [])  # hand-written rows win over pattern rows
        if r.get("pitch_lines"):
            have = {row[0] for row in pg}
            pg += [row for row in expand_pitch_lines(r["pitch_lines"]["pattern"], text,
                                                     r["pitch_lines"].get("whole_g", False)) if row[0] not in have]
        seen = set()
        for row in pg:
            n, value, quote = row[0], row[1], row[2]
            note = row[3] if len(row) > 3 else None
            if n in seen:
                problems.append(f"{r['name'][0]}: pitch {n} drafted twice")
            seen.add(n)
            problems += check_value(f"{r['name'][0]}.pitch{n}", value, quote, text)
            rd["pitch_grades"].append({"number": n, "value": value, "quote": quote, "note": note,
                                       "quote_en": (r.get("quote_en") or {}).get(quote)})
        rd["pitch_grades"].sort(key=lambda p: p["number"])
        routes.append(rd)
    draft = {"id": item_id(url), "status": "draft", "source": f"prose-{domain(url)}", "url": url,
             "language": spec["language"], "kind": spec.get("kind"), "summary_en": spec.get("summary_en"),
             "notes": spec.get("notes"), "routes": routes,
             "input": {"capture": f"{OUT}/{item_id(url)}", "url": url, "language_hint": None,
                       "text": text, "pictures": []}}
    return draft, problems


def drafts(log=print) -> dict:
    out, bad = [], {}
    for k in store.list_keys(SPECS):
        if not k.endswith(".json"):
            continue
        spec = store.read_json(k)
        try:
            text = page_text(spec["url"])
        except KeyError:
            bad[spec["url"]] = ["page text missing"]
            continue
        d, problems = build_draft(spec, text)
        if problems:
            bad[spec["url"]] = problems
            d["problems"] = problems
        out.append(d)
    out.sort(key=lambda d: (d["language"], d["id"]))
    store.write_bytes(DRAFTS, "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in out).encode())
    by_lang = {}
    for d in out:
        by_lang[d["language"]] = by_lang.get(d["language"], 0) + 1
    summary = {"drafts": len(out), "with_problems": len(bad), "by_language": by_lang,
               "domains": sorted({domain(d["url"]) for d in out})}
    log(json.dumps(summary, ensure_ascii=False))
    for u, p in bad.items():
        log(f"  {u}: {p}")
    return {"drafts": out, "problems": bad, "summary": summary}


def read_drafts() -> list[dict]:
    if not store.exists(DRAFTS):
        return []
    return [json.loads(x) for x in store.read_bytes(DRAFTS).decode().splitlines() if x.strip()]


# --- approve -----------------------------------------------------------------------

def _decided(value_draft: dict, decision: dict | None, text: str, what: str, problems: list):
    """The approved value for one drafted value, from its decision."""
    if not decision:
        problems.append(f"{what}: no decision")
        return None
    a = decision.get("action")
    if a == "approve":
        return value_draft.get("value")
    if a == "not_stated":
        return None
    if a == "correct":
        v = decision.get("value")
        if isinstance(v, str) and v.strip() == "":
            problems.append(f"{what}: empty correction")
            return None
        if isinstance(v, str) and what.split(".")[-1] in ("length_m", "pitches"):
            try:
                v = int(v) if re.fullmatch(r"\s*\d+\s*", v) else float(v)
            except ValueError:
                problems.append(f"{what}: correction {v!r} is not a number")
                return None
        if isinstance(v, str) and ws(v) not in ws(text):
            problems.append(f"{what}: corrected value {v!r} is not in the page text")
        return v
    problems.append(f"{what}: unknown action {a!r}")
    return None


def approve(decisions: dict, drafts_list: list[dict] | None = None, write: bool = True) -> dict:
    """decisions = the exported file: {"items": {item_id: {"routes": [{"fields": {f: {action,
    value?}}, "pitch_grades": {n: {action, value?}}}], "skip": bool}}}."""
    drafts_list = drafts_list if drafts_list is not None else read_drafts()
    items, skipped = [], {}
    for d in drafts_list:
        dec = (decisions.get("items") or {}).get(d["id"])
        if not dec:
            continue
        if dec.get("skip"):
            skipped[d["id"]] = ["skipped by the reviewer"]
            continue
        text = d["input"]["text"]
        problems: list[str] = []
        routes = []
        for i, r in enumerate(d["routes"]):
            rdec = (dec.get("routes") or [{}] * len(d["routes"]))[i] if i < len(dec.get("routes") or []) else {}
            vals = {f: _decided(r["fields"][f], (rdec.get("fields") or {}).get(f), text, f"route{i + 1}.{f}", problems)
                    for f in FIELDS}
            pg = {}
            for p in r["pitch_grades"]:
                pdec = (rdec.get("pitch_grades") or {}).get(str(p["number"]))
                pg[p["number"]] = _decided(p, pdec, text, f"route{i + 1}.pitch{p['number']}", problems)
            if not vals["name"]:
                problems.append(f"route{i + 1}: no name")
            routes.append(W.route_expected(vals["name"], vals["grade"], vals["length_m"], vals["pitches"], pg))
        if problems:
            skipped[d["id"]] = problems
            continue
        items.append({"id": d["id"], "source": d["source"], "input": d["input"],
                      "expected": {"routes": routes}, "tags": ["prose", d.get("kind") or "page"],
                      "meta": {"url": d["url"], "language": d["language"], "reviewer": decisions.get("reviewer"),
                               "reviewed_at": decisions.get("exported_at")}})
    items.sort(key=lambda x: x["id"])
    split = {"dev": [i["id"] for i in items if W.split_of("prose", i["meta"]["url"]) == "dev"],
             "test": [i["id"] for i in items if W.split_of("prose", i["meta"]["url"]) == "test"]}
    if write:
        store.write_bytes(f"{OUT}/prose-items.jsonl",
                          "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items).encode())
        store.write_json(f"{OUT}/prose-split.json", split)
        store.write_json(f"{OUT}/prose-skipped.json", skipped)
    return {"items": items, "split": split, "skipped": skipped}


# --- the review page -----------------------------------------------------------------

def _highlight(text: str, quotes: list[tuple[str, str]]) -> str:
    """HTML of the page text with each quote marked (id for jumping)."""
    spans = []
    for qid, q in quotes:
        if not q:
            continue
        i = text.find(q)
        if i < 0:  # whitespace-normalised fallback
            m = re.search(r"\s+".join(re.escape(w) for w in q.split()), text)
            if not m:
                continue
            i, j = m.start(), m.end()
        else:
            j = i + len(q)
        spans.append((i, j, qid))
    spans.sort()
    out, pos = [], 0
    for i, j, qid in spans:
        if i < pos:
            continue
        out.append(html.escape(text[pos:i]))
        out.append(f'<mark id="{qid}">{html.escape(text[i:j])}</mark>')
        pos = j
    out.append(html.escape(text[pos:]))
    return "".join(out)


CSS = """
:root{--bg:#fbfaf7;--fg:#1d1d1b;--muted:#6b6a65;--card:#ffffff;--line:#e3e1da;--mark:#ffe58a;--accent:#2f6f5e;
--ok:#2f7d32;--warn:#a15c00;--bad:#b3261e;--chip:#f1efe8}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#161615;--fg:#ecebe6;--muted:#a3a29c;
--card:#1f1f1d;--line:#34332f;--mark:#6b5a12;--accent:#7cc4ad;--ok:#7fcf83;--warn:#f0b35a;--bad:#f28b82;--chip:#2a2a27}}
:root[data-theme="dark"]{--bg:#161615;--fg:#ecebe6;--muted:#a3a29c;--card:#1f1f1d;--line:#34332f;--mark:#6b5a12;
--accent:#7cc4ad;--ok:#7fcf83;--warn:#f0b35a;--bad:#f28b82;--chip:#2a2a27}
a{color:var(--accent)}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
header h1{font-size:17px;margin:0 auto 0 0}button,select,input{font:inherit;color:inherit}
button{background:var(--chip);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer}
button.primary{background:var(--accent);color:var(--bg);border-color:var(--accent)}
main{max-width:1200px;margin:0 auto;padding:16px}
.item{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:0 0 20px;padding:14px 16px}
.item h2{font-size:16px;margin:0 0 4px}.meta{color:var(--muted);font-size:13px}
.cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;margin-top:10px}
@media (max-width:820px){.cols{grid-template-columns:1fr}}
.text{white-space:pre-wrap;font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace;max-height:560px;overflow:auto;
border:1px solid var(--line);border-radius:8px;padding:10px;background:var(--bg)}
mark{background:var(--mark);color:inherit;border-radius:3px}mark.flash{outline:2px solid var(--accent)}
table{width:100%;border-collapse:collapse;font-size:14px}td,th{border-top:1px solid var(--line);padding:6px 4px;vertical-align:top;text-align:left}
th{color:var(--muted);font-weight:500;font-size:12px}.val{font-weight:600}.q{color:var(--muted);font-size:13px;cursor:pointer}
.note{color:var(--warn);font-size:12px}.en{display:none;font-size:12px;color:var(--muted);font-style:italic}.show-en .en{display:block}
.ctl{display:flex;gap:4px;flex-wrap:wrap}.ctl label{font-size:12px;border:1px solid var(--line);border-radius:5px;padding:1px 6px;cursor:pointer}
.ctl input[type=text]{width:9em;padding:1px 4px;border:1px solid var(--line);border-radius:4px;background:var(--bg)}
.done{border-left:4px solid var(--ok)}.problems{color:var(--bad);font-size:13px}
.summary{background:var(--chip);border-radius:8px;padding:8px 10px;margin:8px 0;font-size:14px}
details summary{cursor:pointer;color:var(--accent);font-size:13px}
"""

JS = r"""
const DRAFTS = JSON.parse(document.getElementById('drafts').textContent);
const KEY = 'prose-review-decisions-v1';
let state = {};
try { state = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { state = {}; }
function save(){ try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} progress(); }
function slot(id, r, kind, key){ state[id] ??= {routes: []}; const rs = state[id].routes;
  while (rs.length <= r) rs.push({fields: {}, pitch_grades: {}}); return rs[r][kind]; }
function setDecision(el){ const {item, r, kind, key} = el.dataset; const box = slot(item, +r, kind);
  const row = el.closest('tr'); const action = row.querySelector('input[type=radio]:checked')?.value;
  const txt = row.querySelector('input[type=text]');
  if (!action) { delete box[key]; } else { box[key] = {action}; if (action === 'correct') box[key].value = txt.value; }
  txt.disabled = action !== 'correct'; save(); }
function restore(){ document.querySelectorAll('tr[data-item]').forEach(row => {
  const {item, r, kind, key} = row.dataset; const d = state[item]?.routes?.[+r]?.[kind]?.[key];
  const txt = row.querySelector('input[type=text]');
  if (d) { const rb = row.querySelector(`input[value="${d.action}"]`); if (rb) rb.checked = true; if (d.value !== undefined) txt.value = d.value; }
  txt.disabled = !(d && d.action === 'correct'); });
  document.querySelectorAll('input.skip').forEach(cb => { cb.checked = !!state[cb.dataset.item]?.skip; }); progress(); }
function progress(){ let done = 0;
  document.querySelectorAll('.item').forEach(it => { const rows = it.querySelectorAll('tr[data-item]');
    const ok = state[it.id]?.skip || [...rows].every(r => r.querySelector('input[type=radio]:checked'));
    it.classList.toggle('done', !!ok); if (ok) done++; });
  document.getElementById('progress').textContent = `${done} / ${DRAFTS.length} items decided`; }
document.addEventListener('change', e => {
  if (e.target.matches('tr[data-item] input')) setDecision(e.target.closest('tr').querySelector('input'));
  if (e.target.matches('input.skip')) { state[e.target.dataset.item] ??= {routes: []}; state[e.target.dataset.item].skip = e.target.checked; save(); } });
document.addEventListener('input', e => { if (e.target.matches('tr[data-item] input[type=text]')) setDecision(e.target); });
document.addEventListener('click', e => { const q = e.target.closest('.q'); if (!q) return;
  const m = document.getElementById(q.dataset.mark); if (!m) return; m.scrollIntoView({block: 'center', behavior: 'smooth'});
  m.classList.add('flash'); setTimeout(() => m.classList.remove('flash'), 1200); });
document.getElementById('toggle-en').onclick = () => document.body.classList.toggle('show-en');
document.getElementById('theme').onchange = e => { const v = e.target.value;
  if (v === 'auto') document.documentElement.removeAttribute('data-theme'); else document.documentElement.dataset.theme = v; };
document.getElementById('export').onclick = () => {
  const reviewer = document.getElementById('reviewer').value.trim() || null;
  const out = {format: 'prose-review-decisions/1', reviewer, exported_at: new Date().toISOString(), items: state};
  const blob = new Blob([JSON.stringify(out, null, 2)], {type: 'application/json'});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
  a.download = 'prose-decisions-' + new Date().toISOString().slice(0, 10) + '.json'; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000); };
document.getElementById('import').onchange = async e => { const f = e.target.files[0]; if (!f) return;
  try { const d = JSON.parse(await f.text()); state = d.items || {}; save(); restore(); } catch (err) { alert('Not a decisions file'); } };
restore();
"""


def _row(item: str, r: int, kind: str, key: str, label: str, v: dict, qid: str) -> str:
    val = "<i>null (not stated)</i>" if v.get("value") is None else html.escape(str(v["value"]))
    q = v.get("quote")
    qhtml = (f'<div class="q" data-mark="{qid}" title="show in the page">“{html.escape(q)}”</div>' if q else "")
    en = f'<div class="en">{html.escape(v["quote_en"])}</div>' if v.get("quote_en") else ""
    note = f'<div class="note">{html.escape(v["note"])}</div>' if v.get("note") else ""
    name = f"{item}-{r}-{kind}-{key}"
    return (f'<tr data-item="{item}" data-r="{r}" data-kind="{kind}" data-key="{key}"><td>{html.escape(label)}</td>'
            f'<td><div class="val">{val}</div>{qhtml}{en}{note}</td><td><div class="ctl">'
            f'<label><input type="radio" name="{name}" value="approve" data-item="{item}" data-r="{r}" data-kind="{kind}" data-key="{key}"> Approve</label>'
            f'<label><input type="radio" name="{name}" value="correct" data-item="{item}" data-r="{r}" data-kind="{kind}" data-key="{key}"> Correct</label>'
            f'<input type="text" placeholder="as written" disabled data-item="{item}" data-r="{r}" data-kind="{kind}" data-key="{key}">'
            f'<label><input type="radio" name="{name}" value="not_stated" data-item="{item}" data-r="{r}" data-kind="{kind}" data-key="{key}"> Not stated</label>'
            f'</div></td></tr>')


def render_page(drafts_list: list[dict]) -> str:
    parts = []
    for d in drafts_list:
        quotes, rows, n = [], [], 0
        for ri, r in enumerate(d["routes"]):
            rows.append(f'<tr><th colspan="3">Route {ri + 1}</th></tr>')
            for f in FIELDS:
                v = r["fields"][f]
                qid = f"{d['id']}-q{n}"
                n += 1
                quotes.append((qid, v.get("quote")))
                rows.append(_row(d["id"], ri, "fields", f, f.replace("_m", " (m)"), v, qid))
            for p in r["pitch_grades"]:
                qid = f"{d['id']}-q{n}"
                n += 1
                quotes.append((qid, p.get("quote")))
                rows.append(_row(d["id"], ri, "pitch_grades", str(p["number"]), f"pitch {p['number']} grade", p, qid))
        probs = "".join(f"<div>{html.escape(p)}</div>" for p in d.get("problems") or [])
        summary = (f'<div class="summary"><b>English reading aid:</b> <span class="en" style="display:inline">'
                   f'{html.escape(d.get("summary_en") or "")}</span></div>') if d.get("summary_en") else ""
        parts.append(
            f'<section class="item" id="{d["id"]}"><h2>{html.escape(d["id"])}</h2>'
            f'<div class="meta"><a href="{html.escape(d["url"])}" target="_blank" rel="noopener">{html.escape(d["url"])}</a>'
            f' · language: {html.escape(d["language"])} · {html.escape(d["source"])}'
            f' · <label><input type="checkbox" class="skip" data-item="{d["id"]}"> leave this page out</label></div>'
            f'<details><summary>English reading aid</summary>{summary}</details>'
            f'<div class="problems">{probs}</div>'
            f'<div class="cols"><div><table><tr><th>field</th><th>draft value and its quote (click to find)</th>'
            f'<th>decision</th></tr>{"".join(rows)}</table></div>'
            f'<div class="text" lang="{html.escape(d["language"])}">{_highlight(d["input"]["text"], quotes)}</div></div></section>')
    payload = json.dumps([{"id": d["id"]} for d in drafts_list]).replace("</", "<\\/")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>Prose gold review</title>'
            f'<style>{CSS}</style></head><body><header><h1>Prose gold review: {len(drafts_list)} drafts</h1>'
            f'<span id="progress"></span><button id="toggle-en">English reading aid</button>'
            f'<select id="theme" aria-label="theme"><option value="auto">auto</option><option value="light">light</option>'
            f'<option value="dark">dark</option></select><input id="reviewer" placeholder="your name" size="10">'
            f'<label class="meta">import <input type="file" id="import" accept="application/json"></label>'
            f'<button class="primary" id="export">Export decisions</button></header><main>'
            f'<p class="meta">Each value is a DRAFT. Approve it if the quote states it for that route, as written; '
            f'Correct it (type the value exactly as the page writes it); or mark it Not stated. Nothing about descent '
            f'belongs here. Decisions are kept in this browser until you export them.</p>'
            f'{"".join(parts)}</main><script type="application/json" id="drafts">{payload}</script>'
            f'<script>{JS}</script></body></html>')


def page(log=print) -> str:
    ds = read_drafts()
    store.write_bytes(PAGE, render_page(ds).encode())
    log(f"{PAGE}: {len(ds)} drafts")
    return PAGE


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("drafts")
    sub.add_parser("page")
    a_ = sub.add_parser("approve")
    a_.add_argument("decisions")
    a = ap.parse_args()
    if a.cmd == "drafts":
        drafts()
    elif a.cmd == "page":
        page()
    else:
        r = approve(json.loads(Path(a.decisions).read_text()))
        print(json.dumps({"items": len(r["items"]), "dev": len(r["split"]["dev"]), "test": len(r["split"]["test"]),
                          "skipped": r["skipped"]}, ensure_ascii=False, indent=1))

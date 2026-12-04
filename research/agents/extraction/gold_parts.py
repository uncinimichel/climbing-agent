"""Hand labels for the grade parts of the Costa Blanca gold: a local sheet a person fills.

The Costa Blanca items are hand-made gold whose grade is one string ("6b/A2", "V+, A0",
"III, PD"); no site data says which symbol is which, so a person does. This script

    serve   opens a local page (127.0.0.1 only). A grade string whose pages print nothing
            more about the grade is one card for all its routes. A route whose page prints
            MORE than the gold's string (the gold says "6b+", the page "6b+ (6a obl.)
            Libre 6b+ Obligado 6a") gets a card of its own, where symbols can be added.
            Each card shows a proposed split, the passage of the page around the grade
            and a link to the page. Every change is saved at once
            to research-data/_gold/extraction/costa-blanca-parts.json (git-ignored).
    apply   is called by build_gold.py: a CONFIRMED label becomes the route's
            expected "grade_parts"; an unconfirmed one is ignored (not scored).

The proposal is only a starting point (first reading of each symbol by the catalogue in
research/grades.py); the gold is what the person confirms. The page holds text of
private captures: it is served locally and never written into the repo.

    agent/.venv/bin/python research/agents/extraction/gold_parts.py [--port 8765] [--dev-only]
"""
from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research import grades  # noqa: E402
from research.core import store  # noqa: E402

OUT = "_gold/extraction"
LABELS = f"{OUT}/costa-blanca-parts.json"
SOURCE = "costa-blanca"
PARTS = ("free", "obligatory", "aid", "alpine", "british_adjectival", "commitment",
         "objective_danger", "equipment", "exposure", "other", "not_a_grade")
SYSTEMS = ("french", "uiaa", "yds", "uk_technical", "ewbank", "unknown")
EXAMPLES = 4
AROUND = 260


def symbols(grade: str) -> list[str]:
    """The symbols of a grade string, in order: "6b/A2" -> ["6b", "A2"]."""
    return [t.strip(".") for t in re.split(r"[\s,;/>()\[\]]+", grade or "") if t.strip(".")]


def propose(symbol: str) -> dict:
    """A first reading of one symbol, for the person to correct."""
    sc = grades.scales_of(symbol)
    if "aid" in sc:
        return {"symbol": symbol, "part": "aid", "system": None}
    if sc & {"alpine"} and not sc & grades.FREE_SCALES:
        return {"symbol": symbol, "part": "alpine", "system": None}
    if sc & grades.FREE_SCALES:
        system = "uiaa" if "uiaa" in sc else "french" if "french" in sc else "yds" if "yds" in sc else "unknown"
        return {"symbol": symbol, "part": "free", "system": system}
    return {"symbol": symbol, "part": "not_a_grade" if not sc else "other", "system": None}


def read_labels() -> dict:
    return store.read_json(LABELS) if store.exists(LABELS) else {}


def parts_of(label: dict) -> dict:
    """A confirmed label as the scorer's expected grade_parts: the first symbol of each part."""
    out: dict[str, str] = {}
    for s in label.get("symbols") or []:
        if s.get("part") in PARTS and s["part"] not in ("other", "not_a_grade"):
            out.setdefault(s["part"], s["symbol"])
    return out


def apply(items: list[dict], labels: dict | None = None) -> int:
    """Set expected grade_parts on Costa Blanca routes from confirmed labels; returns how
    many routes got one. A route whose page prints more than the gold's grade string
    takes only its own label, never the one shared by its grade string. Routes without
    a confirmed label are left unscored."""
    labels = read_labels() if labels is None else labels
    n = 0
    for it in items:
        if it.get("source") != SOURCE:
            continue
        text = (it.get("input") or {}).get("text") or ""
        for r in (it.get("expected") or {}).get("routes") or []:
            g = r.get("grade") or ""
            own = bool(g) and bool(says_more(text, r.get("name") or "", g))
            lab = labels.get(route_key(it.get("id"), r.get("name") or "")) if own else labels.get(g)
            r.pop("grade_parts", None)
            if lab and lab.get("confirmed"):
                r["grade_parts"] = parts_of(lab)
                n += 1
    return n


AUDIT = f"{OUT}/grade-audit.json"
COMPLETE_BY_SITE_DATA = {"camptocamp"}   # every rating row comes from the site's own fields


def audit(items: list[dict]) -> dict:
    """The lesson of 2026-12-04 (Via Arad: gold "6b+", page "6b+ (6a obl.)"), made a
    standing check: a gold route must list EVERY grade its page prints. For each route
    this looks at the page text beside its grade; when the page prints more grade words
    than the gold lists, the route is flagged for a person and its grade parts are taken
    out of the scoring (an agent that finds the obligatory grade must not be marked as
    inventing it). Sources whose parts come from the site's own data are complete by
    construction; a route with a person's confirmed own-card label is complete too."""
    labels = read_labels()
    by: dict[str, dict] = {}
    flagged = []
    for it in items:
        src = it.get("source") or "unknown"
        st = by.setdefault(src, {"routes": 0, "flagged": 0, "parts_dropped": 0})
        text = (it.get("input") or {}).get("text") or ""
        for r in (it.get("expected") or {}).get("routes") or []:
            g = r.get("grade")
            if not g:
                continue
            st["routes"] += 1
            if src in COMPLETE_BY_SITE_DATA:
                continue
            more = says_more(text, r.get("name") or "", g)
            listed = " ".join(str(v) for v in (r.get("grade_parts") or {}).values()).lower()
            more = [m for m in more if m.lower().rstrip(".") not in listed]
            own = labels.get(route_key(it.get("id"), r.get("name") or "")) or {}
            if not more or own.get("confirmed"):
                continue
            st["flagged"] += 1
            flagged.append({"id": it.get("id"), "source": src, "route": r.get("name"), "grade": g, "more": more})
            if r.pop("grade_parts", None) is not None:
                st["parts_dropped"] += 1
    return {"by_source": by, "flagged": flagged}


def _flat(t: str) -> str:
    """Table cells sit one per line in the cleaned text: join them so a row reads as a row."""
    return re.sub(r"\s*\n\s*", "  ·  ", t.strip())


def _passage(text: str, name: str, grade: str) -> dict:
    """The page text around the route's grade (the first one after its name, when the
    name is found), split so the page can mark the grade itself: {before, grade, after}."""
    at = text.find(name) if name else -1
    i = text.find(grade, at if at >= 0 else 0)
    if i < 0:
        i = text.find(grade)
    if i < 0:
        a = max(at, 0)
        return {"before": _flat(text[a:a + 2 * AROUND]), "grade": "", "after": ""}
    a, b = max(0, i - AROUND), min(len(text), i + len(grade) + AROUND)
    return {"before": ("… " if a else "") + _flat(text[a:i]) + ("  ·  " if "\n" in text[max(a, i - 2):i] else " "),
            "grade": grade,
            "after": ("  ·  " if "\n" in text[i + len(grade):i + len(grade) + 2] else " ") + _flat(text[i + len(grade):b]) + (" …" if b < len(text) else "")}


# words beside a grade that say the page prints more than one grade for the route
MORE = re.compile(r"obl\b|obl\.|oblig|libre\b|\bA[0-5]\+?\b|\bC[0-5]\b|\b(?:artif|aid)\w*|\b(?:BD|MD|ED|TD|AD|PD)[+-]?(?![\w])", re.I)
NEAR = 60


def says_more(text: str, name: str, grade: str) -> list[str]:
    """Grade words printed beside ANY place the page prints the route's grade that the
    gold's string does not hold. Every occurrence is looked at, not the first: a page
    title often repeats the bare grade ("Vía Arad (6b+)") while the fact box further down
    prints the full one ("6b+ (6a obl.)")."""
    out, low = set(), grade.lower()
    for m in re.finditer(re.escape(grade), text):
        if text[m.end():m.end() + 1] == "+" or (m.start() and text[m.start() - 1].isalnum()):
            continue          # inside another grade ("6b" in "6b+", "a" of "6a" ...)
        near = text[max(0, m.start() - NEAR):m.start()] + " " + text[m.end():m.end() + NEAR]
        out |= {x.group(0) for x in MORE.finditer(near) if x.group(0).lower() not in low}
    return sorted(out)


# a fact box that names each grade on its own row: "Obligado / 6a", "Artificial / A2"
ROW_LABELS = {"obligatory": r"obligad[oa]|obligatoire|obligatorio|obbligator\w+|obl\.?",
              "aid": r"artificial|artif\.?|artificiale|aid"}


def labelled_rows(text: str, have: list[dict]) -> list[dict]:
    """Symbols a labelled row gives that the proposal lacks (a proposal only: the person
    still confirms). "Artificial" is Spanish for aid climbing."""
    seen = {s["symbol"].lower() for s in have}
    out = []
    for part, rx in ROW_LABELS.items():
        for m in re.finditer(rf"(?im)^\s*(?:{rx})\s*:?\s*\n?\s*([0-9A-Za-z][0-9A-Za-z+º°-]{{0,5}})\s*$", text or ""):
            sym = m.group(1)
            if sym.lower() not in seen and grades.scales_of(sym):
                seen.add(sym.lower())
                out.append({"symbol": sym, "part": part, "system": None})
    return out


def route_key(item_id: str, name: str) -> str:
    return f"route::{item_id}::{name}"


def rows(dev_only: bool = False) -> list[dict]:
    """Cards: one per route whose page prints more than the gold's grade string (first),
    then one per remaining distinct grade string, most common first."""
    items = [json.loads(x) for x in store.read_bytes(f"{OUT}/items.jsonl").decode().splitlines() if x.strip()]
    dev = set(store.read_json(f"{OUT}/split.json")["dev"])
    labels = read_labels()
    by: dict[str, dict] = {}
    for it in items:
        if it.get("source") != SOURCE or (dev_only and it["id"] not in dev):
            continue
        text = it["input"]["text"]
        for r in it["expected"]["routes"]:
            g = r.get("grade")
            if not g:
                continue
            ex = {"route": r["name"], "url": it["input"]["url"], "passage": _passage(text, r["name"], g)}
            more = says_more(text, r["name"], g)
            if more:
                k = route_key(it["id"], r["name"])
                by[k] = {"key": k, "grade": g, "count": 1, "examples": [ex], "own": True, "more": more, "_text": text}
                continue
            row = by.setdefault(g, {"key": g, "grade": g, "count": 0, "examples": [], "own": False, "more": []})
            row["count"] += 1
            if len(row["examples"]) < EXAMPLES and not any(e["url"] == ex["url"] for e in row["examples"]):
                row["examples"].append(ex)
    out = []
    for k, row in by.items():
        lab = labels.get(k) or {}
        row["symbols"] = lab.get("symbols") or [propose(s) for s in symbols(row["grade"])]
        if not lab and row["own"]:      # a fact box that labels its rows: pre-fill what it says
            row["symbols"] += labelled_rows(row.pop("_text", ""), row["symbols"])
        row.pop("_text", None)
        row["confirmed"] = bool(lab.get("confirmed"))
        row["note"] = lab.get("note") or ""
        out.append(row)
    return sorted(out, key=lambda r: (not r["own"], -r["count"], r["grade"]))


def save(entry: dict) -> None:
    k = entry.get("key")
    if not isinstance(k, str) or not k:
        raise ValueError("no key")
    syms = [{"symbol": str(s["symbol"]).strip(), "part": s["part"], "system": s.get("system") if s["part"] == "free" else None}
            for s in entry.get("symbols") or [] if s.get("part") in PARTS and str(s.get("symbol") or "").strip()]
    labels = read_labels()
    labels[k] = {"symbols": syms, "confirmed": bool(entry.get("confirmed")), "note": str(entry.get("note") or "")}
    store.write_json(LABELS, labels)


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Grade parts: Costa Blanca gold</title>
<style>
:root{--bg:#f6f5f1;--card:#fff;--ink:#1d1c1a;--mute:#6b675f;--line:#dedbd3;--acc:#2f6f4f;--accbg:#e4f0e9;--warn:#8a5a00;--hl:#ffe9a8}
@media (prefers-color-scheme:dark){:root{--bg:#161614;--card:#201f1d;--ink:#ecebe7;--mute:#a09c93;--line:#34322e;--acc:#7cc79f;--accbg:#1f3329;--warn:#e0b060;--hl:#5a4a10}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);padding:14px 24px}
h1{font-size:18px;margin:0 0 4px}.sub{color:var(--mute);font-size:13.5px;max-width:86ch}
.bar{display:flex;gap:14px;align-items:center;margin-top:10px;flex-wrap:wrap}
.prog{font-variant-numeric:tabular-nums;font-weight:600}
main{max-width:980px;margin:0 auto;padding:18px 24px 80px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:14px}
.card.done{border-color:var(--acc)}
.top{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}
.grade{font:600 22px ui-monospace,SFMono-Regular,Menlo,monospace}.n{color:var(--mute);font-size:13px}
.spacer{flex:1}
.syms{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0 4px}
.sym{border:1px solid var(--line);border-radius:8px;padding:8px 10px;min-width:150px}
.sym b{font:600 16px ui-monospace,SFMono-Regular,Menlo,monospace;display:block;margin-bottom:6px}
select,input[type=text]{font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:5px 7px;width:100%}
select+select{margin-top:6px}
button{font:inherit;border-radius:7px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:7px 13px;cursor:pointer}
button.ok{background:var(--acc);border-color:var(--acc);color:var(--card);font-weight:600}
.done button.ok{background:var(--accbg);color:var(--acc)}
.reads{color:var(--mute);font-size:13.5px;margin:6px 0 0}.reads b{color:var(--ink)}
details{margin-top:10px}summary{cursor:pointer;color:var(--mute);font-size:13.5px}
.ex{border-top:1px solid var(--line);padding:10px 0 2px;margin-top:8px}
.ex .r{font-weight:600}.ex a{color:var(--acc);font-size:13px;margin-left:8px;word-break:break-all}
.ex p{margin:6px 0 0;font-size:13.5px;color:var(--mute)}.ex .rn{color:var(--ink)}mark{background:var(--hl);color:var(--ink);border-radius:3px;padding:1px 4px;font-weight:600}
.note{margin-top:10px}.help{font-size:13.5px;color:var(--mute);margin:0 0 16px}.help code{color:var(--ink)}
.saved{color:var(--acc);font-size:13px;min-width:70px}
.more{background:var(--hl);color:var(--ink);border-radius:7px;padding:8px 12px;margin:0 0 12px;font-size:13.5px}
.addrow{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:13.5px;color:var(--mute);margin:8px 0 2px}.addrow .addin{width:110px}
.legend{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 18px;margin:0 0 18px}.legend summary{font-weight:600;color:var(--ink);font-size:15px}
.legend table{border-collapse:collapse;width:100%;margin:10px 0 6px;font-size:13.5px}.legend th{text-align:left;color:var(--mute);font-weight:600;padding:6px 10px 6px 0;border-bottom:1px solid var(--line)}
.legend td{vertical-align:top;padding:8px 10px 8px 0;border-bottom:1px solid var(--line)}.legend td:first-child{width:17%}.legend td:last-child{width:25%;color:var(--mute)}.legend td:first-child code{display:inline-block;margin:0 0 3px}
.legend code,.help code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--bg);border-radius:4px;padding:1px 5px;color:var(--ink)}.legend .help{margin:10px 0 2px}
</style></head><body>
<header><h1>Grade parts for the Costa Blanca gold</h1>
<div class="sub">Each card is one grade as the gold has it. Cards marked "this route only" come first: their page prints more than the gold's grade (an obligatory or aid grade, say), so check the passage and add what is missing. Say what each symbol is, then press Confirm. Everything is saved the moment you change it; you can close the tab and come back.</div>
<div class="bar"><span class="prog" id="prog"></span><label><input type="checkbox" id="todo"> Show only cards still to confirm</label><span class="saved" id="saved"></span></div></header>
<main>
<details class="legend" open><summary>Legend: what each choice means</summary>
<table>
<tr><th>Choice</th><th>What it means</th><th>Example</th></tr>
<tr><td><code>free</code></td><td>The hardest climbing on the route when you climb it properly: hands and feet on the rock only, the rope and gear just there to catch a fall. This is "the grade" most people quote. Pick its system in the second box.</td><td>the <b>6b</b> of <code>6b/A2</code></td></tr>
<tr><td><code>obligatory</code></td><td>The hardest climbing you <b>cannot avoid</b>. On many bolted routes you can get past the hardest moves by pulling on a quickdraw or standing in a sling. The obligatory grade is what is left after that: the level you must really be able to climb, or you do not get up. It is always the same or easier than the free grade. Pages write it "obl.", "obligado", "obligatoire", "oblig.".</td><td>the <b>6a</b> of <code>6b+ (6a obl.)</code> or of <code>6b+&gt;6a</code></td></tr>
<tr><td><code>aid</code></td><td>Spanish pages call it <b>Artificial</b>, French <b>artif</b>. How hard the pulling-on-gear sections are. A0 is simply grabbing a bolt or a sling; A1, A2 and up mean standing in ladders on gear, getting harder and less secure.</td><td>the <b>A2</b> of <code>6b/A2</code></td></tr>
<tr><td><code>alpine</code></td><td>One overall grade for the whole outing (length, seriousness, how sustained), not for a move. French letters F, PD, AD, D, TD, ED; Spanish guides also write BD, MD.</td><td>the <b>PD</b> of <code>III, PD</code></td></tr>
<tr><td><code>british adjectival</code></td><td>The British overall grade for a trad route.</td><td>the <b>E2</b> of <code>E2 5b</code></td></tr>
<tr><td><code>commitment</code>, <code>objective danger</code>, <code>equipment</code>, <code>exposure</code></td><td>Camptocamp-style ratings: how remote and hard to retreat from; rockfall and similar dangers; how good the gear in place is; how bad a fall would be.</td><td><code>II</code>, <code>X2</code>, <code>P2</code>, <code>E1</code></td></tr>
<tr><td><code>other</code></td><td>A real grade of some other kind (ice, mixed, protection letters).</td><td><code>WI4</code>, <code>R</code></td></tr>
<tr><td><code>not a grade</code></td><td>A word or number that is no grade at all.</td><td><code>obl</code>, <code>max</code></td></tr>
</table>
<p class="help"><b>Reading two grades with a slash.</b> <code>6b/A2</code> usually means "6b if you free it, or A2 if you aid it": 6b is <code>free</code>, A2 is <code>aid</code>. <code>6a/6a+</code> is one free grade between the two. <b>System:</b> <code>french</code> looks like 6a, 6b+, 7a; <code>uiaa</code> is roman, IV+, VI-. <b>V-, V, V+</b> (and IV, IV+) are free grades too, and they can belong to either system: on a Spanish or French sport page that goes "V, V+, 6a, 6a+" they are the French-style fifth grade written in roman, so choose <code>french</code>; on an alpine or Dolomites-style page with VI and VII they are <code>uiaa</code>. Choose <code>unknown</code> if the page does not make it clear. If a card should not be scored at all, leave it unconfirmed and say why in the note.</p>
</details>
<div id="list"></div></main>
<script>
const PARTS = __PARTS__, SYSTEMS = __SYSTEMS__;
let rows = [];
const $ = (t, a = {}, ...k) => { const e = document.createElement(t); for (const [x, v] of Object.entries(a)) { if (x === 'on') for (const [ev, f] of Object.entries(v)) e.addEventListener(ev, f); else if (x === 'html') e.innerHTML = v; else if (v !== false && v != null) e.setAttribute(x, v === true ? '' : v); } e.append(...k.flat().filter(x => x != null)); return e; };
const esc = s => s.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
function bold(t, name) { const i = name ? t.lastIndexOf(name) : -1; return i < 0 ? esc(t) : esc(t.slice(0, i)) + '<b class="rn">' + esc(name) + '</b>' + esc(t.slice(i + name.length)); }
function mark(p, name) { return bold(p.before, name) + (p.grade ? '<mark>' + esc(p.grade) + '</mark>' : '') + esc(p.after); }
function reads(r) { const p = {}; for (const s of r.symbols) if (!['other', 'not_a_grade'].includes(s.part) && !(s.part in p)) p[s.part] = s.symbol + (s.part === 'free' && s.system && s.system !== 'unknown' ? ` (${s.system})` : ''); const t = Object.entries(p).map(([k, v]) => `${k.replace(/_/g, ' ')} <b>${esc(v)}</b>`); return t.length ? 'Reads as: ' + t.join(' · ') : 'Reads as: no grade part'; }
async function save(r) { const el = document.getElementById('saved'); el.textContent = 'saving…';
  try { const x = await fetch('/save', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ key: r.key, symbols: r.symbols, confirmed: r.confirmed, note: r.note }) }); if (!x.ok) throw new Error(await x.text()); el.textContent = 'saved'; }
  catch (e) { el.textContent = 'NOT SAVED: ' + e.message; el.style.color = 'var(--warn)'; } progress(); }
function progress() { const d = rows.filter(r => r.confirmed).length; document.getElementById('prog').textContent = `${d} of ${rows.length} confirmed`; }
function card(r) {
  const c = $('div', { class: 'card' + (r.confirmed ? ' done' : '') });
  const redraw = () => c.replaceWith(card(r));
  const changed = () => { r.confirmed = false; save(r); redraw(); };
  c.append($('div', { class: 'top' }, $('span', { class: 'grade' }, r.grade), $('span', { class: 'n' }, r.own ? `${r.examples[0].route} · this route only` : `${r.count} route${r.count > 1 ? 's' : ''}`), $('span', { class: 'spacer' }),
    $('button', { class: 'ok', on: { click: () => { r.confirmed = !r.confirmed; save(r); redraw(); if (document.getElementById('todo').checked) draw(); } } }, r.confirmed ? 'Confirmed ✓ (undo)' : 'Confirm')));
  c.append($('div', { class: 'syms' }, r.symbols.map(s => {
    const part = $('select', { 'aria-label': `what ${s.symbol} is`, on: { change: e => { s.part = e.target.value; if (s.part === 'free' && !s.system) s.system = 'unknown'; changed(); } } }, PARTS.map(p => $('option', { value: p, selected: p === s.part }, p.replace(/_/g, ' '))));
    const sys = s.part === 'free' ? $('select', { 'aria-label': `system of ${s.symbol}`, on: { change: e => { s.system = e.target.value; changed(); } } }, SYSTEMS.map(p => $('option', { value: p, selected: p === (s.system || 'unknown') }, p.replace(/_/g, ' ')))) : null;
    return $('div', { class: 'sym' }, $('b', {}, s.symbol), part, sys); })));
  if (r.own) c.prepend($('div', { class: 'more' }, $('b', {}, 'The page prints more than this grade. '), `Near it: ${r.more.join(', ')}. Read the passage below and add any symbol that is missing (for example the obligatory grade).`));
  const inp = $('input', { type: 'text', placeholder: 'e.g. 6a', 'aria-label': 'symbol to add', class: 'addin' });
  const add = () => { const v = inp.value.trim(); if (!v) return; r.symbols.push({ symbol: v, part: 'obligatory', system: null }); changed(); };
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') add(); });
  c.append($('div', { class: 'addrow' }, $('span', {}, 'Add a symbol the page prints:'), inp, $('button', { on: { click: add } }, 'Add'),
    r.symbols.length > 1 ? $('button', { on: { click: () => { r.symbols.pop(); changed(); } } }, `Remove “${r.symbols[r.symbols.length - 1].symbol}”`) : null));
  c.append($('p', { class: 'reads', html: reads(r) }));
  c.append($('details', { open: !r.confirmed }, $('summary', {}, `Where it is printed (${r.examples.length} page${r.examples.length > 1 ? 's' : ''})`),
    r.examples.map(e => $('div', { class: 'ex' }, $('span', { class: 'r' }, e.route), $('a', { href: e.url, target: '_blank', rel: 'noopener' }, 'open the page ↗'), $('p', { html: mark(e.passage, e.route) })))));
  c.append($('input', { class: 'note', type: 'text', placeholder: 'Note (optional): anything unclear, or why this should not be scored', value: r.note, on: { change: e => { r.note = e.target.value; save(r); } } }));
  return c;
}
function draw() { const only = document.getElementById('todo').checked; const l = document.getElementById('list'); l.replaceChildren(...rows.filter(r => !only || !r.confirmed).map(card)); progress(); }
document.getElementById('todo').addEventListener('change', draw);
fetch('/data').then(r => r.json()).then(d => { rows = d; draw(); });
</script></body></html>"""


def serve(port: int = 8765, dev_only: bool = False) -> None:
    page = PAGE.replace("__PARTS__", json.dumps(PARTS)).replace("__SYSTEMS__", json.dumps(SYSTEMS)).encode()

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
                self._send(200, page, "text/html; charset=utf-8")
            elif self.path == "/data":
                self._send(200, json.dumps(rows(dev_only), ensure_ascii=False).encode(), "application/json")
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

    print(f"grade parts sheet: http://127.0.0.1:{port}/  (saves to research-data/{LABELS})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--dev-only", action="store_true", help="tuning-half routes only (for checking the page)")
    a = ap.parse_args()
    serve(a.port, a.dev_only)

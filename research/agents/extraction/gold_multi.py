"""Gold for pages that describe SEVERAL routes: real blog and guide pages, labelled by a person.

The other gold is almost all one route per page (database pages), while the web pages the
Extract stage really reads mostly hold several. This builder makes that missing gold:

    propose  cleans each candidate page (a stored copy from the site crawl; no fetching)
             and asks today's extraction agent once for a first list of its routes.
             The list is only a starting point for the person.
    serve    a local page (127.0.0.1 only): per candidate page, a link to the live page,
             the cleaned text the agents will read, and an editable table of routes
             (name, grade as printed, length in metres, pitch count). Every change is
             saved at once to research-data/_gold/extraction/multi-labels.json.
    build    writes multi-items.jsonl + multi-split.json from the CONFIRMED pages only;
             build_gold.py picks them up like any other site builder's items.

Every item is on the tuning half ("dev"): these pages are read by people and by whoever
tunes the agents, so they can never be held-back test cases. Pitch grades are not
labelled, so they are marked unknown (`pitch_grades: null`) and not scored. A blank
length or pitch count means "the page does not state it". The text is from private
captures: served locally, never written into the repo.

    agent/.venv/bin/python research/agents/extraction/gold_multi.py propose
    agent/.venv/bin/python research/agents/extraction/gold_multi.py serve [--port 8766]
    agent/.venv/bin/python research/agents/extraction/gold_multi.py build
"""
from __future__ import annotations

import hashlib
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.core import agents, evalkit, store  # noqa: E402

OUT = "_gold/extraction"
CANDIDATES = f"{OUT}/multi-candidates.json"     # [{"url", "file" (stored page copy), "domain"}]
PAGES = f"{OUT}/multi-pages.json"               # {id: {"url", "domain", "text", "proposal": [...]}}
LABELS = f"{OUT}/multi-labels.json"             # {id: {"routes": [...], "confirmed", "note"}}
SOURCE = "web-multi"
FIELDS = ("name", "grade", "length_m", "pitches")


def page_id(url: str) -> str:
    return "multi-" + hashlib.sha256(url.encode()).hexdigest()[:10]


def _routes_of(records: list[dict]) -> list[dict]:
    """Native records -> the four things the person checks."""
    from research.agents.extraction import gold_web  # noqa: F401  (keeps the builder family together)
    out = []
    for r in records:
        g = (r.get("grade") or {}).get("value") or {}
        ln = (r.get("length") or {}).get("value") or {}
        unit = str(ln.get("unit") or "").strip().lower()
        out.append({"name": r["name"]["value"], "grade": g.get("original") or g.get("value") or "",
                    "length_m": ln.get("value") if unit in ("m", "mt", "mts", "metros", "metres", "meters", "metri", "meter") else None,
                    "pitches": (r.get("pitch_count") or {}).get("value")})
    return out


def propose(call=None, model: str | None = None, log=print) -> dict:
    """Clean every candidate page and get a first route list; resumable (done pages are kept)."""
    from research.stages import extract
    from research.stages.capture import clean_html
    pages = store.read_json(PAGES) if store.exists(PAGES) else {}
    for c in store.read_json(CANDIDATES):
        pid = page_id(c["url"])
        if pid in pages:
            continue
        text = clean_html(Path(c["file"]).read_bytes(), c["url"], mode="minimal")
        inp = {"capture": f"{OUT}/{pid}", "url": c["url"], "language_hint": None, "text": text, "pictures": []}
        try:
            got = extract.process(inp, source="gold", call=call, model=model)
            proposal = _routes_of(got["records"])
        except agents.UsageLimitError:
            raise
        except agents.AgentError as e:
            log(f"{pid}: no proposal ({e})")
            proposal = []
        pages[pid] = {"url": c["url"], "domain": c.get("domain"), "text": text, "proposal": proposal}
        store.write_json(PAGES, pages)
        log(f"{pid} {c['url']}: {len(proposal)} routes proposed")
    return pages


def _clean_row(r: dict) -> dict | None:
    name = str(r.get("name") or "").strip()
    if not name:
        return None

    def num(v):
        try:
            return int(float(str(v).replace(",", ".")))
        except (TypeError, ValueError):
            return None
    return {"name": name, "grade": str(r.get("grade") or "").strip() or None,
            "length_m": num(r.get("length_m")), "pitches": num(r.get("pitches"))}


def read_labels() -> dict:
    return store.read_json(LABELS) if store.exists(LABELS) else {}


def save(entry: dict) -> None:
    pid = entry.get("id")
    if not isinstance(pid, str) or not pid.startswith("multi-"):
        raise ValueError("no page id")
    labels = read_labels()
    labels[pid] = {"routes": [x for x in (_clean_row(r) for r in entry.get("routes") or []) if x],
                   "confirmed": bool(entry.get("confirmed")), "note": str(entry.get("note") or "")}
    store.write_json(LABELS, labels)


def translate() -> dict:
    """English reading aids for the pages that are not in English or Italian (resumable)."""
    from research.agents import reading_aid as aid
    done = pages = 0
    for p in (store.read_json(PAGES) if store.exists(PAGES) else {}).values():
        lang = aid.language_of(p["text"])
        if lang in aid.SKIP or lang is None:
            continue
        pages += 1
        try:
            done += aid.fill(aid.chunks(p["text"]), lang)
        except agents.UsageLimitError as e:
            return {"pages": pages, "passages_translated": done, "stopped": str(e)}
    return {"pages": pages, "passages_translated": done, "stopped": None}


def _english(text: str, cache: dict) -> tuple[str | None, str | None]:
    from research.agents import reading_aid as aid
    lang = aid.language_of(text)
    if lang in aid.SKIP or lang is None:
        return lang, None
    parts = [aid.get(c, cache) for c in aid.chunks(text)]
    return lang, ("".join((p or {}).get("english") or "[not translated yet]\n\n" for p in parts) if any(parts) else None)


def cards() -> list[dict]:
    from research.agents import reading_aid as aid
    cache = aid._load()
    labels, out = read_labels(), []
    for pid, p in (store.read_json(PAGES) if store.exists(PAGES) else {}).items():
        lab = labels.get(pid)
        lang, english = _english(p["text"], cache)
        out.append({"id": pid, "url": p["url"], "domain": p.get("domain"), "text": p["text"], "language": lang, "english": english,
                    "routes": lab["routes"] if lab else p["proposal"],
                    "confirmed": bool(lab and lab.get("confirmed")), "note": (lab or {}).get("note", "")})
    return out


def build() -> dict:
    """Confirmed pages -> multi-items.jsonl / multi-split.json (all on the tuning half)."""
    pages, labels = (store.read_json(PAGES) if store.exists(PAGES) else {}), read_labels()
    rows = []
    for pid, lab in sorted(labels.items()):
        p = pages.get(pid)
        if not p or not lab.get("confirmed") or not lab.get("routes"):
            continue
        dom = evalkit.registrable_domain(p["url"])
        rows.append({"id": pid, "source": SOURCE, "kind": evalkit.domain_kind(dom), "domain": dom,
                     "tags": ["multi_route_page", "hand_labelled"],
                     "input": {"capture": f"{OUT}/{pid}", "url": p["url"], "language_hint": None,
                               "text": p["text"], "pictures": []},
                     "expected": {"routes": [{"name": r["name"], "grade": r["grade"], "length_m": r["length_m"],
                                              "pitches": r["pitches"], "pitch_grades": None} for r in lab["routes"]]}})
    store.write_bytes(f"{OUT}/multi-items.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
    store.write_json(f"{OUT}/multi-split.json", {"dev": [r["id"] for r in rows], "test": []})
    return {"items": len(rows), "routes": sum(len(r["expected"]["routes"]) for r in rows)}


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Routes on a page: multi-route gold</title>
<style>
:root{--bg:#f6f5f1;--card:#fff;--ink:#1d1c1a;--mute:#6b675f;--line:#dedbd3;--acc:#2f6f4f;--accbg:#e4f0e9;--warn:#8a5a00}
@media (prefers-color-scheme:dark){:root{--bg:#161614;--card:#201f1d;--ink:#ecebe7;--mute:#a09c93;--line:#34322e;--acc:#7cc79f;--accbg:#1f3329;--warn:#e0b060}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);padding:14px 24px}
h1{font-size:18px;margin:0 0 4px}.sub{color:var(--mute);font-size:13.5px;max-width:92ch}
.bar{display:flex;gap:14px;align-items:center;margin-top:10px}.prog{font-weight:600;font-variant-numeric:tabular-nums}.saved{color:var(--acc);font-size:13px}
main{max-width:1180px;margin:0 auto;padding:18px 24px 80px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:18px}.card.done{border-color:var(--acc)}
.top{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap}.top a{color:var(--acc);font-weight:600;word-break:break-all}.dom{color:var(--mute);font-size:13px}.spacer{flex:1}
.cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:18px;margin-top:12px}@media (max-width:900px){.cols{grid-template-columns:1fr}}
.text{white-space:pre-wrap;font-size:13px;color:var(--mute);border:1px solid var(--line);border-radius:8px;padding:10px 12px;max-height:520px;overflow:auto;background:var(--bg)}
.tw{overflow-x:auto}table{border-collapse:collapse;width:100%}th{text-align:left;font-size:12.5px;color:var(--mute);font-weight:600;padding:4px 6px 6px 0}
td{padding:3px 6px 3px 0}input[type=text]{font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:5px 7px;width:100%}
td.n{width:92px}td.g{width:150px}td.x{width:34px}
button{font:inherit;border-radius:7px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:6px 12px;cursor:pointer}
button.ok{background:var(--acc);border-color:var(--acc);color:var(--card);font-weight:600}.done button.ok{background:var(--accbg);color:var(--acc)}
button.x{padding:3px 8px;color:var(--mute)}.row2{display:flex;gap:10px;margin-top:10px;align-items:center}.note{flex:1}
.tabs{display:flex;gap:6px;margin-bottom:6px;flex-wrap:wrap}.tabs button[aria-pressed=true]{background:var(--accbg);border-color:var(--acc)}
.help{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 18px;margin:0 0 18px;font-size:13.5px}.help li{margin:3px 0}
</style></head><body>
<header><h1>Routes on a page</h1>
<div class="sub">Each card is one real page that describes several routes. The table is a first guess: correct it against the page, then press Confirm. Everything is saved the moment you change it.</div>
<div class="bar"><span class="prog" id="prog"></span><span class="saved" id="saved"></span></div></header>
<main>
<div class="help"><b>What to check on each page</b><ul>
<li><b>One row per route the page describes</b> (a route with at least one fact: a grade, a length, pitches, a description). Delete rows for routes that are only mentioned by name, for promotional or "nearby" cards, and for anything that is not a climbing route. Add rows the guess missed.</li>
<li><b>Name</b>: as the page writes it.</li>
<li><b>Grade</b>: the whole grade as the page prints it for that route, for example <code>6b+ (6a obl.)</code> or <code>V+/A1</code>. Leave blank if the page gives none.</li>
<li><b>Length (m)</b>: only a climbing length the page states in metres. A height gain or an altitude is not a length. Leave blank if none.</li>
<li><b>Pitches</b>: only a pitch count the page states, or a complete pitch list you can count. Leave blank if none.</li>
<li>If a page is not really about several routes, or is too unclear to label, leave it unconfirmed and say why in the note.</li></ul>
Pages in French, German or Spanish have an "English" tab above the text: a machine translation to help you read. Copy names and grades from the original. The left box is the page's text exactly as the agents will read it. Use "open the page" to see the real page.</div>
<div id="list"></div></main>
<script>
let cards = [];
const $ = (t, a = {}, ...k) => { const e = document.createElement(t); for (const [x, v] of Object.entries(a)) { if (x === 'on') for (const [ev, f] of Object.entries(v)) e.addEventListener(ev, f); else if (v !== false && v != null) e.setAttribute(x, v === true ? '' : v); } e.append(...k.flat().filter(x => x != null)); return e; };
async function save(c) { const el = document.getElementById('saved'); el.textContent = 'saving…';
  try { const x = await fetch('/save', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id: c.id, routes: c.routes, confirmed: c.confirmed, note: c.note }) }); if (!x.ok) throw new Error(await x.text()); el.textContent = 'saved'; el.style.color = ''; }
  catch (e) { el.textContent = 'NOT SAVED: ' + e.message; el.style.color = 'var(--warn)'; }
  document.getElementById('prog').textContent = `${cards.filter(x => x.confirmed).length} of ${cards.length} pages confirmed`; }
function card(c) {
  const el = $('div', { class: 'card' + (c.confirmed ? ' done' : '') });
  const redraw = () => el.replaceWith(card(c));
  const touched = () => { c.confirmed = false; save(c); };
  const cell = (r, k, cls, ph) => $('td', { class: cls }, $('input', { type: 'text', value: r[k] ?? '', placeholder: ph, 'aria-label': k, on: { change: e => { r[k] = e.target.value; touched(); el.classList.remove('done'); el.querySelector('button.ok').textContent = 'Confirm page'; } } }));
  el.append($('div', { class: 'top' }, $('a', { href: c.url, target: '_blank', rel: 'noopener' }, 'open the page ↗'), $('span', { class: 'dom' }, c.url), $('span', { class: 'spacer' }),
    $('button', { class: 'ok', on: { click: () => { c.confirmed = !c.confirmed; save(c); redraw(); } } }, c.confirmed ? 'Confirmed ✓ (undo)' : 'Confirm page')));
  const table = $('table', {}, $('tr', {}, ['Route name', 'Grade as printed', 'Length (m)', 'Pitches', ''].map(h => $('th', {}, h))),
    c.routes.map((r, i) => $('tr', {}, cell(r, 'name', '', 'name'), cell(r, 'grade', 'g', 'none'), cell(r, 'length_m', 'n', 'none'), cell(r, 'pitches', 'n', 'none'),
      $('td', { class: 'x' }, $('button', { class: 'x', title: 'Delete this row', 'aria-label': 'delete row', on: { click: () => { c.routes.splice(i, 1); touched(); redraw(); } } }, '×')))));
  const textBox = $('div', { class: 'text', tabindex: 0 }, c.text);
  const tabs = c.english ? $('div', { class: 'tabs' }, ...[['Original', false], [`English (machine translation from ${c.language}: a reading aid only)`, true]].map(([t, v]) =>
    $('button', { 'aria-pressed': String(!v), on: { click: e => { textBox.textContent = v ? c.english : c.text; for (const b of e.target.parentNode.children) b.setAttribute('aria-pressed', String(b === e.target)); } } }, t))) : null;
  el.append($('div', { class: 'cols' }, $('div', {}, tabs, textBox),
    $('div', {}, $('div', { class: 'tw' }, table), $('div', { class: 'row2' }, $('button', { on: { click: () => { c.routes.push({ name: '', grade: '', length_m: null, pitches: null }); redraw(); } } }, '+ Add a route'), $('span', { class: 'dom' }, `${c.routes.length} routes`)),
      $('div', { class: 'row2' }, $('input', { class: 'note', type: 'text', placeholder: 'Note (optional): anything unclear, or why this page should not be used', value: c.note, on: { change: e => { c.note = e.target.value; save(c); } } })))));
  return el;
}
fetch('/data').then(r => r.json()).then(d => { cards = d; document.getElementById('list').replaceChildren(...cards.map(card)); document.getElementById('prog').textContent = `${cards.filter(x => x.confirmed).length} of ${cards.length} pages confirmed`; });
</script></body></html>"""


def serve(port: int = 8766) -> None:
    page = PAGE.encode()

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

    print(f"multi-route sheet: http://127.0.0.1:{port}/  (saves to research-data/{LABELS})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["propose", "serve", "build", "translate"])
    ap.add_argument("--port", type=int, default=8766)
    a = ap.parse_args()
    if a.what == "propose":
        try:
            print(f"{len(propose())} pages ready")
        except agents.UsageLimitError as e:
            print(f"stopped: {e}; run again to continue")
    elif a.what == "build":
        print(build())
    elif a.what == "translate":
        print(translate())
    else:
        serve(a.port)

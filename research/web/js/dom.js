// Small DOM helpers. Every piece of data goes in as a text node, never as HTML:
// captured pages and source wording are shown escaped, by construction.

export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'style' && typeof v === 'object') for (const [sk, sv] of Object.entries(v)) { if (sk.startsWith('--')) el.style.setProperty(sk, sv); else el.style[sk] = sv; }
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k === 'value') el.value = v;
      else if (k === 'checked') el.checked = !!v;
      else if (v === true) el.setAttribute(k, '');
      else el.setAttribute(k, v);
    }
  }
  append(el, kids);
  return el;
}

export function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false || k === true) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}

// native append() turns null into the text "null"; conditional children are common here
const nativeAppend = Element.prototype.append;
Element.prototype.append = function (...kids) { return nativeAppend.apply(this, kids.flat(Infinity).filter(k => k != null && k !== false && k !== true)); };
const fragAppend = DocumentFragment.prototype.append;
DocumentFragment.prototype.append = function (...kids) { return fragAppend.apply(this, kids.filter(k => k != null && k !== false)); };

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

function quoteRegex(q) {
  const parts = q.trim().split(/\s+/).map(p => p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  return parts.length ? new RegExp(parts.join('\\s+'), 'gi') : null;
}

// text with every quote marked; returns a fragment of text nodes and <mark> elements
export function highlight(text, quotes) {
  const ranges = [];
  for (const q of quotes || []) {
    if (!q || q.trim().length < 2) continue;
    const re = quoteRegex(q);
    if (!re) continue;
    let m, n = 0;
    while ((m = re.exec(text)) && n++ < 50) {
      ranges.push([m.index, m.index + m[0].length, q]);
      if (m[0].length === 0) re.lastIndex++;
    }
  }
  ranges.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  const frag = document.createDocumentFragment();
  let at = 0;
  for (const [s, e, q] of ranges) {
    if (s < at) continue;
    frag.append(document.createTextNode(text.slice(at, s)));
    frag.append(h('mark', { class: 'q', dataset: { q } }, text.slice(s, e)));
    at = e;
  }
  frag.append(document.createTextNode(text.slice(at)));
  return frag;
}

export function fmtVal(v) {
  if (v == null || v === '') return '—';
  if (typeof v === 'number') return String(v);
  if (typeof v === 'string') return v;
  if (Array.isArray(v)) return v.map(fmtVal).join(', ');
  if (typeof v === 'object') {
    if ('value' in v && 'system' in v) {   // a grade: the main grade, then each printed part under its own scale
      const main = v.system ? `${v.value} (${v.system})` : String(v.value);
      const p = v.parts || {};
      const extra = [...(p.free || []).slice(1).map(g => `also ${g.value}${g.system ? ` (${g.system})` : ''}`),
        ...['obligatory', 'aid', 'alpine', 'british_adjectival', 'commitment', 'objective_danger', 'equipment', 'exposure']
          .filter(k => p[k] && p[k] !== v.value).map(k => `${k.replace(/_/g, ' ')} ${p[k]}`),
        ...(p.other || []), ...(p.unassigned || []).map(x => `NOT LISTED: ${x}`)];
      return extra.length ? `${main} · ${extra.join(' · ')}` : main;
    }
    if ('value' in v && 'unit' in v) return `${v.value} ${v.unit}`;
    if ('as_written' in v && typeof v.as_written === 'string') return v.as_written;
    if ('text' in v) return fmtVal(v.text);
    if ('value' in v) return fmtVal(v.value);
    const s = Object.entries(v).filter(([, x]) => x != null && x !== '' && !(Array.isArray(x) && !x.length))
      .map(([k, x]) => `${k.replace(/_/g, ' ')}: ${fmtVal(x)}`).join(' · ');
    return s || '—';
  }
  return String(v);
}

export function short(s, n = 140) { s = String(s ?? ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; }

// a field's value for display: lengths are stored in metres
export function fmtField(field, v) {
  if (typeof v === 'number' && /(^|\.)length$|length_m$|abseil_lengths\.\d+$/.test(field || '')) return `${v} m`;
  return fmtVal(v);
}

export function humanField(f) {
  const map = { crux: 'Crux (the page calls this pitch the hardest part of the route)', status: 'Status (project: not climbed yet)', proposed_grade: 'Proposed grade (a guess for a project, not the grade)', pitch_count: 'Pitch count', first_ascent: 'First ascent', access_text: 'Access', restriction_text: 'Restrictions', length: 'Length' };
  if (map[f]) return map[f];
  let m;
  if ((m = f.match(/^(approach|parking)\.ways\.(\d+)$/))) return `${m[1] === 'approach' ? 'Approach' : 'Parking'}, way ${m[2]} (one of several the sources give; none is chosen)`;
  if ((m = f.match(/^retreat\.(\d+)$/))) return `Retreat ${m[1]} (where the route can be abandoned; not the way down)`;
  if ((m = f.match(/^abseils_on_route\.(\d+)$/))) return `Abseil on the way in or on the route ${m[1]} (not the way down)`;
  if ((m = f.match(/^descent\.down_route\.(\d+)$/))) return `The abseils go down another route ${m[1]}`;
  if ((m = f.match(/^descent\.abseil_lengths\.(\d+)$/))) return `Abseil length ${m[1]} (the page does not say which abseil)`;
  if ((m = f.match(/^flags\.(\d+)$/))) return `Stated yes or no ${m[1]} (a flag the page states in words)`;
  if ((m = f.match(/^(approach|parking)\.difficulty\.(\d+)$/))) return `${m[1] === 'approach' ? 'Approach' : 'Parking'} difficulty ${m[2]} (the page's words)`;
  if ((m = f.match(/^site\.(\w+)$/))) return `Website field: ${m[1]} (your own entry)`;
  const s = f.replace(/\.map_features$/, ' map').replace(/[._]/g, ' ');
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function ago(ts) {
  if (!ts) return '';
  const d = new Date(ts.replace(/([+-]\d\d)(\d\d)$/, '$1:$2'));
  if (isNaN(d)) return ts;
  const s = (Date.now() - d) / 1000;
  if (s < 90) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
}

// an absolute date and time, for attributions that must name when ("2 Dec 2026, 14:05")
export function fmtDate(ts) {
  if (!ts) return '';
  const d = new Date(ts.replace(/([+-]\d\d)(\d\d)$/, '$1:$2'));
  if (isNaN(d)) return ts;
  return d.toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function domain(url) { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return url || ''; } }
// an actor recorded with no name (older runs) is shown by its kind, never as "undefined"
export function actorName(a) { return !a ? '' : a.name ? `${a.kind === 'agent' ? 'agent ' : ''}${a.name}` : (a.kind || ''); }

export function toast(msg, err = false) {
  const t = h('div', { class: 'toast' + (err ? ' err' : ''), role: err ? 'alert' : 'status' }, msg);
  document.getElementById('toasts').append(t);
  setTimeout(() => t.remove(), err ? 9000 : 3500);
}

// modal confirm; body is nodes or text. Resolves true on OK. `ready()` (optional) keeps
// OK disabled until it returns true; it is re-checked on every input in the dialog.
export function confirmDlg(title, body, okLabel = 'OK', { ready = null, wide = false } = {}) {
  const dlg = document.getElementById('dlg');
  const ok = document.getElementById('dlg-ok');
  const b = document.getElementById('dlg-b');
  document.getElementById('dlg-t').textContent = title;
  append(clear(b), [body]);
  ok.textContent = okLabel;
  dlg.classList.toggle('wide', wide);
  const check = () => { ok.disabled = ready ? !ready() : false; };
  check();
  b.oninput = check; b.onchange = check;
  dlg.returnValue = '';
  dlg.showModal();
  return new Promise(res => dlg.addEventListener('close', () => { b.oninput = b.onchange = null; ok.disabled = false; res(dlg.returnValue === 'ok'); }, { once: true }));
}

// A disclosure: a header line you click (or focus and press Enter or Space) to open or close
// a body. It is a real <details>, so it is keyboard reachable and read out as expandable.
// With a key, the open or closed state is kept per key in this browser. `head` is the
// header line (nodes or text); `body` is the content (nodes, text, or a function called the
// first time it opens). Options: open (the default when nothing is stored), cls, title,
// storeKey (a full localStorage key, for states kept under an older name).
const DISC = 'rd-open:';
export function disclosure(key, head, body, { open = false, cls = '', title = null, storeKey = null } = {}) {
  const sk = storeKey || (key ? DISC + key : null);
  let isOpen = open;
  if (sk) { try { const v = localStorage.getItem(sk); if (v === 'open') isOpen = true; else if (v === 'closed') isOpen = false; } catch { /* private mode */ } }
  const inner = h('div', { class: 'disc-b' });
  let filled = false;
  const fill = () => { if (filled) return; filled = true; append(inner, [typeof body === 'function' ? body() : body]); };
  const d = h('details', { class: ('disc ' + cls).trim(), open: isOpen }, h('summary', { class: 'disc-h', title }, head), inner);
  if (isOpen) fill();
  d.addEventListener('toggle', () => {
    if (d.open) fill();
    if (sk) { try { localStorage.setItem(sk, d.open ? 'open' : 'closed'); } catch { /* private mode */ } }
  });
  return d;
}
// the explanation of a screen or a section, closed until asked for
export function about(key, ...body) {
  return disclosure('about:' + key, 'About this screen', h('div', { class: 'about-t' }, body), { cls: 'about' });
}
export function aboutSec(key, ...body) {
  return disclosure('about:' + key, 'What this means', h('div', { class: 'about-t' }, body), { cls: 'about' });
}

export function kbd(k) { return h('span', { class: 'k' }, k); }
export function chip(text, cls = '') { return h('span', { class: 'chip ' + cls }, text); }
export const NEEDS_BROWSER_HELP = 'This page is drawn by script: the saved HTML does not hold its content, so its cleaned text is not trusted and Extract does not read it. A later deployment can fetch it with a headless browser.';
export function browserChip(reason) {
  return h('span', { class: 'chip needs-browser', title: NEEDS_BROWSER_HELP + (reason ? `\n\nWhy: ${reason}` : '') }, 'needs a browser');
}
export function srcTag(text) { return h('span', { class: 'src-tag', title: 'from a source' }, text); }
export function curTag(text) { return h('span', { class: 'cur-tag', title: 'placed or entered by a curator' }, text); }
export function ext(href, text) {
  // links to the source site open outside the app; we never render the page itself
  return h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, text ?? href);
}

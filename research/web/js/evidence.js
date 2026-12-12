// Evidence pane: one tab per captured page, its text shown ESCAPED (text nodes only),
// every quote marked, the hot quote scrolled into view. Raw HTML is never rendered.
// Above the text: the pictures captured with that page (thumbnails, click to enlarge),
// each with its caption or alt text, the picture agent's label and its rights label.
// Database captures (JSON) are shown as a key/value outline with the quoted path marked.
import { call } from './api.js';
import { h, clear, chip, highlight, ext, ago, short, browserChip } from './dom.js';

const cache = new Map();
export async function captureText(rid, key) {
  if (!cache.has(key)) cache.set(key, call('web.capture', { research_id: rid, key }).catch(e => ({ error: e.message })));
  return cache.get(key);
}

const picListCache = new Map();
export function pictureList(rid, key) {
  if (!picListCache.has(key)) picListCache.set(key, call('web.pictures', { research_id: rid, key }).catch(e => ({ error: e.message, pictures: [] })));
  return picListCache.get(key);
}

const imgCache = new Map();
// a data: URL for a captured raster picture (the API refuses anything else)
export function pictureURL(rid, key) {
  if (!imgCache.has(key)) {
    imgCache.set(key, call('web.picture', { research_id: rid, key })
      .then(r => `data:${r.content_type};base64,${r.data}`)
      .catch(e => { imgCache.delete(key); throw e; }));
  }
  return imgCache.get(key);
}

const RIGHTS = { own: 'own', open_licence: 'open licence', permission_held: 'permission held', copyrighted: 'copyrighted' };
export const rightsText = r => RIGHTS[r] || (r ? r.replace(/_/g, ' ') : 'rights unknown');

export function privateMark(small = false) {
  return h('span', { class: 'priv' + (small ? ' s' : ''), title: 'Copyrighted or of unknown rights: kept as private evidence, never published' },
    small ? 'private' : 'Private evidence · cannot be published');
}

function labelText(l) {
  if (!l) return null;
  if (l.error) return 'label failed';
  return [l.kind && l.kind.replace(/_/g, ' '), l.legibility && `${l.legibility} legibility`].filter(Boolean).join(' · ') || null;
}

// one thumbnail; `p` is a row from web.pictures
export function thumb(rid, p, { onOpen } = {}) {
  const img = h('img', { alt: p.alt || p.caption || 'captured picture', loading: 'lazy' });
  const box = h('button', { class: 'th-img', title: 'Enlarge', onclick: () => (onOpen || openPicture)(rid, p) }, img);
  if (p.servable && p.key) {
    pictureURL(rid, p.key).then(u => { img.src = u; }).catch(e => { img.replaceWith(h('span', { class: 'th-none' }, short(e.message, 60))); });
  } else {
    img.replaceWith(h('span', { class: 'th-none' }, p.status !== 'ok' ? `not captured: ${p.reason || p.status}` : (p.content_type || '').includes('svg') ? 'vector picture, not shown (it can carry script)' : 'not shown'));
  }
  const lt = labelText(p.label);
  return h('figure', { class: 'th' + (p.private ? ' is-priv' : '') },
    box, p.private ? privateMark(true) : null,
    h('figcaption', {},
      h('span', { class: 'cap' }, p.caption || p.alt || h('i', {}, 'no caption or alt text')),
      h('span', { class: 'meta' }, chip(rightsText(p.rights), p.private ? 'priv-chip' : 'allowed'), lt ? chip(lt, 'lbl') : null)));
}

export function pictureStrip(rid, list, { title = 'Pictures captured with this page' } = {}) {
  if (!list.length) return null;
  const priv = list.filter(p => p.private).length;
  return h('section', { class: 'pics' },
    h('div', { class: 'pics-h' }, h('span', { class: 'eyebrow' }, `${title} · ${list.length}`),
      priv ? h('span', { class: 'muted' }, `${priv} private: shown here as evidence only`) : null),
    h('div', { class: 'pics-row' }, list.map(p => thumb(rid, p))));
}

// lightbox: the picture large, with everything the capture knows about it
export function openPicture(rid, p) {
  let dlg = document.getElementById('lightbox');
  if (!dlg) {
    dlg = h('dialog', { id: 'lightbox', class: 'lightbox' });
    dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
    document.body.append(dlg);
  }
  const img = h('img', { alt: p.alt || p.caption || 'captured picture' });
  const stage = h('div', { class: 'lb-stage' }, p.servable ? img : h('div', { class: 'empty' }, 'This picture is not shown in the app.'));
  if (p.servable) pictureURL(rid, p.key).then(u => { img.src = u; }).catch(e => stage.replaceChildren(h('div', { class: 'empty' }, e.message)));
  const lt = labelText(p.label);
  clear(dlg).append(
    stage,
    h('aside', { class: 'lb-side' },
      h('div', { class: 'row' }, h('span', { class: 'eyebrow' }, 'Captured picture'), h('span', { class: 'spacer' }),
        h('button', { class: 'btn small', onclick: () => dlg.close(), autofocus: true }, 'Close', h('span', { class: 'k' }, 'Esc'))),
      p.private ? h('div', { class: 'priv-box' }, privateMark(), h('p', {}, `Rights: ${rightsText(p.rights)}. It may be read as evidence for a fact, but it is never attached to a published record.`))
        : h('div', { class: 'okbox' }, `Rights: ${rightsText(p.rights)}. It may be attached when the route is published.`),
      h('dl', { class: 'kv' },
        h('dt', {}, 'Caption'), h('dd', {}, p.caption || h('span', { class: 'muted' }, 'none')),
        h('dt', {}, 'Alt text'), h('dd', {}, p.alt || h('span', { class: 'muted' }, 'none')),
        h('dt', {}, 'Picture agent'), h('dd', {}, lt || h('span', { class: 'muted' }, 'not labelled yet')),
        p.label?.note ? [h('dt', {}, 'Agent note'), h('dd', {}, p.label.note)] : null,
        p.label && !p.label.error ? [h('dt', {}, 'Printed on it'), h('dd', {}, p.label.printed_credit || h('span', { class: 'muted' }, 'printed_credit' in p.label ? 'no credit printed' : 'not read yet'))] : null,
        h('dt', {}, 'Address'), h('dd', {}, p.url ? ext(p.url, short(p.url, 80)) : '—'),
        h('dt', {}, 'Size'), h('dd', {}, p.bytes ? `${Math.round(p.bytes / 1024)} KB · ${p.content_type}` : (p.content_type || '—'))),
      p.nearby ? h('div', {}, h('div', { class: 'eyebrow', style: { margin: '10px 0 4px' } }, 'Text beside it on the page'), h('p', { class: 'nearby' }, short(p.nearby, 600))) : null));
  if (!dlg.open) dlg.showModal();
}

// -- JSON outline: database captures as key/value, quoted path marked ------------------
const fold = s => String(s).toLowerCase().replace(/\s+/g, ' ').trim();

// "$.payload.routes[document_id=1542472].height_diff_difficulties" -> concrete keys in obj
export function resolvePath(obj, path) {
  if (!path || !path.startsWith('$')) return null;
  const steps = [];
  const re = /\.([^.[\]]+)|\[(\d+)\]|\[([^=\]]+)=([^\]]*)\]/g;
  let m, cur = obj;
  while ((m = re.exec(path.slice(1)))) {
    if (m[1] != null) { if (cur == null || typeof cur !== 'object' || !(m[1] in cur)) return null; steps.push(m[1]); cur = cur[m[1]]; }
    else if (m[2] != null) { const i = Number(m[2]); if (!Array.isArray(cur) || i >= cur.length) return null; steps.push(i); cur = cur[i]; }
    else {
      if (!Array.isArray(cur)) return null;
      const i = cur.findIndex(x => x && typeof x === 'object' && String(x[m[3]]) === m[4]);
      if (i < 0) return null; steps.push(i); cur = cur[i];
    }
  }
  return steps;
}

function jsonOutline(obj, quotes, paths = []) {
  const want = paths.map(p => resolvePath(obj, p)).filter(Boolean).map(p => p.join('\u0001'));
  const atPath = path => want.includes(path.join('\u0001'));
  const underPath = path => want.some(w => w === path.join('\u0001') || w.startsWith(path.join('\u0001') + '\u0001'));
  const qs = want.length ? [] : (quotes || []).filter(q => q && q.trim().length > 1).map(fold);
  const hits = [];
  const hasQuote = v => typeof v === 'string' || typeof v === 'number' ? qs.some(q => fold(v).includes(q) || (q.length > 2 && q.includes(fold(v)) && fold(v).length > 2)) : false;
  function onPath(v) {
    if (v && typeof v === 'object') return Object.values(v).some(onPath);
    return hasQuote(v);
  }
  function node(k, v, path, depth) {
    const label = h('span', { class: 'jk' }, Array.isArray(v) ? `${k} [${v.length}]` : String(k));
    if (v && typeof v === 'object') {
      const hot = want.length ? underPath(path) : onPath(v);
      const kids = Array.isArray(v) ? v.map((x, i) => node(i, x, [...path, i], depth + 1)) : Object.entries(v).map(([kk, x]) => node(kk, x, [...path, kk], depth + 1));
      const d = h('details', { class: 'jo' + (hot ? ' onpath' : ''), open: hot || depth < 1 || JSON.stringify(v).length < 240 }, h('summary', {}, label), h('div', { class: 'jc' }, kids));
      return d;
    }
    const hot = want.length ? atPath(path) : hasQuote(v);
    const val = v === null ? h('i', {}, 'null') : typeof v === 'string' ? highlight(v, quotes) : String(v);
    const row = h('div', { class: 'jl' + (hot ? ' hit' : '') }, label, h('span', { class: 'jv' + (typeof v === 'string' ? ' s' : '') }, val));
    if (hot) hits.push({ row, path });
    return row;
  }
  const root = h('div', { class: 'joutline' }, Array.isArray(obj) ? obj.map((x, i) => node(i, x, [i], 0))
    : obj && typeof obj === 'object' ? Object.entries(obj).map(([k, v]) => node(k, v, [k], 0)) : String(obj));
  return { root, hits };
}

export function evidencePane(rid, { emptyText = 'Pick a value to see the page it came from.' } = {}) {
  const tabsEl = h('div', { class: 'tabs', role: 'tablist' });
  const body = h('div', { class: 'ev-body' });
  const el = h('div', { class: 'ev-text' }, tabsEl, body);
  let tabs = [], cur = null, extra = null;

  function setTabs(list, extraTab = null) {
    tabs = list; extra = extraTab;
    drawTabs();
    if (!list.find(t => t.key === cur)) { cur = null; clear(body).append(h('div', { class: 'empty' }, emptyText)); }
  }
  function drawTabs() {
    clear(tabsEl);
    for (const t of tabs) {
      tabsEl.append(h('button', { class: 'tab', role: 'tab', 'aria-selected': String(t.key === cur), onclick: () => open(t.key) },
        t.label, t.lang ? chip(t.lang, 'lang') : null));
    }
    if (extra) tabsEl.append(h('button', { class: 'tab', role: 'tab', 'aria-selected': String(cur === '__extra'), onclick: () => { cur = '__extra'; drawTabs(); clear(body).append(extra.render()); } }, extra.label));
  }
  async function open(key, hot, hotPath) {
    cur = key; drawTabs();
    const t = tabs.find(x => x.key === key) || { key, quotes: hot ? [hot] : [], paths: hotPath ? [hotPath] : [] };
    clear(body).append(h('div', { class: 'loading' }, 'Loading the captured text…'));
    const [c, pics] = await Promise.all([captureText(rid, key), pictureList(rid, key)]);
    if (cur !== key) return;
    clear(body);
    if (c.error) { body.append(h('div', { class: 'empty' }, h('b', {}, 'This capture could not be read.'), c.error)); return; }
    const m = c.manifest || {};
    body.append(h('div', { class: 'ev-meta' },
      chip(m.source || '?'), m.rights ? chip(rightsText(m.rights)) : null,
      m.fetched_at ? h('span', {}, `captured ${ago(m.fetched_at)}`) : null,
      m.url ? ext(m.url, m.url.length > 70 ? m.url.slice(0, 69) + '…' : m.url) : null,
      m.needs_browser ? browserChip(m.needs_browser_reason) : null));
    if (m.needs_browser) body.append(h('p', { class: 'warnbox' }, 'This page needs a browser: the text below is only what the saved HTML shows, not the page as a reader sees it. Extract does not read it.'));
    const list = pics.pictures || [];
    if (c.picture) {
      const self = list.find(p => p.key === c.manifest_key) || { ...m, key: c.manifest_key, servable: true, private: !['own', 'open_licence', 'permission_held'].includes(m.rights) };
      body.append(pictureStrip(rid, [self], { title: 'This capture is a picture' }));
      return;
    }
    body.append(pictureStrip(rid, list));
    if (!c.text) {
      body.append(h('div', { class: 'empty' }, h('b', {}, 'No text for this capture.'), `Text status: ${m.text_status || 'none'}. The raw page is stored but never rendered here.`));
      return;
    }
    const quotes = [...new Set([...(t.quotes || []), ...(hot ? [hot] : [])])];
    if (c.text_from?.includes('JSON')) {
      let parsed = null;
      try { parsed = JSON.parse(c.text); } catch { /* fall back to text */ }
      if (parsed !== null) {
        const paths = hotPath ? [hotPath] : (t.paths || []);
        const { root, hits } = jsonOutline(parsed, quotes, paths);
        body.append(h('div', { class: 'jpath' }, hits.length
          ? [h('span', { class: 'eyebrow' }, 'Quoted at'), hits.slice(0, 4).map(x => h('button', { class: 'jp', onclick: () => x.row.scrollIntoView({ block: 'center' }) }, x.path.join(' › ')))]
          : h('span', { class: 'muted' }, 'A database record. Every key is shown; no quote of this page is in use here.')),
          paths.length ? h('p', { class: 'muted', style: { margin: '0 0 6px', fontSize: '11.5px' } }, 'Marked by the exact path each value was read from.') : null,
          root, h('p', { class: 'escaped-note' }, `${c.text_from}, shown as an outline${c.truncated ? ', cut at 400,000 characters' : ''}.`));
        const target = (hot && hits.find(x => x.row.textContent.toLowerCase().includes(fold(hot)))) || hits[0];
        if (target) { target.row.classList.add('hot'); target.row.scrollIntoView({ block: 'center' }); }
        return;
      }
    }
    const pre = h('pre', { class: 'captext' });
    pre.append(highlight(c.text, quotes));
    body.append(pre, h('p', { class: 'escaped-note' }, `${c.text_from}${c.truncated ? ', cut at 400,000 characters' : ''} · shown as plain text; the page’s own HTML is never run.`));
    const target = (hot && [...pre.querySelectorAll('mark.q')].find(mk => mk.dataset.q === hot)) || pre.querySelector('mark.q');
    if (target) { target.classList.add('hot'); target.scrollIntoView({ block: 'center' }); }
  }
  return { el, setTabs, open, get current() { return cur; } };
}

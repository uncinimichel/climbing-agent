// The Published screen without the app shell: map and list of every drafted or published route,
// in two colours, and the multi-pitch.com style card and page of a published one. Used by
// views/published.js and by the stand-alone mock page. Data: the result of web.published_map.
import { h, clear } from './dom.js';
import { makeMap } from './map.js';
import { mpCard, mpPage } from './mpcard.js';

const SORTS = {
  name: { label: 'Name', key: r => (r.name || r.route).toLowerCase() },
  crag: { label: 'Crag', key: r => `${(r.crag_name || r.crag).toLowerCase()}\u0000${(r.name || '').toLowerCase()}` },
  grade: { label: 'Grade as written', key: r => r.grade || null },
  length: { label: 'Length', key: r => r.length_m ?? null },
  published: { label: 'Published first', key: r => (r.published ? 0 : 1) },
  state: { label: 'Out of date first', key: r => (!r.published ? 4 : { left_behind: 0, out_of_date: 1, not_known: 2 }[r.currency?.state] ?? 3) },
};
// a published route is current only when the check says so: out of date, left behind and
// not known (published before the check existed) are the third state (research/stages/outofdate.py)
const stale = r => !!r.published && r.currency?.state !== 'current';
const STATE_WORDS = { out_of_date: 'out of date', left_behind: 'left behind', not_known: 'not known if current' };
const kindOf = r => (stale(r) ? 'old' : r.published ? 'pub' : 'unp');
const cmp = (a, b) => {
  if (a == null && b == null) return 0;
  if (a == null) return 1;
  if (b == null) return -1;
  return typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), undefined, { numeric: true });
};
const id = r => `${r.crag}/${r.route}`;

export function renderPublished(root, data, opt = {}) {
  const st = { sort: opt.sort || 'published', rev: !!opt.rev, q: opt.q || '', hide: !!opt.hide, sel: opt.sel || null, full: !!opt.full };
  const save = () => opt.onState && opt.onState({ ...st });
  const rows = data.routes;
  const byId = new Map(rows.map(r => [id(r), r]));
  const nPub = rows.filter(r => r.published).length;
  const nOld = rows.filter(stale).length;

  const wrap = h('div', { class: 'pub-wrap' + (st.hide ? ' list-hidden' : '') });
  const mapEl = h('div', { class: 'pub-map' });
  const cardBox = h('div', { class: 'pub-card', hidden: true });
  const fullBox = h('div', { class: 'pub-full', hidden: true });
  const listBody = h('div', { class: 'pub-rows' });
  const countLine = h('span', { class: 'pub-count' });
  const hideBtn = h('button', { class: 'btn small pub-hide', type: 'button', onclick: () => toggleList() });
  const sortSel = h('select', { class: 'inp', 'aria-label': 'Sort the list', onchange: e => { st.sort = e.target.value; drawList(); save(); } },
    Object.entries(SORTS).map(([k, s]) => h('option', { value: k, selected: k === st.sort }, s.label)));
  const revBtn = h('button', { class: 'btn small', type: 'button', title: 'Reverse the order', onclick: () => { st.rev = !st.rev; drawList(); save(); } });
  const filter = h('input', { class: 'inp', type: 'search', placeholder: 'Filter by name, crag or grade', value: st.q,
    oninput: e => { st.q = e.target.value; drawList(); save(); } });

  const legend = h('div', { class: 'pub-legend' },
    h('span', { class: 'lg' }, h('i', { class: 'dot pub' }), `Published, current · ${nPub - nOld}`),
    h('span', { class: 'lg', title: 'What it was built on changed after publishing, its draft moved, or it was published before this check existed' },
      h('i', { class: 'dot old' }), `Published, out of date or not known · ${nOld}`),
    h('span', { class: 'lg' }, h('i', { class: 'dot unp' }), `Not published yet · ${rows.length - nPub}`),
    h('span', { class: 'lg muted' }, `${data.counts.with_position} of ${rows.length} have a crag position from the roster`));

  const head = h('div', { class: 'pub-head' },
    h('div', {}, h('div', { class: 'eyebrow' }, 'Published routes'), h('h1', {}, opt.place || data.research_id)),
    legend, h('span', { class: 'spacer' }), (opt.links || []).map(l => h('a', { class: 'btn small', href: l.href }, l.text)), hideBtn);

  const similar = (data.similar_crags || []).length ? h('div', { class: 'pub-note' },
    'Crag folders with near identical names, shown as they are: ',
    data.similar_crags.map((p, i) => [i ? ', ' : '', h('span', { class: 'mono' }, p[0]), ' and ', h('span', { class: 'mono' }, p[1])])) : null;

  // pictures whose printed credit does not name the page's site: listed for a person to look at
  const credits = (data.credit_checks || []).length ? h('details', { class: 'pub-note' },
    h('summary', {}, `${data.credit_checks.length} picture${data.credit_checks.length === 1 ? '' : 's'} to look at: the credit printed on it does not name the page’s site. The recorded rights are unchanged.`),
    h('ul', {}, data.credit_checks.map(c => h('li', {}, h('span', { class: 'mono' }, `${c.crag}/${c.route}`), ` · from ${c.site || 'a site not recorded'} · printed: “${c.printed}”`)))) : null;

  const list = h('aside', { class: 'pub-list' },
    h('div', { class: 'pub-tools' }, filter, h('div', { class: 'row' }, h('span', { class: 'muted' }, 'Sort'), sortSel, revBtn, h('span', { class: 'spacer' }), countLine)),
    similar, credits, listBody);
  const mapPane = h('section', { class: 'pub-mappane' }, mapEl, cardBox);
  wrap.append(head, mapPane, list, fullBox);
  clear(root).append(wrap);

  // -- map: one marker per crag position, split by state; the roster's point, never a guess --
  const map = makeMap(mapEl, { center: opt.center, zoom: 13 });
  const markers = new Map();
  if (map) {
    map.zoomControl.setPosition('bottomleft');
    const groups = new Map();
    for (const r of rows) if (r.position) {
      const k = `${r.position.lat},${r.position.lon}`;
      if (!groups.has(k)) groups.set(k, { pos: r.position, rows: [] });
      groups.get(k).rows.push(r);
    }
    const pts = [];
    for (const [k, g] of groups) {
      const o = g.rows.filter(stale).length, p = g.rows.filter(r => r.published).length - o, u = g.rows.length - p - o;
      const html = `<div class="pm-mk">${p ? `<span class="pm-p">${p}</span>` : ''}${o ? `<span class="pm-o">${o}</span>` : ''}${u ? `<span class="pm-u">${u}</span>` : ''}</div>`;
      const w = (p ? 26 : 0) + (o ? 26 : 0) + (u ? 26 : 0);
      const m = window.L.marker([g.pos.lat, g.pos.lon], {
        icon: window.L.divIcon({ className: 'pm-icon', html, iconSize: [w, 26], iconAnchor: [w / 2, 13] }),
        title: `${g.pos.roster_name || g.rows[0].crag_name || g.rows[0].crag}: ${p} published and current, ${o} out of date or not known, ${u} not yet`, riseOnHover: true,
      }).addTo(map);
      m.bindPopup(() => popup(g), { maxWidth: 320, minWidth: 240 });
      markers.set(k, m);
      g.rows.forEach(r => { r._mk = k; });
      pts.push([g.pos.lat, g.pos.lon]);
    }
    if (pts.length) map.fitBounds(pts, { padding: [60, 60], maxZoom: 15 });
  }

  function popup(g) {
    const sorted = [...g.rows].sort((a, b) => (a.published ? 0 : 1) - (b.published ? 0 : 1) || cmp(a.name, b.name));
    return h('div', { class: 'pm-pop' },
      h('div', { class: 'pm-pop-h' }, g.pos.roster_name || g.rows[0].crag_name, h('span', { class: 'muted' }, ' · crag position from the roster')),
      h('ul', {}, sorted.map(r => h('li', {}, h('button', { type: 'button', class: 'pm-pop-r ' + kindOf(r), onclick: () => pick(r) },
        h('i', { class: 'dot ' + kindOf(r) }), r.name || r.route,
        h('span', { class: 'muted' }, r.published ? ` v${r.published.version}${stale(r) ? ` · ${STATE_WORDS[r.currency?.state] || STATE_WORDS.not_known}` : ''}` : ' not published'))))));
  }

  // -- list --------------------------------------------------------------------------------
  function drawList() {
    const q = st.q.trim().toLowerCase();
    const key = SORTS[st.sort].key;
    const shown = rows.filter(r => !q || [r.name, r.crag_name, r.crag, r.route, r.grade].some(x => (x || '').toLowerCase().includes(q)))
      .sort((a, b) => (st.rev ? -1 : 1) * cmp(key(a), key(b)) || cmp((a.name || '').toLowerCase(), (b.name || '').toLowerCase()));
    revBtn.textContent = st.rev ? 'Reversed' : 'Reverse';
    countLine.textContent = `${shown.length} of ${rows.length}`;
    clear(listBody).append(shown.length ? shown.map(row) : h('div', { class: 'empty' }, 'No route matches the filter.'));
    markSel();
  }

  function row(r) {
    const len = r.length_m != null ? `${r.length_approximate ? 'about ' : ''}${r.length_m} m` : null;
    const why = stale(r) ? (r.currency?.changes || []).join(' ') || 'Published before this check existed.' : '';
    return h('button', { type: 'button', class: 'pr ' + kindOf(r), dataset: { id: id(r) }, onclick: () => pick(r),
      title: r.published ? 'Open its multi-pitch.com style card' : 'Not published yet: opens its review' },
      h('div', { class: 'pr-top' }, h('b', {}, r.name || r.route),
        h('span', { class: 'pr-state', title: why }, r.published ? `published v${r.published.version}${stale(r) ? ` · ${STATE_WORDS[r.currency?.state] || STATE_WORDS.not_known}` : ''}` : 'not published')),
      h('div', { class: 'pr-sub' }, r.crag_name && r.crag_name !== r.crag ? [r.crag_name, ' '] : null, h('span', { class: 'mono muted' }, r.crag)),
      h('div', { class: 'pr-meta' },
        r.grade ? h('span', {}, r.grade, r.grade_system ? h('span', { class: 'muted' }, ` ${r.grade_system}`) : h('span', { class: 'muted' }, ' system not stated'))
          : r.published ? h('span', { class: 'muted' }, 'grade not stated') : null,
        len ? h('span', {}, len) : null,
        r.project ? h('span', { class: 'chip warn' }, 'project') : null,
        r.flags.map(f => h('span', { class: 'chip' + (f === 'possible duplicate' ? ' warn' : ''), title: f === 'possible duplicate' ? `Same crag and name as ${(r.possible_duplicate_of || []).join(', ')}` : '' }, f))));
  }

  function markSel() {
    listBody.querySelectorAll('.pr.on').forEach(e => e.classList.remove('on'));
    if (!st.sel) return;
    const el = listBody.querySelector(`.pr[data-id="${CSS.escape(st.sel)}"]`);
    if (el) { el.classList.add('on'); el.scrollIntoView({ block: 'nearest' }); }
    for (const [k, m] of markers) m.getElement()?.classList.toggle('pm-hot', byId.get(st.sel)?._mk === k);
  }

  // -- card and full page --------------------------------------------------------------------
  function pick(r) {
    if (!r.published) { opt.onReview && opt.onReview(r); return; }
    st.sel = id(r); st.full = false;
    showCard(r); save();
  }

  function showCard(r) {
    map && map.closePopup();
    clear(cardBox).append(
      h('button', { class: 'pub-x', type: 'button', title: 'Close the card', onclick: closeCard }, '×'),
      mpCard(r.climb, { onMore: () => { st.full = true; showFull(r); save(); }, picture: opt.picture }),
      r.flags.length ? h('div', { class: 'pub-flags' }, r.flags.map(f => h('span', { class: 'chip' + (f === 'possible duplicate' ? ' warn' : '') }, f)),
        r.possible_duplicate_of ? h('span', { class: 'muted' }, ` same crag and name as ${r.possible_duplicate_of.join(', ')}`) : null) : null);
    cardBox.hidden = false;
    if (map && r.position) map.panTo([r.position.lat, r.position.lon]);
    markSel();
  }
  function closeCard() { cardBox.hidden = true; st.sel = null; st.full = false; markSel(); save(); }

  function showFull(r) {
    clear(fullBox).append(
      h('div', { class: 'pub-full-bar' }, h('span', { class: 'eyebrow' }, 'multi-pitch.com style page'),
        h('span', { class: 'muted' }, ' · the curated record as published, with links hidden'), h('span', { class: 'spacer' }),
        h('button', { class: 'btn small', type: 'button', onclick: closeFull }, 'Back to the map')),
      mpPage(r.climb, { onClose: closeFull, picture: opt.picture, miniMap }));
    fullBox.hidden = false;
    fullBox.scrollTop = 0;
  }
  function closeFull() { fullBox.hidden = true; st.full = false; save(); }

  function miniMap(el, pos) {
    const m = makeMap(el, { center: [pos.lat, pos.lon], zoom: 14 });
    if (!m) return;
    m.dragging.disable(); m.scrollWheelZoom.disable(); m.doubleClickZoom.disable();
    window.L.marker([pos.lat, pos.lon], { icon: window.L.divIcon({ className: 'pm-icon', html: '<div class="pm-mk"><span class="pm-p">&#9679;</span></div>', iconSize: [26, 26], iconAnchor: [13, 13] }), title: 'Crag position from the roster' }).addTo(m);
  }

  function toggleList(force) {
    st.hide = force ?? !st.hide;
    wrap.classList.toggle('list-hidden', st.hide);
    hideBtn.textContent = st.hide ? 'Show the list' : 'Hide the list';
    if (map) setTimeout(() => map.invalidateSize(), 60);
    save();
  }

  toggleList(st.hide);
  drawList();
  if (st.sel && byId.get(st.sel)?.published) {
    const r = byId.get(st.sel);
    showCard(r);
    if (st.full) showFull(r);
  }
  return {
    keys: [['l', 'hide or show the list', () => toggleList()],
      ['Escape', 'close', () => { if (!fullBox.hidden) closeFull(); else if (!cardBox.hidden) closeCard(); }],
      ['/', 'filter', () => filter.focus()]],
    pick: r => pick(typeof r === 'string' ? byId.get(r) : r),
    state: st,
  };
}

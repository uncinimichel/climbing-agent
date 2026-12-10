// Route search: for each route, the pages found under all its names, each with the verdict
// of the small model and what returned it. Read only: pages judged about the route are
// already leads of the research; pages that only mention it are shown here and go no further.
import { call } from '../api.js';
import { h, clear, chip, ext, short, toast, confirmDlg } from '../dom.js';
import { rail, setKeys, setQuery, href } from '../app.js';

const LABEL = { route: 'about the route', mentions: 'only mentions it', unclear: 'unclear', other: 'not about it' };
const SORTS = [['crag', 'by crag'], ['fewest', 'fewest sites first'], ['most', 'most sites first']];
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const money = n => '$' + Number(n || 0).toFixed(2);

export async function render(ctx) {
  const { rid, main, query } = ctx;
  main.className = 'l-wide';
  const center = h('section', { class: 'pane center' }), side = h('aside', { class: 'pane side' });
  main.append(rail(null), center, side);
  let doc = await call('routesearch.list', { research_id: rid });
  const first = doc.routes.find(r => r.searched);
  let sel = query.route || (first ? first.route : null), show = 'route';
  let sort = SORTS.some(([k]) => k === query.sort) ? query.sort : 'crag';
  let running = false, token = 0;

  // a search that stopped at the index (no credit, no key) is kept, but only Google ran
  const googleOnly = r => r.searched && (r.notes || []).some(n => /index queries not run/i.test(n));
  const sitesOf = r => (r.searched ? r.sites : -1);

  // routes in the order they are shown
  function ordered() {
    const rs = doc.routes.map((r, i) => ({ r, i }));
    if (sort === 'crag') {
      const crags = [...new Set(doc.routes.map(r => r.crag))].sort((a, b) => a.localeCompare(b));
      return crags.flatMap(c => rs.filter(x => x.r.crag === c).map(x => x.r));
    }
    const dir = sort === 'fewest' ? 1 : -1;
    // routes not searched yet go last in both orders
    return rs.sort((a, b) => (a.r.searched !== b.r.searched ? (a.r.searched ? -1 : 1) : (sitesOf(a.r) - sitesOf(b.r)) * dir || a.i - b.i)).map(x => x.r);
  }

  async function reload() {
    doc = await call('routesearch.list', { research_id: rid });
    drawCenter(); drawSide();
  }

  // routesearch.plan, then the person sees the numbers and the limits before anything is spent
  async function searchRoutes(routeIds, what) {
    if (running) return;
    let pl;
    try { pl = await call('routesearch.plan', { research_id: rid, ...(routeIds ? { route_ids: routeIds } : {}) }); } catch (e) { toast(e.message, true); return; }
    if (!pl.to_search) { toast(routeIds ? 'This route is already searched in full.' : 'Every route is already searched.'); return; }
    const per = { g: pl.google_queries / pl.to_search, i: pl.index_cost_first_pass / pl.to_search, hi: pl.index_cost_if_every_route_needs_more_rounds / pl.to_search };
    const maxRoutes = h('input', { class: 'inp', type: 'number', min: 1, step: 1, value: String(Math.min(5, pl.to_search)), style: { width: '70px' }, 'aria-label': 'Most routes to search' });
    const maxCost = h('input', { class: 'inp', type: 'number', min: 0, step: 0.1, value: '0.5', style: { width: '70px' }, 'aria-label': 'Most to spend on the index, in dollars' });
    const est = h('div', { class: 'src-est' });
    const upd = () => {
      const n = Math.min(Math.max(1, parseInt(maxRoutes.value, 10) || 1), pl.to_search);
      clear(est).append(`This run searches up to ${plural(n, 'route')}: about ${Math.round(per.g * n)} Google queries and ${money(per.i * n)} on the index (up to ${money(per.hi * n)} if the first pass finds many sites and more rounds run). It stops before it passes the spending limit.`);
    };
    maxRoutes.addEventListener('input', upd); maxCost.addEventListener('input', upd); upd();
    const ok = await confirmDlg(what,
      h('div', { class: 'src-plan' },
        h('p', {}, `${plural(pl.to_search, 'route')} to search of ${pl.routes}${pl.already_searched ? `; ${pl.already_searched} already searched` : ''}.`),
        h('p', {}, `${plural(pl.google_queries, 'Google query')} in all (${pl.google_service ? 'through ' + pl.google_service : 'no Google service has a key, so these will not run'}); index cost ${money(pl.index_cost_first_pass)} for the first pass.`),
        h('div', { class: 'src-limits' },
          h('label', { class: 'field' }, 'Most routes in this run', maxRoutes),
          h('label', { class: 'field' }, 'Most to spend on the index ($)', maxCost)),
        est, pl.index_ready === false ? h('p', { class: 'note' }, 'The index cannot run now (no key, or its daily limit is reached): only the Google queries will run, and these routes are searched on the index later.') : null,
        h('p', { class: 'muted' }, pl.note || '')),
      'Search', { ready: () => parseInt(maxRoutes.value, 10) >= 1 && parseFloat(maxCost.value) >= 0 });
    if (!ok) return;
    running = true; drawCenter(); drawSide();
    try {
      const r = await call('routesearch.run', { research_id: rid, ...(routeIds ? { route_ids: routeIds } : {}),
        max_routes: Math.max(1, parseInt(maxRoutes.value, 10) || 1), max_cost: Math.max(0, parseFloat(maxCost.value) || 0), more: 'auto' });
      toast(`Searched ${plural(r.searched.length, 'route')}, spent ${money(r.cost)}${r.left ? `; ${r.left} left` : ''}.`);
      if (r.stopped) toast('Stopped: ' + r.stopped, true);
      for (const f of r.failed || []) toast(`Could not search ${f.route}: ${f.error}`, true);
      if (r.waiting_for_the_index) toast(`${plural(r.waiting_for_the_index, 'route')} left as they are: only the index is missing and it cannot run now.`);
      for (const s of r.searched) for (const n of s.notes || []) toast(n, true);
    } catch (e) { toast(e.message, true); }
    running = false;
    try { await reload(); } catch (e) { toast(e.message, true); drawCenter(); drawSide(); }
  }

  const pick = (id, push = false) => { sel = id; setQuery({ route: sel }, { push }); drawCenter(); drawSide(); };

  function drawCenter() {
    const top = center.scrollTop;
    clear(center);
    const searched = doc.routes.filter(r => r.searched);
    const none = searched.filter(r => r.sites === 0);
    const left = doc.routes.length - doc.searched;
    const sortBtn = ([k, l]) => h('button', { class: 'fbtn', 'aria-pressed': String(sort === k), onclick: () => { sort = k; setQuery({ sort: k === 'crag' ? null : k }, { push: true }); drawCenter(); } }, l);
    center.append(h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Capture · route search'),
      h('h1', {}, `${doc.searched} of ${doc.routes.length} routes searched`),
      h('div', { class: 'muted', style: { fontSize: '13px' } },
        `Each route is searched under every name it goes by. Spent on the index so far: ${money(doc.cost)}. Google service: ${doc.google_service || 'none has a key'}.`),
      none.length ? h('div', { class: 'src-none' }, h('b', {}, `${plural(none.length, 'route')} with no page of their own`), `: ${none.filter(r => (r.listed_on || []).length).length} of them are listed on a page of the place (now a lead); the others may need another name. `,
        none.map((r, i) => [i ? ' · ' : '', h('a', { href: '#', class: 'src-link', onclick: e => { e.preventDefault(); pick(r.route); } }, r.name)])) : null,
      h('div', { class: 'hdr-actions' },
        h('button', { class: 'btn small', disabled: running || !left || null, onclick: () => searchRoutes(null, 'Search the routes not yet searched') },
          running ? 'Searching…' : 'Search the routes not yet searched' + (left ? ` (${left})` : '')),
        running ? h('span', { class: 'muted' }, 'This can take a few minutes.') : null)),
    h('div', { class: 'filters' }, h('span', { class: 'muted' }, 'Sort'), SORTS.map(sortBtn)));

    const line = r => h('div', { class: 'lead' + (r.route === sel ? ' on' : ''), dataset: { route: r.route }, onclick: () => pick(r.route) },
      h('span', { class: 'tick ' + (r.searched && !googleOnly(r) ? 'c' : r.searched ? 'p' : '') }),
      h('div', { style: { minWidth: 0 } }, h('div', { class: 'nm' }, r.name),
        h('div', { class: 'dm' }, (sort === 'crag' ? '' : r.crag + ' · ') + (r.other_names.length ? 'also: ' + r.other_names.join(', ') : 'no other names'))),
      h('div', { class: 'chips' }, r.searched
        ? [googleOnly(r) ? chip('searched on Google only', 'ask_first') : null,
          r.sites === 0 && (r.listed_on || []).length ? chip(`listed on ${plural(r.listed_on.length, 'page')}`, 'allowed') : null,
          chip(plural(r.sites, 'site'), r.sites === 0 ? 'blocked' : ''), chip(plural(r.counts.route, 'page')), chip(money(r.cost))]
        : chip('not searched')));

    if (sort === 'crag') {
      const rs = ordered();
      for (const c of [...new Set(rs.map(r => r.crag))]) {
        const inC = rs.filter(r => r.crag === c);
        center.append(h('div', { class: 'lead-group' },
          h('div', { class: 'lg-h' }, h('h2', {}, c), h('span', { class: 'c' }, `${inC.filter(r => r.searched).length} of ${inC.length} searched`)), inC.map(line)));
      }
    } else center.append(h('div', { class: 'lead-group' }, ordered().map(line)));
    if (!doc.routes.length) center.append(h('div', { class: 'empty' }, h('b', {}, 'No routes to search.'), 'The route list has no route marked for a search. Pick routes on the route list screen first.'));
    center.scrollTop = top;
    center.querySelector('.lead.on')?.scrollIntoView({ block: 'nearest' });
  }

  async function drawSide() {
    const my = ++token;
    clear(side);
    const r = doc.routes.find(x => x.route === sel);
    if (!r) { side.append(h('div', { class: 'empty' }, h('b', {}, 'No route selected.'), 'Pick a route on the left.')); return; }
    const head = h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, r.crag),
      h('h2', { style: { textTransform: 'none', letterSpacing: 0, fontSize: '19px' } }, r.name),
      r.other_names.length ? h('div', { class: 'muted', style: { fontSize: '12.5px' } }, 'Other names: ' + r.other_names.join(' · ')) : null);
    const act = (label, extra) => h('button', { class: 'btn small', disabled: running || null, onclick: () => searchRoutes([r.route], label) }, running ? 'Searching…' : label);
    if (!r.searched) {
      side.append(head, h('div', { class: 'pane-b' }, h('p', { class: 'note' }, 'This route has not been searched yet.'), act('Search this route')));
      return;
    }
    let d;
    try { d = await call('routesearch.get', { research_id: rid, route_id: sel }); } catch (e) { if (my === token) side.append(head, h('div', { class: 'empty' }, h('b', {}, 'Could not load the pages.'), e.message)); return; }
    if (my !== token) return;
    const partial = googleOnly(r) || d.complete === false;
    const fb = v => h('button', { class: 'fbtn', 'aria-pressed': String(show === v), onclick: () => { show = v; drawSide(); } }, `${LABEL[v]} ${d.counts[v] || 0}`);
    const ps = d.pages.filter(p => p.verdict === show);
    const bySite = new Map();
    for (const p of ps) { const k = p.site || '(no site)'; if (!bySite.has(k)) bySite.set(k, []); bySite.get(k).push(p); }
    const sites = [...bySite.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
    side.append(
      h('div', { class: 'pane-h' }, ...head.childNodes,
        h('div', { class: 'muted', style: { fontSize: '12.5px' } }, 'Searched as: ' + (d.names_searched || []).join(' · ')),
        (() => { const lo = (doc.routes.find(x => x.route === sel) || {}).listed_on || []; return lo.length ? h('div', { class: 'note' }, h('b', {}, 'No page of its own. '), 'It is listed on: ', lo.map((x, i) => [i ? ' · ' : '', ext(x.url, short(x.title || x.site, 60))]), '. These pages are leads of the place.') : null; })(),
        partial ? h('p', { class: 'note src-partial' }, h('b', {}, 'Searched on Google only. '), 'The index could not be queried, so this route is not searched in full. Searching again runs the index queries.') : null,
        (d.notes || []).map(n => h('p', { class: 'note' }, n)),
        h('div', { class: 'hdr-actions' }, partial ? act('Search again') : h('span', { class: 'muted' }, 'Searched in full.'), h('a', { class: 'src-link', href: href(rid, 'leads') + '?route=' + encodeURIComponent(sel) }, 'See the leads of this route'))),
      h('div', { class: 'filters' }, ['route', 'mentions', 'unclear', 'other'].map(fb)),
      h('div', { class: 'pane-b' },
        show === 'mentions' ? h('p', { class: 'note' }, 'These pages are about the peak or other routes. They are kept here and are not leads: nothing is extracted from them for this route.') : null,
        !ps.length ? h('p', { class: 'muted' }, `No page is ${LABEL[show]}.`) : null,
        sites.map(([site, pages]) => h('div', { class: 'src-site' },
          h('div', { class: 'src-site-h' }, h('b', {}, site), h('span', { class: 'c' }, plural(pages.length, 'page'))),
          h('ul', { class: 'n-ev' }, pages.map(p => h('li', {}, ext(p.url, short(p.title || p.url, 90)), ' ',
            p.permission && p.permission !== 'allowed' ? chip(p.permission, p.permission) : null,
            [...new Map((p.found_by || []).map(v => [v.index, v])).values()].map(v => h('span', { class: 'chip src-by', title: (p.found_by || []).filter(x => x.index === v.index).map(x => x.query).join('\n') }, v.index)),
            p.snippet ? h('div', { class: 'muted' }, short(p.snippet, 170)) : null)))))));
  }

  drawCenter(); drawSide();
  const move = d => {
    const rs = ordered(); if (!rs.length) return;
    const i = rs.findIndex(r => r.route === sel);
    pick(rs[Math.max(0, Math.min(rs.length - 1, i + d))].route);
  };
  setKeys([[['j', 'k'], 'route', e => move(e.key === 'j' ? 1 : -1)]]);
}

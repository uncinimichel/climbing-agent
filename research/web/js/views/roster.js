// Roster and capture: crags and routes on the map and in a list, the search flag and the
// hand ticks; the budget plan is shown before anything runs, then the queue status.
import { call } from '../api.js';
import { h, clear, chip, toast, confirmDlg, ago, fmtVal, browserChip, ext, short, disclosure } from '../dom.js';
import { state, rail, setKeys, refresh } from '../app.js';
import { makeMap, cragIcon } from '../map.js';
import { startStage, startButton, backendCosts } from '../runs.js';
import { go, href } from '../app.js';

export async function render({ rid, main, query }) {
  const part = ['capture', 'extract'].includes(query?.stage) ? query.stage : 'roster';
  let [roster, plan, cstat] = await Promise.all([
    call('roster.get', { research_id: rid }).then(r => r.roster).catch(() => null),
    call('capture.plan', { research_id: rid }),
    call('capture.status', { research_id: rid }),
  ]);
  main.className = 'l-wide';
  // crags the last build left out for lying beyond the radius; nothing is shown if this cannot be read
  let outside = null;
  try { outside = await call('roster.outside', { research_id: rid }); } catch { outside = null; }
  const center = h('section', { class: 'pane center' });
  const side = h('aside', { class: 'pane side' });
  main.append(rail('search_budget'), center, side);
  let selCrag = null, map = null;
  const markers = {};
  const onlyFilter = { v: false };

  function drawCenter() {
    clear(center);
    if (!roster) {
      center.append(h('div', { class: 'empty' }, h('b', {}, 'No roster yet.'), 'The roster is built from the climbing databases over the brief’s box. ',
        h('div', { style: { marginTop: '10px' } }, startButton(rid, 'roster.build', 'Build the roster…', () => go(href(rid, 'roster'))))));
      return;
    }
    const routes = roster.crags.flatMap(c => c.routes);
    // kinds and forms the databases state; listing only, it never changes what is searched
    const codes = [...new Set(routes.flatMap(r => [...(r.kinds || []), ...(r.forms || [])]))].sort();
    const hasKind = (r, k) => k === '' ? true : k === '-' ? !(r.kinds || []).length : [...(r.kinds || []), ...(r.forms || [])].includes(k);
    const mapEl = h('div', { class: 'lmap', style: { height: '300px' } });
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, `Roster · ${roster.lineage?.run || ''}`),
        h('h1', {}, `${roster.crags.length} crags, ${routes.length} routes`),
        h('div', { class: 'row muted', style: { fontSize: '13px' } },
          `${routes.filter(r => r.search).length} routes pass the search filter (${state.brief?.route_filter?.min_pitches ?? 2}+ pitches) · ${routes.filter(r => r.ticked).length} ticked by hand`,
          h('span', { class: 'spacer' }),
          h('label', { class: 'row' }, 'Show ', h('select', { class: 'inp', 'aria-label': 'kind of climbing', onchange: e => { onlyFilter.kind = e.target.value; drawCenter(); } },
            [['', 'any kind'], ...codes.map(k => [k, k]), ['-', 'kind not stated']].map(([v, t]) => h('option', { value: v, selected: (onlyFilter.kind || '') === v }, `${t} (${routes.filter(r => hasKind(r, v)).length})`)))),
          h('label', { class: 'row' }, h('input', { type: 'checkbox', class: 'cb', checked: onlyFilter.v, onchange: e => { onlyFilter.v = e.target.checked; drawCenter(); } }), 'only routes that will be searched')),
        h('div', { class: 'hdr-actions' }, startButton(rid, 'roster.build', 'Rebuild the roster…', () => go(href(rid, 'roster'))), startButton(rid, 'extract.run', 'Extract captured pages…', () => go(href(rid, 'roster'))),
          h('a', { class: 'btn-s', href: href(rid, 'names'), style: { textDecoration: 'none' } }, 'Other names and missing routes'),
          h('a', { class: 'btn-s', href: href(rid, 'sources'), style: { textDecoration: 'none' } }, 'Route search results'))),
      radiusNotice(),
      h('div', { style: { padding: '12px 22px 6px' } }, mapEl),
    );
    for (const c of roster.crags) {
      const rs = c.routes.filter(r => (!onlyFilter.v || r.search || r.ticked) && hasKind(r, onlyFilter.kind || ''));
      if ((onlyFilter.v || onlyFilter.kind) && !rs.length) continue;
      center.append(h('div', { class: 'crag', dataset: { id: c.id } },
        h('div', { class: 'crag-h', onclick: () => focusCrag(c.id) },
          h('h3', {}, c.name), h('span', { class: 'd' }, `${c.routes.length} routes`),
          c.distance_km != null ? h('span', { class: 'd' }, `${c.distance_km} km from the point`) : h('span', { class: 'd' }, 'no position'),
          h('span', { class: 'spacer' }), ...c.sources.map(s => chip(s.source))),
        rs.length ? h('table', { class: 'tbl route-tbl' },
          h('thead', {}, h('tr', {}, h('th', { title: 'tick by hand for a per-route search' }, 'Tick'), h('th', {}, 'Route'), h('th', { title: 'as the databases state it; a route with none is not "not trad", its kind is not stated' }, 'Kind'), h('th', {}, 'Grade'),
            h('th', { class: 'num' }, 'Length'), h('th', { class: 'num' }, 'Pitches'), h('th', {}, 'Sources'), h('th', {}, 'Searched by name'))),
          h('tbody', {}, rs.map(r => h('tr', {},
            h('td', {}, h('input', { type: 'checkbox', class: 'cb', checked: r.ticked, 'aria-label': `tick ${r.name}`, onchange: e => tick(r, e.target.checked) })),
            h('td', {}, r.name, r.other_names?.length ? h('div', { class: 'muted', style: { fontSize: '11.5px' } }, r.other_names.join(' · ')) : null),
            h('td', {}, [...(r.kinds || []), ...(r.forms || [])].join(', ') || h('span', { class: 'muted' }, 'not stated')),
            h('td', {}, fmtVal(r.grade)), h('td', { class: 'num' }, r.length_m != null ? `${r.length_m} m` : '—'),
            h('td', { class: 'num' }, r.pitches ?? '—'), h('td', {}, r.sources.map(s => s.source).join(', ')),
            h('td', {}, r.search ? chip('filter', 's-approved') : r.ticked ? chip('ticked', 's-approved') : h('span', { class: 'muted' }, 'crag search only'))))))
          : null));
    }
    drawMap(mapEl);
  }

  function radiusNotice() {
    try {
      const rows = outside?.outside || [];
      if (!rows.length) return null;
      const km = outside.radius_km ?? state.brief?.radius_km;
      const nr = outside.routes_outside ?? rows.reduce((a, c) => a + c.routes, 0);
      const nc = outside.crags_outside ?? rows.length;
      const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
      const near = rows[0], sg = outside.suggestion;
      const text = `${plural(nc, 'crag')} with ${plural(nr, 'route')} that the sources returned lie outside the ${km} km circle. The nearest is ${near.name} at ${near.distance_km} km.`
        + (sg ? ` Widening to ${sg.radius_km} km would include ${plural(sg.crags, 'crag')} and ${plural(sg.routes, 'route')}.` : ' None of them lists any routes.');
      return h('div', { class: 'radius-notice' },
        h('p', { class: 'note' }, text),
        sg ? h('div', { class: 'row' }, h('button', { class: 'btn-s', onclick: () => widen(sg.radius_km) }, `Widen to ${sg.radius_km} km and rebuild`)) : null,
        h('details', { class: 'box' }, h('summary', {}, nc > rows.length ? `Crags outside the circle (the nearest ${rows.length} of ${nc})` : `Crags outside the circle (${nc})`),
          h('table', { class: 'tbl' }, h('thead', {}, h('tr', {}, h('th', {}, 'Crag'), h('th', {}, 'Source'), h('th', { class: 'num' }, 'Distance'), h('th', { class: 'num' }, 'Routes'))),
            h('tbody', {}, rows.map(c => h('tr', {}, h('td', {}, c.name), h('td', { class: 'muted' }, c.source),
              h('td', { class: 'num' }, `${c.distance_km} km`), h('td', { class: 'num' }, String(c.routes))))))));
    } catch { return null; }
  }

  async function widen(radius) {
    const ok = await confirmDlg(`Widen the radius to ${radius} km?`,
      h('p', {}, `The radius changes from ${state.brief?.radius_km} km to ${radius} km and the box is recomputed. Then the roster build starts; you see its plan before it runs.`),
      `Widen to ${radius} km`);
    if (!ok) return;
    try {
      await call('brief.update', { research_id: rid, radius_km: radius });
      await refresh();
    } catch (e) { toast(e.message, true); return; }
    await startStage(rid, 'roster.build', { onDone: () => go(href(rid, 'roster')) });
  }

  function drawMap(el) {
    map = makeMap(el, { center: [state.brief.place.lat, state.brief.place.lon], zoom: 12 });
    if (!map) return;
    const L = window.L;
    const circle = L.circle([state.brief.place.lat, state.brief.place.lon], { radius: state.brief.radius_km * 1000, color: '#888', weight: 1.2, fillOpacity: 0.03, dashArray: '4 4' }).addTo(map);
    map.fitBounds(circle.getBounds(), { padding: [4, 4] });
    for (const c of roster.crags) {
      if (c.lat == null) continue;
      markers[c.id] = L.marker([c.lat, c.lon], { icon: cragIcon() }).addTo(map)
        .bindTooltip(`${c.name} · ${c.routes.length} routes`, { direction: 'top' })
        .on('click', () => focusCrag(c.id, false));
    }
  }

  function focusCrag(id, pan = true) {
    selCrag = id;
    const c = roster.crags.find(x => x.id === id);
    center.querySelectorAll('.crag').forEach(e => e.classList.toggle('on', e.dataset.id === id));
    const el = center.querySelector(`.crag[data-id="${CSS.escape(id)}"]`);
    if (!pan && el) el.scrollIntoView({ block: 'start', behavior: 'smooth' });
    if (pan && map && c?.lat != null) { map.setView([c.lat, c.lon], 15); markers[id]?.openTooltip(); }
  }

  async function tick(r, ticked) {
    try {
      await call('roster.tick', { research_id: rid, route_ids: [r.id], ticked });
      toast(`${ticked ? 'Ticked' : 'Unticked'}: ${r.name}`);
      [roster, plan] = await Promise.all([call('roster.get', { research_id: rid }).then(x => x.roster), call('capture.plan', { research_id: rid })]);
      await refresh();
      drawSide(); showPart();
    } catch (e) { toast(e.message, true); }
  }

  function drawSide() {
    clear(side);
    const q = plan.quota || {};
    const jobs = cstat.jobs || {};
    const kinds = Object.keys(jobs);
    const st = [...new Set(kinds.flatMap(k => Object.keys(jobs[k])))];
    side.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Capture · before anything runs'), h('h2', {}, 'Search budget')),
      h('div', { class: 'pane-b' },
        h('div', { class: 'box' },
          h('div', { style: { fontSize: '15px', fontWeight: 600, marginBottom: '2px' } }, `${plan.searches} name searches waiting`),
          h('div', { class: 'muted', style: { fontSize: '12px', marginBottom: '8px' } }, `${plan.crag_searches} crag, ${plan.route_searches} route. Two ways to run them; you choose when you start.`),
          backendCosts(plan, 'agent'),
          h('div', { class: 'muted', style: { fontSize: '12px', marginBottom: '10px' } }, `Languages: ${(plan.languages || []).join(', ')} · ${plan.fetch_jobs} approved leads to fetch`),
          h('div', { class: 'row' },
            h('button', { class: 'btn primary', onclick: runCapture, disabled: !plan.searches && !plan.fetch_jobs }, 'Start capture…'),
            h('span', { class: 'muted', style: { fontSize: '12px' } }, 'You see the plan and confirm before anything is fetched or searched.'))),
        h('h2', { style: { margin: '18px 0 6px' } }, 'Queue'),
        cstat.stopped ? h('p', { class: 'note' }, `Stopped ${ago(cstat.stopped.at)}: ${cstat.stopped.reason} (${cstat.stopped.run}).`) : h('p', { class: 'note' }, 'The queue has not run yet.'),
        kinds.length ? h('table', { class: 'tbl' }, h('thead', {}, h('tr', {}, h('th', {}, 'Job'), st.map(s => h('th', { class: 'num' }, s)))),
          h('tbody', {}, kinds.map(k => h('tr', {}, h('td', {}, k), st.map(s => h('td', { class: 'num' }, String(jobs[k][s] ?? 0)))))))
          : h('p', { class: 'muted' }, 'No jobs queued.'),
        extractBox(),
        capDisc(h('table', { class: 'tbl' }, h('thead', {}, h('tr', {}, h('th', {}, 'Source'), h('th', { class: 'num' }, 'ok'), h('th', { class: 'num' }, 'failed'))),
          h('tbody', {}, Object.entries(cstat.captures || {}).sort((a, b) => (b[1].ok || 0) - (a[1].ok || 0)).map(([s, v]) => h('tr', {},
            h('td', {}, s, v.needs_browser ? [' ', browserChip(`${v.needs_browser} of ${v.ok ?? 0} pages from this source`)] : null),
            h('td', { class: 'num' }, String(v.ok ?? 0)), h('td', { class: 'num', style: v.failed ? { color: 'var(--conf)' } : null }, String(v.failed ?? 0))))))),
        (cstat.needs_browser || []).length ? disclosure('roster-needs-browser', [h('span', { class: 'disc-t' }, 'Pages that need a browser'), h('span', { class: 'muted' }, ` · ${cstat.needs_browser.length}`)], [
          h('p', { class: 'note' }, 'Kept, but not extracted: their saved HTML is drawn by script. Nothing else waits on them.'),
          h('ul', { class: 'nb-list' }, cstat.needs_browser.map(b => h('li', {}, browserChip(b.reason), ' ', ext(b.url, short(b.url, 70)),
            h('div', { class: 'muted', style: { fontSize: '12px' } }, b.reason || ''))))], { cls: 'sec-d side-sec' }) : null));
  }

  // Extract has no screen of its own: what it has read, what still waits, and its button
  function extractBox() {
    const ex = state.status?.stages?.extract, waiting = state.inbox?.activity?.pages_waiting_for_extraction?.count || 0;
    return h('div', { class: 'part-extract' },
      h('h2', { style: { margin: '18px 0 6px' } }, 'Extract'),
      h('p', { class: 'note' }, ex?.files ? `${ex.files} files extracted.` : 'Nothing extracted yet.', waiting ? ` ${waiting} captured pages wait.` : ''),
      startButton(rid, 'extract.run', 'Extract captured pages…', () => go(href(rid, 'roster') + '?stage=extract')));
  }

  // the stage clicked in the strip: mark its part of this screen and bring it into view
  function showPart() {
    main.querySelectorAll('.part-on').forEach(e => e.classList.remove('part-on'));
    const el = part === 'roster' ? null : part === 'capture' ? side.querySelector('.pane-b > .box') : side.querySelector('.part-extract');
    if (!el) return;
    el.classList.add('part-on');
    el.scrollIntoView({ block: 'nearest' });
  }

  // the captures of each source: a reference table, folded to one line with its totals
  function capDisc(table) {
    const v = Object.values(cstat.captures || {});
    const failed = v.reduce((a, x) => a + (x.failed || 0), 0);
    return disclosure('roster-captures', [h('span', { class: 'disc-t' }, 'Captures per source'),
      h('span', { class: 'muted' }, ` · ${v.length} source${v.length === 1 ? '' : 's'}, ${v.reduce((a, x) => a + (x.ok || 0), 0)} ok`),
      failed ? h('span', { style: { color: 'var(--conf)' } }, `, ${failed} failed`) : null], table, { cls: 'sec-d side-sec' });
  }

  async function runCapture() {
    await startStage(rid, 'capture.run', { onDone: async () => {
      [plan, cstat] = await Promise.all([call('capture.plan', { research_id: rid }), call('capture.status', { research_id: rid })]);
      await refresh(); drawSide(); showPart();
    } });
  }

  drawCenter(); drawSide(); showPart();
  const ids = () => roster ? roster.crags.map(c => c.id) : [];
  setKeys([
    [['j', 'k'], 'crag', e => { const a = ids(); const i = a.indexOf(selCrag); focusCrag(a[Math.max(0, Math.min(a.length - 1, i + (e.key === 'j' ? 1 : -1)))]); }],
  ]);
}

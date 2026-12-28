// Roster, Capture and Extract: three steps drawn by this one file, each in the shared frame
// (js/shell.js). The address says which: roster (the route list and its hand ticks, the map
// beside it), roster?stage=capture (the search budget and the queue; Start capture opens the
// plan first) and roster?stage=extract (what has been read, what waits, the pages that need a
// browser). Nothing runs from here without its plan dialog being confirmed.
import { call } from '../api.js';
import { h, clear, chip, toast, confirmDlg, ago, fmtVal, browserChip, ext, short, about } from '../dom.js';
import { state, refresh, go, href } from '../app.js';
import { frame, stepLink } from '../shell.js';
import { makeMap, cragIcon } from '../map.js';
import { startStage, backendCosts, routeSearchNote } from '../runs.js';

const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const STEP = { roster: 'route_list', capture: 'search_budget', extract: 'needs_browser' };
const NAME = { roster: ['Roster', 'Route list'], capture: ['Capture', 'Search budget'], extract: ['Extract', 'Extract'] };

export async function render({ rid, main, query }) {
  const part = ['capture', 'extract'].includes(query?.stage) ? query.stage : 'roster';
  // the route list is a wide table: it takes more of the width than the map beside it
  const f = frame(main, { kind: STEP[part], eyebrow: NAME[part][0], title: NAME[part][1], wide: part === 'roster' });
  const before = stepLink(rid, STEP[part], -1), after = stepLink(rid, STEP[part], 1);
  const steps = { prevStep: before && { name: before.name, go: () => go(before.hash) }, nextStep: after && { name: after.name, go: () => go(after.hash) } };
  // Continue only changes the address: it never saves and never starts a run
  const cont = main => (after ? { label: `Continue: ${after.name}`, ...(main ? { key: 'a', hint: 'continue', tone: 'primary' } : {}), fn: () => go(after.hash) } : null);
  const here = suffix => href(rid, 'roster') + (suffix || '');
  if (part === 'capture') return capture();
  if (part === 'extract') return extract();
  return roster();

  // the captures of each source: a table to look at
  function captures(cstat) {
    const rows = Object.entries(cstat.captures || {}).sort((a, b) => (b[1].ok || 0) - (a[1].ok || 0));
    if (!rows.length) return h('p', { class: 'muted' }, 'Nothing captured yet.');
    return h('table', { class: 'tbl' }, h('thead', {}, h('tr', {}, h('th', {}, 'Source'), h('th', { class: 'num' }, 'ok'), h('th', { class: 'num' }, 'failed'))),
      h('tbody', {}, rows.map(([s, v]) => h('tr', {},
        h('td', {}, s, v.needs_browser ? [' ', browserChip(`${v.needs_browser} of ${v.ok ?? 0} pages from this source`)] : null),
        h('td', { class: 'num' }, String(v.ok ?? 0)), h('td', { class: 'num', style: v.failed ? { color: 'var(--conf)' } : null }, String(v.failed ?? 0))))));
  }

  // -- Roster: the route list, ticked by hand ------------------------------------------------
  async function roster() {
    let same = [];    // old routes that share a name with a listed one: a person says whether they are one
    let notes = [];   // what the list lacks: an approved database not read, no route at all
    let rsNote = null;   // the routes flagged for a route search run from another screen
    let [, doc, outside] = await Promise.all([
      routeSearchNote(rid).then(n => { rsNote = n; }),
      call('roster.get', { research_id: rid }).then(r => { notes = r.notes || []; same = r.same_name || []; return r.roster; }).catch(() => null),
      // crags the last build left out for lying beyond the radius; nothing is shown if this cannot be read
      call('roster.outside', { research_id: rid }).catch(() => null),
    ]);
    const build = () => startStage(rid, 'roster.build', { onDone: () => go(here()) });
    f.setNav({ ...steps });
    if (!doc) {
      f.setAsk('The route list is every crag and route name the climbing databases know inside the circle you set for this place. Code reads them; no model is used. Press Build to see which databases it reads before it starts.');
      f.work.append(h('div', { class: 'empty' }, h('b', {}, 'No roster yet.'), 'Build it to see the crags and routes of this place.'));
      f.setBeside(h('div', { class: 'fr-b' }, h('p', { class: 'muted' }, 'The map appears once the roster is built.')), 'none');
      f.setActions([{ label: 'Build the roster…', key: 'a', hint: 'build the roster', tone: 'primary', fn: build }]);
      return;
    }
    let selCrag = null, map = null, only = null, kind = '';
    const markers = {};
    const routesOf = () => doc.crags.flatMap(c => c.routes);
    const codes = [...new Set(routesOf().flatMap(r => [...(r.kinds || []), ...(r.forms || [])]))].sort();
    // kinds and forms the databases state; listing only, it never changes what is searched
    const hasKind = (r, k) => k === '' ? true : k === '-' ? !(r.kinds || []).length : [...(r.kinds || []), ...(r.forms || [])].includes(k);
    const shownRoutes = c => c.routes.filter(r => (!only || r.search || r.ticked) && hasKind(r, kind));
    const shownCrags = () => doc.crags.filter(c => !(only || kind) || shownRoutes(c).length);

    function head() {
      const routes = routesOf();
      f.setCount({ text: `${plural(doc.crags.length, 'crag')} · ${plural(routes.length, 'route')}` });
      f.setAsk(`${plural(routes.filter(r => r.search).length, 'route')} pass the search filter (${state.brief?.route_filter?.min_pitches ?? 2}+ pitches) and are searched by name. `
        + `${routes.filter(r => r.ticked).length} ticked by hand. Tick a route to search it by name too.`);
      f.setTags([{ id: null, label: 'All routes', n: routes.length }, { id: 'searched', label: 'Will be searched', n: routes.filter(r => r.search || r.ticked).length }],
        only, id => { only = id; drawList(); });
    }

    function drawList() {
      const y = f.work.scrollTop;
      clear(f.work);
      head();
      const routes = routesOf();
      if (notes.length) f.work.append(h('div', { class: 'note warn', dataset: { rosterNotes: String(notes.length) }, style: { margin: '0 0 10px' } },
        notes.map(n => h('p', { style: { margin: '2px 0' } }, n)),
        h('button', { class: 'btn small', onclick: build }, 'Build the route list again…')));
      if (rsNote) f.work.append(rsNote.cloneNode(true));
      if (same.length) f.work.append(sameNames());
      f.work.append(h('div', { class: 'fr-find' }, h('label', { class: 'row' }, 'Kind of climbing ',
        h('select', { class: 'inp', 'aria-label': 'kind of climbing', onchange: e => { kind = e.target.value; drawList(); } },
          [['', 'any kind'], ...codes.map(k => [k, k]), ['-', 'kind not stated']].map(([v, t]) => h('option', { value: v, selected: kind === v }, `${t} (${routes.filter(r => hasKind(r, v)).length})`))))));
      for (const c of shownCrags()) {
        const rs = shownRoutes(c);
        f.work.append(h('div', { class: 'crag' + (c.id === selCrag ? ' on' : ''), dataset: { id: c.id } },
          h('div', { class: 'crag-h', onclick: () => focusCrag(c.id) },
            h('h3', {}, c.name), h('span', { class: 'd' }, `${c.routes.length} routes`),
            c.distance_km != null ? h('span', { class: 'd' }, `${c.distance_km} km from the point`) : h('span', { class: 'd' }, 'no position'),
            h('span', { class: 'spacer' }), h('span', { class: 'row', dataset: { cragSources: c.id }, style: { gap: '4px' } },
              // one chip per source; a source that lists the crag several times is counted, not repeated
              [...new Set(c.sources.map(s => s.source))].map(src => { const n = c.sources.filter(s => s.source === src).length; return chip(n > 1 ? `${src} ×${n}` : src); }))),
          rs.length ? h('table', { class: 'tbl route-tbl' },
            h('thead', {}, h('tr', {}, h('th', { title: 'tick by hand for a per-route search' }, 'Tick'), h('th', {}, 'Route'), h('th', { title: 'as the databases state it; a route with none is not "not trad", its kind is not stated' }, 'Kind'), h('th', {}, 'Grade'),
              h('th', { class: 'num' }, 'Length'), h('th', { class: 'num' }, 'Pitches'), h('th', {}, 'Sources'), h('th', {}, 'Searched by name'))),
            h('tbody', {}, rs.map(r => h('tr', {},
              h('td', {}, h('input', { type: 'checkbox', class: 'cb', checked: r.ticked, 'aria-label': `tick ${r.name}`, onchange: e => tick(r, e.target) })),
              h('td', {}, r.name, r.other_names?.length ? h('div', { class: 'muted', style: { fontSize: '11.5px' } }, r.other_names.join(' · ')) : null),
              h('td', {}, [...(r.kinds || []), ...(r.forms || [])].join(', ') || h('span', { class: 'muted' }, 'not stated')),
              h('td', {}, fmtVal(r.grade)), h('td', { class: 'num' }, r.length_m != null ? `${r.length_m} m` : '—'),
              h('td', { class: 'num' }, r.pitches ?? '—'), h('td', {}, r.sources.map(s => s.source).join(', ')),
              h('td', { class: 'by-name' }, byName(r))))))
            : null));
      }
      if (!shownCrags().length) f.work.append(h('div', { class: 'empty' }, h('b', {}, 'No route matches.'), 'Pick another filter above.'));
      f.work.append(h('div', { class: 'fr-list-foot' }, about('roster', 'The route list comes from the climbing databases. Routes that pass the filter are searched by name at Capture; a tick adds a route to that search by hand. Nothing is searched until you start Capture and confirm its plan.')));
      f.work.scrollTop = y;
      nav();
    }
    // the same name on an old route and a listed one, where the rule could not join them
    function sameNames() {
      const says = r => [fmtVal(r.grade), r.length_m != null ? `${r.length_m} m` : null, r.pitches != null ? plural(r.pitches, 'pitch').replace('pitchs', 'pitches') : null].filter(Boolean).join(' · ');
      const line = (what, r) => h('div', { style: { margin: '2px 0' } }, h('span', { class: 'muted' }, `${what}: `), says(r), h('span', { class: 'muted' }, ` (${r.crag}; ${r.sources.join(', ')})`));
      return h('section', { class: 'note', dataset: { sameNames: String(same.length) }, style: { margin: '0 0 12px' } },
        h('b', {}, `Same name: one route or two? · ${same.length}`),
        h('p', { class: 'muted', style: { margin: '2px 0 6px' } }, 'Joining keeps both records on one route. Neither the grade nor the length agreed closely enough to do it for you.'),
        same.map(x => h('div', { dataset: { old: x.old }, style: { borderTop: '1px solid var(--line)', padding: '8px 0' } }, h('b', {}, x.name),
          line('Old record', x.route), x.same_name.map(r => line('Already listed', r)),
          h('div', { class: 'row', style: { gap: '6px', marginTop: '6px', flexWrap: 'wrap' } },
            x.same_name.map(r => h('button', { class: 'btn small', onclick: e => decideSame(x, 'join', r.id, e.target) }, x.same_name.length > 1 ? `Same route as ${r.name} at ${r.crag}: join` : 'Same route: join')),
            h('button', { class: 'btn small', onclick: e => decideSame(x, 'separate', null, e.target) }, 'Two routes: keep both')))));
    }
    async function decideSame(x, decision, route, btn) {
      btn.disabled = true;
      try {
        await call('roster.join', { research_id: rid, old: x.old, decision, ...(route ? { route } : {}) });
        toast(`${decision === 'join' ? 'Joined' : 'Kept as two routes'}: ${x.name}`);
        const r = await call('roster.get', { research_id: rid });
        doc = r.roster; same = r.same_name || [];
        await refresh();
        drawList();
      } catch (e) { btn.disabled = false; toast(e.message, true); }
    }
    const byName = r => (r.search ? chip('filter', 's-approved') : r.ticked ? chip('ticked', 's-approved') : h('span', { class: 'muted' }, 'crag search only'));

    function nav() {
      const ids = shownCrags().map(c => c.id), i = ids.indexOf(selCrag);
      f.setNav({ ...steps, pos: ids.length ? `${i >= 0 ? i + 1 : '–'} / ${ids.length} crags` : '',
        prev: i > 0 ? () => focusCrag(ids[i - 1]) : null,
        next: ids.length && i < ids.length - 1 ? () => focusCrag(ids[i + 1]) : null });
    }

    function focusCrag(id, pan = true) {
      selCrag = id;
      const c = doc.crags.find(x => x.id === id);
      f.work.querySelectorAll('.crag').forEach(e => e.classList.toggle('on', e.dataset.id === id));
      const el = f.work.querySelector(`.crag[data-id="${CSS.escape(id)}"]`);
      if (el) el.scrollIntoView({ block: pan ? 'nearest' : 'start', behavior: pan ? 'auto' : 'smooth' });
      if (pan && map && c?.lat != null) { map.setView([c.lat, c.lon], 15); markers[id]?.openTooltip(); }
      nav();
    }

    // one tick, one call: the box is off while it is saved and goes back if the save is refused
    async function tick(r, box) {
      const ticked = box.checked;
      box.disabled = true;
      try {
        await call('roster.tick', { research_id: rid, route_ids: [r.id], ticked });
        toast(`${ticked ? 'Ticked' : 'Unticked'}: ${r.name}`);
        doc = await call('roster.get', { research_id: rid }).then(x => x.roster);
        await refresh();
        const now = routesOf().find(x => x.id === r.id);
        const cell = box.closest('tr')?.querySelector('.by-name');
        if (now && cell) { clear(cell); cell.append(byName(now)); }
        head();
      } catch (e) { box.checked = !ticked; toast(e.message, true); }
      box.disabled = false;
    }

    // beside: the map, and the crags the last build left outside the circle
    const sg = outside?.suggestion, rows = outside?.outside || [];
    const mapEl = h('div', { class: 'lmap', style: { height: '46vh', minHeight: '280px' } });
    f.setBeside(h('div', { class: 'fr-b' }, mapEl,
      rows.length ? h('details', { class: 'fr-more' }, h('summary', {}, (outside.crags_outside ?? rows.length) > rows.length ? `Crags outside the circle (the nearest ${rows.length} of ${outside.crags_outside})` : `Crags outside the circle (${outside.crags_outside ?? rows.length})`),
        h('table', { class: 'tbl' }, h('thead', {}, h('tr', {}, h('th', {}, 'Crag'), h('th', {}, 'Source'), h('th', { class: 'num' }, 'Distance'), h('th', { class: 'num' }, 'Routes'))),
          h('tbody', {}, rows.map(c => h('tr', {}, h('td', {}, c.name), h('td', { class: 'muted' }, c.source),
            h('td', { class: 'num' }, `${c.distance_km} km`), h('td', { class: 'num' }, String(c.routes))))))) : null), 'map');
    // the one warning: crags the sources returned that lie outside the circle
    if (rows.length) {
      const km = outside.radius_km ?? state.brief?.radius_km;
      const nr = outside.routes_outside ?? rows.reduce((a, c) => a + c.routes, 0), nc = outside.crags_outside ?? rows.length;
      f.setWarning(`${plural(nc, 'crag')} with ${plural(nr, 'route')} that the sources returned lie outside the ${km} km circle. The nearest is ${rows[0].name} at ${rows[0].distance_km} km.`
        + (sg ? ` Widening to ${sg.radius_km} km would include ${plural(sg.crags, 'crag')} and ${plural(sg.routes, 'route')} (the ⋯ menu).` : ' None of them lists any routes.'));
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
      await build();
    }
    f.setMenu([
      { label: 'Rebuild the roster…', fn: build },
      sg ? { label: `Widen to ${sg.radius_km} km and rebuild…`, fn: () => widen(sg.radius_km) } : null,
      { label: 'Other names and missing routes', fn: () => go(href(rid, 'names')) },
      { label: 'Route search results', fn: () => go(href(rid, 'sources')) },
    ]);
    // a list that lacks something (an approved database not read, no route): building it again comes first
    f.setActions(notes.length ? [{ label: 'Build the route list again…', key: 'a', hint: 'build the route list again', tone: 'primary', fn: build }, cont(false)] : [cont(true)]);
    drawList();

    map = makeMap(mapEl, { center: [state.brief.place.lat, state.brief.place.lon], zoom: 12 });
    if (map) {
      const L = window.L;
      const circle = L.circle([state.brief.place.lat, state.brief.place.lon], { radius: state.brief.radius_km * 1000, color: '#888', weight: 1.2, fillOpacity: 0.03, dashArray: '4 4' }).addTo(map);
      map.fitBounds(circle.getBounds(), { padding: [4, 4] });
      for (const c of doc.crags) {
        if (c.lat == null) continue;
        markers[c.id] = L.marker([c.lat, c.lon], { icon: cragIcon() }).addTo(map)
          .bindTooltip(`${c.name} · ${c.routes.length} routes`, { direction: 'top' })
          .on('click', () => focusCrag(c.id, false));
      }
    }
  }

  // -- Capture: the search budget, then the queue --------------------------------------------
  async function capture() {
    let [plan, cstat] = await Promise.all([call('capture.plan', { research_id: rid }), call('capture.status', { research_id: rid })]);
    const rsNote = await routeSearchNote(rid);
    f.setNav({ ...steps });
    f.setMenu([{ label: 'Route search results', fn: () => go(href(rid, 'sources')) }]);
    const run = () => startStage(rid, 'capture.run', { onDone: async () => {
      [plan, cstat] = await Promise.all([call('capture.plan', { research_id: rid }), call('capture.status', { research_id: rid })]);
      await refresh(); draw();
    } });
    function draw() {
      const jobs = cstat.jobs || {}, kinds = Object.keys(jobs);
      const st = [...new Set(kinds.flatMap(k => Object.keys(jobs[k])))];
      const waiting = !!(plan.searches || plan.fetch_jobs);
      f.setCount({ text: waiting ? `${plan.searches} searches · ${plan.fetch_jobs} leads waiting` : 'nothing waiting' });
      f.setAsk(waiting ? 'Start capture when you are ready. You see the plan and confirm before anything is fetched or searched.'
        : 'Nothing needs you here: no search and no approved lead is waiting.');
      clear(f.work).append(h('div', { class: 'fr-b part-capture' },
        h('p', { class: 'fr-what' }, h('b', {}, `${plan.searches} name searches waiting`)),
        h('p', { class: 'muted' }, `${plan.crag_searches} crag, ${plan.route_searches} route. Two ways to run them: pick one to open the start dialog with it chosen. Nothing starts until you confirm there.`),
        rsNote,
        backendCosts(plan, null, id => startStage(rid, 'capture.run', { backend: id, onDone: () => go(here()) })),
        h('p', { class: 'muted' }, `Languages: ${(plan.languages || []).join(', ')} · ${plural(plan.fetch_jobs, 'approved lead')} to fetch`),
        h('h2', {}, 'Queue'),
        cstat.stopped ? h('p', { class: 'note' }, `Stopped ${ago(cstat.stopped.at)}: ${cstat.stopped.reason}.`) : h('p', { class: 'note' }, 'The queue has not run yet.'),
        kinds.length ? h('table', { class: 'tbl' }, h('thead', {}, h('tr', {}, h('th', {}, 'Job'), st.map(s => h('th', { class: 'num' }, s)))),
          h('tbody', {}, kinds.map(k => h('tr', {}, h('td', {}, k), st.map(s => h('td', { class: 'num' }, String(jobs[k][s] ?? 0)))))))
          : h('p', { class: 'muted' }, 'No jobs queued.')));
      f.setBeside(h('div', { class: 'fr-b' }, h('h2', {}, 'Captures per source'), captures(cstat),
        cstat.stopped?.run ? h('details', { class: 'fr-more' }, h('summary', { class: 'muted' }, 'Where this came from'), h('p', { class: 'mono muted' }, cstat.stopped.run)) : null), 'captures');
      // Start capture opens the plan with its cost and limits; nothing runs until that is confirmed
      f.setActions(waiting ? [{ label: 'Start capture…', key: 'a', hint: 'open the capture plan', tone: 'primary', fn: run }, cont(false)]
        : [cont(true), { label: 'Start capture…', disabled: 'Nothing is waiting to be fetched or searched.', fn: run }]);
    }
    draw();
  }

  // -- Extract: what has been read, what waits ------------------------------------------------
  async function extract() {
    const cstat = await call('capture.status', { research_id: rid });
    f.setNav({ ...steps });
    const ex = state.status?.stages?.extract, waiting = state.inbox?.activity?.pages_waiting_for_extraction?.count || 0;
    const nb = cstat.needs_browser || [];
    f.setCount({ text: waiting ? `${plural(waiting, 'page')} waiting` : 'nothing waiting' });
    f.setAsk(waiting ? 'Captured pages wait to be read. Extract opens its plan first; nothing runs until you confirm it.'
      : 'Nothing needs you here: every captured page has been read.');
    f.work.append(h('div', { class: 'fr-b part-extract' },
      h('p', { class: 'fr-what' }, h('b', {}, ex?.files ? `${ex.files} files extracted.` : 'Nothing extracted yet.'), waiting ? ` ${plural(waiting, 'captured page')} wait.` : ''),
      h('h2', {}, `Pages that need a browser · ${nb.length}`),
      nb.length ? [h('p', { class: 'note' }, 'Kept, but not extracted: their saved HTML is drawn by script. Nothing else waits on them.'),
        h('ul', { class: 'nb-list' }, nb.map(b => h('li', {}, browserChip(b.reason), ' ', ext(b.url, short(b.url, 70)),
          h('div', { class: 'muted', style: { fontSize: '12px' } }, b.reason || ''))))]
        : h('p', { class: 'muted' }, 'None.')));
    f.setBeside(h('div', { class: 'fr-b' }, h('h2', {}, 'Captures per source'), captures(cstat)), 'captures');
    const run = () => startStage(rid, 'extract.run', { onDone: () => go(here('?stage=extract')) });
    // pictures found on captured pages are labelled by the picture agent; the plan comes first, as for every stage
    f.setMenu([{ label: 'Label the captured pictures…', fn: () => startStage(rid, 'extract.label_pictures', { onDone: () => go(here('?stage=extract')) }) }]);
    f.setActions(waiting ? [{ label: 'Extract captured pages…', key: 'a', hint: 'open the extract plan', tone: 'primary', fn: run }, cont(false)]
      : [cont(true), { label: 'Extract captured pages…', fn: run }]);
  }
}

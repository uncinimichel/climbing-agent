// Home: the researches, and for the open one the inbox of decisions waiting for a person,
// sorted by how much work each one unblocks. Right: the area on the map and what ran last.
import { call } from '../api.js';
import { h, ago, actorName, chip, confirmDlg, toast, disclosure, about } from '../dom.js';
import { decisionTitle, unit, explain } from '../inbox.js';
import { state, href, go, setKeys, inboxHref, loadResearch, renderTop, runsLine, stageRank } from '../app.js';
import { makeMap, cragIcon } from '../map.js';
import { stagePanel, startStage } from '../runs.js';
import { helpBody } from '../help.js';

export async function render({ rid, main, isCurrent }) {
  const all = await call('research.list');
  const list = all.research;
  if (!rid) { await loadResearch(null); renderTop('home'); if (isCurrent()) front(main, list, all.archived); return; }
  // the other researches' inboxes take a while to work out: their counts come in one call, after drawing
  const inboxes = { [rid]: state.inbox };
  const others = list.filter(r => r.research_id !== rid).map(r => r.research_id);
  const later = () => others.length && call('inbox.counts', { research_ids: others }).then(c => {
    for (const [id, n] of Object.entries(c.counts || {})) {
      const el = document.querySelector(`[data-waiting="${CSS.escape(id)}"]`);
      if (el && n.kinds_here != null) el.textContent = String(n.kinds_here);
    }
  }).catch(() => { /* leave "…" */ });
  if (!isCurrent()) return;

  // rail: every research, one line each (place and decisions waiting); the list can be closed
  const railEl = h('aside', { class: 'pane rail' },
    h('a', { class: 'btn-s rail-act', href: '#/new', style: { textDecoration: 'none' } }, 'New research'),
    disclosure('rail-researches', h('span', { class: 'eyebrow' }, `Researches · ${list.length}`),
      h('ul', { class: 'q' }, list.map(r => h('li', {}, h('a', { class: 'qi one' + (r.research_id === rid ? ' on' : ''), href: href(r.research_id),
        title: `${r.research_id.split('/').slice(0, 2).join(' · ')} · ${r.research_id.split('-').pop()}` },
        h('span', { class: 't' }, r.place, list.filter(x => x.place === r.place).length > 1 ? h('span', { class: 'mono muted' }, ' ' + r.research_id.split('-').pop()) : null),
        h('span', { class: 'n', dataset: { waiting: r.research_id }, title: 'decisions waiting' }, inboxes[r.research_id] ? String(inboxes[r.research_id].waiting_for_human.filter(i => i.scope !== 'all researches').length) : '…'))))),
      { open: true, cls: 'rail-d' }),
    h('div', { class: 'rail-foot' }, runsLine() || 'Start with a place name: the app finds the point, you set the radius.'));

  later();

  const ib = state.inbox;
  // opened by mistake, or a test: out of the list, nothing deleted, research.restore brings it back
  const archiveThis = () => archiveDlg(rid, state.brief.place.name);
  const here = i => i.scope !== 'all researches';   // the agents' test sets are every research's work: listed last
  // grouped by stage in pipeline order; in a stage, the one that unblocks most first
  const items = [...ib.waiting_for_human].sort((a, b) => here(b) - here(a) || stageRank(a.stage) - stageRank(b.stage) || b.count - a.count);
  const next = items.find(here) || null;
  const max = Math.max(1, ...items.map(i => i.count));
  let sel = 0;
  // one line per decision: stage, title, count. Opening it shows what it unblocks, who may do it and the action.
  const rows = items.map((i, n) => {
    const to = inboxHref(rid, i.kind);
    return disclosure(null, [h('span', { class: 'stage' }, i.stage),
      h('a', { class: 't', href: to, onclick: e => e.stopPropagation() }, decisionTitle(i)),
      h('span', { class: 'unb' }, h('span', { class: 'n' }, String(i.count), h('small', {}, unit(i))), h('span', { class: 'bar' }, h('i', { style: { width: `${Math.max(3, 100 * i.count / max)}%` } })))],
    h('div', { class: 'ibr-more' }, h('p', { class: 'd' }, explain(i)),
      h('p', { class: 'who' }, h('b', {}, i.who === 'human' ? 'Human only' : 'Human or agent'), ' · ', h('span', { class: 'mono' }, i.action.split(' ')[0].replace(/,$/, ''))),
      h('a', { class: 'btn small', href: to }, 'Open')),
    { cls: 'ibr-d' });
  });
  rows.forEach((r, n) => { r.dataset.n = n; });
  const mark = () => rows.forEach((r, n) => r.classList.toggle('on', n === sel));
  mark();

  const act = ib.activity || {};
  // what runs without a person: one line each, the detail when opened
  const cq = act.capture_queue || {};
  const pending = Object.entries(cq.jobs || {}).map(([k, v]) => [k, v.pending || 0]).filter(([, n]) => n);
  const pw = act.pages_waiting_for_extraction || {};
  const running = [
    disclosure(null, [h('span', { class: 'stage' }, 'capture'),
      h('span', { class: 't' }, pending.length ? `Capture queue: ${pending.map(([k, n]) => `${n} ${k}`).join(', ')} pending` : 'Capture queue is empty'), h('span', { class: 'unb' })],
    h('div', { class: 'ibr-more' }, h('p', { class: 'd' }, cq.stopped ? `Stopped ${ago(cq.stopped.at)} (${cq.stopped.reason}) · ${cq.stopped.run}` : 'Not started'), h('p', { class: 'who' }, 'queue')), { cls: 'ibr-d' }),
    disclosure(null, [h('span', { class: 'stage' }, 'extract'),
      h('span', { class: 't' }, pw.count ? `${pw.count} captured pages wait for extraction` : 'Every captured page has been extracted'), h('span', { class: 'unb' })],
    h('div', { class: 'ibr-more' }, h('p', { class: 'd' }, pw.count ? `Run ${pw.action} (${pw.who})` : 'Nothing queued'), h('p', { class: 'who' }, 'agent')), { cls: 'ibr-d' }),
  ];
  const idle = !pending.length && !pw.count;

  const center = h('section', { class: 'pane center' },
    h('div', { class: 'ib-h' }, h('div', {},
      h('div', { class: 'eyebrow' }, state.brief.place.name),
      h('h1', {}, items.filter(here).length ? `${items.filter(here).length} decisions waiting for this place` : 'Nothing waiting for you here'),
      // one way forward: the first decision in pipeline order. It only opens that screen.
      next ? h('div', { class: 'home-next' }, h('a', { class: 'btn primary', href: inboxHref(rid, next.kind), style: { textDecoration: 'none' } }, `Continue: ${decisionTitle(next)}`, h('span', { class: 'k' }, 'a')),
        h('span', { class: 'muted' }, `${next.count} ${unit(next)} · ${next.stage}`))
        // a place that was saved but never searched: the one thing to do is start the survey
        : !(state.status?.runs?.survey || []).length ? h('div', { class: 'home-next' },
          h('button', { class: 'btn primary', type: 'button', dataset: { startSurvey: '1' }, onclick: () => startStage(rid, 'survey.run', { onDone: () => go(href(rid, 'leads')) }) }, 'Start the survey…'),
          h('span', { class: 'muted' }, 'Nothing has been searched for this place yet.')) : null,
      about('home', items.length ? `The agents have stopped where a person has to decide. The decisions are grouped by stage, in pipeline order. In each stage the one that unblocks the most work comes first (${ib.waiting_here ?? ib.total} items for this place). Open a row to see what it unblocks and who may do it.` : 'Every stage has what it needs. Run the next stage from the command line or an agent.')),
      h('div', { class: 'ib-sort' }, 'Grouped by ', h('b', {}, 'stage'), ', in pipeline order · ',
        h('button', { class: 'btn link', title: 'Take this research out of the list. Nothing is deleted.', onclick: archiveThis }, 'Archive this research…'))),
    h('div', { class: 'ibl' }, rows.map((r, n) => [n === 0 || items[n - 1].stage !== items[n].stage || here(items[n - 1]) !== here(items[n])
      ? h('div', { class: 'ib-stage eyebrow' }, here(items[n]) ? items[n].stage : 'every research') : null, r])),
    disclosure('home-running', h('span', { class: 'eyebrow' }, `Running or queued, nothing to decide · ${idle ? 'idle' : [pending.length ? `${pending.reduce((a, [, n]) => a + n, 0)} pending capture` : '', pw.count ? `${pw.count} pages to extract` : ''].filter(Boolean).join(' · ')}`),
      h('div', { class: 'ibl' }, running), { open: !idle, cls: 'ib-group-d' }));

  // right: the area and the last runs
  const mapEl = h('div', { class: 'lmap', style: { height: '300px' } });
  const panelSlot = h('div', {});
  const gateNote = h('span', { class: 'muted' });
  stagePanel(rid, () => go(href(rid))).then(p => {
    panelSlot.append(p);
    const n = p.querySelectorAll('.chip.gate').length;   // stages whose agent has not passed: said on the closed line too
    if (n) gateNote.append(' · ', h('span', { class: 'chip gate' }, `${n} ungated`));
  });
  const runs = Object.entries(act.last_runs || {}).sort((a, b) => (b[1].started_at || '').localeCompare(a[1].started_at || ''));
  const side = h('aside', { class: 'pane side' },
    h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, `Area · ${state.brief.radius_km} km around the point`)),
    h('div', { style: { padding: '14px 18px 0' } }, mapEl,
      h('div', { class: 'map-legend' }, h('span', { class: 'sw' }, h('span', { class: 'mk-crag', style: { display: 'inline-block' } }), 'crag in the roster'),
        h('span', { class: 'sw' }, 'circle: research radius'))),
    h('div', { class: 'side-secs' },
      disclosure('home-start', [h('span', { class: 'disc-t' }, 'Start a stage'), gateNote],
        [h('p', { class: 'muted', style: { margin: '0 0 4px' } }, 'Each start shows what it will do and cost, and asks you to confirm.'), panelSlot], { cls: 'sec-d' }),
      h('h2', { style: { margin: '22px 0 8px' } }, 'Last runs'),
      h('table', { class: 'tbl' }, h('tbody', {}, runs.map(([stage, r]) => h('tr', {},
        h('td', {}, h('span', { class: 'mono' }, r.run)), h('td', {}, actorName(r.actor)),
        h('td', {}, r.gate === 'ungated' ? chip('ungated', 'gate') : ''), h('td', { class: 'muted num' }, ago(r.started_at)))))),
      runs.some(([, r]) => r.gate === 'ungated') ? h('p', { class: 'note' }, 'An ', h('b', {}, 'ungated'), ' run was made by an agent that has not passed its eval. Anything built on it says so in review, and publishing it needs your explicit acceptance.') : null));

  main.append(railEl, center, side);

  const b = state.brief;
  const map = makeMap(mapEl, { center: [b.place.lat, b.place.lon], zoom: 12 });
  if (map) {
    const L = window.L;
    const circle = L.circle([b.place.lat, b.place.lon], { radius: b.radius_km * 1000, color: getComputedStyle(document.documentElement).getPropertyValue('--text-2').trim(), weight: 1.5, fillOpacity: 0.04, dashArray: '4 4' }).addTo(map);
    map.fitBounds(circle.getBounds(), { padding: [6, 6] });
    try {
      const roster = (await call('roster.get', { research_id: rid })).roster;
      for (const c of roster.crags) {
        if (c.lat == null) continue;
        L.marker([c.lat, c.lon], { icon: cragIcon() }).addTo(map).bindTooltip(`${c.name} · ${c.routes.length} routes`);
      }
    } catch { /* no roster yet */ }
  }

  setKeys([
    [['j', 'k'], 'move', e => { sel = Math.max(0, Math.min(rows.length - 1, sel + (e.key === 'j' ? 1 : -1))); mark(); rows[sel]?.scrollIntoView({ block: 'nearest' }); }],
    ['Enter', 'open', () => rows[sel]?.querySelector('a.t')?.click()],
    ...(next ? [['a', 'continue', () => go(inboxHref(rid, next.kind))]] : []),
    ['o', 'show more', () => { if (rows[sel]) rows[sel].open = !rows[sel].open; }],
  ]);
}

// The front page (#/): the name of the app, every research, and the two screens that
// belong to no research. Nothing is opened for you: you pick.
const LOGO = () => { const s = document.querySelector('.brand svg').cloneNode(true); s.setAttribute('class', 'front-logo'); return s; };
// opened by mistake, or a test: out of the list, nothing deleted, research.restore brings it back
async function archiveDlg(rid, place) {
  const why = h('input', { class: 'inp', type: 'text', placeholder: 'Why (for example: opened by mistake)', 'aria-label': 'Reason', style: { width: '100%' } });
  const ok = await confirmDlg(`Remove ${place} from the list?`,
    h('div', {}, h('p', {}, 'It leaves the list of researches. Nothing is deleted: its pages, leads and decisions stay on disk, and you can bring it back from "Removed researches" on the front page.'), why),
    'Remove from the list', { ready: () => why.value.trim().length >= 3 });
  if (!ok) return;
  try { await call('research.archive', { research_id: rid, reason: why.value.trim() }); toast('Removed from the list. Nothing was deleted.'); go('#/'); location.reload(); }
  catch (e) { toast(e.message, true); }
}

function front(main, list, archived = 0) {
  main.className = 'front';
  // removed researches: fetched only when the list is opened
  const gone = h('div', { class: 'front-gone', dataset: { gone: String(archived) } });
  const showGone = async () => {
    const rs = (await call('research.list', { include_archived: true })).research.filter(r => r.archived);
    gone.replaceChildren(...rs.map(r => h('div', { class: 'front-gone-row' },
      h('span', {}, h('b', {}, r.place), ' ', h('span', { class: 'mono muted' }, r.research_id), h('br'),
        h('span', { class: 'muted' }, `Removed ${ago(r.archived.at)}: ${r.archived.reason}`)),
      h('button', { class: 'btn small', onclick: async e => { e.target.disabled = true;
        try { await call('research.restore', { research_id: r.research_id }); toast(`${r.place} is back in the list`); location.reload(); } catch (err) { toast(err.message, true); e.target.disabled = false; } } }, 'Bring back'))));
  };
  const card = r => {
    const [country, region] = r.research_id.split('/');
    const waiting = h('span', { class: 'front-wait', dataset: { front: r.research_id } }, '…');
    return h('a', { class: 'front-card', href: href(r.research_id) },
      h('span', { class: 'eyebrow' }, `${country.replace(/-/g, ' ')} · ${region.replace(/-/g, ' ')}`),
      h('b', {}, r.place), h('span', { class: 'muted' }, r.radius_km ? `${r.radius_km} km around the place` : ''),
      waiting, h('span', { class: 'front-foot' }, h('span', { class: 'mono front-id' }, r.research_id),
        h('button', { class: 'btn link', type: 'button', dataset: { remove: r.research_id }, title: 'Take this research out of the list. Nothing is deleted.',
          onclick: e => { e.preventDefault(); e.stopPropagation(); archiveDlg(r.research_id, r.place); } }, 'Remove…')));
  };
  const agentsLine = h('span', { class: 'muted' }, '…');
  call('training.overview').then(o => {
    const n = (o.queues || []).reduce((a, q) => a + (q.count || 0), 0);
    agentsLine.textContent = `${o.strip?.the_gate?.open ?? '?'} of ${o.strip?.the_gate?.agents ?? '?'} agents have passed their test · ${n} item${n === 1 ? '' : 's'} waiting for you`;
  }).catch(() => { agentsLine.textContent = 'How the agents are tested and what they need from you'; });
  // every research's count in one call, filled in when it lands
  if (list.length) call('inbox.counts', { research_ids: list.map(r => r.research_id) }).then(c => {
    for (const el of main.querySelectorAll('[data-front]')) {
      const n = c.counts?.[el.dataset.front];
      el.textContent = !n || n.error ? 'Could not read its inbox'
        : n.kinds_blocking ? `${n.kinds_blocking} kind${n.kinds_blocking === 1 ? '' : 's'} of decision waiting` : 'Nothing waiting for you';
    }
  }).catch(() => { main.querySelectorAll('[data-front]').forEach(el => { el.textContent = 'Could not read its inbox'; }); });
  main.append(h('div', { class: 'front-in' },
    h('header', { class: 'front-head' }, LOGO(), h('div', {}, h('h1', {}, 'Research desk'),
      h('p', { class: 'front-lead' }, 'From a place name to a curated climbing route. Agents search and read; you approve, confirm, decide and publish. Nothing about a descent is ever filled in for you.'))),
    h('div', { class: 'front-bar' }, h('h2', { class: 'eyebrow' }, list.length ? `Researches · ${list.length}` : 'No research yet'),
      h('a', { class: 'btn primary', href: '#/new', dataset: { newResearch: '' }, style: { textDecoration: 'none' } }, 'Start a new research')),
    h('div', { class: 'front-grid' }, list.map(card), h('a', { class: 'front-card new', href: '#/new' }, h('b', {}, 'Start a new research'), h('span', { class: 'muted' }, 'Type a place name; the app finds the point and you set the radius.'))),
    archived ? h('details', { class: 'front-gone-d', ontoggle: e => { if (e.target.open) showGone(); } },
      h('summary', { class: 'muted' }, `Removed researches · ${archived}`), gone) : null,
    h('h2', { class: 'eyebrow' }, 'For every research'),
    h('div', { class: 'front-grid' },
      h('a', { class: 'front-card', href: '#/agents' }, h('b', {}, 'Agents'), h('span', { class: 'muted' }, 'The readers that do the work, how they are tested, and what they need from you.'), agentsLine),
      h('a', { class: 'front-card', href: '#/rules' }, h('b', {}, 'Rules and settings'), h('span', { class: 'muted' }, 'Every rule the app follows and every value you can change, with its history.'))),
    list.length ? null : helpBody()));
  setKeys([['n', 'new research', null]]);
}


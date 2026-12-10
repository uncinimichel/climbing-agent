// Home: the researches, and for the open one the inbox of decisions waiting for a person,
// sorted by how much work each one unblocks. Right: the area on the map and what ran last.
import { call } from '../api.js';
import { h, ago, actorName, chip, kbd, confirmDlg, toast } from '../dom.js';
import { state, href, go, setKeys, inboxHref, loadResearch, renderTop, runsLine } from '../app.js';
import { makeMap, cragIcon } from '../map.js';
import { stagePanel } from '../runs.js';
import { helpBody } from '../help.js';

export async function render({ rid, main, isCurrent }) {
  const list = (await call('research.list')).research;
  if (!rid) { await loadResearch(null); renderTop('home'); if (isCurrent()) front(main, list); return; }
  // the other researches' inboxes are slow to work out: their counts are filled in afterwards
  const inboxes = { [rid]: state.inbox };
  const later = () => list.filter(r => r.research_id !== rid).forEach(async r => {
    try { const ib = await call('inbox.list', { research_id: r.research_id });
      const el = document.querySelector(`[data-waiting="${CSS.escape(r.research_id)}"]`);
      if (el) el.textContent = `${ib.waiting_for_human.filter(i => i.scope !== 'all researches').length} decisions waiting`; } catch { /* leave "…" */ }
  });
  if (!isCurrent()) return;

  // rail: every research
  const railEl = h('aside', { class: 'pane rail' },
    h('div', { class: 'rail-h' }, h('span', { class: 'eyebrow' }, 'Researches'), h('a', { class: 'btn-s', href: '#/new', style: { textDecoration: 'none' } }, 'New research')),
    h('ul', { class: 'q' }, list.map(r => h('li', {}, h('a', { class: 'qi' + (r.research_id === rid ? ' on' : ''), href: href(r.research_id) },
      h('span', { class: 'stage' }, r.research_id.split('/').slice(0, 2).join(' · ')),
      h('span', { class: 't' }, r.place),
      h('span', { class: 'm' }, h('span', { dataset: { waiting: r.research_id } }, inboxes[r.research_id] ? `${inboxes[r.research_id].waiting_for_human.filter(i => i.scope !== 'all researches').length} decisions waiting` : '…'),
        h('span', { class: 'mono' }, r.research_id.split('-').pop())))))),
    h('div', { class: 'rail-foot' }, runsLine() || 'Start with a place name: the app finds the point, you set the radius.'));

  later();

  const ib = state.inbox;
  // opened by mistake, or a test: out of the list, nothing deleted, research.restore brings it back
  async function archiveThis() {
    const why = h('input', { class: 'inp', type: 'text', placeholder: 'Why (for example: opened by mistake)', 'aria-label': 'Reason', style: { width: '100%' } });
    const ok = await confirmDlg(`Archive ${state.brief.place.name}?`,
      h('div', {}, h('p', {}, 'It leaves the list of researches. Nothing is deleted: its pages, leads and decisions stay on disk and it can be brought back.'), why),
      'Archive', { ready: () => why.value.trim().length >= 3 });
    if (!ok) return;
    try { await call('research.archive', { research_id: rid, reason: why.value.trim() }); toast('Archived. Nothing was deleted.'); go('#/'); location.reload(); }
    catch (e) { toast(e.message, true); }
  }
  const here = i => i.scope !== 'all researches';   // the agents' test sets are every research's work: listed last
  const items = [...ib.waiting_for_human].sort((a, b) => here(b) - here(a) || b.count - a.count);
  const max = Math.max(1, ...items.map(i => i.count));
  let sel = 0;
  const rows = items.map((i, n) => h('a', { class: 'ibr', href: inboxHref(rid, i.kind), dataset: { n } },
    h('span', { class: 'stage' }, i.stage),
    h('div', {}, h('div', { class: 't' }, decisionTitle(i)), h('div', { class: 'd' }, i.kind === 'label_request' ? `Asks only, blocks nothing. Gives ${i.unblocks}. Run ${i.command}` : i.kind === 'vocabulary_to_approve' ? 'Blocks nothing in this research. An agent has looked each word up; you accept it, reject it or ask for more on the Agents screen.' : i.kind === 'test_answers_to_judge' ? 'Blocks nothing in this research. Each is an answer of an agent where the gold is silent or differs; until you judge it on the Agents screen it counts against that agent.' : i.kind === 'gold_to_label' ? `Blocks nothing in this research. Pages to label so the agents have known answers to be tested on: ${Object.entries(i.queues || {}).filter(([, n]) => n).map(([q, n]) => `${n} ${(GOLD_Q[q] || [q, q])[n === 1 ? 0 : 1]}`).join(', ')}. On the Agents screen.` : i.kind === 'needs_browser' ? 'Blocks nothing. Their text is not trusted, so Extract skips them; a later deployment can fetch them with a headless browser.' : i.unblocks)),
    h('div', { class: 'unb' }, h('span', { class: 'n' }, String(i.count), h('small', {}, unit(i))), h('div', { class: 'bar' }, h('i', { style: { width: `${Math.max(3, 100 * i.count / max)}%` } }))),
    h('div', { class: 'who' }, h('b', {}, i.who === 'human' ? 'Human only' : 'Human or agent'), h('span', { class: 'mono' }, i.action.split(' ')[0].replace(/,$/, '')))));
  const mark = () => rows.forEach((r, n) => r.classList.toggle('on', n === sel));
  mark();

  const act = ib.activity || {};
  const running = [];
  const cq = act.capture_queue || {};
  const pending = Object.entries(cq.jobs || {}).map(([k, v]) => [k, v.pending || 0]).filter(([, n]) => n);
  running.push(h('div', { class: 'ibr', style: { cursor: 'default' } }, h('span', { class: 'stage' }, 'capture'),
    h('div', {}, h('div', { class: 't' }, pending.length ? `Capture queue: ${pending.map(([k, n]) => `${n} ${k}`).join(', ')} pending` : 'Capture queue is empty'),
      h('div', { class: 'd' }, cq.stopped ? `Stopped ${ago(cq.stopped.at)} (${cq.stopped.reason}) · ${cq.stopped.run}` : 'Not started')),
    h('div', {}), h('div', { class: 'who' }, 'queue')));
  const pw = act.pages_waiting_for_extraction || {};
  running.push(h('div', { class: 'ibr', style: { cursor: 'default' } }, h('span', { class: 'stage' }, 'extract'),
    h('div', {}, h('div', { class: 't' }, pw.count ? `${pw.count} captured pages wait for extraction` : 'Every captured page has been extracted'),
      h('div', { class: 'd' }, pw.count ? `Run ${pw.action} (${pw.who})` : 'Nothing queued')),
    h('div', {}), h('div', { class: 'who' }, 'agent')));

  const center = h('section', { class: 'pane center' },
    h('div', { class: 'ib-h' }, h('div', {},
      h('div', { class: 'eyebrow' }, state.brief.place.name),
      h('h1', {}, items.filter(here).length ? `${items.filter(here).length} decisions waiting for this place` : 'Nothing waiting for you here'),
      h('p', { class: 'sum' }, items.length ? `The agents have stopped where a person has to decide. The top item unblocks the most work (${ib.waiting_here ?? ib.total} items for this place).` : 'Every stage has what it needs. Run the next stage from the command line or an agent.')),
      h('div', { class: 'ib-sort' }, 'Sorted by ', h('b', {}, 'work unblocked'), ' · ',
        h('button', { class: 'btn link', title: 'Take this research out of the list. Nothing is deleted.', onclick: archiveThis }, 'Archive this research…'))),
    h('div', { class: 'ibl' }, rows),
    h('div', { class: 'ib-group eyebrow' }, 'Running or queued, nothing to decide'),
    h('div', { class: 'ibl' }, running));

  // right: the area and the last runs
  const mapEl = h('div', { class: 'lmap', style: { height: '300px' } });
  const panelSlot = h('div', {});
  stagePanel(rid, () => go(href(rid))).then(p => panelSlot.append(p));
  const runs = Object.entries(act.last_runs || {}).sort((a, b) => (b[1].started_at || '').localeCompare(a[1].started_at || ''));
  const side = h('aside', { class: 'pane side' },
    h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, `Area · ${state.brief.radius_km} km around the point`)),
    h('div', { style: { padding: '12px 14px 0' } }, mapEl,
      h('div', { class: 'map-legend' }, h('span', { class: 'sw' }, h('span', { class: 'mk-crag', style: { display: 'inline-block' } }), 'crag in the roster'),
        h('span', { class: 'sw' }, 'circle: research radius'))),
    h('div', { style: { padding: '6px 18px 20px' } },
      h('h2', { style: { margin: '10px 0 2px' } }, 'Start a stage'),
      h('p', { class: 'muted', style: { fontSize: '12px', margin: '0 0 4px' } }, 'Each start shows what it will do and cost, and asks you to confirm.'),
      panelSlot,
      h('h2', { style: { margin: '18px 0 6px' } }, 'Last runs'),
      h('table', { class: 'tbl' }, h('tbody', {}, runs.map(([stage, r]) => h('tr', {},
        h('td', {}, h('span', { class: 'mono' }, r.run)), h('td', {}, actorName(r.actor)),
        h('td', {}, r.gate === 'ungated' ? chip('ungated', 'gate') : ''), h('td', { class: 'muted num' }, ago(r.started_at)))))),
      h('p', { class: 'note' }, 'An ', h('b', {}, 'ungated'), ' run was made by an agent that has not passed its eval. Anything built on it says so in review, and publishing it needs your explicit acceptance.')));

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
    ['Enter', 'open', () => rows[sel] && rows[sel].click()],
  ]);
}

// The front page (#/): the name of the app, every research, and the two screens that
// belong to no research. Nothing is opened for you: you pick.
const LOGO = () => { const s = document.querySelector('.brand svg').cloneNode(true); s.setAttribute('class', 'front-logo'); return s; };
function front(main, list) {
  main.className = 'front';
  const card = r => {
    const [country, region] = r.research_id.split('/');
    const waiting = h('span', { class: 'front-wait' }, '…');
    call('inbox.list', { research_id: r.research_id }).then(ib => {
      const mine = ib.waiting_for_human.filter(i => i.blocks !== false);
      waiting.textContent = mine.length ? `${mine.length} kind${mine.length === 1 ? '' : 's'} of decision waiting` : 'Nothing waiting for you';
    }).catch(() => { waiting.textContent = 'Could not read its inbox'; });
    return h('a', { class: 'front-card', href: href(r.research_id) },
      h('span', { class: 'eyebrow' }, `${country.replace(/-/g, ' ')} · ${region.replace(/-/g, ' ')}`),
      h('b', {}, r.place), h('span', { class: 'muted' }, r.radius_km ? `${r.radius_km} km around the place` : ''),
      waiting, h('span', { class: 'mono front-id' }, r.research_id));
  };
  const agentsLine = h('span', { class: 'muted' }, '…');
  call('training.overview').then(o => {
    const n = (o.queues || []).reduce((a, q) => a + (q.count || 0), 0);
    agentsLine.textContent = `${o.strip?.the_gate?.open ?? '?'} of ${o.strip?.the_gate?.agents ?? '?'} agents have passed their test · ${n} item${n === 1 ? '' : 's'} waiting for you`;
  }).catch(() => { agentsLine.textContent = 'How the agents are tested and what they need from you'; });
  main.append(h('div', { class: 'front-in' },
    h('header', { class: 'front-head' }, LOGO(), h('div', {}, h('h1', {}, 'Research desk'),
      h('p', { class: 'front-lead' }, 'From a place name to a curated climbing route. Agents search and read; you approve, confirm, decide and publish. Nothing about a descent is ever filled in for you.'))),
    h('h2', { class: 'eyebrow' }, list.length ? `Researches · ${list.length}` : 'No research yet'),
    h('div', { class: 'front-grid' }, list.map(card), h('a', { class: 'front-card new', href: '#/new' }, h('b', {}, 'Start a new research'), h('span', { class: 'muted' }, 'Type a place name; the app finds the point and you set the radius.'))),
    h('h2', { class: 'eyebrow' }, 'For every research'),
    h('div', { class: 'front-grid' },
      h('a', { class: 'front-card', href: '#/agents' }, h('b', {}, 'Agents'), h('span', { class: 'muted' }, 'The readers that do the work, how they are tested, and what they need from you.'), agentsLine),
      h('a', { class: 'front-card', href: '#/rules' }, h('b', {}, 'Rules and settings'), h('span', { class: 'muted' }, 'Every rule the app follows and every value you can change, with its history.'))),
    list.length ? null : helpBody()));
  setKeys([['n', 'new research', null]]);
}

const GOLD_Q = { facts: ['page to check for descent, approach and protection', 'pages to check for descent, approach and protection'], pages: ['page with several routes', 'pages with several routes'], grades: ['grade to list', 'grades to list'], prose: ['prose page', 'prose pages'] };
function decisionTitle(i) {
  const t = {
    leads_to_approve: `Approve ${i.count} leads`, permission_to_record: `Record permission for ${i.count} ask-first sites`,
    books_to_buy: `${i.count} guidebook${i.count === 1 ? "" : "s"} to buy`,
    search_budget: `Confirm the search budget`, matches_to_confirm: `Confirm ${i.count} proposed matches`,
    records_to_map: `Map ${i.count} groups by hand`, matches_to_recheck: `Recheck ${i.count} confirmed match${i.count === 1 ? '' : 'es'} whose page changed`,
    audit_findings: `Look at ${i.count} audit finding${i.count === 1 ? '' : 's'}: ${Object.entries(i.verdicts || {}).map(([v, n]) => `${n} ${v.replace(/_/g, ' ')}`).join(', ')}`, drafts_to_review: `Review ${i.count} drafts`,
    routes_to_publish: `Publish ${i.count} routes`,
    label_request: i.title,
    vocabulary_to_approve: `Decide on ${i.count} proposed climbing word${i.count === 1 ? '' : 's'}`,
    test_answers_to_judge: `Judge ${i.count} test answer${i.count === 1 ? '' : 's'} of the agents`,
    gold_to_label: `Label ${i.count} page${i.count === 1 ? '' : 's'} so the agents can be tested`,
    needs_browser: `${i.count} page${i.count === 1 ? ' needs' : 's need'} a browser`,
  }[i.kind];
  return t || i.title;
}
function unit(i) {
  return { gold_to_label: 'cards', vocabulary_to_approve: 'words', test_answers_to_judge: 'answers', needs_browser: 'pages', label_request: 'site', audit_findings: 'findings', matches_to_recheck: 'groups', search_budget: 'searches', drafts_to_review: 'drafts', routes_to_publish: 'routes', matches_to_confirm: 'groups', records_to_map: 'groups', books_to_buy: 'books' }[i.kind] || 'items';
}

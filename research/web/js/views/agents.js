// Agents: the readers that do the work, how they are tested, and what they need from a
// person (training.overview). It belongs to no research. The loop strip at the top IS the
// explanation: five boxes, each with a live number. Sub-routes:
//   #/agents                 overview
//   #/agents/<queue>         one queue (answers, facts, pages, grades, prose, words)
//   #/agents/a/<name>        one agent
import { call } from '../api.js';
import { h, clear, chip } from '../dom.js';
import { setKeys } from '../app.js';
import { renderQueue, QUEUE_NAMES } from './agents-queues.js';

// the glossary: one sentence each, used in the primer and on every first use of a term
export const GLOSS = {
  gold: 'Pages whose right answers are settled, by a person or by the site\'s own data.',
  'tuning half': 'The part of the gold used to improve an agent. Claude may read it.',
  'held-back half': 'The part of the gold kept for the test. Nobody who improves an agent reads it; only you see it, on this screen.',
  'pass mark': 'The score an agent must reach on one kind of fact, on every site with enough pages.',
  'no-mistake mark': 'A pass mark of 100%: one wrong answer on any page fails the agent.',
  gate: 'The check that lets an agent work in the pipeline only after it has passed its latest test.',
  source: 'The site a page comes from. Scores are counted per site, so one site cannot carry an agent.',
  'second reader': 'A larger model that fills the same form as you on every page, so you only see the pages it is not sure of.',
};
// a term on its first use in a section: dotted underline, the glossary sentence on hover or focus
export const term = (key, text = key) => h('span', { class: 'term', tabindex: '0', title: GLOSS[key] }, text);

const PRIMER = 'rd-agents-primer';
const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;
export const pct = x => x == null ? '–' : `${Math.round(x * 100)}%`;

// -- the left nav: overview, the queues, the agents ----------------------------------------
function nav(o, here) {
  const item = (href, t, m, on) => h('li', {}, h('a', { class: 'qi' + (on ? ' on' : ''), href }, h('span', { class: 't' }, t), m ? h('span', { class: 'm' }, m) : null));
  return h('aside', { class: 'pane side rules-nav ag-nav' },
    h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, 'Agents')),
    h('div', { class: 'pane-b' },
      h('ul', { class: 'q', style: { padding: 0 } }, item('#/agents', 'Overview', null, here === 'overview')),
      h('div', { class: 'eyebrow ag-nav-h' }, 'Waiting for you'),
      h('ul', { class: 'q', style: { padding: 0 } }, o.queues.map(q => item(q.route, QUEUE_NAMES[q.id], h('span', {}, q.count ? `${q.count} ${q.unit}` : 'nothing waiting'), here === q.id))),
      h('div', { class: 'eyebrow ag-nav-h' }, 'The agents'),
      h('ul', { class: 'q', style: { padding: 0 } }, o.agents.map(a => item(`#/agents/a/${encodeURIComponent(a.agent)}`, a.agent,
        h('span', { class: a.gate_open ? 'ag-open' : 'ag-closed' }, a.gate_open ? 'gate open' : 'gate closed'), here === `a/${a.agent}`)))));
}

// -- marks: a small bar per pass mark --------------------------------------------------------
export function markBar(m, big = false) {
  const state = m.unjudged ? 'unjudged' : m.met == null ? 'untested' : m.met ? 'met' : 'unmet';
  const val = m.score == null ? 'not tested' : m.unjudged ? `${pct(m.score)} · too few pages to judge` : m.no_mistake
    ? (m.failing == null ? (m.met ? 'no page fails' : 'fails') : m.failing === 0 ? 'no page fails' : `${plural(m.failing, 'page')} fail${m.failing === 1 ? 's' : ''}`)
    : `${pct(m.score)} · mark ${pct(m.pass)}`;
  const title = m.no_mistake ? `${m.mark}: allows no mistake. ${val}.` : `${m.mark}: scores ${pct(m.score)} over all held-back pages; the pass mark is ${pct(m.pass)}, and it must be met on every site with enough pages.`;
  return h('div', { class: `ag-mark ${state}${m.no_mistake ? ' nm' : ''}${big ? ' big' : ''}`, title },
    h('span', { class: 'ag-mk-n mono' }, m.mark.replace(/_/g, ' ')),
    h('span', { class: 'ag-bar', 'aria-hidden': 'true' }, h('i', { style: { width: `${Math.max(0, Math.min(1, m.score ?? 0)) * 100}%` } }),
      m.no_mistake ? null : h('s', { style: { left: `${m.pass * 100}%` } })),
    h('span', { class: 'ag-mk-v' }, val, h('span', { class: 'sr' }, state === 'met' ? ', met' : state === 'unmet' ? ', not met' : '')));
}

const WHO = { you: ['you', 's-found'], Claude: ['Claude', ''], 'more gold needed': ['more gold needed', 's-parked'] };
export function inTheWay(list, max = 99) {
  if (!list.length) return null;
  const shown = list.slice(0, max);
  return h('ul', { class: 'ag-way' }, shown.map(w => h('li', {}, chip(...WHO[w.who] || [w.who]), ' ',
    w.link ? h('a', { href: w.link }, w.text) : w.text)),
    list.length > shown.length ? h('li', { class: 'muted' }, `and ${list.length - shown.length} more on the agent's page`) : null);
}

function gateChip(a) { return chip(a.gate_open ? 'gate open' : 'gate closed', a.gate_open ? 's-captured' : 's-failed'); }

// -- the overview ------------------------------------------------------------------------------
function strip(s, scrollTo) {
  const box = (n, title, num, line) => h('li', {}, h('button', { class: 'ag-step', onclick: () => scrollTo(n), 'aria-describedby': `ag-pp-${n}` },
    h('span', { class: 'ag-step-t' }, title), h('b', { class: 'ag-step-n' }, num), h('span', { class: 'ag-step-s' }, line)));
  return h('ol', { class: 'ag-loop', 'aria-label': 'How an agent earns its place, step by step' },
    box(1, 'Known answers', plural(s.known_answers.pages, 'page'), 'Pages where a person or the site\'s own data has settled the right answer. This is called gold.'),
    box(2, 'Two halves', `${s.two_halves.tuning} to tune on, ${s.two_halves.held_back} held back`, 'One half is used to improve an agent. The other half is never read by whoever improves it.'),
    box(3, 'The test', `${s.the_test.tested} of ${s.the_test.agents} agents tested`, 'Each agent reads the held-back half and its answers are compared with the known ones.'),
    box(4, 'Pass marks', `${s.pass_marks.marks} marks, ${s.pass_marks.no_mistake} allow no mistake`, 'The score an agent must reach on each kind of fact. You accept them; some allow no mistake at all.'),
    box(5, 'The gate', `${s.the_gate.open} of ${s.the_gate.agents} open`, 'An agent may work in the pipeline only after it passes. Until then its work is marked as not tested.'));
}

function primer(s) {
  let open = true;
  try { open = localStorage.getItem(PRIMER) !== 'closed'; } catch { /* private mode */ }
  const p = (n, title, ...body) => h('div', { class: 'ag-pp', id: `ag-pp-${n}` }, h('h3', {}, `${n}. ${title}`), h('p', {}, ...body));
  const d = h('details', { class: 'box ag-primer', open },
    h('summary', {}, 'How this works'),
    p(1, 'Known answers', 'Before an agent can be trusted, we need pages where the right answer is already settled: a person settled it, or the site\'s own data did (Camptocamp\'s rating fields, for example). These pages and their answers are called ', term('gold'), `. There are ${s.known_answers.pages} pages of gold today.`),
    p(2, 'Two halves', 'The gold is split in two. The ', term('tuning half'), ' is used to improve an agent: Claude reads those pages and the agent\'s mistakes on them, and changes its instructions. The ', term('held-back half'), ' is never read by whoever improves the agent, so it stays a fair test.'),
    p(3, 'The test', 'To test an agent, it reads every page of the held-back half and its answers are compared with the known ones, fact by fact. Scores are counted per ', term('source'), ' and per kind of site, so one site cannot carry an agent that fails on the others.'),
    p(4, 'Pass marks', 'Each kind of fact has a ', term('pass mark'), ': the share of pages the agent must get right. Some are a ', term('no-mistake mark'), ': one invented descent number, for example, fails the agent. You accept the pass marks on the ', h('a', { href: '#/rules?at=agents' }, 'Rules screen'), '.'),
    p(5, 'The gate', 'An agent may work in the pipeline only after it has passed every mark: that check is its ', term('gate'), '. Until then a stage refuses to run it, or runs it only when asked and marks everything it makes as not tested; that work then needs your explicit acceptance to be published.'),
    h('h3', { class: 'ag-yp' }, 'Your part'),
    h('ul', { class: 'ag-part' },
      h('li', {}, 'You ', h('b', {}, 'label'), ' pages so there are known answers (the queues under "Waiting for you").'),
      h('li', {}, 'You ', h('b', {}, 'judge'), ' an agent\'s answer when the known answer is silent or disagrees.'),
      h('li', {}, 'You ', h('b', {}, 'accept the pass marks'), ' (on the Rules screen) and decide what is good enough.'),
      h('li', {}, 'Claude ', h('b', {}, 'tunes'), ' the agents on the tuning half only and never reads the held-back half.')),
    h('h3', { class: 'ag-yp' }, 'Words used on this screen'),
    h('dl', { class: 'kv ag-gloss' }, Object.entries(GLOSS).map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)])));
  d.addEventListener('toggle', () => { try { localStorage.setItem(PRIMER, d.open ? 'open' : 'closed'); } catch { /* private mode */ } });
  return d;
}

function waitingRows(o) {
  const rows = o.queues.filter(q => q.count);
  if (!rows.length) return [h('p', { class: 'empty' }, 'Nothing waits for you. The agents below show what Claude is working on.')];
  const max = Math.max(1, ...rows.map(q => q.count));
  return rows.map(q => h('a', { class: 'ibr ag-ibr', href: q.route },
    h('span', { class: 'stage' }, q.id === 'changes' ? 'record' : q.id === 'corrections' ? 'tuning' : 'gold'),
    h('div', {}, h('div', { class: 't' }, q.title), h('div', { class: 'd' }, q.opens.length ? `Opens: the gate${q.opens.length === 1 ? '' : 's'} of ${q.opens.join(', ')}`
      : q.id === 'changes' ? 'Lets the record hold what pages say and it cannot hold today' : q.id === 'corrections' ? 'Gives Claude real mistakes to tune the agents on' : 'Opens: no gate directly'),
      q.error ? h('div', { class: 'd', style: { color: 'var(--conf)' } }, `Could not be read: ${q.error}`) : null),
    h('div', { class: 'unb' }, h('span', { class: 'n' }, String(q.count), h('small', {}, q.unit)), h('div', { class: 'bar' }, h('i', { style: { width: `${Math.max(3, 100 * q.count / max)}%` } }))),
    h('div', { class: 'who' }, h('b', {}, 'Only you'), h('span', {}, q.all ? `${q.done} of ${q.all} done` : ''))));
}

function agentRow(a) {
  return h('a', { class: 'ag-row', href: `#/agents/a/${encodeURIComponent(a.agent)}` },
    h('div', { class: 'ag-row-a' }, h('div', { class: 'row wrap' }, h('b', { class: 'ag-name' }, a.agent), gateChip(a), h('span', { class: 'chip' }, a.model || '?')),
      h('p', { class: 'ag-does' }, a.does || ''), h('p', { class: 'ag-gw muted' }, a.gate_words)),
    h('div', { class: 'ag-row-m' }, a.marks.length ? a.marks.map(m => markBar(m)) : h('span', { class: 'muted' }, 'No pass marks.')),
    h('div', { class: 'ag-row-w' }, a.gate_open ? h('span', { class: 'muted' }, 'Nothing stands in the way.') : [h('div', { class: 'eyebrow' }, 'What stands in the way'), inTheWay(a.in_the_way, 3)]));
}

function overviewBody(o) {
  const center = h('section', { class: 'pane center' });
  const scrollTo = n => { const d = center.querySelector('.ag-primer'); d.open = true; const el = center.querySelector(`#ag-pp-${n}`); el.scrollIntoView({ block: 'start' }); el.classList.add('hot'); setTimeout(() => el.classList.remove('hot'), 1600); };
  center.append(
    h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, `${plural(o.waiting, 'card')} waiting for you · ${o.strip.the_gate.open} of ${o.strip.the_gate.agents} gates open`),
      h('h1', {}, 'Agents'),
      h('p', { class: 'muted ag-sub' }, 'The readers that do the work, how they are tested, and what they need from you.')),
    h('div', { class: 'pane-b' },
      strip(o.strip, scrollTo), primer(o.strip),
      h('section', { class: 'ag-sec', id: 'ag-waiting' }, h('h2', {}, 'Waiting for you'),
        h('p', { class: 'muted ag-about' }, 'Each queue holds pages only a person can settle. Labelled pages become ', term('gold'), ', so the agents can be tested on them. The queue that helps the most agents comes first.'),
        h('div', { class: 'ibl ag-ibl' }, waitingRows(o))),
      h('section', { class: 'ag-sec', id: 'ag-agents' }, h('h2', {}, 'The agents'),
        h('p', { class: 'muted ag-about' }, 'One row per agent: what it does, whether its ', term('gate'), ' is open, its latest result on the ', term('held-back half'),
          ' against each ', term('pass mark'), ' (a tick on the bar is the mark; a bar with a solid end is a ', term('no-mistake mark'), ', counted in pages that fail), and what stands in the way, with who can move it.'),
        h('div', { class: 'ag-rows' }, o.agents.map(agentRow)))));
  return center;
}

// -- one agent -----------------------------------------------------------------------------
function agentBody(a, o) {
  const marks = Object.keys(a.pass_marks);
  const sites = a.by_site.length ? h('div', { class: 'ag-tw' }, h('table', { class: 'tbl ag-sites' },
    h('thead', {}, h('tr', {}, h('th', {}, 'Site'), h('th', { class: 'num' }, 'Pages'), h('th', {}, 'Verdict'), marks.map(m => h('th', { class: 'num' }, m.replace(/_/g, ' '))))),
    h('tbody', {}, a.by_site.map(s => h('tr', {}, h('td', { class: 'mono' }, s.site), h('td', { class: 'num' }, String(s.pages)),
      h('td', {}, s.verdict === 'pass' ? chip('passes', 's-captured') : s.verdict === 'fail' ? chip(`fails: ${s.failed.join(', ').replace(/_/g, ' ')}`, 's-failed') : chip('too few pages to judge', 's-parked')),
      marks.map(m => h('td', { class: 'num' + (s.metrics[m] != null && s.metrics[m] < a.pass_marks[m] ? ' ag-low' : '') }, pct(s.metrics[m])))))))) : h('p', { class: 'muted' }, 'No scores by site: the latest held-back run has no per-page file beside it, or there is no run yet.');
  const runs = a.runs.length ? h('table', { class: 'tbl' }, h('thead', {}, h('tr', {}, h('th', {}, 'Date'), h('th', {}, 'Half'), h('th', {}, 'Model'), h('th', {}, 'Result'))),
    h('tbody', {}, a.runs.map(r => h('tr', {}, h('td', {}, r.date), h('td', {}, r.half === 'held back' ? 'held-back half' : 'tuning half'), h('td', { class: 'mono' }, r.model),
      h('td', {}, chip(r.status, r.status === 'pass' ? 's-captured' : r.status === 'fail' ? 's-failed' : ''), r.rescored ? h('span', { class: 'muted' }, ' scored again, no agent call') : null))))) : h('p', { class: 'muted' }, 'No runs yet.');
  const queues = o.queues.filter(q => a.queues.includes(q.id));
  return h('section', { class: 'pane center' },
    h('div', { class: 'pane-h' }, h('a', { class: 'ag-back', href: '#/agents' }, '← Agents'),
      h('div', { class: 'row wrap' }, h('h1', {}, a.agent), gateChip(a), h('span', { class: 'chip' }, a.model || '?')),
      h('p', { class: 'ag-sub' }, a.does || '')),
    h('div', { class: 'pane-b' },
      h('section', { class: 'ag-sec' }, h('h2', {}, 'Its gate'),
        h('p', {}, a.gate_words, a.result ? ` The run below is from ${a.result.date}, on ${a.result.model}, over ${a.result.n != null ? plural(a.result.n, 'held-back page') : 'the held-back half'}.` : ''),
        a.result?.from_report ? h('p', { class: 'note' }, 'The per-page file of that run is missing, so the scores below come from its report.') : null,
        a.result?.error ? h('p', { class: 'note' }, `Could not score the stored run again: ${a.result.error}`) : null),
      h('section', { class: 'ag-sec' }, h('h2', {}, 'Pass marks'),
        h('p', { class: 'muted ag-about' }, 'Over all pages of its latest held-back run. A ', term('pass mark'), ' must also be met on every ', term('source'), ' with enough pages, so a bar can reach the tick and still be marked as not met. Totals only: the pages themselves are never shown here.'),
        h('div', { class: 'ag-marks-big' }, a.marks.length ? a.marks.map(m => markBar(m, true)) : h('p', { class: 'muted' }, 'No pass marks.'))),
      h('section', { class: 'ag-sec' }, h('h2', {}, 'What stands in the way'),
        a.gate_open ? h('p', { class: 'muted' }, 'Nothing: its gate is open.') : inTheWay(a.in_the_way) || h('p', { class: 'muted' }, 'Nothing listed.')),
      h('section', { class: 'ag-sec' }, h('h2', {}, 'Scores by site'), sites),
      h('section', { class: 'ag-sec' }, h('h2', {}, 'Last runs'), runs),
      h('section', { class: 'ag-sec' }, h('h2', {}, 'Where to act'),
        h('ul', { class: 'ag-links' },
          queues.map(q => h('li', {}, h('a', { href: q.route }, QUEUE_NAMES[q.id]), h('span', { class: 'muted' }, ` · ${q.count ? `${q.count} ${q.unit} waiting` : 'nothing waiting'}`))),
          h('li', {}, h('a', { href: a.rules_link }, 'Its model and pass marks on the Rules screen'))))));
}

// -- router ------------------------------------------------------------------------------------
export async function render({ main, rest = [], query, isCurrent }) {
  const o = await call('training.overview', {});
  if (!isCurrent()) return;
  main.className = 'ag-l';
  const [first, second] = rest;
  if (first === 'a' && second) {
    const a = await call('training.agent', { name: second });
    if (!isCurrent()) return;
    main.append(nav(o, `a/${second}`), agentBody(a, o));
    setKeys([]);
    return;
  }
  if (first && QUEUE_NAMES[first]) {
    main.append(nav(o, first));
    await renderQueue({ main, queue: first, overview: o, query, isCurrent, redraw: () => { clear(main); render({ main, rest, query, isCurrent }); } });
    return;
  }
  main.append(nav(o, 'overview'), overviewBody(o));
  const rows = [...main.querySelectorAll('.ag-ibr, .ag-row')];
  let sel = -1;
  const move = d => { if (!rows.length) return; sel = Math.max(0, Math.min(rows.length - 1, sel + d)); rows[sel].focus(); rows[sel].scrollIntoView({ block: 'nearest' }); };
  setKeys([[['j', 'k'], 'move', e => move(e.key === 'j' ? 1 : -1)], ['Enter', 'open', () => rows[sel]?.click()]]);
}


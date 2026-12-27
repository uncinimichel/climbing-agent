// Agents: the readers that do the work, how they are tested, and what they need from a
// person (training.overview). It belongs to no research. The loop strip at the top IS the
// explanation: five boxes, each with a live number. Sub-routes:
//   #/agents                 overview
//   #/agents/<queue>         one queue (answers, facts, pages, grades, prose, words)
//   #/agents/a/<name>        one agent
import { call } from '../api.js';
import { h, clear, chip, toast, disclosure, about, aboutSec } from '../dom.js';
import { editable } from './rules.js';
import { setKeys } from '../app.js';
import { modelSwitch } from '../models.js';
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
// one line per item: its name and its count (or its gate); each list can be closed
function nav(o, here) {
  const item = (href, t, m, on, title) => h('li', {}, h('a', { class: 'qi one' + (on ? ' on' : ''), href, title: title || t }, h('span', { class: 't' }, t), m ? h('span', { class: 'n' }, m) : null));
  const waiting = o.queues.reduce((a, q) => a + (q.count || 0), 0);
  const open = o.agents.filter(a => a.gate_open).length;
  return h('aside', { class: 'pane side rules-nav ag-nav' },
    h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, 'Agents')),
    h('div', { class: 'pane-b' },
      h('ul', { class: 'q', style: { padding: 0 } }, item('#/agents', 'Overview', null, here === 'overview')),
      disclosure('agents-nav-queues', h('span', { class: 'eyebrow' }, `Waiting for you · ${waiting}`),
        h('ul', { class: 'q', style: { padding: 0 } }, o.queues.map(q => item(q.route, QUEUE_NAMES[q.id], String(q.count || 0), here === q.id,
          `${QUEUE_NAMES[q.id]}: ${q.count ? `${q.count} ${q.unit} waiting` : 'nothing waiting'}`))), { open: true, cls: 'sec-d' }),
      disclosure('agents-nav-stages', h('span', { class: 'eyebrow' }, `The agents · ${open} of ${o.agents.length} open`),
        o.pipeline.filter(s => s.agents.length).map(s => [h('div', { class: 'ag-nav-st' }, s.title),
          h('ul', { class: 'q', style: { padding: 0 } }, s.agents.map(n => o.agents.find(a => a.agent === n)).map(a => item(`#/agents/a/${encodeURIComponent(a.agent)}`, a.agent,
            h('span', { class: a.gate_open ? 'ag-open' : 'ag-closed' }, a.gate_open ? 'open' : 'closed'), here === `a/${a.agent}`, `${a.agent}: gate ${a.gate_open ? 'open' : 'closed'}`)))]),
        { open: here.startsWith('a/'), cls: 'sec-d' })));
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
  const p = (n, title, ...body) => h('div', { class: 'ag-pp', id: `ag-pp-${n}` }, h('h3', {}, `${n}. ${title}`), h('p', {}, ...body));
  // closed until asked for; the boxes of the strip above open it at their step
  return disclosure(null, 'How this works', [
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
    h('dl', { class: 'kv ag-gloss' }, Object.entries(GLOSS).map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]))],
  { storeKey: PRIMER, cls: 'box ag-primer' });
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

const ROLE = { working: 's-captured', waiting: 's-parked', helper: '' };
const roleChip = a => a.role ? h('span', { class: `chip ${ROLE[a.role.id] || ''}`, title: a.role.words }, a.role.id === 'working' ? 'in use' : 'helper') : null;

function agentRow(a) {
  return h('a', { class: 'ag-row', href: `#/agents/a/${encodeURIComponent(a.agent)}` },
    h('div', { class: 'ag-row-a' }, h('div', { class: 'row wrap' }, h('b', { class: 'ag-name' }, a.agent), gateChip(a), roleChip(a), h('span', { class: 'chip' }, a.model || '?')),
      h('p', { class: 'ag-does' }, a.does || ''), h('p', { class: 'ag-gw muted' }, a.gate_words)),
    h('div', { class: 'ag-row-m' }, a.marks.length ? a.marks.map(m => markBar(m)) : h('span', { class: 'muted' }, 'No pass marks.')),
    h('div', { class: 'ag-row-w' }, a.gate_open ? h('span', { class: 'muted' }, 'Nothing stands in the way.') : [h('div', { class: 'eyebrow' }, 'What stands in the way'), inTheWay(a.in_the_way, 3)]));
}

// the pipeline: a rail of the stages in order, then one block per stage with its agents
function rail(o) {
  return h('ol', { class: 'ag-rail', 'aria-label': 'The stages of the pipeline, in order' }, o.pipeline.map(s => h('li', { class: s.agents.length ? (s.open === s.agents.length ? 'all' : s.open ? 'some' : 'none') : 'code' },
    h('a', { href: `#ag-st-${s.id}`, onclick: e => { e.preventDefault(); document.getElementById(`ag-st-${s.id}`)?.scrollIntoView({ block: 'start' }); } },
      h('b', {}, s.title), h('span', {}, s.agents.length ? `${s.open} of ${s.agents.length} open` : 'no agent')))));
}

function stageBlock(s, o) {
  const rows = s.agents.map(n => o.agents.find(a => a.agent === n));
  return h('section', { class: 'ag-stage', id: `ag-st-${s.id}` },
    disclosure(`agents-stage-${s.id}`, h('div', { class: 'ag-stage-h' }, h('h3', {}, s.title),
      rows.length ? chip(`${s.open} of ${rows.length} ${rows.length === 1 ? 'gate' : 'gates'} open`, s.open === rows.length ? 's-captured' : s.open ? 's-found' : 's-failed') : chip('no agent', '')),
      h('p', { class: 'muted ag-about' }, s.about), { cls: 'ag-stage-d', title: 'What this stage does' }),
    rows.length ? h('div', { class: 'ag-rows' }, rows.map(agentRow)) : null);
}

function overviewBody(o) {
  const center = h('section', { class: 'pane center' });
  const scrollTo = n => { const d = center.querySelector('.ag-primer'); d.open = true; const el = center.querySelector(`#ag-pp-${n}`); el.scrollIntoView({ block: 'start' }); el.classList.add('hot'); setTimeout(() => el.classList.remove('hot'), 1600); };
  const first = o.queues.find(q => q.count);       // the queues come in the order that helps the most agents
  center.append(
    h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, `${plural(o.waiting, 'card')} waiting for you · ${o.strip.the_gate.open} of ${o.strip.the_gate.agents} gates open`),
      h('h1', {}, 'Agents'),
      // what the screen is for, then the one thing that needs the person first (a link: it decides nothing)
      h('p', { class: 'ag-lede' }, 'Agents read the pages and pull out the facts. Each one must pass a test on known answers before it may work in a research. Your part is to label pages and judge answers, so they can be tested.'),
      h('p', { class: 'ag-lede ag-first' }, first
        ? [h('b', {}, 'Start here: '), h('a', { href: first.route }, QUEUE_NAMES[first.id]), h('span', { class: 'muted' }, ` · ${first.count} ${first.unit} waiting`)]
        : h('span', { class: 'muted' }, 'Nothing is waiting for you here.')),
      about('agents', 'The readers that do the work, how they are tested, and what they need from you.')),
    h('div', { class: 'pane-b' },
      strip(o.strip, scrollTo), primer(o.strip),
      h('section', { class: 'ag-sec', id: 'ag-waiting' }, o.queues.some(q => q.count)
        ? [h('h2', {}, 'Waiting for you'),
          aboutSec('agents-waiting', 'Each queue holds pages only a person can settle. Labelled pages become ', term('gold'), ', so the agents can be tested on them. The queue that helps the most agents comes first.'),
          h('div', { class: 'ibl ag-ibl' }, waitingRows(o))]
        : disclosure('agents-waiting-empty', [h('h2', {}, 'Waiting for you'), h('span', { class: 'muted' }, '· nothing waiting')],
          [h('p', { class: 'muted ag-about' }, 'Each queue holds pages only a person can settle. Labelled pages become ', term('gold'), ', so the agents can be tested on them. The queue that helps the most agents comes first.'), waitingRows(o)], { cls: 'sec-d' })),
      h('section', { class: 'ag-sec', id: 'ag-agents' }, h('h2', {}, 'The agents, stage by stage'),
        o.running ? h('p', { class: 'note' }, 'A test of ', h('a', { href: `#/agents/a/${o.running.agent}` }, o.running.agent), ` is running on the ${o.running.half === 'test' ? 'held-back' : 'tuning'} half: ${o.running.calls} agent calls so far, ${o.running.pages} pages.`) : null,
        aboutSec('agents-stages', 'A research goes through these stages in order. Each stage lists the agents that work in it. Open an agent to see and set everything about it: its model, its pass marks, its test and its gold. One row per agent: what it does, whether its ', term('gate'), ' is open, its latest result on the ', term('held-back half'),
          ' against each ', term('pass mark'), ' (a tick on the bar is the mark; a bar with a solid end is a ', term('no-mistake mark'), ', counted in pages that fail), and what stands in the way, with who can move it.'),
        rail(o), o.pipeline.map(s => stageBlock(s, o)))));
  return center;
}

// -- one agent -----------------------------------------------------------------------------
const num = v => typeof v === 'number' && !Number.isInteger(v) ? String(Math.round(v * 1000) / 1000) : String(v);
const when = t => t ? new Date(t).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';

// set the model: a choice, a note saying why, Save (rules.set); Reset when it differs from the code
function modelControl(m, redraw) {
  const sel = h('select', { class: 'inp', 'aria-label': 'model' }, [...new Set([...m.choices, m.value])].map(c => h('option', { value: c, selected: c === m.value }, c)));
  const note = h('input', { class: 'inp', type: 'text', placeholder: 'Why (the experiment)', 'aria-label': 'why the model is changed' });
  const save = async () => { if (sel.value === m.value) return toast('That is the model it uses now', true);
    try { await call('rules.set', { key: m.key, value: sel.value, note: note.value }); toast(`Model changed to ${sel.value}. Its gate is closed until its test is run on that model.`); redraw(); } catch (e) { toast(e.message, true); } };
  return h('div', { class: 'ag-ctl-model' }, sel, note, h('button', { class: 'btn small primary', onclick: save }, 'Save'),
    m.changed ? [chip('changed', 's-found'), h('button', { class: 'btn link', onclick: async () => { try { await call('rules.reset', { key: m.key, note: 'reset from the Agents screen' }); toast('Model is back to the one in the code'); redraw(); } catch (e) { toast(e.message, true); } } }, `reset to ${m.code}`)] : h('span', { class: 'muted' }, 'as in the code'));
}

function controls(a, redraw) {
  const c = a.controls, score = Object.fromEntries(a.marks.map(m => [m.mark, m]));
  return h('section', { class: 'ag-sec', id: 'ag-controls' }, h('h2', {}, 'Controls'),
    aboutSec('agent-controls', 'What you can set for this agent. Every change needs a note saying why, is kept in the history on the Rules screen, and is written into every run started while it is active.'),
    h('h3', { class: 'ag-h3' }, 'Model'),
    aboutSec('agent-model', 'The model that does the reading. A cheaper model costs less on every page; a changed model closes the gate until the test has been run on it.'),
    modelControl(c.model, redraw),
    h('h3', { class: 'ag-h3' }, 'Pass marks'),
    aboutSec('agent-passmarks', 'The share of pages the agent must get right for each kind of fact, written as a number between 0 and 1 (0.9 is 90%). A mark of 1 allows no mistake. After changing a mark, press "Score the stored run again" below: no agent is called.'),
    c.marks.length ? h('div', { class: 'ag-tw' }, h('table', { class: 'tbl ag-set' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Kind of fact'), h('th', {}, 'Pass mark now'), h('th', { class: 'num' }, 'In the code'), h('th', { class: 'num' }, 'Latest score'), h('th', {}, ''))),
      h('tbody', {}, c.marks.map(m => { const sc = score[m.mark]; return h('tr', {}, h('td', { class: 'mono' }, m.mark.replace(/_/g, ' ')),
        h('td', {}, editable(m.key, m.value, m.code, m.changed, redraw)), h('td', { class: 'num' }, num(m.code)),
        h('td', { class: 'num' }, sc ? pct(sc.score) : '–'),
        h('td', {}, !sc || sc.met == null ? h('span', { class: 'muted' }, sc?.unjudged ? 'too few pages' : 'not tested') : sc.met ? chip('met', 's-captured') : chip('not met', 's-failed'))); })))) : h('p', { class: 'muted' }, 'This agent has no pass marks.'));
}

function testSection(a, redraw, isCurrent) {
  const t = a.test, j = t.job, busy = t.running, tr = a.test_rules;
  const act = (name, params, done) => async () => { try { await call(name, params); toast(done); redraw(); } catch (e) { toast(e.message, true); } };
  const halfWords = k => k === 'test' ? 'held-back half' : 'tuning half';
  let status = h('p', { class: 'muted' }, 'No test has been started from this screen.');
  if (j) {
    const head = `${halfWords(j.half)}, ${j.pages} pages, on ${j.model || '?'}, started ${when(j.started)}${j.by ? ` by ${j.by}` : ''}`;
    status = j.state === 'running' ? h('div', { class: 'ag-job run' }, h('b', {}, 'Running'), ` · ${head}. `, h('span', { class: 'mono' }, `${j.calls} agent calls so far`), ' (about one a page, more when a page is read twice).',
        h('button', { class: 'btn small', onclick: act('training.test_stop', { agent: a.agent }, 'Test stopped') }, 'Stop'))
      : j.state === 'done' ? h('div', { class: 'ag-job' }, chip(j.status || 'done', j.status === 'pass' ? 's-captured' : 's-failed'), ` ${head}, ended ${when(j.finished)}. ${j.hard_fails ? `${j.hard_fails} page(s) broke a no-mistake rule. ` : ''}${j.errors ? `${j.errors} page(s) could not be read. ` : ''}The marks above show the result.`)
      : h('div', { class: 'ag-job' }, chip(j.state, 's-failed'), ` ${head}. ${j.error || ''}`);
    if (j.state === 'running') setTimeout(() => { if (isCurrent()) redraw(); }, 8000);
  }
  const otherBusy = busy && busy.agent !== a.agent;
  const canStart = t.can_run && !busy;
  const runBtn = half => h('button', { class: 'btn' + (half === 'test' ? ' primary' : ''), disabled: !canStart || !t.pages[half],
    title: !t.pages[half] ? `No gold on the ${halfWords(half)} yet` : `${t.pages[half]} pages, each one a model call`,
    onclick: () => { if (confirm(`Run the ${a.agent} agent on the ${halfWords(half)}? ${t.pages[half]} pages, each one a model call on the service chosen on the Agents screen. It can take from minutes to an hour.`)) act('training.test_start', { agent: a.agent, half }, 'Test started')(); } },
    half === 'test' ? `Run the test (${t.pages[half] || 0} held-back pages)` : `Run on the tuning half (${t.pages[half] || 0} pages)`);
  return h('section', { class: 'ag-sec', id: 'ag-test' }, h('h2', {}, 'Its test'),
    aboutSec('agent-test', 'The test is this agent reading every page of the ', term('held-back half'), ' and being scored against the known answers. Only the test on the held-back half opens the ', term('gate'), '. A run on the ', term('tuning half'), ' is for finding mistakes to fix.'),
    t.can_run ? h('div', { class: 'row wrap ag-test-btns' }, runBtn('test'), runBtn('dev'),
      h('button', { class: 'btn', disabled: !a.runs.length, title: 'Uses the answers the agent already gave. No agent is called.', onclick: act('training.rescore', { agent: a.agent }, 'Scored again: the gate reads the new report') }, 'Score the stored run again'))
      : h('p', { class: 'note' }, 'This agent has no scorer yet, so there is no test to run. It needs known answers and a scorer first.'),
    t.held_back_runs >= 3 ? h('p', { class: 'note' }, `This agent has read the held-back half ${t.held_back_runs} times. Each run on the same pages makes the test a little less fair, because whoever tunes learns from every verdict even without reading a page. A fresh batch of held-back pages is the cure.`)
      : t.held_back_runs ? h('p', { class: 'muted', style: { fontSize: '12.5px' } }, `It has read the held-back half ${t.held_back_runs === 1 ? 'once' : `${t.held_back_runs} times`}.`) : null,
    otherBusy ? h('p', { class: 'note' }, 'A test of ', h('a', { href: `#/agents/a/${busy.agent}` }, busy.agent), ' is running. One runs at a time, so the model service is not flooded.') : null,
    status,
    h('h3', { class: 'ag-h3' }, 'How the test is judged'),
    h('div', { class: 'ag-tw' }, h('table', { class: 'tbl ag-set' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Rule'), h('th', {}, 'Now'), h('th', {}, 'What it means'))),
      h('tbody', {}, tr.numbers.map(r => h('tr', {}, h('td', { class: 'mono' }, r.name.replace(/_/g, ' ')),
        h('td', {}, r.key ? editable(r.key, typeof r.value === 'number' ? Math.round(r.value * 1000) / 1000 : r.value, r.default, r.changed, redraw) : [h('b', { class: 'mono' }, num(r.value)), h('div', { class: 'muted', style: { fontSize: '11.5px' } }, 'set for this agent in its file')]),
        h('td', {}, r.meaning, r.key ? h('span', { class: 'muted' }, ' Shared by every agent.') : null))),
      h('tr', {}, h('td', { class: 'mono' }, 'sites never tuned on'), h('td', {}, tr.holdout_sources.length ? tr.holdout_sources.join(', ') : 'none'),
        h('td', {}, 'Sites kept wholly on the held-back half, to see how the agent does on a site nobody tuned it on.', tr.holdout_seen ? ` ${tr.holdout_seen} of their pages were read by hand once and moved to the tuning half.` : '')),
      h('tr', {}, h('td', { class: 'mono' }, 'met when nothing to check'), h('td', {}, tr.met_when_unreported.length ? tr.met_when_unreported.join(', ').replace(/_/g, ' ') : 'none'),
        h('td', {}, 'No-mistake marks that count as met when no page gave anything to check. Every other no-mistake mark needs at least one checked page.'))))),
    h('p', { class: 'muted', style: { fontSize: '12px' } }, 'The two lists are set in ', h('span', { class: 'mono' }, tr.where), ': changing them is a code change, ask Claude.'));
}

function goldSection(a, o) {
  const g = a.gold, queues = o.queues.filter(q => a.queues.includes(q.id));
  return h('section', { class: 'ag-sec', id: 'ag-gold' }, h('h2', {}, 'Its gold'),
    aboutSec('agent-gold', 'The pages with known answers this agent is tuned and tested on, by ', term('source'), '. Counts only: held-back pages are never shown here.'),
    g.has_gold && g.sites.length ? h('div', { class: 'ag-tw' }, h('table', { class: 'tbl ag-set' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Site'), h('th', { class: 'num' }, 'Tuning half'), h('th', { class: 'num' }, 'Held-back half'), h('th', {}, ''))),
      h('tbody', {}, g.sites.map(s => h('tr', {}, h('td', { class: 'mono' }, s.site), h('td', { class: 'num' }, String(s.tuning)), h('td', { class: 'num' }, String(s.held_back)),
        h('td', { class: 'muted' }, s.held_back < (a.test_rules.numbers[0]?.value ?? 15) ? 'too few held-back pages to be judged on its own' : ''))),
      h('tr', { class: 'ag-total' }, h('td', {}, 'All sites'), h('td', { class: 'num' }, String(g.tuning)), h('td', { class: 'num' }, String(g.held_back)), h('td', {}))))) : h('p', { class: 'note' }, 'No gold yet: this agent cannot be tested until pages with known answers exist for it.'),
    queues.length ? [h('h3', { class: 'ag-h3' }, 'Add to it or correct it'),
      h('ul', { class: 'ag-links' }, queues.map(q => h('li', {}, h('a', { href: q.route }, QUEUE_NAMES[q.id]), h('span', { class: 'muted' }, ` · ${q.count ? `${q.count} ${q.unit} waiting for you` : 'nothing waiting'}`))))] : null);
}

function agentBody(a, o, redraw, isCurrent) {
  const marks = Object.keys(a.pass_marks);
  const sites = a.by_site.length ? h('div', { class: 'ag-tw' }, h('table', { class: 'tbl ag-sites' },
    h('thead', {}, h('tr', {}, h('th', {}, 'Site'), h('th', { class: 'num' }, 'Pages'), h('th', {}, 'Verdict'), marks.map(m => h('th', { class: 'num' }, m.replace(/_/g, ' '))))),
    h('tbody', {}, a.by_site.map(s => h('tr', {}, h('td', { class: 'mono' }, s.site), h('td', { class: 'num' }, String(s.pages)),
      h('td', {}, s.verdict === 'pass' ? chip('passes', 's-captured') : s.verdict === 'fail' ? chip(`fails: ${s.failed.join(', ').replace(/_/g, ' ')}`, 's-failed') : chip('too few pages to judge', 's-parked')),
      marks.map(m => h('td', { class: 'num' + (s.metrics[m] != null && s.metrics[m] < a.pass_marks[m] ? ' ag-low' : '') }, pct(s.metrics[m])))))))) : h('p', { class: 'muted' }, 'No scores by site: the latest held-back run has no per-page file beside it, or there is no run yet.');
  const runs = a.runs.length ? h('table', { class: 'tbl' }, h('thead', {}, h('tr', {}, h('th', {}, 'Date'), h('th', {}, 'Half'), h('th', {}, 'Model'), h('th', {}, 'Result'))),
    h('tbody', {}, a.runs.map(r => h('tr', {}, h('td', {}, r.date), h('td', {}, r.half === 'held back' ? 'held-back half' : 'tuning half'), h('td', { class: 'mono' }, r.model),
      h('td', {}, chip(r.status, r.status === 'pass' ? 's-captured' : r.status === 'fail' ? 's-failed' : ''), r.rescored ? h('span', { class: 'muted' }, ' scored again, no agent call') : null))))) : h('p', { class: 'muted' }, 'No runs yet.');
  return h('section', { class: 'pane center' },
    h('div', { class: 'pane-h' }, h('a', { class: 'ag-back', href: '#/agents' }, '← Agents'),
      h('div', { class: 'row wrap' }, h('h1', {}, a.agent), gateChip(a), roleChip(a), h('span', { class: 'chip' }, a.model || '?')),
      h('p', { class: 'ag-sub' }, a.does || ''),
      a.stage ? about('agent', 'Stage: ', h('b', {}, a.stage.title), `. ${a.stage.about} `, h('b', {}, a.role.words), '.') : null,
      h('nav', { class: 'ag-jump', 'aria-label': 'On this page' }, [['ag-status', 'Status'], ['ag-controls', 'Controls'], ['ag-test', 'Its test'], ['ag-gold', 'Its gold'], ['ag-prompt', 'Its instructions'], ['ag-settings', 'Stage settings']]
        .map(([id, t]) => h('a', { href: `#${id}`, onclick: e => { e.preventDefault(); document.getElementById(id)?.scrollIntoView({ block: 'start' }); } }, t)))),
    h('div', { class: 'pane-b' },
      h('section', { class: 'ag-sec', id: 'ag-status' }, h('h2', {}, 'Its gate'),
        h('p', {}, a.gate_words, a.result ? ` The run below is from ${a.result.date}, on ${a.result.model}, over ${a.result.n != null ? plural(a.result.n, 'held-back page') : 'the held-back half'}.` : ''),
        a.result?.from_report ? h('p', { class: 'note' }, 'The per-page file of that run is missing, so the scores below come from its report.') : null,
        a.result?.error ? h('p', { class: 'note' }, `Could not score the stored run again: ${a.result.error}`) : null),
      h('section', { class: 'ag-sec' }, h('h2', {}, 'Pass marks'),
        aboutSec('agent-marks', 'Over all pages of its latest held-back run. A ', term('pass mark'), ' must also be met on every ', term('source'), ' with enough pages, so a bar can reach the tick and still be marked as not met. Totals only: the pages themselves are never shown here.'),
        h('div', { class: 'ag-marks-big' }, a.marks.length ? a.marks.map(m => markBar(m, true)) : h('p', { class: 'muted' }, 'No pass marks.'))),
      h('section', { class: 'ag-sec' }, h('h2', {}, 'What stands in the way'),
        a.gate_open ? h('p', { class: 'muted' }, 'Nothing: its gate is open.') : inTheWay(a.in_the_way) || h('p', { class: 'muted' }, 'Nothing listed.')),
      h('section', { class: 'ag-sec' }, h('h2', {}, 'Scores by site'), sites),
      controls(a, redraw),
      testSection(a, redraw, isCurrent),
      h('section', { class: 'ag-sec' }, h('h2', {}, 'Last runs'), runs),
      goldSection(a, o),
      h('section', { class: 'ag-sec', id: 'ag-prompt' }, h('h2', {}, 'Its instructions'),
        a.prompt ? [aboutSec('agent-prompt', 'The text the agent is given before every page (its prompt). Claude changes it when tuning, using mistakes on the tuning half only; each change is a code change with its test result. ', h('span', { class: 'mono' }, a.prompt.where)),
          h('details', { class: 'box' }, h('summary', {}, `Read the instructions (${a.prompt.lines} lines)`), h('pre', { class: 'ag-prompt' }, a.prompt.text))] : h('p', { class: 'muted' }, 'No instructions file.')),
      h('section', { class: 'ag-sec', id: 'ag-settings' }, h('h2', {}, 'Settings of its stage'),
        a.settings.length ? [aboutSec('agent-settings', `Values the ${a.stage?.title || ''} stage works with. They apply to every agent of the stage. The full list is on the `, h('a', { href: '#/rules' }, 'Rules screen'), '.'),
          h('div', { class: 'ag-tw' }, h('table', { class: 'tbl ag-set' }, h('thead', {}, h('tr', {}, h('th', {}, 'Setting'), h('th', {}, 'Now'), h('th', {}, 'What it means'))),
            h('tbody', {}, a.settings.map(x => h('tr', {}, h('td', { class: 'mono' }, x.name), h('td', {}, editable(x.key, x.value, x.default, x.overridden, redraw)), h('td', {}, x.meaning || h('span', { class: 'muted' }, 'no description in the code')))))))]
          : h('p', { class: 'muted' }, 'This stage has no setting a person can change. All settings are on the ', h('a', { href: '#/rules' }, 'Rules screen'), '.'))));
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
    const redraw = () => { const y = main.querySelector('.pane.center')?.scrollTop || 0; clear(main);
      render({ main, rest, query, isCurrent }).then(() => { const b = main.querySelector('.pane.center'); if (b) b.scrollTop = y; }); };
    main.append(nav(o, `a/${second}`), agentBody(a, o, redraw, isCurrent));
    setKeys([]);
    return;
  }
  if (first && QUEUE_NAMES[first]) {
    await renderQueue({ main, left: nav(o, first), queue: first, overview: o, query, isCurrent, redraw: () => { clear(main); render({ main, rest, query, isCurrent }); } });
    return;
  }
  const body = overviewBody(o);
  main.append(nav(o, 'overview'), body);
  modelSwitch({ onChange: () => { if (isCurrent()) { clear(main); render({ main, rest, query, isCurrent }); } } }).then(sw => {
    const at = body.querySelector('.ag-loop');
    if (sw && at && isCurrent()) at.before(h('section', { class: 'ag-sec' }, h('h2', {}, 'Who answers the agents'), sw));
  });
  const rows = [...main.querySelectorAll('.ag-ibr, .ag-row')];
  let sel = -1;
  const move = d => { if (!rows.length) return; sel = Math.max(0, Math.min(rows.length - 1, sel + d)); rows[sel].focus(); rows[sel].scrollIntoView({ block: 'nearest' }); };
  setKeys([[['j', 'k'], 'move', e => move(e.key === 'j' ? 1 : -1)], ['Enter', 'open', () => rows[sel]?.click()]]);
}


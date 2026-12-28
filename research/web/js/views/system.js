// System: how the whole app works, on the Mac and on AWS. Everything is read from the app
// itself (web.system, research/system_map.py); this file only draws it.
import { call } from '../api.js';
import { h, clear, chip, disclosure } from '../dom.js';
import { setQuery } from '../app.js';

const KINDS = [['person', 'You'], ['door', 'A way in'], ['app', 'The app'], ['data', 'Stored data'], ['model', 'The AI model'], ['outside', 'Other people\'s sites']];
const box = b => h('div', { class: `sy-box k-${b.kind}` }, h('b', {}, b.name), h('p', {}, b.does), b.made ? h('small', { class: 'mono' }, b.made) : null);
const boxes = list => h('div', { class: 'sy-row', style: { '--n': Math.min(list.length, 4) } }, list.map(box));
const steps = list => h('ol', { class: 'sy-steps' }, list.map(s => h('li', {}, h('b', {}, s.name), h('span', {}, s.does))));

function drawing(s) {
  return h('div', { class: 'sy-map', role: 'group', 'aria-label': `${s.title}: the parts, from you down to the data` }, s.rows.map(r => [
    r.arrow ? h('div', { class: 'sy-arrow' }, h('span', {}, r.arrow)) : null,
    r.frame ? h('div', { class: 'sy-frame' }, h('div', { class: 'sy-frame-h' }, h('b', {}, r.frame), r.made ? h('small', { class: 'mono' }, r.made) : null), boxes(r.boxes)) : boxes(r.boxes)]));
}

const table = (heads, rows, cls = '') => h('table', { class: `tbl rules-tbl ${cls}` }, h('thead', {}, h('tr', {}, heads.map(x => h('th', {}, x)))),
  h('tbody', {}, rows.map(cells => h('tr', {}, cells.map((c, i) => h('td', { dataset: { h: heads[i] } }, c))))));

export async function render({ main, query }) {
  const d = await call('web.system', {});
  main.className = 'l-wide';
  main.style.setProperty('--cols', 'minmax(0,1fr)');
  const nav = h('ul', { class: 'q', style: { padding: 0 } });
  const body = h('div', { class: 'pane-b sy' });
  const here = d.setups.find(s => s.id === d.here);
  const open = d.agents.filter(a => a.gate_open).length;
  main.append(h('aside', { class: 'pane side rules-nav' }, h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, 'On this page')), h('div', { class: 'pane-b' }, nav)),
    h('section', { class: 'pane center' }, h('div', { class: 'pane-h' }, h('h1', {}, 'How the system works'),
      h('p', { class: 'sy-lead' }, 'You name a climbing area. The app finds sources, reads them with AI agents, and builds one record per route. You make every decision that reaches a climber.'),
      h('p', { class: 'sy-now' }, `You are looking at the copy ${d.here === 'aws' ? 'online, on AWS' : 'on your Mac'}. Its agents run on: ${d.answers.label}. ${open} of ${d.agents.length} agents have passed their test${d.version ? ` · version ${d.version}` : ''}.`)), body));

  const section = (id, title, about, ...kids) => {
    const el = h('section', { class: 'rules-sec', id: `sy-${id}` }, h('h2', {}, title), about ? h('p', { class: 'sy-about' }, about) : null, ...kids);
    body.append(el);
    nav.append(h('li', {}, h('a', { class: 'qi one', href: '#/system', onclick: e => { e.preventDefault(); el.scrollIntoView({ block: 'start' }); } }, h('span', { class: 't' }, title))));
  };

  // 1. where it runs: one drawing at a time, the one you are on first
  { const shown = h('div'), seg = h('div', { class: 'seg sy-seg', role: 'group', 'aria-label': 'Which setup' });
    const show = id => { const s = d.setups.find(x => x.id === id) || here;
      for (const b of seg.children) b.setAttribute('aria-pressed', String(b.dataset.id === s.id));
      clear(shown).append(h('p', { class: 'sy-about' }, s.line), drawing(s)); };
    seg.append(...d.setups.map(s => h('button', { type: 'button', dataset: { id: s.id }, onclick: () => { setQuery({ on: s.id }, { push: false }); show(s.id); } }, s.title + (s.id === d.here ? ' (you are here)' : ''))));
    show(query?.on || d.here);
    section('where', 'Where it runs', 'The same program runs in two places. They never share data: what you do online does not appear on your Mac, and the other way round.',
      seg, shown, h('div', { class: 'sy-legend' }, KINDS.map(([k, t]) => h('span', { class: `k-${k}` }, t))),
      h('h3', {}, 'What is different'), table(['', 'On your Mac', 'Online, on AWS'], d.differences.map(x => [h('b', {}, x.what), x.mac, x.aws]), 'sy-diff')); }

  // 2. the stages
  section('stages', 'The nine stages', 'Every place goes through these in order. Code moves the data, agents read, you decide.',
    h('ol', { class: 'sy-stages' }, d.stages.map((s, i) => h('li', {}, h('div', { class: 'sy-st-n' }, String(i + 1)),
      h('div', { class: 'sy-st' }, h('h3', {}, s.title), h('dl', {},
        h('dt', {}, 'Code'), h('dd', {}, s.code),
        h('dt', {}, 'Agents'), h('dd', {}, s.agents.length ? s.agents.map(n => agentChip(d.agents.find(a => a.agent === n))) : h('span', { class: 'muted' }, 'none')),
        h('dt', {}, 'You'), h('dd', {}, s.you),
        h('dt', {}, 'Saves'), h('dd', { class: 'mono' }, s.writes)))))),
    h('p', { class: 'sy-key' }, chip('green', 's-captured'), ' has passed its test. ', chip('other', 'gate'), ' has not, on the service in use now: its stage asks you first and marks the output "ungated". The table below says why. ', `Not checked yet: ${d.unchecked.join(' and ')} run without that question.`));

  // 3. the agents
  section('agents', 'The agents', 'An agent is one small job given to the AI model, with its own instructions and its own test.',
    h('h3', {}, 'How a page is read'), steps(d.reading),
    h('h3', {}, 'How an agent earns its place'), steps(d.earning),
    h('h3', {}, `All ${d.agents.length} agents now`),
    table(['Agent', 'Stage', 'What it does', 'Model', 'Test'], d.agents.map(a => [h('a', { href: `#/agents/a/${encodeURIComponent(a.agent)}` }, a.agent),
      d.stages.find(s => s.id === a.stage)?.title || 'Helper', [a.does, a.together ? h('span', { class: 'muted' }, ' Shares one call with the other page readers.') : null], a.model,
      chip(a.test, a.gate_open ? 's-captured' : 'gate')])),
    h('h3', {}, 'What the test column means'), table(['Test', 'What it means'], d.test_states.map(s => [chip(s.name, s.name === 'passed' ? 's-captured' : 'gate'), s.means])),
    h('p', { class: 'sy-about' }, 'The supervisor is separate: the Ask button opens a chat with it. It can look at everything and change nothing.'));

  // 4. the data
  { const files = rows => table(['File or folder', 'What it holds', 'Written by'], rows.map(x => [h('span', { class: 'mono' }, x.name), x.holds, x.by]));
    section('data', 'The database', 'There is no database server. The database is a folder of plain files, mostly JSON, one for each thing. Every file made by a stage says which run made it and which pages it came from.',
      h('h3', {}, 'One place'), files(d.place_data), h('h3', {}, 'Shared by every place'), files(d.shared_data)); }

  // 5. the API
  { const groups = [...new Set(d.actions.map(a => a.stage))].sort();
    const only = d.actions.filter(a => a.person_only).length;
    section('api', 'The API', 'The screens, the terminal and other agents all use the same named actions. There is no other way to change anything.',
      h('h3', {}, 'What happens when you click'), steps(d.click),
      h('h3', {}, 'Addresses'), table(['Address', 'What it does'], d.endpoints.map(e => [h('span', { class: 'mono' }, e.name), e.does])),
      h('h3', {}, `All ${d.actions.length} actions`), h('p', { class: 'sy-about' }, `${only} of them only a person can call.`),
      groups.map(g => { const list = d.actions.filter(a => a.stage === g);
        return disclosure(`sy-api-${g}`, h('span', {}, h('b', {}, g), ` · ${list.length}`),
          table(['Action', 'What it does', 'Who'], list.map(a => [h('span', { class: 'mono' }, a.name), a.summary, a.person_only ? 'Only you' : 'You or an agent'])), { cls: 'sy-d' }); })); }
}

const agentChip = a => h('a', { class: `chip ${a.gate_open ? 's-captured' : 'gate'}`, href: `#/agents/a/${encodeURIComponent(a.agent)}`, title: `${a.does} Test: ${a.test}.` }, a.agent);

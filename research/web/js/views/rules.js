// Rules and settings: every rule and setting of the app on one screen, read live from the
// code and the config files (web.rules), so it cannot go stale. A person can change any
// plain setting and any agent's model or pass marks here, with a note (rules.set); every
// change is kept in a history and written into the log of each run started while active.
import { call } from '../api.js';
import { h, clear, chip, toast, about, aboutSec, disclosure } from '../dom.js';

const val = v => Array.isArray(v) ? v.join(', ') : v === true ? 'yes' : v === false ? 'no' : String(v);
const setChip = s => {
  const kind = s.split(':')[0];
  const cls = { 'per run': 's-found', file: 's-parked', code: '', fixed: 's-failed' }[kind] || '';
  return h('span', { class: `chip ${cls}`, title: s }, kind === 'per run' ? 'set per run' : kind === 'file' ? 'config file' : kind);
};

// what a person typed, as the type of the value in the code
const parse = (text, like) => {
  const t = text.trim();
  if (Array.isArray(like)) return t ? t.split(',').map(x => x.trim()).filter(Boolean).map(x => (like.length && typeof like[0] === 'number') ? Number(x) : x) : [];
  if (typeof like === 'boolean') { if (/^(yes|true|on|1)$/i.test(t)) return true; if (/^(no|false|off|0)$/i.test(t)) return false; throw new Error('type yes or no'); }
  if (typeof like === 'number') { const n = Number(t.replace(',', '.')); if (t === '' || Number.isNaN(n)) throw new Error('type a number'); return n; }
  return t;
};
// the "Now" cell of an editable value: the value, an edit control, and a reset when changed
export function editable(key, value, like, changed, redraw) {
  const box = h('div', { class: 'rules-edit' });
  const show = () => { clear(box); box.append(h('b', { class: 'mono rules-val' }, val(value)),
    changed ? h('span', { class: 'chip s-found', title: `in the code: ${val(like)}` }, 'changed') : null,
    h('button', { class: 'btn link', onclick: edit }, 'edit'),
    changed ? h('button', { class: 'btn link', onclick: async () => { try { await call('rules.reset', { key, note: 'reset from the Rules screen' }); toast(`${key} is back to the value in the code`); redraw(); } catch (e) { toast(e.message, true); } } }, 'reset') : null); };
  function edit() { clear(box);
    const inp = h('input', { class: 'inp', type: 'text', value: Array.isArray(value) ? value.join(', ') : val(value), 'aria-label': `new value for ${key}` });
    const note = h('input', { class: 'inp', type: 'text', placeholder: 'Why (the experiment)', 'aria-label': 'note' });
    const save = async () => { try { await call('rules.set', { key, value: parse(inp.value, like), note: note.value }); toast(`${key} changed`); redraw(); } catch (e) { toast(e.message, true); } };
    box.append(inp, note, h('div', { class: 'row', style: { gap: '6px' } }, h('button', { class: 'btn small primary', onclick: save }, 'Save'), h('button', { class: 'btn small', onclick: show }, 'Cancel')),
      h('div', { class: 'muted', style: { fontSize: '11.5px' } }, `in the code: ${val(like)}`)); inp.focus(); }
  show(); return box;
}

export async function render({ main, query }) {
  const redraw = () => { clear(main); render({ main, query }); };
  const r = await call('web.rules', {});
  main.className = 'l-wide';
  main.style.gridTemplateColumns = '248px minmax(0,1fr)';
  const side = h('aside', { class: 'pane side rules-nav' });
  const center = h('section', { class: 'pane center' });
  main.append(side, center);
  const filter = h('input', { class: 'inp', type: 'search', placeholder: 'Filter: a word or a name', style: { width: '100%' }, 'aria-label': 'Filter rules and settings' });
  const body = h('div', { class: 'pane-b rules' });
  center.append(h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, `Values are read live · ${Object.keys(r.overrides.active).length} changed from the code`),
    h('h1', {}, 'Rules and settings'),
    about('rules', 'Everything that decides how the app behaves. Use "edit" to change a value for an experiment: it needs a note, takes effect at once and is recorded on every run started while it is active. The rules that never bend are not settings and cannot be changed here.'),
    h('div', { style: { marginTop: '12px' } }, filter)), body);

  const blocks = [];   // {id, title, node, rows: [{node, text}]}
  let moved = null;
  const block = (id, title, about, node, rows) => { blocks.push({ id, title, node: h('section', { class: 'rules-sec', id: `rs-${id}` }, h('h2', {}, title), about ? aboutSec(`rules-${id}`, about) : null, node), rows }); };
  const table = (heads, rows) => {
    const trs = rows.map(r => ({ node: h('tr', {}, r.cells.map(c => h('td', {}, c))), text: r.text.toLowerCase() }));
    return { node: h('table', { class: 'tbl rules-tbl' }, h('thead', {}, h('tr', {}, heads.map(x => h('th', {}, x)))), h('tbody', {}, trs.map(t => t.node))), rows: trs };
  };

  // the proposed words and the test answers to judge moved to the Agents screen: one line here
  { const w = r.vocabulary?.waiting?.length || 0, t = r.disputes?.waiting || 0;
    moved = h('p', { class: 'note rules-moved' }, h('b', {}, 'Proposed words and test answers to judge are on the Agents screen. '),
      w || t ? `${w} word${w === 1 ? '' : 's'} and ${t} test answer${t === 1 ? '' : 's'} wait for you there. ` : 'Nothing waits for you there. ',
      h('a', { href: '#/agents' }, 'Open the Agents screen')); }

  // 1. hard rules
  { const t = table(['Rule', 'What it means', 'Where it is enforced'], r.hard_rules.map(x => ({
      cells: [h('b', {}, x.name), x.meaning, h('span', { class: 'mono rules-where' }, x.where)], text: `${x.name} ${x.meaning} ${x.where}` })));
    block('hard', 'Rules that never bend', 'Enforced in code. They are not settings and no parameter turns them off.', t.node, t.rows); }

  // 2. settings sections
  for (const s of r.sections) {
    if (!s.items.length) continue;
    const t = table(['Setting', 'Now', 'What it means', 'Changed', 'Where'], s.items.map(x => ({
      cells: [h('span', { class: 'mono' }, x.name), x.key ? editable(x.key, x.value, x.default, x.overridden, redraw) : h('b', { class: 'mono rules-val' }, val(x.value)), x.meaning || h('span', { class: 'muted' }, 'no description in the code'),
        [setChip(x.set), x.set.includes(':') ? h('div', { class: 'mono rules-where' }, x.set.split(':').slice(1).join(':').trim()) : null],
        h('span', { class: 'mono rules-where' }, x.where)],
      text: `${x.name} ${val(x.value)} ${x.meaning} ${x.set} ${x.where}` })));
    block(s.id, s.title, s.about, t.node, t.rows);
  }

  // 3. agents
  { const marks = m => Object.entries(m).map(([k, v]) => `${k} ≥ ${v}`).join(', ') || 'none set';
    const t = table(['Agent', 'Model', 'Pass marks', 'Its own eval rules', 'Gate', 'Where'], r.agents.map(a => ({
      cells: [h('b', {}, a.agent), editable(`agent:${a.agent}:model`, a.model || '', a.code_model || '', a.model !== a.code_model, redraw),
        h('div', {}, Object.entries(a.pass_marks).map(([k, v]) => h('div', { class: 'rules-mark' }, h('span', { class: 'mono' }, `${k} ≥ `),
          editable(`agent:${a.agent}:pass_marks.${k}`, v, a.code_pass_marks[k] ?? v, a.code_pass_marks[k] !== v, redraw)))),
        h('span', { class: 'mono rules-where' }, Object.entries(a.overrides).map(([k, v]) => `${k}: ${val(v)}`).join('; ') || 'the defaults above'),
        [chip(a.gate_open ? 'open' : 'closed', a.gate_open ? 's-captured' : 's-failed'), a.gate_open ? null : h('div', { class: 'muted', style: { fontSize: '11.5px' } }, a.gate_reason || '')],
        h('span', { class: 'mono rules-where' }, a.where)],
      text: `${a.agent} ${a.model} ${marks(a.pass_marks)} ${a.gate_reason || ''}` })));
    block('agents', 'Agents: pass marks and gates', 'An agent\'s stage runs only when its latest eval on held-back test cases met every pass mark. Pass marks live in each agent\'s agent.json.', t.node, t.rows); }

  // 4. who may do what
  { const p = r.permissions;
    const t = table(['Who', 'Actions'], [
      { cells: [h('b', {}, 'Only a person'), h('span', { class: 'mono rules-val' }, p.human_only.join(', '))], text: `only a person human ${p.human_only.join(' ')}` },
      { cells: ['A person or an agent', h('span', { class: 'mono rules-where' }, p.both.join(', '))], text: `agent ${p.both.join(' ')}` }]);
    block('who', 'Who may do what', `The table every action is checked against (${p.where}).`, t.node, t.rows); }

  // 5. site permissions
  { const s = r.sites;
    const cls = { allowed: 's-captured', ask_first: 's-found', blocked: 's-failed' };
    const t = table(['Site', 'Permission', 'Rights of what is captured', 'Basis'], s.sites.map(x => ({
      cells: [h('span', { class: 'mono' }, x.site), chip(x.status.replace('_', ' '), cls[x.status] || ''), x.rights || '', h('span', { class: 'muted' }, x.basis || '')],
      text: `${x.site} ${x.status} ${x.rights} ${x.basis}` })));
    block('sites', 'Site permissions', `${s.about || ''} Databases read by their own scrapers, never crawled: ${s.databases.join(', ')}. (${s.where})`, t.node, t.rows); }

  // 6. searches
  { const q = r.searches;
    const t = table(['Search template', 'Query', 'Notes'], q.templates.map(x => ({
      cells: [h('span', { class: 'mono' }, x.id), h('span', { class: 'mono rules-val' }, x.query), [x.notes, q.disabled.includes(x.id) ? chip('switched off', 's-failed') : null]],
      text: `${x.id} ${x.query} ${x.notes}` })).concat([{ cells: [h('span', { class: 'mono' }, 'site+crag'), h('span', { class: 'mono rules-val' }, q.site_search), 'the site crawl, when a site\'s own page list gives nothing'], text: `site crag ${q.site_search}` }]));
    block('searches', 'Search templates', `One search per template per route. Climbing words per language: ${Object.entries(q.languages).map(([k, v]) => `${k}: ${(v || []).join(', ')}`).join(' · ')}. Switched off: ${q.disabled.join(', ') || 'none'}. (${q.where})`, t.node, t.rows); }

  // 7. grades and heights: what the record can hold and which symbols the code recognises
  { const g = r.grades;
    const rows = g.parts.map(x => ({ cells: [chip('grade part', 'lang'), h('span', { class: 'mono' }, x.id), x.meaning, ''], text: `grade part ${x.id} ${x.meaning}` }))
      .concat(g.heights.map(x => ({ cells: [chip('height', 'lang'), h('span', { class: 'mono' }, x.id), x.meaning, ''], text: `height ${x.id} ${x.meaning}` })))
      .concat(g.scales.map(x => ({ cells: [chip('scale', 'lang'), h('span', { class: 'mono' }, x.id), x.example, h('span', { class: 'mono' }, x.parts.join(', '))], text: `scale ${x.id} ${x.example} ${x.parts.join(' ')}` })));
    const t = table(['Kind', 'Name', 'Meaning or example', 'Stored as part'], rows);
    block('grades', 'Grades and heights', `A grade keeps the passage as printed, then its parts; a height keeps its own name and is never the route length. The scales are the symbols the code recognises: a symbol can belong to several, and the code only refuses a part the catalogue rules out. (${g.where})`, t.node, t.rows); }

  // 8. what a person changed here
  { const hrows = r.overrides.history.map(x => ({ cells: [h('span', { class: 'mono' }, x.key), h('span', { class: 'mono' }, x.reset ? 'reset to the code' : `${val(x.old)} → ${val(x.new)}`), x.note || '', `${x.actor?.name || ''} · ${(x.at || '').slice(0, 16).replace('T', ' ')}`], text: `${x.key} ${x.note}` }));
    const t = table(['Setting', 'Change', 'Why', 'Who and when'], hrows);
    block('changes', 'Changes made on this screen', `${Object.keys(r.overrides.active).length} settings differ from the code now. Every change is kept here, newest first. (${r.overrides.where})`, hrows.length ? t.node : h('p', { class: 'muted' }, 'Nothing has been changed from the code.'), t.rows); }

  // 9. kinds of climbing and kinds of rock the code recognises
  { const g = r.grades;
    const rows = g.kinds.map(x => ({ cells: [chip(x.group, 'lang'), h('span', { class: 'mono' }, x.id), x.meaning, h('span', { class: 'rules-where' }, x.names.join(', '))], text: `${x.group} ${x.id} ${x.meaning} ${x.names.join(' ')}` }))
      .concat(Object.entries(g.protection_words).map(([k, v]) => ({ cells: [chip('protection, derived', 'lang'), h('span', { class: 'mono' }, k), k.startsWith('bring') ? 'named in the gear to carry: the route needs leader protection (trad). With protection in place as well: trad with some protection already there.' : k === 'in place' ? 'protection already on the route' : 'the page says so itself', h('span', { class: 'rules-where' }, v.join(', '))], text: `protection ${k} ${v.join(' ')}` })))
      .concat(g.rocks.map(x => ({ cells: [chip(x.proposed ? 'rock, proposed' : 'rock', 'lang'), h('span', { class: 'mono' }, x.id), '', h('span', { class: 'rules-where' }, x.names.join(', '))], text: `rock ${x.id} ${x.names.join(' ')}` })));
    const t = table(['', 'Name', 'What it is', 'Words that name it (English, French, Italian, German, Spanish)'], rows);
    block('kinds', 'Kinds of climbing and of rock', 'The record keeps the words a source uses. This catalogue says which kind those words name, using the codes of the project data dictionary (knowledge/data/taxonomy.md), so sites and languages can be compared. One pitch or several is a property of the route, not a kind. A kind is recognised from its word; the one derived value is how the route is protected, from the gear the page says to bring and the protection it says is in place, and it is always shown with the words it came from. (research/climbtypes.py)', t.node, t.rows); }

  // how values are changed
  const how = disclosure('rules-how', 'How a value is changed',
    h('div', { class: 'note' }, Object.entries(r.how_to_change).map(([k, v]) => h('div', {}, setChip(k), ' ', v))), { cls: 'about' });

  const nav = h('ul', { class: 'q', style: { padding: 0 } });
  side.append(h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, 'On this page')), h('div', { class: 'pane-b' }, nav, how));
  const count = h('p', { class: 'muted', style: { fontSize: '12px' } });
  body.append(moved, count, blocks.map(b => b.node));
  const draw = () => {
    const f = filter.value.trim().toLowerCase();
    clear(nav);
    let shown = 0, total = 0;
    for (const b of blocks) {
      let n = 0;
      for (const row of b.rows) { const ok = !f || row.text.includes(f); row.node.hidden = !ok; n += ok; total++; }
      b.node.hidden = n === 0;
      shown += n;
      if (n) nav.append(h('li', {}, h('a', { class: 'qi one', href: `#rs-${b.id}`, title: b.title, onclick: e => { e.preventDefault(); b.node.scrollIntoView({ block: 'start' }); } },
        h('span', { class: 't' }, b.title), h('span', { class: 'n' }, `${n}`))));
    }
    count.textContent = f ? `${shown} of ${total} rows match “${filter.value.trim()}”.` : `${total} rules and settings.`;
  };
  filter.addEventListener('input', draw);
  draw();
  // after layout has settled, or the heading ends up under the filter bar
  if (query?.at) setTimeout(() => document.getElementById(`rs-${query.at}`)?.scrollIntoView({ block: 'start' }), 150);
}

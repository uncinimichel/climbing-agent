// Rules and settings: every rule and setting of the app on one screen, read live from the
// code and the config files (web.rules), so it cannot go stale. Read only: each row says how
// that value is changed (per run in a start dialog, a config file, or the code).
import { call } from '../api.js';
import { h, clear, chip, ext } from '../dom.js';

const val = v => Array.isArray(v) ? v.join(', ') : v === true ? 'yes' : v === false ? 'no' : String(v);
const setChip = s => {
  const kind = s.split(':')[0];
  const cls = { 'per run': 's-found', file: 's-parked', code: '', fixed: 's-failed' }[kind] || '';
  return h('span', { class: `chip ${cls}`, title: s }, kind === 'per run' ? 'set per run' : kind === 'file' ? 'config file' : kind);
};

export async function render({ main }) {
  const r = await call('web.rules', {});
  main.className = 'l-wide';
  main.style.gridTemplateColumns = '248px minmax(0,1fr)';
  const side = h('aside', { class: 'pane side rules-nav' });
  const center = h('section', { class: 'pane center' });
  main.append(side, center);
  const filter = h('input', { class: 'inp', type: 'search', placeholder: 'Filter: a word or a name', style: { width: '100%' }, 'aria-label': 'Filter rules and settings' });
  const body = h('div', { class: 'pane-b rules' });
  center.append(h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Read only · values are read live from the code'),
    h('h1', {}, 'Rules and settings'),
    h('p', { class: 'muted', style: { margin: '4px 0 10px', fontSize: '13px' } },
      'Everything that decides how the app behaves. Each row shows the current value and how it is changed.'),
    filter), body);

  const blocks = [];   // {id, title, node, rows: [{node, text}]}
  const block = (id, title, about, node, rows) => { blocks.push({ id, title, node: h('section', { class: 'rules-sec', id: `rs-${id}` }, h('h2', {}, title), about ? h('p', { class: 'muted rules-about' }, about) : null, node), rows }); };
  const table = (heads, rows) => {
    const trs = rows.map(r => ({ node: h('tr', {}, r.cells.map(c => h('td', {}, c))), text: r.text.toLowerCase() }));
    return { node: h('table', { class: 'tbl rules-tbl' }, h('thead', {}, h('tr', {}, heads.map(x => h('th', {}, x)))), h('tbody', {}, trs.map(t => t.node))), rows: trs };
  };

  // 1. hard rules
  { const t = table(['Rule', 'What it means', 'Where it is enforced'], r.hard_rules.map(x => ({
      cells: [h('b', {}, x.name), x.meaning, h('span', { class: 'mono rules-where' }, x.where)], text: `${x.name} ${x.meaning} ${x.where}` })));
    block('hard', 'Rules that never bend', 'Enforced in code. They are not settings and no parameter turns them off.', t.node, t.rows); }

  // 2. settings sections
  for (const s of r.sections) {
    if (!s.items.length) continue;
    const t = table(['Setting', 'Now', 'What it means', 'Changed', 'Where'], s.items.map(x => ({
      cells: [h('span', { class: 'mono' }, x.name), h('b', { class: 'mono rules-val' }, val(x.value)), x.meaning || h('span', { class: 'muted' }, 'no description in the code'),
        [setChip(x.set), x.set.includes(':') ? h('div', { class: 'mono rules-where' }, x.set.split(':').slice(1).join(':').trim()) : null],
        h('span', { class: 'mono rules-where' }, x.where)],
      text: `${x.name} ${val(x.value)} ${x.meaning} ${x.set} ${x.where}` })));
    block(s.id, s.title, s.about, t.node, t.rows);
  }

  // 3. agents
  { const marks = m => Object.entries(m).map(([k, v]) => `${k} ≥ ${v}`).join(', ') || 'none set';
    const t = table(['Agent', 'Model', 'Pass marks', 'Its own eval rules', 'Gate', 'Where'], r.agents.map(a => ({
      cells: [h('b', {}, a.agent), h('span', { class: 'mono' }, a.model || '?'), h('span', { class: 'mono rules-val' }, marks(a.pass_marks)),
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

  // how values are changed
  const how = h('div', { class: 'note' }, h('b', {}, 'How a value is changed. '),
    Object.entries(r.how_to_change).map(([k, v]) => h('div', {}, setChip(k), ' ', v)));

  const nav = h('ul', { class: 'q', style: { padding: 0 } });
  side.append(h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, 'On this page')), h('div', { class: 'pane-b' }, nav, how));
  const count = h('p', { class: 'muted', style: { fontSize: '12px' } });
  body.append(count, blocks.map(b => b.node));
  const draw = () => {
    const f = filter.value.trim().toLowerCase();
    clear(nav);
    let shown = 0, total = 0;
    for (const b of blocks) {
      let n = 0;
      for (const row of b.rows) { const ok = !f || row.text.includes(f); row.node.hidden = !ok; n += ok; total++; }
      b.node.hidden = n === 0;
      shown += n;
      if (n) nav.append(h('li', {}, h('a', { class: 'qi', href: `#rs-${b.id}`, onclick: e => { e.preventDefault(); b.node.scrollIntoView({ block: 'start' }); } },
        h('span', { class: 't' }, b.title), h('span', { class: 'm' }, h('span', {}, `${n}`)))));
    }
    count.textContent = f ? `${shown} of ${total} rows match “${filter.value.trim()}”.` : `${total} rules and settings.`;
  };
  filter.addEventListener('input', draw);
  draw();
}

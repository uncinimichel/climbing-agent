// Match: proposed groups with score, reasons and members (source, name, grade, length,
// link to the capture). Confirm, reject, remove a member; map by hand below the threshold.
import { call } from '../api.js';
import { h, clear, chip, toast, confirmDlg, short, ext, about } from '../dom.js';
import { rail, setKeys, refresh, go, href, setQuery, setRest } from '../app.js';
import { startButton } from '../runs.js';
import { evidencePane } from '../evidence.js';

const ORDER = ['proposed', 'needs_recheck', 'needs_mapping', 'confirmed', 'manual', 'rejected', 'single'];
const LABEL = { proposed: 'Proposed', needs_recheck: 'Recheck: page changed', needs_mapping: 'Needs mapping', confirmed: 'Confirmed', manual: 'Mapped by hand', rejected: 'Rejected', single: 'Single source' };

export async function render({ rid, main, query, rest }) {
  const withLabels = r => r.groups.map(g => ({ ...g, labels: (r.labels || {})[g.id] }));
  let groups = withLabels(await call('match.list', { research_id: rid }));
  let tab = query.state || 'proposed';
  let selId = rest?.[0] || null;
  const recs = new Map();
  let allRecords = null;
  let mapping = null; // {gid, keys:Set}
  main.className = 'l-review';
  const center = h('section', { class: 'pane center' });
  const ev = evidencePane(rid, { emptyText: 'Pick a member’s capture to read the page it came from; the name quote is marked.' });
  const side = h('aside', { class: 'pane ev', style: { borderRight: 0 } }, ev.el);
  main.append(rail(tab === 'needs_mapping' ? 'records_to_map' : tab === 'needs_recheck' ? 'matches_to_recheck' : 'matches_to_confirm'), center, side);
  main.style.gridTemplateColumns = '248px minmax(0,1.35fr) minmax(320px,1fr)';

  async function loadRecs(keys) {
    const need = keys.filter(k => !recs.has(k));
    for (let i = 0; i < need.length; i += 400) {
      const r = await call('web.records', { research_id: rid, keys: need.slice(i, i + 400) });
      r.records.forEach(x => recs.set(x.key, x));
      r.missing.forEach(k => recs.set(k, { key: k, missing: true }));
    }
  }
  // what you are interested in: only changes what is listed, never what is matched or stored
  const want = { kind: '' };
  const codesOf = g => [...(g.labels?.kinds || []), ...(g.labels?.forms || [])];
  const interest = g => want.kind === '' ? true : want.kind === '-' ? !(g.labels?.kinds || []).length : codesOf(g).includes(want.kind);
  const inTab = () => groups.filter(g => g.state === tab && interest(g)).sort((a, b) => (b.score ?? 0) - (a.score ?? 0));

  async function draw() {
    const list = inTab();
    await loadRecs(list.slice(0, 120).flatMap(g => g.records));
    if (!list.find(g => g.id === selId)) selId = list[0]?.id || null;
    clear(center);
    const counts = Object.fromEntries(ORDER.map(s => [s, groups.filter(g => g.state === s).length]));
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, `Match · threshold ${groups.find(g => g.threshold)?.threshold ?? '?'}`),
        h('h1', {}, counts.proposed + counts.needs_mapping + counts.needs_recheck ? `${counts.proposed + counts.needs_mapping + counts.needs_recheck} groups to settle` : 'No groups to settle'),
        about('match', h('p', {}, 'Confirmed and hand-made groups go into the matching gold set. Watch for link-up pages folded into one route.'),
          h('p', {}, 'The kind is what the group\'s sources state; "kind not stated" lists the groups no source names a kind for.')),
        h('div', { class: 'hdr-actions' }, startButton(rid, 'match.run', 'Run matching…', () => go(href(rid, 'match'))), startButton(rid, 'normalise.run', 'Write drafts (normalise)…', () => go(href(rid, 'review'))))),
      h('div', { class: 'filters' }, ORDER.filter(s => counts[s] || s === tab).map(s => h('button', { class: 'fbtn', 'aria-pressed': String(s === tab), onclick: () => { tab = s; selId = null; mapping = null; setRest(rid, 'match', []); setQuery({ state: s }); draw(); } }, `${LABEL[s]} ${counts[s]}`))),
      h('div', { class: 'filters interest' }, h('span', { class: 'eyebrow' }, 'Show only'),
        h('select', { class: 'inp', 'aria-label': 'kind of climbing', onchange: e => { want.kind = e.target.value; selId = null; mapping = null; draw(); } },
          [['', 'any kind'], ...[...new Set(groups.flatMap(codesOf))].sort().map(k => [k, k]), ['-', 'kind not stated']].map(([v, t]) => h('option', { value: v, selected: want.kind === v }, t))),
        h('span', { class: 'muted', style: { fontSize: '12px' } }, `${list.length} shown in this tab.`)),
      h('div', { style: { height: '14px' } }));
    if (!list.length) center.append(h('div', { class: 'empty' }, h('b', {}, `No ${LABEL[tab].toLowerCase()} groups.`), 'Pick another tab.'));
    for (const g of list.slice(0, 120)) center.append(card(g));
    if (list.length > 120) center.append(h('p', { class: 'note', style: { margin: '0 22px 20px' } }, `Showing 120 of ${list.length}.`));
    center.querySelector('.grp.on')?.scrollIntoView({ block: 'nearest' });
    showEvidence();
  }

  function card(g) {
    const on = g.id === selId;
    const below = g.score != null && g.threshold != null && g.score < g.threshold;
    const members = g.records.map(k => recs.get(k) || { key: k });
    const name = members.find(m => m.name)?.name || g.id;
    const crag = members.find(m => m.crag)?.crag;
    const open = ['proposed', 'needs_mapping', 'needs_recheck'].includes(g.state);
    const isMapping = mapping && mapping.gid === g.id;
    const letter = i => String.fromCharCode(65 + i);
    return h('div', { class: `grp${on ? ' on' : ''}${below ? ' below' : ''}`, onclick: e => { if (selId !== g.id && !e.target.closest('button,input,a')) { selId = g.id; setRest(rid, 'match', [selId]); draw(); } } },
      h('div', { class: 'score' }, g.score != null ? [h('b', {}, g.score.toFixed(2)),
        h('div', { class: 'sb' }, h('i', { style: { width: `${g.score * 100}%` } }), g.threshold != null ? h('s', { style: { left: `${g.threshold * 100}%` }, title: `threshold ${g.threshold}` }) : null),
        h('small', {}, below ? `below ${g.threshold}` : 'score')] : h('small', {}, 'no score'),
        h('div', { class: `state-b ${g.state}`, style: { marginTop: '8px' } }, LABEL[g.state])),
      h('div', { style: { minWidth: 0 } },
        h('div', { class: 'row' }, h('h3', {}, name), crag ? h('span', { class: 'muted' }, crag) : null, h('span', { class: 'spacer' }),
          open && on && !isMapping ? [
            h('button', { class: 'btn small', onclick: () => reject(g) }, 'Reject', h('span', { class: 'k' }, 'r')),
            g.state === 'needs_mapping' || g.state === 'needs_recheck' ? h('button', { class: 'btn small', onclick: () => startMapping(g) }, 'Map by hand', h('span', { class: 'k' }, 'm')) : null,
            h('button', { class: 'btn small primary', onclick: () => confirmGroup(g) }, 'Confirm', h('span', { class: 'k' }, 'c'))] : null,
          g.decided_by ? h('span', { class: 'muted', style: { fontSize: '12px' } }, `by ${g.decided_by.name}`) : null),
        g.state === 'needs_recheck' ? h('div', { class: 'warnbox', style: { margin: '6px 0' } }, h('b', {}, 'You confirmed this group before, but a page in it was extracted again and the route changed. '), 'Check the members below and confirm it again, map it by hand, or reject it.') : null,
        on || g.reasons?.length < 3 ? h('ul', { class: 'reasons' }, (g.reasons || []).map(r => h('li', {}, r)))
          : h('p', { class: 'muted', style: { fontSize: '12.5px', margin: '6px 0' } }, short(g.reasons?.[0] || '', 180)),
        h('table', { class: 'tbl mem', style: { marginTop: '4px' } },
          h('thead', {}, h('tr', {}, isMapping ? h('th', {}, 'Keep') : null, h('th', {}, ''), h('th', {}, 'Source'), h('th', {}, 'Name'), h('th', {}, 'Grade'), h('th', { class: 'num' }, 'Length'), h('th', {}, ''))),
          h('tbody', {}, members.map((m, i) => h('tr', { class: 'click', onclick: e => { if (!e.target.closest('button,input,a')) { selId = g.id; showEvidence(m.key); } } },
            isMapping ? h('td', {}, h('input', { type: 'checkbox', class: 'cb', checked: mapping.keys.has(m.key), 'aria-label': `keep ${m.name || m.key}`, onchange: e => { e.target.checked ? mapping.keys.add(m.key) : mapping.keys.delete(m.key); } })) : null,
            h('td', { style: { width: '24px' } }, h('span', { class: 'lt' }, letter(i))),
            h('td', { style: { width: '24%' } }, m.source || '?', h('div', { class: 'row', style: { gap: '4px', marginTop: '2px' } }, m.language ? chip(m.language, 'lang') : null, m.gate === 'ungated' ? chip('ungated', 'gate') : null)),
            h('td', { style: { minWidth: '100px' } }, m.missing ? h('span', { class: 'muted' }, short(m.key, 60)) : m.name, m.link_up ? h('div', {}, chip('link-up', 's-failed')) : null),
            h('td', { title: m.grade || '', style: { width: '20%' } }, short(m.grade ?? '—', 26), m.grade_system ? h('div', { class: 'muted' }, m.grade_system) : null),
            h('td', { class: 'num', style: { whiteSpace: 'nowrap' } }, m.length_m != null ? `${m.length_m} m` : '—', m.pitch_count != null ? h('div', { class: 'muted' }, `${m.pitch_count} pitches`) : null),
            h('td', {}, h('div', { class: 'links' },
              m.capture ? h('button', { class: 'btn link', onclick: () => { selId = g.id; showEvidence(m.key); } }, 'capture') : null,
              m.source_url ? ext(m.source_url, 'page') : null,
              open && on && g.records.length > 2 && !isMapping ? [h('button', { class: 'btn link x', title: 'Remove this member: it is another route, or a link-up', 'aria-label': 'remove member', onclick: () => removeMember(g, m) }, '×')] : null)))))),
        isMapping ? mappingBox(g) : null));
  }

  function mappingBox(g) {
    const q = h('input', { class: 'inp', placeholder: 'Find another record by name or source…', style: { flex: 1 } });
    const results = h('div', {});
    const search = async () => {
      if (!allRecords) allRecords = (await call('web.records', { research_id: rid })).records;
      const s = q.value.trim().toLowerCase();
      clear(results);
      if (s.length < 2) return;
      allRecords.filter(r => !mapping.keys.has(r.key) && `${r.name} ${r.source} ${r.crag}`.toLowerCase().includes(s)).slice(0, 12).forEach(r => {
        recs.set(r.key, r);
        results.append(h('div', { class: 'row', style: { padding: '4px 0', borderTop: '1px solid var(--line)', fontSize: '12.5px' } },
          h('span', { style: { flex: 1 } }, r.name, h('span', { class: 'muted' }, ` · ${r.source} · ${r.crag || ''} · ${r.grade || ''}`)),
          h('button', { class: 'btn small', onclick: () => { mapping.keys.add(r.key); g.records = [...new Set([...g.records, r.key])]; draw(); } }, 'Add')));
      });
    };
    q.addEventListener('input', search);
    const reason = h('input', { class: 'inp', placeholder: 'Why (optional, goes into the gold set)', style: { flex: 1 } });
    return h('div', { class: 'box', style: { marginTop: '10px', background: 'var(--panel-2)' } },
      h('h2', {}, 'Map by hand'),
      h('p', { class: 'muted', style: { fontSize: '12.5px', margin: '4px 0 8px' } }, 'Tick the records that are this one route. Records you untick stand alone again.'),
      h('div', { class: 'row' }, q), results,
      h('div', { class: 'row', style: { marginTop: '10px' } }, reason,
        h('button', { class: 'btn', onclick: () => { mapping = null; draw(); } }, 'Cancel'),
        h('button', { class: 'btn primary', onclick: async () => {
          const keys = [...mapping.keys];
          if (keys.length < 2) { toast('A mapping needs at least two records.', true); return; }
          try {
            await call('match.map', { research_id: rid, records: keys, replaces: g.id, ...(reason.value.trim() ? { reason: reason.value.trim() } : {}) });
            toast(`Mapped ${keys.length} records as one route.`); mapping = null; await reload();
          } catch (e) { toast(e.message, true); }
        } }, 'Save mapping')));
  }

  function startMapping(g) { mapping = { gid: g.id, keys: new Set(g.records) }; draw(); }

  async function reload() {
    groups = withLabels(await call('match.list', { research_id: rid }));
    await refresh(); await draw();
  }
  async function confirmGroup(g) {
    try { await call('match.confirm', { research_id: rid, group_id: g.id }); toast(`Confirmed: ${recs.get(g.records[0])?.name || g.id}`); await reload(); }
    catch (e) { toast(e.message, true); }
  }
  async function askReason(title, body) {
    const inp = h('input', { class: 'inp', style: { width: '100%' }, placeholder: 'Reason (optional)' });
    const ok = await confirmDlg(title, h('div', {}, h('p', {}, body), inp), 'Reject');
    return ok ? { reason: inp.value.trim() } : null;
  }
  async function reject(g) {
    const r = await askReason('Reject this group?', 'Every member stands alone again. The decision goes into the matching gold set.');
    if (!r) return;
    try { await call('match.reject', { research_id: rid, group_id: g.id, ...(r.reason ? { reason: r.reason } : {}) }); toast('Rejected the group.'); await reload(); }
    catch (e) { toast(e.message, true); }
  }
  async function removeMember(g, m) {
    const r = await askReason(`Remove “${m.name || m.key}”?`, 'It stands alone; what remains goes back as a proposal to confirm.');
    if (!r) return;
    try { await call('match.reject', { research_id: rid, group_id: g.id, remove: m.key, ...(r.reason ? { reason: r.reason } : {}) }); toast('Removed the member.'); await reload(); }
    catch (e) { toast(e.message, true); }
  }

  function showEvidence(memberKey) {
    const g = groups.find(x => x.id === selId);
    if (!g) { ev.setTabs([]); return; }
    const members = g.records.map(k => recs.get(k)).filter(m => m && m.capture);
    const tabs = [];
    for (const m of members) {
      const t = tabs.find(x => x.key === m.capture);
      if (t) { t.quotes.push(m.name_quote || m.name); continue; }
      tabs.push({ key: m.capture, label: m.source, lang: m.language, quotes: [m.name_quote || m.name] });
    }
    ev.setTabs(tabs);
    const m = recs.get(memberKey) || members[0];
    if (m?.capture) ev.open(m.capture, m.name_quote || m.name);
  }

  await draw();
  const move = d => { const l = inTab(); const i = l.findIndex(g => g.id === selId); selId = l[Math.max(0, Math.min(l.length - 1, i + d))]?.id; mapping = null; setRest(rid, 'match', [selId]); draw(); };
  const sel = () => groups.find(g => g.id === selId);
  setKeys([
    [['j', 'k'], 'group', e => move(e.key === 'j' ? 1 : -1)],
    ['c', 'confirm', () => sel() && confirmGroup(sel())],
    ['r', 'reject', () => sel() && reject(sel())],
    ['m', 'map by hand', () => ['needs_mapping', 'needs_recheck'].includes(sel()?.state) && startMapping(sel())],
  ]);
}

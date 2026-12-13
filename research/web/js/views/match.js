// Match: proposed groups with score, reasons and members (source, name, grade, length,
// link to the capture). Confirm, reject, remove a member; map by hand below the threshold.
// Drawn in the shared frame (js/shell.js): the groups in the middle, the page a member came
// from beside, Confirm / Map by hand / Reject in the action bar. The states are the tags.
import { call } from '../api.js';
import { h, clear, chip, toast, confirmDlg, short, ext, about } from '../dom.js';
import { refresh, go, href, setQuery, setRest } from '../app.js';
import { frame, stepLink } from '../shell.js';
import { startStage } from '../runs.js';
import { evidencePane } from '../evidence.js';

const ORDER = ['proposed', 'needs_recheck', 'needs_mapping', 'confirmed', 'manual', 'rejected', 'single'];
const STEP = { proposed: 'matches_to_confirm', needs_mapping: 'records_to_map', needs_recheck: 'matches_to_recheck' };
const OPEN = ['proposed', 'needs_mapping', 'needs_recheck'];
const ASK = {
  proposed: 'Are these records the same route? Read the names, grades and lengths; open a capture to see the page.',
  needs_mapping: 'The score is below the threshold, so nothing is assumed. Are these the same route? Confirm, map by hand, or reject.',
  needs_recheck: 'Are these still the same route? Confirm again, map by hand, or reject.',
};
const LABEL = { proposed: 'Proposed', needs_recheck: 'Recheck: page changed', needs_mapping: 'Needs mapping', confirmed: 'Confirmed', manual: 'Mapped by hand', rejected: 'Rejected', single: 'Single source' };

export async function render({ rid, main, query, rest }) {
  let tab = ORDER.includes(query.state) ? query.state : 'proposed';
  const f = frame(main, { kind: STEP[tab] || 'matches_to_confirm', eyebrow: 'Match', title: 'Groups to settle', wide: true });
  const center = f.work;
  const withLabels = r => r.groups.map(g => ({ ...g, labels: (r.labels || {})[g.id] }));
  let groups = withLabels(await call('match.list', { research_id: rid }));
  let selId = rest?.[0] || null;
  const recs = new Map();
  let allRecords = null;
  let mapping = null; // {gid, keys:Set}
  let busy = false, reasonEl = null;
  const ev = evidencePane(rid, { emptyText: 'Pick a member’s capture to read the page it came from; the name quote is marked.' });
  f.side.classList.add('ev');
  f.setBeside(ev.el, 'evidence');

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

  const shownList = () => inTab().slice(0, 120);
  async function draw() {
    const all = inTab(), list = all.slice(0, 120);
    await loadRecs(list.flatMap(g => g.records));
    if (!list.find(g => g.id === selId)) selId = list[0]?.id || null;
    const y = center.scrollTop;
    clear(center);
    const counts = Object.fromEntries(ORDER.map(s => [s, groups.filter(g => g.state === s).length]));
    const waiting = counts.proposed + counts.needs_mapping + counts.needs_recheck;
    f.setCount({ text: waiting ? `${waiting} to settle` : 'nothing to settle' });
    f.setAsk(ASK[tab] || 'Nothing is asked of you here.');
    // the one warning: these were confirmed before and a page under them changed
    if (tab === 'needs_recheck' && all.length) f.setWarning(h('b', {}, 'You confirmed these groups before, but a page in each was extracted again and the route changed. '), 'Nothing is carried over: check the members and decide again.');
    else f.setWarning();
    f.setTags(ORDER.filter(s => counts[s] || s === tab).map(s => ({ id: s, label: LABEL[s], n: counts[s] })), tab,
      id => { if (!id || id === tab) return; tab = id; selId = null; mapping = null; setRest(rid, 'match', []); setQuery({ state: id }); center.scrollTop = 0; draw(); });
    f.setMenu([
      { label: 'Run matching…', fn: () => startStage(rid, 'match.run', { onDone: () => go(href(rid, 'match')) }) },
      { label: 'Write drafts (normalise)…', fn: () => startStage(rid, 'normalise.run', { onDone: () => go(href(rid, 'review')) }) },
    ]);
    center.append(h('div', { class: 'fr-find' }, h('label', { class: 'row' }, 'Kind of climbing ',
      h('select', { class: 'inp', 'aria-label': 'kind of climbing', onchange: e => { want.kind = e.target.value; selId = null; mapping = null; draw(); } },
        [['', 'any kind'], ...[...new Set(groups.flatMap(codesOf))].sort().map(k => [k, k]), ['-', 'kind not stated']].map(([v, t]) => h('option', { value: v, selected: want.kind === v }, t)))),
      h('span', { class: 'muted', style: { fontSize: '12px' } }, `${all.length} shown.`)));
    if (!list.length) center.append(h('div', { class: 'empty' }, h('b', {}, `No ${LABEL[tab].toLowerCase()} groups.`), 'Pick another state above.'));
    for (const g of list) center.append(card(g));
    if (all.length > 120) center.append(h('p', { class: 'note', style: { margin: '0 22px 20px' } }, `Showing 120 of ${all.length}.`));
    center.append(h('div', { class: 'fr-list-foot' }, about('match', h('p', {}, `Groups scoring under ${groups.find(g => g.threshold)?.threshold ?? 'the threshold'} are never joined for you. Confirmed and hand-made groups go into the matching gold set. Watch for link-up pages folded into one route.`),
      h('p', {}, 'The kind is what the group\'s sources state; "kind not stated" lists the groups no source names a kind for.'))));
    center.scrollTop = y;
    center.querySelector('.grp.on')?.scrollIntoView({ block: 'nearest' });
    drawPicked();
    showEvidence();
  }

  // Picking another group draws those two cards again and nothing else: the list keeps its place.
  function select(id, memberKey = null) {
    if (id === selId) { if (memberKey) showEvidence(memberKey); return; }
    const old = selId;
    selId = id; mapping = null; setRest(rid, 'match', [selId]);
    for (const gid of [old, id]) {
      const g = groups.find(x => x.id === gid), el = gid ? center.querySelector(`.grp[data-id="${CSS.escape(gid)}"]`) : null;
      if (g && el) el.replaceWith(card(g));
    }
    drawPicked();
    showEvidence(memberKey);
  }

  // the position, the question's answers and the keys follow the picked group
  function drawPicked() {
    const list = shownList(), i = list.findIndex(g => g.id === selId), g = list[i];
    const kind = STEP[tab] || 'matches_to_confirm';
    const before = stepLink(rid, kind, -1), after = stepLink(rid, kind, 1);
    const to = d => () => { select(list[i + d].id); center.querySelector('.grp.on')?.scrollIntoView({ block: 'nearest' }); };
    f.setNav({
      pos: list.length && i >= 0 ? `${i + 1} / ${list.length}` : '',
      prev: i > 0 ? to(-1) : null, next: i >= 0 && i < list.length - 1 ? to(1) : null,
      prevStep: before && { name: before.name, go: () => go(before.hash) },
      nextStep: after && { name: after.name, go: () => go(after.hash) },
    });
    reasonEl = null;
    if (!g || !OPEN.includes(g.state)) { f.setActions([], g ? `This group is ${LABEL[g.state].toLowerCase()}${g.decided_by ? ` by ${g.decided_by.name}` : ''}.` : null); return; }
    if (mapping && mapping.gid === g.id) {
      reasonEl = h('input', { class: 'inp', placeholder: 'Why (optional, goes into the gold set)', 'aria-label': 'Reason' });
      f.setActions([
        { label: 'Save mapping', tone: 'primary', fn: () => saveMapping(g) },
        { label: 'Cancel', fn: () => { mapping = null; redraw(g); } },
      ], h('div', { class: 'fr-act-form' }, h('span', { class: 'muted' }, 'Tick the records that are this one route, then save.'), reasonEl));
      return;
    }
    const byHand = g.state === 'needs_mapping' || g.state === 'needs_recheck';
    f.setActions([
      { label: 'Confirm', key: 'a', hint: 'confirm', tone: 'primary', fn: () => confirmGroup(g) },
      byHand ? { label: 'Map by hand', key: 's', hint: 'map by hand', fn: () => startMapping(g) } : null,
      { label: 'Reject…', key: 'x', hint: 'reject', tone: 'danger', fn: () => reject(g) },
    ]);
  }
  function redraw(g) {
    const el = center.querySelector(`.grp[data-id="${CSS.escape(g.id)}"]`);
    if (el) el.replaceWith(card(g));
    drawPicked();
  }

  function card(g) {
    const on = g.id === selId;
    const below = g.score != null && g.threshold != null && g.score < g.threshold;
    const members = g.records.map(k => recs.get(k) || { key: k });
    const name = members.find(m => m.name)?.name || g.id;
    const crag = members.find(m => m.crag)?.crag;
    const open = OPEN.includes(g.state);
    const isMapping = mapping && mapping.gid === g.id;
    const letter = i => String.fromCharCode(65 + i);
    return h('div', { class: `grp${on ? ' on' : ''}${below ? ' below' : ''}`, dataset: { id: g.id }, onclick: e => { if (selId !== g.id && !e.target.closest('button,input,a')) select(g.id); } },
      h('div', { class: 'score' }, g.score != null ? [h('b', {}, g.score.toFixed(2)),
        h('div', { class: 'sb' }, h('i', { style: { width: `${g.score * 100}%` } }), g.threshold != null ? h('s', { style: { left: `${g.threshold * 100}%` }, title: `threshold ${g.threshold}` }) : null),
        h('small', {}, below ? `below ${g.threshold}` : 'score')] : h('small', {}, 'no score'),
        h('div', { class: `state-b ${g.state}`, style: { marginTop: '8px' } }, LABEL[g.state])),
      h('div', { style: { minWidth: 0 } },
        h('div', { class: 'row' }, h('h3', {}, name), crag ? h('span', { class: 'muted' }, crag) : null, h('span', { class: 'spacer' }),
          g.decided_by ? h('span', { class: 'muted', style: { fontSize: '12px' } }, `by ${g.decided_by.name}`) : null),
        on || g.reasons?.length < 3 ? h('ul', { class: 'reasons' }, (g.reasons || []).map(r => h('li', {}, r)))
          : h('p', { class: 'muted', style: { fontSize: '12.5px', margin: '6px 0' } }, short(g.reasons?.[0] || '', 180)),
        h('table', { class: 'tbl mem', style: { marginTop: '4px' } },
          h('thead', {}, h('tr', {}, isMapping ? h('th', {}, 'Keep') : null, h('th', {}, ''), h('th', {}, 'Source'), h('th', {}, 'Name'), h('th', {}, 'Grade'), h('th', { class: 'num' }, 'Length'), h('th', {}, ''))),
          h('tbody', {}, members.map((m, i) => h('tr', { class: 'click', onclick: e => { if (!e.target.closest('button,input,a')) { e.stopPropagation(); select(g.id, m.key); } } },
            isMapping ? h('td', {}, h('input', { type: 'checkbox', class: 'cb', checked: mapping.keys.has(m.key), 'aria-label': `keep ${m.name || m.key}`, onchange: e => { e.target.checked ? mapping.keys.add(m.key) : mapping.keys.delete(m.key); } })) : null,
            h('td', { style: { width: '24px' } }, h('span', { class: 'lt' }, letter(i))),
            h('td', { style: { width: '24%' } }, m.source || '?', h('div', { class: 'row', style: { gap: '4px', marginTop: '2px' } }, m.language ? chip(m.language, 'lang') : null, m.gate === 'ungated' ? chip('ungated', 'gate') : null)),
            h('td', { style: { minWidth: '100px' } }, m.missing ? h('span', { class: 'muted' }, short(m.key, 60)) : m.name, m.link_up ? h('div', {}, chip('link-up', 's-failed')) : null),
            h('td', { title: m.grade || '', style: { width: '20%' } }, short(m.grade ?? '—', 26), m.grade_system ? h('div', { class: 'muted' }, m.grade_system) : null,
              (m.grade_other_scales || []).map(o => h('div', { class: 'muted', dataset: { otherScale: o.symbol }, style: { color: 'var(--conf)' }, title: `The record names ${m.grade_system}. ${o.symbol} could be: ${o.could_be.join('; or ')}` },
                `${o.symbol} could be: ${o.could_be.map(c => c.split(':')[0]).join(', or ')}`))),
            h('td', { class: 'num', style: { whiteSpace: 'nowrap' } }, m.length_m != null ? `${m.length_m} m` : '—', m.pitch_count != null ? h('div', { class: 'muted' }, `${m.pitch_count} pitches`) : null),
            h('td', {}, h('div', { class: 'links' },
              m.capture ? h('button', { class: 'btn link', onclick: () => select(g.id, m.key) }, 'capture') : null,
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
          h('button', { class: 'btn small', onclick: () => { mapping.keys.add(r.key); g.records = [...new Set([...g.records, r.key])]; redraw(g); } }, 'Add')));
      });
    };
    q.addEventListener('input', search);
    return h('div', { class: 'box', style: { marginTop: '10px', background: 'var(--panel-2)' } },
      h('h2', {}, 'Map by hand'),
      h('p', { class: 'muted', style: { fontSize: '12.5px', margin: '4px 0 8px' } }, 'Tick the records that are this one route. Records you untick stand alone again. Save or cancel below.'),
      h('div', { class: 'row' }, q), results);
  }
  async function saveMapping(g) {
    if (busy) return;
    const keys = [...mapping.keys], reason = reasonEl ? reasonEl.value.trim() : '';
    if (keys.length < 2) { toast('A mapping needs at least two records.', true); return; }
    busy = true; f.setBusy(true);
    try {
      await call('match.map', { research_id: rid, records: keys, replaces: g.id, ...(reason ? { reason } : {}) });
      toast(`Mapped ${keys.length} records as one route.`); mapping = null; await reload();
    } catch (e) { toast(e.message, true); f.setBusy(false); }
    busy = false;
  }

  function startMapping(g) { mapping = { gid: g.id, keys: new Set(g.records) }; redraw(g); }

  // after a decision: the group left this list, so go to the one that came after it
  async function reload() {
    const list = shownList(), at = list.findIndex(g => g.id === selId), next = list[at + 1]?.id || list[at - 1]?.id || null;
    groups = withLabels(await call('match.list', { research_id: rid }));
    if (!inTab().some(g => g.id === selId)) selId = next;
    refresh();   // the strip and the left list catch up behind; the next group does not wait for them
    await draw();
  }
  async function decide(name, params, msg) {
    if (busy) return;
    busy = true; f.setBusy(true);
    try { await call(name, { research_id: rid, ...params }); toast(msg); await reload(); }
    catch (e) { toast(e.message, true); f.setBusy(false); }
    busy = false;
  }
  const confirmGroup = g => decide('match.confirm', { group_id: g.id }, `Confirmed: ${recs.get(g.records[0])?.name || g.id}`);
  async function askReason(title, body) {
    const inp = h('input', { class: 'inp', style: { width: '100%' }, placeholder: 'Reason (optional)' });
    const ok = await confirmDlg(title, h('div', {}, h('p', {}, body), inp), 'Reject');
    return ok ? { reason: inp.value.trim() } : null;
  }
  async function reject(g) {
    const r = await askReason('Reject this group?', 'Every member stands alone again. The decision goes into the matching gold set.');
    if (r) await decide('match.reject', { group_id: g.id, ...(r.reason ? { reason: r.reason } : {}) }, 'Rejected the group.');
  }
  async function removeMember(g, m) {
    const r = await askReason(`Remove “${m.name || m.key}”?`, 'It stands alone; what remains goes back as a proposal to confirm.');
    if (r) await decide('match.reject', { group_id: g.id, remove: m.key, ...(r.reason ? { reason: r.reason } : {}) }, 'Removed the member.');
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
}

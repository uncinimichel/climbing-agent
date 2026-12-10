// Names: the other names a route goes by and routes missing from the list, each proposed
// with the pages that write it. A person accepts or rejects; nothing changes on its own.
import { call } from '../api.js';
import { h, clear, chip, toast, ext, short, confirmDlg, ago } from '../dom.js';
import { rail, refresh, setKeys, setQuery } from '../app.js';

const SHOWS = ['waiting', 'accepted', 'rejected', 'all'];
const KINDS = [['other_name', 'Other names of listed routes'], ['new_route', 'Routes not in the list']];
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

export async function render(ctx) {
  const { rid, main, query } = ctx;
  main.className = 'l-wide';
  const center = h('section', { class: 'pane center' });
  main.append(rail('names_to_decide'), center);
  let doc = await call('names.list', { research_id: rid });
  let show = SHOWS.includes(query.show) ? query.show : 'waiting';
  let selId = query.sel || null;
  let busy = false, searching = false, noteText = '', noteInput = null;

  const state = p => (p.decision ? (p.decision.decision === 'accept' ? 'accepted' : 'rejected') : 'waiting');
  const sites = p => (p.sites || []).length;

  // every proposal in the order it is shown: crag, then kind, then the most sites first
  function ordered(list) {
    const crags = [...new Set(list.map(p => p.crag || ''))].sort((a, b) => a.localeCompare(b));
    const out = [];
    for (const c of crags) for (const [k] of KINDS) {
      out.push(...list.filter(p => (p.crag || '') === c && p.kind === k)
        .sort((a, b) => sites(b) - sites(a) || (a.route || '').localeCompare(b.route || '') || a.name.localeCompare(b.name)));
    }
    return out;
  }
  const visible = () => ordered(doc.proposals.filter(p => show === 'all' || state(p) === show));
  const syncSel = () => setQuery({ sel: selId }, { push: false });

  function select(id, { focusNote = false } = {}) {
    if (id !== selId) noteText = '';
    selId = id; syncSel(); draw();
    if (focusNote) noteInput?.focus();
  }

  async function decide(p, decision, note) {
    if (busy) return;
    busy = true;
    const before = visible(), i = before.findIndex(x => x.id === p.id);
    const full = ordered(doc.proposals), at = full.findIndex(x => x.id === p.id);
    try {
      const params = { research_id: rid, id: p.id, decision };
      if (note && note.trim()) params.note = note.trim();
      await call('names.decide', params);
      toast(`${decision === 'accept' ? 'Accepted' : 'Rejected'}: ${p.name}`);
      doc = await call('names.list', { research_id: rid });
      await refresh();
      noteText = '';
      const vis = visible(), ids = new Set(vis.map(x => x.id));
      const nowFull = ordered(doc.proposals);
      const next = [...nowFull.slice(at + 1), ...nowFull.slice(0, at + 1)].find(x => !x.decision && x.id !== p.id && ids.has(x.id));
      selId = next ? next.id : (ids.has(p.id) ? p.id : (vis[Math.min(Math.max(i, 0), vis.length - 1)] || {}).id || null);
      syncSel();
    } catch (e) {
      // a call from an agent is refused for a permission reason: say so as it is
      toast(e.message, true);
    } finally { busy = false; draw(); }
  }

  async function searchAgain() {
    if (searching) return;
    const ok = await confirmDlg('Search the place again',
      h('div', {}, h('p', {}, 'This runs web searches for this place, about ten searches, and reads the pages they return. The searches cost a little money.'),
        h('p', { class: 'muted' }, 'The proposals below are replaced by the new ones. Decisions you already made are kept for names that come back.')),
      'Search the place');
    if (!ok) return;
    searching = true; draw();
    try {
      const r = await call('names.propose', { research_id: rid });
      toast(`Found ${plural(r.other_names, 'other name')} and ${plural(r.new_routes, 'missing route')} from ${plural(r.pages, 'page')}.`);
      (r.notes || []).forEach(n => toast(n, true));
      doc = await call('names.list', { research_id: rid });
      await refresh();
      if (!visible().some(x => x.id === selId)) { selId = visible()[0]?.id || null; syncSel(); }
    } catch (e) { toast(e.message, true); }
    searching = false; draw();
  }

  function row(p) {
    const sel = p.id === selId, warn = (p.also_names || []).length > 0, close = p.close_to || [];
    const HOW = { same_words: 'the same words', spelling: 'one or two letters apart', ending: 'only the ending differs', this_is_part_of_listed: 'this name is part of that one', listed_is_part_of_this: 'that name is part of this one' };
    const d = p.decision;
    const accept = () => decide(p, 'accept', sel ? (noteInput ? noteInput.value : noteText) : '');
    const reject = () => decide(p, 'reject', sel ? (noteInput ? noteInput.value : noteText) : '');
    let input = null;
    if (sel) {
      input = h('input', { class: 'inp n-note', type: 'text', placeholder: 'A note with the decision (optional)', maxlength: 300, value: noteText, 'aria-label': 'Note with the decision',
        oninput: e => { noteText = e.target.value; } });
      noteInput = input;
    }
    return h('div', { class: 'name-row' + (d ? ' decided' : '') + (sel ? ' sel' : ''), dataset: { id: p.id }, onclick: () => { if (!sel) select(p.id); } },
      h('div', { class: 'n-h' },
        h('b', {}, p.name),
        p.kind === 'other_name' ? h('span', { class: 'muted' }, ' is another name of ') : h('span', { class: 'muted' }, ' is a route not in the list, on '),
        h('b', {}, p.kind === 'other_name' ? p.route : p.crag),
        chip(plural(sites(p), 'site'), sites(p) > 1 ? 'allowed' : ''),
        warn ? chip('same words name another route', 'blocked') : null,
        close.length ? chip('close to a listed route', 'ask_first') : null,
        p.kind_on_page ? chip('page says: ' + p.kind_on_page, '') : null,
        d ? chip(d.decision === 'accept' ? 'accepted' : 'rejected', d.decision === 'accept' ? 'allowed' : 'blocked') : null),
      p.written_as && p.written_as.length > 1 ? h('div', { class: 'muted n-sub' }, 'also written: ' + p.written_as.slice(1).join(' · ')) : null,
      d ? h('div', { class: 'muted n-sub' }, `${d.decision === 'accept' ? 'Accepted' : 'Rejected'} by ${d.by || 'someone'} ${ago(d.at)}${d.note ? ': ' + d.note : ''}`) : null,
      h('ul', { class: 'n-ev' }, (p.evidence || []).map(e => h('li', {}, ext(e.url, short(e.title || e.url, 90)), ' ', h('span', { class: 'muted' }, short(e.match || e.snippet || '', 150)),
        e.match === '' ? h('span', { class: 'n-nomatch' }, ' the name is not in the line shown: open the page') : null))),
      close.length ? h('div', { class: 'n-warn', role: 'alert' },
        h('b', {}, p.kind === 'new_route' ? 'It may already be in the list under another spelling: ' : 'Close to another listed route: '),
        close.map((c, i) => [i ? ' · ' : '', c.name, h('span', { class: 'muted' }, ` (${HOW[c.how] || c.how})`)]),
        p.kind === 'new_route' ? h('div', {}, 'If it is the same route, reject this and the list keeps one entry; accept only if the pages show two different routes.') : null) : null,
      warn ? h('div', { class: 'n-warn strong', role: 'alert' },
        h('b', {}, 'Careful: the same words name another route here. '), p.also_names.join(' · '),
        h('div', {}, 'Accept only if the pages above are about this route and not that one.')) : null,
      sel ? h('div', { class: 'n-note' }, input) : null,
      h('div', { class: 'row wrap' },
        h('button', { class: warn ? 'btn n-accept-warn' : 'btn primary', disabled: busy || null, onclick: e => { e.stopPropagation(); accept(); } },
          warn ? 'Accept anyway: it is not that route' : p.kind === 'other_name' ? 'Accept: search under this name too' : 'Accept: it is a route here', sel ? h('span', { class: 'k' }, 'a') : null),
        h('button', { class: 'btn danger', disabled: busy || null, onclick: e => { e.stopPropagation(); reject(); } }, 'Reject', sel ? h('span', { class: 'k' }, 'x') : null)));
  }

  function draw() {
    const top = center.scrollTop;
    clear(center); noteInput = null;
    const all = doc.proposals, vis = visible();
    if (!vis.some(p => p.id === selId)) selId = vis[0]?.id || null;
    const n = { waiting: 0, accepted: 0, rejected: 0 };
    all.forEach(p => { n[state(p)]++; });
    const decided = n.accepted + n.rejected;
    const fb = (label, val) => h('button', { class: 'fbtn', 'aria-pressed': String(show === val), onclick: () => { show = val; setQuery({ show: val === 'waiting' ? null : val }, { push: true }); draw(); } }, label);
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Route list · names'), h('h1', {}, all.length ? `${n.waiting} to decide` : 'Other names and missing routes'),
        all.length ? h('div', { class: 'n-progress' }, h('b', {}, `${decided} decided of ${all.length}`), ` · ${n.accepted} accepted · ${n.rejected} rejected`,
          h('span', { class: 'n-bar', 'aria-hidden': 'true' }, h('i', { style: { width: (all.length ? Math.round(100 * decided / all.length) : 0) + '%' } }))) : null,
        h('div', { class: 'muted', style: { fontSize: '13px' } },
          `From ${plural(doc.pages, 'search result')} about the place. A name is only proposed when the page cited writes it. Accepting another name makes the searches use it; a missing route you accept is added to the list with its name only, and searched. Proposals seen on more sites come first.`),
        h('div', { class: 'hdr-actions' },
          h('button', { class: 'btn small', disabled: searching || null, onclick: searchAgain }, searching ? 'Searching the place…' : 'Search the place again'),
          searching ? h('span', { class: 'muted' }, 'This takes a minute or two.') : null)),
      h('div', { class: 'filters' }, fb(`waiting ${n.waiting}`, 'waiting'), fb(`accepted ${n.accepted}`, 'accepted'), fb(`rejected ${n.rejected}`, 'rejected'), fb(`all ${all.length}`, 'all')));
    const crags = [...new Set(vis.map(p => p.crag || ''))];
    for (const c of crags) {
      const inCrag = vis.filter(p => (p.crag || '') === c);
      const g = h('div', { class: 'lead-group' }, h('div', { class: 'lg-h' }, h('h2', {}, c || 'No peak named'), h('span', { class: 'c' }, String(inCrag.length))));
      for (const [kind, label] of KINDS) {
        const ps = inCrag.filter(p => p.kind === kind);
        if (!ps.length) continue;
        g.append(h('div', { class: 'n-kind' }, label, h('span', { class: 'c' }, String(ps.length))), ps.map(row));
      }
      center.append(g);
    }
    const dropped = doc.dropped_not_at_this_place || [];
    if (dropped.length) center.append(h('details', { class: 'box n-dropped' },
      h('summary', {}, `${plural(dropped.length, 'name')} left out: the page does not show this place`),
      h('p', { class: 'muted' }, 'Not proposed, because the page that names them does not name this crag or place. Look if you expected one of them.'),
      h('ul', { class: 'n-ev' }, dropped.map(d => h('li', {}, h('b', {}, d.name), d.crag ? ` (${d.crag}) ` : ' ', (d.pages || []).map((pg, i) => [i ? ' · ' : '', ext(pg.url, short(pg.title || pg.url, 70))]))))));
    if (!vis.length) {
      center.append(!all.length
        ? h('div', { class: 'empty' }, h('b', {}, 'No names proposed yet.'), 'Use "Search the place again" above to search the web for other names of the listed routes and for routes missing from the list.')
        : show === 'waiting' ? h('div', { class: 'empty' }, h('b', {}, 'Nothing is waiting.'), 'Every proposal has a decision. Pick accepted, rejected or all above to see them.')
          : h('div', { class: 'empty' }, h('b', {}, `Nothing is ${show}.`), 'Pick another filter above.'));
    }
    center.scrollTop = top;
    center.querySelector('.name-row.sel')?.scrollIntoView({ block: 'nearest' });
  }

  draw();
  const move = d => {
    const vis = visible(); if (!vis.length) return;
    const i = vis.findIndex(p => p.id === selId);
    select(vis[Math.max(0, Math.min(vis.length - 1, i + d))].id);
  };
  const cur = () => doc.proposals.find(p => p.id === selId);
  setKeys([
    [['j', 'k'], 'proposal', e => move(e.key === 'j' ? 1 : -1)],
    ['a', 'accept', () => { const p = cur(); if (p) decide(p, 'accept', noteInput ? noteInput.value : noteText); }],
    ['x', 'reject', () => { const p = cur(); if (p) decide(p, 'reject', noteInput ? noteInput.value : noteText); }],
    ['o', 'open page', () => { const p = cur(), u = p?.evidence?.[0]?.url; if (u) window.open(u, '_blank', 'noopener,noreferrer'); else toast('This proposal has no page to open.', true); }],
    ['c', 'note', () => noteInput?.focus()],
  ]);
}

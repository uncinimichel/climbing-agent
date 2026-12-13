// Names: the other names a route goes by and routes missing from the list, each proposed
// with the pages that write it. A person accepts or rejects; nothing changes on its own.
// Drawn in the shared frame (js/shell.js): the proposals in the middle, the pages that write
// the picked one beside it, accept and reject in the action bar.
import { call } from '../api.js';
import { h, clear, chip, toast, ext, short, confirmDlg, ago, about } from '../dom.js';
import { refresh, setQuery, go } from '../app.js';
import { frame, stepLink } from '../shell.js';

const SHOWS = ['waiting', 'accepted', 'rejected', 'all'];
const KINDS = [['other_name', 'Other names of listed routes'], ['new_route', 'Routes not in the list']];
const HOW = { same_words: 'the same words', spelling: 'one or two letters apart', ending: 'only the ending differs', this_is_part_of_listed: 'this name is part of that one', listed_is_part_of_this: 'that name is part of this one' };
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

export async function render(ctx) {
  const { rid, main, query } = ctx;
  const f = frame(main, { kind: 'names_to_decide', eyebrow: 'Roster', title: 'Other names and missing routes',
    ask: 'Does this place use this name? Each one is written on the pages shown beside it.' });
  let doc = await call('names.list', { research_id: rid });
  let show = SHOWS.includes(query.show) ? query.show : 'waiting';
  let selId = query.sel || null;
  let busy = false, searching = false, noteText = '', noteInput = null;

  const state = p => (p.decision ? (p.decision.decision === 'accept' ? 'accepted' : 'rejected') : 'waiting');
  const sites = p => (p.sites || []).length;
  const warns = p => (p.also_names || []).length > 0;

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
  const cur = () => doc.proposals.find(p => p.id === selId);
  const syncSel = () => setQuery({ sel: selId }, { push: false });
  const note = () => (noteInput ? noteInput.value : noteText);

  // picking a proposal changes the mark, the panel beside and the action bar: the list stays as it is
  function select(id) {
    if (id === selId) return;
    noteText = ''; selId = id; syncSel(); drawPicked();
  }

  async function decide(p, decision) {
    if (busy || !p) return;
    busy = true; f.setBusy(true);
    const before = visible(), i = before.findIndex(x => x.id === p.id);
    const full = ordered(doc.proposals), at = full.findIndex(x => x.id === p.id);
    try {
      const params = { research_id: rid, id: p.id, decision };
      if (note().trim()) params.note = note().trim();
      await call('names.decide', params);
      toast(`${decision === 'accept' ? 'Accepted' : 'Rejected'}: ${p.name}`);
      doc = await call('names.list', { research_id: rid });
      refresh();   // the strip and the left list catch up behind; the next item does not wait for them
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
    searching = true; f.setWarning('Searching the place… This takes a minute or two.'); draw();
    try {
      const r = await call('names.propose', { research_id: rid });
      toast(`Found ${plural(r.other_names, 'other name')} and ${plural(r.new_routes, 'missing route')} from ${plural(r.pages, 'page')}.`);
      (r.notes || []).forEach(n => toast(n, true));
      doc = await call('names.list', { research_id: rid });
      await refresh();
      if (!visible().some(x => x.id === selId)) { selId = visible()[0]?.id || null; syncSel(); }
    } catch (e) { toast(e.message, true); }
    searching = false; f.setWarning(); draw();
  }

  function row(p) {
    const d = p.decision, close = p.close_to || [];
    return h('button', { type: 'button', class: 'fr-row name-row' + (d ? ' decided' : ''), dataset: { id: p.id }, onclick: () => select(p.id) },
      h('div', { class: 't' },
        h('b', {}, p.name),
        h('span', { class: 'muted' }, p.kind === 'other_name' ? 'for' : 'on'),
        h('span', {}, p.kind === 'other_name' ? p.route : p.crag),
        chip(plural(sites(p), 'site'), sites(p) > 1 ? 'allowed' : ''),
        warns(p) ? chip('same words name another route', 'blocked') : null,
        close.length ? chip('close to a listed route', 'ask_first') : null,
        d ? chip(d.decision === 'accept' ? 'accepted' : 'rejected', d.decision === 'accept' ? 'allowed' : 'blocked') : null));
  }

  // beside: what the picked proposal says and the pages that write it
  function beside(p) {
    if (!p) return h('div', { class: 'fr-b' }, h('p', { class: 'muted' }, 'Pick a name to see the pages that write it.'));
    const d = p.decision, close = p.close_to || [];
    return h('div', { class: 'fr-b' },
      h('p', { class: 'fr-what' }, h('b', {}, p.name), p.kind === 'other_name' ? ' is another name of ' : ' is a route not in the list, on ', h('b', {}, p.kind === 'other_name' ? p.route : p.crag), '.'),
      warns(p) ? h('div', { class: 'fr-alert', role: 'alert' },
        h('b', {}, 'Careful: the same words name another route here. '), p.also_names.join(' · '),
        h('div', {}, 'Accept only if the pages below are about this route and not that one.')) : null,
      close.length ? h('div', { class: 'fr-alert soft', role: 'alert' },
        h('b', {}, p.kind === 'new_route' ? 'It may already be in the list under another spelling: ' : 'Close to another listed route: '),
        close.map((c, i) => [i ? ' · ' : '', c.name, h('span', { class: 'muted' }, ` (${HOW[c.how] || c.how})`)]),
        p.kind === 'new_route' ? h('div', {}, 'If it is the same route, reject this and the list keeps one entry; accept only if the pages show two different routes.') : null) : null,
      d ? h('p', { class: 'muted' }, `${d.decision === 'accept' ? 'Accepted' : 'Rejected'} by ${d.by || 'someone'} ${ago(d.at)}${d.note ? ': ' + d.note : ''}`) : null,
      p.kind_on_page ? h('p', {}, 'The page calls it: ', h('b', {}, p.kind_on_page)) : null,
      p.written_as && p.written_as.length > 1 ? h('p', { class: 'muted' }, 'Also written: ' + p.written_as.slice(1).join(' · ')) : null,
      h('h2', {}, plural((p.evidence || []).length, 'page') + ' that write' + ((p.evidence || []).length === 1 ? 's' : '') + ' it'),
      h('ul', { class: 'n-ev' }, (p.evidence || []).map(e => h('li', {}, ext(e.url, short(e.title || e.url, 90)), h('div', { class: 'muted' }, short(e.match || e.snippet || '', 220)),
        e.match === '' ? h('div', { class: 'n-nomatch' }, 'The name is not in the line shown: open the page.') : null))));
  }

  function drawPicked() {
    const vis = visible(), p = cur(), i = vis.findIndex(x => x.id === selId);
    f.work.querySelectorAll('.fr-row.sel').forEach(el => el.classList.remove('sel'));
    const el = selId ? f.work.querySelector(`.fr-row[data-id="${CSS.escape(selId)}"]`) : null;
    if (el) { el.classList.add('sel'); el.scrollIntoView({ block: 'nearest' }); }
    f.setBeside(beside(p), selId);
    const before = stepLink(rid, 'names_to_decide', -1), after = stepLink(rid, 'names_to_decide', 1);
    f.setNav({
      pos: vis.length ? `${Math.max(i, 0) + 1} / ${vis.length}` : '',
      prev: i > 0 ? () => select(vis[i - 1].id) : null,
      next: i >= 0 && i < vis.length - 1 ? () => select(vis[i + 1].id) : null,
      prevStep: before && { name: before.name, go: () => go(before.hash) },
      nextStep: after && { name: after.name, go: () => go(after.hash) },
    });
    // the note goes with the decision, so it sits with the buttons
    noteInput = p ? h('input', { class: 'inp n-note', type: 'text', placeholder: 'A note with the decision (optional)', maxlength: 300, value: noteText, 'aria-label': 'Note with the decision',
      oninput: e => { noteText = e.target.value; } }) : null;
    f.setActions(p ? [
      { label: warns(p) ? 'Accept anyway: it is not that route' : p.kind === 'other_name' ? 'Accept: search under this name too' : 'Accept: it is a route here',
        key: 'a', hint: 'accept', tone: warns(p) ? '' : 'primary', disabled: busy ? 'Saving…' : null, fn: () => decide(cur(), 'accept') },
      { label: 'Reject', key: 'x', hint: 'reject', tone: 'danger', disabled: busy ? 'Saving…' : null, fn: () => decide(cur(), 'reject') },
    ] : [], noteInput);
  }

  function draw() {
    const top = f.work.scrollTop;
    clear(f.work);
    const all = doc.proposals, vis = visible();
    if (!vis.some(p => p.id === selId)) selId = vis[0]?.id || null;
    const n = { waiting: 0, accepted: 0, rejected: 0 };
    all.forEach(p => { n[state(p)]++; });
    f.setCount(all.length ? { done: n.accepted + n.rejected, total: all.length } : null);
    f.setTags([{ id: 'waiting', label: 'To decide', n: n.waiting }, { id: 'accepted', label: 'Accepted', n: n.accepted }, { id: 'rejected', label: 'Rejected', n: n.rejected }, { id: 'all', label: 'All', n: all.length }],
      show, id => { show = id || 'waiting'; setQuery({ show: show === 'waiting' ? null : show }, { push: true }); draw(); });
    f.setMenu([{ label: searching ? 'Searching the place…' : 'Search the place again', disabled: searching, fn: searchAgain }]);
    for (const c of [...new Set(vis.map(p => p.crag || ''))]) {
      const inCrag = vis.filter(p => (p.crag || '') === c);
      f.work.append(h('div', { class: 'fr-group-h' }, c || 'No peak named', h('span', { class: 'c' }, String(inCrag.length))));
      for (const [kind, label] of KINDS) {
        const ps = inCrag.filter(p => p.kind === kind);
        if (ps.length) f.work.append(h('div', { class: 'n-kind' }, label, h('span', { class: 'c' }, String(ps.length))), ...ps.map(row));
      }
    }
    if (!vis.length) {
      f.work.append(!all.length
        ? h('div', { class: 'empty' }, h('b', {}, 'No names proposed yet.'), 'Open the menu at the top right and choose "Search the place again" to look for other names of the listed routes and for routes missing from the list.')
        : show === 'waiting' ? h('div', { class: 'empty' }, h('b', {}, 'Nothing is waiting.'), 'Every proposal has a decision. Pick Accepted, Rejected or All above to see them.')
          : h('div', { class: 'empty' }, h('b', {}, `Nothing is ${show}.`), 'Pick another filter above.'));
    }
    const dropped = doc.dropped_not_at_this_place || [];
    f.work.append(h('div', { class: 'fr-list-foot' },
      dropped.length ? h('details', { class: 'box n-dropped' },
        h('summary', {}, `${plural(dropped.length, 'name')} left out: the page does not show this place`),
        h('p', { class: 'muted' }, 'Not proposed, because the page that names them does not name this crag or place. Look if you expected one of them.'),
        h('ul', { class: 'n-ev' }, dropped.map(d => h('li', {}, h('b', {}, d.name), d.crag ? ` (${d.crag}) ` : ' ', (d.pages || []).map((pg, i) => [i ? ' · ' : '', ext(pg.url, short(pg.title || pg.url, 70))]))))) : null,
      about('names', `From ${plural(doc.pages, 'search result')} about the place. A name is only proposed when the page cited writes it. Accepting another name makes the searches use it; a missing route you accept is added to the list with its name only, and searched. Proposals seen on more sites come first.`)));
    f.work.scrollTop = top;
    drawPicked();
  }

  f.setExtraKeys([
    ['o', 'open page', () => { const p = cur(), u = p?.evidence?.[0]?.url; if (u) window.open(u, '_blank', 'noopener,noreferrer'); else toast('This proposal has no page to open.', true); }],
    ['c', 'note', () => noteInput?.focus()],
  ]);
  draw();
}

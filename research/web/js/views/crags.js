// Crags and names to settle before publishing (decisions of 2026-12-12). Routes no source
// places at a crag: a person picks the crag or marks it not known. Crag folders with nearly
// the same name: one crag or two. Routes with the same name as a published route: answered
// on each route's publish screen. The app never picks a crag or merges folders by itself.
// Drawn in the shared frame (js/shell.js): the three kinds of question are the tags, the
// questions of the picked kind are in the middle, what the picked one is about is beside it,
// and the answer (with the crag to pick and the note) is in the action bar.
import { call } from '../api.js';
import { h, clear, toast, about } from '../dom.js';
import { state, refresh, href, go, setQuery } from '../app.js';
import { frame, stepLink } from '../shell.js';

const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const KINDS = ['place', 'twins', 'same', 'notknown'];
const ASK = {
  place: 'No source places this route at a crag. Which crag is it on? The app never picks one.',
  twins: 'These two crag folders have nearly the same name. Are they one crag? The app never joins them by itself.',
  same: 'This route has the same name as a published route. That is answered on the route\'s publish checklist.',
  notknown: 'Routes you marked as crag not known.',
};

export async function render({ rid, main, query }) {
  const f = frame(main, { kind: 'crags_to_place', eyebrow: 'Review · before publishing', title: 'Crags and names to settle' });
  let q = await call('review.crag_questions', { research_id: rid });
  let kind = KINDS.includes(query.show) ? query.show : null;
  let sel = query.sel || null, busy = false;
  let pickEl = null, noteEl = null;

  const sameItem = () => state.inbox?.waiting_for_human.find(i => i.kind === 'same_names');
  const sameRoute = x => { const [crag, route] = x.draft.split('/draft/')[1].replace(/\.json$/, '').split('/'); return { crag, route }; };
  // the questions of each kind, each with an id of its own
  const items = () => ({
    place: q.unplaced.map(d => ({ id: `${d.crag}/${d.route}`, d })),
    twins: q.twins.map(t => ({ id: t.crags.join('|'), t })),
    same: (sameItem()?.details || []).map(x => ({ id: x.draft, x })),
    notknown: q.not_known.map(d => ({ id: `${d.crag}/${d.route}`, d })),
  });
  const shown = () => items()[kind] || [];
  const cur = () => shown().find(i => i.id === sel) || null;
  const sync = () => setQuery({ show: kind, sel }, { push: false });

  async function act(name, params, msg) {
    if (busy) return;
    busy = true; f.setBusy(true);
    const at = shown().findIndex(i => i.id === sel);
    try {
      await call(name, { research_id: rid, ...params });
      toast(msg);
      q = await call('review.crag_questions', { research_id: rid });
      refresh();   // the strip and the left list catch up behind; the next route does not wait for them

      // keep his place: the answered one left the list, so the one that came after it is now at its index
      const list = shown();
      if (!list.some(i => i.id === sel)) { sel = (list[Math.min(Math.max(at, 0), list.length - 1)] || {}).id || null; sync(); }
    } catch (e) { toast(e.message, true); }
    busy = false; draw();
  }

  function select(id) { if (id === sel) return; sel = id; sync(); drawPicked(); }

  function cragPicker() {
    const group = (from, label) => {
      const opts = q.options.filter(o => o.from === from);
      return opts.length ? h('optgroup', { label }, opts.map(o => h('option', { value: o.name },
        `${o.name}${o.position ? ' · has a map position' : ''}${o.drafts ? ` · ${plural(o.drafts, 'route')}` : ''}`))) : null;
    };
    return h('select', { class: 'inp', 'aria-label': 'Crag' }, h('option', { value: '' }, 'Pick a crag…'),
      group('roster', 'From the roster'), group('sources', 'Named by the sources of this research'));
  }

  function row(i) {
    const t = kind === 'twins' ? [h('b', {}, i.t.crags[0]), h('span', { class: 'muted' }, 'and'), h('b', {}, i.t.crags[1])]
      : kind === 'same' ? [h('b', {}, i.x.name || sameRoute(i.x).route), h('span', { class: 'muted' }, `same name as ${i.x.existing.replace(/^record\//, '')}`)]
        : [h('b', {}, i.d.name || i.d.route), kind === 'place' ? h('span', { class: 'muted' }, `from ${i.d.sites.join(', ') || 'no site recorded'}`) : null];
    return h('button', { type: 'button', class: 'fr-row', dataset: { id: i.id }, onclick: () => select(i.id) }, h('div', { class: 't' }, t));
  }

  // beside: what the picked question is about. Links only; the answer is in the action bar.
  function beside(i) {
    if (!i) return h('div', { class: 'fr-b' }, h('p', { class: 'muted' }, shown().length ? 'Pick one to see what it is about.' : 'Nothing is waiting here.'));
    if (kind === 'twins') {
      const side = c => h('div', { class: 'same-box' }, h('b', { class: 'mono' }, c), h('div', {}, i.t.names[c].join(' · ') || c), h('div', { class: 'muted' }, plural(i.t.drafts[c], 'route')));
      return h('div', { class: 'fr-b' }, h('h2', {}, 'The two crag folders'), h('div', { class: 'same-pair' }, side(i.t.crags[0]), side(i.t.crags[1])));
    }
    if (kind === 'same') {
      const r = sameRoute(i.x);
      return h('div', { class: 'fr-b' }, h('p', { class: 'fr-what' }, h('b', {}, i.x.name || r.route), ' has the same name as ', h('b', {}, i.x.existing.replace(/^record\//, '')), '.'),
        h('p', {}, h('a', { href: href(rid, `publish/${r.crag}/${r.route}`) }, 'Open its publish checklist')));
    }
    const d = i.d;
    return h('div', { class: 'fr-b' }, h('p', { class: 'fr-what' }, h('b', {}, d.name || d.route)),
      kind === 'place' ? h('p', {}, 'Written on: ', d.sites.join(', ') || 'no site recorded', '.') : h('p', {}, `${d.placement.actor?.name || 'Someone'} marked the crag not known${d.placement.note ? ': ' + d.placement.note : '.'}`),
      h('p', {}, h('a', { href: href(rid, `review/${d.crag}/${d.route}`) }, 'Open its review')));
  }

  function drawPicked() {
    const list = shown(), i = cur(), at = list.findIndex(x => x.id === sel);
    f.work.querySelectorAll('.fr-row.sel').forEach(el => el.classList.remove('sel'));
    const el = sel ? f.work.querySelector(`.fr-row[data-id="${CSS.escape(sel)}"]`) : null;
    if (el) { el.classList.add('sel'); el.scrollIntoView({ block: 'nearest' }); }
    f.setBeside(beside(i), `${kind}|${sel}`);
    const before = stepLink(rid, 'crags_to_place', -1), after = stepLink(rid, 'crags_to_place', 1);
    f.setNav({
      pos: list.length && at >= 0 ? `${at + 1} / ${list.length}` : '',
      prev: at > 0 ? () => select(list[at - 1].id) : null,
      next: at >= 0 && at < list.length - 1 ? () => select(list[at + 1].id) : null,
      prevStep: before && { name: before.name, go: () => go(before.hash) },
      nextStep: after && { name: after.name, go: () => go(after.hash) },
    });
    pickEl = noteEl = null;
    if (!i || kind === 'notknown') { f.setActions([]); return; }
    if (kind === 'same') {
      const r = sameRoute(i.x);
      f.setActions([{ label: 'Open its publish checklist', key: 'a', hint: 'open the checklist', tone: 'primary', fn: () => go(href(rid, `publish/${r.crag}/${r.route}`)) }]);
      return;
    }
    const note = () => (noteEl.value.trim() ? { note: noteEl.value.trim() } : {});
    if (kind === 'place') {
      const d = i.d;
      pickEl = cragPicker();
      noteEl = h('input', { class: 'inp', placeholder: 'Note: what you checked (needed for crag not known)', 'aria-label': 'Note' });
      f.setActions([
        { label: 'Place it at this crag', key: 'a', hint: 'place', tone: 'primary',
          fn: () => (pickEl.value ? act('review.place_crag', { crag: d.crag, route: d.route, choice: 'picked', to_crag: pickEl.value, ...note() }, `Placed under ${pickEl.value}`) : (toast('Pick a crag first', true), pickEl.focus())) },
        { label: 'Crag not known', key: 'x', hint: 'not known',
          fn: () => (noteEl.value.trim() ? act('review.place_crag', { crag: d.crag, route: d.route, choice: 'not_known', note: noteEl.value.trim() }, 'Recorded: crag not known')
            : (toast('Crag not known needs a note: write what you checked.', true), noteEl.focus())) },
      ], h('div', { class: 'fr-act-form' }, pickEl, noteEl));
      return;
    }
    const [a, b] = i.t.crags;
    const names = [...new Set([...i.t.names[a], ...i.t.names[b]])].sort();
    // nothing is preselected: joining two crags under a name is his choice of name too
    pickEl = h('select', { class: 'inp', 'aria-label': 'Name to publish under' }, h('option', { value: '' }, 'Pick the name to publish under…'), names.map(n => h('option', { value: n }, n)));
    noteEl = h('input', { class: 'inp', placeholder: 'Note (optional)', 'aria-label': 'Note' });
    f.setActions([
      { label: 'Same crag', key: 'a', hint: 'same crag', tone: 'primary', fn: () => (pickEl.value ? act('review.same_crag', { crags: [a, b], answer: 'same', main: pickEl.value, ...note() }, `One crag: ${pickEl.value}`)
          : (toast('Pick the name to publish under first', true), pickEl.focus())) },
      { label: 'Two different crags', key: 'x', hint: 'two crags', fn: () => act('review.same_crag', { crags: [a, b], answer: 'different', ...note() }, 'Recorded: two crags') },
    ], h('div', { class: 'fr-act-form' }, h('span', { class: 'muted' }, 'If one crag, publish under'), pickEl, noteEl));
  }

  function draw() {
    const all = items();
    // open on the first kind that has something waiting
    if (!kind || !KINDS.includes(kind)) kind = ['place', 'twins', 'same'].find(k => all[k].length) || 'place';
    const list = all[kind];
    if (!list.some(i => i.id === sel)) sel = list[0]?.id || null;
    const waiting = all.place.length + all.twins.length + (sameItem()?.count ?? all.same.length);
    f.setCount({ text: waiting ? `${waiting} waiting` : 'nothing waiting' });
    f.setAsk(ASK[kind]);
    f.setTags([{ id: 'place', label: 'Routes with no crag', n: all.place.length }, { id: 'twins', label: 'Crags with twin names', n: all.twins.length },
      { id: 'same', label: 'Same name as a published route', n: sameItem()?.count ?? all.same.length }, { id: 'notknown', label: 'Marked crag not known', n: all.notknown.length }],
    kind, id => { kind = id || 'place'; sel = null; sync(); draw(); });
    clear(f.work);
    f.work.append(...list.map(row));
    if (!list.length) f.work.append(h('div', { class: 'empty' }, h('b', {}, 'None waiting.'), 'Pick another kind above.'));
    // the inbox lists only the first few of a long kind
    const sameN = sameItem()?.count || 0;
    if (kind === 'same' && sameN > list.length) f.work.append(h('p', { class: 'muted fr-list-foot' }, `Showing the first ${list.length} of ${sameN}.`));
    f.work.append(h('div', { class: 'fr-list-foot' },
      about('crags', h('p', {}, 'The app never picks a crag and never joins two crags by itself. You do, and publishing waits until you have.'))));
    drawPicked();
  }
  draw();
}

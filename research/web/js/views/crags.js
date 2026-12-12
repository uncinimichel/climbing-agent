// Crags and names to settle before publishing (decisions of 2026-12-12). Routes no source
// places at a crag: a person picks the crag or marks it not known. Crag folders with nearly
// the same name: one crag or two. Routes with the same name as a published route: answered
// on each route's publish screen. The app never picks a crag or merges folders by itself.
import { call } from '../api.js';
import { h, clear, toast, about } from '../dom.js';
import { state, rail, refresh, href } from '../app.js';

const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

export async function render({ rid, main }) {
  main.className = 'l-wide';
  const center = h('section', { class: 'pane center' });
  main.append(rail('crags_to_place'), center);
  let q = await call('review.crag_questions', { research_id: rid });

  async function act(name, params, msg) {
    try {
      await call(name, { research_id: rid, ...params });
      toast(msg);
      q = await call('review.crag_questions', { research_id: rid });
      await refresh();
      draw();
    } catch (e) { toast(e.message, true); }
  }

  function picker() {
    const group = (from, label) => {
      const list = q.options.filter(o => o.from === from);
      return list.length ? h('optgroup', { label }, list.map(o => h('option', { value: o.name },
        `${o.name}${o.position ? ' · has a map position' : ''}${o.drafts ? ` · ${plural(o.drafts, 'route')}` : ''}`))) : null;
    };
    return h('select', { class: 'inp', 'aria-label': 'Crag' }, h('option', { value: '' }, 'Pick a crag…'),
      group('roster', 'From the roster'), group('sources', 'Named by the sources of this research'));
  }

  function placeRow(d) {
    const sel = picker();
    const note = h('input', { class: 'inp', style: { minWidth: '260px', flex: 1 }, placeholder: 'Note: what you checked (needed for crag not known)' });
    return h('div', { class: 'cq' },
      h('div', {}, h('b', {}, d.name || d.route), h('span', { class: 'muted' }, ` · from ${d.sites.join(', ') || 'no site recorded'}`), ' ',
        h('a', { href: href(rid, `review/${d.crag}/${d.route}`) }, 'open its review')),
      h('div', { class: 'row', style: { marginTop: '6px' } }, sel,
        h('button', { class: 'btn small', onclick: () => sel.value ? act('review.place_crag', { crag: d.crag, route: d.route, choice: 'picked', to_crag: sel.value, ...(note.value.trim() ? { note: note.value.trim() } : {}) }, `Placed under ${sel.value}`) : toast('Pick a crag first', true) }, 'Place it here'),
        note,
        h('button', { class: 'btn small', onclick: () => act('review.place_crag', { crag: d.crag, route: d.route, choice: 'not_known', note: note.value.trim() }, 'Recorded: crag not known') }, 'Crag not known')));
  }

  function twinRow(t) {
    const [a, b] = t.crags;
    const names = [...new Set([...t.names[a], ...t.names[b]])].sort();
    const sel = h('select', { class: 'inp', 'aria-label': 'Name to publish under' }, names.map(n => h('option', { value: n }, n)));
    const note = h('input', { class: 'inp', style: { minWidth: '220px', flex: 1 }, placeholder: 'Note (optional)' });
    const side = c => h('div', { class: 'same-box' }, h('b', { class: 'mono' }, c), h('div', {}, t.names[c].join(' · ') || c),
      h('div', { class: 'muted' }, plural(t.drafts[c], 'route')));
    const extra = () => (note.value.trim() ? { note: note.value.trim() } : {});
    return h('div', { class: 'cq' },
      h('div', {}, 'Are these one crag?'),
      h('div', { class: 'same-pair' }, side(a), side(b)),
      h('div', { class: 'row' }, h('span', { class: 'muted' }, 'If one crag, publish under'), sel,
        h('button', { class: 'btn small', onclick: () => act('review.same_crag', { crags: [a, b], answer: 'same', main: sel.value, ...extra() }, `One crag: ${sel.value}`) }, 'Same crag'),
        h('button', { class: 'btn small', onclick: () => act('review.same_crag', { crags: [a, b], answer: 'different', ...extra() }, 'Recorded: two crags') }, 'Two different crags'),
        note));
  }

  function draw() {
    clear(center);
    const same = state.inbox?.waiting_for_human.find(i => i.kind === 'same_names');
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Before publishing'), h('h1', {}, 'Crags and names to settle'),
        about('crags', h('p', {}, 'The app never picks a crag and never joins two crags by itself. You do, and publishing waits until you have.'))),
      h('div', { class: 'pane-b' },
        h('h2', {}, `Routes no source places at a crag · ${q.unplaced.length}`),
        q.unplaced.length ? q.unplaced.map(placeRow) : h('p', { class: 'muted' }, 'None waiting.'),
        h('h2', {}, `Crag folders with nearly the same name · ${q.twins.length}`),
        q.twins.length ? q.twins.map(twinRow) : h('p', { class: 'muted' }, 'None waiting.'),
        h('h2', {}, `Routes with the same name as a published route · ${same?.count || 0}`),
        same?.details?.length ? h('ul', {}, same.details.map(x => {
          const [crag, route] = x.draft.split('/draft/')[1].replace(/\.json$/, '').split('/');
          return h('li', {}, h('a', { href: href(rid, `publish/${crag}/${route}`) }, x.name || route), h('span', { class: 'muted' }, ` · same name as ${x.existing.replace(/^record\//, '')}`));
        })) : h('p', { class: 'muted' }, 'None waiting.'),
        q.not_known.length ? h('details', {}, h('summary', {}, `Marked crag not known · ${q.not_known.length}`),
          h('ul', {}, q.not_known.map(d => h('li', {}, d.name || d.route, h('span', { class: 'muted' }, ` · ${d.placement.actor?.name}: ${d.placement.note || ''}`))))) : null));
  }
  draw();
}

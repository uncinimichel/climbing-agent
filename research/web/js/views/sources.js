// Route search: for each route, the pages found under all its names, each with the verdict
// of the small model and what returned it. Read only: pages judged about the route are
// already leads of the research; pages that only mention it are shown here and go no further.
import { call } from '../api.js';
import { h, clear, chip, ext, short } from '../dom.js';
import { rail, setKeys, setQuery } from '../app.js';

const LABEL = { route: 'about the route', mentions: 'only mentions it', unclear: 'unclear', other: 'not about it' };

export async function render(ctx) {
  const { rid, main, query } = ctx;
  main.className = 'l-wide';
  const center = h('section', { class: 'pane center' }), side = h('aside', { class: 'pane side' });
  main.append(rail(null), center, side);
  const doc = await call('routesearch.list', { research_id: rid });
  const first = doc.routes.find(r => r.searched);
  let sel = query.route || (first ? first.route : null), show = 'route';

  function drawCenter() {
    clear(center);
    center.append(h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Capture · route search'),
      h('h1', {}, doc.searched + ' of ' + doc.routes.length + ' routes searched'),
      h('div', { class: 'muted', style: { fontSize: '13px' } },
        'Each route is searched under every name it goes by. Spent on the index so far: $' + doc.cost.toFixed(2)
        + '. Google service: ' + (doc.google_service || 'none has a key') + '.')));
    center.append(h('div', { class: 'lead-group' }, doc.routes.map(r => h('div', {
      class: 'lead' + (r.route === sel ? ' on' : ''),
      onclick: () => { sel = r.route; setQuery({ route: sel }, { push: false }); drawCenter(); drawSide(); },
    }, h('span', { class: 'tick ' + (r.searched ? 'c' : '') }),
      h('div', { style: { minWidth: 0 } }, h('div', { class: 'nm' }, r.name),
        h('div', { class: 'dm' }, r.crag + (r.other_names.length ? ' · also: ' + r.other_names.join(', ') : ''))),
      h('div', { class: 'chips' }, r.searched
        ? [chip(r.sites + ' sites'), chip(r.counts.route + ' pages'), chip('$' + r.cost.toFixed(2)), r.notes.length ? chip('see note', 'ask_first') : null]
        : chip('not searched'))))));
  }

  async function drawSide() {
    clear(side);
    const r = doc.routes.find(x => x.route === sel);
    if (!r || !r.searched) {
      side.append(h('div', { class: 'empty' }, h('b', {}, 'Not searched yet.'), 'An agent runs routesearch.run for this route.'));
      return;
    }
    const d = await call('routesearch.get', { research_id: rid, route_id: sel });
    const fb = v => h('button', { class: 'fbtn', 'aria-pressed': String(show === v), onclick: () => { show = v; drawSide(); } }, LABEL[v] + ' ' + d.counts[v]);
    const ps = d.pages.filter(p => p.verdict === show);
    side.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, r.crag),
        h('h2', { style: { textTransform: 'none', letterSpacing: 0, fontSize: '19px' } }, r.name),
        h('div', { class: 'muted', style: { fontSize: '12.5px' } }, 'Searched as: ' + d.names_searched.join(' · ')),
        d.notes.map(n => h('p', { class: 'note' }, n))),
      h('div', { class: 'filters' }, ['route', 'mentions', 'unclear', 'other'].map(fb)),
      h('div', { class: 'pane-b' },
        show === 'mentions' ? h('p', { class: 'note' }, 'These pages are about the peak or other routes. They are kept here and are not leads: nothing is extracted from them for this route.') : null,
        h('ul', { class: 'n-ev', style: { paddingLeft: '16px' } }, ps.map(p => h('li', { style: { marginBottom: '6px' } }, ext(p.url), ' ',
          p.permission && p.permission !== 'allowed' ? chip(p.permission, p.permission) : null,
          h('div', { class: 'muted' }, short(p.title + (p.snippet ? ' — ' + p.snippet : ''), 170)),
          h('div', { class: 'muted', style: { fontSize: '11.5px' } }, 'returned by ' + [...new Set(p.found_by.map(v => v.index))].join(' and ')))))));
  }
  drawCenter(); drawSide();
  setKeys([]);
}

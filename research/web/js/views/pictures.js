// Pictures to place: every picture on a route's own pages that no reader linked to it, for
// the whole research in one list. Pick a route, pick a picture, say where it belongs or
// leave it. Nothing is attached by the app; attaching is a person's action.
import { call } from '../api.js';
import { h, clear, chip, toast, ext, short } from '../dom.js';
import { rail, setKeys, refresh, href, setQuery } from '../app.js';
import { pictureURL, rightsText, openPicture } from '../evidence.js';

const PLACES = [['route', 'The route'], ['approach', 'Approach'], ['parking', 'Parking'], ['descent', 'Descent']];
const placeText = a => a.place === 'pitch' ? `pitch ${a.pitch}` : a.place === 'route' ? 'the route' : `the ${a.place}`;
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

export async function render({ rid, main, query }) {
  let list = await call('web.pictures_to_place', { research_id: rid });
  main.className = 'l-wide';
  const center = h('section', { class: 'pane center' });
  const side = h('aside', { class: 'pane side' });
  main.append(rail(null), center, side);
  const keyOf = r => `${r.crag}/${r.route}`;
  let selRoute = query.route && list.routes.find(r => keyOf(r) === query.route) ? query.route : (list.routes[0] ? keyOf(list.routes[0]) : null);
  let pics = null, selPic = null, showFolded = false;
  const cur = () => list.routes.find(r => keyOf(r) === selRoute);
  const shown = () => (pics || []).filter(p => showFolded || !p.folded);

  async function loadPics() {
    const r = cur();
    pics = null; selPic = null;
    if (!r) return;
    const got = await call('web.route_pictures', { research_id: rid, crag: r.crag, route: r.route });
    if (keyOf(r) !== selRoute) return;
    pics = got.pictures;
    selPic = (pics.find(p => !p.folded && !p.attached.length) || shown()[0])?.picture || null;
  }

  function header() {
    const t = list.totals;
    return h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Review · pictures'),
      h('h1', {}, `${plural(t.waiting, 'picture')} to place`),
      h('p', { class: 'muted', style: { margin: '6px 0 0', fontSize: '13px', maxWidth: '70ch' } },
        `On ${plural(t.routes, 'route')}. These sit on a route’s own pages, but no reader tied them to the route. `,
        t.labelled ? null : 'The picture agent has not labelled them yet, so junk and people are not sorted out. ',
        `${t.attached} attached by a person so far.`));
  }

  function drawCenter() {
    const y = center.scrollTop;
    clear(center);
    center.append(header());
    if (!list.routes.length) { center.append(h('div', { class: 'empty' }, h('b', {}, 'No pictures to place.'), 'Every picture on the routes’ pages is linked, or there are no drafts yet.')); return; }
    const group = h('div', { class: 'lead-group' }, h('div', { class: 'lg-h' }, h('h2', {}, 'Routes'), h('span', { class: 'c' }, String(list.routes.length))));
    for (const r of list.routes) {
      const on = keyOf(r) === selRoute;
      group.append(h('div', { class: `lead${on ? ' on' : ''}`, dataset: { id: keyOf(r) }, onclick: () => pickRoute(keyOf(r)) },
        h('span', { class: 'tick ' + (r.waiting ? '' : 'y') }),
        h('div', { style: { minWidth: 0 } }, h('div', { class: 'nm' }, r.name || r.route), h('div', { class: 'dm' }, r.crag_name || r.crag)),
        h('div', { class: 'chips' }, chip(r.waiting ? `${r.waiting} to place` : 'none waiting', r.waiting ? 's-found' : ''),
          r.attached ? chip(`${r.attached} attached`, 's-approved') : null, r.folded ? chip(`${r.folded} junk or people`) : null)));
      if (on) group.append(grid());
    }
    center.append(group);
    center.scrollTop = y;
  }

  // the open route's pictures, under its row
  function grid() {
    if (!pics) return h('div', { class: 'pp-grid' }, h('span', { class: 'muted' }, 'Reading the pictures…'));
    const folded = pics.filter(p => p.folded).length;
    return h('div', { class: 'pp-wrap' },
      h('div', { class: 'pp-grid' }, shown().map(tile)),
      folded ? h('button', { class: 'linklike', type: 'button', onclick: () => { showFolded = !showFolded; drawCenter(); } },
        showFolded ? 'Hide junk and people' : `Show ${folded} labelled junk or people`) : null);
  }
  function tile(p) {
    const img = h('img', { alt: p.alt || p.caption || 'captured picture' });
    if (p.servable && p.key) pictureURL(rid, p.key).then(u => { img.src = u; }).catch(() => { img.replaceWith(h('span', { class: 'th-none' }, 'not shown')); });
    else img.replaceWith(h('span', { class: 'th-none' }, 'not shown'));
    return h('button', { class: `pp-tile${p.picture === selPic ? ' on' : ''}${p.attached.length ? ' done' : ''}`, type: 'button', dataset: { pic: p.picture },
      title: p.caption || p.alt || 'no caption', onclick: () => pickPic(p.picture) }, img,
      p.attached.length ? h('span', { class: 'pp-mark' }, `on ${placeText(p.attached[0])}`) : null);
  }

  async function pickRoute(k) {
    if (k === selRoute) return;
    selRoute = k; setQuery({ route: k }, { push: false });
    pics = null; selPic = null; drawCenter(); drawSide();
    await loadPics();
    if (k === selRoute) { drawCenter(); drawSide(); center.querySelector('.lead.on')?.scrollIntoView({ block: 'nearest' }); }
  }
  function pickPic(id) {
    selPic = id;
    center.querySelectorAll('.pp-tile.on').forEach(e => e.classList.remove('on'));
    center.querySelector(`.pp-tile[data-pic="${CSS.escape(id)}"]`)?.classList.add('on');
    drawSide();
  }
  function step(d) {
    const s = shown(), i = s.findIndex(p => p.picture === selPic), n = s[i + d];
    if (n) { pickPic(n.picture); center.querySelector('.pp-tile.on')?.scrollIntoView({ block: 'nearest' }); return; }
    const rs = list.routes, ri = rs.findIndex(r => keyOf(r) === selRoute), nr = rs[ri + d];
    if (nr) pickRoute(keyOf(nr));
  }

  async function attach(p, place, pitch) {
    const r = cur();
    const params = { research_id: rid, crag: r.crag, route: r.route, picture: p.picture, place };
    if (place === 'pitch') { if (!(pitch >= 1)) return toast('Give the pitch number', true); params.pitch = pitch; }
    try { await call('review.attach_picture', params); toast(`Attached to ${placeText(params)}`); }
    catch (e) { return toast(e.message, true); }
    await reload(p.picture, true);
  }
  async function detach(p, a) {
    const r = cur();
    try { await call('review.attach_picture', { research_id: rid, crag: r.crag, route: r.route, op: 'detach', picture: p.picture, place: a.place, ...(a.pitch ? { pitch: a.pitch } : {}) }); toast('Taken off'); }
    catch (e) { return toast(e.message, true); }
    await reload(p.picture, false);
  }
  async function reload(keep, next) {
    const r = cur();
    const [got, l2] = await Promise.all([call('web.route_pictures', { research_id: rid, crag: r.crag, route: r.route }), call('web.pictures_to_place', { research_id: rid })]);
    pics = got.pictures;
    const order = list.routes.map(keyOf);                  // rows keep their place while you work
    list = { ...l2, routes: [...l2.routes].sort((a, b) => order.indexOf(keyOf(a)) - order.indexOf(keyOf(b))) };
    selPic = keep;
    drawCenter(); drawSide();
    if (next) step(1);
    refresh();
  }

  function drawSide() {
    clear(side);
    const r = cur(), p = (pics || []).find(x => x.picture === selPic);
    if (!r) { side.append(h('div', { class: 'pane-b' }, h('p', { class: 'muted' }, 'Nothing to show.'))); return; }
    const head = h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'picture on the pages of'),
      h('h2', { style: { textTransform: 'none', letterSpacing: 0, fontSize: '19px' } }, r.name || r.route),
      h('div', { class: 'side-url' }, h('a', { href: href(rid, `review/${r.crag}/${r.route}`) }, 'Open the route’s review page')));
    if (!p) { side.append(head, h('div', { class: 'pane-b' }, h('p', { class: 'muted' }, pics ? 'Pick a picture on the left.' : 'Reading the pictures…'))); return; }
    const big = h('img', { alt: p.alt || p.caption || 'captured picture' });
    const stage = h('button', { class: 'pp-big', type: 'button', title: 'Enlarge', onclick: () => openPicture(rid, p) }, big);
    if (p.servable && p.key) pictureURL(rid, p.key).then(u => { big.src = u; }).catch(e => stage.replaceChildren(h('span', { class: 'th-none' }, short(e.message, 60))));
    else stage.replaceChildren(h('span', { class: 'th-none' }, 'This picture is not shown in the app.'));
    const pitch = h('input', { type: 'number', min: '1', placeholder: 'no.', 'aria-label': 'pitch number', style: { width: '64px' } });
    const lab = p.label?.kind ? p.label.kind.replace(/_/g, ' ') : null;
    side.append(head, h('div', { class: 'pane-b' },
      stage,
      h('div', { class: 'ask' }, h('div', { class: 'eyebrow' }, 'What you are asked'),
        h('h3', {}, `Does this picture belong on ${r.name || r.route}? Where?`),
        h('ul', {}, h('li', {}, h('b', {}, 'A place:'), ' the picture is shown there when the route is published, with its credit.'),
          h('li', {}, h('b', {}, 'Leave it:'), ' nothing is saved. It is never attached for you.')),
        p.attached.map(a => h('div', { class: 'okbox', style: { fontSize: '12.5px', marginBottom: '10px' } }, `Attached to ${placeText(a)} by ${a.actor?.name || 'a person'} on ${(a.at || '').slice(0, 10)}. `,
          h('button', { class: 'btn small', onclick: () => detach(p, a) }, 'Take off'))),
        h('div', { class: 'row wrap' }, PLACES.map(([v, t], i) => h('button', { class: 'btn', onclick: () => attach(p, v) }, t, i === 0 ? h('span', { class: 'k' }, 'r') : null)),
          h('span', { class: 'row', style: { gap: '4px' } }, h('button', { class: 'btn', onclick: () => attach(p, 'pitch', +pitch.value) }, 'Pitch'), pitch)),
        h('div', { class: 'row', style: { marginTop: '10px' } }, h('button', { class: 'btn-s', onclick: () => step(1) }, 'Leave it, next picture', h('span', { class: 'k' }, 'j')))),
      h('div', { class: 'eyebrow side-sub' }, 'Details'),
      h('dl', { class: 'kv' },
        h('dt', {}, 'Caption'), h('dd', {}, p.caption || p.alt || h('span', { class: 'muted' }, 'none')),
        h('dt', {}, 'From'), h('dd', {}, p.page_url ? ext(p.page_url, p.site || short(p.page_url, 50)) : (p.site || '—')),
        h('dt', {}, 'Rights'), h('dd', {}, chip(rightsText(p.rights), p.private ? 'priv-chip' : 'allowed'), p.private ? ' kept as private evidence, not published' : ''),
        h('dt', {}, 'Picture agent'), h('dd', {}, lab || h('span', { class: 'muted' }, 'not labelled yet'), p.label?.printed_credit ? ` · printed on it: ${p.label.printed_credit}` : ''),
        p.page_routes > 1 ? [h('dt', {}, 'Its page'), h('dd', {}, `holds ${p.page_routes} routes, so the picture may be of another one.`)] : null,
        p.linked_elsewhere?.length ? [h('dt', {}, 'Linked by a reader to'), h('dd', {}, p.linked_elsewhere.join(', '))] : null)));
  }

  await loadPics();
  drawCenter(); drawSide();
  const sel = () => (pics || []).find(x => x.picture === selPic);
  setKeys([
    [['j', 'k'], 'picture', e => step(e.key === 'j' ? 1 : -1)],
    ['r', 'on the route', () => { const p = sel(); if (p) attach(p, 'route'); }],
  ]);
}

// Pictures to place: every picture on a route's own pages that no reader linked to it, for
// the whole research in one list. Pick a route, pick a picture, say where it belongs or
// leave it. Nothing is attached by the app; attaching is a person's action.
// Drawn in the shared frame (js/shell.js): the routes in the middle with the open route's
// pictures under its row, grouped by the page they sit on; the picture and what is known of
// it beside; the places it can go in the action bar.
import { call } from '../api.js';
import { h, clear, chip, toast, ext, short, domain, about } from '../dom.js';
import { refresh, href, go, setQuery } from '../app.js';
import { frame, stepLink } from '../shell.js';
import { pictureURL, rightsText, openPicture } from '../evidence.js';

const PLACES = [['route', 'The route'], ['approach', 'Approach'], ['parking', 'Parking'], ['descent', 'Descent']];
const placeText = a => a.place === 'pitch' ? `pitch ${a.pitch}` : a.place === 'route' ? 'the route' : `the ${a.place}`;
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

export async function render({ rid, main, query }) {
  const f = frame(main, { kind: 'pictures', eyebrow: 'Review', title: 'Pictures to place' });
  const center = f.work;
  let list = await call('web.pictures_to_place', { research_id: rid });
  let only = query.only === 'waiting' ? 'waiting' : null;
  const routes = () => list.routes.filter(r => !only || r.waiting > 0 || keyOf(r) === selRoute);
  const keyOf = r => `${r.crag}/${r.route}`;
  let selRoute = query.route && list.routes.find(r => keyOf(r) === query.route) ? query.route : (list.routes[0] ? keyOf(list.routes[0]) : null);
  let pics = null, selPic = null, showFolded = false;
  const cur = () => list.routes.find(r => keyOf(r) === selRoute);
  // the open route's pictures in the order they are drawn: page by page
  const pageOf = p => p.page_url || p.site || '';
  function shown() {
    const ps = (pics || []).filter(p => showFolded || !p.folded);
    const pages = [...new Set(ps.map(pageOf))];
    return pages.flatMap(pg => ps.filter(p => pageOf(p) === pg));
  }

  async function loadPics() {
    const r = cur();
    pics = null; selPic = null;
    if (!r) return;
    const got = await call('web.route_pictures', { research_id: rid, crag: r.crag, route: r.route });
    if (keyOf(r) !== selRoute) return;
    pics = got.pictures;
    selPic = (pics.find(p => !p.folded && !p.attached.length) || shown()[0])?.picture || null;
  }

  function drawCenter() {
    const y = center.scrollTop;
    clear(center);
    const t = list.totals;
    f.setCount({ text: `${t.waiting} to place · ${t.attached} attached` });
    // one warning: nothing here has been sorted by the picture agent yet
    if (t.labelled) f.setWarning(); else f.setWarning('The picture agent has not labelled these yet, so junk and people are not sorted out.');
    f.setTags([{ id: null, label: 'All routes', n: list.routes.length }, { id: 'waiting', label: 'With pictures to place', n: list.routes.filter(r => r.waiting > 0).length }],
      only, id => { only = id; setQuery({ only }, { push: true }); drawCenter(); });
    if (!list.routes.length) {
      center.append(h('div', { class: 'empty' }, h('b', {}, 'No pictures to place.'), 'Every picture on the routes’ pages is linked, or there are no drafts yet.'));
      drawPicked(); return;
    }
    const group = h('div', { class: 'lead-group' });
    for (const r of routes()) {
      const on = keyOf(r) === selRoute;
      group.append(h('div', { class: `lead${on ? ' on' : ''}`, dataset: { id: keyOf(r) }, onclick: () => pickRoute(keyOf(r)) },
        h('span', { class: 'tick ' + (r.waiting ? '' : 'y') }),
        h('div', { style: { minWidth: 0 } }, h('div', { class: 'nm' }, r.name || r.route), h('div', { class: 'dm' }, r.crag_name || r.crag)),
        h('div', { class: 'chips' }, chip(r.waiting ? `${r.waiting} to place` : 'none waiting', r.waiting ? 's-found' : ''),
          r.attached ? chip(`${r.attached} attached`, 's-approved') : null, r.folded ? chip(`${r.folded} junk or people`) : null)));
      if (on) group.append(grid());
    }
    center.append(group, h('div', { class: 'fr-list-foot' },
      about('pictures', 'These sit on a route’s own pages, but no reader tied them to the route. A place: the picture is shown there when the route is published, with its credit. Leave it: nothing is saved. A picture is never attached for you.')));
    center.scrollTop = y;
    drawPicked();
  }

  // the open route's pictures, under its row
  function grid() {
    if (!pics) return h('div', { class: 'pp-grid' }, h('span', { class: 'muted' }, 'Reading the pictures…'));
    const folded = pics.filter(p => p.folded).length;
    const ps = shown(), pages = [...new Set(ps.map(pageOf))];
    return h('div', { class: 'pp-wrap' },
      pages.map(pg => { const mine = ps.filter(p => pageOf(p) === pg);
        return [pages.length > 1 || pg ? h('div', { class: 'pp-page' }, mine[0].site || domain(pg) || 'page not recorded', h('span', { class: 'c' }, plural(mine.length, 'picture'))) : null,
          h('div', { class: 'pp-grid' }, mine.map(tile))]; }),
      !ps.length ? h('p', { class: 'muted', style: { margin: 0 } }, 'No picture to show for this route.') : null,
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
    pics = null; selPic = null; drawCenter();
    await loadPics();
    if (k === selRoute) { drawCenter(); center.querySelector('.lead.on')?.scrollIntoView({ block: 'nearest' }); }
  }
  // picking a picture moves the mark and fills the panel beside; the list is not drawn again
  function pickPic(id) {
    selPic = id;
    drawPicked();
  }
  // the neighbour of the picked picture: the next picture of this route, then the next route
  function neighbour(d) {
    const s = shown(), i = s.findIndex(p => p.picture === selPic), n = s[i + d];
    if (n) return () => { pickPic(n.picture); center.querySelector('.pp-tile.on')?.scrollIntoView({ block: 'nearest' }); };
    const rs = routes(), ri = rs.findIndex(r => keyOf(r) === selRoute), nr = rs[ri + d];
    return nr ? () => pickRoute(keyOf(nr)) : null;
  }
  function step(d) { const to = neighbour(d); if (to) to(); }

  let busy = false;
  async function attach(p, place, pitch) {
    if (busy) return;
    const r = cur();
    const params = { research_id: rid, crag: r.crag, route: r.route, picture: p.picture, place };
    if (place === 'pitch') { if (!(pitch >= 1)) { toast('Give the pitch number', true); pitchEl?.focus(); return; } params.pitch = pitch; }
    busy = true; f.setBusy(true);
    try { await call('review.attach_picture', params); toast(`Attached to ${placeText(params)}`); }
    catch (e) { busy = false; f.setBusy(false); return toast(e.message, true); }
    busy = false;
    await reload(p.picture, true);
  }
  async function detach(p, a) {
    if (busy) return;
    const r = cur();
    busy = true; f.setBusy(true);
    try { await call('review.attach_picture', { research_id: rid, crag: r.crag, route: r.route, op: 'detach', picture: p.picture, place: a.place, ...(a.pitch ? { pitch: a.pitch } : {}) }); toast('Taken off'); }
    catch (e) { busy = false; f.setBusy(false); return toast(e.message, true); }
    busy = false;
    await reload(p.picture, false);
  }
  async function reload(keep, next) {
    const r = cur();
    const [got, l2] = await Promise.all([call('web.route_pictures', { research_id: rid, crag: r.crag, route: r.route }), call('web.pictures_to_place', { research_id: rid })]);
    pics = got.pictures;
    const order = list.routes.map(keyOf);                  // rows keep their place while you work
    list = { ...l2, routes: [...l2.routes].sort((a, b) => order.indexOf(keyOf(a)) - order.indexOf(keyOf(b))) };
    selPic = keep;
    drawCenter();
    if (next) step(1);
    refresh();
  }

  let pitchEl = null;
  // The mark, the panel beside, the question and the action bar follow the picked picture.
  function drawPicked() {
    center.querySelectorAll('.pp-tile.on').forEach(e => e.classList.remove('on'));
    if (selPic) center.querySelector(`.pp-tile[data-pic="${CSS.escape(selPic)}"]`)?.classList.add('on');
    const r = cur(), p = (pics || []).find(x => x.picture === selPic);
    const s = shown(), i = s.findIndex(x => x.picture === selPic);
    const before = stepLink(rid, 'pictures', -1), after = stepLink(rid, 'pictures', 1);
    f.setNav({
      pos: i >= 0 ? `${i + 1} / ${s.length}` : '',
      prev: neighbour(-1), next: neighbour(1),
      prevStep: before && { name: before.name, go: () => go(before.hash) },
      nextStep: after && { name: after.name, go: () => go(after.hash) },
    });
    pitchEl = null;
    if (!r) {
      f.setAsk('Nothing is waiting here.');
      f.setBeside(h('div', { class: 'fr-b' }, h('p', { class: 'muted' }, 'Nothing to show.')), null);
      f.setActions([]);
      return;
    }
    const head = [h('div', { class: 'eyebrow' }, 'picture on the pages of'), h('p', { class: 'fr-what' }, h('b', {}, r.name || r.route)),
      h('p', { class: 'side-url' }, h('a', { href: href(rid, `review/${r.crag}/${r.route}`) }, 'Open the route’s review page'))];
    if (!p) {
      f.setAsk(pics ? 'Pick a picture of this route.' : 'Reading the pictures…');
      f.setBeside(h('div', { class: 'fr-b' }, head, h('p', { class: 'muted' }, pics ? 'Pick a picture in the list.' : 'Reading the pictures…')), selRoute);
      f.setActions([]);
      return;
    }
    f.setAsk(`Does this picture belong on ${r.name || r.route}? Where?`);
    // beside: the picture and what is known of it. Looking only.
    const big = h('img', { alt: p.alt || p.caption || 'captured picture' });
    const stage = h('button', { class: 'pp-big', type: 'button', title: 'Enlarge', onclick: () => openPicture(rid, p) }, big);
    if (p.servable && p.key) pictureURL(rid, p.key).then(u => { big.src = u; }).catch(e => stage.replaceChildren(h('span', { class: 'th-none' }, short(e.message, 60))));
    else stage.replaceChildren(h('span', { class: 'th-none' }, 'This picture is not shown in the app.'));
    const lab = p.label?.kind ? p.label.kind.replace(/_/g, ' ') : null;
    f.setBeside(h('div', { class: 'fr-b' }, head, stage,
      h('h2', {}, 'Details'),
      h('dl', { class: 'kv' },
        h('dt', {}, 'Caption'), h('dd', {}, p.caption || p.alt || h('span', { class: 'muted' }, 'none')),
        h('dt', {}, 'From'), h('dd', {}, p.page_url ? ext(p.page_url, p.site || short(p.page_url, 50)) : (p.site || '—')),
        h('dt', {}, 'Rights'), h('dd', {}, chip(rightsText(p.rights), p.private ? 'priv-chip' : 'allowed'), p.private ? ' kept as private evidence, not published' : ''),
        h('dt', {}, 'Picture agent'), h('dd', {}, lab || h('span', { class: 'muted' }, 'not labelled yet'), p.label?.printed_credit ? ` · printed on it: ${p.label.printed_credit}` : ''),
        p.page_routes > 1 ? [h('dt', {}, 'Its page'), h('dd', {}, `holds ${p.page_routes} routes, so the picture may be of another one.`)] : null,
        p.linked_elsewhere?.length ? [h('dt', {}, 'Linked by a reader to'), h('dd', {}, p.linked_elsewhere.join(', '))] : null)), `${selRoute}|${p.picture}`);
    // the action bar: one press attaches this one picture to one place; nothing is attached in a row
    pitchEl = h('input', { class: 'inp', type: 'number', min: '1', placeholder: 'no.', 'aria-label': 'Pitch number', title: 'The pitch number, for Pitch', style: { width: '72px' } });
    const place = ([v, t], main) => ({ label: t, ...(main ? { key: 'a', hint: 'on the route', tone: 'primary' } : {}), fn: () => attach(p, v) });
    f.setActions([
      place(PLACES[0], true),
      { label: 'Leave it', key: 's', hint: 'leave it, next picture', disabled: neighbour(1) ? null : 'This is the last picture.', fn: () => step(1) },
      ...PLACES.slice(1).map(x => place(x, false)),
      { label: 'Pitch', fn: () => attach(p, 'pitch', +pitchEl.value) },
    ], [pitchEl, p.attached.length ? h('div', { class: 'fr-act-form' },
      p.attached.map(a => h('span', { class: 'okbox', style: { fontSize: '12.5px' } }, `Attached to ${placeText(a)} by ${a.actor?.name || 'a person'} on ${(a.at || '').slice(0, 10)}. `,
        h('button', { class: 'btn small', type: 'button', onclick: () => detach(p, a) }, 'Take off')))) : null]);
  }

  await loadPics();
  drawCenter();
}

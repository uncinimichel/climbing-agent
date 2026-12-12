// Pictures to place: every picture on the routes' pages that no reader linked to a route,
// each one once, under the page it sits on (web.page_pictures). Pick a page, pick a picture,
// say which route it is of and where it belongs, or leave it. Nothing is attached by the app;
// attaching is a person's action, one picture to one place of one route at a time.
// Drawn in the shared frame (js/shell.js): the pages in the middle with the open page's
// pictures under its row; the picture and what is known of it beside; the route and the
// places it can go in the action bar.
import { call } from '../api.js';
import { h, clear, chip, toast, ext, short, domain, about, confirmDlg } from '../dom.js';
import { refresh, href, go, setQuery } from '../app.js';
import { frame, stepLink } from '../shell.js';
import { pictureURL, rightsText, openPicture } from '../evidence.js';

const PLACES = [['route', 'The route'], ['approach', 'Approach'], ['parking', 'Parking'], ['descent', 'Descent…']];
const placeText = a => a.place === 'pitch' ? `pitch ${a.pitch}` : a.place === 'route' ? 'the route' : `the ${a.place}`;
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const routeKey = r => `${r.crag}/${r.route}`;

export async function render({ rid, main, query }) {
  const f = frame(main, { kind: 'pictures', eyebrow: 'Review', title: 'Pictures to place' });
  const center = f.work;
  let doc = await call('web.page_pictures', { research_id: rid });
  let only = query.only === 'waiting' ? 'waiting' : null;
  let selPage = query.page && doc.pages.find(p => p.capture === query.page) ? query.page : (doc.pages.find(p => p.waiting > 0) || doc.pages[0])?.capture || null;
  let selPic = null, showFolded = false, busy = false;
  let routeEl = null, pitchEl = null;
  const pages = () => doc.pages.filter(p => !only || p.waiting > 0 || p.capture === selPage);
  const cur = () => doc.pages.find(p => p.capture === selPage);
  const shown = () => (cur()?.pictures || []).filter(p => showFolded || !p.folded);
  const routesOf = (pg, p) => (p.routes?.length ? p.routes : pg.routes) || [];
  const firstPic = () => (shown().find(p => !p.attached.length) || shown()[0])?.picture || null;
  selPic = firstPic();

  function drawCenter() {
    const y = center.scrollTop;
    clear(center);
    const t = doc.totals;
    f.setCount({ text: `${t.waiting} to place · ${t.attached} attached` });
    // one warning: nothing here has been sorted by the picture agent yet
    if (t.labelled) f.setWarning(); else f.setWarning('The picture agent has not labelled these yet, so junk and people are not sorted out.');
    f.setTags([{ id: null, label: 'All pages', n: doc.pages.length }, { id: 'waiting', label: 'With pictures to place', n: doc.pages.filter(p => p.waiting > 0).length }],
      only, id => { only = id; setQuery({ only }, { push: true }); drawCenter(); });
    if (!doc.pages.length) {
      center.append(h('div', { class: 'empty' }, h('b', {}, 'No pictures to place.'), 'Every picture on the routes’ pages is linked, or there are no drafts yet.'));
      drawPicked(); return;
    }
    const group = h('div', { class: 'lead-group' });
    for (const pg of pages()) {
      const on = pg.capture === selPage;
      group.append(h('div', { class: `lead${on ? ' on' : ''}`, dataset: { id: pg.capture }, onclick: () => pickPage(pg.capture) },
        h('span', { class: 'tick ' + (pg.waiting ? '' : 'y') }),
        h('div', { style: { minWidth: 0 } }, h('div', { class: 'nm' }, pg.site || domain(pg.page_url) || 'page not recorded'),
          h('div', { class: 'dm' }, pg.routes.length === 1 ? pg.routes[0].name : `${plural(pg.routes.length, 'route')}: ${short(pg.routes.map(r => r.name).join(', '), 70)}`)),
        h('div', { class: 'chips' }, chip(pg.waiting ? `${pg.waiting} to place` : 'none waiting', pg.waiting ? 's-found' : ''))));
      if (on) group.append(grid(pg));
    }
    center.append(group, h('div', { class: 'fr-list-foot' },
      about('pictures', 'These sit on a route’s own pages, but no reader tied them to a route. Each picture is listed once, under its page. A place: the picture is shown there when the route is published, with its credit. Leave it: nothing is saved, and left pictures stay in this list, so the count does not have to reach zero. A picture is never attached for you.')));
    center.scrollTop = y;
    drawPicked();
  }

  // the open page's pictures, under its row
  function grid(pg) {
    const folded = pg.pictures.filter(p => p.folded).length, ps = shown();
    return h('div', { class: 'pp-wrap' },
      ps.length ? h('div', { class: 'pp-grid' }, ps.map(tile)) : h('p', { class: 'muted', style: { margin: 0 } }, 'No picture to show for this page.'),
      folded ? h('button', { class: 'linklike', type: 'button', onclick: () => { showFolded = !showFolded; drawCenter(); } },
        showFolded ? 'Hide junk and people' : `Show ${folded} labelled junk or people`) : null);
  }
  function tile(p) {
    const img = h('img', { alt: p.alt || p.caption || 'captured picture' });
    if (p.servable && p.key) pictureURL(rid, p.key).then(u => { img.src = u; }).catch(() => { img.replaceWith(h('span', { class: 'th-none' }, 'not shown')); });
    else img.replaceWith(h('span', { class: 'th-none' }, 'not shown'));
    return h('button', { class: `pp-tile${p.picture === selPic ? ' on' : ''}${p.attached.length ? ' done' : ''}`, type: 'button', dataset: { pic: p.picture },
      title: p.caption || p.alt || 'no caption', onclick: () => pickPic(p.picture) }, img,
      p.attached.length ? h('span', { class: 'pp-mark' }, `on ${short(p.attached[0].name || p.attached[0].route, 18)}`) : null);
  }

  function pickPage(k) {
    if (k === selPage) return;
    selPage = k; setQuery({ page: k }, { push: false });
    selPic = firstPic();
    drawCenter();
    center.querySelector('.lead.on')?.scrollIntoView({ block: 'nearest' });
  }
  // picking a picture moves the mark and fills the panel beside; the list is not drawn again
  function pickPic(id) { selPic = id; drawPicked(); }
  // the neighbour of the picked picture: the next picture of this page, then the next page
  function neighbour(d) {
    const s = shown(), i = s.findIndex(p => p.picture === selPic), n = s[i + d];
    if (n) return () => { pickPic(n.picture); center.querySelector('.pp-tile.on')?.scrollIntoView({ block: 'nearest' }); };
    const ps = pages(), pi = ps.findIndex(p => p.capture === selPage), np = ps[pi + d];
    return np ? () => pickPage(np.capture) : null;
  }
  function step(d) { const to = neighbour(d); if (to) to(); }

  // One press attaches this one picture to one place of the route picked in the action bar.
  async function attach(pg, p, place, pitch) {
    if (busy) return;
    const rs = routesOf(pg, p), r = rs.find(x => routeKey(x) === routeEl?.value);
    if (!r) { toast('Pick the route this picture is of first', true); routeEl?.focus(); return; }
    const params = { research_id: rid, crag: r.crag, route: r.route, picture: p.picture, place };
    if (place === 'pitch') { if (!(pitch >= 1)) { toast('Give the pitch number', true); pitchEl?.focus(); return; } params.pitch = pitch; }
    // descent is decided by a person, deliberately: it takes its own confirmation
    if (place === 'descent') {
      const ok = await confirmDlg(`Show this picture in the descent of ${r.name || r.route}?`,
        h('div', {}, h('p', {}, 'The picture is from ', h('b', {}, pg.site || domain(pg.page_url) || 'a page with no address recorded'), p.caption || p.alt ? `: “${short(p.caption || p.alt, 120)}”` : '', '.'),
          h('p', { class: 'muted' }, 'It will be shown in the descent section when the route is published. Attach it only if you know it shows this route’s descent.')), 'Attach to the descent');
      if (!ok) return;
    }
    busy = true; f.setBusy(true);
    try { await call('review.attach_picture', params); toast(`Attached to ${placeText(params)} of ${r.name || r.route}`); }
    catch (e) { busy = false; f.setBusy(false); return toast(e.message, true); }
    busy = false;
    await reload(true);
  }
  async function detach(p, a) {
    if (busy) return;
    busy = true; f.setBusy(true);
    try { await call('review.attach_picture', { research_id: rid, crag: a.crag, route: a.route, op: 'detach', picture: p.picture, place: a.place, ...(a.pitch ? { pitch: a.pitch } : {}) }); toast('Taken off'); }
    catch (e) { busy = false; f.setBusy(false); return toast(e.message, true); }
    busy = false;
    await reload(false);
  }
  async function reload(next) {
    const d2 = await call('web.page_pictures', { research_id: rid });
    const order = doc.pages.map(p => p.capture);            // rows keep their place while you work
    const at = c => { const i = order.indexOf(c); return i < 0 ? order.length : i; };
    doc = { ...d2, pages: [...d2.pages].sort((a, b) => at(a.capture) - at(b.capture)) };
    if (!cur()) { selPage = doc.pages[0]?.capture || null; selPic = firstPic(); }
    drawCenter();
    if (next) step(1);
    refresh();
  }

  // The mark, the panel beside, the question and the action bar follow the picked picture.
  function drawPicked() {
    center.querySelectorAll('.pp-tile.on').forEach(e => e.classList.remove('on'));
    if (selPic) center.querySelector(`.pp-tile[data-pic="${CSS.escape(selPic)}"]`)?.classList.add('on');
    const pg = cur(), p = (pg?.pictures || []).find(x => x.picture === selPic);
    const s = shown(), i = s.findIndex(x => x.picture === selPic);
    const before = stepLink(rid, 'pictures', -1), after = stepLink(rid, 'pictures', 1);
    f.setNav({
      pos: i >= 0 ? `${i + 1} / ${s.length}` : '',
      prev: neighbour(-1), next: neighbour(1),
      prevStep: before && { name: before.name, go: () => go(before.hash) },
      nextStep: after && { name: after.name, go: () => go(after.hash) },
    });
    routeEl = pitchEl = null;
    if (!pg || !p) {
      f.setAsk(pg ? 'Pick a picture of this page.' : 'Nothing is waiting here.');
      f.setBeside(h('div', { class: 'fr-b' }, h('p', { class: 'muted' }, pg ? 'Pick a picture in the list.' : 'Nothing to show.')), selPage);
      f.setActions([]);
      return;
    }
    const rs = routesOf(pg, p);
    f.setAsk('Which route is this picture of, and where does it belong?');
    // beside: the picture and what is known of it. Looking only.
    const big = h('img', { alt: p.alt || p.caption || 'captured picture' });
    const stage = h('button', { class: 'pp-big', type: 'button', title: 'Enlarge', onclick: () => openPicture(rid, p) }, big);
    if (p.servable && p.key) pictureURL(rid, p.key).then(u => { big.src = u; }).catch(e => stage.replaceChildren(h('span', { class: 'th-none' }, short(e.message, 60))));
    else stage.replaceChildren(h('span', { class: 'th-none' }, 'This picture is not shown in the app.'));
    const lab = p.label?.kind ? p.label.kind.replace(/_/g, ' ') : null;
    f.setBeside(h('div', { class: 'fr-b' }, stage,
      h('h2', {}, 'Details'),
      h('dl', { class: 'kv' },
        h('dt', {}, 'Caption'), h('dd', {}, p.caption || p.alt || h('span', { class: 'muted' }, 'none')),
        h('dt', {}, 'From'), h('dd', {}, p.page_url ? ext(p.page_url, p.site || short(p.page_url, 50)) : (p.site || '—')),
        h('dt', {}, 'Rights'), h('dd', {}, chip(rightsText(p.rights), p.private ? 'priv-chip' : 'allowed'), p.private ? ' kept as private evidence, not published' : ''),
        h('dt', {}, 'Picture agent'), h('dd', {}, lab || h('span', { class: 'muted' }, 'not labelled yet'), p.label?.printed_credit ? ` · printed on it: ${p.label.printed_credit}` : ''),
        h('dt', {}, rs.length > 1 ? `Its page holds ${rs.length} routes` : 'Its page holds'), h('dd', {}, h('ul', { class: 'side-pages' }, rs.map(r => h('li', {}, h('a', { href: href(rid, `review/${r.crag}/${r.route}`) }, r.name || r.route))))),
        p.linked_to?.length ? [h('dt', {}, 'Linked by a reader to'), h('dd', {}, p.linked_to.join(', '))] : null)), `${selPage}|${p.picture}`);
    // the action bar: the route first (nothing picked for you when the page holds several), then the places
    routeEl = h('select', { class: 'inp', 'aria-label': 'Route this picture is of' },
      rs.length === 1 ? null : h('option', { value: '' }, 'Pick the route this picture is of…'), rs.map(r => h('option', { value: routeKey(r) }, r.name || r.route)));
    pitchEl = h('input', { class: 'inp', type: 'number', min: '1', placeholder: 'no.', 'aria-label': 'Pitch number', title: 'The pitch number, for Pitch', style: { width: '72px' } });
    const place = ([v, t], main) => ({ label: t, ...(main ? { key: 'a', hint: 'on the route', tone: 'primary' } : {}), fn: () => attach(pg, p, v) });
    f.setActions([
      place(PLACES[0], true),
      { label: 'Leave it', key: 's', hint: 'leave it, next picture', disabled: neighbour(1) ? null : 'This is the last picture.', fn: () => step(1) },
      ...PLACES.slice(1).map(x => place(x, false)),
      { label: 'Pitch', fn: () => attach(pg, p, 'pitch', +pitchEl.value) },
    ], [pitchEl, h('div', { class: 'fr-act-form' }, routeEl,
      p.attached.map(a => h('span', { class: 'okbox', style: { fontSize: '12.5px' } }, `On ${a.name || a.route}, ${placeText(a)}, by ${a.actor?.name || 'a person'} on ${(a.at || '').slice(0, 10)}. `,
        h('button', { class: 'btn small', type: 'button', onclick: () => detach(p, a) }, 'Take off'))))]);
  }

  drawCenter();
}

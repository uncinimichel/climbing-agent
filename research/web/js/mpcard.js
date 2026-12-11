// A published route drawn the way multi-pitch.com draws a climb: its card (components/card.html)
// and its full page (components/climbCard.js), from the export view of research/export/multipitch.py.
// Every value is a text node. Links multi-pitch.com carries (share, save, weather, maps, shops,
// outside sites) are left out or shown as plain icons. A value the record does not hold reads "not stated".
import { h, clear } from './dom.js';

const ns = (what = 'not stated') => h('span', { class: 'ns' }, what);
const short = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + '…' : s);

function srcMark(v) {
  const s = v.source || {};
  const title = s.kind === 'curator' ? `Entered by a curator${s.label ? ` (${s.label})` : ''}`
    : `From ${s.label || 'a source'}${s.quote ? `: “${short(s.quote, 240)}”` : ''}`;
  const label = s.kind === 'curator' ? 'curator' : (s.label || 'source').replace(/^www\./, '').replace(/\.(com|org|net|es|it|fr|cat)$/, '');
  return h('span', { class: 'src' + (s.kind === 'curator' ? ' cur' : ''), title }, label);
}

function one(v, { unit = true, marks = true } = {}) {
  const txt = v.text == null || v.text === '' ? null : v.text;
  return [v.approximate ? h('span', { class: 'about' }, 'about ') : null,
    txt == null ? ns() : txt + (unit && v.unit && txt != null ? v.unit : ''),
    marks ? srcMark(v) : null];
}

// a fact inline: each value with its approximate mark and its source; several values joined by "or"
export function vals(f, opts) {
  if (!f || !f.values?.length) return ns();
  const out = [];
  f.values.forEach((v, i) => { if (i) out.push(' or '); out.push(...one(v, opts)); });
  return out;
}

const first = f => f?.values?.[0] || null;
const text = f => first(f)?.text ?? null;

function original(f) {
  const o = f?.values?.filter(v => v.as_written && typeof v.as_written === 'string' && v.as_written.trim() !== String(v.text ?? '').trim());
  return o?.length ? o.map(v => h('span', { class: 'orig' }, v.as_written)) : null;
}

function gradeSys(f) {
  const g = first(f)?.grade;
  if (!g) return null;
  return g.system ? h('abbr', { title: `Grade system as recorded: ${g.system}` }, g.system) : ns('system not stated');
}

function flagClass(climb) { return climb.card.country?.slug || ''; }

function place(climb) {
  const c = climb.card;
  const parts = [c.county?.text, c.country?.text].filter(Boolean);
  return parts.length ? [parts.join(', '), h('span', { class: 'src', title: 'The research area this record was published under: not a fact from a source' }, 'research area')] : ns();
}

function length(f, pitches) {
  return [f ? vals(f) : ns('length not stated'), ' · ', pitches ? [vals(pitches), ' pitches'] : ns('pitches not stated')];
}

export function projectMark(climb) {
  return climb.card.project ? h('span', { class: 'proj', title: 'The source calls this route a project: prepared, not climbed yet' }, 'Project: not climbed yet') : null;
}


// -- pictures ---------------------------------------------------------------------------------
// Each picture loads only when it scrolls into view (`picture(pic)` resolves to a data: URL or
// null). Clicking one shows it larger. A private picture always carries its private mark.
const RIGHTS = { own: 'own', open_licence: 'open licence', permission_held: 'permission held', copyrighted: 'copyrighted' };
const rightsText = r => RIGHTS[r] || (r ? String(r).replace(/_/g, ' ') : 'rights unknown');
const PRIVATE_NOTE = 'Kept private. Rights not held. Not for the website.';
const placeText = p => p.place === 'pitch' ? `pitch ${p.pitch}` : p.place === 'route' ? 'the route' : p.place;

let io = null;
function whenSeen(el, fn) {
  if (typeof IntersectionObserver === 'undefined') { fn(); return; }
  io = io || new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { io.unobserve(e.target); e.target._seen?.(); } }), { rootMargin: '300px' });
  el._seen = fn;
  io.observe(el);
}

export function lazyPic(pic, picture, { cls = 'mp-img', alt } = {}) {
  const box = h('button', { type: 'button', class: `mp-picbox ${cls}${pic.private ? ' is-priv' : ''}`, title: 'Show it larger' }, h('span', { class: 'mp-wait' }, 'Loading picture…'));
  let src = null;
  whenSeen(box, () => {
    if (!picture) { box.firstChild.textContent = 'Picture not loaded here'; return; }
    picture(pic).then(u => {
      src = u;
      clear(box).append(u ? h('img', { src: u, alt: alt ?? (pic.caption || '') }) : h('span', { class: 'mp-wait' }, 'Picture could not be shown'),
        pic.private ? h('span', { class: 'mp-privmark' }, 'Private · not for the website') : null);
    });
  });
  box.addEventListener('click', () => { if (src) bigPic(src, pic); });
  return box;
}

function bigPic(src, pic) {
  const close = () => { lb.remove(); document.removeEventListener('keydown', key, true); };
  const key = e => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
  const lb = h('div', { class: 'mp mp-lightbox', role: 'dialog', 'aria-label': 'Picture, larger', onclick: close },
    h('img', { src, alt: pic.caption || '' }),
    h('div', { class: 'mp-lb-cap' }, picLine(pic), h('span', { class: 'ns' }, ' Click or press Escape to close.')));
  document.addEventListener('keydown', key, true);
  document.body.append(lb);
}

function picLine(p) {
  return [p.caption ? h('span', {}, p.caption, ' ') : null,
    p.topo ? h('span', { class: 'mp-topomark', title: `Called a topo because ${p.topo_by}` }, 'topo') : null, ' ',
    h('span', { class: 'src', title: `Rights: ${rightsText(p.rights)}` }, `${p.site || 'a source'} · ${rightsText(p.rights)}`)];
}

function figure(p, picture) {
  return h('figure', { class: 'mp-fig' + (p.private ? ' is-priv' : '') }, lazyPic(p, picture),
    h('figcaption', {}, picLine(p), p.private ? h('div', { class: 'mp-where' }, `Linked to ${placeText(p)}`) : null));
}

export function picRow(list, picture, title) {
  if (!list?.length) return null;
  return h('div', { class: 'mp-pics' }, title ? h('p', { class: 'mp-pics-h' }, title) : null,
    h('div', { class: 'mp-pics-row' }, list.map(p => figure(p, picture))));
}

// the app only: pictures whose rights are not held, in a strip of their own
export function privateStrip(climb, picture) {
  const list = climb.private?.pictures || [];
  if (!list.length) return null;
  return h('section', { class: 'mp-private' },
    h('h3', {}, 'Private pictures'),
    h('p', { class: 'mp-private-note' }, climb.private.note || PRIVATE_NOTE, ' They are shown here so you can see them. They are not part of the page for the website.'),
    h('div', { class: 'mp-pics-row' }, list.map(p => figure(p, picture))));
}

// -- the card ---------------------------------------------------------------------------------
export function mpCard(climb, { onMore, picture } = {}) {
  const c = climb.card;
  const tile = c.tileImage || climb.private?.tile;   // a private tile only with its private mark on it
  const pic = h('div', { class: 'pic' }, tile ? lazyPic(tile, picture, { cls: 'mp-tile' }) : 'No picture in this record');
  return h('div', { class: 'mp' }, h('div', { class: 'card', dataset: { climb: `${climb.crag_slug}/${climb.route_slug}` } },
    h('span', { class: 'climb-status', title: 'Saving is off in the app', 'aria-hidden': 'true' }, h('i', { class: 'icon-heart-empty' })),
    pic,
    h('div', { class: 'card-body' },
      h('h4', {}, h('span', { class: `flag ${flagClass(climb)}`, 'aria-hidden': 'true' }), c.cliff ? vals(c.cliff) : [ns('crag not stated'), h('small', {}, ` (${climb.crag_slug})`)]),
      h('p', { class: 'card-text' },
        h('span', { class: 'what' }, 'Target Route:'), h('span', { class: 'val' }, vals(c.routeName)), h('br'),
        h('span', { class: 'what' }, 'Grade:'), h('span', { class: 'val' }, c.grade ? [h('span', { class: 'gradeTxt' }, vals(c.grade)), ' ', h('small', {}, '(', gradeSys(c.grade), ')')] : ns()), h('br'),
        h('span', { class: 'what' }, 'Location:'), h('span', { class: 'val' }, place(climb)), h('br'),
        h('span', { class: 'what' }, 'Length:'), h('span', { class: 'val' }, length(c.length, c.pitches)), h('br'),
        h('span', { class: 'what' }, 'Approach:'), h('span', { class: 'val' }, vals(c.approachTime)), h('br'),
        c.project ? [h('span', { class: 'what' }, 'Status:'), h('span', { class: 'val' }, projectMark(climb), ' ', srcMark(first(c.project)))] : null)),
    h('button', { class: 'open-tile', type: 'button', onclick: () => onMore && onMore(climb) }, 'SHOW MORE INFO')));
}

// -- the full page ----------------------------------------------------------------------------
function ring(label, f, { unit = true } = {}) {
  const t = f ? f.values.map(v => `${v.approximate ? 'about ' : ''}${v.text ?? ''}${unit && v.unit ? v.unit : ''}`).join(' or ') : null;
  const title = f ? f.values.map(v => `${label}: ${v.approximate ? 'about ' : ''}${v.text ?? ''}${unit && v.unit ? v.unit : ''} (from ${v.source?.label || 'a source'})`).join('\n') : `${label}: not stated`;
  return h('div', { class: 'info-ring', title },
    h('span', { class: 'grade what' }, label), h('span', { class: 'info-divider' }),
    h('span', { class: 'grade amount' + (t && t.length > 9 ? ' long' : '') }, t || ns()));
}
function single(f, label) {
  const t = f ? f.values.map(v => v.text).join(' or ') : null;
  return t ? h('div', { class: 'info-ring', title: `${label}: ${t} (from ${first(f).source?.label || 'a source'})` }, h('span', { class: 'single-attribute' }, short(t, 40))) : null;
}

function factItem(f, { showLabel = true } = {}) {
  return h('li', {},
    showLabel ? h('span', { class: 'lbl' }, f.label, ': ') : null,
    vals(f), original(f),
    f.values.some(v => v.numbers?.length) ? h('ul', { class: 'numbers' }, f.values.flatMap(v => v.numbers || []).map(n =>
      h('li', {}, `${n.what}: `, n.approximate ? 'about ' : '', String(n.value ?? ''), n.unit ? ` ${n.unit}` : '', n.quote ? h('span', { class: 'ns' }, ` (page: “${short(n.quote, 120)}”)`) : null))) : null);
}

function sentence(climb) {
  const c = climb.card;
  const out = ['This is the route ', h('strong', {}, text(c.routeName) || 'with no stated name'), ' on ', text(c.cliff) || h('span', { class: 'ns' }, 'a crag not stated'), '.'];
  if (c.length) out.push(' It is ', vals(c.length), ' long.');
  if (c.pitches) out.push(' It has ', vals(c.pitches), ' pitches.');
  if (c.grade) out.push(' Graded ', vals(c.grade), ' (', gradeSys(c.grade), ').');
  if (climb.climbData.rock) out.push(' Rock: ', vals(climb.climbData.rock), '.');
  const parts = first(c.grade)?.grade?.parts || {};
  const shown = Object.entries(parts).filter(([k]) => k !== 'free');
  if (shown.length) out.push(' The grade as printed also gives: ', shown.map(([k, v]) => `${k.replace(/_/g, ' ')} ${Array.isArray(v) ? v.map(x => x?.value ?? x).join(', ') : v}`).join(', '), '.');
  return out;
}

const PLAIN = { cliff: 'Crag', routeName: 'Route name', grade: 'Grade', length: 'Length', pitches: 'Pitch count', approachTime: 'Approach time', rock: 'Rock', intro: 'Description', geoLocation: 'Crag position on the map', tileImage: 'Publishable picture', descent: 'Descent' };

export function mpPage(climb, { onClose, picture, miniMap } = {}) {
  const c = climb.card, d = climb.climbData;
  const mapBox = h('div', { class: 'big-card-map' });
  if (c.geoLocation && miniMap) setTimeout(() => miniMap(mapBox, c.geoLocation), 0);
  else mapBox.append(h('div', { class: 'topo-none', style: { height: '200px' } }, 'No position for this crag in the roster'));
  const topo = d.topo ? h('div', { class: 'mp-topo' }, lazyPic(d.topo, picture, { cls: 'crag-hero' }),
    h('p', { class: 'credit' }, picLine(d.topo), h('br'), `Shown as the topo because ${d.topo.topo_by}.`))
    : h('div', { class: 'topo-none' }, d.pictures.length ? 'No publishable picture is stated to be a topo' : 'No publishable picture in this record');
  const routePics = d.pictures.filter(p => p.place === 'route' && p !== d.topo && p.picture !== d.topo?.picture);
  const abseils = d.descent.find(x => x.field === 'descent.abseil_count');
  const aspect = climb.more.find(x => /^conditions\.aspect\./.test(x.field));
  const more = climb.more;
  return h('div', { class: 'mp mp-page' }, h('article', { class: 'main' },
    h('div', { style: { width: '100%', maxHeight: '300px' } }, mapBox),
    h('div', { class: 'container' }, h('div', { class: 'map-card-body' }, h('div', { class: 'big-card-body pull-onto-map' },
      h('div', { class: 'row' }, h('div', { class: 'col-sm' }, h('h1', { tabindex: '-1' },
        h('span', { class: `flag big-flag ${flagClass(climb)}` }),
        text(c.cliff) || h('span', { class: 'ns' }, 'Crag not stated'), ' · ', text(c.routeName) || h('span', { class: 'ns' }, 'name not stated'),
        ' ', projectMark(climb)))),
      h('section', { class: 'row' }, h('div', { class: 'col' }, h('p', {}, d.intro ? [vals(d.intro), original(d.intro)] : ns('No description stated.')))),
      h('div', { class: 'row' },
        h('div', { class: 'col-md-12 col-lg-9 info-ring-holder' },
          ring('Grade', c.grade), ring('Length', c.length), ring('Pitches', c.pitches), ring('Approach', c.approachTime),
          single(aspect, 'Facing'), single(d.rock, 'Rock'),
          abseils ? ring('Abseils', abseils) : null,
          c.project ? h('div', { class: 'info-ring', title: 'The source calls this route a project' }, h('span', { class: 'single-attribute' }, 'Project', h('br'), 'not climbed yet')) : null),
        h('div', { class: 'col-lg-3 col-md-12 social-share' },
          h('p', { class: 'share-tip' }, 'Sharing is off in the app'),
          ['icon-whatsapp', 'icon-twitter', 'icon-facebook', 'icon-mail'].map(i => h('i', { class: i, 'aria-hidden': 'true' })))),
      h('hr'),
      h('section', { class: 'row' }, h('div', { class: 'col' },
        h('h2', {}, 'The Route Topography'),
        h('p', {}, sentence(climb)),
        topo,
        picRow(routePics, picture, 'Pictures'),
        h('aside', {}, h('em', {}, h('small', {}, 'Please note: every value on this page is the curated record as published, with its source. Nothing is converted or worked out. A value the record does not hold reads "not stated". Climbing is dangerous.'))))),
      h('hr'),
      h('section', { class: 'row' }, h('div', { class: 'col' },
        h('h3', {}, 'Approach & Descent Information'),
        d.approach.length ? h('ul', { class: 'fact-list' }, d.approach.map(f => factItem(f))) : h('p', {}, h('strong', {}, 'Approach'), ': ', ns()),
        picRow(d.approachPictures, picture, 'Approach pictures'),
        h('p', {}, h('strong', {}, 'Descent')),
        d.descent.length ? h('ul', { class: 'fact-list' }, d.descent.map(f => factItem(f)))
          : h('p', {}, ns('Descent not stated in this record. Do not climb it from this page.')),
        picRow(d.descentPictures, picture, 'Descent pictures'))),
      h('hr'),
      h('section', { class: 'row' }, h('div', { class: 'col' },
        h('h3', {}, 'Pitch By Pitch Information'),
        d.pitchInfo.length ? d.pitchInfo.map(p => h('div', { class: 'mp-pitch' },
          h('strong', { class: 'pitch-title' }, `Pitch ${p.number} · `, h('span', { class: 'length' }, p.length ? vals(p.length) : ns('length not stated')), ' ',
            h('span', { class: 'pitchGrade' }, p.grade ? vals(p.grade) : ns('grade not stated')),
            p.crux ? [' ', h('span', { class: 'proj', title: 'The page calls this pitch the hardest part of the route' }, 'crux')] : null),
          h('br'), p.description ? [vals(p.description), original(p.description)] : ns('No description stated.'),
          p.other.length ? h('ul', { class: 'fact-list' }, p.other.map(f => factItem({ ...f, label: f.field }))) : null,
          picRow(p.pictures, picture)))
          : h('p', {}, ns('No pitches stated in this record.')))),
      more.length ? [h('hr'), h('section', { class: 'row' }, h('div', { class: 'col' },
        h('h3', {}, 'Protection, conditions and more'),
        h('ul', { class: 'fact-list' }, more.map(f => factItem(f)))))] : null,
      climb.private?.pictures?.length ? [h('hr'), privateStrip(climb, picture)] : null,
      h('hr'),
      h('section', { class: 'row' }, h('div', { class: 'col' },
        h('h3', {}, 'Sources'),
        h('p', {}, 'Where the values on this page came from. Links to outside sites are hidden in the app.'),
        climb.sources.map(s => h('p', {}, h('i', { class: 'icon-tag', 'aria-hidden': 'true' }), s.label, h('small', {}, ` · ${s.values} value${s.values === 1 ? '' : 's'}`))))),
      h('hr'),
      h('aside', { class: 'empty-note' },
        h('p', {}, h('strong', {}, 'Not in this record. '), 'multi-pitch.com shows these, but this record does not state them, so they are left empty.'),
        h('dl', {}, climb.empty.not_stated.map(k => [h('dt', {}, PLAIN[k] || k), h('dd', {}, 'not stated')]),
          Object.entries(climb.empty.no_place).map(([k, why]) => [h('dt', {}, k), h('dd', {}, why)]))),
      h('p', { class: 'credit' }, `Published version ${climb.version} by ${climb.published_by || 'a person'} on ${(climb.published_at || '').slice(0, 10)}. Export view of ${climb.key}.`),
      onClose ? h('p', { style: { textAlign: 'center', marginTop: '2rem' } }, h('button', { class: 'primary-link', type: 'button', onclick: onClose }, 'Back to the map')) : null)))));
}

// A published route drawn the way multi-pitch.com draws a climb: its card (components/card.html)
// and its full page (components/climbCard.js), from the export view of research/export/multipitch.py.
// Every value is a text node. Links multi-pitch.com carries (share, save, weather, maps, shops,
// outside sites) are left out or shown as plain icons. A value the record does not hold reads "not stated".
import { h } from './dom.js';

const ns = (what = 'not stated') => h('span', { class: 'ns' }, what);
const short = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + '…' : s);

function srcMark(v) {
  const s = v.source || {};
  const title = s.kind === 'curator' ? `Entered by a curator${s.label ? ` (${s.label})` : ''}`
    : `From ${s.label || 'a source'}${s.quote ? `: “${short(s.quote, 240)}”` : ''}`;
  const label = s.kind === 'curator' ? 'curator' : (s.label || 'source').replace(/^www\./, '').replace(/\.(com|org|net|es|it|fr|cat)$/, '');
  return h('span', { class: 'src' + (s.kind === 'curator' ? ' cur' : ''), title }, label);
}

// the credit of a value quoted word for word from a page (descent, protection, gear, approach, parking)
const quotedMark = v => h('span', { class: 'src quoted', title: `Quoted word for word from ${v.quote.site}. The words are theirs.` }, `quoted from ${v.quote.site}`);
const markOf = v => (v.quote ? quotedMark(v) : srcMark(v));

function one(v, { unit = true, marks = true } = {}) {
  const txt = v.text == null || v.text === '' ? null : v.text;
  // the page's own words, published as a quotation with the site named
  if (v.quote && txt != null) return [h('q', { class: 'mp-quote' }, txt), ' ', quotedMark(v)];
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

// -- the website's own fields: flags, compass face, approach difficulty, British grade parts --
// A flag ring shows only for a stated yes. Each value keeps its source mark; empty reads "not stated".
const FLAG_RINGS = { tidal: ['Tidal', 'Access'], abseil: ['Abseil', 'stated'], traverse: ['Traverse', ''], boat: ['Boat', 'or swim'],
  polished: ['Polished', 'rock'], loose: ['Loose', 'rock'], seepage: ['Seepage', ''], grassLegdes: ['Grass', 'ledges'] };
const FACE_NAMES = { N: 'North', NE: 'North East', E: 'East', SE: 'South East', S: 'South', SW: 'South West', W: 'West', NW: 'North West' };
const SITE_LABELS = { face: 'Compass face', approachDifficulty: 'Approach difficulty', tradGrade: 'British trad grade', techGrade: 'British tech grade',
  tidal: 'Tidal', seepage: 'Seepage', polished: 'Polished', loose: 'Loose rock', grassLegdes: 'Grass ledges', traverse: 'Traverse', boat: 'Boat or swim', abseil: 'Abseil' };

const siteLines = (label, x) => x.values.map(v => `${label}: ${v.text ?? ''}${v.table ? ` (table ${v.table})` : ''} (${v.source?.kind === 'curator' ? v.source.label : `from ${v.source?.label || 'a source'}`})`).join('\n') + (x.note ? `\n${x.note}` : '');

// one website field as a line: its value, each value's words with the source mark, any note
function siteLine(k, x) {
  if (!x) return [h('span', { class: 'lbl' }, SITE_LABELS[k] || k, ': '), ns()];
  const v = x.values.map((y, i) => [i ? ' · ' : null, y.text != null ? `“${y.text}”` : null, y.stated ? ` (${y.stated})` : null, markOf(y)]);
  const shown = x.value === true ? 'yes' : x.value === false ? 'no' : k === 'approachDifficulty' && x.value ? `${x.value} (${x.values.find(y => y.level)?.level || ''})` : x.value;
  return [h('span', { class: 'lbl' }, SITE_LABELS[k] || k, ': '), shown != null ? h('strong', {}, String(shown)) : ns(), ' ', h('small', {}, v),
    x.note ? h('span', { class: 'ns' }, ` ${x.note}`) : null];
}

function approachLevel(x) {
  if (!x) return ns('difficulty not stated');
  const level = x.values.find(y => y.level)?.level || (typeof x.value === 'number' ? ['', 'easy', 'moderate', 'involved'][x.value] : null);
  return x.value ? [level, markOf(x.values[0])] : [ns('difficulty in words only'), markOf(x.values[0])];
}

const yesFlags = climb => Object.keys(FLAG_RINGS).filter(k => climb.climbData?.[k]?.value === true || climb.card?.[k]?.value === true);

function flagRing(k, x) {
  const [a, b] = FLAG_RINGS[k];
  return h('div', { class: 'info-ring flag-ring', title: siteLines(SITE_LABELS[k], x) }, h('span', { class: 'single-attribute' }, a, h('br'), b));
}

function compassRing(x) {
  return h('div', { class: `info-ring compass ${x.value}`, title: `${FACE_NAMES[x.value]} facing\n${siteLines('Facing', x)}` },
    h('span', { class: 'single-attribute', id: 'face' }, x.value));
}

export function projectMark(climb) {
  return climb.card.project ? h('span', { class: 'proj', title: 'The source calls this route a project: prepared, not climbed yet' }, 'Project: not climbed yet') : null;
}


// -- pictures ---------------------------------------------------------------------------------
// Each picture loads only when it scrolls into view (`picture(pic)` resolves to a data: URL or
// null). Clicking one shows it larger. Every picture carries its tag: credit and rights as recorded.
const RIGHTS = { own: 'own', open_licence: 'open licence', permission_held: 'permission held', copyrighted: 'copyrighted' };
const rightsText = r => RIGHTS[r] || (r ? String(r).replace(/_/g, ' ') : 'rights not recorded');

// the one tag, the same on the tile, the topo, the gallery and the larger view
export function picTag(p) {
  const site = p.credit?.site ?? p.site, stated = p.credit?.stated, printed = p.credit?.printed;
  const txt = p.tag || `${p.rights === 'copyrighted' ? '© ' : ''}${[site || 'site not recorded', stated, printed ? `printed on the picture: ${printed}` : null].filter(Boolean).join(' · ')} · ${rightsText(p.rights)}`;
  const title = `Rights as recorded: ${rightsText(p.rights)}. From ${site || 'a site not recorded'}${stated ? `. The caption or alt text says: ${stated}` : ''}`
    + (printed ? `. Printed on the picture: ${printed}` : '') + (p.credit?.printed_differs ? '. The printed credit does not name the page’s site: check who owns it.' : '')
    + (p.attached_by ? `. Attached to this route by ${p.attached_by} in review.` : '');
  return h('span', { class: 'mp-tag ' + (p.free ? 'free' : 'held') + (p.credit?.printed_differs ? ' differs' : ''), title }, txt);
}

let io = null;
function whenSeen(el, fn) {
  if (typeof IntersectionObserver === 'undefined') { fn(); return; }
  io = io || new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { io.unobserve(e.target); e.target._seen?.(); } }), { rootMargin: '300px' });
  el._seen = fn;
  io.observe(el);
}

export function lazyPic(pic, picture, { cls = 'mp-img', alt } = {}) {
  const wait = h('span', { class: 'mp-wait' }, 'Loading picture…');
  const box = h('button', { type: 'button', class: `mp-picbox ${cls}`, title: 'Show it larger' }, wait, picTag(pic));
  let src = null;
  whenSeen(box, () => {
    if (!picture) { wait.textContent = 'Picture not loaded here'; return; }
    picture(pic).then(u => {
      src = u;
      wait.replaceWith(u ? h('img', { src: u, alt: alt ?? (pic.caption || '') }) : h('span', { class: 'mp-wait' }, 'Picture could not be shown'));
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
    h('div', { class: 'mp-lb-cap' }, picLine(pic), ' ', picTag(pic), h('span', { class: 'ns' }, ' Click or press Escape to close.')));
  document.addEventListener('keydown', key, true);
  document.body.append(lb);
}

function picLine(p) {
  return [p.caption ? h('span', {}, p.caption, ' ') : null,
    p.topo ? h('span', { class: 'mp-topomark', title: `Called a topo because ${p.topo_by}` }, 'topo') : null];
}

function figure(p, picture) {
  return h('figure', { class: 'mp-fig' }, lazyPic(p, picture), h('figcaption', {}, picLine(p)));
}

export function picRow(list, picture, title) {
  if (!list?.length) return null;
  return h('div', { class: 'mp-pics' }, title ? h('p', { class: 'mp-pics-h' }, title) : null,
    h('div', { class: 'mp-pics-row' }, list.map(p => figure(p, picture))));
}

// -- the card ---------------------------------------------------------------------------------
export function mpCard(climb, { onMore, picture } = {}) {
  const c = climb.card;
  const tile = c.tileImage;
  const pic = h('div', { class: 'pic' }, tile ? lazyPic(tile, picture, { cls: 'mp-tile' }) : 'No picture in this record');
  return h('div', { class: 'mp' }, h('div', { class: 'card', dataset: { climb: `${climb.crag_slug}/${climb.route_slug}` } },
    h('span', { class: 'climb-status', title: 'Saving is off in the app', 'aria-hidden': 'true' }, h('i', { class: 'icon-heart-empty' })),
    currencyBanner(climb),
    pic,
    h('div', { class: 'card-body' },
      h('h4', {}, h('span', { class: `flag ${flagClass(climb)}`, 'aria-hidden': 'true' }), c.cliff ? vals(c.cliff) : [ns('crag not stated'), h('small', {}, ` (${climb.crag_slug})`)]),
      h('p', { class: 'card-text' },
        h('span', { class: 'what' }, 'Target Route:'), h('span', { class: 'val' }, vals(c.routeName)), h('br'),
        h('span', { class: 'what' }, 'Grade:'), h('span', { class: 'val' }, c.grade ? [h('span', { class: 'gradeTxt' }, vals(c.grade)), ' ', h('small', {}, '(', gradeSys(c.grade), ')')] : ns()), h('br'),
        h('span', { class: 'what' }, 'Location:'), h('span', { class: 'val' }, place(climb)), h('br'),
        h('span', { class: 'what' }, 'Length:'), h('span', { class: 'val' }, length(c.length, c.pitches)), h('br'),
        h('span', { class: 'what' }, 'Approach:'), h('span', { class: 'val' }, vals(c.approachTime), ' · ', approachLevel(c.approachDifficulty)), h('br'),
        yesFlags(climb).length ? [h('span', { class: 'what' }, 'Stated:'), h('span', { class: 'val' }, yesFlags(climb).map(k => h('span', { class: 'mp-flag', title: siteLines(SITE_LABELS[k], climb.climbData[k]) }, SITE_LABELS[k]))), h('br')] : null,
        c.project ? [h('span', { class: 'what' }, 'Status:'), h('span', { class: 'val' }, projectMark(climb), ' ', srcMark(first(c.project)))] : null)),
    h('button', { class: 'open-tile', type: 'button', onclick: () => onMore && onMore(climb) }, 'SHOW MORE INFO')));
}

// -- the full page ----------------------------------------------------------------------------
function ring(label, f, { unit = true } = {}) {
  // a quoted value keeps its quote marks, and its title names the site it is quoted from
  const words = v => v.quote ? `“${v.text ?? ''}”` : `${v.approximate ? 'about ' : ''}${v.text ?? ''}${unit && v.unit ? v.unit : ''}`;
  const t = f ? f.values.map(words).join(' or ') : null;
  const title = f ? f.values.map(v => `${label}: ${words(v)} (${v.quote ? `quoted from ${v.quote.site}` : `from ${v.source?.label || 'a source'}`})`).join('\n') : `${label}: not stated`;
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

const PLAIN = { cliff: 'Crag', routeName: 'Route name', grade: 'Grade', length: 'Length', pitches: 'Pitch count', approachTime: 'Approach time', rock: 'Rock', intro: 'Description', geoLocation: 'Crag position on the map', tileImage: 'Picture', descent: 'Descent' };

export function mpPage(climb, { onClose, picture, miniMap } = {}) {
  const c = climb.card, d = climb.climbData;
  const mapBox = h('div', { class: 'big-card-map' });
  if (c.geoLocation && miniMap) setTimeout(() => miniMap(mapBox, c.geoLocation), 0);
  else mapBox.append(h('div', { class: 'topo-none', style: { height: '200px' } }, 'No position for this crag in the roster'));
  const topo = d.topo ? h('div', { class: 'mp-topo' }, lazyPic(d.topo, picture, { cls: 'crag-hero' }),
    h('p', { class: 'credit' }, picLine(d.topo), h('br'), `Shown as the topo because ${d.topo.topo_by}.`))
    : h('div', { class: 'topo-none' }, d.pictures.length ? 'No picture is stated to be a topo' : 'No picture in this record');
  const routePics = d.pictures.filter(p => p.place === 'route' && p !== d.topo && p.picture !== d.topo?.picture);
  const abseils = d.descent.find(x => x.field === 'descent.abseil_count');
  const aspect = climb.more.find(x => /^conditions\.aspect\./.test(x.field));
  const more = climb.more;
  return h('div', { class: 'mp mp-page' }, h('article', { class: 'main' },
    h('div', { style: { width: '100%', maxHeight: '300px' } }, mapBox),
    h('div', { class: 'container' }, h('div', { class: 'map-card-body' }, h('div', { class: 'big-card-body pull-onto-map' },
      currencyBanner(climb, { full: true }),
      h('div', { class: 'row' }, h('div', { class: 'col-sm' }, h('h1', { tabindex: '-1' },
        h('span', { class: `flag big-flag ${flagClass(climb)}` }),
        text(c.cliff) || h('span', { class: 'ns' }, 'Crag not stated'), ' · ', text(c.routeName) || h('span', { class: 'ns' }, 'name not stated'),
        ' ', projectMark(climb)))),
      h('section', { class: 'row' }, h('div', { class: 'col' }, h('p', {}, d.intro ? [vals(d.intro), original(d.intro)] : ns('No description stated.')))),
      h('div', { class: 'row' },
        h('div', { class: 'col-md-12 col-lg-9 info-ring-holder' },
          ring('Grade', c.grade), ring('Length', c.length), ring('Pitches', c.pitches), ring('Approach', c.approachTime),
          d.face?.value ? compassRing(d.face) : single(aspect, 'Facing'), single(d.rock, 'Rock'),
          abseils ? ring('Abseils', abseils) : null,
          yesFlags(climb).map(k => flagRing(k, d[k])),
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
      h('hr'),
      h('section', { class: 'row' }, h('div', { class: 'col' },
        h('h3', {}, 'Website fields'),
        h('p', {}, 'Filled only from a page’s own words or a person’s entry. A flag no page states reads "not stated", never "no".'),
        h('ul', { class: 'fact-list' }, Object.keys(SITE_LABELS).map(k => h('li', {}, siteLine(k, d[k])))))),
      h('hr'),
      h('section', { class: 'row', id: 'guidebooks' }, h('div', { class: 'col' },
        h('h3', {}, 'Guidebooks'),
        d.guideBooks?.length ? d.guideBooks.map(b => h('p', {}, h('strong', { class: 'guide-name' }, b.title),
          [b.author, b.publisher, b.year].some(Boolean) ? ` · ${[b.author, b.publisher, b.year].filter(Boolean).join(', ')}` : null,
          b.page ? ` · page ${b.page}` : null, b.isbn ? h('small', {}, ` · ISBN as recorded: ${b.isbn}`) : null,
          h('br'), h('small', { class: 'ns' }, b.from)))
          : h('p', {}, ns('No guidebook in the research’s list.')))),
      h('hr'),
      h('section', { class: 'row', id: 'references' }, h('div', { class: 'col' },
        h('h3', {}, 'References'),
        h('p', {}, 'The pages the values came from. Addresses are shown as text: links to outside sites are hidden in the app.'),
        d.references?.length ? d.references.map(r => h('p', { class: 'reference' }, h('strong', {}, r.site || 'a page'),
          r.url ? h('small', {}, ` · ${r.url}`) : h('small', { class: 'ns' }, ' · address not recorded'),
          r.values ? h('small', {}, ` · ${r.values} value${r.values === 1 ? '' : 's'}`) : h('small', { class: 'ns' }, ` · ${r.from}`)))
          : h('p', {}, ns('No value came from a page.')))),
      h('hr'),
      h('section', { class: 'row' }, h('div', { class: 'col' },
        h('h3', {}, 'Sources'),
        h('p', {}, 'Where the values on this page came from. Links to outside sites are hidden in the app.'),
        climb.sources.map(s => h('p', {}, h('i', { class: 'icon-tag', 'aria-hidden': 'true' }), s.label, h('small', {}, ` · ${s.values} value${s.values === 1 ? '' : 's'}`))))),
      h('hr'),
      h('aside', { class: 'empty-note' },
        h('p', {}, h('strong', {}, 'Not in this record. '), 'multi-pitch.com shows these, but this record does not state them, so they are left empty.'),
        h('dl', {}, climb.empty.not_stated.map(k => [h('dt', {}, PLAIN[k] || k), h('dd', {}, 'not stated')]),
          Object.entries(climb.empty.website || {}).map(([k, why]) => [h('dt', {}, SITE_LABELS[k] || k), h('dd', {}, why)]),
          Object.entries(climb.empty.no_place).map(([k, why]) => [h('dt', {}, k), h('dd', {}, why)]))),
      h('p', { class: 'credit' }, `Published version ${climb.version} by ${climb.published_by || 'a person'} on ${(climb.published_at || '').slice(0, 10)}. Export view of ${climb.key}.`),
      onClose ? h('p', { style: { textAlign: 'center', marginTop: '2rem' } }, h('button', { class: 'primary-link', type: 'button', onclick: onClose }, 'Back to the map')) : null)))));
}

// -- is it still current? (research/stages/outofdate.py) ----------------------------------------
// A route whose basis changed after publishing, or whose draft moved, or published before the
// check existed, carries a banner. Nothing on the route changes by itself.
export function currencyBanner(climb, { full = false } = {}) {
  const c = climb.currency;
  if (!c || c.state === 'current') return null;
  return h('div', { class: `mp-stale ${c.state}`, role: 'status' }, h('b', {}, c.banner),
    full && c.changes?.length ? h('ul', {}, c.changes.slice(0, 8).map(t => h('li', {}, t))) : null);
}

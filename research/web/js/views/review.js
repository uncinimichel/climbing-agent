// Review: the list of drafts, and one draft. Evidence on the left (the linked map and the
// captured text, escaped), the decision on the right. Disagreements first, agreed fields
// collapsed, pitches, approach and parking with their map features, then the descent
// ledger, which works differently: nothing prefilled, nothing suggested, every fact quoted.
import { call } from '../api.js';
import { h, clear, chip, toast, confirmDlg, fmtVal, fmtField, humanField, short, srcTag, curTag, ago, kbd, fmtDate, highlight, about } from '../dom.js';
import { state, refresh, href, go, setQuery } from '../app.js';
import { evidencePane, pictureList, pictureStrip, thumb } from '../evidence.js';
import { startStage } from '../runs.js';
import { frame, stepLink } from '../shell.js';
import { makeMap, featureLayer, setHot, lineStyle } from '../map.js';

// The English reading aid: always in the page when one exists, closed until clicked,
// so the source's own words are read first. A missing translation says why.
function mtAid(c, original) {
  if (c.english && c.english !== original && c.english !== c.value)
    return h('details', { class: 'dq-mt' },
      h('summary', { class: 'mt-lab', title: 'Machine translation: a reading aid, it may be wrong' }, 'English · machine translation'),
      h('p', { lang: 'en' }, c.english));
  return c.english_note ? h('div', { class: 'dq-mt none' }, h('span', { class: 'mt-lab' }, c.english_note)) : null;
}

// Have the reading agents been scored on this value's site? (research/sources.py) Words, not
// colour: "source not measured" is a small neutral chip; the other two states are quiet text.
// It is a note to read the quote; it never changes what can be picked, least of all the descent.
const KIND_NOTE = 'The reading agents have no score on this site, but they have one on its kind of source';
export function measuredMark(chk) {
  if (!chk || chk.state === 'by scraper') return null;
  const when = chk.stored === false ? ' (worked out now; the draft predates the mark)' : '';
  if (chk.state === 'source not measured')
    return h('span', { class: 'chip unmeasured', title: (chk.title || 'The reading agents have never been scored on pages from this site. Check the quote.') + when }, 'source not measured');
  if (chk.state === 'kind measured')
    return h('span', { class: 'mmark', title: `${KIND_NOTE} (${chk.kind}).${when}` }, `kind measured · ${chk.kind}`);
  return h('span', { class: 'mmark', title: `The reading agents have their own score on ${chk.domain}${chk.domain_n ? ` (${chk.domain_n} test pages)` : ''}.${when}` }, 'measured');
}

const srcOfKey = k => (k.match(/\/(?:extract|capture)\/([^/]+)\//) || [])[1] || '?';
const OOD_WORDS = { out_of_date: 'out of date', orphaned: 'gone from the draft', new_information: 'with new information', left_behind: 'left behind', not_known: 'not known if current' };
const OOD_TITLE = { out_of_date: 'Out of date.', orphaned: 'Gone.', new_information: 'New information.' };
const OOD_SAY = { out_of_date: ' What this decision rests on changed since it was made.', orphaned: ' What this decision rests on is no longer in the draft.', new_information: ' A source added something since this was decided.' };
const DESCENT_LABEL = { not_decided: 'not decided', marked_not_stated: 'marked not stated', stated_open: 'stated, open', decided: 'decided' };

export async function render(ctx) {
  if (ctx.rest && ctx.rest.length >= 2) return renderDraft(ctx);
  return renderList(ctx);
}

// -- list of drafts ----------------------------------------------------------------
// Drawn in the shared frame (js/shell.js): the drafts in the middle, what the picked one
// still needs beside it, "Open" in the action bar. Nothing is decided on this screen.
const LIST_STEP = { ready: 'routes_to_publish', outofdate: 'decisions_out_of_date' };
async function renderList({ rid, main, query, isCurrent }) {
  let show = ['open', 'disputed', 'ready', 'published', 'outofdate'].includes(query.show) ? query.show : 'open';
  const kind = LIST_STEP[show] || 'drafts_to_review';
  const f = frame(main, { kind, eyebrow: show === 'ready' ? 'Publish' : 'Review', title: 'Drafts', wide: true });
  const rows = (await call('web.drafts', { research_id: rid })).drafts;
  if (!isCurrent()) return;
  const ready = new Set(state.inbox?.waiting_for_human.find(i => i.kind === 'routes_to_publish')?.items || []);
  let selKey = null;
  // what you are interested in: only changes what is listed, never what is researched
  const want = { kind: '', aspect: '', terrain: '', minLen: '', minPitch: '' };
  const interest = r => { const L = r.labels || {};
    if (want.kind === 'none' ? (L.kinds || []).length : want.kind && !(L.kinds || []).includes(want.kind)) return false;
    if (want.aspect && !(L.aspects || []).includes(want.aspect)) return false;
    if (want.terrain && !(L.terrain || []).includes(want.terrain)) return false;
    if (want.minLen && !(L.length_m >= Number(want.minLen))) return false;
    if (want.minPitch && !((L.pitches ?? r.pitches) >= Number(want.minPitch))) return false;
    return true; };
  const look = r => (r.out_of_date?.needs_a_look || 0) > 0 || ['out_of_date', 'left_behind'].includes(r.published_state);
  const is = { open: () => true, disputed: r => r.disputed > 0, ready: r => ready.has(r.key), published: r => !!r.published, outofdate: look };
  const sorted = () => rows.filter(r => interest(r) && is[show](r)).sort((a, b) => b.open_disputes - a.open_disputes || b.sources - a.sources || a.key.localeCompare(b.key));
  const linkOf = r => href(rid, `review/${r.crag}/${r.route}`);
  const descentChip = r => chip(DESCENT_LABEL[r.descent], r.descent === 'not_decided' || r.descent === 'stated_open' ? 's-failed' : 's-captured');

  function draw() {
    const y = f.work.scrollTop;
    clear(f.work);
    const list = sorted();
    if (!list.some(r => r.key === selKey)) selKey = list[0]?.key || null;
    f.setCount({ text: `${rows.length} drafts` });
    f.setAsk(show === 'ready' ? 'These drafts have their descent and every disagreement decided. Open one to go through its publish checklist.'
      : 'Open a draft to decide its fields. Every draft needs you on the descent; nothing about a descent is ever filled in for you.');
    // the one banner for this list; every such draft keeps its own "ungated" mark in its row
    const ung = rows.filter(r => r.ungated).length;
    if (ung) f.setWarning(h('b', {}, `${ung} drafts depend on ungated agent output. `), 'They were built from extraction or matching by an agent that has not passed its eval. You can review them; publishing asks you to accept that explicitly.');
    else f.setWarning();
    f.setTags([{ id: 'open', label: 'All', n: rows.length }, { id: 'disputed', label: 'With disagreements', n: rows.filter(is.disputed).length },
      { id: 'ready', label: 'Ready to publish', n: ready.size }, { id: 'published', label: 'Published', n: rows.filter(is.published).length },
      { id: 'outofdate', label: 'Out of date', n: rows.filter(look).length }],
    show, id => { if (!id || id === show) return; show = id; selKey = null; setQuery({ show: id }); f.work.scrollTop = 0; draw(); });
    f.setMenu([
      { label: 'Rewrite drafts (normalise)…', fn: () => startStage(rid, 'normalise.run', { onDone: () => go(href(rid, 'review')) }) },
      { label: 'Pictures to place', fn: () => go(href(rid, 'pictures')) },
    ]);
    const again = () => { selKey = null; draw(); };
    f.work.append(h('div', { class: 'fr-find filters interest' }, h('span', { class: 'eyebrow' }, 'Show only'),
      h('select', { class: 'inp', 'aria-label': 'kind of climbing', onchange: e => { want.kind = e.target.value; again(); } },
        [['', 'any kind'], ...[...new Set(rows.flatMap(r => r.labels?.kinds || []))].sort().map(k => [k, k]), ['none', 'kind not stated']].map(([v, t]) => h('option', { value: v, selected: want.kind === v }, t))),
      h('select', { class: 'inp', 'aria-label': 'aspect', onchange: e => { want.aspect = e.target.value; again(); } },
        [['', 'any aspect'], ...['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'].filter(a => rows.some(r => (r.labels?.aspects || []).includes(a))).map(a => [a, `faces ${a}`])].map(([v, t]) => h('option', { value: v, selected: want.aspect === v }, t))),
      h('select', { class: 'inp', 'aria-label': 'shape of the rock', title: 'Tagged by code from the words of the descriptions: a filter, never a statement of a source', onchange: e => { want.terrain = e.target.value; again(); } },
        [['', 'any rock shape'], ...[...new Set(rows.flatMap(r => r.labels?.terrain || []))].sort().map(k => [k, k])].map(([v, t]) => h('option', { value: v, selected: want.terrain === v }, t))),
      h('label', {}, 'at least ', h('input', { class: 'inp', type: 'number', min: 0, style: { width: '74px' }, value: want.minLen, placeholder: 'm', 'aria-label': 'minimum length in metres', onchange: e => { want.minLen = e.target.value; again(); } }), ' m'),
      h('label', {}, 'at least ', h('input', { class: 'inp', type: 'number', min: 0, style: { width: '60px' }, value: want.minPitch, 'aria-label': 'minimum pitches', onchange: e => { want.minPitch = e.target.value; again(); } }), ' pitches'),
      h('span', { class: 'muted', style: { fontSize: '12px' } }, `${list.length} of ${rows.length} shown.`)));
    f.work.append(list.length ? h('table', { class: 'tbl', style: { margin: '6px 0' } },
      h('thead', {}, h('tr', {}, h('th', { style: { paddingLeft: '22px' } }, 'Route'), h('th', {}, 'Crag'), h('th', { class: 'num' }, 'Sources'),
        h('th', { class: 'num' }, 'Open / disputed'), h('th', {}, 'Descent'), h('th', {}, 'Gate'), h('th', {}, 'Published'))),
      h('tbody', {}, list.map(r => h('tr', { class: 'click' + (r.key === selKey ? ' on' : ''), dataset: { id: r.key }, onclick: e => { if (!e.target.closest('a')) select(r.key); } },
        h('td', { style: { paddingLeft: '22px', fontWeight: 600 } }, h('a', { href: linkOf(r), title: 'Open this draft' }, r.name || r.route), r.labels?.warnings?.length ? [' ', chip('warning', 's-failed')] : null),
        h('td', { class: 'muted' }, r.crag_name || r.crag), h('td', { class: 'num' }, String(r.sources)),
        h('td', { class: 'num', style: r.open_disputes ? { color: 'var(--conf)' } : null }, `${r.open_disputes} / ${r.disputed}`),
        h('td', {}, descentChip(r)),
        h('td', {}, r.ungated ? chip('ungated', 'gate') : ''),
        h('td', {}, r.out_of_date?.needs_a_look ? [chip('look again', 's-failed'), ' '] : null,
          r.published ? `v${r.published.version}${r.published_state && r.published_state !== 'current' ? ` · ${OOD_WORDS[r.published_state]}` : ''}` : ready.has(r.key) ? h('a', { href: href(rid, `publish/${r.crag}/${r.route}`) }, 'publish') : '')))))
      : h('div', { class: 'empty' }, h('b', {}, 'No drafts here.'), show === 'ready' ? 'Nothing is ready to publish yet: decide the descent and every disagreement first.' : 'Pick another filter.'));
    f.work.append(h('div', { class: 'fr-list-foot' }, about('review', h('p', {}, 'Most disagreements first, then most sources. A draft is ready to publish once its disputes and its descent are decided.'),
      h('p', {}, 'A route whose sources state no length is hidden by a length filter; "kind not stated" lists the routes no source names a kind for.'))));
    f.work.scrollTop = y;
    drawPicked(true);
  }

  // picking a draft moves the mark and fills the panel beside; the list is not drawn again
  function select(key, reveal = false) { if (key === selKey) return; selKey = key; drawPicked(reveal); }
  function drawPicked(reveal = false) {
    const list = sorted(), i = list.findIndex(r => r.key === selKey), r = list[i];
    f.work.querySelectorAll('tr.on').forEach(e => e.classList.remove('on'));
    const el = selKey ? f.work.querySelector(`tr[data-id="${CSS.escape(selKey)}"]`) : null;
    if (el) { el.classList.add('on'); if (reveal) el.scrollIntoView({ block: 'nearest' }); }
    const before = stepLink(rid, kind, -1), after = stepLink(rid, kind, 1);
    f.setNav({
      pos: list.length && i >= 0 ? `${i + 1} / ${list.length}` : '',
      prev: i > 0 ? () => select(list[i - 1].key, true) : null,
      next: i >= 0 && i < list.length - 1 ? () => select(list[i + 1].key, true) : null,
      prevStep: before && { name: before.name, go: () => go(before.hash) },
      nextStep: after && { name: after.name, go: () => go(after.hash) },
    });
    if (!r) { f.setBeside(h('div', { class: 'fr-b' }, h('p', { class: 'muted' }, 'No draft is picked.')), null); f.setActions([]); return; }
    const ood = r.out_of_date?.needs_a_look ? [...Object.entries(r.out_of_date.counts || {}).map(([s, n]) => `${n} ${OOD_WORDS[s] || s}`), ...(r.out_of_date.upstream || [])] : [];
    // beside: what this draft still needs. Nothing here is hidden behind a hover.
    f.setBeside(h('div', { class: 'fr-b' }, h('div', { class: 'eyebrow' }, r.crag_name || r.crag), h('p', { class: 'fr-what' }, h('b', {}, r.name || r.route)),
      r.labels?.warnings?.length ? h('div', { class: 'fr-alert' }, h('b', {}, 'A source warns about this route. '), r.labels.warnings.join(' · ')) : null,
      ood.length ? h('div', { class: 'fr-alert soft' }, h('b', {}, 'Look again: '), 'something this draft rests on changed.', h('ul', {}, ood.map(t => h('li', {}, t)))) : null,
      h('dl', { class: 'kv' },
        h('dt', {}, 'Descent'), h('dd', {}, descentChip(r)),
        h('dt', {}, 'Disagreements'), h('dd', {}, `${r.open_disputes} open of ${r.disputed}`),
        h('dt', {}, 'Sources'), h('dd', {}, String(r.sources)),
        h('dt', {}, 'Gate'), h('dd', {}, r.ungated ? [chip('ungated', 'gate'), ' built on output of an agent that has not passed its eval'] : 'gated'),
        h('dt', {}, 'Published'), h('dd', {}, r.published ? `version ${r.published.version}${r.published_state && r.published_state !== 'current' ? ` · ${OOD_WORDS[r.published_state]}` : ''}` : ready.has(r.key) ? 'not yet; ready to publish' : 'not yet')),
      h('p', { class: 'note' }, 'Every draft needs a human on the descent: pick a source’s quoted statement, enter it yourself, or mark that no source states it. Nothing about the descent is ever filled in for you.')), r.key);
    const pub = ready.has(r.key) && !r.published;
    f.setActions([
      show === 'ready' && pub ? { label: 'Open its publish checklist', key: 'a', hint: 'open the checklist', tone: 'primary', fn: () => go(href(rid, `publish/${r.crag}/${r.route}`)) }
        : { label: 'Open this draft', key: 'a', hint: 'open the draft', tone: 'primary', fn: () => go(linkOf(r)) },
      show === 'ready' && pub ? { label: 'Open this draft', fn: () => go(linkOf(r)) } : pub ? { label: 'Open its publish checklist', fn: () => go(href(rid, `publish/${r.crag}/${r.route}`)) } : null,
    ]);
    f.setExtraKeys([['Enter', 'open', () => go(linkOf(r))]]);
  }
  draw();
}

const POINT_KINDS = [['route_start', 'approach', 'route start'], ['parking', 'parking', 'parking'], ['belay_anchor', 'other', 'belay anchor'],
  ['abseil_anchor', 'descent', 'abseil anchor'], ['top_out', 'descent', 'top-out'], ['other', 'other', 'other point']];
const LINE_KINDS = [['approach_path', 'approach', 'approach path'], ['descent_path', 'descent', 'descent line'], ['other', 'other', 'other line']];
const DESCENT_NAMES = { 'descent.method': 'Descent category (earlier extraction)', 'descent.text': 'Descent, as written', 'descent.abseil_count': 'Number of abseils', 'descent.rope_length': 'Rope length needed' };
function descentName(field, pitch) {
  let n = DESCENT_NAMES[field];
  if (!n) {
    let m;
    if ((m = field.match(/^descent\.methods\.(\d+)$/))) n = `Way down ${m[1]}`;
    else if ((m = field.match(/^descent\.stations\.(\d+)$/))) n = `Stations mention ${m[1]}`;
    else if ((m = field.match(/^descent\.abseil\.(\d+)\.(length|anchor)$/))) n = `Abseil ${m[1]} · ${m[2]}`;
    else if ((m = field.match(/^descent\.step\.(\d+)$/))) n = `Descent step ${m[1]}`;
    else n = humanField(field);
  }
  return pitch != null ? `Pitch ${pitch} · ${n}` : n;
}
const stableKey = k => String(k || '').replace(/\/extract-\d+\//, '/');
const fold = s => String(s ?? '').toLowerCase().replace(/[\s„“”"«»‚‘’']+/g, ' ').trim();

async function renderDraft({ rid, main, rest, query, isCurrent }) {
  const [crag, route] = rest;
  const args = { research_id: rid, crag, route };
  let v = await call('review.get', args);
  const draftList = (await call('web.drafts', { research_id: rid })).drafts;
  const audit = await call('web.audit', { research_id: rid }).catch(() => ({ findings: [] }));
  const remarks = audit.findings.filter(f => f.draft && f.draft.crag === crag && f.draft.route === route);
  if (!isCurrent()) return;
  const recs = new Map();
  const loadRecs = async () => {
    const keys = [...new Set(allViews(v).flatMap(f => f.candidates.map(c => c.record)).concat(allFeatures(v).map(f => f.record).filter(Boolean)))].filter(k => !recs.has(k));
    if (keys.length) (await call('web.records', { research_id: rid, keys })).records.forEach(r => recs.set(r.key, r));
  };
  await loadRecs();

  // The shared frame (js/shell.js): the decisions in the middle, the evidence (the map and the
  // captured text) beside them. Every decision control stays inside its own card; the action
  // bar only opens other screens. Nothing here answers the descent block.
  const fr = frame(main, { kind: 'drafts_to_review', eyebrow: 'Review', title: route, wide: true });
  main.style.gridTemplateColumns = '248px minmax(540px,1.12fr) minmax(400px,1fr)';
  const mapBox = h('div', { class: 'lmap' });
  const mapTools = h('div', { class: 'map-tools' });
  const mapNote = h('div', { class: 'map-note' });
  const ev = evidencePane(rid, { emptyText: 'Hover or pick a value on the right to see the page it came from, with the quote marked and the page’s pictures above it.' });
  const evPane = h('div', { class: 'ev', style: { height: '100%', borderRight: 0 } }, h('div', { class: 'ev-map' }, mapTools, mapBox, mapNote), ev.el);
  const dec = fr.work;
  fr.side.style.overflow = 'hidden';
  fr.setBeside(evPane, 'evidence');      // mounted once: it follows the picked field, it is never rebuilt

  // -- the map: source features appear by themselves; the curator draws, moves, deletes ----
  const map = makeMap(mapBox, { center: [state.brief.place.lat, state.brief.place.lon], zoom: 13 });
  const L = window.L;
  const layers = new Map();
  const featLayer = map ? L.layerGroup().addTo(map) : null;
  const drawLayer = map ? L.layerGroup().addTo(map) : null;
  let mode = null; // {type:'point'|'line', preset?:{kind,section}, pts:[]} while drawing; {type:'edit', id} while moving a line
  let fitted = false;

  const who = f => f.origin === 'placed_by_curator'
    ? (f.record ? `moved by ${f.placed_by?.name || 'curator'} (first stated by ${sourceLabel(f.record)})` : `placed by ${f.placed_by?.name || 'curator'}`)
    : `from source ${sourceLabel(f.record)}`;
  const kindName = k => k.replace(/_/g, ' ');

  function featurePopup(f) {
    const isLine = f.geometry?.type === 'LineString';
    return h('div', { class: 'fpop' },
      h('b', {}, kindName(f.kind)), f.label ? h('div', {}, f.label) : null,
      h('div', { style: { margin: '4px 0' } }, f.origin === 'placed_by_curator' ? curTag(who(f)) : srcTag(who(f))),
      f.evidence?.[0]?.quote ? h('div', { class: 'q2' }, `“${short(f.evidence[0].quote, 160)}”`) : null,
      h('div', { class: 'row wrap', style: { marginTop: '6px' } },
        isLine ? h('button', { class: 'btn small', onclick: () => { map.closePopup(); startEdit(f); } }, 'Move points') : h('span', { class: 'muted', style: { fontSize: '11.5px' } }, 'Drag the marker to move it.'),
        f.origin === 'from_source' && f.decision?.op !== 'keep' ? h('button', { class: 'btn small', onclick: () => { map.closePopup(); decide({ op: 'keep_feature', feature_id: f.id }, 'Kept the feature as the source states it'); } }, 'Keep') : null,
        h('button', { class: 'btn small danger', onclick: () => { map.closePopup(); delFeature(f); } }, 'Delete')));
  }

  function drawMap() {
    if (!map) return;
    featLayer.clearLayers(); layers.clear();
    const feats = allFeatures(v).filter(f => !f.deleted);
    for (const f of feats) {
      const l = featureLayer(f, { draggable: f.geometry?.type === 'Point' });
      if (!l) continue;
      l.addTo(featLayer).bindTooltip(`${kindName(f.kind)}${f.label ? ': ' + f.label : ''} · ${who(f)}`);
      l.bindPopup(() => featurePopup(f), { minWidth: 220, maxWidth: 300 });
      l.on('mouseover', () => hotFeature(f.id, true)).on('mouseout', () => hotFeature(f.id, false));
      if (l.dragging) l.on('dragend', () => movePoint(f, l));
      layers.set(f.id, l);
    }
    const g = [...layers.values()];
    if (g.length && !fitted) { map.fitBounds(L.featureGroup(g).getBounds().pad(0.4), { maxZoom: 16 }); fitted = true; }
    drawTools();
    const placed = feats.filter(f => f.origin === 'placed_by_curator').length;
    clear(mapNote).append(
      h('span', { class: 'map-legend', style: { padding: 0 } }, srcTag('from source'), curTag('placed by curator'),
        h('span', { class: 'muted' }, g.length ? `${g.length - placed} from sources · ${placed} placed by a curator` : 'No source states a position. Anything you draw is saved as placed by you.')));
  }

  function drawTools() {
    clear(mapTools);
    if (mode?.type === 'point' || mode?.type === 'line') {
      const n = mode.pts.length;
      mapTools.append(h('div', { class: 'mt-live' },
        h('b', {}, mode.type === 'point' ? `Click the map to place ${mode.preset ? 'the ' + kindName(mode.preset.kind) : 'a point'}` : `Drawing ${mode.preset ? 'the ' + kindName(mode.preset.kind) : 'a line'}: click to add points (${n} so far)`),
        h('span', { class: 'spacer' }),
        mode.type === 'line' ? [h('button', { class: 'btn small', disabled: !n, onclick: undoPoint }, 'Undo point'),
          h('button', { class: 'btn small primary', disabled: n < 2, onclick: finishLine }, 'Finish line', h('span', { class: 'k' }, '↵'))] : null,
        h('button', { class: 'btn small', onclick: cancelDraw }, 'Cancel', h('span', { class: 'k' }, 'Esc'))));
      return;
    }
    if (mode?.type === 'edit') {
      mapTools.append(h('div', { class: 'mt-live' }, h('b', {}, 'Drag the white handles to move the line’s points.'), h('span', { class: 'spacer' }),
        h('button', { class: 'btn small primary', onclick: saveEdit }, 'Save the new line'), h('button', { class: 'btn small', onclick: cancelDraw }, 'Cancel', h('span', { class: 'k' }, 'Esc'))));
      return;
    }
    mapTools.append(h('span', { class: 'eyebrow' }, 'Draw'),
      h('button', { class: 'btn small', onclick: () => startDraw('point') }, h('span', { class: 'mk-cur ico' }), 'Point'),
      h('button', { class: 'btn small', onclick: () => startDraw('line') }, h('span', { class: 'ln-cur ico' }), 'Line'),
      h('span', { class: 'muted', style: { fontSize: '11.5px' } }, 'Click a feature to keep, move or delete it.'),
      h('span', { class: 'spacer' }),
      h('button', { class: 'btn small', 'aria-pressed': String(big), title: 'Swap the captured text for a large map (m)', onclick: () => setBig(!big) }, big ? 'Show the page text' : 'Large map'));
  }
  let big = false;
  function setBig(on) {
    big = on;
    evPane.classList.toggle('bigmap', on);
    drawTools();
    if (map) { map.invalidateSize(); setTimeout(() => map.invalidateSize(), 60); }
  }

  function startDraw(type, preset = null) {
    if (!map) return;
    cancelDraw(false);
    mode = { type, preset, pts: [] };
    evPane.classList.add('placing');
    drawTools();
    mapBox.scrollIntoView({ block: 'nearest' });
  }
  function cancelDraw(redraw = true) {
    mode = null; drawLayer?.clearLayers(); evPane.classList.remove('placing');
    if (redraw) drawMap();
  }
  function sketch() {
    drawLayer.clearLayers();
    if (!mode?.pts) return;
    const ll = mode.pts.map(([lon, lat]) => [lat, lon]);
    if (ll.length > 1) L.polyline(ll, lineStyle('placed_by_curator')).addTo(drawLayer);
    ll.forEach(p => L.circleMarker(p, { radius: 4, color: getComputedStyle(document.documentElement).getPropertyValue('--cur-line').trim(), weight: 2, fillOpacity: 1, fillColor: '#fff' }).addTo(drawLayer));
  }
  function undoPoint() { mode.pts.pop(); sketch(); drawTools(); }
  async function finishLine() {
    if (!mode || mode.pts.length < 2) return;
    const m = mode;
    const ok = await askFeature('line', m.preset, m.pts.length);
    if (!ok) return; // keep drawing
    cancelDraw(false);
    await decide({ op: 'add_feature', section: ok.section, kind: ok.kind, geometry: { type: 'LineString', coordinates: m.pts }, ...ok.extra }, `Line saved as placed by you (${m.pts.length} points)`);
  }
  if (map) {
    map.on('click', async e => {
      if (!mode || mode.type === 'edit') return;
      const pt = [+e.latlng.lng.toFixed(6), +e.latlng.lat.toFixed(6)];
      if (mode.type === 'line') { mode.pts.push(pt); sketch(); drawTools(); return; }
      const m = mode;
      m.pts = [pt]; sketch();
      const ok = await askFeature('point', m.preset, 1, e.latlng);
      if (!ok) { m.pts = []; sketch(); return; }
      cancelDraw(false);
      await decide({ op: 'add_feature', section: ok.section, kind: ok.kind, geometry: { type: 'Point', coordinates: pt }, ...ok.extra }, 'Point saved as placed by you');
    });
    map.doubleClickZoom.disable();
    map.on('dblclick', () => { if (mode?.type === 'line') finishLine(); });
  }

  async function askFeature(type, preset, n, latlng) {
    const kinds = type === 'point' ? POINT_KINDS : LINE_KINDS;
    const kind = h('select', { class: 'inp' }, kinds.map(([k, , t]) => h('option', { value: k, selected: preset?.kind === k }, t)));
    const section = h('select', { class: 'inp' }, ['approach', 'parking', 'descent', 'other'].map(s => h('option', { value: s }, s)));
    const syncSec = () => { const k = kinds.find(x => x[0] === kind.value); section.value = preset?.kind === kind.value && preset.section ? preset.section : k[1]; };
    syncSec(); kind.addEventListener('change', syncSec);
    const label = h('input', { class: 'inp', placeholder: 'What it is, e.g. “first abseil station, two bolts”' });
    const note = h('input', { class: 'inp', placeholder: 'Where your knowledge comes from (optional)' });
    const ok = await confirmDlg(type === 'point' ? 'Save this point' : 'Save this line', h('div', { class: 'form' },
      h('p', { style: { margin: 0 } }, type === 'point' ? `At ${latlng.lat.toFixed(5)}, ${latlng.lng.toFixed(5)}.` : `${n} points.`,
        ' It is saved as ', curTag(`placed by ${state.me?.name || 'you'}`), ', never as from a source.'),
      h('div', { class: 'two' }, h('label', { class: 'field' }, 'Kind', kind), h('label', { class: 'field' }, 'Section', section)),
      h('label', { class: 'field' }, 'Label', label), h('label', { class: 'field' }, 'Note', note),
      kind.value === 'abseil_anchor' || kind.value === 'descent_path' ? h('p', { class: 'note', style: { margin: 0 } }, 'Descent positions come only from a source or from you. Place it only where you know it is.') : null),
      type === 'point' ? 'Save point' : 'Save line');
    if (!ok) return null;
    return { kind: kind.value, section: section.value, extra: { ...(label.value.trim() ? { label: label.value.trim() } : {}), ...(note.value.trim() ? { note: note.value.trim() } : {}) } };
  }

  async function movePoint(f, l) {
    const ll = l.getLatLng();
    const fromSrc = f.origin === 'from_source' || f.record;
    const ok = await confirmDlg('Move this point?', h('div', {},
      h('p', {}, `${kindName(f.kind)}${f.label ? ' · ' + f.label : ''} to ${ll.lat.toFixed(5)}, ${ll.lng.toFixed(5)}.`),
      fromSrc ? h('p', {}, 'A source stated the old position. Once moved, the point is marked ', curTag(`placed by ${state.me?.name || 'you'}`), '; the source’s own position stays in the native record.') : null), 'Move point');
    if (!ok) { drawMap(); return; }
    await decide({ op: 'move_feature', feature_id: f.id, geometry: { type: 'Point', coordinates: [+ll.lng.toFixed(6), +ll.lat.toFixed(6)] } }, 'Point moved');
  }
  function startEdit(f) {
    cancelDraw(false);
    mode = { type: 'edit', id: f.id, pts: f.geometry.coordinates.map(c => [...c]) };
    const base = layers.get(f.id);
    base?.setStyle?.({ opacity: 0.25 });
    const redraw = () => {
      drawLayer.clearLayers();
      L.polyline(mode.pts.map(([lo, la]) => [la, lo]), lineStyle('placed_by_curator')).addTo(drawLayer);
      mode.pts.forEach((p, i) => {
        const mk = L.marker([p[1], p[0]], { draggable: true, icon: L.divIcon({ className: '', html: '<div class="mk-handle"></div>', iconSize: [12, 12], iconAnchor: [6, 6] }) }).addTo(drawLayer);
        mk.on('drag', () => { const q = mk.getLatLng(); mode.pts[i] = [+q.lng.toFixed(6), +q.lat.toFixed(6)]; drawLayer.eachLayer(x => x.setLatLngs && x.setLatLngs(mode.pts.map(([lo, la]) => [la, lo]))); });
      });
    };
    redraw(); drawTools();
  }
  async function saveEdit() {
    const m = mode;
    const f = allFeatures(v).find(x => x.id === m.id);
    cancelDraw(false);
    await decide({ op: 'move_feature', feature_id: m.id, geometry: { type: 'LineString', coordinates: m.pts } }, f?.origin === 'from_source' ? 'Line moved; it is now placed by you' : 'Line moved');
  }
  async function delFeature(f) {
    const ok = await confirmDlg('Delete this map feature?', h('p', {}, `${kindName(f.kind)}${f.label ? ' · ' + f.label : ''} (${who(f)}). `,
      f.origin === 'from_source' ? 'The source still states it; deleting only keeps it out of the curated record.' : 'Your decision history keeps a record of it.'), 'Delete');
    if (ok) await decide({ op: 'delete_feature', feature_id: f.id }, 'Deleted the map feature');
  }
  function hotFeature(id, on) {
    setHot(layers.get(id), on);
    dec.querySelectorAll(`[data-feat="${CSS.escape(id)}"]`).forEach(el => el.classList.toggle('hot', on));
  }
  function hotRecord(record, on) {
    for (const f of allFeatures(v)) if (f.record === record) setHot(layers.get(f.id), on);
  }

  // evidence tabs: every capture any value quotes
  function setTabs() {
    const tabs = [];
    for (const f of allViews(v)) for (const c of f.candidates) for (const e of c.evidence) {
      if (!e.capture) continue;
      let t = tabs.find(x => x.key === e.capture);
      if (!t) { t = { key: e.capture, label: srcOfKey(e.capture), lang: recs.get(c.record)?.language, quotes: [], paths: [] }; tabs.push(t); }
      if (e.quote) t.quotes.push(e.quote);
      if (e.path) t.paths.push(e.path);
    }
    ev.setTabs(tabs);
    if (tabs.length && !ev.current) ev.open(tabs[0].key);
  }
  function showCandidate(c, quote) {
    const e = c.evidence.find(x => x.capture && (!quote || x.quote === quote)) || c.evidence.find(x => x.capture);
    if (e && (ev.current !== e.capture || e.quote)) ev.open(e.capture, e.quote);
  }

  // -- decisions -------------------------------------------------------------------
  let active = null; // target
  let pitchSel = v.pitches[0]?.number ?? null;
  const keep = new Map(); // target -> Set(candidate index)
  const expanded = new Set();
  const autoOpened = new Set();

  async function decide(params, msg) {
    try {
      const r = await call('review.decide', { ...args, seen_version: v.version, ...params });
      if (r.warning) toast(r.warning, true); else toast(msg || 'Saved.');
      const top = dec.scrollTop;
      v = await call('review.get', args);
      await loadRecs();
      drawDec(); drawMap();
      dec.scrollTop = top;
      refresh();
    } catch (e) { toast(e.message, true); drawMap(); }
  }
  const fieldParams = f => ({ field: f.field, ...(f.pitch != null ? { pitch: f.pitch } : {}) });
  const pick = (f, i) => decide({ op: 'field', ...fieldParams(f), choice: 'pick', candidate: i }, `${humanField(f.field)}: picked ${short(fmtVal(f.candidates[i].value), 60)}`);
  const accept = f => f.suggestion && decide({ op: 'field', ...fieldParams(f), choice: 'accept' }, `${humanField(f.field)}: accepted`);
  const clearF = f => decide({ op: 'clear', ...fieldParams(f) }, `${humanField(f.field)}: cleared`);
  function typed(f, raw, cite, note) {
    const numeric = f.candidates.length && f.candidates.every(c => typeof c.value === 'number');
    const value = numeric && raw.trim() !== '' && !isNaN(Number(raw)) ? Number(raw) : raw;
    return decide({ op: 'field', ...fieldParams(f), choice: 'type', value, ...(cite != null ? { cite } : {}), ...(note ? { note } : {}) }, `${humanField(f.field)}: your value saved`);
  }
  function several(f, idx) {
    const s = idx || [...(keep.get(f.target) || [])];
    if (s.length < 2) { toast('Tick at least two values to keep, each with its source.', true); return; }
    return decide({ op: 'field', ...fieldParams(f), choice: 'several', values: s.map(i => ({ candidate: i })) }, `${humanField(f.field)}: kept ${s.length} attributed values`);
  }

  function sourceLabel(record) {
    const r = recs.get(record);
    return r ? `${r.source}` : srcOfKey(record || '');
  }
  // the citation audit's remarks on a field: an agent's reading, shown as such, never a decision
  function remarksFor(target) { return remarks.filter(r => (r.draft.target || '') === target); }
  function auditRemarks(target) {
    const rs = remarksFor(target);
    return rs.length ? h('div', { class: 'aremarks' }, rs.map(r => h('div', { class: 'remark' },
      h('span', { class: 'rm-who' }, `audit agent · ${r.verdict.replace(/_/g, ' ')}`), r.reason,
      r.draft.earlier_extraction ? h('div', { class: 'muted', style: { fontSize: '11px', marginTop: '3px' } }, 'It read an earlier extraction of this page.') : null))) : null;
  }
  // a field rests on ungated agent output when a native record behind any value was stamped so
  const ungatedField = f => f.candidates.some(c => recs.get(c.record)?.gate === 'ungated');
  const ungMark = f => ungatedField(f) ? h('span', { class: 'ung-mark', title: 'A value here comes from an extraction by an agent that has not passed its eval' }, 'ungated') : null;

  // -- what changed under a decision (research/stages/outofdate.py): marks, never changes --
  const markOf = t => v.out_of_date?.targets?.[t];
  const isStale = m => !!m && m.state !== 'current';
  const reconfirm = f => decide({ op: 'reconfirm', ...fieldParams(f) }, `${humanField(f.field)}: confirmed again, with the values as they are now`);
  function staleBox(m, { onConfirm, onClear } = {}) {
    if (!isStale(m)) return null;
    const vals = c => (c.old !== undefined || c.new !== undefined) ? h('div', { class: 'stale-vals' },
      c.old !== undefined ? ['was ', h('s', {}, fmtVal(c.old))] : null, c.old !== undefined && c.new !== undefined ? ' · ' : null,
      c.new !== undefined ? ['now ', h('b', {}, fmtVal(c.new))] : null, c.source ? h('span', { class: 'muted' }, ` · ${c.source}`) : null) : null;
    return h('div', { class: `stale ${m.state}`, onclick: e => e.stopPropagation() },
      h('div', { class: 'stale-h' }, h('b', {}, OOD_TITLE[m.state]), h('span', {}, OOD_SAY[m.state])),
      h('ul', {}, m.changes.map(c => h('li', {}, c.text, vals(c)))),
      h('div', { class: 'row wrap' },
        onConfirm && m.state !== 'orphaned' ? h('button', { class: 'btn small', onclick: onConfirm }, 'Confirm again') : null,
        onClear ? h('button', { class: 'btn small', onclick: onClear }, 'Clear it') : null,
        h('span', { class: 'muted', style: { fontSize: '11.5px' } }, m.state === 'orphaned' ? 'What it rested on is gone: pick another value or clear it.' : 'Or change it above.')));
  }
  const fieldStale = f => staleBox(markOf(f.target), { onConfirm: () => reconfirm(f), onClear: () => clearF(f) });
  function oodBanner() {
    const o = v.out_of_date;
    if (!o || !o.needs_a_look) return null;
    const n = Object.entries(o.counts || {}).filter(([s]) => s !== 'current');
    const other = [...Object.entries(o.same_name || {}).filter(([, m]) => isStale(m)).map(([k, m]) => ({ k, m, what: 'Same-name answer' })),
      ...Object.entries(o.pictures || {}).filter(([, m]) => isStale(m)).map(([k, m]) => ({ k, m, what: 'Attached picture' })),
      ...(isStale(o.crag) ? [{ k: 'crag_placement', m: o.crag, what: 'Crag placement' }] : [])];
    const first = Object.entries(o.targets || {}).find(([, m]) => isStale(m));
    return h('div', { class: 'warnbox oodbar' }, h('b', {}, 'What some decisions rest on changed. '),
      n.length ? n.map(([s, c]) => `${c} ${OOD_WORDS[s]}`).join(', ') + '. ' : null,
      'Look again: confirm each one or change it. Nothing changes by itself.',
      o.upstream?.length ? h('ul', {}, o.upstream.map(u => h('li', {}, u.text))) : null,
      other.length ? h('ul', {}, other.map(x => h('li', {}, `${x.what}: `, x.m.changes.map(c => c.text).join(' '), ' ',
        x.k.startsWith('record/') ? h('button', { class: 'btn link', onclick: () => decide({ op: 'reconfirm', field: `same_name:${x.k}` }, 'Answer confirmed again') }, 'confirm again') : null,
        x.k === 'crag_placement' ? h('button', { class: 'btn link', onclick: () => decide({ op: 'clear', field: 'crag_placement' }, 'Crag placement cleared') }, 'clear it') : null))) : null,
      first ? h('div', { style: { marginTop: '6px' } }, h('button', { class: 'btn small', onclick: () => {
        const t = first[0]; const view = allViews(v).find(x => x.target === t);
        if (view && !view.disputed && !view.descent) expanded.add(t);
        active = t; drawDec();
        const el = dec.querySelector(`[data-target="${CSS.escape(t)}"]`);
        if (el) dec.scrollTop += el.getBoundingClientRect().top - dec.getBoundingClientRect().top - (dec.querySelector('.dec-h')?.offsetHeight || 0) - 8;
      } }, 'Show the first one')) : null);
  }

  function decidedPills(f) {
    const d = f.decision;
    if (!d) return null;
    return h('div', { class: 'decided' }, h('span', { class: 'lab' }, d.choice === 'several' ? 'Record holds' : 'Decided'),
      d.values.map(x => h('span', { class: 'val-pill' }, fmtField(f.field, x.value), h('small', {}, x.entered_by_curator ? `entered by ${d.actor?.name}` : `per ${sourceLabel(x.record)}`))),
      h('span', { class: 'muted', style: { fontSize: '11.5px' } }, `${d.actor?.name} · ${ago(d.at)}`),
      h('button', { class: 'btn link', onclick: () => clearF(f) }, 'clear'),
      fieldStale(f));
  }

  function fieldCard(f) {
    const on = active === f.target;
    const picked = new Set((f.decision?.values || []).map(x => x.candidate).filter(x => x != null));
    const ks = keep.get(f.target) || new Set();
    const inp = h('input', { class: 'inp', placeholder: 'Your own value (rewritten from the facts, never copied)' });
    return h('div', { class: 'fld' + (on ? ' on' : '') + (remarksFor(f.target).length ? ' audited' : ''), dataset: { target: f.target }, onclick: () => { if (active !== f.target) { active = f.target; markActive(); } } },
      h('div', { class: 'fld-h' }, h('h3', {}, f.pitch != null ? `Pitch ${f.pitch} · ${humanField(f.field)}` : humanField(f.field)),
        f.disputed ? h('span', { class: 'badge-d' }, 'Sources differ') : null, ungMark(f),
        h('span', { class: 'agree' }, `${f.agree} of ${f.sources} agree`)),
      h('div', { class: 'opts' }, f.candidates.map((c, i) => {
        const r = recs.get(c.record);
        return h('div', { class: 'opt' + (picked.has(i) ? ' picked' : ''), role: 'button', tabindex: '0', title: 'Pick this value',
          onmouseenter: () => { showCandidate(c); hotRecord(c.record, true); }, onmouseleave: () => hotRecord(c.record, false),
          onclick: e => { if (!e.target.closest('input,a,button,label,details')) pick(f, i); } },
          h('span', { class: 'k' }, String(i + 1)),
          h('span', { class: 'val' }, c.original?.approximate ? 'about ' : '', fmtField(f.field, c.value),
            c.original?.approximate ? h('span', { class: 'chip', title: 'The page says this number is approximate (circa, about, env., etwa, ~ right beside it).' }, 'approximate on the page') : null,
            c.derived ? h('span', { class: 'chip', title: c.derived_note || 'counted from the listed pitches; the source states no total' }, 'counted, not stated') : null,
            c.approx_uk_tech ? h('div', { class: 'muted', style: { fontFamily: 'var(--f-ui)', fontSize: '11px', fontWeight: 400 } }, `UK ≈ ${c.approx_uk_tech}`) : null),
          h('span', { class: 'orig' }, c.original_wording ? `“${short(c.original_wording, 220)}”` : h('i', {}, 'no wording recorded'),
            mtAid(c, c.original_wording)),
          h('span', { class: 'who' }, h('span', { class: 'who-src' }, r?.source || srcOfKey(c.record), ' ', r?.language ? chip(r.language, 'lang') : null, measuredMark(c.source_check)),
            c.captures.length ? h('button', { class: 'btn link mono', style: { fontSize: '10px' }, onclick: () => showCandidate(c) }, 'capture') : h('span', {}, 'no capture'),
            f.sources > 1 ? h('label', { class: 'keep' }, h('input', { type: 'checkbox', checked: ks.has(i), onchange: e => { const s = keep.get(f.target) || new Set(); e.target.checked ? s.add(i) : s.delete(i); keep.set(f.target, s); } }), 'keep') : null));
      })),
      decidedPills(f), auditRemarks(f.target),
      on ? h('div', { class: 'typed' }, inp, h('button', { class: 'btn small', onclick: () => inp.value.trim() && typed(f, inp.value.trim()) }, 'Save my value')) : null,
      h('div', { class: 'fld-keys' },
        f.candidates.length ? h('span', {}, kbd('1'), '…', kbd(String(Math.min(9, f.candidates.length))), 'pick') : null,
        f.sources > 1 ? h('button', { class: 'btn link', onclick: () => several(f) }, kbd('b'), ' keep ticked values') : null,
        h('span', {}, kbd('e'), 'type your own'),
        f.suggestion ? h('button', { class: 'btn link', onclick: () => accept(f) }, kbd('a'), ` accept best supported (${short(fmtVal(f.suggestion.value), 30)})`) : null));
  }

  function agreedRow(f) {
    if ((remarksFor(f.target).length || isStale(markOf(f.target))) && !autoOpened.has(f.target)) { autoOpened.add(f.target); expanded.add(f.target); }
    if (expanded.has(f.target)) return h('div', { style: { gridColumn: '1 / -1', padding: 0, margin: '0 -22px' } }, fieldCard(f),
      h('div', { style: { padding: '0 22px 8px' } }, h('button', { class: 'btn link', onclick: () => { expanded.delete(f.target); drawDec(); } }, 'collapse')));
    const d = f.decision;
    return [h('div', { class: 'l', dataset: { target: f.target } }, f.pitch != null ? `P${f.pitch} ${humanField(f.field)}` : humanField(f.field), ungMark(f)),
      h('div', { style: { cursor: 'pointer' }, onclick: () => { expanded.add(f.target); active = f.target; drawDec(); },
        onmouseenter: () => f.candidates[0] && showCandidate(f.candidates[0]) },
        d ? h('b', {}, d.values.map(x => fmtField(f.field, x.value)).join(' · ')) : short(fmtField(f.field, f.suggestion?.value ?? f.candidates[0]?.value), 160),
        !d && f.candidates.length && f.candidates.every(c => c.derived) ? h('span', { class: 'chip', title: f.candidates[0].derived_note || '' }, 'counted, not stated') : null,
        f.candidates.map(c => flagChip(c.flag))),
      h('div', { class: 'c' }, `${f.agree} of ${f.sources}`,
        d ? chip(d.choice === 'type' ? 'yours' : 'decided', 's-captured') : f.suggestion ? h('button', { class: 'btn small', onclick: () => accept(f) }, 'Accept') : chip('open', 's-found'))];
  }

  // the yes or no a page states, with the word code found in its quote
  function flagChip(fl) {
    if (!fl) return null;
    const why = fl.proposed ? `the word “${fl.keyword}” waits for a person on the words queue: the website flag stays empty until then`
      : `read from the page's words; the word “${fl.keyword}” is in the vocabulary`;
    return h('span', { class: 'chip', title: why, style: { marginLeft: '6px' } }, `${fl.code}: ${fl.stated}${fl.proposed ? ' (word waits)' : ''}`);
  }

  // -- the website's own fields: a person fills or corrects them by hand (Michel 2026-12-12) --
  const FACES = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  function siteSec() {
    const rows = v.site_fields || [];
    if (!rows.length) return h('div');
    const typedVals = d => (d?.values || []).map(x => ({ value: x.value }));
    const save = (field, value, label) => decide({ op: 'field', field, choice: 'type', value }, `${label}: your value saved`);
    const add = (r, value, label) => {
      const have = typedVals(r.decision);
      return have.length ? decide({ op: 'field', field: r.field, choice: 'several', values: [...have, { value }] }, `${label}: added`) : save(r.field, value, label);
    };
    const shown = x => typeof x === 'object' && x ? Object.entries(x).filter(([, y]) => y).map(([k, y]) => `${k}: ${y}`).join(', ') : String(x);
    const row = r => {
      const name = r.field.replace(/^site\./, '');
      const d = r.decision;
      let ctl;
      if (name === 'face') ctl = h('select', { class: 'inp', onchange: e => e.target.value && save(r.field, e.target.value, 'Compass face') },
        h('option', { value: '' }, 'pick a face'), FACES.map(x => h('option', { value: x }, x)));
      else if (name === 'approachDifficulty') ctl = h('select', { class: 'inp', onchange: e => e.target.value && save(r.field, e.target.value, 'Approach difficulty') },
        h('option', { value: '' }, 'pick a level'), ['easy', 'moderate', 'involved'].map(x => h('option', { value: x }, x)));
      else if (name === 'tradGrade' || name === 'techGrade') {
        const i = h('input', { class: 'inp', placeholder: name === 'tradGrade' ? 'for example HVS' : 'for example 5a' });
        ctl = [i, h('button', { class: 'btn small', onclick: () => i.value.trim() && save(r.field, i.value.trim(), name) }, 'Save')];
      } else if (name === 'guideBooks') {
        const ins = ['title', 'author', 'publisher', 'year', 'page'].map(k => h('input', { class: 'inp', placeholder: k, dataset: { k } }));
        ctl = [...ins, h('button', { class: 'btn small', onclick: () => { const b = Object.fromEntries(ins.map(i => [i.dataset.k, i.value.trim() || null])); if (b.title) add(r, b, 'Guidebook'); else toast('A guidebook needs its title.', true); } }, 'Add')];
      } else if (name === 'references') {
        const ins = ['site', 'url'].map(k => h('input', { class: 'inp', placeholder: k === 'url' ? 'page address' : 'site name', dataset: { k } }));
        ctl = [...ins, h('button', { class: 'btn small', onclick: () => { const b = Object.fromEntries(ins.map(i => [i.dataset.k, i.value.trim() || null])); if (b.site || b.url) add(r, b, 'Reference'); else toast('A reference needs its site or its address.', true); } }, 'Add')];
      } else ctl = ['yes', 'no'].map(x => h('button', { class: 'btn small', onclick: () => save(r.field, x, name) }, x));
      return [h('div', { class: 'l', title: r.what }, name),
        h('div', {}, d ? h('b', {}, d.values.map(x => shown(x.value)).join(' · ')) : h('span', { class: 'muted' }, 'not entered'), ' ', h('span', { class: 'row', style: { display: 'inline-flex', gap: '4px', flexWrap: 'wrap' } }, ctl)),
        h('div', { class: 'c' }, d ? [chip(`entered by ${d.actor?.name}`, 's-captured'), h('button', { class: 'btn link', onclick: () => decide({ op: 'clear', field: r.field }, `${name}: cleared`) }, 'clear')] : chip('optional', 's-found'))];
    };
    return h('div', { class: 'sec', id: 'site-fields' },
      h('div', { class: 'sec-h' }, h('h2', {}, 'Website fields'), h('span', { class: 'n' }, `${rows.filter(r => r.decision).length} entered by hand`)),
      h('p', { class: 'muted', style: { padding: '0 22px', margin: '0 0 6px', fontSize: '12.5px' } }, 'Optional. Your own value for a multi-pitch.com field, saved with your name. It comes before what the pages state. Leave a field empty when you do not know: empty reads "not stated", never "no".'),
      h('div', { class: 'agreed-list' }, rows.map(row)));
  }

  function featRows(feats) {
    return feats.map(f => h('div', { class: 'feat' + (f.deleted ? ' del' : ''), dataset: { feat: f.id },
      onmouseenter: () => hotFeature(f.id, true), onmouseleave: () => hotFeature(f.id, false) },
      h('div', { style: { minWidth: 0 } }, h('b', {}, kindName(f.kind)), f.geometry?.type === 'LineString' ? ` (line, ${f.geometry.coordinates.length} points)` : '', f.label ? ` · ${f.label}` : '',
        f.geometry ? '' : h('span', { class: 'muted' }, f.order === 'not_known' ? ` (the page gives ${(f.coordinates_as_written || []).join(', ')} and does not say which is the latitude: place it yourself)` : ' (no position stated)'),
        f.evidence?.[0]?.quote ? h('div', { class: 'muted', style: { fontSize: '12px' } }, `“${short(f.evidence[0].quote, 140)}”`) : null,
        f.decision?.note ? h('div', { class: 'muted', style: { fontSize: '12px' } }, `${f.decision.actor?.name}: ${f.decision.note}`) : null,
        staleBox(v.out_of_date?.features?.[f.id], { onConfirm: () => decide({ op: 'reconfirm', feature_id: f.id }, 'Confirmed again'),
          onClear: () => decide({ op: 'clear', feature_id: f.id }, 'Decision on the feature cleared') }),
        h('div', { style: { marginTop: '3px' } }, f.origin === 'placed_by_curator' ? curTag(`${who(f)} · ${fmtDate(f.decision?.at)}`) : srcTag(who(f)))),
      h('div', { class: 'row' },
        f.origin === 'from_source' && !f.deleted ? h('button', { class: 'btn small', disabled: f.decision?.op === 'keep', onclick: () => decide({ op: 'keep_feature', feature_id: f.id }, 'Kept the feature') }, f.decision?.op === 'keep' ? 'Kept' : 'Keep') : null,
        !f.deleted && f.geometry?.type === 'LineString' ? h('button', { class: 'btn small', onclick: () => startEdit(f) }, 'Move') : null,
        !f.deleted && f.geometry?.type === 'Point' && map ? h('button', { class: 'btn small', title: 'Show it on the map; drag the marker to move it', onclick: () => { const l = layers.get(f.id); if (l) { map.setView(l.getLatLng(), Math.max(map.getZoom(), 15)); l.openPopup(); } } }, 'Show') : null,
        !f.deleted ? h('button', { class: 'btn small danger', onclick: () => delFeature(f) }, 'Delete') : h('span', { class: 'muted' }, `deleted by ${f.decision?.actor?.name || '?'}`))));
  }

  function drawBtns(section) {
    const pts = { approach: ['route_start', 'Place the route start'], parking: ['parking', 'Place the parking'], descent: ['abseil_anchor', 'Place an abseil anchor'] }[section];
    const ln = { approach: ['approach_path', 'Draw the approach path'], descent: ['descent_path', 'Draw the descent line'] }[section];
    return [pts ? h('button', { class: 'btn small', onclick: () => startDraw('point', { kind: pts[0], section }) }, h('span', { class: 'mk-cur ico' }), pts[1]) : null,
      ln ? h('button', { class: 'btn small', onclick: () => startDraw('line', { kind: ln[0], section }) }, h('span', { class: 'ln-cur ico' }), ln[1]) : null];
  }

  // -- the descent ledger --------------------------------------------------------------
  // Each fact: the source's own words first and largest; the English reading aid below,
  // smaller and labelled as a machine translation; a number only ever under its quote.
  // Sources that disagree stand side by side; nothing is merged, prefilled or suggested.
  function markIn(text, words) {
    const frag = document.createDocumentFragment();
    frag.append(highlight(text, [words]));
    return frag;
  }
  // the numbers one way down carries (or one abseil on the route), each with the words it was read from
  function numbersOf(c) {
    if (!c.numbers?.length) return null;
    return h('div', { class: 'dq-ctx' }, h('span', { class: 'mt-lab' }, 'numbers the page gives for this one, not for another way'),
      c.numbers.map(n => h('p', {}, h('b', {}, `${n.what}: ${n.approximate ? 'about ' : ''}${n.value}${n.unit ? ' ' + n.unit : ''}`), n.quote ? ` · “${short(n.quote, 160)}”` : ' · no quote')));
  }
  function tagLine(c) {
    const t = c.tag;
    if (!t || !t.keyword) return null;
    return h('div', { class: 'dq-tag', title: t.note || '' }, h('span', { class: 'chip' }, t.value.replace(/_/g, ' ')),
      `tagged ${t.value.replace(/_/g, ' ')} by code, from the word “${t.keyword}”`);
  }
  function quoteBlock(c, lang) {
    if (c.legacy) {
      return h('div', { class: 'dq-legacy' }, h('s', {}, fmtField(c.field, c.value)),
        h('span', {}, c.legacy_note || 'category assigned by an earlier extraction, not the source’s words'),
        c.evidence.filter(e => e.quote).map(e => h('div', { class: 'muted', lang: lang || null }, `It was read from: “${short(e.quote, 200)}”`)));
    }
    const quotes = c.evidence.filter(e => e.quote);
    const pics = c.evidence.filter(e => e.picture);
    const own = fold(fmtVal(c.value));
    // a stated way down or stations mention: the source's own words are the value; the sentence
    // they sit in is shown smaller below, with the words marked
    if (/^descent\.(methods|stations)\./.test(c.field || '') && typeof c.value === 'string') {
      const wider = quotes.filter(e => fold(e.quote) !== own);
      return [
        h('blockquote', { class: 'dq-orig', lang: lang || null, onmouseenter: () => showCandidate(c, quotes[0]?.quote), title: 'Show it on the page' }, c.value),
        wider.length ? h('div', { class: 'dq-ctx', lang: lang || null }, h('span', { class: 'mt-lab' }, 'in the sentence'), wider.map(e => h('p', {}, markIn(e.quote, c.value)))) : null,
        pics.length ? h('div', { class: 'dq-pics' }, pics.map(e => picEvidence(e))) : null,
        tagLine(c),
        numbersOf(c),
        mtAid(c, c.value),
        !quotes.length && !pics.length ? h('div', { class: 'dq-reads bad' }, 'No quote and no picture: this cannot be used for the descent.') : null];
    }
    const wordsAreValue = quotes.some(e => fold(e.quote) === own) || fold(c.original_wording) === own;
    return [
      quotes.length ? quotes.map(e => h('blockquote', { class: 'dq-orig', lang: lang || null, onmouseenter: () => showCandidate(c, e.quote), title: 'Show it on the page' }, e.quote))
        : c.original_wording ? h('blockquote', { class: 'dq-orig weak', lang: lang || null }, c.original_wording, h('small', {}, 'wording recorded, but no quote from the page')) : null,
      pics.length ? h('div', { class: 'dq-pics' }, pics.map(e => picEvidence(e))) : null,
      numbersOf(c),
      tagLine(c),
      mtAid(c, c.original_wording),
      !wordsAreValue && (quotes.length || pics.length) ? h('div', { class: 'dq-reads', title: 'How extraction recorded the words above. The words are what counts; check it against them.' }, h('span', {}, 'recorded as'), h('b', {}, c.original?.approximate ? 'about ' : '', fmtField(c.field, c.value))) : null,
      !quotes.length && !pics.length ? h('div', { class: 'dq-reads bad' }, 'No quote and no picture: this value cannot be used for the descent.') : null];
  }
  function picEvidence(e) {
    const slot = h('div', { class: 'dq-pic' }, h('span', { class: 'muted' }, 'picture…'));
    pictureList(rid, e.picture).then(r => {
      const p = (r.pictures || []).find(x => x.raw_key === e.picture) || r.pictures?.[0];
      clear(slot).append(p ? thumb(rid, p) : h('span', { class: 'muted' }, 'picture not found'));
    });
    return slot;
  }
  function stamp(cls, text, sub) {
    return h('div', { class: `dstamp ${cls}` }, h('span', { class: 'dot' }), h('b', {}, text), sub ? h('span', {}, sub) : null);
  }
  function legacyFact(f) {
    return h('article', { class: 'df legacy', dataset: { target: f.target } },
      h('div', { class: 'df-h' }, h('h3', {}, descentName(f.field, f.pitch)), stamp('st-none', 'Not a source statement', 'cannot be chosen')),
      h('div', { class: 'df-cols' }, f.candidates.map((c, i) => h('div', { class: 'dq legacy' },
        h('div', { class: 'dq-src' }, chip(`old extraction of ${sourceLabel(c.record)}`), recs.get(c.record)?.language ? chip(recs.get(c.record).language, 'lang') : null),
        quoteBlock({ ...c, field: f.field, i }, recs.get(c.record)?.language)))),
      auditRemarks(f.target));
  }
  function descentFact(f) {
    if (f.candidates.length && f.candidates.every(c => c.legacy)) return legacyFact(f);
    const d = f.decision;
    const cands = f.candidates.map((c, i) => ({ ...c, field: f.field, i }));
    const distinct = new Set(cands.map(c => fold(fmtVal(c.value))));
    const conflict = cands.length > 1 && distinct.size > 1;
    let st;
    if (!d) st = stamp('st-open', 'Not decided', conflict ? `${cands.length} sources disagree` : `${cands.length} source${cands.length > 1 ? 's' : ''} state${cands.length > 1 ? '' : 's'} it`);
    else if (d.choice === 'several') st = stamp('st-several', `Record holds ${d.values.length} attributed values`, `kept by ${d.actor?.name} · ${fmtDate(d.at)}`);
    else if (d.values.some(x => x.entered_by_curator)) st = stamp('st-cur', `Entered by curator ${d.actor?.name}`, fmtDate(d.at));
    else st = stamp('st-src', `From source, with quote`, `chosen by ${d.actor?.name} · ${fmtDate(d.at)}`);

    const head = h('div', { class: 'df-h' }, h('h3', {}, descentName(f.field, f.pitch)), st);
    let bodyEl;
    if (d) {
      bodyEl = h('div', { class: 'df-cols', style: { '--n': String(Math.min(d.values.length, 3)) } }, d.values.map(x => {
        if (x.entered_by_curator) {
          const cited = x.cites != null ? cands[x.cites] : null;
          return h('div', { class: 'dq cur' },
            h('div', { class: 'dq-src' }, curTag(`entered by ${d.actor?.name} · ${fmtDate(d.at)}`)),
            h('div', { class: 'dq-cur' }, fmtField(f.field, x.value)),
            d.note ? h('div', { class: 'c2' }, `Their note: ${d.note}`) : h('div', { class: 'muted', style: { fontSize: '12px' } }, 'No note on where this comes from.'),
            cited ? h('div', { class: 'dq-cited' }, h('span', { class: 'eyebrow' }, `Rewritten from ${sourceLabel(cited.record)}`), quoteBlock(cited, recs.get(cited.record)?.language)) : null);
        }
        const c = cands[x.candidate] || { evidence: x.evidence || [], value: x.value, original_wording: x.original, field: f.field };
        const r = recs.get(c.record || x.record);
        return h('div', { class: 'dq' }, h('div', { class: 'dq-src' }, srcTag(sourceLabel(x.record)), r?.language ? chip(r.language, 'lang') : null, measuredMark(c.source_check || x.source_check)), quoteBlock(c, r?.language));
      }));
    } else {
      bodyEl = [
        conflict ? h('div', { class: 'conflict-bar' }, h('b', {}, 'The sources disagree.'), ' Each is shown in its own words; none is chosen for you. Use one, keep them all attributed, or enter what you know.') : null,
        h('div', { class: 'df-cols', style: { '--n': String(Math.min(cands.length, 3)) } }, cands.map(c => {
          const r = recs.get(c.record);
          const usable = c.evidence.length > 0;
          return h('div', { class: 'dq' + (conflict ? ' vs' : '') },
            h('div', { class: 'dq-src' }, srcTag(sourceLabel(c.record)), r?.language ? chip(r.language, 'lang') : null, measuredMark(c.source_check),
              c.captures.length ? h('button', { class: 'btn link mono', style: { fontSize: '10px', marginLeft: 'auto' }, onclick: () => showCandidate(c) }, 'open page') : null),
            quoteBlock(c, r?.language),
            h('div', { class: 'dq-act' }, usable ? h('button', { class: 'btn small', onclick: () => pick(f, c.i) }, 'Use this quoted statement') : null));
        })),
        conflict && cands.filter(c => c.evidence.length).length > 1 ? h('div', { class: 'row', style: { padding: '0 14px 10px' } },
          h('button', { class: 'btn small', onclick: () => several(f, cands.filter(c => c.evidence.length).map(c => c.i)) }, 'Keep all of them, each with its source')) : null,
        enterForm(f, cands)];
    }
    return h('article', { class: 'df' + (d ? ' done' : ' open') + (conflict && !d ? ' conflict' : '') + (remarksFor(f.target).length ? ' audited' : ''), dataset: { target: f.target } }, head, d ? fieldStale(f) : null, bodyEl, auditRemarks(f.target),
      d ? h('div', { class: 'df-f' }, h('button', { class: 'btn link', onclick: () => clearF(f) }, 'Clear this decision')) : null);
  }
  function enterForm(f, cands) {
    const inp = h('input', { class: 'inp', placeholder: 'Only what you know first-hand or read yourself' });
    const note = h('input', { class: 'inp', placeholder: 'Where it comes from (shown with your name)' });
    const cite = h('select', { class: 'inp' }, h('option', { value: '' }, 'not rewritten from a source'),
      cands.map(c => c.evidence.length ? h('option', { value: String(c.i) }, `rewritten from ${sourceLabel(c.record)}`) : null));
    return h('details', { class: 'df-enter' }, h('summary', {}, 'Enter it yourself, as curator'),
      h('div', { class: 'form', style: { gap: '6px', marginTop: '8px' } }, inp, h('div', { class: 'two' }, note, cite),
        h('div', { class: 'row' }, h('button', { class: 'btn small', onclick: () => inp.value.trim() && typed(f, inp.value.trim(), cite.value === '' ? null : Number(cite.value), note.value.trim() || null) }, `Save, signed ${state.me?.name || ''}`),
          h('span', { class: 'muted', style: { fontSize: '11.5px' } }, 'Saved as entered by you, with today’s date.'))));
  }

  function descentLedger() {
    const fields = allViews(v).filter(f => f.descent);
    const sec = v.sections.descent;
    const feats = sec.map_features;
    const decidable = fields.filter(f => !f.candidates.every(c => c.legacy));
    const open = decidable.filter(f => !f.decision).length;
    const parts = [];
    const ways = fields.filter(f => /^descent\.methods\./.test(f.field));
    const stations = fields.filter(f => /^descent\.stations\./.test(f.field));
    const legacy = fields.filter(f => f.candidates.length && f.candidates.every(c => c.legacy));
    const rest = fields.filter(f => !ways.includes(f) && !stations.includes(f) && !legacy.includes(f));
    const group = (title, sub, list, cls = '') => list.length ? [h('div', { class: 'dgroup ' + cls }, h('h4', {}, title), sub ? h('p', {}, sub) : null), ...list.map(descentFact)] : [];
    if (fields.length) {
      parts.push(...group('Ways down the sources state', 'Each is one source’s own words. Two stated ways are two facts; nothing is combined.', ways));
      if (!ways.length) parts.push(h('div', { class: 'dgroup' }, h('h4', {}, 'Ways down the sources state'), h('p', {}, 'No source states a way down in so many words.')));
      parts.push(...group('Abseil stations and anchors mentioned', 'These say that stations or anchors exist. They are not a statement that the way down is by abseil.', stations, 'stations'));
      parts.push(...group('Descent text, abseils and rope', null, rest));
      parts.push(...group('From an earlier extraction', 'A category an earlier reading agent once assigned. It is not the source’s words and cannot be chosen.', legacy, 'old'));
    }
    else {
      const ns = sec.not_stated;
      parts.push(h('article', { class: 'df' + (ns ? ' done' : ' open') },
        h('div', { class: 'df-h' }, h('h3', {}, 'How to get down'),
          ns ? stamp('st-none', 'Not stated by any source', `marked by ${ns.actor?.name} · ${fmtDate(ns.at)}`) : stamp('st-open', 'Not decided', 'no source states it')),
        ns ? h('div', { class: 'df-none' }, 'None of the sources says how to get down. The published record will say exactly that.', ns.note ? h('div', { class: 'c2' }, `${ns.actor?.name}: ${ns.note}`) : null,
          staleBox(v.out_of_date?.descent, { onClear: () => decide({ op: 'clear', field: 'descent_not_stated' }, 'Cleared') }))
          : h('div', { class: 'df-none' }, 'No source states the descent, and nobody has recorded that yet.',
            h('div', { class: 'row wrap', style: { marginTop: '8px' } }, h('button', { class: 'btn small', onclick: markNotStated }, 'Record: not stated by any source'),
              h('span', { class: 'muted', style: { fontSize: '12px' } }, 'or leave it open until you find one')))));
    }
    const live = feats.filter(f => !f.deleted);
    parts.push(h('article', { class: 'df map' + (live.length ? ' done' : ' open') },
      h('div', { class: 'df-h' }, h('h3', {}, 'Anchors and descent line on the map'),
        live.length ? stamp(live.some(f => f.origin === 'from_source') ? 'st-src' : 'st-cur', `${live.length} on the map`, null) : stamp('st-none', 'No position from any source', 'draw only what you know')),
      feats.length ? h('div', { class: 'df-feats' }, featRows(feats)) : null,
      h('div', { class: 'row wrap', style: { padding: '10px 14px 12px' } }, drawBtns('descent'),
        h('button', { class: 'btn small', onclick: () => setBig(!big) }, big ? 'Back to the page text' : 'Open the large map'))));
    return h('div', { class: 'sec', id: 'descent' },
      h('div', { class: 'sec-h' }, h('h2', {}, 'Descent and abseils'), h('span', { class: 'n' }, decidable.length ? `${decidable.length - open} of ${decidable.length} decided` : 'nothing stated'), h('span', { class: 'spacer' }), h('span', { class: 'ho' }, 'Human only')),
      h('div', { class: 'descent' },
        h('div', { class: 'descent-h' },
          h('p', { class: 'rule' }, 'A wrong abseil length can kill. Nothing here is inferred, prefilled or suggested: every fact is a source’s own words, or entered by a named curator.'),
          h('div', { class: 'dlegend' }, stamp('st-src', 'From source, with quote'), stamp('st-cur', 'Entered by curator'), stamp('st-none', 'Not stated by any source'), stamp('st-open', 'Not decided'))),
        parts));
  }
  async function markNotStated() {
    const note = h('input', { class: 'inp', style: { width: '100%' }, placeholder: 'Note (optional): what you checked' });
    const ok = await confirmDlg('Record that no source states the descent?', h('div', {}, h('p', {}, 'You are recording that none of the sources says how to get down. The published record will say so; nothing is filled in.'), note), 'Record not stated');
    if (ok) await decide({ op: 'descent_not_stated', ...(note.value.trim() ? { note: note.value.trim() } : {}) }, 'Descent recorded as not stated by any source');
  }

  function drawDec() {
    const top = dec.scrollTop;
    clear(dec);
    const disputed = v.disputed.filter(f => !f.descent);
    const openN = v.open_disputes.filter(t => !/^(p\d+:)?(descent|abseil|rope_length)/.test(t)).length;
    const agreed = v.agreed.filter(f => !f.descent);
    const idx = draftList.findIndex(d => d.crag === crag && d.route === route);
    const d0 = draftList[idx] || {};
    const prev = draftList[idx - 1], next = draftList[idx + 1];
    const agreedOpen = agreed.filter(f => !f.decision && f.suggestion);
    const dFields = allViews(v).filter(f => f.descent && !(f.candidates.length && f.candidates.every(c => c.legacy)));
    const dOpen = dFields.length ? dFields.filter(f => !f.decision).length : (v.sections.descent.not_stated ? 0 : 1);
    fr.setTitle(d0.name || route);
    fr.setEyebrow(`Review · ${d0.crag_name || crag}`);
    // the count is of what asks for a decision: the disagreements (the same numbers as the section
    // below and the list of drafts). The descent is said beside it in words, never folded into the number.
    const asked = disputed.length + v.pitches.reduce((n, p) => n + p.disputed.length, 0);
    fr.setCount({ text: `${asked ? `${asked - openN} of ${asked} disagreements settled` : 'no disagreements'} · descent ${dOpen ? 'not decided' : 'decided'}` });
    // every warning of this draft is shown, none behind another: out of date first, then ungated, then the crag
    fr.setWarning(oodBanner(),
      v.ungated?.length ? h('details', { class: 'warnbox gatebar' }, h('summary', {}, h('b', {}, `Built on ungated agent output (${v.ungated.length}). `), 'Check each value against the page; publishing asks you to accept it.'),
        h('ul', { class: 'mono', style: { margin: '6px 0 0', paddingLeft: '16px' } }, v.ungated.map(k => h('li', {}, k.replace(`research/${rid}/`, ''))))) : null,
      // no source places this route at a crag: a person places it first (2026-12-12)
      crag === 'unknown-crag' ? h('div', { class: 'warnbox' }, v.decisions.crag_placement ? `Crag marked not known by ${v.decisions.crag_placement.actor?.name}. ` : h('b', {}, 'No source places this route at a crag. '),
        h('a', { href: href(rid, 'crags') }, v.decisions.crag_placement ? 'Change it' : 'Pick the crag, or mark it not known')) : null);
    dec.append(h('div', { class: 'dec-h' },
      h('div', { class: 'lineage' }, h('span', {}, `${d0.sources ?? '?'} source${d0.sources === 1 ? '' : 's'}`),
        h('details', { class: 'fr-more', style: { margin: 0 } }, h('summary', { class: 'muted' }, 'Where this came from'),
          h('div', { class: 'mono' }, v.draft_key.split('/draft/')[1], ' · ', d0.run || '', ' · ', `decisions v${v.version}`)),
        h('a', { href: '#descent', class: 'jump' + (dOpen ? ' open' : ''), onclick: e => { e.preventDefault(); toDescent(); } }, dOpen ? `descent: ${dOpen} open` : 'descent: decided'))));
    // the action bar only opens other screens; every decision is made in its own card above
    fr.setActions([
      { label: 'Open the publish checklist', tone: 'primary', fn: () => go(href(rid, `publish/${crag}/${route}`)) },
      { label: 'Safety check', fn: () => go(href(rid, `verify/${crag}/${route}`)) },
      next ? { label: 'Next draft', title: next.name || next.route, fn: () => go(href(rid, `review/${next.crag}/${next.route}`)) } : null,
    ]);

    dec.append(h('div', { class: 'sec' },
      h('div', { class: 'sec-h' }, h('h2', {}, 'Disagreements'), h('span', { class: 'n' }, `${openN} open of ${disputed.length + v.pitches.reduce((a, p) => a + p.disputed.length, 0)}`)),
      disputed.length ? disputed.map(fieldCard) : h('p', { class: 'muted', style: { padding: '0 22px 12px', margin: 0, fontSize: '13px' } }, d0.sources > 1 ? 'The sources agree on every route field.' : 'One source only, so nothing to disagree about. Check its values against the page.')));

    dec.append(h('div', { class: 'sec' },
      h('div', { class: 'sec-h' }, h('h2', {}, 'Agreed'), h('span', { class: 'n' }, `${agreed.length} fields · ${agreed.filter(f => f.decision).length} decided`), h('span', { class: 'spacer' }),
        agreedOpen.length ? h('button', { class: 'btn small', onclick: async () => { for (const f of agreedOpen) await call('review.decide', { ...args, op: 'field', ...fieldParams(f), choice: 'accept' }).catch(e => toast(e.message, true)); toast(`Accepted ${agreedOpen.length} agreed fields`); v = await call('review.get', args); drawDec(); refresh(); } }, `Accept all ${agreedOpen.length}`) : null),
      agreed.length ? h('div', { class: 'agreed-list' }, agreed.map(agreedRow)) : h('p', { class: 'muted', style: { padding: '0 22px 12px', margin: 0 } }, 'No agreed fields.')));

    const others = [...new Set(allViews(v).flatMap(f => f.candidates.map(c => c.record)))].map(k => recs.get(k)).filter(r => r?.other_stated?.length);
    if (others.length) dec.append(h('div', { class: 'sec' },
      h('div', { class: 'sec-h' }, h('h2', {}, 'Also stated, with no field for it'), h('span', { class: 'n' }, `${others.reduce((a, r) => a + r.other_stated.length, 0)} facts`)),
      h('p', { class: 'muted', style: { padding: '0 22px', margin: '0 0 6px', fontSize: '12.5px' } }, 'Facts a database gives that the record has no field for. Shown as the source labels them; none of them is the route length or fills any field.'),
      others.map(r => h('div', { class: 'ostated' }, h('div', { class: 'os-src' }, srcTag(r.source), r.language ? chip(r.language, 'lang') : null),
        h('dl', { class: 'os-list' }, r.other_stated.map((o, i) => {
          const rm = remarks.filter(x => x.draft.target === `other_stated[${i}]` && stableKey(x.record) === stableKey(r.key));
          return [h('dt', {}, o.label || o.key.replace(/_/g, ' '), o.label ? h('span', { class: 'mono' }, o.key) : null),
            h('dd', {}, h('b', {}, o.as_written ?? fmtVal(o.value)),
              o.evidence?.[0]?.path ? h('button', { class: 'btn link mono os-path', title: `Show it in the captured record: ${o.evidence[0].path}`, onclick: () => ev.open(o.evidence[0].capture, o.evidence[0].quote, o.evidence[0].path) }, o.evidence[0].path.replace(/^\$\.payload\./, '… ')) : null,
              rm.map(x => h('div', { class: 'remark' }, h('span', { class: 'rm-who' }, `audit agent · ${x.verdict.replace(/_/g, ' ')}`), x.reason)))];
        }))))));

    if (v.pitches.length) {
      const p = v.pitches.find(x => x.number === pitchSel) || v.pitches[0];
      dec.append(h('div', { class: 'sec' },
        h('div', { class: 'sec-h' }, h('h2', {}, 'Pitches'), h('span', { class: 'n' }, `${v.pitches.length} pitches`)),
        h('div', { class: 'pstrip' }, v.pitches.map(x => h('button', { class: 'pcell' + (x.disputed.length ? ' dis' : '') + (x.number === p.number ? ' on' : ''), onclick: () => { pitchSel = x.number; drawDec(); } },
          h('b', {}, String(x.number)), x.disputed.length ? `${x.disputed.length} differ` : 'agree'))),
        p.disputed.filter(f => !f.descent).map(fieldCard),
        h('div', { class: 'agreed-list' }, p.agreed.filter(f => !f.descent).map(agreedRow))));
    }

    if (v.pictures?.length) dec.append(picturesSec(v.pictures));
    dec.append(offeredSec());

    for (const s of ['approach', 'parking']) {
      const sec = v.sections[s];
      const fs = allViews(v).filter(f => sec.fields.includes(f.target));
      dec.append(h('div', { class: 'sec' },
        h('div', { class: 'sec-h' }, h('h2', {}, s), h('span', { class: 'n' }, `${fs.length} fields · ${sec.map_features.filter(f => !f.deleted).length} on the map`), h('span', { class: 'spacer' }), drawBtns(s)),
        fs.length ? h('div', { class: 'agreed-list' }, fs.filter(f => !f.disputed).map(agreedRow)) : h('p', { class: 'muted', style: { padding: '0 22px 8px', margin: 0, fontSize: '13px' } }, `No source describes the ${s}.`),
        sec.map_features.length ? featRows(sec.map_features) : null));
    }
    if (v.other_map_features.length) dec.append(h('div', { class: 'sec' }, h('div', { class: 'sec-h' }, h('h2', {}, 'Other map features')), featRows(v.other_map_features)));

    dec.append(siteSec());
    dec.append(descentLedger());
    dec.append(h('div', { style: { padding: '8px 22px 40px' } }, h('a', { class: 'btn primary', href: href(rid, `publish/${crag}/${route}`) }, 'Go to the publish checklist')));
    dec.scrollTop = top;
    markActive();
  }
  function moveField(d) {
    const t = targets(); const i = t.indexOf(active); active = t[Math.max(0, Math.min(t.length - 1, i + d))];
    drawDec(); dec.querySelector('.fld.on')?.scrollIntoView({ block: 'nearest' });
    const fv = activeView(); if (fv?.candidates[0]) showCandidate(fv.candidates[0]);
  }
  // the pictures the sources link to this route, by place, with their rights: nothing to decide
  function picturesSec(pics) {
    const where = p => p.place === 'pitch' ? `Pitch ${p.pitch}` : p.place === 'route' ? 'The route'
      : `${p.place[0].toUpperCase()}${p.place.slice(1)}${p.step ? `, step ${p.step}` : ''}`;
    const groups = new Map();
    for (const p of pics) { const k = where(p); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(p); }
    const priv = pics.filter(p => p.private).length;
    return h('div', { class: 'sec' },
      h('div', { class: 'sec-h' }, h('h2', {}, 'Pictures'), h('span', { class: 'n' }, `${pics.length} linked · ${pics.length - priv} publishable · ${priv} private`)),
      h('p', { class: 'muted', style: { padding: '0 22px', margin: '0 0 6px', fontSize: '12.5px' } }, 'Pictures the sources link to this route. Nothing to decide here. Publishing attaches the ones whose rights allow it and keeps the others as private evidence.'),
      h('div', { style: { padding: '0 22px 8px' } }, [...groups].map(([k, list]) =>
        pictureStrip(rid, list.map(p => ({ ...p, caption: [p.caption, p.site ? `from ${p.site}` : null].filter(Boolean).join(' · ') || null })), { title: k }))));
  }
  // pictures on this route's own pages that no reader linked: offered, never attached by the app.
  // Only the list is read now; a picture loads when its group is opened.
  let offeredP = null, offeredOpen = false, foldedOpen = false;
  const PLACE_WORDS = { route: 'the route', pitch: 'pitch', approach: 'the approach', parking: 'the parking', descent: 'the descent' };
  const placeText = a => a.place === 'pitch' ? `pitch ${a.pitch}` : PLACE_WORDS[a.place] || a.place;
  function offeredSec() {
    offeredP = offeredP || call('web.route_pictures', args);
    const n = h('span', { class: 'n' }, 'reading…');
    const body = h('div', { style: { padding: '0 22px 8px' } });
    const box = h('details', { class: 'sec offered', open: offeredOpen, ontoggle: () => { offeredOpen = box.open; if (box.open) offeredP.then(fill).catch(() => {}); } },
      h('summary', { class: 'sec-h' }, h('h2', {}, 'From this route’s pages'), n),
      h('p', { class: 'muted', style: { padding: '0 22px', margin: '0 0 6px', fontSize: '12.5px' } },
        'From this route’s pages. Not linked to a route by the reader. A page with several routes offers its pictures to each of them. Attach one to a place, or leave it. Nothing is attached for you.'),
      body);
    offeredP.then(r => {
      n.textContent = `${r.counts.offered} not linked · ${r.counts.attached} attached by a person · ${r.counts.folded} junk or people`;
      if (box.open) fill(r);
    }).catch(e => { n.textContent = short(e.message, 80); });
    function fill(r) {
      if (body.dataset.filled) return;
      body.dataset.filled = '1';
      const main = r.pictures.filter(p => !p.folded), folded = r.pictures.filter(p => p.folded);
      if (!r.pictures.length) body.append(h('p', { class: 'muted' }, 'Every picture on these pages is linked to this route, or the pages have none.'));
      body.append(h('div', { class: 'pics-row' }, main.map(card)));
      if (folded.length) {
        const fb = h('div', { class: 'pics-row' });
        const fd = h('details', { open: foldedOpen, ontoggle: () => { foldedOpen = fd.open; if (fd.open && !fb.childElementCount) fb.append(...folded.map(card)); } },
          h('summary', {}, `${folded.length} labelled junk or people`), fb);
        if (foldedOpen) fb.append(...folded.map(card));
        body.append(fd);
      }
    }
    function card(p) {
      const lab = p.label?.kind ? p.label.kind.replace(/_/g, ' ') : 'not labelled yet';
      const place = h('select', {}, Object.keys(PLACE_WORDS).map(k => h('option', { value: k }, k === 'pitch' ? 'a pitch' : PLACE_WORDS[k])));
      const pitch = h('input', { type: 'number', min: '1', placeholder: 'pitch', style: { width: '64px' }, hidden: true });
      place.addEventListener('change', () => { pitch.hidden = place.value !== 'pitch'; });
      const attach = async () => {
        const params = { ...args, picture: p.picture, place: place.value };
        if (place.value === 'pitch') { if (!(+pitch.value >= 1)) return toast('Give the pitch number', true); params.pitch = +pitch.value; }
        try { await call('review.attach_picture', params); toast(`Attached to ${placeText(params)}`); }
        catch (e) { return toast(e.message, true); }
        offeredP = null; drawDec(); refresh();
      };
      const detach = async a => {
        try { await call('review.attach_picture', { ...args, op: 'detach', picture: p.picture, place: a.place, ...(a.pitch ? { pitch: a.pitch } : {}) }); toast('Taken off'); }
        catch (e) { return toast(e.message, true); }
        offeredP = null; drawDec(); refresh();
      };
      return h('div', { class: 'offer' },
        thumb(rid, { ...p, caption: [p.caption, p.site ? `from ${p.site}` : null].filter(Boolean).join(' · ') || null }),
        h('div', { class: 'muted', style: { fontSize: '12px' } }, `Picture agent: ${lab}`,
          p.label?.printed_credit ? ` · printed on it: ${p.label.printed_credit}` : null),
        p.page_routes > 1 ? h('div', { class: 'muted', style: { fontSize: '12px' } }, `Its page holds ${p.page_routes} routes.`) : null,
        p.linked_elsewhere?.length ? h('div', { class: 'muted', style: { fontSize: '12px' } }, `A reader linked it to ${p.linked_elsewhere.join(', ')}.`) : null,
        p.attached.map(a => h('div', { class: 'okbox', style: { fontSize: '12px' } }, `Attached to ${placeText(a)} by ${a.actor?.name || 'a person'} on ${(a.at || '').slice(0, 10)}. `,
          h('button', { class: 'btn small', onclick: () => detach(a) }, 'Take off'))),
        h('div', { class: 'row' }, place, pitch, h('button', { class: 'btn small', onclick: attach }, 'Attach')));
    }
    return box;
  }
  function toDescent() {
    const el = dec.querySelector('#descent'), head = dec.querySelector('.dec-h');
    if (el) dec.scrollTo({ top: dec.scrollTop + el.getBoundingClientRect().top - dec.getBoundingClientRect().top - (head?.offsetHeight || 0), behavior: 'smooth' });
  }
  function targets() { return [...dec.querySelectorAll('.fld[data-target]')].map(e => e.dataset.target); }
  function markActive() {
    dec.querySelectorAll('.fld').forEach(e => e.classList.toggle('on', e.dataset.target === active));
    const idx = draftList.findIndex(d => d.crag === crag && d.route === route), prev = draftList[idx - 1], next = draftList[idx + 1];
    // previous / next move through the fields; past the last one lies the next draft
    const ts = targets(), at = ts.indexOf(active);
    fr.setNav({ unit: 'draft', pos: ts.length && at >= 0 ? `${at + 1} / ${ts.length}` : '',
      prev: at > 0 ? () => moveField(-1) : null, next: at >= 0 && at < ts.length - 1 ? () => moveField(1) : null,
      prevStep: prev && { name: prev.name || prev.route, go: () => go(href(rid, `review/${prev.crag}/${prev.route}`)) },
      nextStep: next && { name: next.name || next.route, go: () => go(href(rid, `review/${next.crag}/${next.route}`)) } });
  }
  const activeView = () => allViews(v).find(f => f.target === active);

  setTabs(); drawDec(); drawMap();
  if (!active) { active = targets()[0] || null; markActive(); }
  if (query?.field) {
    const t = query.field;
    const view = allViews(v).find(f => f.target === t);
    if (view && !view.descent && !view.disputed) { expanded.add(t); active = t; drawDec(); }
    const el = dec.querySelector(`[data-target="${CSS.escape(t)}"]`) || (t.startsWith('other_stated') ? dec.querySelector('.ostated') : null);
    if (el) {
      const head = dec.querySelector('.dec-h');
      dec.scrollTop += el.getBoundingClientRect().top - dec.getBoundingClientRect().top - (head?.offsetHeight || 0) - 8;
      if (view?.candidates[0]) showCandidate(view.candidates[0]);
    }
  }
  const prevD = () => { const i = draftList.findIndex(d => d.crag === crag && d.route === route); const d = draftList[i - 1]; if (d) go(href(rid, `review/${d.crag}/${d.route}`)); };
  const nextD = () => { const i = draftList.findIndex(d => d.crag === crag && d.route === route); const d = draftList[i + 1]; if (d) go(href(rid, `review/${d.crag}/${d.route}`)); };
  fr.setExtraKeys([
    [['1', '9'], 'pick', null],
    ['a', 'accept', () => { const f = activeView(); if (f && !f.descent) accept(f); }],
    ['b', 'keep ticked', () => { const f = activeView(); if (f) several(f); }],
    ['e', 'own value', () => { markActive(); const el = dec.querySelector('.fld.on input.inp'); if (el) el.focus(); else if (active) { expanded.add(active); drawDec(); dec.querySelector('.fld.on input.inp')?.focus(); } }],
    ['d', 'descent', toDescent],
    [['[', ']'], 'prev / next draft', e => (e.key === '[' ? prevD() : nextD())],
    [['p', 'l'], 'draw point / line', e => startDraw(e.key === 'p' ? 'point' : 'line')],
    ['m', 'large map', () => setBig(!big)],
    ['Escape', 'cancel drawing', () => { if (mode) cancelDraw(); }],
  ]);
  // number keys pick a source's value in the active field (never in the descent ledger)
  const digit = e => {
    if (e.repeat) return;          // a key held down picks nothing more
    if (e.key === 'Enter' && mode?.type === 'line' && !e.target.closest('input,textarea,select,dialog[open]')) { e.preventDefault(); finishLine(); return; }
    if (!/^[1-9]$/.test(e.key) || e.target.closest('input,textarea,select,dialog[open]')) return;
    const f = activeView();
    if (!f || f.descent) return;
    const i = Number(e.key) - 1;
    if (f.candidates[i]) { e.preventDefault(); pick(f, i); }
  };
  document.addEventListener('keydown', digit);
  window.addEventListener('hashchange', () => document.removeEventListener('keydown', digit), { once: true });
}

function allViews(v) {
  return [...v.disputed, ...v.agreed, ...v.pitches.flatMap(p => [...p.disputed, ...p.agreed])];
}
function allFeatures(v) {
  return [...Object.values(v.sections).flatMap(s => s.map_features), ...v.other_map_features];
}

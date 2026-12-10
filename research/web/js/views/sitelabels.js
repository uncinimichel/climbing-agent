// Site labels: the owner says which websites seen for this place are good, junk or unsure.
// The labels are the known answers the survey agent is tested on. The app's own opinion is
// shown as a suggestion and never saved by itself.
import { call } from '../api.js';
import { h, clear, chip, toast, ext, short, confirmDlg, ago } from '../dom.js';
import { rail, setKeys, setQuery } from '../app.js';

const SHOWS = ['unlabelled', 'good', 'junk', 'unsure', 'all'];
const VALUES = [['good', 'Good', 'g'], ['junk', 'Junk', 'x'], ['unsure', 'Unsure', 'u']];
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const PERM = { allowed: 'allowed', ask_first: 'ask_first', blocked: 'blocked' };

export async function render(ctx) {
  const { rid, main, query } = ctx;
  main.className = 'l-wide';
  const center = h('section', { class: 'pane center' });
  main.append(rail('site_labels'), center);
  let doc = await call('sitelabels.list', { research_id: rid });
  let show = SHOWS.includes(query.show) ? query.show : 'unlabelled';
  let find = query.q || '';
  let sel = query.sel || null;
  let busy = false, noteText = '', noteInput = null;
  const ticked = new Set();

  const val = s => s.label?.value || null;
  const visible = () => doc.sites.filter(s =>
    (show === 'all' || (show === 'unlabelled' ? !val(s) : val(s) === show)) &&
    (!find.trim() || s.site.toLowerCase().includes(find.trim().toLowerCase())));
  const totals = () => {
    const t = { sites: doc.sites.length, labelled: 0, good: 0, junk: 0, unsure: 0 };
    for (const s of doc.sites) if (val(s)) { t.labelled++; t[val(s)]++; }
    return t;
  };
  const syncUrl = () => setQuery({ sel, show: show === 'unlabelled' ? null : show, q: find.trim() || null }, { push: false });
  const open = s => { const u = s?.examples?.[0]?.url; if (u) window.open(u, '_blank', 'noopener,noreferrer'); else toast('This site has no page to open.', true); };

  function select(site, { focusNote = false } = {}) {
    if (site !== sel) noteText = '';
    sel = site; syncUrl(); draw();
    if (focusNote) noteInput?.focus();
  }

  // the next site without a label after this one in the shown order (wrapping), else the nearest shown
  function nextAfter(site) {
    const all = doc.sites, at = all.findIndex(s => s.site === site);
    const shown = new Set(visible().map(s => s.site));
    const later = [...all.slice(at + 1), ...all.slice(0, at + 1)];
    return later.find(s => !val(s) && s.site !== site && shown.has(s.site)) || null;
  }

  function applySaved(saved) {
    for (const s of doc.sites) if (saved[s.site]) s.label = { value: saved[s.site].value, note: saved[s.site].note, by: saved[s.site].by, at: saved[s.site].at };
  }

  async function label(sites, value, note, after) {
    if (busy || !sites.length) return;
    busy = true;
    try {
      const r = sites.length === 1
        ? await call('sitelabels.save', { research_id: rid, site: sites[0], value, ...(note?.trim() ? { note: note.trim() } : {}) })
        : await call('sitelabels.save_many', { research_id: rid, sites, value, ...(note?.trim() ? { note: note.trim() } : {}) });
      applySaved(r.saved || {});
      sites.forEach(s => ticked.delete(s));
      toast(sites.length === 1 ? `${sites[0]}: ${value}` : `${plural(sites.length, 'site')} marked ${value}`);
      noteText = '';
      if (after) {
        const nx = nextAfter(after);
        const still = visible().some(s => s.site === after);
        sel = nx ? nx.site : (still ? after : visible()[0]?.site || null);
        syncUrl();
      }
    } catch (e) {
      toast(e.message, true);   // a person-only refusal is shown as the backend says it
    } finally { busy = false; draw(); }
  }

  async function bulk(value) {
    const sites = [...ticked].filter(s => doc.sites.some(x => x.site === s));
    if (!sites.length) return;
    const ok = await confirmDlg(`Mark ${plural(sites.length, 'site')} as ${value}`,
      h('div', {}, h('p', {}, `${plural(sites.length, 'site')} will be labelled ${value}. A label can be changed later.`),
        h('p', { class: 'muted' }, short(sites.slice(0, 8).join(', ') + (sites.length > 8 ? ', …' : ''), 200))), `Mark ${sites.length} as ${value}`);
    if (ok) await label(sites, value, '', null);
  }

  async function acceptJunk() {
    const sites = doc.sites.filter(s => !val(s) && s.suggestion === 'junk').map(s => s.site);
    if (!sites.length) return;
    const ok = await confirmDlg(`Accept the app's junk suggestion for ${plural(sites.length, 'site')}`,
      h('div', {}, h('p', {}, `${plural(sites.length, 'site')} without a label, where the app thinks every page seen is not about climbing here, will be labelled junk.`),
        h('p', { class: 'muted' }, 'Look through the list first: the app can be wrong. Good labels are never made this way.')), `Label ${sites.length} as junk`);
    if (ok) await label(sites, 'junk', '', null);
  }

  function row(s) {
    const on = s.site === sel, v = val(s);
    const note = () => (on ? (noteInput ? noteInput.value : noteText) : '');
    let input = null;
    if (on) {
      input = h('input', { class: 'inp', type: 'text', placeholder: 'A note with the label (optional)', maxlength: 300, value: noteText, 'aria-label': 'Note with the label',
        oninput: e => { noteText = e.target.value; } });
      noteInput = input;
    }
    return h('div', { class: 'sl-row' + (on ? ' sel' : '') + (v ? ' done' : ''), dataset: { site: s.site }, onclick: () => { if (!on) select(s.site); } },
      h('input', { type: 'checkbox', checked: ticked.has(s.site), 'aria-label': `Tick ${s.site}`,
        onclick: e => e.stopPropagation(),
        onchange: e => { e.target.checked ? ticked.add(s.site) : ticked.delete(s.site); drawBar(); } }),
      h('div', {},
        h('div', { class: 'sl-head' },
          h('b', { class: 'sl-name' }, s.examples?.length ? ext(s.examples[0].url, s.site) : s.site),
          h('span', { class: 'sl-pages' }, plural(s.pages, 'page')),
          s.permission ? chip(s.permission, PERM[s.permission] || '') : null),
        h('div', { class: 'sl-sug' }, `app thinks: ${s.suggestion} · ${s.why}`),
        h('ul', { class: 'sl-ex' }, (s.examples || []).map(e => h('li', {}, ext(e.url, short(e.title || e.url, 70))))),
        v && s.label.by ? h('div', { class: 'sl-saved' }, `Labelled ${v} by ${s.label.by} ${ago(s.label.at)}${s.label.note ? ': ' + s.label.note : ''}`) : null),
      h('div', { class: 'sl-btns' }, VALUES.map(([k, text, key]) =>
        h('button', { class: 'btn', 'aria-pressed': String(v === k), disabled: busy || null,
          onclick: e => { e.stopPropagation(); label([s.site], k, note(), s.site); } }, text, on ? h('span', { class: 'k' }, key) : null))),
      on ? h('div', { class: 'sl-note' }, input) : null);
  }

  let barBox = null;
  function drawBar() {
    if (!barBox) return;
    clear(barBox);
    const n = ticked.size;
    barBox.append(
      h('button', { class: 'btn small', disabled: !n || busy || null, onclick: () => bulk('junk') }, `Mark the ${n} ticked as junk`),
      h('button', { class: 'btn small', disabled: !n || busy || null, onclick: () => bulk('good') }, `Mark the ${n} ticked as good`),
      h('button', { class: 'btn small', disabled: !ticked.size || null, onclick: () => { ticked.clear(); draw(); } }, 'Clear ticks'));
    const junk = doc.sites.filter(s => !val(s) && s.suggestion === 'junk').length;
    barBox.append(h('button', { class: 'btn small', disabled: !junk || busy || null, onclick: acceptJunk },
      `Accept the app's suggestion for the ${junk} unlabelled sites where it says junk`));
  }

  function draw() {
    const top = center.scrollTop;
    clear(center); noteInput = null;
    const vis = visible(), t = totals();
    if (!vis.some(s => s.site === sel)) sel = vis[0]?.site || null;
    const unl = t.sites - t.labelled;
    const fb = (text, v) => h('button', { class: 'fbtn', 'aria-pressed': String(show === v), onclick: () => { show = v; syncUrl(); draw(); } }, text);
    barBox = h('div', { class: 'hdr-actions' });
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Survey · known answers'), h('h1', {}, 'Sites seen for this place: good or junk?'),
        h('div', { class: 'sl-why' }, 'The labels you give become the known answers the survey agent is tested on. Nothing else changes: no lead, page or route is touched. Good means worth keeping for climbing here; junk means not.'),
        h('div', { class: 'sl-progress' }, h('b', {}, `${t.labelled} labelled of ${t.sites}`), ` · ${t.good} good · ${t.junk} junk · ${t.unsure} unsure`,
          h('span', { class: 'sl-bar', 'aria-hidden': 'true' }, h('i', { style: { width: (t.sites ? Math.round(100 * t.labelled / t.sites) : 0) + '%' } }))),
        barBox),
      h('div', { class: 'filters' }, fb(`unlabelled ${unl}`, 'unlabelled'), fb(`good ${t.good}`, 'good'), fb(`junk ${t.junk}`, 'junk'), fb(`unsure ${t.unsure}`, 'unsure'), fb(`all ${t.sites}`, 'all'),
        h('input', { class: 'inp sl-find', type: 'search', placeholder: 'Filter by site name', 'aria-label': 'Filter by site name', value: find,
          oninput: e => { find = e.target.value; syncUrl(); const pos = e.target.selectionStart; draw(); const f = center.querySelector('.sl-find'); f.focus(); f.setSelectionRange(pos, pos); } })));
    drawBar();
    if (!doc.sites.length) {
      center.append(h('div', { class: 'empty' }, h('b', {}, 'No sites seen yet.'), 'Sites appear here once the survey, the route searches or the leads have found pages for this place.'));
    } else if (!vis.length) {
      center.append(h('div', { class: 'empty' }, h('b', {}, show === 'unlabelled' && !find.trim() ? 'Every site has a label.' : 'No site matches.'),
        'Pick another filter above or change the name filter.'));
    } else center.append(vis.map(row));
    center.scrollTop = top;
    center.querySelector('.sl-row.sel')?.scrollIntoView({ block: 'nearest' });
  }

  draw();
  const move = d => {
    const vis = visible(); if (!vis.length) return;
    const i = vis.findIndex(s => s.site === sel);
    select(vis[Math.max(0, Math.min(vis.length - 1, i + d))].site);
  };
  const cur = () => doc.sites.find(s => s.site === sel);
  const mark = v => () => { const s = cur(); if (s) label([s.site], v, noteInput ? noteInput.value : noteText, s.site); };
  setKeys([
    [['j', 'k'], 'site', e => move(e.key === 'j' ? 1 : -1)],
    ['g', 'good', mark('good')],
    ['x', 'junk', mark('junk')],
    ['u', 'unsure', mark('unsure')],
    ['o', 'open first example', () => open(cur())],
    ['c', 'note', () => noteInput?.focus()],
  ]);
}

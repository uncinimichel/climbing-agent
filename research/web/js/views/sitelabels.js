// Site labels: the owner says which websites seen for this place are good, junk or unsure.
// The labels are the known answers the survey agent is tested on. The app's own opinion is
// shown as a suggestion and never saved by itself.
// Drawn in the shared frame (js/shell.js): the sites in the middle, the pages seen on the
// picked one beside it, the three labels in the action bar.
import { call } from '../api.js';
import { h, clear, chip, toast, ext, short, confirmDlg, ago, about } from '../dom.js';
import { setQuery, go } from '../app.js';
import { frame, stepLink } from '../shell.js';

const SHOWS = ['unlabelled', 'good', 'junk', 'unsure', 'all'];
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const PERM = { allowed: 'allowed', ask_first: 'ask_first', blocked: 'blocked' };
const LABEL_CLS = { good: 'allowed', junk: 'blocked', unsure: 'ask_first' };

export async function render(ctx) {
  const { rid, main, query } = ctx;
  const f = frame(main, { kind: 'site_labels', eyebrow: 'Survey', title: 'Sites seen for this place',
    ask: 'Is this site worth keeping for climbing here? Your labels are the known answers the survey agent is tested on.' });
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
  const cur = () => doc.sites.find(s => s.site === sel);
  const syncUrl = () => setQuery({ sel, show: show === 'unlabelled' ? null : show, q: find.trim() || null }, { push: false });
  const open = s => { const u = s?.examples?.[0]?.url; if (u) window.open(u, '_blank', 'noopener,noreferrer'); else toast('This site has no page to open.', true); };

  // the name filter and the list are separate, so typing does not lose the cursor
  const findInput = h('input', { class: 'inp sl-find', type: 'search', placeholder: 'Filter by site name', 'aria-label': 'Filter by site name', value: find,
    oninput: e => { find = e.target.value; syncUrl(); draw(); } });
  const list = h('div', { class: 'fr-list' });
  // what the ticks are for, said where the ticks are
  const tickLine = h('span', { class: 'muted fr-ticks', role: 'status' });
  f.work.append(h('div', { class: 'fr-find' }, findInput, tickLine), list);

  // picking a site changes the mark, the panel beside and the action bar: the list stays as it is
  function select(site) {
    if (site === sel) return;
    noteText = ''; sel = site; syncUrl(); drawPicked();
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
    busy = true; f.setBusy(true);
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

  // the two ways to label many at once: each behind its own confirm dialog, as before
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

  function drawMenu() {
    const n = ticked.size, junk = doc.sites.filter(s => !val(s) && s.suggestion === 'junk').length;
    tickLine.textContent = n ? `${n} ticked · mark them as junk or good from the ⋯ menu above` : '';
    f.setMenu([
      { label: `Mark the ${n} ticked as junk…`, disabled: !n || busy, fn: () => bulk('junk') },
      { label: `Mark the ${n} ticked as good…`, disabled: !n || busy, fn: () => bulk('good') },
      { label: 'Clear ticks', disabled: !n, fn: () => { ticked.clear(); draw(); } },
      { label: `Label junk the ${junk} unlabelled sites the app thinks are junk…`, disabled: !junk || busy, fn: acceptJunk },
    ]);
  }

  function row(s) {
    const v = val(s);
    return h('div', { class: 'fr-row sl-row' + (v ? ' decided' : ''), dataset: { id: s.site }, role: 'button', tabindex: '0',
      onclick: () => select(s.site), onkeydown: e => { if (e.key === 'Enter' && e.target === e.currentTarget) select(s.site); } },
      h('div', { class: 't' },
        h('input', { type: 'checkbox', checked: ticked.has(s.site), 'aria-label': `Tick ${s.site}`,
          onclick: e => e.stopPropagation(),
          onchange: e => { e.target.checked ? ticked.add(s.site) : ticked.delete(s.site); drawMenu(); } }),
        h('b', {}, s.site),
        h('span', { class: 'muted' }, plural(s.pages, 'page')),
        s.permission ? chip(s.permission.replace('_', ' '), PERM[s.permission] || '') : null,
        v ? chip(v, LABEL_CLS[v] || '') : null));
  }

  // beside: the pages seen on the picked site and what the app thinks (a suggestion, never saved)
  function beside(s) {
    if (!s) return h('div', { class: 'fr-b' }, h('p', { class: 'muted' }, 'Pick a site to see the pages seen on it.'));
    const v = val(s);
    return h('div', { class: 'fr-b' },
      h('p', { class: 'fr-what' }, h('b', {}, s.examples?.length ? ext(s.examples[0].url, s.site) : s.site)),
      v && s.label.by ? h('p', { class: 'muted' }, `Labelled ${v} by ${s.label.by} ${ago(s.label.at)}${s.label.note ? ': ' + s.label.note : ''}`) : null,
      h('p', {}, 'The app thinks: ', h('b', {}, s.suggestion), '. ', s.why, h('span', { class: 'muted' }, ' A suggestion only; nothing is saved from it.')),
      h('h2', {}, (s.examples || []).length < s.pages ? `${(s.examples || []).length} of ${plural(s.pages, 'page')} seen` : plural(s.pages, 'page') + ' seen'),
      h('ul', { class: 'sl-ex' }, (s.examples || []).map(e => h('li', {}, ext(e.url, short(e.title || e.url, 90))))));
  }

  function drawPicked() {
    const vis = visible(), s = cur(), i = vis.findIndex(x => x.site === sel);
    list.querySelectorAll('.fr-row.sel').forEach(el => el.classList.remove('sel'));
    const el = sel ? list.querySelector(`.fr-row[data-id="${CSS.escape(sel)}"]`) : null;
    if (el) { el.classList.add('sel'); el.scrollIntoView({ block: 'nearest' }); }
    f.setBeside(beside(s), sel);
    const before = stepLink(rid, 'site_labels', -1), after = stepLink(rid, 'site_labels', 1);
    f.setNav({
      pos: vis.length ? `${Math.max(i, 0) + 1} / ${vis.length}` : '',
      prev: i > 0 ? () => select(vis[i - 1].site) : null,
      next: i >= 0 && i < vis.length - 1 ? () => select(vis[i + 1].site) : null,
      prevStep: before && { name: before.name, go: () => go(before.hash) },
      nextStep: after && { name: after.name, go: () => go(after.hash) },
    });
    // the note goes with the label, so it sits with the buttons
    noteInput = s ? h('input', { class: 'inp', type: 'text', placeholder: 'A note with the label (optional)', maxlength: 300, value: noteText, 'aria-label': 'Note with the label',
      oninput: e => { noteText = e.target.value; } }) : null;
    // the label a site already has is saved again only with a note: that is an edit of the note
    const mark = value => () => {
      const x = cur(); if (!x) return;
      const note = noteInput ? noteInput.value : noteText;
      if (val(x) === value && !note.trim()) { toast(`It is already labelled ${value}. Write a note to change its note.`); return; }
      label([x.site], value, note, x.site);
    };
    const v = s ? val(s) : null;
    f.setActions(s ? [
      { label: v === 'good' ? 'Good (its label now)' : 'Good', key: 'a', hint: 'good', tone: 'primary', fn: mark('good') },
      { label: v === 'unsure' ? 'Unsure (its label now)' : 'Unsure', key: 's', hint: 'unsure', fn: mark('unsure') },
      { label: v === 'junk' ? 'Junk (its label now)' : 'Junk', key: 'x', hint: 'junk', tone: 'danger', fn: mark('junk') },
    ] : [], noteInput);
  }

  function draw() {
    const top = f.work.scrollTop;
    clear(list);
    const vis = visible(), t = totals();
    if (!vis.some(s => s.site === sel)) sel = vis[0]?.site || null;
    f.setCount(t.sites ? { done: t.labelled, total: t.sites } : null);
    f.setTags([{ id: 'unlabelled', label: 'To label', n: t.sites - t.labelled }, { id: 'good', label: 'Good', n: t.good }, { id: 'junk', label: 'Junk', n: t.junk },
      { id: 'unsure', label: 'Unsure', n: t.unsure }, { id: 'all', label: 'All', n: t.sites }],
    show, id => { show = id || 'unlabelled'; syncUrl(); draw(); });
    drawMenu();
    if (!doc.sites.length) {
      list.append(h('div', { class: 'empty' }, h('b', {}, 'No sites seen yet.'), 'Sites appear here once the survey, the route searches or the leads have found pages for this place.'));
    } else if (!vis.length) {
      list.append(h('div', { class: 'empty' }, h('b', {}, show === 'unlabelled' && !find.trim() ? 'Every site has a label.' : 'No site matches.'),
        'Pick another filter above or change the name filter.'));
    } else list.append(...vis.map(row));
    list.append(h('div', { class: 'fr-list-foot' },
      about('sitelabels', 'The labels you give become the known answers the survey agent is tested on. Nothing else changes: no lead, page or route is touched. Good means worth keeping for climbing here; junk means not.')));
    f.work.scrollTop = top;
    drawPicked();
  }

  f.setExtraKeys([
    ['o', 'open first example', () => open(cur())],
    ['c', 'note', () => noteInput?.focus()],
  ]);
  draw();
}

// The six queues of the Agents screen, one anatomy for all: what you are asked, what your
// answer does, a filter, then one card per page (or route): evidence first, controls after.
// Saving is immediate and names what was saved. Held-back pages reach a person only; the
// list actions hide them from agents. The labels are saved by the sheets' own functions
// (training.*), the test answers and the proposed words by disputes.* and vocabulary.*
// (the code of those two cards moved here from the Rules screen).
import { call, askHumanKey } from '../api.js';
import { h, clear, chip, ext, toast, fmtDate, highlight, about } from '../dom.js';
import { frame } from '../shell.js';

export const QUEUE_NAMES = {
  answers: 'Judge test answers', facts: 'Descent, approach and protection', pages: 'Pages with several routes',
  grades: 'Every grade printed', prose: 'Prose pages', words: 'Proposed climbing words',
  changes: 'Changes to the route record', corrections: 'Your corrections',
};
const TITLE = {
  answers: 'Judge test answers', facts: 'Confirm descent, approach and protection', pages: 'Label pages that describe several routes',
  grades: 'List every grade printed', prose: 'Approve drafts for prose pages', words: 'Decide on proposed climbing words',
  changes: 'Decide on proposed changes to the route record', corrections: 'Say which of your corrections should teach the agents',
};
const ASK = {
  answers: 'The agent and the known answer disagree, or a check found a mistake in the answer key. Look at the picture, or read the page\'s words around the agent\'s quote, and say who is right.',
  facts: 'Check the descent, the approach and the protection of one route page against the page itself. The fields hold first guesses: correct them, then confirm each topic. Write only what the page states for this route; leave a field blank when it does not.',
  pages: 'List every route the page describes, with its grade as printed, its length in metres and its pitch count, then confirm the page. The table starts with a first guess.',
  grades: 'Say what each symbol of a grade is (free, obligatory, aid...). Where the page prints more than the known answer holds, add what is missing.',
  prose: 'For every drafted value: approve it if its quote states it for that route, correct it as the page writes it, or mark it not stated. Then approve the page.',
  words: 'Decide whether a climbing word the app recognises belongs in the data dictionary. An agent looked it up on the web; its report is advice and decides nothing.',
  changes: 'Each card is something a page says that the route record cannot hold today. It shows the words of the page, what the record holds now, and what it would hold. What a record can hold is never changed without your say.',
  corrections: 'While you review a research you sometimes type a value over what the sources gave. Each card is one of those. Say whether it shows a mistake the agents should learn from, or something particular to that route.',
};
const WHY = {
  answers: 'An agent returned a grade, a size or a descent number that the known answer does not hold, or holds differently. Code cannot tell whether the gold forgot it or the agent put a printed value on the wrong route or pitch. Read the page\'s words around the agent\'s quote and say who is right.',
};
const DOES = {
  answers: '"The page says this" puts the value into the gold, so every later answer must hold it. "The agent is wrong" leaves the failure standing. "Arguable, leave out" takes the fact out of the scoring and needs a note. Until you judge a case it counts against the agent. "Correct the answer key" changes the known answer for every agent tested on that page; "Keep it as it is" changes nothing.',
  facts: 'A confirmed topic becomes a known answer: once the gold is built, the descent, approach or protection agent is scored against it on that page. Only confirmed values are scored.',
  pages: 'A confirmed page joins the gold on the tuning half: the agents are then tuned to find every route it describes.',
  grades: 'A confirmed card says what each symbol of the grade is. When the gold is built, the agents must give those parts; an unconfirmed card is not scored.',
  prose: 'Each decision is saved as you make it. "Approve this page" turns the decided values into gold; until then nothing on the page is scored.',
  words: 'An accepted word enters the data dictionary with the next code change. Rejecting or asking for more needs a note: the vocabulary agent reads it on its next look.',
  changes: 'An accepted change is built by Claude: the record, the checks, the agents and the screens it names. Nothing changes until you accept. Rejecting or asking for more needs a note.',
  corrections: 'A lesson is used only to improve an agent on the tuning half. It never becomes a test page, so the test stays fair. Nothing here changes the route you corrected.',
};
const UNIT = { answers: ['answer', 'answers'], facts: ['page', 'pages'], pages: ['page', 'pages'], grades: ['route', 'routes'], prose: ['page', 'pages'], words: ['word', 'words'], changes: ['change', 'changes'], corrections: ['correction', 'corrections'] };
const LIMIT = 20;
const halfChip = half => half === 'held back' ? h('span', { class: 'chip s-parked', title: 'A page of the held-back half: shown to a person only. Nobody who improves an agent reads it.' }, 'held-back page')
  : h('span', { class: 'chip', title: 'A page of the tuning half: Claude may read it to improve the agents.' }, 'tuning page');
function decidedLine(d, old) {
  if (d) return h('p', { class: 'ag-decided' }, `Decided by ${d.by || '?'} on ${fmtDate(d.at)}. You can still change it.`);
  return old ? h('p', { class: 'ag-decided' }, old) : null;
}
const short = (s, n) => (s || '').length > n ? s.slice(0, n - 1) + '…' : s || '';

// the page's text, with an English reading aid behind a tab where the sheet had one
function textBox(text, english, language, quotes) {
  const box = h('div', { class: 'captext ag-text', tabindex: '0', 'aria-label': 'The page text, as the agents read it' });
  const show = en => { clear(box); box.append(en ? english : quotes ? highlight(text, quotes) : text); };
  show(false);
  const tabs = english ? h('div', { class: 'ag-tabs', role: 'group', 'aria-label': 'Which text to show' },
    [['Original', false], [`English (machine translation${language ? ' from ' + language : ''}: a reading aid only)`, true]].map(([t, v]) =>
      h('button', { class: 'fbtn', 'aria-pressed': String(!v), onclick: e => { show(v); for (const b of e.target.parentNode.children) b.setAttribute('aria-pressed', String(b === e.target)); } }, t))) : null;
  return { node: h('div', { class: 'ag-left' }, tabs, box), box };
}

// ===================================================================== descent, approach, protection
const tri = v => v === true ? 'yes' : v === false ? 'no' : 'none';
const untri = s => s === 'yes' ? true : s === 'no' ? false : null;
function factsCard(c, ctx) {
  if (c.hidden) return hiddenCard(c);
  const el = h('article', { class: 'box ag-card', tabindex: '-1', 'aria-label': `${c.route}, ${c.source}` });
  const decided = h('div', {});
  const setDecided = () => { clear(decided); decided.append(decidedLine(c.decided, ['descent', 'approach', 'protection'].some(t => c[t]?.by === 'human') ? 'Decided on the old sheet.' : null)); };
  setDecided();
  const save = async what => {
    try {
      const r = await call('training.facts_save', { id: c.id, descent: c.descent, approach: c.approach, protection: c.protection, note: c.note || '' });
      c.decided = r.decided; setDecided(); ctx.counts(r.counts); toast(`Saved: ${what}, ${c.route}`);
    } catch (e) { toast(`Not saved: ${e.message}. Try again; if it repeats, reload the page.`, true); }
  };
  const english = (key) => {
    if (!c.english) return null;
    const e = c.english.sections?.[key];
    if (!e) return h('p', { class: 'ag-en muted' }, 'English reading aid: not translated yet.');
    return h('div', { class: 'ag-en' }, h('span', { class: 'mt-lab' }, `English, machine translation from ${c.language}: a reading aid only, label from the original`), h('p', {}, e.english),
      e.missing?.length ? h('p', { class: 'ag-miss' }, `Check the original: the translation lost ${e.missing.join(', ')}`) : null);
  };
  const inp = (o, k, cls, ph, changed, label) => h('input', { class: `inp ${cls}${o.confirmed ? '' : ' ag-guess'}`, type: 'text', value: o[k] ?? '', placeholder: ph, 'aria-label': label, onchange: e => { o[k] = e.target.value; changed(); } });
  const lines = (o, k, changed, label) => h('textarea', { class: 'inp ag-lines' + (o.confirmed ? '' : ' ag-guess'), 'aria-label': label, placeholder: 'Copy the passage from the page, one per line. Leave empty when the page does not say.', onchange: e => { o[k] = e.target.value.split('\n').map(x => x.trim()).filter(Boolean); changed(); } }, (o[k] || []).join('\n'));
  const pts = (o, ch, label) => h('input', { class: 'inp ag-m' + (o.confirmed ? '' : ' ag-guess'), type: 'text', value: (o.points || []).join('; '), placeholder: 'none stated', 'aria-label': label, onchange: e => { o.points = e.target.value.split(';').map(x => x.trim()).filter(Boolean); ch(); } });
  const statedSel = (o, ch, label) => h('select', { class: 'inp', 'aria-label': label, onchange: e => { o.stated = untri(e.target.value); ch(); } },
    [['yes', 'yes, the page states it'], ['no', 'no, the page says nothing'], ['none', 'not judged (only hinted at)']].map(([v, t]) => h('option', { value: v, selected: tri(o.stated) === v }, t)));
  const abs = o => Object.keys(o.abseils || {}).sort((a, b) => a - b).map(k => o.abseils[k]).join(', ');
  const row = (label, ...kids) => h('div', { class: 'ag-frow' }, h('label', {}, label), ...kids);

  function block(topic, title, section, key, body) {
    const o = c[topic];
    const b = h('div', { class: 'ag-blk' + (o.confirmed ? ' done' : '') });
    const btn = h('button', { class: 'btn small' + (o.confirmed ? '' : ' primary'), onclick: async () => {
      o.confirmed = !o.confirmed; o.touched = true; o.by = 'human'; o.needs_you = null; o.audit = false;
      await save(`${title.toLowerCase()} ${o.confirmed ? 'confirmed' : 'no longer confirmed'}`); const nb = block(topic, title, section, key, body); b.replaceWith(nb); nb.querySelector('button')?.focus();
    } }, o.confirmed ? (o.by === 'second reader' ? 'Accepted by the second reader: undo' : 'Confirmed: undo') : `Confirm ${topic}`);
    const changed = () => { o.confirmed = false; o.touched = true; b.classList.remove('done'); btn.className = 'btn small primary'; btn.textContent = `Confirm ${topic}`; save(`${title.toLowerCase()}, not confirmed yet`); };
    b.append(h('div', { class: 'ag-blk-h' }, h('h3', {}, title), o.confirmed ? chip(o.by === 'second reader' ? 'accepted by the second reader' : 'confirmed', 's-captured') : chip('first guess: check it', 'gate'), h('span', { class: 'spacer' }), btn),
      o.needs_you ? h('p', { class: 'ag-why' }, 'Needs you: ' + o.needs_you) : null,
      o.audit && o.by === 'second reader' ? h('p', { class: 'ag-why audit' }, 'Audit: the second reader accepted this one. Check it; confirm it if it is right, or correct it.') : null,
      section ? h('p', { class: 'dq-orig ag-secq' }, section) : h('p', { class: 'muted ag-none' }, `The site marks no ${key === 'gear' ? 'gear' : topic} section on this page. Look in the page text.`),
      section ? english(key) : null, body(o, changed));
    return b;
  }
  const { node: left } = textBox(c.text, c.english?.text, c.language);
  const enLines = (o, k) => c.english ? (o[k] || []).filter(s => c.english.statements?.[s]).map(s => h('div', { class: 'ag-en-l' }, '→ ' + c.english.statements[s])) : null;
  el.append(
    h('div', { class: 'ag-card-top' }, chip('descent · approach · protection', 'lang'), halfChip(c.half), h('span', { class: 'chip' }, c.source),
      h('b', { class: 'ag-card-name' }, c.route), ext(c.url, 'open the page'), h('span', { class: 'mono muted' }, c.id)),
    decided,
    h('div', { class: 'ag-cols' }, left, h('div', { class: 'ag-right' },
      block('descent', 'Descent', c.sections.descent, 'descent', (o, ch) => [
        row('Is a descent stated?', statedSel(o, ch, 'Is a descent stated?')),
        row('Abseils (how many)', inp(o, 'abseil_count', 'ag-s', 'not stated', ch, 'Abseils, how many'), h('label', { class: 'ag-l2' }, 'Rope needed (m)'), inp(o, 'rope_length_m', 'ag-s', 'not stated', ch, 'Rope needed in metres')),
        row('Each abseil (m), in order', h('input', { class: 'inp ag-m' + (o.confirmed ? '' : ' ag-guess'), type: 'text', value: abs(o), placeholder: 'not stated, or 25, 30, 30', 'aria-label': 'Each abseil in metres, in order', onchange: e => { o.abseils = {}; e.target.value.split(/[,;\s]+/).filter(Boolean).forEach((v, i) => { o.abseils[i + 1] = v; }); ch(); } })),
        row('Every way down', h('textarea', { class: 'inp ag-m' + (o.confirmed ? '' : ' ag-guess'), rows: 3, 'aria-label': 'Every way down, one per line', placeholder: 'one way per line: the page\'s words | abseils | rope m | each abseil m\n2 rappels de 30 m par la voie voisine | 2 | | 30, 30\nà pied en faisant le tour',
          value: (o.ways || []).map(w => [w.words, w.abseil_count ?? '', w.rope_length_m ?? '', Object.values(w.abseils || {}).join(', ')].join(' | ').replace(/( \| )+$/, '')).join('\n'),
          onchange: e => { o.ways = e.target.value.split('\n').map(l => l.split('|').map(x => x.trim())).filter(p => p[0]).map(p => ({ words: p[0], abseil_count: p[1] || null, rope_length_m: p[2] || null, abseils: Object.fromEntries((p[3] || '').split(/[,;]+/).map(x => x.trim()).filter(Boolean).map((v, i) => [i + 1, v])) })); if (!o.ways.length) delete o.ways; ch(); } })),
        h('p', { class: 'muted ag-hint' }, 'When the page gives two or more ways down, list each one here in the page\'s words, with only the numbers the page ties to that way, and leave the three boxes above blank. On foot counts as a way. Leave this box empty to say nothing about the ways.'),
        row('Abseils go down another route', h('input', { class: 'inp ag-m' + (o.confirmed ? '' : ' ag-guess'), type: 'text', value: o.down_route ?? '', placeholder: 'the other route, in the page\'s words', 'aria-label': 'The other route the abseils go down', onchange: e => { const v = e.target.value.trim(); if (v) o.down_route = v; else delete o.down_route; ch(); } })),
        row('Lengths tied to no abseil (m)', h('input', { class: 'inp ag-m' + (o.confirmed ? '' : ' ag-guess'), type: 'text', value: (o.other_lengths || []).join(', '), placeholder: 'a length in the gear list: 30', 'aria-label': 'Abseil lengths the page ties to no abseil', onchange: e => { const v = e.target.value.split(/[,;\s]+/).filter(Boolean); if (v.length) o.other_lengths = v; else delete o.other_lengths; ch(); } })),
        row('Abseils to reach the start', h('input', { class: 'inp ag-m' + (o.confirmed ? '' : ' ag-guess'), type: 'text', value: o.approach_abseils ? [o.approach_abseils.abseil_count ?? '', o.approach_abseils.rope_length_m ?? '', Object.values(o.approach_abseils.abseils || {}).join(', ')].join(' | ').replace(/( \| )+$/, '') : '', placeholder: 'abseils | rope m | each abseil m: 3 | 50 | 30, 20, 50', 'aria-label': 'Abseils made to reach the start',
          onchange: e => { const p = e.target.value.split('|').map(x => x.trim()); if (p.some(Boolean)) o.approach_abseils = { abseil_count: p[0] || null, rope_length_m: p[1] || null, abseils: Object.fromEntries((p[2] || '').split(/[,;]+/).map(x => x.trim()).filter(Boolean).map((v, i) => [i + 1, v])) }; else delete o.approach_abseils; ch(); } })),
        h('p', { class: 'muted ag-hint' }, 'Abseils made to reach the start are not the way down: write them only in this last box. Leave any of these three empty to say nothing about it.'),
        row('Coordinates stated', pts(o, ch, 'Coordinates of an abseil anchor or the way down'), h('span', { class: 'muted ag-hint' }, 'of an abseil anchor or the way down; "lat, lng", several separated by ;')),
        h('p', { class: 'muted ag-hint' }, 'A wrong abseil or rope length can kill. Write only a number the page states for this route\'s descent; never count a list or take the longest abseil as the rope. If the page gives a choice, leave the numbers blank and say so in the note.')]),
      block('approach', 'Approach and parking', c.sections.approach, 'approach', (o, ch) => [
        row('Is an approach stated?', statedSel(o, ch, 'Is an approach stated?'), c.approach_time ? h('span', { class: 'muted ag-hint' }, `the page's box shows ${c.approach_time}`) : null),
        row('Coordinates stated', pts(o, ch, 'Coordinates of the parking or the start'), h('span', { class: 'muted ag-hint' }, `parking or start of the route; "lat, lng". ${c.coordinates_on_page ? 'This page shows coordinate numbers.' : 'No coordinate numbers found on this page.'}`))]),
      block('protection', 'Protection and gear', c.sections.gear, 'gear', (o, ch) => [
        o.format === 2 ? null : h('p', { class: 'muted ag-hint' }, 'Protection is asked in a narrower form on a few pages first. This page is not one of them yet: nothing to do here.'),
        h('p', { class: 'ag-q' }, '1. What are the belays on the way up?'), lines(o, 'belays', ch, 'What are the belays on the way up'), enLines(o, 'belays'),
        h('p', { class: 'ag-q' }, '2. What gear is in place on the pitches?'), lines(o, 'fixed_gear', ch, 'What gear is in place on the pitches'), enLines(o, 'fixed_gear'),
        h('p', { class: 'ag-q' }, '3. How is the route equipped overall?'), lines(o, 'style', ch, 'How is the route equipped overall'), enLines(o, 'style'),
        h('p', { class: 'ag-q' }, '4. What does the page say about placing your own gear on a pitch?'), lines(o, 'own_gear', ch, 'What the page says about placing your own gear on a pitch'), enLines(o, 'own_gear'),
        h('p', { class: 'muted ag-hint' }, 'Question 4 is new (2026-12-09). Leave it untouched to say nothing; a list of gear to carry is not an answer.')]),
      h('input', { class: 'inp ag-note', type: 'text', placeholder: 'Note (optional): anything unclear, or why a topic should not be used', 'aria-label': 'Note', value: c.note || '', onchange: e => { c.note = e.target.value; save('note'); } }))));
  return el;
}

// ===================================================================== several routes on a page
function pagesCard(c, ctx) {
  const el = h('article', { class: 'box ag-card' + (c.confirmed ? ' done' : ''), tabindex: '-1', 'aria-label': c.url });
  const draw = () => { const n = pagesCard(c, ctx); el.replaceWith(n); return n; };
  const save = async (what, redraw = false) => {
    try {
      const r = await call('training.pages_save', { id: c.id, routes: c.routes, confirmed: !!c.confirmed, note: c.note || '' });
      c.decided = r.decided; ctx.counts(r.counts); toast(`Saved: ${what}`);
      if (redraw) draw().focus(); else { const d = el.querySelector('.ag-decided-slot'); clear(d); d.append(decidedLine(c.decided)); }
    } catch (e) { toast(`Not saved: ${e.message}. Try again; if it repeats, reload the page.`, true); }
  };
  const touched = what => { c.confirmed = false; el.classList.remove('done'); save(what); };
  const cell = (r, k, cls, ph, label) => h('td', { class: cls }, h('input', { class: 'inp' + (c.confirmed ? '' : ' ag-guess'), type: 'text', value: r[k] ?? '', placeholder: ph, 'aria-label': label, onchange: e => { r[k] = e.target.value; touched(`${label} of ${r.name || 'a new route'}`); } }));
  const { node: left } = textBox(c.text, c.english, c.language);
  el.append(
    h('div', { class: 'ag-card-top' }, chip('several routes', 'lang'), halfChip('tuning'), h('span', { class: 'chip' }, c.domain || ''), ext(c.url, 'open the page'),
      h('span', { class: 'spacer' }), h('button', { class: 'btn small' + (c.confirmed ? '' : ' primary'), onclick: () => { c.confirmed = !c.confirmed; save(c.confirmed ? `page confirmed with ${c.routes.length} routes` : 'page no longer confirmed', true); } },
        c.confirmed ? 'Confirmed: undo' : 'Confirm page')),
    h('div', { class: 'ag-decided-slot' }, decidedLine(c.decided)),
    h('div', { class: 'ag-cols' }, left, h('div', { class: 'ag-right' },
      c.confirmed ? null : h('p', { class: 'muted ag-hint' }, 'The table is a first guess: correct it against the page. One row per route the page describes with at least one fact; delete routes only mentioned by name, "nearby" cards and anything that is not a climbing route. A height gain or an altitude is not a length.'),
      h('div', { class: 'ag-tw' }, h('table', { class: 'tbl ag-routes' }, h('thead', {}, h('tr', {}, ['Route name', 'Grade as printed', 'Length (m)', 'Pitches', ''].map(x => h('th', {}, x)))),
        h('tbody', {}, c.routes.map((r, i) => h('tr', {}, cell(r, 'name', '', 'name', 'Route name'), cell(r, 'grade', 'ag-g', 'none', 'Grade as printed'), cell(r, 'length_m', 'ag-n', 'none', 'Length in metres'), cell(r, 'pitches', 'ag-n', 'none', 'Pitches'),
          h('td', {}, h('button', { class: 'btn small', title: 'Delete this row', 'aria-label': `Delete the row ${r.name || i + 1}`, onclick: () => { const [x] = c.routes.splice(i, 1); c.confirmed = false; save(`deleted ${x.name || 'a row'}`, true); } }, 'Delete'))))))),
      h('div', { class: 'row wrap ag-gap' }, h('button', { class: 'btn small', onclick: () => { c.routes.push({ name: '', grade: '', length_m: null, pitches: null }); draw().querySelector('tbody tr:last-child input')?.focus(); } }, 'Add a route'),
        h('span', { class: 'muted' }, `${c.routes.length} routes`)),
      h('input', { class: 'inp ag-note', type: 'text', placeholder: 'Note (optional): anything unclear, or why this page should not be used', 'aria-label': 'Note', value: c.note || '', onchange: e => { c.note = e.target.value; save('note'); } }))));
  return el;
}

// ===================================================================== grade parts
function gradesCard(c, ctx, meta) {
  if (c.hidden) return hiddenCard(c, `${c.count} route${c.count === 1 ? '' : 's'}`);
  const el = h('article', { class: 'box ag-card' + (c.confirmed ? ' done' : ''), tabindex: '-1', 'aria-label': `grade ${c.grade}` });
  const draw = () => { const n = gradesCard(c, ctx, meta); el.replaceWith(n); return n; };
  const save = async (what, redraw = true) => {
    try {
      const r = await call('training.grades_save', { key: c.key, symbols: c.symbols, confirmed: !!c.confirmed, note: c.note || '' });
      c.decided = r.decided; ctx.counts(r.counts); toast(`Saved: ${what} (grade ${c.grade})`);
      if (redraw) draw();
    } catch (e) { toast(`Not saved: ${e.message}. Try again; if it repeats, reload the page.`, true); }
  };
  const changed = what => { c.confirmed = false; save(what); };
  const reads = () => { const p = {}; for (const s of c.symbols) if (!['other', 'not_a_grade'].includes(s.part) && !(s.part in p)) p[s.part] = s.symbol + (s.part === 'free' && s.system && s.system !== 'unknown' ? ` (${s.system})` : '');
    const t = Object.entries(p); return t.length ? ['Reads as: ', t.map(([k, v], i) => [i ? ' · ' : '', `${k.replace(/_/g, ' ')} `, h('b', {}, v)])] : 'Reads as: no grade part'; };
  const add = h('input', { class: 'inp ag-s', type: 'text', placeholder: 'e.g. 6a', 'aria-label': 'Symbol to add' });
  const doAdd = () => { const v = add.value.trim(); if (!v) return; c.symbols.push({ symbol: v, part: 'obligatory', system: null }); changed(`added ${v}`); };
  add.addEventListener('keydown', e => { if (e.key === 'Enter') doAdd(); });
  const passage = (p, name) => {
    const at = name ? p.before.lastIndexOf(name) : -1;
    const before = at < 0 ? [p.before] : [p.before.slice(0, at), h('b', {}, name), p.before.slice(at + name.length)];
    return h('p', { class: 'disp-pass' }, before, p.grade ? h('mark', { class: 'q' }, p.grade) : null, p.after);
  };
  el.append(
    h('div', { class: 'ag-card-top' }, chip('grades', 'lang'), halfChip(c.half), h('b', { class: 'mono ag-grade' }, c.grade),
      h('span', { class: 'muted' }, c.own ? `${c.examples[0]?.route} · this route only` : `${c.count} route${c.count === 1 ? '' : 's'} with this grade`),
      h('span', { class: 'spacer' }), h('button', { class: 'btn small' + (c.confirmed ? '' : ' primary'), onclick: () => { c.confirmed = !c.confirmed; save(c.confirmed ? 'confirmed' : 'no longer confirmed'); } }, c.confirmed ? 'Confirmed: undo' : 'Confirm')),
    decidedLine(c.decided),
    c.own ? h('div', { class: 'warnbox' }, h('b', {}, 'The page prints more than this grade. '), `Near it: ${c.more.join(', ')}. Read the passage below and add any symbol that is missing (for example the obligatory grade).`) : null,
    h('details', { class: 'ag-where', open: true }, h('summary', {}, `Where it is printed (${c.examples.length} page${c.examples.length === 1 ? '' : 's'})`),
      c.examples.map(e => e.hidden ? h('div', { class: 'ag-ex muted' }, e.hidden) : h('div', { class: 'ag-ex' }, h('b', {}, e.route), ' ', halfChip(e.half), ' ', ext(e.url, 'open the page'), passage(e.passage, e.route)))),
    h('div', { class: 'ag-syms' }, c.symbols.map(s => h('div', { class: 'ag-sym' + (c.confirmed ? '' : ' ag-guess') }, h('b', { class: 'mono' }, s.symbol),
      h('select', { class: 'inp', 'aria-label': `What ${s.symbol} is`, onchange: e => { s.part = e.target.value; if (s.part === 'free' && !s.system) s.system = 'unknown'; changed(`${s.symbol} is ${s.part.replace(/_/g, ' ')}`); } },
        meta.parts.map(p => h('option', { value: p, selected: p === s.part }, p.replace(/_/g, ' ')))),
      s.part === 'free' ? h('select', { class: 'inp', 'aria-label': `System of ${s.symbol}`, onchange: e => { s.system = e.target.value; changed(`${s.symbol} is ${s.system}`); } },
        meta.systems.map(p => h('option', { value: p, selected: p === (s.system || 'unknown') }, p.replace(/_/g, ' ')))) : null))),
    h('div', { class: 'row wrap ag-gap' }, h('span', { class: 'muted' }, 'Add a symbol the page prints:'), add, h('button', { class: 'btn small', onclick: doAdd }, 'Add'),
      c.symbols.length > 1 ? h('button', { class: 'btn small', onclick: () => { const x = c.symbols.pop(); changed(`removed ${x.symbol}`); } }, `Remove “${c.symbols[c.symbols.length - 1].symbol}”`) : null),
    h('p', { class: 'ag-reads' }, reads()),
    h('input', { class: 'inp ag-note', type: 'text', placeholder: 'Note (optional): anything unclear, or why this should not be scored', 'aria-label': 'Note', value: c.note || '', onchange: e => { c.note = e.target.value; save('note', false); } }));
  return el;
}

function gradesLegend() {
  const r = (a, b, c) => h('tr', {}, h('td', {}, h('code', { class: 'mono' }, a)), h('td', {}, b), h('td', { class: 'muted' }, c));
  return h('details', { class: 'box ag-legend' }, h('summary', {}, 'What each choice means'),
    h('div', { class: 'ag-tw' }, h('table', { class: 'tbl' }, h('thead', {}, h('tr', {}, h('th', {}, 'Choice'), h('th', {}, 'What it means'), h('th', {}, 'Example'))), h('tbody', {},
      r('free', 'The hardest climbing on the route when you climb it properly, the rope and gear only there to catch a fall. The grade most people quote. Pick its system in the second box.', 'the 6b of 6b/A2'),
      r('obligatory', 'The hardest climbing you cannot avoid by pulling on a quickdraw or standing in a sling. Always the same as or easier than the free grade. Pages write it "obl.", "obligado", "obligatoire".', 'the 6a of 6b+ (6a obl.)'),
      r('aid', 'How hard the pulling-on-gear sections are (Spanish pages: Artificial; French: artif). A0 is grabbing a bolt; A1, A2 and up mean standing in ladders.', 'the A2 of 6b/A2'),
      r('alpine', 'One overall grade for the whole outing: F, PD, AD, D, TD, ED (Spanish guides also BD, MD).', 'the PD of III, PD'),
      r('british adjectival', 'The British overall grade for a trad route.', 'the E2 of E2 5b'),
      r('commitment, objective danger, equipment, exposure', 'Camptocamp-style ratings: how hard to retreat; rockfall and similar dangers; how good the gear in place is; how bad a fall would be.', 'II, X2, P2, E1'),
      r('other', 'A real grade of another kind (ice, mixed, protection letters).', 'WI4, R'),
      r('not a grade', 'A word or number that is no grade at all.', 'obl, max')))),
    h('p', { class: 'muted ag-hint' }, '6b/A2 usually means "6b if you free it, or A2 if you aid it". V-, V and V+ are free grades that can belong to either system: on a Spanish or French sport page going "V, V+, 6a" choose french; on an alpine page with VI and VII choose uiaa; choose unknown if the page does not make it clear.'));
}

// ===================================================================== prose drafts
const PROSE_ACT = [['approve', 'Approve'], ['correct', 'Correct'], ['not_stated', 'Not stated']];
function proseCard(c, ctx) {
  if (c.hidden) return hiddenCard(c);
  const el = h('article', { class: 'box ag-card' + (c.state === 'done' ? ' done' : ''), tabindex: '-1', 'aria-label': c.url });
  const dec = c.decision?.routes ? c.decision : { routes: c.routes.map(() => ({ fields: {}, pitch_grades: {} })), skip: !!c.decision?.skip };
  while (dec.routes.length < c.routes.length) dec.routes.push({ fields: {}, pitch_grades: {} });
  const draw = () => { const n = proseCard(c, ctx); el.replaceWith(n); return n; };
  const status = h('div', {});
  const setStatus = () => { clear(status); status.append(decidedLine(c.decided),
    c.approved_at && !c.changed ? h('p', { class: 'ag-decided ok' }, c.decision?.skip ? 'Left out on purpose: it is not gold.' : `Approved on ${fmtDate(c.approved_at)}: its values are gold.`) : null,
    c.approved_at && c.changed ? h('p', { class: 'ag-why audit' }, 'Changed since it was approved: approve the page again to put the change into the gold.') : null,
    c.approve_problems?.length ? h('div', { class: 'ag-why' }, 'Not approved: ', c.approve_problems.join('; ')) : null);
    if (approveBtn) { const done = c.approved_at && !c.changed; approveBtn.disabled = !!done; approveBtn.textContent = done ? 'Approved' : c.approved_at ? 'Approve this page again' : 'Approve this page'; } };
  let approveBtn = null;
  const save = async what => {
    try {
      const r = await call('training.prose_save', { id: c.id, routes: dec.routes, skip: !!dec.skip });
      c.decision = dec; c.decided = r.decided; if (c.approved_at) c.changed = true; ctx.counts(r.counts); setStatus(); toast(`Saved: ${what}, ${c.routes[0]?.fields?.name?.value || c.id}`);
    } catch (e) { toast(`Not saved: ${e.message}. Try again; if it repeats, reload the page.`, true); }
  };
  const quotes = [];
  const { node: left, box } = textBox(c.text, null, c.language, (() => { for (const r of c.routes) { for (const v of Object.values(r.fields)) if (v.quote) quotes.push(v.quote); for (const p of r.pitch_grades) if (p.quote) quotes.push(p.quote); } return quotes; })());
  const find = q => { const m = [...box.querySelectorAll('mark.q')].find(x => x.dataset.q === q); if (!m) return; m.scrollIntoView({ block: 'center' }); m.classList.add('hot'); setTimeout(() => m.classList.remove('hot'), 1400); };
  const valueRow = (ri, kind, key, label, v) => {
    const cur = dec.routes[ri][kind][key];
    const name = `${c.id}-${ri}-${kind}-${key}`;
    const txt = h('input', { class: 'inp ag-s', type: 'text', placeholder: 'as written', 'aria-label': `Corrected ${label}`, value: cur?.action === 'correct' ? String(cur.value ?? '') : '', disabled: cur?.action !== 'correct',
      onchange: e => { dec.routes[ri][kind][key] = { action: 'correct', value: e.target.value }; save(`${label} corrected to ${e.target.value}`); } });
    const radios = PROSE_ACT.map(([a, t]) => h('label', { class: 'ag-radio' }, h('input', { type: 'radio', name, value: a, checked: cur?.action === a, onchange: () => {
      txt.disabled = a !== 'correct';
      if (a === 'correct') { txt.focus(); dec.routes[ri][kind][key] = { action: 'correct', value: txt.value }; if (!txt.value) return; } else dec.routes[ri][kind][key] = { action: a };
      save(`${label}: ${t.toLowerCase()}`);
    } }), ' ', t));
    return h('tr', {}, h('td', {}, label), h('td', {}, h('div', { class: 'ag-val' }, v.value == null ? h('i', { class: 'muted' }, 'nothing (not stated)') : String(v.value)),
      v.quote ? h('button', { class: 'ag-quote', title: 'Show it in the page', onclick: () => find(v.quote) }, `“${short(v.quote, 160)}”`) : null,
      v.quote_en ? h('div', { class: 'ag-en-l' }, '→ ' + v.quote_en) : null, v.note ? h('div', { class: 'ag-hint', style: { color: 'var(--warn)' } }, v.note) : null),
    h('td', {}, h('div', { class: 'ag-ctl' }, radios[0], radios[1], txt, radios[2])));
  };
  const rows = [];
  c.routes.forEach((r, ri) => {
    rows.push(h('tr', {}, h('th', { colspan: '3' }, `Route ${ri + 1}`)));
    for (const f of ['name', 'grade', 'length_m', 'pitches']) rows.push(valueRow(ri, 'fields', f, f === 'length_m' ? 'length (m)' : f, r.fields[f]));
    for (const p of r.pitch_grades) rows.push(valueRow(ri, 'pitch_grades', String(p.number), `pitch ${p.number} grade`, p));
  });
  const approve = h('button', { class: 'btn small primary', onclick: async () => {
    approve.disabled = true;
    try { const r = await call('training.prose_approve', { id: c.id }); ctx.counts(r.counts); Object.assign(c, { approved_at: new Date().toISOString(), changed: false, approve_problems: null, state: 'done', decided: r.decided });
      toast(r.skipped ? 'Saved: the page is left out of the gold' : `Approved: the values of this page are gold (${r.gold_items} prose pages in the gold)`); draw().focus(); }
    catch (e) { toast(e.message, true); approve.disabled = false; c.approve_problems = [e.message.replace(/^not approved: /, '')]; setStatus(); } } }, 'Approve this page');
  approveBtn = approve;
  el.append(
    h('div', { class: 'ag-card-top' }, chip('prose', 'lang'), halfChip(c.half), h('span', { class: 'chip lang' }, c.language), h('span', { class: 'chip' }, c.source), ext(c.url, 'open the page'), h('span', { class: 'mono muted' }, c.id)),
    status,
    c.problems.length ? h('div', { class: 'ag-why' }, 'Problems the draft check found: ', c.problems.join('; ')) : null,
    c.summary_en ? h('details', { class: 'dq-mt' }, h('summary', {}, h('span', { class: 'mt-lab' }, 'English reading aid')), h('p', {}, c.summary_en)) : null,
    h('p', { class: 'muted ag-hint' }, 'Each value is a draft: approve it if the quote states it for that route, as written; correct it (type it exactly as the page writes it); or mark it not stated. Nothing about a descent belongs here. Click a quote to find it in the page.'),
    h('div', { class: 'ag-cols' }, left, h('div', { class: 'ag-right' }, h('div', { class: 'ag-tw' }, h('table', { class: 'tbl ag-prose' }, h('thead', {}, h('tr', {}, h('th', {}, 'Value'), h('th', {}, 'Draft and its quote'), h('th', {}, 'Your decision'))), h('tbody', {}, rows))),
      h('div', { class: 'row wrap ag-gap' }, h('label', { class: 'ag-radio' }, h('input', { type: 'checkbox', checked: !!dec.skip, onchange: e => { dec.skip = e.target.checked; save(e.target.checked ? 'the page will be left out' : 'the page is no longer left out'); } }), ' Leave this page out of the gold'),
        h('span', { class: 'spacer' }), approve))));
  setStatus();
  return el;
}

// ===================================================================== test answers (from the Rules screen)
const LANG = { fr: 'French', de: 'German', es: 'Spanish', ca: 'Catalan' };
// the English under a passage: a reading aid, never in place of the page's words
function englishOf(e) {
  if (!e) return null;
  const from = LANG[e.language] || e.language;
  if (!e.ready && !e.quote && !e.around && !e.returned.some(Boolean)) return h('p', { class: 'ag-en muted' }, `This is ${from}. No English yet.`);
  return h('div', { class: 'ag-en' }, h('span', { class: 'mt-lab' }, `English, machine translation from ${from}: a reading aid only, decide from the original`),
    e.returned.filter(Boolean).map(x => h('p', {}, x)),
    e.quote ? h('p', {}, h('b', {}, 'The marked words: '), `“${e.quote}”`) : null,
    e.around ? h('p', {}, e.around) : null,
    e.check.length ? h('p', { class: 'ag-miss' }, `Check the original, the translation is not exact: ${e.check.join(', ')}`) : null);
}
const VERDICT_BTN = [['agent_right', 'The page says this'], ['gold_right', 'The agent is wrong'], ['leave_out', 'Arguable, leave out']];
const shown = v => v === null || v === undefined ? 'nothing' : v === true ? 'a descent' : v === false ? 'no descent' : String(v);
function dispute(group, reload) {
  const c0 = group[0];
  let lastQuote = null;
  const rows = group.map(c => {
    const d = c.decision;
    const note = h('input', { class: 'inp', type: 'text', placeholder: c.proposal ? 'Note (optional)' : 'Note (needed to leave it out)', 'aria-label': `Note for ${c.what}` });
    const act = ([verdict, label]) => h('button', { class: `btn small${d?.verdict === verdict ? ' primary' : ''}`, onclick: async e => { e.target.disabled = true;
      try { await call('disputes.decide', { key: c.key, verdict, note: note.value }); toast(c.fact === 'kind' ? `Saved: ${label.toLowerCase()}` : `Saved: ${c.route}, ${c.what}: ${label.toLowerCase()}`); reload(); } catch (err) { toast(err.message, true); e.target.disabled = false; } } }, label);
    const same = c.quote && c.quote === lastQuote; lastQuote = c.quote;
    const words = c.passage && !same ? h('p', { class: 'disp-pass' }, '…', c.passage.before, h('mark', { class: 'q' }, c.passage.quote), c.passage.after, '…')
      : !c.passage && c.section && !same ? h('p', { class: 'disp-pass' }, h('span', { class: 'muted' }, 'The agent quoted nothing. The descent section the gold knows: '), c.section) : null;
    const en = words || c.returned?.length ? englishOf(c.english) : null;
    const pic = c.picture ? h('div', { class: 'disp-pic', dataset: { dispPic: c.key }, style: { minHeight: '120px', background: 'var(--sunk)', borderRadius: '6px', margin: '8px 0', display: 'flex', justifyContent: 'center' } }) : null;
    const from = c.picture ? h('p', { class: 'muted', dataset: { dispFrom: c.key }, style: { margin: '4px 0 8px' } }) : null;
    if (pic) call('disputes.picture', { key: c.key }).then(r => { pic.append(h('img', { src: `data:${r.content_type};base64,${r.base64}`, alt: 'the picture in question', style: { maxWidth: '100%', maxHeight: '520px', objectFit: 'contain' } }));
      const x = r.from || {}; if (x.page || x.site || x.route) from.append('From ', h('b', {}, x.site || 'an unnamed site'), x.route ? `, on the page about ${x.route}. ` : '. ', x.page ? ext(x.page, 'Open the page') : '',
        h('br'), x.caption ? h('span', {}, 'Caption: ', h('q', {}, x.caption)) : 'No caption or description was kept with this picture.'); })
      .catch(e => pic.append(h('p', { class: 'muted', style: { padding: '12px' } }, `The picture cannot be shown: ${e.message}`)));
    const kind = k => String(k || 'nothing').replace(/_/g, ' ');
    const aKind = k => (/^[aeiou]/.test(kind(k)) ? 'an ' : 'a ') + kind(k);
    if (c.fact === 'kind') return h('div', { class: 'disp-row' },
      h('p', {}, h('b', {}, 'What kind of picture is this?'), c.proposal ? ' Proposed: ' : ' The agent says ', h('b', {}, kind(c.got)), ', the answer sheet says ', h('b', {}, kind(c.gold)), '.'),
      c.proposal ? h('p', {}, c.why) : null,
      pic, from,
      d ? h('p', { class: 'ag-decided' }, `${{ agent_right: `It is ${aKind(c.got)}`, gold_right: `It is ${aKind(c.gold)}`, leave_out: 'Left out', corrected: `It is ${aKind(d.value)}` }[d.verdict]}: decided by ${d.by || '?'} on ${fmtDate(d.at)}${d.note ? ': ' + d.note : ''}. You can still change it.`) : null,
      h('div', { class: 'vocab-act' }, note,
        [['agent_right', `It is ${aKind(c.got)}`], ['gold_right', `It is ${aKind(c.gold)}`], ...(c.proposal ? [] : [['leave_out', 'Both fit, leave out']])].map(act)),
      (() => {
        const right = h('select', { class: 'inp', style: { maxWidth: '220px' }, 'aria-label': 'Another kind' },
          h('option', { value: '' }, 'Another kind…'), (c.choices || []).filter(k => k !== c.got && k !== c.gold).map(k => h('option', { value: k, selected: d?.verdict === 'corrected' && d.value === k }, kind(k))));
        return h('div', { class: 'vocab-act' }, h('span', { class: 'muted', style: { fontSize: '12.5px' } }, 'Neither?'), right,
          h('button', { class: `btn small${d?.verdict === 'corrected' ? ' primary' : ''}`, onclick: async e => { if (!right.value) return toast('Pick the kind first', true); e.target.disabled = true;
            try { await call('disputes.decide', { key: c.key, verdict: 'corrected', note: note.value, value: right.value }); toast(`Saved: it is ${aKind(right.value)}`); reload(); } catch (err) { toast(err.message, true); e.target.disabled = false; } } }, 'Save this kind'));
      })());
    if (c.proposal) return h('div', { class: 'disp-row' },
      h('p', {}, h('b', {}, c.what)),
      h('p', {}, 'The answer key now: ', h('b', {}, c.gold), '. Proposed: ', h('b', {}, c.got), '.'),
      h('p', { class: 'muted' }, c.why), words, en,
      d ? h('p', { class: 'ag-decided' }, `${d.verdict === 'agent_right' ? 'Corrected' : 'Kept as it is'}: decided by ${d.by || '?'} on ${fmtDate(d.at)}${d.note ? ': ' + d.note : ''}. You can still change it.`) : null,
      h('div', { class: 'vocab-act' }, note, [['agent_right', 'Correct the answer key'], ['gold_right', 'Keep it as it is']].map(act)));
    return h('div', { class: 'disp-row' },
      c.fact === 'stated'
        ? h('div', {}, h('p', {}, h('b', {}, 'Does the page describe a way down?'), ' The agent says yes and returned the descent below. The gold says the page never mentions one.'),
            c.returned?.length ? h('ul', { class: 'disp-ret' }, c.returned.map(x => h('li', {}, x))) : null,
            h('p', { class: 'muted', style: { fontSize: '12.5px' } }, '"The page says this" means the page does describe a way down. "The agent is wrong" means these words are not a descent.'))
        : h('p', {}, h('b', {}, c.what), ': the agent returned ', h('b', { class: 'mono' }, c.written ? c.written : (c.got === null || c.got === undefined ? 'nothing' : /length|rope|abseil \d/.test(c.what) ? `${c.got} m` : String(c.got))), ', the gold has ', h('b', { class: 'mono' }, shown(c.gold)), '.'),
      words, en,
      d ? h('p', { class: 'ag-decided' }, `${{ agent_right: 'The page says this', gold_right: 'The agent is wrong', leave_out: 'Left out', corrected: `The right value is ${d.value}` }[d.verdict]}: decided by ${d.by || '?'} on ${fmtDate(d.at)}${d.note ? ': ' + d.note : ''}. You can still change it.`) : null,
      h('div', { class: 'vocab-act' }, note, VERDICT_BTN.map(act)),
      c.fact === 'stated' ? null : (() => {
        const right = h('input', { class: 'inp', type: 'text', style: { maxWidth: '220px', flex: '0 1 220px', minWidth: '140px' }, placeholder: 'The right value', value: d?.verdict === 'corrected' ? String(d.value ?? '') : '', 'aria-label': `The right value for ${c.what}` });
        return h('div', { class: 'vocab-act' }, h('span', { class: 'muted', style: { fontSize: '12.5px' } }, 'Neither is right? Type what the page gives (for example V+/6a):'), right,
          h('button', { class: `btn small${d?.verdict === 'corrected' ? ' primary' : ''}`, onclick: async e => { e.target.disabled = true;
            try { await call('disputes.decide', { key: c.key, verdict: 'corrected', note: note.value, value: right.value }); toast(`Saved: ${c.route}, ${c.what}: the right value is ${right.value}`); reload(); } catch (err) { toast(err.message, true); e.target.disabled = false; } } }, 'Save the right value'));
      })());
  });
  return h('article', { class: 'box vocab disp ag-card', tabindex: '-1', 'aria-label': `${c0.route}, ${c0.agent} agent` },
    h('div', { class: 'ag-card-top' }, chip(`${c0.agent} agent`, 'lang'), halfChip(c0.split === 'test' ? 'held back' : 'tuning'),
      h('b', { class: 'ag-card-name' }, c0.route || (c0.fact === 'kind' ? 'Picture' : '')), c0.url ? ext(c0.url, 'open the page') : null, h('span', { class: 'muted mono' }, `${c0.item} · ${c0.source || ''}`)),
    rows);
}

// ===================================================================== proposed words (from the Rules screen)
function proposal(p, v, reload) {
  const d = p.decision, c = p.check;
  const state = !d ? chip('waiting for you', 's-found') : d.decision === 'accept' ? chip('accepted', 's-captured') : d.decision === 'reject' ? chip('rejected', 's-failed') : chip('you asked for more', 's-found');
  const vcls = { established: 's-captured', not_established: 's-failed', unsure: 's-found' };
  const vtxt = { established: 'agent: established term', not_established: 'agent: found no such term', unsure: 'agent: not sure' };
  const odd = c ? (c.words || []).filter(w => w.verdict !== 'used') : [];
  const report = !c ? h('p', { class: 'muted' }, 'The agent has not looked this word up yet.') : h('div', { class: 'vocab-report' },
    h('div', { class: 'row', style: { flexWrap: 'wrap' } }, chip(vtxt[c.verdict] || c.verdict, vcls[c.verdict] || ''),
      c.gate && c.gate !== 'passed' ? chip('agent not yet passed its eval', 's-failed') : null,
      h('span', { class: 'muted', style: { fontSize: '11.5px' } }, `looked up ${(c.at || '').slice(0, 10)} · ${c.model || ''} · ${(c.sites || []).length} site${(c.sites || []).length === 1 ? '' : 's'}`)),
    c.lowered ? h('p', { class: 'note' }, `Lowered to "not sure" by rule: ${c.lowered}.`) : null,
    c.definition ? h('p', {}, h('b', {}, 'What the sources say it means: '), c.definition) : null,
    c.same_as?.length ? h('p', {}, h('b', {}, 'May repeat a value the dictionary has: '), h('span', { class: 'mono' }, c.same_as.join(', '))) : null,
    odd.length ? h('p', {}, h('b', {}, 'Words to look at: '), odd.map(w => `${w.word} (${w.verdict === 'not_found' ? 'not found' : 'used with another meaning'}${w.note ? ': ' + w.note : ''})`).join('; ')) : null,
    c.remarks ? h('p', {}, h('b', {}, 'Remarks: '), c.remarks) : null,
    c.sources?.length ? h('ul', { class: 'vocab-src' }, c.sources.map(x => h('li', {}, ext(x.url, x.title || x.url), h('div', { class: 'muted' }, `“${x.says}”`)))) : h('p', { class: 'muted' }, 'No source listed.'));
  const note = h('input', { class: 'inp', type: 'text', placeholder: 'Note: why, or what the agent should look for (needed to reject or to ask for more)', 'aria-label': `Note for ${p.code}` });
  const act = (decision, label) => h('button', { class: 'btn small' + (decision === 'accept' ? ' primary' : ''), onclick: async () => {
    try { await call('vocabulary.decide', { id: p.id, decision, note: note.value }); toast(`Saved: ${p.code}: ${label.toLowerCase()}`); reload(); } catch (e) { toast(e.message, true); } } }, label);
  const again = h('button', { class: 'btn small', title: 'Runs the agent with web search; takes about a minute', onclick: async () => {
    again.disabled = true; again.textContent = 'Looking it up…';
    try { await call('vocabulary.check', { ids: [p.id], ungated: !v.gate_open }); toast(`${p.code}: looked up`); reload(); } catch (e) { toast(e.message, true); again.disabled = false; again.textContent = 'Look it up again'; } } }, c ? 'Look it up again' : 'Look it up');
  return h('article', { class: 'box vocab ag-card', tabindex: '-1', 'aria-label': p.code },
    h('div', { class: 'ag-card-top' }, chip(p.family === 'kind' ? 'kind of climbing' : p.family === 'terrain' ? 'shape or steepness of the rock' : p.family === 'hazard' ? 'a yes or no flag the website shows' : 'rock', 'lang'), h('b', { class: 'mono vocab-code' }, p.code), state),
    p.meaning ? h('p', {}, h('b', {}, 'Proposed meaning: '), p.meaning) : null,
    h('p', {}, h('b', {}, 'Words that would name it: '), p.words.join(', ')),
    report,
    d ? h('p', { class: 'ag-decided' }, `${d.decision === 'accept' ? 'Accepted' : d.decision === 'reject' ? 'Rejected' : 'More asked'} by ${d.actor?.name || '?'} on ${fmtDate(d.at)}${d.note ? ': ' + d.note : ''}.${d.decision === 'accept' ? ' It enters the dictionary and the public vocabulary page with the next code change.' : ''} You can still change it.`) : null,
    h('div', { class: 'vocab-act' }, note, act('accept', 'Accept'), act('reject', 'Reject'), act('more_context', 'Ask for more'), again));
}

// ===================================================================== proposed changes to the route record
function changeCard(c, reload) {
  const d = c.decision;
  const state = !d ? chip('waiting for you', 's-found') : d.decision === 'accept' ? chip('accepted', 's-captured') : d.decision === 'reject' ? chip('rejected', 's-failed') : chip('you asked for more', 's-found');
  const note = h('input', { class: 'inp', type: 'text', placeholder: 'Note: why, or what you want to know (needed to reject or to ask for more)', 'aria-label': `Note for ${c.title}` });
  const act = (decision, label) => h('button', { class: 'btn small' + (decision === 'accept' ? ' primary' : ''), onclick: async () => {
    try { await call('changes.decide', { id: c.id, decision, note: note.value }); toast(`Saved: ${c.title}: ${label.toLowerCase()}`); reload(); } catch (e) { toast(e.message, true); } } }, label);
  return h('article', { class: 'box vocab ag-card', tabindex: '-1', 'aria-label': c.title },
    h('div', { class: 'ag-card-top' }, c.safety ? chip('touches a safety fact', 's-failed') : chip('not a safety fact', ''), h('b', { class: 'ag-card-name' }, c.title), state),
    h('dl', { class: 'kv ag-change' },
      h('dt', {}, 'What you said'), h('dd', {}, c.asked),
      h('dt', {}, 'What a page says'), h('dd', { class: 'disp-pass' }, c.page),
      h('dt', {}, 'The record today'), h('dd', {}, c.today),
      h('dt', {}, 'If you accept'), h('dd', {}, c.then),
      h('dt', {}, 'What is built'), h('dd', {}, h('ul', { class: 'disp-ret' }, c.touches.map(t => h('li', {}, t))))),
    d ? h('p', { class: 'ag-decided' }, `${d.decision === 'accept' ? 'Accepted' : d.decision === 'reject' ? 'Rejected' : 'More asked'} by ${d.actor?.name || '?'} on ${fmtDate(d.at)}${d.note ? ': ' + d.note : ''}. You can still change it.`) : null,
    h('div', { class: 'vocab-act' }, note, act('accept', 'Accept: build it'), act('reject', 'Reject'), act('more_context', 'Ask for more')));
}

// ===================================================================== corrections made on live researches
const showVal = v => v === null || v === undefined ? 'nothing' : typeof v === 'object' ? (v.value !== undefined && v.unit ? `${v.value} ${v.unit}` : v.value !== undefined ? String(v.value) : JSON.stringify(v)) : String(v);
function correctionCard(c, reload) {
  const d = c.decision;
  const note = h('input', { class: 'inp', type: 'text', placeholder: 'Note (optional): what the agent should have seen', 'aria-label': `Note for ${c.route}` });
  const act = (use, label) => h('button', { class: 'btn small' + (d?.use === use ? ' primary' : ''), onclick: async () => {
    try { await call('corrections.decide', { key: c.key, use, note: note.value }); toast(`Saved: ${c.route}, ${c.field}: ${label.toLowerCase()}`); reload(); } catch (e) { toast(e.message, true); } } }, label);
  return h('article', { class: 'box vocab ag-card', tabindex: '-1', 'aria-label': `${c.route}, ${c.field}` },
    h('div', { class: 'ag-card-top' }, chip(c.pitch ? `${c.field}, pitch ${c.pitch}` : c.field, 'lang'), h('b', { class: 'ag-card-name' }, c.route),
      h('span', { class: 'muted mono' }, c.research || ''), !d ? chip('waiting for you', 's-found') : chip(d.use === 'tuning' ? 'a lesson' : 'not a lesson', d.use === 'tuning' ? 's-captured' : '')),
    h('p', {}, 'You typed ', h('b', { class: 'mono' }, c.yours.map(showVal).join(' and ')), c.note ? `, with the note: ${c.note}` : '', '.'),
    c.candidates.length ? h('div', {}, h('p', { class: 'muted', style: { fontSize: '12.5px' } }, 'What the sources gave for this field:'),
      h('ul', { class: 'disp-ret' }, c.candidates.map(x => h('li', {}, h('b', { class: 'mono' }, showVal(x.value)), ` from ${x.source || 'a source'}`, x.quote ? h('span', { class: 'muted' }, ` · “${x.quote}”`) : null))))
      : h('p', { class: 'muted' }, 'No source gave a value for this field.'),
    d ? h('p', { class: 'ag-decided' }, `${d.use === 'tuning' ? 'Marked as a lesson' : 'Marked as particular to this route'} by ${d.by || '?'} on ${fmtDate(d.at)}${d.note ? ': ' + d.note : ''}. You can still change it.`) : null,
    h('div', { class: 'vocab-act' }, note, act('tuning', 'A lesson for the agents'), act('not_a_lesson', 'Particular to this route')));
}

function hiddenCard(c, extra) {
  return h('article', { class: 'box ag-card', tabindex: '-1' }, h('div', { class: 'ag-card-top' }, halfChip(c.half), c.source ? h('span', { class: 'chip' }, c.source) : null, h('span', { class: 'mono muted' }, c.id), extra ? h('span', { class: 'muted' }, extra) : null),
    h('p', { class: 'muted' }, c.hidden));
}

// ===================================================================== loading each queue
async function load(queue, st, o) {
  const p = { state: st.state, offset: st.offset, limit: LIMIT };
  if (queue === 'facts') return call('training.facts_list', { ...p, ...(st.source ? { source: st.source } : {}), ...(st.half ? { half: st.half } : {}) });
  if (queue === 'pages') return call('training.pages_list', p);
  if (queue === 'grades') return call('training.grades_list', p);
  if (queue === 'prose') return call('training.prose_list', p);
  if (queue === 'answers') {
    const v = await call('disputes.list', {});
    const groups = new Map();
    // held-back answers come empty without the human key: they are counted and said, never drawn as cards
    const hidden = v.cases.filter(c => c.hidden && (!st.agent || c.agent === st.agent)).length;
    for (const c of v.cases) { if (c.hidden || (st.agent && c.agent !== st.agent)) continue; const k = `${c.agent}|${c.item}|${c.route}`; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(c); }
    const all = [...groups.values()].map(g => ({ id: g[0].key, group: g, state: g.every(c => c.decision) ? 'done' : 'waiting' }));
    const shownCards = st.state === 'all' ? all : all.filter(c => c.state === st.state);
    const n = v.cases.length;
    return { cards: shownCards.slice(st.offset, st.offset + LIMIT), shown: shownCards.length, counts: { waiting: v.waiting, done: n - v.waiting, all: n }, agents: Object.keys(v.by_agent), where: v.where, error: v.error, hidden };
  }
  if (queue === 'words') {
    const v = await call('vocabulary.list', {});
    const voc = o.agents.find(a => a.agent === 'vocabulary') || {};
    v.gate_open = !!voc.gate_open;
    const all = v.proposals.map(p => ({ id: p.id, p, state: v.waiting.includes(p.id) ? 'waiting' : 'done' }));
    const shownCards = st.state === 'all' ? all : all.filter(c => c.state === st.state);
    return { cards: shownCards.slice(st.offset, st.offset + LIMIT), shown: shownCards.length, counts: { waiting: v.waiting.length, done: all.length - v.waiting.length, all: all.length }, vocab: v };
  }
  if (queue === 'changes') {
    const v = await call('changes.list', {});
    const all = v.changes.map(c => ({ id: c.id, c, state: v.waiting.includes(c.id) ? 'waiting' : 'done' }));
    const shownCards = st.state === 'all' ? all : all.filter(c => c.state === st.state);
    return { cards: shownCards.slice(st.offset, st.offset + LIMIT), shown: shownCards.length, counts: { waiting: v.waiting.length, done: all.length - v.waiting.length, all: all.length } };
  }
  if (queue === 'corrections') {
    const v = await call('corrections.list', {});
    const all = v.corrections.map(c => ({ id: c.key, c, state: v.waiting.includes(c.key) ? 'waiting' : 'done' }));
    const shownCards = st.state === 'all' ? all : all.filter(c => c.state === st.state);
    return { cards: shownCards.slice(st.offset, st.offset + LIMIT), shown: shownCards.length, counts: { waiting: v.waiting.length, done: all.length - v.waiting.length, all: all.length } };
  }
  throw new Error(`no queue called ${queue}`);
}

// Drawn in the shared frame (js/shell.js) with the agents' own navigation on the left and no
// panel beside: the frame gives the title, the count, the Waiting / Done / All tags and the
// previous / next card. Every card keeps its own buttons; nothing here is answered by a key.
export async function renderQueue({ main, left, queue, overview, query, isCurrent }) {
  const f = frame(main, { left, two: true, eyebrow: 'Agents', title: TITLE[queue] });
  // where an answer changes what every agent may write, or a score, that is said before the cards
  f.setAsk(ASK[queue], queue === 'words' ? h('span', { class: 'muted' }, ' ', DOES[queue]) : null);
  const center = f.work;
  const st = { state: STATESET.has(query.state) ? query.state : 'waiting', offset: 0, source: query.source || '', half: query.half || '', agent: query.agent || '' };
  const unit = UNIT[queue];
  // the count comes from what the queue's own list returned: no call of its own
  const setCounts = c => f.setCount(c.all ? { done: c.done, total: c.all } : { text: `${c.waiting} ${c.waiting === 1 ? unit[0] : unit[1]} waiting` });
  const list = h('div', { class: 'ag-list' });
  const more = h('div', {});
  const filters = h('div', { class: 'filters ag-filters', role: 'group', 'aria-label': 'Which cards to show' });
  const body = h('div', { class: 'pane-b' });
  // on a narrow window the left navigation is not drawn: this link is the way back
  center.append(h('a', { class: 'ag-back fr-back', href: '#/agents' }, '← Agents'), filters, body);
  let cards = [], sel = -1, meta = {};
  const ctx = { counts: setCounts };
  const reload = async (keepScroll = true) => {
    const y = center.scrollTop;
    st.offset = 0;
    const r = await load(queue, st, overview);
    if (!isCurrent()) return;
    meta = r; setCounts(r.counts); drawFilters(r);
    clear(list); clear(more); cards = []; sel = -1;
    add(r);
    if (keepScroll) center.scrollTop = y;
    drawNav();
  };
  const card = c => queue === 'facts' ? factsCard(c, ctx) : queue === 'pages' ? pagesCard(c, ctx) : queue === 'grades' ? gradesCard(c, ctx, meta)
    : queue === 'prose' ? proseCard(c, ctx) : queue === 'answers' ? dispute(c.group, () => reload())
    : queue === 'changes' ? changeCard(c.c, () => reload()) : queue === 'corrections' ? correctionCard(c.c, () => reload()) : proposal(c.p, meta.vocab, () => reload());
  function add(r) {
    const nodes = r.cards.map(card);
    cards.push(...nodes);
    list.append(nodes);
    clear(more);
    if (!cards.length) {
      list.append(h('div', { class: 'empty ag-empty' }, h('b', {}, st.state === 'waiting' ? 'Nothing left here.' : 'No cards to show.'),
        st.state === 'waiting' ? (overview.queues.find(q => q.id === queue)?.next || '') : 'Try another filter.'));
    }
    drawNav();
    if (r.shown > cards.length) more.append(h('button', { class: 'btn', onclick: async () => { st.offset = cards.length; const r2 = await load(queue, st, overview); add(r2); } }, `Show ${Math.min(LIMIT, r.shown - cards.length)} more of ${r.shown}`));
  }
  function drawFilters(r) {
    clear(filters);
    f.setTags([['waiting', 'Waiting'], ['done', 'Done'], ['all', 'All']].map(([id, label]) => ({ id, label, n: r.counts[id] })), st.state,
      id => { if (!id || id === st.state) return; st.state = id; reload(false); });
    const sel_ = (label, key, opts) => h('label', { class: 'ag-fsel' }, label, ' ', h('select', { class: 'inp', onchange: e => { st[key] = e.target.value; reload(false); } },
      opts.map(([v, t]) => h('option', { value: v, selected: st[key] === v }, t))));
    if (queue === 'facts') filters.append(sel_('Site', 'source', [['', 'every site'], ...(r.sources || []).map(s => [s, s])]),
      sel_('Half', 'half', [['', 'both halves'], ['tuning', 'tuning half'], ['held back', 'held-back half']]));
    if (queue === 'answers') filters.append(sel_('Agent', 'agent', [['', 'every agent'], ...(r.agents || []).map(a => [a, a])]),
      h('span', { class: 'spacer' }), rescoreBtn());
    if (!(queue === 'answers' && r.hidden)) f.setWarning(); else f.setWarning(h('span', { dataset: { hiddenCases: String(r.hidden) } },
      h('b', {}, `${r.hidden} held-back answers are not shown. `), 
      h('button', { class: 'btn small', type: 'button', onclick: () => { if (askHumanKey()) reload(false); } }, 'Type my key to see them')));
  }
  const rescoreBtn = () => { const b = h('button', { class: 'btn small', title: 'No agent is called: the answers already stored are scored against the gold with your verdicts', onclick: async () => { b.disabled = true; b.textContent = 'Scoring…';
    try { const out = await call('disputes.rescore', {}); toast('Scored again: ' + (Object.entries(out).map(([k, x]) => `${k.replace(' test', ', held-back half').replace(' dev', ', tuning half')}: ${x.status}`).join(' · ') || 'no stored runs')); } catch (err) { toast(err.message, true); }
    b.disabled = false; b.textContent = 'Score the stored runs again'; } }, 'Score the stored runs again'); return b; };
  if (queue === 'grades') body.append(gradesLegend());
  body.append(list, more, h('div', { class: 'fr-list-foot' }, about(`queue-${queue}`, h('dl', { class: 'kv ag-ask' }, h('dt', {}, 'What you are asked'), h('dd', {}, WHY[queue] || ASK[queue]), h('dt', {}, 'What your answer does'), h('dd', {}, DOES[queue])))));
  // previous / next only move the focus to a card: they decide nothing
  const move = d => { if (!cards.length) return; sel = Math.max(0, Math.min(cards.length - 1, sel + d)); const n = list.querySelectorAll('article.ag-card')[sel]; if (n) { n.focus(); n.scrollIntoView({ block: 'start' }); } drawNav(); };
  function drawNav() {
    f.setNav({ pos: cards.length && sel >= 0 ? `${sel + 1} / ${cards.length}` : '', prev: sel > 0 ? () => move(-1) : null, next: sel < cards.length - 1 ? () => move(1) : null });
  }
  await reload(false);
}
const STATESET = new Set(['waiting', 'done', 'all']);

// Shell: router, top bar (research + nine-stage strip + theme), the needs-a-human rail,
// keyboard shortcuts shown in the footer. Each screen lives in views/<name>.js.
import { call, actor, userName, setUserName, NAME_RE, onWrite } from './api.js';
import { cloud, signOut } from './cloud.js';
import { resumeRuns } from './runs.js';
import { toggleBar, screenChanged } from './bar.js';
import { h, $, clear, append, kbd, toast, ago, confirmDlg, disclosure } from './dom.js';
import { shortTitle } from './inbox.js';
import { openHelp } from './help.js';
import { startDock } from './dock.js';
import { STAGES, STEPS, INBOX_LINK } from './steps.js';

const VIEWS = {
  home: () => import('./views/home.js'),
  new: () => import('./views/newresearch.js'),
  leads: () => import('./views/leads.js'),
  roster: () => import('./views/roster.js'),
  names: () => import('./views/names.js'),
  sources: () => import('./views/sources.js'),
  sitelabels: () => import('./views/sitelabels.js'),
  match: () => import('./views/match.js'),
  review: () => import('./views/review.js'),
  publish: () => import('./views/publish.js'),
  crags: () => import('./views/crags.js'),
  pictures: () => import('./views/pictures.js'),
  published: () => import('./views/published.js'),
  audit: () => import('./views/audit.js'),
  verify: () => import('./views/verify.js'),
  rules: () => import('./views/rules.js'),
  agents: () => import('./views/agents.js'),
  system: () => import('./views/system.js'),
};

export { STAGES, STEPS, INBOX_LINK };

export const state = { me: null, rid: null, status: null, inbox: null, brief: null, cache: {} };

// A research's address reads like its id: #/r/italy/veneto/tre-cime-di-lavaredo-2e80/leads?state=found
// (an id is always country/region/place: three parts). Older links wrote the id as one
// encoded part (italy%2Fveneto%2F...): parse() still reads them and rewrites the address.
export const href = (rid, screen = '') => `#/r/${rid.split('/').map(encodeURIComponent).join('/')}${screen ? '/' + screen : ''}`;
// Keep the address in step with what the screen shows, without loading the screen again.
// A filter or a tab is a step the Back button returns to (push); the selected row is not
// (replace). A value of null removes the key.
export function setQuery(patch, { push = true } = {}) {
  const [path, qs] = (location.hash || '#/').split('?');
  const q = new URLSearchParams(qs || '');
  for (const [k, v] of Object.entries(patch)) { if (v === null || v === undefined || v === '') q.delete(k); else q.set(k, v); }
  const next = path + (q.toString() ? '?' + q.toString() : '');
  if (next !== location.hash) history[push ? 'pushState' : 'replaceState'](null, '', next);
}
// The same for the part of the address after the screen's name (a selected group, a route).
export function setRest(rid, screen, rest, { push = false } = {}) {
  const qs = (location.hash.split('?')[1] || '');
  const next = href(rid, [screen, ...rest.filter(Boolean).map(encodeURIComponent)].join('/')) + (qs ? '?' + qs : '');
  if (next !== location.hash) history[push ? 'pushState' : 'replaceState'](null, '', next);
}
// where an inbox item leads: a screen of the research, or (starting with #) a screen of its own
export const inboxHref = (rid, kind) => { const l = INBOX_LINK[kind] || ''; return l.startsWith('#') ? l : href(rid, l); };
export const go = (hash) => { if (location.hash === hash) route(); else location.hash = hash; };

function parse() {
  const raw = location.hash.replace(/^#/, '') || '/';
  const [path, qs] = raw.split('?');
  const parts = path.split('/').filter(Boolean);
  const query = Object.fromEntries(new URLSearchParams(qs || ''));
  if (parts[0] === 'new') return { view: 'new', query };
  // the two queues that lived on the Rules screen moved to the Agents screen: old links still work
  const MOVED = { vocabulary: 'words', disputes: 'answers' };
  if (parts[0] === 'rules' && MOVED[query.at]) {
    history.replaceState(null, '', `#/agents/${MOVED[query.at]}`);
    return { view: 'agents', rest: [MOVED[query.at]], query: {} };
  }
  if (parts[0] === 'rules') return { view: 'rules', query };
  if (parts[0] === 'system') return { view: 'system', query };
  if (parts[0] === 'agents') return { view: 'agents', rest: parts.slice(1).map(decodeURIComponent), query };
  if (parts[0] === 'r' && parts[1]) {
    const first = decodeURIComponent(parts[1]);
    const old = first.includes('/');                       // the id written as one encoded part
    const rid = old ? first : parts.slice(1, 4).map(decodeURIComponent).join('/');
    const at = old ? 2 : 4;
    const view = parts[at] || 'home';
    if (old) history.replaceState(null, '', href(rid, parts.slice(2).join('/')) + (qs ? '?' + qs : ''));
    return { view: VIEWS[view] ? view : 'home', rid, rest: parts.slice(at + 1).map(decodeURIComponent), query };
  }
  return { view: 'home', query };
}

// -- research context (status + inbox) ------------------------------------------------
// Read when a research is opened and after every call that may write; a plain change of
// screen draws from what is held. The held values are fresh only when no write started
// or ended since they were read (writeGen) and none is going on (writesOpen).
let writeGen = 0, writesOpen = 0, loadSeq = 0, appliedSeq = 0, inflight = null;
onWrite(ev => {
  writeGen++;
  if (ev === 'start') writesOpen++;
  if (ev === 'end') writesOpen = Math.max(0, writesOpen - 1);
  markUpdating(true);     // counts on screen may be old from now until they are read again
});
export const fresh = () => !!state.status && state.loadedGen === writeGen && writesOpen === 0;

function startLoad(rid) {
  const my = ++loadSeq, g = writeGen, clean = writesOpen === 0;
  const p = (async () => {
    // the stamp first: a change made while the rest is read shows at the next check
    const st = await call('inbox.stamp', { research_id: rid }).catch(() => null);
    const [status, inbox, brief, overview] = await Promise.all([
      call('research.status', { research_id: rid }),
      call('inbox.list', { research_id: rid }),
      call('brief.get', { research_id: rid }),
      call('web.overview', { research_id: rid }).catch(() => null),
    ]);
    if (state.rid !== rid || my < appliedSeq) return;   // another research, or a newer read landed first
    appliedSeq = my;
    Object.assign(state, { status, inbox, brief: brief.brief, overview, stamp: st?.stamp ?? null, loadedAt: Date.now() });
    state.loadedGen = clean && g === writeGen ? g : -1;
  })();
  inflight = { p, g, rid, clean };
  p.finally(() => { if (inflight?.p === p) inflight = null; }).catch(() => {});
  return p;
}

export async function loadResearch(rid, force = false) {
  if (!rid) { state.rid = null; state.status = state.inbox = state.brief = state.overview = null; return; }
  if (state.rid !== rid) { state.rid = rid; state.status = state.inbox = state.brief = state.overview = null; state.loadedGen = -1; }
  if (!force && fresh()) return;
  // a read already going that started after the last write gives the same answer
  if (inflight && inflight.rid === rid && inflight.g === writeGen && inflight.clean) return inflight.p;
  return startLoad(rid);
}

// read again now; the strip and the rail are drawn again when it lands
export async function refresh() {
  try { await loadResearch(state.rid, true); } finally { markUpdating(!fresh()); }
  redrawShell();
}

// After a screen drew from held values: read again in the background when a write is going
// on (a run), when the research's files changed (inbox.stamp, cheap), or after a minute.
async function checkInBackground(rid) {
  let changed = writesOpen > 0 || !fresh() || Date.now() - (state.loadedAt || 0) > 60e3;
  if (!changed) {
    const s = await call('inbox.stamp', { research_id: rid }).catch(() => null);
    changed = !s || s.stamp == null || s.stamp !== state.stamp;
  }
  if (!changed || state.rid !== rid) return;
  const before = JSON.stringify(state.inbox);
  markUpdating(true);
  try { await loadResearch(rid, true); } catch { /* the next screen change tries again */ }
  markUpdating(!fresh());
  if (state.rid !== rid) return;
  if (current.view === 'home' && JSON.stringify(state.inbox) !== before) route();   // home lists the inbox itself
  else redrawShell();
}

function markUpdating(on) {
  document.body.classList.toggle('shell-updating', on);
  const nav = document.getElementById('stages');
  if (nav) nav.title = on ? 'Updating the counts…' : '';
}

function redrawShell() {
  if (!current.view) return;
  renderTop(current.view);
  const old = document.querySelector('aside.rail[data-shell-rail]');
  if (old) old.replaceWith(rail(old.dataset.active || null));
}

// -- top bar ---------------------------------------------------------------------------
function stageStates() {
  const s = state.status?.stages || {}, ib = state.inbox;
  const items = ib?.waiting_for_human || [];
  const needs = id => items.filter(i => i.stage === id && i.who !== 'agent');
  const has = id => ['done', 'has output'].includes(s[id]?.state);
  const act = ib?.activity || {};
  const out = {};
  for (const st of STAGES) {
    let cls = 'waiting', txt = 'waiting', n = needs(st.id);
    const k = st.id === 'normalise' ? 'draft' : st.id;
    if (has(k) || (st.id === 'review' && has('draft'))) { cls = 'done'; txt = 'done'; }
    if (st.id === 'brief') txt = s.brief ? `${state.brief?.radius_km ?? ''} km` : 'waiting';
    if (st.id === 'survey' && s.survey) txt = `${s.survey.leads} leads`;
    if (st.id === 'roster' && s.roster?.routes != null) txt = `${s.roster.routes} routes`;
    if (st.id === 'capture' && s.capture?.files) txt = `${Object.keys(s.capture.by_folder || {}).length} sources`;
    if (st.id === 'extract' && s.extract?.files) txt = `${s.extract.files} files`;
    if (st.id === 'match' && s.match?.files) txt = `${s.match.by_folder?.groups ?? s.match.files} groups`;
    if (st.id === 'normalise' && s.draft) txt = (s.draft.drafts ?? s.draft.files) != null ? `${s.draft.drafts ?? s.draft.files} drafts` : 'waiting';
    if (st.id === 'publish') {
      const pub = state.overview?.published || 0;
      cls = pub ? 'done' : 'waiting';
      txt = `${pub} published`;
    }
    if (st.id === 'capture' && act.capture_queue?.paused) { cls = 'running'; txt = 'queue paused'; }
    if (st.id === 'extract' && act.pages_waiting_for_extraction?.count) { cls = 'running'; txt = `${act.pages_waiting_for_extraction.count} pages queued`; }
    if (n.length) {
      cls = 'needs';
      const c = n.reduce((a, i) => a + i.count, 0);
      const pub = state.overview?.published || 0;
      txt = st.id === 'review' ? `${c} open` : st.id === 'publish' ? `${c} ready${pub ? ` · ${pub} published` : ''}` : `${c} need you`;
    }
    out[st.id] = { cls, txt };
  }
  return out;
}

// Stages that share a screen (Roster, Capture and Extract; Normalise and Review) carry the
// stage in the address (?stage=capture), so the strip marks the one that was clicked.
const SHARED = id => { const st = STAGES.find(x => x.id === id); return !!st && STAGES.filter(x => x.screen === st.screen).length > 1; };
export const stageHref = (rid, st) => href(rid, st.screen) + (SHARED(st.id) ? `?stage=${st.id}` : '');
export function stageOf(view, query) {
  const st = STAGES.find(x => x.id === query?.stage);
  return st && st.screen === view ? st.id : SCREEN_STAGE[view];
}
const SCREEN_STAGE = { home: 'brief', leads: 'survey', roster: 'roster', names: 'roster', sources: 'capture', sitelabels: 'survey', audit: 'review', match: 'match', review: 'review', publish: 'publish', published: 'publish', pictures: 'review', crags: 'review', new: 'brief' };

export function renderTop(view) {
  const box = $('#rid-box');
  clear(box);
  if (state.rid && state.brief) {
    append(box, [h('span', { class: 'name', title: state.brief.place.display_name }, state.brief.place.name),
      h('span', { class: 'id mono', title: state.rid }, state.rid)]);
  } else {
    append(box, [h('span', { class: 'name' }, { new: 'New research', agents: 'Agents', rules: 'Rules', system: 'System' }[view] || 'No research open'),
      h('span', { class: 'id mono' }, 'pick one or start a new one')]);
  }
  const nav = clear($('#stages'));
  if (!state.rid) return;
  const ss = stageStates();
  const cur = stageOf(view, current.view === view ? current.query : null);
  for (const st of STAGES) {
    const s = ss[st.id];
    const label = { waiting: 'waiting', running: 'running', needs: 'needs you', done: 'done' }[s.cls];
    nav.append(h('a', {
      class: `stg ${s.cls}${cur === st.id ? ' cur' : ''}`, href: stageHref(state.rid, st),
      'aria-current': cur === st.id ? 'step' : null,
      title: `${st.label}: ${label} · ${s.txt}`, style: { textDecoration: 'none' },
    }, h('div', { class: 'bar' }, h('i')), h('span', { class: 'lbl' }, st.label), h('span', { class: 'st' }, s.txt)));
  }
}

// -- rail: what needs a human in this research -------------------------------------
// The inbox's stages in pipeline order (audit findings are settled at Review). Work shared by
// every research (the agents' words, answers and test sets) comes last.
export const STAGE_ORDER = ['brief', 'survey', 'roster', 'capture', 'extract', 'match', 'normalise', 'review', 'audit', 'publish', 'rules', 'agents'];
export const stageRank = s => { const n = STAGE_ORDER.indexOf(s); return n < 0 ? STAGE_ORDER.length : n; };
// the stages whose decisions a screen's rail shows; a screen not listed shows them all
const RAIL_STAGES = {
  leads: ['survey'], sitelabels: ['survey'], names: ['roster'], roster: ['roster', 'capture', 'extract'], sources: ['capture'],
  match: ['match'], review: ['normalise', 'review', 'audit'], audit: ['audit', 'review'], verify: ['publish'], publish: ['publish'],
  published: ['publish'], crags: ['review', 'publish'], pictures: ['review'],
};
let railAll = false;   // the other stages' decisions opened under this screen's own

export function rail(activeKind) {
  // work on this place first; work shared by every research (the agents' test sets) last and marked
  const here = i => i.scope !== 'all researches';
  const items = [...(state.inbox?.waiting_for_human || [])].sort((a, b) => here(b) - here(a) || b.count - a.count);
  const total = items.reduce((a, i) => a + i.count, 0);
  let stages = RAIL_STAGES[current.view];
  // on the screen Roster, Capture and Extract share, the rail follows the stage that was clicked
  if (current.view === 'roster') stages = [stages.includes(current.query?.stage) ? current.query.stage : 'roster'];
  const mine = i => !stages || stages.includes(i.stage) || i.kind === activeKind;
  const shown = items.filter(mine);
  const others = items.filter(i => !mine(i)).sort((a, b) => here(b) - here(a) || stageRank(a.stage) - stageRank(b.stage) || b.count - a.count);
  // one line per item: a short name and its count; the full title, stage and who may do it on hover
  const line = i => h('li', {}, h('a', {
    class: 'qi one' + (i.kind === activeKind ? ' on' : ''), href: inboxHref(state.rid, i.kind),
    title: `${i.stage}: ${i.title}${here(i) ? (i.who === 'human' ? ' (human only)' : '') : ' (every research)'}`,
  }, h('span', { class: 't' }, shortTitle(i)), h('span', { class: 'n' }, String(i.count))));
  // the rest, grouped by stage in pipeline order, one click away
  const rest = h('div', { class: 'rail-rest', hidden: !railAll },
    others.map((i, n) => [n === 0 || others[n - 1].stage !== i.stage ? h('div', { class: 'rail-stage eyebrow' }, i.stage) : null,
      h('ul', { class: 'q' }, line(i))]));
  const moreN = others.reduce((a, i) => a + i.count, 0);
  const more = others.length ? h('button', {
    class: 'linklike rail-more', type: 'button', 'aria-expanded': String(railAll),
    title: `${others.length} kinds of decision in other stages, ${moreN} items in all`,
    onclick: e => { railAll = !railAll; rest.hidden = !railAll; e.currentTarget.setAttribute('aria-expanded', String(railAll)); e.currentTarget.textContent = moreText(); },
  }) : null;
  const moreText = () => railAll ? 'Hide the other stages' : `${moreN} more in other stages`;
  if (more) more.textContent = moreText();
  const el = h('aside', { class: 'pane rail', dataset: { shellRail: '1', active: activeKind || '' } },
    h('a', { class: 'btn-s rail-act', href: state.rid ? href(state.rid) : '#/', style: { textDecoration: 'none' } }, 'Inbox'),
    disclosure('rail-inbox', h('span', { class: 'eyebrow' }, `${stages ? 'Needs a human here' : 'Needs a human'} · ${shown.filter(here).length}`),
      [h('ul', { class: 'q' }, shown.map(line)),
        // the steps of this stage no inbox item stands for: listed with no number, one click away
        stages ? h('ul', { class: 'q q-steps' }, STEPS.filter(s => !s.kind && s.id && stages.includes(s.stage)).map(s => h('li', {}, h('a', {
          class: 'qi one' + (s.id === activeKind ? ' on' : ''), href: href(state.rid, s.link), title: `${s.stage}: ${s.label}` }, h('span', { class: 't' }, s.label))))) : null,
        stages && !shown.length ? h('p', { class: 'muted rail-none' }, 'Nothing waiting in this stage.') : null,
        more, rest],
      { open: true, cls: 'rail-d' }),
    h('div', { class: 'rail-foot' }, runsLine(), total ? '' : 'Nothing waiting for a human.'),
  );
  return el;
}

// the latest run of each stage: closed until asked for
export function runsLine() {
  const runs = state.status?.runs || {};
  const last = Object.values(runs).map(r => r[r.length - 1]).filter(Boolean);
  return last.length ? disclosure('rail-runs', `Latest runs · ${last.length}`, h('div', { class: 'mono rail-runs' }, last.join(', ')), { cls: 'rail-runs-d' }) : null;
}

// -- keys --------------------------------------------------------------------------
let keymap = {};
const KEY_SIGN = { Enter: '↵', ArrowLeft: '←', ArrowRight: '→' };
export function setKeys(list) {
  // list: [[key(s), label, fn]]; fn may be null for display only
  keymap = {};
  const box = clear($('#keys'));
  for (const [keys, label, fn] of list) {
    const ks = Array.isArray(keys) ? keys : [keys];
    if (fn) ks.forEach(k => { keymap[k] = fn; });
    box.append(h('span', {}, ks.map(k => kbd(KEY_SIGN[k] || k)), label));
  }
  for (const [k, l] of [['[', 'side bar'], ['t', 'theme'], ['?', 'help']]) box.append(h('span', {}, kbd(k), l));
}

const MOVE_KEYS = new Set(['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'j', 'k']);
document.addEventListener('keydown', e => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const t = e.target;
  if (t.closest && t.closest('input,textarea,select,[contenteditable],dialog[open]')) {
    if (e.key === 'Escape' && t.blur) t.blur();
    return;
  }
  // Enter or Space on a focused link, button or disclosure header does what that element does
  if ((e.key === 'Enter' || e.key === ' ') && t.closest && t.closest('a,button,summary')) return;
  // the arrows belong to a map that has the focus (it pans) and to an open or closed disclosure header
  if (e.key.startsWith('Arrow') && t.closest && t.closest('.leaflet-container,summary')) return;
  // A key held down repeats. Only the keys that move (the arrows, j and k) may repeat: no held
  // key acts twice on any screen, so only a person decides, one decision at a time.
  if (e.repeat && !MOVE_KEYS.has(e.key)) { if (keymap[e.key]) e.preventDefault(); return; }
  if (keymap[e.key]) { e.preventDefault(); keymap[e.key](e); return; }
  if (e.key === 't') cycleTheme();
  else if (e.key === '[') toggleBar();
  else if (e.key === 'n') go('#/new');
  else if (e.key === '?') openHelp();
  else if (e.key === 'i' && state.rid) go(href(state.rid));
});

// -- theme ---------------------------------------------------------------------------
function applyTheme(t) {
  if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t;
  else delete document.documentElement.dataset.theme;
  try { localStorage.setItem('rd-theme', t); } catch { /* private mode */ }
  document.querySelectorAll('#theme button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.t === t)));
  window.dispatchEvent(new Event('themechange'));
}
function currentTheme() { return document.documentElement.dataset.theme || 'auto'; }
function cycleTheme() { const o = ['auto', 'light', 'dark']; applyTheme(o[(o.indexOf(currentTheme()) + 1) % 3]); }
document.querySelectorAll('#theme button').forEach(b => b.addEventListener('click', () => applyTheme(b.dataset.t)));
$('#help').addEventListener('click', openHelp);
applyTheme(currentTheme());

// -- router ----------------------------------------------------------------------------
// for the speed tests (research/perf.py, test_ui_speed.py): when the last screen finished drawing
let drawnN = 0;
function markDrawn(view, error = null) { window.__drawn = { n: ++drawnN, view, hash: location.hash, at: performance.now(), error }; }
let current = { view: null };
let seq = 0;
export async function route() {
  const r = parse();
  const my = ++seq;
  const main = $('#main');
  main.className = '';
  main.removeAttribute('style');
  screenChanged(r.view, r.rest);
  // a screen that reads a lot first shows nothing for seconds: say so until it draws
  const loading = () => {
    const box = main.querySelector('.pane.center') || main;
    if (my === seq && !box.childElementCount) box.append(h('div', { class: 'empty', id: 'loading-line' }, 'Loading…'));
  };
  const early = setInterval(loading, 400);
  let held = false;
  try {
    if (r.rid) {
      // opening a research, or the first screen after a write: read before drawing.
      // Otherwise draw from what is held (a run going on is read again in the background).
      held = state.rid === r.rid && !!state.status && (fresh() || writesOpen > 0);
      if (!held) { await loadResearch(r.rid, true); markUpdating(!fresh()); }
    } else if (r.view !== 'home') await loadResearch(null);
    if (my !== seq) return;
    if (current.view !== r.view) railAll = false;   // a new screen starts with its own stage's decisions
    current = r;
    renderTop(r.view);
    const mod = await VIEWS[r.view]();
    if (my !== seq) return;
    clear(main);
    setKeys([]);
    await mod.render({ ...r, main, isCurrent: () => my === seq });
    if (my === seq) markDrawn(r.view);
    if (held && my === seq) checkInBackground(r.rid);
  } catch (err) {
    if (my === seq) markDrawn(r.view, err.message);
    console.error(err);
    clear(main);
    main.append(h('div', { class: 'pane', style: { gridColumn: '1 / -1' } }, h('div', { class: 'empty' },
      h('b', {}, 'This screen could not load.'), err.message, h('p', {}, h('a', { href: '#/' }, 'Back to the researches')))));
  } finally {
    clearInterval(early);
    document.getElementById('loading-line')?.remove();
  }
}

function tickLive() {
  const el = $('#live');
  clear(el);
  append(el, [state.me ? h('span', {}, 'signing as ', h('button', { class: 'linklike', title: cloud ? 'Your login' : 'Change your name', onclick: () => askName() }, h('b', {}, `${state.me.kind}:${state.me.name}`)), cloud ? ' · online' : ' · local API',
    state.me.human_key ? h('span', { title: 'A human key is set: person-only actions ask for your passphrase once per tab.' }, ' · human key on')
      : cloud ? h('span', { title: 'Everyone who signs in counts as a person: they can decide and publish.' }, ' · signed-in people decide') : h('span', { title: 'No human key is set, so anything on this computer that calls the app counts as a person. Set one in your own terminal: agent/.venv/bin/python -m research.humankey set' }, ' · person-only not enforced')) : 'API not reached']);
}

// the reviewer's name: asked once, kept in this browser, sent with every call
export async function askName(first = false) {
  if (cloud) {      // the login gives the name; this is where it ends
    if (!first && await confirmDlg('Your login', h('p', { style: { margin: 0 } }, `You are signed in as ${state.me?.name || userName()}. This browser remembers you for 90 days.`), 'Sign out')) await signOut();
    return;
  }
  const inp = h('input', { class: 'inp', style: { width: '100%' }, value: userName(), maxlength: '40', placeholder: 'e.g. Michel Uncini', autocomplete: 'name' });
  const ok = await confirmDlg(first ? 'Who is reviewing?' : 'Change your name', h('div', { class: 'form' },
    h('p', { style: { margin: 0 } }, 'Every decision, entry and drawing you save is signed with this name. It is kept in this browser only.'),
    inp, h('p', { class: 'muted', style: { margin: 0, fontSize: '12px' } }, 'Letters, digits, spaces and . _ \' - only, at most 40 characters.')),
    'Use this name', { ready: () => NAME_RE.test(inp.value.trim()) });
  if (ok) { setUserName(inp.value.trim()); await loadMe(); }
}
async function loadMe() {
  try {
    state.me = await actor();
    $('#me').textContent = (state.me.name || '?').split(/\s+/).map(x => x[0]).join('').slice(0, 2).toUpperCase();
    $('#me').title = `You sign as ${state.me.kind} "${state.me.name}". ${cloud ? 'Click to sign out.' : 'Click to change.'}`;
  } catch (e) { toast(e.message, true); }
  tickLive();
}

(async () => {
  $('#me').addEventListener('click', () => askName());
  await loadMe();
  if (cloud) setUserName(state.me?.name || '');   // the login gives the name
  window.addEventListener('hashchange', route);
  route();
  if (!userName()) askName(true);
  resumeRuns();
  startDock();
})();

export { ago };

// The frame every stage screen shares: the steps of the stage on the left (the rail), the work
// in the middle with one action bar pinned under it, and what you look at beside it on the right.
// A view calls frame() once and changes parts through the handles it returns; the work panel
// stays mounted, so picking another item does not rebuild the list or move the scroll.
// frame() makes no calls and writes nothing: previous, next and the tag filters only call the
// functions the view gave.
// (plan: knowledge/roadmap/research-app-ui-frame-plan.md)
import { h, clear, kbd } from './dom.js';
import { rail, setKeys, href, state } from './app.js';
import { STEPS } from './steps.js';

const set = (el, ...kids) => { clear(el); el.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== false)); return el; };

// the menu of other actions closes on a click anywhere else and on Escape
document.addEventListener('click', e => { document.querySelectorAll('details.fr-menu[open]').forEach(d => { if (!d.contains(e.target)) d.open = false; }); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') document.querySelectorAll('details.fr-menu[open]').forEach(d => { d.open = false; }); });

// The tags of the items, drawn as the filter row. tags: [{ id, label, n }]; active: an id or null.
export function tagRow(tags, active, onPick) {
  if (!tags || tags.length < 2) return null;
  return h('div', { class: 'fr-tags', role: 'group', 'aria-label': 'Show only' }, tags.map(t => h('button', {
    type: 'button', class: 'fr-tag', 'aria-pressed': String((active || null) === (t.id || null)),
    onclick: () => onPick(t.id || null),
  }, t.label, t.n === undefined || t.n === null ? null : h('small', {}, String(t.n)))));
}

// The step before (d = -1) or after (d = 1) this one in the research: { name, hash }, or null at
// either end. Steps that are done on this same screen are passed over (several still share a
// screen). Going forward it lands on the next step where something waits for him; when nothing
// waits further on, on the plain next step, so the research can still be walked to its end.
// Going there only changes the address.
export function stepLink(rid, kind, d) {
  const steps = STEPS.filter(x => x.stage !== 'agents');
  // the route list, capture and extract are three steps at one address, told apart by ?stage=
  const screen = x => (x.link.startsWith('roster?stage=') ? x.link : x.link.split('?')[0]);
  const i = steps.findIndex(x => x.kind === kind || x.id === kind);
  if (i < 0) return null;
  const waiting = new Set((state.inbox?.waiting_for_human || []).filter(x => x.count > 0).map(x => x.kind));
  const out = n => ({ name: steps[n].label, hash: href(rid, steps[n].link) });
  let plain = null;
  for (let n = i + d; n >= 0 && n < steps.length; n += d) {
    if (screen(steps[n]) === screen(steps[i])) continue;
    if (d < 0 || waiting.has(steps[n].kind)) return out(n);
    if (plain === null) plain = n;
  }
  return plain === null ? null : out(plain);
}

// left: an element to stand in the left panel in place of the research rail (the agents' own
// navigation); two: no panel beside the work. Neither makes a call.
export function frame(main, { kind = null, eyebrow = '', title = '', ask = null, wide = false, left = null, two = false } = {}) {
  main.className = 'l-frame' + (wide ? ' l-frame-wide' : '') + (two ? ' l-frame-two' : '');
  const eb = h('div', { class: 'eyebrow fr-eyebrow' }, eyebrow);
  const ttl = h('h1', { class: 'fr-title' }, title);
  const cnt = h('span', { class: 'fr-count mono' });
  const nav = h('span', { class: 'fr-nav' });
  const menu = h('span', { class: 'fr-menu-box' });
  const prog = h('div', { class: 'fr-prog', hidden: true }, h('i'));
  const warn = h('div', { class: 'fr-warn', hidden: true, role: 'status' });
  const askEl = h('p', { class: 'fr-ask' }, ask);
  const tags = h('div', { class: 'fr-tags-box' });
  const work = h('div', { class: 'fr-body' });
  const act = h('div', { class: 'fr-act', hidden: true });
  const center = h('section', { class: 'pane center fr-work' },
    h('header', { class: 'fr-head' }, h('div', { class: 'fr-top' }, eb, h('span', { class: 'fr-right' }, cnt, nav, menu)), ttl, prog, warn, askEl, tags),
    work, act);
  const side = h('aside', { class: 'pane side fr-beside' });
  main.append(...[left || rail(kind), center, two ? null : side].filter(Boolean));

  let actions = [], moves = null, extra = [], besideKey;
  // A key moves to the next item; at the end of the list one press crosses to the next step,
  // a key held down stops there.
  const step = (item, to) => (item || to ? e => { if (item) item(); else if (!(e && e.repeat)) to.go(); } : null);
  // only while this frame is on screen: a screen that was left may still finish a read and
  // set its actions, and its keys must not land on the screen that replaced it
  const keys = () => center.isConnected && setKeys([
    // one press, one action: a key held down repeats, and a repeat never acts, however often the
    // screen is drawn again under it. Only a person decides, one decision at a time.
    ...actions.filter(a => a.key).map(a => [a.key, a.hint || a.label.toLowerCase(), a.disabled ? null : e => { if (!(e && e.repeat)) a.fn(); }]),
    ...(moves ? [[['ArrowLeft', 'k'], 'previous', step(moves.prev, moves.prevStep)], [['ArrowRight', 'j'], 'next', step(moves.next, moves.nextStep)]] : []),
    ...extra,
  ]);

  return {
    work, side, center,
    setTitle(t) { ttl.textContent = t; },
    setEyebrow(t) { eb.textContent = t; },
    setAsk(...a) { set(askEl, a); askEl.hidden = !a.length; },
    // count: null, { done, total, unit, word }: "12 of 55 done", or { text }
    setCount(c) {
      cnt.textContent = c && c.total ? `${c.done} of ${c.total}${c.unit ? ' ' + c.unit : ''} ${c.word || 'done'}` : (c && c.text) || '';
      prog.hidden = !(c && c.total);
      if (c && c.total) prog.firstChild.style.width = `${Math.round(100 * c.done / c.total)}%`;
    },
    setTags(list, active, onPick) { set(tags, tagRow(list, active, onPick)); },
    // one warning per screen, never behind a disclosure
    setWarning(...w) { set(warn, w); warn.hidden = !w.length; },
    // key: what the panel is about (the picked item's id). The scroll goes back to the top only
    // when that changes.
    setBeside(el, key = null) { set(side, [el]); if (key === null || key !== besideKey) side.scrollTop = 0; besideKey = key; },
    // actions: [{ label, key, fn, tone: 'primary' | 'danger', disabled: reason, hint }], the main one first.
    // Each button is one explicit action: nothing here calls fn in a loop.
    setActions(list, note = null) {
      actions = (list || []).filter(Boolean);
      set(act, actions.map(a => h('button', {
        type: 'button', class: 'btn' + (a.tone ? ' ' + a.tone : ''), disabled: !!a.disabled, dataset: { off: a.disabled ? '1' : '' },
        title: a.disabled || a.title || null, onclick: () => { if (!a.disabled) a.fn(); },
      }, a.label, a.key ? kbd(a.key) : null)), typeof note === 'string' ? h('span', { class: 'fr-act-note muted' }, note) : note);
      act.hidden = !actions.length && !note;
      keys();
    },
    // while a call is going: the action buttons are off, nothing else is drawn again
    setBusy(on) { act.querySelectorAll('button').forEach(b => { b.disabled = on || b.dataset.off === '1'; }); },
    // moves: { prev, next, pos: '3 / 107', prevStep, nextStep }. prev and next move within the
    // list. At an end, prevStep / nextStep ({ name, go }) lead to the neighbouring step, and the
    // button says so; with neither, the button is off.
    setNav(m) {
      moves = m || null;
      const unit = (m && m.unit) || 'step';   // what lies past the end of the list: the next step, or the next draft
      const btn = (item, to, back) => item || !to
        ? h('button', { type: 'button', class: 'fr-mv', title: back ? 'Previous (left arrow)' : 'Next (right arrow)', 'aria-label': back ? 'Previous' : 'Next', disabled: !item, onclick: () => item && item() }, back ? '‹' : '›')
        : h('button', { type: 'button', class: 'fr-mv fr-mv-step', title: `${back ? 'Previous' : 'Next'} ${unit}: ${to.name}`, 'aria-label': `${back ? 'Previous' : 'Next'} ${unit}: ${to.name}`, onclick: () => to.go() }, back ? ['‹', h('span', { class: 'w' }, ` Previous ${unit}`)] : [h('span', { class: 'w' }, `Next ${unit} `), '›']);
      set(nav, moves ? [btn(moves.prev, moves.prevStep, true), moves.pos ? h('span', { class: 'fr-pos mono' }, moves.pos) : null, btn(moves.next, moves.nextStep, false)] : []);
      keys();
    },
    // the other things this screen can do (run again, rebuild): one menu, closed until asked for
    setMenu(list) {
      const items = (list || []).filter(Boolean);
      set(menu, items.length ? h('details', { class: 'fr-menu' }, h('summary', { title: 'More actions', 'aria-label': 'More actions' }, '⋯'),
        h('div', { class: 'fr-menu-list' }, items.map(a => h('button', { type: 'button', disabled: !!a.disabled, title: a.title || null,
          onclick: e => { e.currentTarget.closest('details').open = false; a.fn(); } }, a.label)))) : null);
    },
    // keys of this screen beyond the common ones: [[key(s), label, fn]]
    setExtraKeys(list) { extra = list || []; keys(); },
  };
}

// The frame every stage screen shares: the steps of the stage on the left (the rail), the work
// in the middle with one action bar pinned under it, and what you look at beside it on the right.
// A view calls frame() once and changes parts through the handles it returns; the work panel
// stays mounted, so picking another item does not rebuild the list or move the scroll.
// frame() makes no calls and writes nothing: previous, next and the tag filters only call the
// functions the view gave.
// (plan: knowledge/roadmap/research-app-ui-frame-plan.md)
import { h, clear, kbd } from './dom.js';
import { rail, setKeys, href } from './app.js';
import { STEPS } from './steps.js';

const set = (el, ...kids) => { clear(el); el.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== false)); return el; };

// The tags of the items, drawn as the filter row. tags: [{ id, label, n }]; active: an id or null.
export function tagRow(tags, active, onPick) {
  if (!tags || tags.length < 2) return null;
  return h('div', { class: 'fr-tags', role: 'group', 'aria-label': 'Show only' }, tags.map(t => h('button', {
    type: 'button', class: 'fr-tag', 'aria-pressed': String((active || null) === (t.id || null)),
    onclick: () => onPick(t.id || null),
  }, t.label, t.n === undefined || t.n === null ? null : h('small', {}, String(t.n)))));
}

// The address of the step before (d = -1) or after (d = 1) this one in the research, or null at
// either end. Going there only changes the address.
export function stepLink(rid, kind, d) {
  const steps = STEPS.filter(x => x.stage !== 'agents');
  const i = steps.findIndex(x => x.kind === kind), n = i < 0 ? null : steps[i + d];
  return n ? href(rid, n.link) : null;
}

export function frame(main, { kind = null, eyebrow = '', title = '', ask = null, wide = false } = {}) {
  main.className = 'l-frame' + (wide ? ' l-frame-wide' : '');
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
  main.append(rail(kind), center, side);

  let actions = [], moves = null, extra = [];
  const keys = () => setKeys([
    ...actions.filter(a => a.key).map(a => [a.key, a.hint || a.label.toLowerCase(), a.disabled ? null : a.fn]),
    ...(moves ? [[['ArrowLeft', 'k'], 'previous', moves.prev || null], [['ArrowRight', 'j'], 'next', moves.next || null]] : []),
    ...extra,
  ]);

  return {
    work, side, center,
    setTitle(t) { ttl.textContent = t; },
    setEyebrow(t) { eb.textContent = t; },
    setAsk(...a) { set(askEl, a); askEl.hidden = !a.length; },
    // count: null, or { done, total, unit }: "12 of 55 done"
    setCount(c) {
      cnt.textContent = c && c.total ? `${c.done} of ${c.total}${c.unit ? ' ' + c.unit : ''} done` : (c && c.text) || '';
      prog.hidden = !(c && c.total);
      if (c && c.total) prog.firstChild.style.width = `${Math.round(100 * c.done / c.total)}%`;
    },
    setTags(list, active, onPick) { set(tags, tagRow(list, active, onPick)); },
    // one warning per screen, never behind a disclosure
    setWarning(...w) { set(warn, w); warn.hidden = !w.length; },
    setBeside(...els) { set(side, els); side.scrollTop = 0; },
    // actions: [{ label, key, fn, tone: 'primary' | 'danger', disabled: reason, hint }], the main one first.
    // Each button is one explicit action: nothing here calls fn in a loop.
    setActions(list, note = null) {
      actions = (list || []).filter(Boolean);
      set(act, actions.map(a => h('button', {
        type: 'button', class: 'btn' + (a.tone ? ' ' + a.tone : ''), disabled: !!a.disabled,
        title: a.disabled || a.title || null, onclick: () => { if (!a.disabled) a.fn(); },
      }, a.label, a.key ? kbd(a.key) : null)), note ? h('span', { class: 'fr-act-note muted' }, note) : null);
      act.hidden = !actions.length && !note;
      keys();
    },
    // moves: { prev, next, pos: '3 / 107' }. A function left out draws its button disabled.
    setNav(m) {
      moves = m || null;
      set(nav, moves ? [
        h('button', { type: 'button', class: 'fr-mv', title: 'Previous (left arrow)', 'aria-label': 'Previous', disabled: !moves.prev, onclick: () => moves.prev && moves.prev() }, '‹'),
        moves.pos ? h('span', { class: 'fr-pos mono' }, moves.pos) : null,
        h('button', { type: 'button', class: 'fr-mv', title: 'Next (right arrow)', 'aria-label': 'Next', disabled: !moves.next, onclick: () => moves.next && moves.next() }, '›'),
      ] : []);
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

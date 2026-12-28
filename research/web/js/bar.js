// The side bar and the phone layout (Michel, 2026-12-28).
//   - The bar on the left of every screen is closed until its button (or the [ key) opens it.
//     On a computer the choice is kept in this browser; below 1200px it lies over the screen.
//   - On a phone the button opens one menu with everything the wide header and the bar hold:
//     the stages, the bar, the tools. They are the same elements, moved, so nothing is kept twice.
//   - On a phone a screen's two panels are shown one at a time, with a switch above them.
import { h, $ } from './dom.js';

const KEEP = 'rd-bar';
const PHONE = matchMedia('(max-width:900px)'), NARROW = matchMedia('(max-width:1199px)');
export const onPhone = () => PHONE.matches;
const BAR = '#main > .rail, #main > .rules-nav';
const btn = $('#bar-btn'), menu = $('#menu'), sw = $('#panes'), main = $('#main');
const topRight = $('.top-r'), stages = $('#stages');
const tools = [...topRight.children].filter(x => x.id !== 'dock-ask');     // Ask stays in the header
const resized = () => window.dispatchEvent(new Event('resize'));           // maps take their new size

// ---------------------------------------------------------------- the bar
function setBar(open, keep = true) {
  document.body.classList.toggle('bar-open', open);
  btn.setAttribute('aria-expanded', String(open));
  btn.setAttribute('aria-label', open ? 'Close the side bar' : 'Open the side bar');
  btn.title = `${open ? 'Close' : 'Open'} the side bar ([)`;
  if (keep && !NARROW.matches) { try { localStorage.setItem(KEEP, open ? '1' : ''); } catch { /* private mode */ } }
  resized();
}

// ---------------------------------------------------------------- the phone's menu
let bar = null;        // the bar of the screen, while the menu holds it
function openMenu() {
  bar = document.querySelector(BAR);
  if (bar) $('#menu-bar').append(bar);
  menu.showModal();
  btn.setAttribute('aria-expanded', 'true');
  menu.scrollTop = 0;
}
menu.addEventListener('close', () => {
  const now = $('#menu-bar').firstElementChild;       // the shell may have drawn it again meanwhile
  if (now && !document.querySelector(BAR) && main.childElementCount) main.prepend(now);
  $('#menu-bar').replaceChildren();
  btn.setAttribute('aria-expanded', 'false');
});
$('#menu-x').addEventListener('click', () => menu.close());
// a link, or a tool that opens something, leaves the menu; the theme and the bar's own folds do not.
// Closed first: what it opens must not end up under the menu.
menu.addEventListener('click', e => {
  if (e.target === menu || e.target.closest('a,#dock-debug,#help,#me')) menu.close();
}, true);

export function toggleBar() {
  if (onPhone()) return menu.open ? menu.close() : openMenu();
  setBar(!document.body.classList.contains('bar-open'));
}
btn.addEventListener('click', toggleBar);

function place() {
  if (menu.open) menu.close();
  if (onPhone()) { $('#menu-stages').append(stages); $('#menu-tools').append(...tools); }
  else { topRight.before(stages); topRight.append(...tools); }
  let open = false;
  if (!NARROW.matches) { try { open = localStorage.getItem(KEEP) === '1'; } catch { /* private mode */ } }
  setBar(open, false);
  if (onPhone()) { btn.setAttribute('aria-label', 'Open the menu'); btn.title = 'Menu'; }
  drawSwitch();
}
PHONE.addEventListener('change', place);
NARROW.addEventListener('change', place);

// ---------------------------------------------------------------- the two panels, one at a time
const NAMES = { home: ['Decisions', 'Area'], new: ['Place', 'Map'], draft: ['Decisions', 'Evidence'], published: ['List', 'Map'], publish: ['Checklist', 'Lineage'], verify: ['Check', 'Details'] };
let names = ['List', 'Details'];
function show(n) {
  main.dataset.show = String(n);
  [...sw.children].forEach((b, i) => b.setAttribute('aria-pressed', String(i === n)));
  resized();
}
function drawSwitch() {
  const two = onPhone() && !!main.querySelector(':scope > .center ~ .side, :scope > .pub-wrap');
  sw.hidden = !two;
  if (two && !sw.childElementCount) sw.append(...names.map((t, i) => h('button', { type: 'button', onclick: () => show(i) }, t)));
  if (two) show(Number(main.dataset.show || 0));
}
// a new screen: closed over it, and its first panel first
export function screenChanged(view, rest) {
  if (menu.open) menu.close();
  if (NARROW.matches && !onPhone() && document.body.classList.contains('bar-open')) setBar(false, false);
  names = NAMES[view === 'review' && rest?.length ? 'draft' : view === 'publish' && !rest?.length ? '' : view] || ['List', 'Details'];
  sw.replaceChildren();
  delete main.dataset.show;
  sw.hidden = true;
}
new MutationObserver(drawSwitch).observe(main, { childList: true });
// picking a row of a list shows what it is about; its own buttons, ticks and links do their own work
main.addEventListener('click', e => {
  if (sw.hidden || main.dataset.show === '1') return;
  const row = e.target.closest('.fr-row,.lead,.grp,.sl-row,.name-row,.pp-tile,.pr');
  const own = e.target.closest('a,button,input,select,textarea,label,summary');
  if (row && row.closest('.center,.pub-list') && (!own || own === row)) show(1);
});

place();

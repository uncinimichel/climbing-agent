// Plain help: the stages in one line each, the two inks, and what "ungated" means.
import { h, clear, srcTag, curTag, chip } from './dom.js';

export const STAGE_HELP = [
  ['Place', 'You name a place and a radius. That fixes the area for this research. Starting it also starts the survey.', 'you'],
  ['Survey', 'An agent searches the web in each language for leads. Nothing is fetched until you approve a lead.', 'agent + you'],
  ['Roster', 'The climbing databases list every known crag and route in the area. No model.', 'code'],
  ['Capture', 'Approved pages, pictures and files are stored privately, exactly as fetched.', 'code'],
  ['Extract', 'An agent reads each page into a record per route, every value with its quote.', 'agent'],
  ['Match', 'An agent groups records from different sources that are the same route. You confirm.', 'agent + you'],
  ['Normalise', 'Drafts in metres and one grade ladder, with an English reading aid beside the original.', 'code + translation'],
  ['Review', 'You decide every field. The descent is yours alone: quoted from a source, or entered by you.', 'you'],
  ['Verify', 'Every descent fact, belay and pitch length is checked against its page by a second model, compared across sources and cross-checked. You clear each red row with a reason before publishing.', 'agent + you'],
  ['Publish', 'You publish a new version of the curated record the trip planner reads.', 'you'],
];

export function helpBody() {
  return h('div', { class: 'help' },
    h('p', {}, h('a', { href: '#/system', onclick: () => document.getElementById('helpdlg')?.close() }, 'See the whole system'), ': the stages, the agents, the data, and how it runs on your Mac and on AWS.'),
    h('ol', { class: 'help-stages' }, STAGE_HELP.map(([n, line, who]) => h('li', {}, h('b', {}, n), h('span', {}, line), h('small', {}, who)))),
    h('div', { class: 'help-terms' },
      h('div', {}, h('div', { class: 'eyebrow' }, 'Two inks'),
        h('p', {}, srcTag('from source'), ' came from a captured page or picture, with its quote. ', curTag('placed by curator'), ' was entered or drawn by a named person.')),
      h('div', {}, h('div', { class: 'eyebrow' }, 'Ungated'),
        h('p', {}, chip('ungated', 'gate'), ' Every agent must pass its own exam (an eval on held-back examples) before its output may feed a draft. Until it passes, you can still run it “ungated”: everything it writes is stamped, review warns you, and publishing asks you to accept it explicitly.')),
      h('div', {}, h('div', { class: 'eyebrow' }, 'Keys'),
        h('p', {}, 'On every step: ', h('b', {}, 'a'), ' is the main answer, ', h('b', {}, 's'), ' is later or the second answer, ', h('b', {}, 'x'), ' is no, and the left and right arrows (or k and j) move to the previous and next item. A key held down acts once. ',
          'These replace the older keys: on leads p (park) is now s; on match c, m and r (confirm, map by hand, reject) are now a, s and x; on pictures r (on the route) is now a; on site labels g and u are now a and s.')),
      h('div', {}, h('div', { class: 'eyebrow' }, 'Private evidence'),
        h('p', {}, 'Copyrighted pictures and pages, or ones whose rights are unknown, can support a fact but are never published.'))));
}

export function openHelp() {
  let dlg = document.getElementById('helpdlg');
  if (!dlg) {
    dlg = h('dialog', { id: 'helpdlg', class: 'wide' });
    dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
    document.body.append(dlg);
  }
  clear(dlg).append(h('div', { class: 'dh row' }, h('h2', {}, 'How the research desk works'), h('span', { class: 'spacer' }),
    h('button', { class: 'btn small', onclick: () => dlg.close(), autofocus: true }, 'Close')), h('div', { class: 'db' }, helpBody()));
  dlg.showModal();
}

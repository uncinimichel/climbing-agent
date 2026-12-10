// Names: the other names a route goes by and routes missing from the list, each proposed
// with the pages that write it. A person accepts or rejects; nothing changes on its own.
import { call } from '../api.js';
import { h, clear, chip, toast, ext, short } from '../dom.js';
import { rail, refresh, setKeys } from '../app.js';

export async function render(ctx) {
  const { rid, main } = ctx;
  main.className = 'l-wide';
  const center = h('section', { class: 'pane center' });
  main.append(rail('names_to_decide'), center);
  let doc = await call('names.list', { research_id: rid });
  let show = 'waiting';

  async function decide(p, decision) {
    try {
      await call('names.decide', { research_id: rid, id: p.id, decision });
      toast(`${decision === 'accept' ? 'Accepted' : 'Rejected'}: ${p.name}`);
      doc = await call('names.list', { research_id: rid });
      await refresh(); draw();
    } catch (e) { toast(e.message, true); }
  }

  const row = p => h('div', { class: 'name-row' + (p.decision ? ' decided' : '') },
    h('div', { class: 'n-h' },
      h('b', {}, p.name),
      p.kind === 'other_name' ? h('span', { class: 'muted' }, ' is another name of ') : h('span', { class: 'muted' }, ' is a route not in the list, on '),
      h('b', {}, p.kind === 'other_name' ? p.route : p.crag),
      p.kind === 'other_name' ? h('span', { class: 'muted' }, ` · ${p.crag}`) : null,
      chip(`${p.sites.length} site${p.sites.length === 1 ? '' : 's'}`),
      p.decision ? chip(p.decision.decision === 'accept' ? 'accepted' : 'rejected', p.decision.decision === 'accept' ? 'allowed' : 'blocked') : null),
    p.written_as && p.written_as.length > 1 ? h('div', { class: 'muted n-sub' }, 'also written: ' + p.written_as.slice(1).join(' · ')) : null,
    p.also_names.length ? h('div', { class: 'n-warn' }, 'The same words name another route here: ' + p.also_names.join(' · ') + '. Check it is not that one.') : null,
    h('ul', { class: 'n-ev' }, p.evidence.map(e => h('li', {}, ext(e.url), ' ', h('span', { class: 'muted' }, short(e.title + (e.snippet ? ' — ' + e.snippet : ''), 150))))),
    h('div', { class: 'row wrap' },
      h('button', { class: 'btn primary', onclick: () => decide(p, 'accept') }, p.kind === 'other_name' ? 'Accept: search under this name too' : 'Accept: it is a route here'),
      h('button', { class: 'btn danger', onclick: () => decide(p, 'reject') }, 'Reject')));

  function draw() {
    clear(center);
    const all = doc.proposals, vis = all.filter(p => show === 'all' || !p.decision);
    const fb = (label, val) => h('button', { class: 'fbtn', 'aria-pressed': String(show === val), onclick: () => { show = val; draw(); } }, label);
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Route list · names'), h('h1', {}, `${doc.waiting} to decide`),
        h('div', { class: 'muted', style: { fontSize: '13px' } },
          `From ${doc.pages} search results about the place. A name is only proposed when the page cited writes it. Accepting another name makes the searches use it; a missing route you accept is added to the list with its name only, and searched.`)),
      h('div', { class: 'filters' }, fb(`waiting ${doc.waiting}`, 'waiting'), fb(`all ${all.length}`, 'all')));
    for (const [kind, label] of [['other_name', 'Other names of listed routes'], ['new_route', 'Routes not in the list']]) {
      const ps = vis.filter(p => p.kind === kind);
      if (!ps.length) continue;
      center.append(h('div', { class: 'lead-group' }, h('div', { class: 'lg-h' }, h('h2', {}, label), h('span', { class: 'c' }, String(ps.length))), ps.map(row)));
    }
    if (!vis.length) center.append(h('div', { class: 'empty' }, h('b', {}, all.length ? 'Nothing waiting.' : 'No names proposed yet.'),
      all.length ? 'Every proposal has a decision.' : 'An agent runs names.propose to search the place.'));
  }
  draw();
  setKeys([]);
}

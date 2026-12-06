// Citation audit findings: an agent re-read sampled quotes in their page and says where a quote
// may not support its value. These are an agent's remarks to look at, never decisions.
import { call } from '../api.js';
import { h, clear, chip, short } from '../dom.js';
import { rail, setKeys, href, go, setQuery } from '../app.js';

export const VERDICT = {
  wrong_route: ['Wrong route', 'The quote is about another route or a link-up.'],
  wrong_field: ['Wrong field', 'The quote is about something else, e.g. a pitch length read as the route length.'],
  not_supported: ['Not supported', 'The quote, read in its context, does not say this.'],
  error: ['Audit error', 'The audit agent could not judge this one.'],
};
const draftLink = (rid, f) => f.draft ? href(rid, `review/${f.draft.crag}/${f.draft.route}?field=${encodeURIComponent(f.draft.target || '')}`) : null;

export async function render({ rid, main, query }) {
  const a = await call('web.audit', { research_id: rid });
  main.className = 'l-wide';
  main.style.gridTemplateColumns = '248px minmax(0,1fr) 360px';
  const center = h('section', { class: 'pane center' });
  const side = h('aside', { class: 'pane side' });
  main.append(rail('audit_findings'), center, side);
  let filter = query?.verdict || null, sel = 0;
  const list = () => a.findings.filter(f => !filter || f.verdict === filter);
  function draw() {
    clear(center);
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, `Citation audit · ${(a.run || '').split('/').pop().replace('.json', '')}`),
        h('h1', {}, `${a.findings.length} findings to look at`),
        h('div', { class: 'muted', style: { fontSize: '13px' } }, 'The audit agent read each quote in its page and flagged these. Its reasons are remarks, not decisions: open the draft and decide the field yourself.')),
      h('div', { class: 'filters' }, h('button', { class: 'fbtn', 'aria-pressed': String(!filter), onclick: () => { filter = null; setQuery({ verdict: null }); draw(); } }, `All ${a.findings.length}`),
        Object.entries(a.counts).map(([v, n]) => h('button', { class: 'fbtn', 'aria-pressed': String(filter === v), onclick: () => { filter = v; sel = 0; setQuery({ verdict: v }); draw(); } }, `${(VERDICT[v] || [v])[0].toLowerCase()} ${n}`))),
      list().length ? h('div', {}, list().map((f, i) => {
        const link = draftLink(rid, f);
        return h('div', { class: 'afind' + (i === sel ? ' on' : ''), onclick: () => { if (link) go(link); } },
          h('div', { class: 'af-h' }, h('span', { class: `verdict v-${f.verdict}` }, (VERDICT[f.verdict] || [f.verdict])[0]),
            h('b', {}, f.route || '?'), h('span', { class: 'mono muted' }, f.field), f.descent ? chip('descent', 's-failed') : null, h('span', { class: 'spacer' }),
            link ? h('a', { class: 'btn small', href: link, onclick: e => e.stopPropagation() }, 'Open the draft at this field') : h('span', { class: 'muted', style: { fontSize: '12px' } }, 'no draft holds this record')),
          h('div', { class: 'af-b' },
            h('div', {}, h('span', { class: 'eyebrow' }, 'Value'), ' ', h('b', {}, short(String(f.value ?? '—'), 120))),
            f.quote ? h('div', { class: 'q2' }, `“${short(f.quote, 300)}”`) : null,
            h('div', { class: 'remark' }, h('span', { class: 'rm-who' }, 'audit agent says'), short(f.reason || '', 600)),
            f.draft?.earlier_extraction ? h('div', { class: 'muted', style: { fontSize: '11.5px' } }, 'The audit read an earlier extraction of this page; the draft now holds a newer one.') : null));
      })) : h('div', { class: 'empty' }, h('b', {}, 'No findings here.'), 'Every audited quote was judged to support its value.'));
  }
  side.append(h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, 'What the verdicts mean')),
    h('div', { class: 'pane-b' }, h('dl', { class: 'kv' }, Object.entries(VERDICT).map(([, [t, d]]) => [h('dt', {}, t), h('dd', {}, d)])),
      h('p', { class: 'note' }, 'Every descent and abseil fact is audited, plus a random sample of the other fields. Supported quotes are not listed.')));
  draw();
  setKeys([[['j', 'k'], 'finding', e => { sel = Math.max(0, Math.min(list().length - 1, sel + (e.key === 'j' ? 1 : -1))); draw(); center.querySelector('.afind.on')?.scrollIntoView({ block: 'nearest' }); }],
    ['Enter', 'open', () => { const l = draftLink(rid, list()[sel] || {}); if (l) go(l); }]]);
}

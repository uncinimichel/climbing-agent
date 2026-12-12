// Citation audit findings: an agent re-read sampled quotes in their page and says where a quote
// may not support its value. These are an agent's remarks to look at, never decisions.
import { call } from '../api.js';
import { h, clear, chip, short, about } from '../dom.js';
import { href, go, setQuery } from '../app.js';
import { frame, stepLink } from '../shell.js';

export const VERDICT = {
  wrong_route: ['Wrong route', 'The quote is about another route or a link-up.'],
  wrong_field: ['Wrong field', 'The quote is about something else, e.g. a pitch length read as the route length.'],
  not_supported: ['Not supported', 'The quote, read in its context, does not say this.'],
  error: ['Audit error', 'The audit agent could not judge this one.'],
};
const draftLink = (rid, f) => f.draft ? href(rid, `review/${f.draft.crag}/${f.draft.route}?field=${encodeURIComponent(f.draft.target || '')}`) : null;

// Drawn in the shared frame (js/shell.js): the findings in the middle, the picked one in full
// beside, "Open the draft at this field" in the action bar. Read only: nothing is decided here.
export async function render({ rid, main, query }) {
  const f = frame(main, { kind: 'audit_findings', eyebrow: 'Review · citation audit', title: 'Audit findings',
    ask: 'The audit agent read each quote in its page and flagged these. Its reasons are remarks, not decisions: open the draft and decide the field yourself.' });
  const a = await call('web.audit', { research_id: rid });
  let filter = query?.verdict || null, sel = 0;
  const list = () => a.findings.filter(x => !filter || x.verdict === filter);
  const name = v => (VERDICT[v] || [v])[0];

  function draw() {
    clear(f.work);
    f.setCount({ text: `${a.findings.length} to look at` });
    f.setTags([{ id: null, label: 'All', n: a.findings.length }, ...Object.entries(a.counts).map(([v, n]) => ({ id: v, label: name(v), n }))],
      filter, id => { filter = id; sel = 0; setQuery({ verdict: id }); draw(); });
    const ls = list();
    f.work.append(...ls.map((x, i) => h('button', { type: 'button', class: 'fr-row', dataset: { n: String(i) }, onclick: () => select(i) },
      h('div', { class: 't' }, h('span', { class: `verdict v-${x.verdict}` }, name(x.verdict)), h('b', {}, x.route || '?'), x.descent ? chip('descent', 's-failed') : null),
      h('div', { class: 'sub' }, h('span', { class: 'mono' }, x.field), ' · ', short(String(x.value ?? '—'), 90)))));
    if (!ls.length) f.work.append(h('div', { class: 'empty' }, h('b', {}, 'No findings here.'), 'Every audited quote was judged to support its value.'));
    f.work.append(h('div', { class: 'fr-list-foot' }, about('audit', 'Every descent and abseil fact is audited, plus a random sample of the other fields. Supported quotes are not listed.')));
    drawPicked();
  }
  function select(i, reveal = false) { if (i === sel) return; sel = i; drawPicked(reveal); }
  function drawPicked(reveal = false) {
    const ls = list(), x = ls[sel];
    f.work.querySelectorAll('.fr-row.sel').forEach(e => e.classList.remove('sel'));
    const el = f.work.querySelector(`.fr-row[data-n="${sel}"]`);
    if (el) { el.classList.add('sel'); if (reveal) el.scrollIntoView({ block: 'nearest' }); }
    const before = stepLink(rid, 'audit_findings', -1), after = stepLink(rid, 'audit_findings', 1);
    f.setNav({
      pos: ls.length ? `${sel + 1} / ${ls.length}` : '',
      prev: sel > 0 ? () => select(sel - 1, true) : null, next: sel < ls.length - 1 ? () => select(sel + 1, true) : null,
      prevStep: before && { name: before.name, go: () => go(before.hash) },
      nextStep: after && { name: after.name, go: () => go(after.hash) },
    });
    if (!x) { f.setBeside(h('div', { class: 'fr-b' }, h('p', { class: 'muted' }, 'No finding is picked.')), null); f.setActions([]); return; }
    const link = draftLink(rid, x);
    // beside: the finding in full: the value, its quote, and what the audit agent says
    f.setBeside(h('div', { class: 'fr-b' }, h('div', { class: 'eyebrow' }, name(x.verdict)), h('p', { class: 'fr-what' }, h('b', {}, x.route || '?'), ' ', h('span', { class: 'mono muted' }, x.field)),
      x.descent ? h('div', { class: 'fr-alert' }, h('b', {}, 'A descent fact. '), 'Only you decide anything about a descent.') : null,
      h('p', {}, (VERDICT[x.verdict] || ['', ''])[1]),
      h('h2', {}, 'Value'), h('p', {}, h('b', {}, String(x.value ?? '—'))),
      x.quote ? [h('h2', {}, 'Quote'), h('div', { class: 'q2' }, `“${x.quote}”`)] : null,
      h('h2', {}, 'The audit agent says'), h('p', { class: 'remark' }, x.reason || ''),
      x.draft?.earlier_extraction ? h('p', { class: 'muted' }, 'The audit read an earlier extraction of this page; the draft now holds a newer one.') : null,
      h('h2', {}, 'What the verdicts mean'), h('dl', { class: 'kv' }, Object.entries(VERDICT).map(([, [t, d]]) => [h('dt', {}, t), h('dd', {}, d)]))), `${filter}|${sel}`);
    f.setActions([{ label: 'Open the draft at this field', key: 'a', hint: 'open the draft', tone: 'primary', disabled: link ? null : 'No draft holds this record.', fn: () => go(link) }],
      link ? null : 'No draft holds this record.');
  }
  draw();
}

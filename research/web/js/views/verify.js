// Verify: the safety sheet of one route. Every descent fact and pitch length, its sources,
// what the verifier says of each quote, and its status. A person clears a red row with a
// reason, or records a report from the rock. Nothing here changes a value.
import { call } from '../api.js';
import { h, clear, toast, short, chip, disclosure } from '../dom.js';
import { rail, href, go, refresh } from '../app.js';
import { frame } from '../shell.js';

const TONE = { ready: 'ok', checked_on_rock: 'ok', cleared: 'ok', one_source: 'warn', compare_words: 'warn' };
const VERDICT = { supported: 'page says this', wrong_route: 'about another route', wrong_field: 'about something else',
  not_supported: 'page does not say this', quote_missing: 'quote not in the stored page', error: 'could not be asked' };

export async function render({ rid, main, rest }) {
  if (!rest || rest.length < 2) { go(href(rid, 'review?show=ready')); return; }
  const [crag, route] = rest;
  const args = { research_id: rid, crag, route };
  // In the shared frame (js/shell.js): the header and the way back and forward come from the
  // frame; the check, its rows and their clearing are drawn as before.
  const f = frame(main, { kind: 'routes_to_publish', eyebrow: `Publish · safety check · ${crag}`, title: route });
  const center = f.work, side = f.side;
  f.setNav({ unit: 'screen', prevStep: { name: 'Review of this route', go: () => go(href(rid, `review/${crag}/${route}`)) },
    nextStep: { name: 'Publish checklist', go: () => go(href(rid, `publish/${crag}/${route}`)) } });
  let open = null, busy = false;

  async function runCheck(ungated) {
    busy = true; draw.last && paint(draw.last);
    try { const r = await call('verify.run', { ...args, ungated }); toast(`Checked ${r.facts} safety facts · ${r.need_a_person} need you`); }
    catch (e) { toast(e.message, true); }
    busy = false; await draw(); refresh();
  }

  function detail(r) {
    const reason = h('input', { type: 'text', class: 'vf-in', placeholder: 'What you checked and why it can be published', 'aria-label': 'reason' });
    const val = h('input', { type: 'text', class: 'vf-in short', placeholder: '60 m', 'aria-label': 'what was found on the rock' });
    const day = h('input', { type: 'date', class: 'vf-in short', 'aria-label': 'date climbed' });
    const note = h('input', { type: 'text', class: 'vf-in', placeholder: 'Note (optional)', 'aria-label': 'note' });
    const act = async (name, params, ok) => { try { await call(name, { ...args, row: r.id, ...params }); toast(ok); await draw(); refresh(); } catch (e) { toast(e.message, true); } };
    return h('div', { class: 'vf-detail' },
      r.text ? h('p', { class: 'vf-alarm' }, r.text) : null,
      r.values.map(v => h('div', { class: 'vf-src' },
        h('div', { class: 'row' }, h('b', {}, v.shown), h('span', { class: 'muted' }, v.source || v.record.split('/').pop()),
          h('span', { class: 'spacer' }), h('span', { class: `verdict v-${v.verdict === 'supported' ? 'ok' : 'not_supported'}` }, VERDICT[v.verdict] || v.verdict)),
        h('div', { class: 'q2' }, `“${short(v.quote || '', 300)}”`),
        v.verdict !== 'supported' ? h('div', { class: 'remark' }, h('span', { class: 'rm-who' }, 'verifier says'), short(v.reason || '', 500)) : null)),
      r.cleared ? h('p', { class: 'note' }, `Cleared by ${r.cleared.actor?.name || 'a person'}: ${r.cleared.reason} `,
        h('button', { class: 'btn link', onclick: () => act('verify.decide', { undo: true }, 'Clearing undone') }, 'undo')) : null,
      r.rock_reports.map(x => h('p', { class: 'note' }, `On the rock, ${x.climbed_on}: ${x.value}${x.note ? ` (${x.note})` : ''} · ${x.actor?.name || ''}`)),
      r.open ? h('div', { class: 'vf-form' }, h('span', { class: 'eyebrow' }, 'Clear this row'), reason,
        h('button', { class: 'btn small primary', onclick: () => act('verify.decide', { reason: reason.value }, 'Row cleared') }, 'Clear with this reason')) : null,
      r.status !== 'alarm' ? h('div', { class: 'vf-form' }, h('span', { class: 'eyebrow' }, 'Report from the rock'), val, day, note,
        h('button', { class: 'btn small', onclick: () => act('verify.report', { value: val.value, climbed_on: day.value, ...(note.value ? { note: note.value } : {}) }, 'Report recorded') }, 'Record')) : null);
  }

  function paint(v) {
    clear(center);
    const need = v.need_a_person || 0;
    center.append(h('div', { class: 'pane-h' },
      h('div', { class: 'muted', style: { fontSize: '13px' } },
        !v.has_safety_facts ? 'No source states a descent or protection fact, a pitch length, a tide or a hazard for this route: there is nothing to check.'
          : !v.checked ? 'The safety check has not been run for this route.'
            : v.out_of_date ? 'A safety fact changed since the check ran: run it again.'
              : need ? `${need} of ${v.rows.length} rows need you. A red row blocks publishing until you clear it with a reason.`
                : `All ${v.rows.length} rows are ready or cleared.`),
      h('div', { class: 'row', style: { marginTop: '8px', gap: '8px' } },
        h('button', { class: 'btn primary', disabled: busy || !v.has_safety_facts, onclick: () => runCheck(false) }, busy ? 'Checking…' : v.checked ? 'Run the check again' : 'Run the safety check'),
        h('button', { class: 'btn', disabled: busy || !v.has_safety_facts, title: 'Run although the verifier has not passed its eval; the check is stamped ungated', onclick: () => runCheck(true) }, 'Run ungated'),
        v.gate === 'ungated' ? chip('verifier not past its eval', 's-failed') : null)));
    if (!v.rows.length) return;
    center.append(h('table', { class: 'tbl vf-tbl' },
      h('thead', {}, h('tr', {}, ['Fact', 'Value', 'Sources', 'Verifier', 'Status'].map(t => h('th', {}, t)))),
      h('tbody', {}, v.rows.flatMap(r => {
        const vals = [...new Set(r.values.map(x => x.shown))];
        const verdicts = [...new Set(r.values.map(x => VERDICT[x.verdict] || x.verdict))];
        const n = new Set(r.values.map(x => x.record)).size;
        const src = r.status === 'alarm' ? '' : r.agreement === 'agree' ? `${n} agree` : r.agreement === 'disagree' ? `${n} disagree` : n === 1 ? '1 source only' : `${n} sources`;
        const tr = h('tr', { class: 'vf-row' + (r.open ? ' red' : '') + (open === r.id ? ' on' : ''), tabindex: 0,
          onclick: () => { open = open === r.id ? null : r.id; paint(v); }, onkeydown: e => { if (e.key === 'Enter') { open = open === r.id ? null : r.id; paint(v); } } },
          h('td', {}, h('b', {}, r.label)), h('td', {}, r.status === 'alarm' ? short(r.text, 90) : short(vals.join(' and '), 60)),
          h('td', {}, src), h('td', {}, short(verdicts.join(', '), 40)),
          h('td', {}, h('span', { class: `vf-st ${r.open ? 'bad' : TONE[r.shown_status] || 'bad'}` }, r.status_label)));
        return open === r.id ? [tr, h('tr', { class: 'vf-open' }, h('td', { colspan: 5 }, detail(r)))] : [tr];
      }))));
  }

  async function draw() { const v = await call('verify.get', args); draw.last = v; paint(v); }

  side.append(h('div', { class: 'pane-b' }, disclosure('verify-statuses', h('span', { class: 'disc-t' }, 'What the statuses mean'), h('dl', { class: 'kv' },
      [['Ready', 'Two or more sources state it, they agree exactly, and the verifier found it in each page.'],
        ['One source only', 'Only one source states it. It can be published and the route will say so.'],
        ['Sources disagree', 'Sources give different numbers. The app never picks one: you clear the row after deciding at Review.'],
        ['The verifier reads the page differently', 'A second model, shown only the page and the claim, did not find it there.'],
        ['Alarm', 'A cross-check by code, for example an abseil longer than half the stated rope. It corrects nothing.'],
        ['Checked on the rock', 'Someone climbed it and reported what they found. That outranks every web source.']]
        .map(([t, d]) => [h('dt', {}, t), h('dd', {}, d)])), { cls: 'sec-d' }),
      h('p', { class: 'note' }, 'Safety facts are the descent section (ways down, abseils, anchors, rope length), the protection section, every pitch length, and what a source says about the tide and the dangers it names. If every source repeats the same wrong number, this sheet shows green: only a report from the rock catches that.')));
  await draw();
}

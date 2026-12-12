// Publish: the preconditions from publish.route check=true, the publish button, and the
// lineage trail of any published field back to the page, picture or person it came from.
import { call } from '../api.js';
import { h, clear, toast, confirmDlg, fmtVal, humanField, ago, short, srcTag, curTag, ext } from '../dom.js';
import { refresh, href, go } from '../app.js';
import { frame } from '../shell.js';

const CHECKS = [
  { id: 'fields', title: 'Every disagreement decided by a person', test: p => /needs a human decision|no decision|no suggestion|not decided|cannot build/.test(p.problem) && !/descent/.test(p.problem) },
  { id: 'descent', title: 'Descent decided by a person: quoted, entered, or marked not stated', test: p => /descent/.test(p.problem) && !/map feature/.test(p.problem) },
  { id: 'features', title: 'Descent map features kept, moved or deleted by a person', test: p => /map feature/.test(p.problem) },
  { id: 'copy', title: 'No copyrighted prose copied word for word', test: p => /verbatim/.test(p.problem) },
  { id: 'safety', title: 'Safety check run, and every red row cleared by a person', test: p => String(p.target).startsWith('safety') },
  { id: 'gate', title: 'Built only on agents that passed their eval, or accepted by you', test: p => p.target === 'gate' },
  { id: 'crag', title: 'Crag placed by a person, or marked not known', test: p => p.target === 'crag' },
  { id: 'same', title: 'No other published route with this name, or you said it is a different route', test: p => p.target === 'same_name' },
];

// a route in a few words, to set it beside another with the same name
function routeBox(title, r) {
  const row = (k, v) => h('div', {}, h('span', { class: 'muted' }, `${k}: `), v ?? h('span', { class: 'muted' }, 'not stated'));
  return h('div', { class: 'same-box' }, h('b', {}, title),
    row('Name', r.name), row('Crag', r.crag), row('Grade', r.grade), row('Length', r.length), row('Pitches', r.pitches),
    row('From', r.sites?.length ? r.sites.join(', ') : null),
    r.key ? h('div', { class: 'mono muted', style: { fontSize: '11.5px' } }, `${r.key} · v${r.version} · ${r.published_by || ''} ${r.published_at ? ago(r.published_at) : ''}`) : null);
}

export async function render({ rid, main, rest }) {
  if (!rest || rest.length < 2) { go(href(rid, 'review?show=ready')); return; }
  const [crag, route] = rest;
  const args = { research_id: rid, crag, route };
  // In the shared frame (js/shell.js): the header and the way back and forward come from the
  // frame. The checklist, the check (publish.route check=true), the acceptance of ungated
  // output and the Publish button are drawn as before; no key in the action bar publishes.
  const f = frame(main, { kind: 'routes_to_publish', eyebrow: 'Publish', title: route });
  const center = f.work, side = f.side;
  f.setNav({ unit: 'screen', prevStep: { name: 'Safety check of this route', go: () => go(href(rid, `verify/${crag}/${route}`)) },
    nextStep: { name: 'All published routes', go: () => go(href(rid, 'published')) } });
  let acceptUngated = false;

  async function draw() {
    const [chk, pub, drafts] = await Promise.all([
      call('publish.route', { ...args, check: true, accept_ungated: acceptUngated }),
      call('web.published', args),
      call('web.drafts', { research_id: rid }),
    ]);
    const d = drafts.drafts.find(x => x.crag === crag && x.route === route) || {};
    clear(center);
    f.setTitle(d.name || route); f.setEyebrow(`Publish · ${d.crag_name || crag}`);
    const probs = chk.problems;
    const other = probs.filter(p => !CHECKS.some(c => c.test(p)));
    const gateOnly = probs.length > 0 && probs.every(p => p.target === 'gate');
    const canPublish = chk.ready || (gateOnly && acceptUngated);
    center.append(
      h('div', { class: 'pane-h' },
        h('div', { class: 'row', style: { fontSize: '13px' } },
          chk.ready ? h('span', { style: { color: 'var(--ok)', fontWeight: 600 } }, 'Ready to publish') : h('span', { style: { color: 'var(--conf)', fontWeight: 600 } }, `${probs.length} thing${probs.length === 1 ? ' blocks' : 's block'} publishing`),
          pub.published ? h('span', { class: 'muted' }, `· published v${pub.version} by ${pub.published_by?.name} ${ago(pub.published_at)}`) : h('span', { class: 'muted' }, '· never published'),
          h('span', { class: 'spacer' }), h('a', { class: 'btn small', href: href(rid, 'published') }, 'All published routes'), h('a', { class: 'btn small', href: href(rid, `review/${crag}/${route}`) }, 'Back to review'))),
      h('div', { class: 'pane-b' },
        CHECKS.map(c => {
          const hits = probs.filter(c.test);
          const cls = !hits.length ? 'pass' : c.id === 'gate' ? 'gate' : 'fail';
          return h('div', { class: `check ${cls}` }, h('span', { class: 'ic' }, hits.length ? (c.id === 'gate' ? '!' : '×') : '✓'),
            h('div', {}, h('b', {}, c.title),
              hits.length ? h('ul', {}, hits.slice(0, 12).map(p => h('li', {}, h('span', { class: 'mono' }, p.target), ' ', p.problem))) : null,
              hits.length > 12 ? h('div', { class: 'muted', style: { fontSize: '12px' } }, `and ${hits.length - 12} more`) : null));
        }),
        oodBox(chk.out_of_date, pub),
        (chk.same_name || []).map(p => sameQuestion(p, chk.this_route)),
        probs.some(p => p.target === 'crag') ? h('p', {}, h('a', { class: 'btn small', href: href(rid, 'crags') }, 'Answer the crag questions')) : null,
        other.length ? h('div', { class: 'check fail' }, h('span', { class: 'ic' }, '×'), h('div', {}, h('b', {}, 'Other'), h('ul', {}, other.map(p => h('li', {}, h('span', { class: 'mono' }, p.target), ' ', p.problem))))) : null,
        chk.source_checks?.length ? h('div', { class: 'signoff-note' },
          h('b', {}, `${chk.source_checks.length} value${chk.source_checks.length === 1 ? '' : 's'} from sites the reading agents were never scored on. `),
          'This blocks nothing. Check these against their quotes before you sign.',
          h('ul', {}, chk.source_checks.slice(0, 12).map(x => h('li', {}, h('span', { class: 'mono' }, x.target), ' · ', x.domain || 'upload', ' ',
            x.state === 'source not measured' ? h('span', { class: 'chip unmeasured', title: 'The reading agents have never been scored on pages from this site. Check the quote.' }, 'source not measured')
              : h('span', { class: 'mmark' }, `kind measured · ${x.kind}`)))),
          chk.source_checks.length > 12 ? h('div', { class: 'muted' }, `and ${chk.source_checks.length - 12} more`) : null) : null,
        chk.ungated?.length ? h('div', { class: 'warnbox', style: { marginTop: '16px' } },
          h('b', {}, `This route depends on ${chk.ungated.length} ungated artefact(s). `),
          'An agent that has not passed its eval made them. Publish only if you checked the values against the pages yourself.',
          h('label', { class: 'row', style: { marginTop: '8px' } }, h('input', { type: 'checkbox', class: 'cb', checked: acceptUngated, onchange: e => { acceptUngated = e.target.checked; draw(); } }),
            'I checked the values myself and accept the ungated output for this version')) : null,
        h('div', { class: 'row', style: { marginTop: '18px' } },
          h('button', { class: 'btn primary', dataset: { publish: '1' }, disabled: !canPublish, onclick: publish }, pub.published ? `Publish version ${(pub.version || 0) + 1}` : 'Publish', h('span', { class: 'k' }, 'P')),
          h('span', { class: 'muted', style: { fontSize: '12.5px' } }, canPublish ? 'Writes a new numbered version of the curated record; earlier versions are kept.' : 'Fix what is listed above in review, then come back.'))));
    drawSide(pub);
    return canPublish;
  }

  // is the published record still current, and do the decisions still rest on what they were made on?
  // (research/stages/outofdate.py) Marks only: nothing here blocks publishing.
  function oodBox(o, pub) {
    const rec = pub.published ? pub.currency : null;
    const dec = Object.entries(o?.decisions || {});
    const up = o?.upstream || [];
    if (!dec.length && !up.length && (!rec || rec.state === 'current')) return null;
    const RS = { out_of_date: 'The published version is out of date.', left_behind: 'The published version is left behind.', not_known: 'Not known whether the published version is current: it was published before this check existed.' };
    return h('div', { class: 'warnbox oodbar', style: { marginTop: '14px' } },
      rec && rec.state !== 'current' ? [h('b', {}, RS[rec.state] + ' '), rec.state !== 'not_known' ? 'What it was built on changed after publishing. Look again and publish a new version.' : 'Look again and publish a new version.',
        rec.changes?.length ? h('ul', {}, rec.changes.map(c => h('li', {}, c.text))) : null] : null,
      dec.length ? [h('div', { style: { marginTop: rec && rec.state !== 'current' ? '8px' : 0 } }, h('b', {}, `${dec.length} review decision${dec.length === 1 ? '' : 's'} out of date. `),
        'Publishing now would carry the values as they were decided. ', h('a', { href: href(rid, `review/${crag}/${route}`) }, 'Look again in review')),
        h('ul', {}, dec.slice(0, 12).map(([t, m]) => h('li', {}, h('span', { class: 'mono' }, t), ' ', m.changes.map(c => c.text).join(' '))))] : null,
      up.length ? h('ul', {}, up.map(u => h('li', {}, u.text))) : null);
  }

  // the same-name question: the published route beside this one; a person answers
  function sameQuestion(p, mine) {
    const ex = p.existing || {};
    const note = h('input', { class: 'inp', style: { width: '100%' }, placeholder: 'Why they differ, in a few words (needed for a different route)' });
    const answer = async a => {
      try {
        await call('publish.same_name', { ...args, existing: p.records[0], answer: a, ...(note.value.trim() ? { note: note.value.trim() } : {}) });
        toast(a === 'same_route' ? 'Recorded: the same route. Merge them in Match.' : 'Recorded: a different route with the same name');
        await refresh(); await draw();
      } catch (e) { toast(e.message, true); }
    };
    const said = p.answer?.answer === 'same_route';
    return h('div', { class: 'warnbox same-q', style: { marginTop: '14px' } },
      h('b', {}, said ? 'You said this is the same route as a published one. It is not published.' : 'A published route has the same name. Is it the same route?'),
      h('div', { class: 'same-pair' }, routeBox('This route', mine || {}), routeBox('Already published', ex)),
      said ? h('p', {}, 'Merge the two in Match, then write the drafts again. ', h('a', { class: 'btn small', href: href(rid, 'match') }, 'Go to Match')) : null,
      note, h('div', { class: 'row', style: { marginTop: '8px' } },
        said ? null : h('button', { class: 'btn small', onclick: () => answer('same_route') }, 'Same route: do not publish'),
        h('button', { class: 'btn small', onclick: () => answer('different_route') }, 'A different route with the same name')));
  }

  async function publish() {
    const ok = await confirmDlg('Publish this route?', h('div', {}, h('p', {}, 'This writes a new version of the curated record that the trip planner reads, signed with your name. The decisions are frozen with it.'),
      acceptUngated ? h('p', {}, h('b', {}, 'You accept the ungated agent output for this version.')) : null), 'Publish');
    if (!ok) return;
    try {
      const r = await call('publish.route', { ...args, accept_ungated: acceptUngated });
      toast(`Published version ${r.version} (${r.pictures_attached} pictures attached, ${r.pictures_private} kept private)`);
      await refresh(); await draw();
    } catch (e) { toast(e.message, true); }
  }

  function drawSide(pub) {
    clear(side);
    side.append(h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, 'Lineage'), h('h2', {}, 'Where each fact came from')));
    const body = h('div', { class: 'pane-b' });
    side.append(body);
    if (!pub.published) {
      body.append(h('div', { class: 'empty', style: { padding: '10px 0' } }, h('b', {}, 'Not published yet.'), 'After you publish, pick a field here to follow it back through your decision, the draft and the native record to the captured page and its quote.'));
      return;
    }
    const sel = h('select', { class: 'inp', style: { width: '100%' } }, pub.fields.map((f, i) => h('option', { value: String(i) }, `${f.pitch != null ? `Pitch ${f.pitch} · ` : ''}${humanField(f.field)}: ${short(f.values.map(fmtVal).join(' · '), 60)}`)));
    const trail = h('div', {});
    const show = async () => {
      const f = pub.fields[Number(sel.value)];
      clear(trail).append(h('div', { class: 'loading' }, 'Tracing…'));
      try {
        const t = await call('lineage.trace', { key: pub.key, field: f.field, ...(f.pitch != null ? { pitch: f.pitch } : {}) });
        clear(trail).append(h('ol', { class: 'trail', style: { marginTop: '14px' } }, t.trace.map(step)));
      } catch (e) { clear(trail).append(h('div', { class: 'empty' }, e.message)); }
    };
    sel.addEventListener('change', show);
    body.append(h('label', { class: 'field' }, `Field of ${pub.key} (v${pub.version})`, sel), trail,
      h('p', { class: 'muted', style: { fontSize: '12px' } }, `${pub.versions.length} version file(s) kept.`));
    show();
  }

  function step(s) {
    const L = { curated: 'Curated record', decision: 'Your decision', draft: 'Draft', native: 'Native record', capture: 'Captured page', curator: 'Entered by a curator' }[s.level] || s.level;
    const kids = [];
    if (s.level === 'curated') kids.push(h('div', {}, h('b', {}, s.values.map(fmtVal).join(' · ')), ` · ${s.decision}`), h('div', { class: 'muted' }, `published by ${s.published_by?.name} ${ago(s.published_at)}; decided by ${s.decided_by?.name || '?'}`));
    if (s.level === 'decision') kids.push(h('div', {}, s.suggestion_accepted_at_publish ? 'The best-supported value was accepted at publish.' : `${s.decision?.choice} by ${s.decision?.actor?.name} ${ago(s.decision?.at)}`));
    if (s.level === 'draft') kids.push(h('div', {}, s.note || `${s.candidates.length} candidate(s), ${s.disputed ? 'disputed' : 'agreed'}`), s.candidates ? h('div', { style: { margin: '2px 0', fontSize: '12px' } }, s.candidates.map(c => h('div', {}, `${c.index + 1}. `, fmtVal(c.value), h('span', { class: 'muted' }, ` · ${(c.record.match(/\/extract\/([^/]+)/) || [])[1]}`)))) : null);
    if (s.level === 'native') kids.push(h('div', {}, s.source, s.original ? ` · “${short(s.original, 120)}”` : ''), s.source_url ? ext(s.source_url, short(s.source_url, 60)) : null);
    if (s.level === 'capture') kids.push(h('div', { class: 'row wrap' }, srcTag(s.rights ? s.rights.replace(/_/g, ' ') : 'capture'), s.fetched_at ? h('span', { class: 'muted' }, `captured ${ago(s.fetched_at)}`) : null),
      s.quote ? h('div', { style: { fontSize: '12.5px', borderLeft: '3px solid var(--src-line)', background: 'var(--src-soft)', padding: '3px 8px', marginTop: '4px' } }, `“${s.quote}”`) : null,
      s.url ? ext(s.url, short(s.url, 60)) : null);
    if (s.level === 'curator') kids.push(h('div', {}, curTag(`entered by ${s.actor?.name || '?'}`), ' ', fmtVal(s.value)));
    return h('li', { class: `l-${s.level}` }, h('div', { class: 'lv' }, L), kids, s.key ? h('div', { class: 'kk' }, s.key) : null);
  }

  await draw();
  // P presses the Publish button and nothing else: the button carries its own mark
  f.setExtraKeys([['P', 'publish', () => center.querySelector('button[data-publish]:not(:disabled)')?.click()]]);
}

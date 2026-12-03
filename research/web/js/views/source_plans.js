// Source plans awaiting approval. A source plan is a fetching plan for one site: which links under it
// are captured. It never changes how a page is read. Here a person checks the links the plan
// would fetch (judged on the sample pages already saved) and approves or rejects the plan.
// Text is shown escaped.
import { call } from '../api.js';
import { h, clear, chip, toast, confirmDlg, ext, ago, short, domain, browserChip } from '../dom.js';
import { rail, setKeys, refresh, href } from '../app.js';
import { thumb } from '../evidence.js';

export async function render({ rid, main, rest }) {
  let got = await call('web.source_plans', { research_id: rid });
  let list = got.source_plans;
  let sel = rest?.[0] || list.find(r => r.waiting)?.domain || list[0]?.domain || null;
  main.className = 'l-wide';
  main.style.gridTemplateColumns = '248px minmax(0,1fr) 380px';
  const center = h('section', { class: 'pane center' });
  const side = h('aside', { class: 'pane side' });
  main.append(rail('source_plans_to_approve'), center, side);

  function draw() {
    clear(center); clear(side);
    const r = list.find(x => x.domain === sel);
    if (!r) {
      center.append(h('div', { class: 'empty' }, h('b', {}, 'No site source plans in this research.'),
        'Every site (other than the databases) gets one source plan run when its first page is captured: the source plan agent proposes which links under the site to fetch. They wait here for you.'),
        queuedList());
      return;
    }
    const ok = r.pages.filter(p => p.status === 'ok').length;
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, `Capture · site source plan${r.gate === 'ungated' ? ' · ungated' : ''}`),
        h('h1', {}, r.domain),
        h('div', { class: 'row wrap', style: { fontSize: '13px' } },
          chip(r.status || '?', r.waiting ? 's-found' : r.status === 'approved' ? 's-captured' : 's-failed'),
          r.gate === 'ungated' ? chip('ungated', 'gate') : null,
          r.site_needs_browser ? browserChip(r.needs_browser_reason || 'The site is drawn by script') : null,
          r.needs_browser && !r.site_needs_browser ? browserChip(`${r.needs_browser.needs_browser} of ${r.needs_browser.pages} captured pages from ${r.domain}: ${r.needs_browser.reason}`) : null,
          h('span', { class: 'muted' }, `${ok} of ${r.pages.length} sample pages captured${r.proposed_at ? ` · proposed ${ago(r.proposed_at)}` : ''}`))),
      h('div', { class: 'pane-b' },
        h('p', { class: 'note', style: { marginTop: 0 } }, 'A source plan only decides which pages of this site are fetched. Check the links below: are these the climbing pages? Every page is stored whole and read the same way as on any other site.'),
        linksBox(r),
        r.pages.map((p, i) => h('section', { class: 'rsample' },
          h('div', { class: 'rs-addr' }, h('span', { class: 'eyebrow' }, `Sample ${i + 1}`),
            h('div', { class: 'rs-url' }, ext(p.url, short(p.url, 90))),
            h('div', { class: 'row wrap' }, chip(p.status, p.status === 'ok' ? 's-captured' : 's-failed'),
              p.needs_browser ? browserChip(p.needs_browser_reason) : null,
              p.text_chars ? h('span', { class: 'muted' }, `${p.text_chars.toLocaleString()} characters`) : null,
              h('span', { class: 'muted' }, `${p.images.length} picture${p.images.length === 1 ? '' : 's'}`)),
            p.reason ? h('div', { class: 'warnbox', style: { marginTop: '6px' } }, p.reason) : null),
          h('div', { class: 'rs-body' },
            p.text ? h('pre', { class: 'captext rs-text' }, p.text) : h('div', { class: 'empty', style: { padding: '10px 0' } }, 'No text captured for this page.'),
            p.truncated ? h('p', { class: 'escaped-note' }, 'Cut at 20,000 characters here; the capture holds all of it.') : null,
            p.images.length ? h('div', { class: 'pics', style: { marginTop: '10px' } },
              h('div', { class: 'pics-h' }, h('span', { class: 'eyebrow' }, `Pictures it keeps · ${p.images.length}`)),
              h('div', { class: 'pics-row' }, p.images.map(im => thumb(rid, im)))) : null)))));

    const rec = r.source_plan || {};
    const rule = (k, v) => v == null || (Array.isArray(v) && !v.length) ? null : [h('dt', {}, k), h('dd', { class: 'mono' }, Array.isArray(v) ? v.join('\n') : String(v))];
    side.append(
      h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, 'The source plan'), h('h2', {}, 'What it will fetch')),
      h('div', { class: 'pane-b' },
        h('dl', { class: 'kv source_plan-kv' }, rule('Start at', rec.start_urls), rule('Follow links like', rec.follow), rule('Keep pages like', rec.content),
          rule('Depth / pages', `${rec.max_depth ?? '?'} deep · at most ${rec.max_pages ?? '?'} pages · ${rec.max_images ?? '?'} pictures each`),
          rule('Pictures from', rec.image_selector)),
        rec.notes ? h('p', { class: 'note' }, `${rec.written_by === 'code' ? 'Code' : 'Source plan agent'}: ${rec.notes}`) : null,
        r.waiting ? h('div', { class: 'box' },
          h('div', { style: { fontWeight: 600, marginBottom: '6px' } }, 'Approve this source plan?'),
          h('p', { class: 'muted', style: { margin: '0 0 10px', fontSize: '12.5px' } }, `After approval, capture follows it on ${domain(rec.start_urls?.[0] || 'https://' + r.domain)} for every approved lead of this site. A run that returns far less than before marks it broken.`),
          h('div', { class: 'row wrap' },
            h('button', { class: 'btn primary', onclick: () => approve(r) }, 'Approve source plan', h('span', { class: 'k' }, 'a')),
            h('button', { class: 'btn danger', onclick: () => reject(r) }, 'Reject…', h('span', { class: 'k' }, 'x'))),
          h('p', { class: 'muted', style: { margin: '8px 0 0', fontSize: '11.5px' } }, 'Capture never uses a source plan a person has not approved. Rejecting records why, with your name, and takes it off the list.'))
          : r.site_needs_browser && r.status !== 'approved' ? h('div', { class: 'warnbox' }, h('b', {}, 'Nothing to approve.'), ' This site needs a browser: there is nothing to fetch until a headless browser is available.')
          : r.status === 'rejected' ? h('div', { class: 'warnbox' }, h('b', {}, 'Rejected'), ` by ${rec.rejected_by?.name || '?'} ${ago(rec.rejected_at)}`, rec.reject_reason ? `: ${rec.reject_reason}` : '.', ' Capture will not use it.')
          : h('div', { class: 'okbox' }, `This source plan is ${r.status}${rec.approved_by ? ` (by ${rec.approved_by.name} ${ago(rec.approved_at)})` : ''}.`),
        list.length > 1 ? [h('h2', { style: { margin: '18px 0 6px' } }, 'Other source plans'),
          h('ul', { class: 'q', style: { padding: 0 } }, list.filter(x => x.domain !== sel).map(x => h('li', {}, h('a', { class: 'qi', href: href(rid, `source_plans/${x.domain}`), onclick: e => { e.preventDefault(); sel = x.domain; draw(); } },
            h('span', { class: 't' }, x.domain), h('span', { class: 'm' }, h('span', {}, x.status), x.site_needs_browser ? h('span', { class: 'rd rd-needs_browser' }, 'needs a browser') : null, h('span', {}, `${x.pages.length} samples`))))))] : null,
        queuedList()));
  }

  function linksBox(r) {
    const l = r.links;
    if (r.site_needs_browser) return h('div', { class: 'warnbox', style: { margin: '0 0 14px' } }, h('b', {}, 'Needs a browser. '), r.needs_browser_reason || 'The site is drawn by script.');
    if (!l) return null;
    const list = (title, urls, total) => urls.length ? h('details', { open: title.startsWith('Fetch'), style: { marginTop: '6px' } },
      h('summary', {}, `${title} (${total ?? urls.length})`),
      h('ul', { style: { margin: '4px 0 0 16px', padding: 0 } }, urls.slice(0, 60).map(u => h('li', {}, ext(u, short(u, 90)))))) : null;
    return h('div', { class: l.content.length ? 'okbox' : 'warnbox', style: { margin: '0 0 14px' } },
      h('div', { style: { fontWeight: 600, marginBottom: '4px' } }, 'Links this plan would fetch, among those on the sample pages'),
      l.content.length ? null : h('div', {}, 'It keeps none of the links on the sample pages as content. Check the patterns before approving.'),
      list('Fetch as content pages', l.content, l.content_total), list('Follow as index pages', l.follow, l.follow_total),
      h('div', { class: 'muted', style: { marginTop: '6px', fontSize: '12px' } }, `${l.ignored} other links on this site are left alone.`));
  }

  function queuedList() {
    const q = got.queued || [];
    if (!q.length) return null;
    return [h('h2', { style: { margin: '18px 0 6px' } }, 'Sites waiting for their source plan run'),
      h('ul', { class: 'q', style: { padding: 0 } }, q.map(x => h('li', {}, h('div', { class: 'qi' },
        h('span', { class: 't' }, x.domain), h('span', { class: 'm' }, h('span', {}, x.state), x.note ? h('span', {}, x.note) : null))))),
      h('p', { class: 'muted', style: { fontSize: '11.5px' } }, 'Run by source_plan.run (a person or an agent), once per site, on pages already captured.')];
  }

  async function approve(r) {
    const ok = await confirmDlg(`Approve the source plan for ${r.domain}?`, h('p', {}, 'Capture will use it for this site from now on, in every research. You read the samples; this is recorded with your name.'), 'Approve source plan');
    if (!ok) return;
    try {
      await call('source_plan.approve', { research_id: rid, domain: r.domain });
      toast(`Approved the source plan for ${r.domain}`);
      got = await call('web.source_plans', { research_id: rid }); list = got.source_plans;
      await refresh(); draw();
    } catch (e) { toast(e.message, true); }
  }

  async function reject(r) {
    const why = h('textarea', { class: 'inp', style: { width: '100%', minHeight: '64px' }, placeholder: 'Why: e.g. it follows the shop pages, or misses the route pages' });
    const ok = await confirmDlg(`Reject the source plan for ${r.domain}?`, h('div', { class: 'form' }, h('p', { style: { margin: 0 } }, 'Capture will not use it. The source plan agent can propose a new one later.'), why), 'Reject source plan');
    if (!ok) return;
    try {
      await call('source_plan.reject', { research_id: rid, domain: r.domain, ...(why.value.trim() ? { reason: why.value.trim() } : {}) });
      toast(`Rejected the source plan for ${r.domain}`);
      got = await call('web.source_plans', { research_id: rid }); list = got.source_plans;
      await refresh(); draw();
    } catch (e) { toast(e.message, true); }
  }

  draw();
  setKeys([['x', 'reject', () => { const r = list.find(x => x.domain === sel); if (r?.waiting) reject(r); }], ['a', 'approve', () => { const r = list.find(x => x.domain === sel); if (r?.waiting) approve(r); }]]);
}

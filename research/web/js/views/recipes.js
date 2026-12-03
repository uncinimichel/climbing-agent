// Recipes awaiting approval: the recipe agent proposed which pages of a site to follow; it
// was tried on three sample pages. Here a person reads each sample (captured text beside its
// address, the pictures it would keep) and approves the recipe. Text is shown escaped.
import { call } from '../api.js';
import { h, clear, chip, toast, confirmDlg, ext, ago, short, domain, browserChip } from '../dom.js';
import { rail, setKeys, refresh, href } from '../app.js';
import { thumb } from '../evidence.js';

export async function render({ rid, main, rest }) {
  let list = (await call('web.recipes', { research_id: rid })).recipes;
  let sel = rest?.[0] || list.find(r => r.waiting)?.domain || list[0]?.domain || null;
  main.className = 'l-wide';
  main.style.gridTemplateColumns = '248px minmax(0,1fr) 380px';
  const center = h('section', { class: 'pane center' });
  const side = h('aside', { class: 'pane side' });
  main.append(rail('recipes_to_approve'), center, side);

  function draw() {
    clear(center); clear(side);
    const r = list.find(x => x.domain === sel);
    if (!r) {
      center.append(h('div', { class: 'empty' }, h('b', {}, 'No site recipes in this research.'),
        'When a site needs more than its landing page, the recipe agent proposes which pages to follow and tries it on three sample pages. They wait here for you.'));
      return;
    }
    const ok = r.pages.filter(p => p.status === 'ok').length;
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, `Capture · site recipe${r.gate === 'ungated' ? ' · ungated' : ''}`),
        h('h1', {}, r.domain),
        h('div', { class: 'row wrap', style: { fontSize: '13px' } },
          chip(r.status || '?', r.waiting ? 's-found' : r.status === 'approved' ? 's-captured' : 's-failed'),
          r.gate === 'ungated' ? chip('ungated', 'gate') : null,
          r.needs_browser ? browserChip(`${r.needs_browser.needs_browser} of ${r.needs_browser.pages} captured pages from ${r.domain}: ${r.needs_browser.reason}`) : null,
          h('span', { class: 'muted' }, `${ok} of ${r.pages.length} sample pages captured${r.proposed_at ? ` · proposed ${ago(r.proposed_at)}` : ''}`))),
      h('div', { class: 'pane-b' },
        h('p', { class: 'note', style: { marginTop: 0 } }, 'Read each sample as the extraction agent would: is it the climbing content, are the right pictures kept? The recipe only chooses which pages to fetch; it never cuts content out of a page.'),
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

    const rec = r.recipe || {};
    const rule = (k, v) => v == null || (Array.isArray(v) && !v.length) ? null : [h('dt', {}, k), h('dd', { class: 'mono' }, Array.isArray(v) ? v.join('\n') : String(v))];
    side.append(
      h('div', { class: 'pane-h' }, h('span', { class: 'eyebrow' }, 'The recipe'), h('h2', {}, 'What it will fetch')),
      h('div', { class: 'pane-b' },
        h('dl', { class: 'kv recipe-kv' }, rule('Start at', rec.start_urls), rule('Follow links like', rec.follow), rule('Keep pages like', rec.content),
          rule('Depth / pages', `${rec.max_depth ?? '?'} deep · at most ${rec.max_pages ?? '?'} pages · ${rec.max_images ?? '?'} pictures each`),
          rule('Main content', rec.main_selector), rule('Pictures from', rec.image_selector)),
        rec.notes ? h('p', { class: 'note' }, `Recipe agent: ${rec.notes}`) : null,
        r.waiting ? h('div', { class: 'box' },
          h('div', { style: { fontWeight: 600, marginBottom: '6px' } }, 'Approve this recipe?'),
          h('p', { class: 'muted', style: { margin: '0 0 10px', fontSize: '12.5px' } }, `After approval, capture follows it on ${domain(rec.start_urls?.[0] || 'https://' + r.domain)} for every approved lead of this site. A run that returns far less than before marks it broken.`),
          h('div', { class: 'row wrap' },
            h('button', { class: 'btn primary', onclick: () => approve(r) }, 'Approve recipe', h('span', { class: 'k' }, 'a')),
            h('button', { class: 'btn danger', onclick: () => reject(r) }, 'Reject…', h('span', { class: 'k' }, 'x'))),
          h('p', { class: 'muted', style: { margin: '8px 0 0', fontSize: '11.5px' } }, 'Capture never uses a recipe a person has not approved. Rejecting records why, with your name, and takes it off the list.'))
          : r.status === 'rejected' ? h('div', { class: 'warnbox' }, h('b', {}, 'Rejected'), ` by ${rec.rejected_by?.name || '?'} ${ago(rec.rejected_at)}`, rec.reject_reason ? `: ${rec.reject_reason}` : '.', ' Capture will not use it.')
          : h('div', { class: 'okbox' }, `This recipe is ${r.status}${rec.approved_by ? ` (by ${rec.approved_by.name} ${ago(rec.approved_at)})` : ''}.`),
        list.length > 1 ? [h('h2', { style: { margin: '18px 0 6px' } }, 'Other recipes'),
          h('ul', { class: 'q', style: { padding: 0 } }, list.filter(x => x.domain !== sel).map(x => h('li', {}, h('a', { class: 'qi', href: href(rid, `recipes/${x.domain}`), onclick: e => { e.preventDefault(); sel = x.domain; draw(); } },
            h('span', { class: 't' }, x.domain), h('span', { class: 'm' }, h('span', {}, x.status), h('span', {}, `${x.pages.length} samples`))))))] : null));
  }

  async function approve(r) {
    const ok = await confirmDlg(`Approve the recipe for ${r.domain}?`, h('p', {}, 'Capture will use it for this site from now on, in every research. You read the samples; this is recorded with your name.'), 'Approve recipe');
    if (!ok) return;
    try {
      await call('recipe.approve', { research_id: rid, domain: r.domain });
      toast(`Approved the recipe for ${r.domain}`);
      list = (await call('web.recipes', { research_id: rid })).recipes;
      await refresh(); draw();
    } catch (e) { toast(e.message, true); }
  }

  async function reject(r) {
    const why = h('textarea', { class: 'inp', style: { width: '100%', minHeight: '64px' }, placeholder: 'Why: e.g. it follows the shop pages, or keeps the site’s logos' });
    const ok = await confirmDlg(`Reject the recipe for ${r.domain}?`, h('div', { class: 'form' }, h('p', { style: { margin: 0 } }, 'Capture will not use it. The recipe agent can propose a new one later.'), why), 'Reject recipe');
    if (!ok) return;
    try {
      await call('recipe.reject', { research_id: rid, domain: r.domain, ...(why.value.trim() ? { reason: why.value.trim() } : {}) });
      toast(`Rejected the recipe for ${r.domain}`);
      list = (await call('web.recipes', { research_id: rid })).recipes;
      await refresh(); draw();
    } catch (e) { toast(e.message, true); }
  }

  draw();
  setKeys([['x', 'reject', () => { const r = list.find(x => x.domain === sel); if (r?.waiting) reject(r); }], ['a', 'approve', () => { const r = list.find(x => x.domain === sel); if (r?.waiting) approve(r); }]]);
}

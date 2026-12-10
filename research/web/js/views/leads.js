// Survey: leads grouped by kind. Approve, park or reject; add a link, book or note;
// attach a local file with a rights label. Nothing is captured until a human approves.
import { call, upload } from '../api.js';
import { h, clear, chip, browserChip, domain, toast, ext, actorName, short } from '../dom.js';
import { state, rail, setKeys, refresh, go, href, setQuery } from '../app.js';
import { startButton } from '../runs.js';

const KINDS = [['database', 'Databases'], ['website', 'Websites'], ['social', 'Social'], ['search_result', 'Search results'],
  ['book_owned', 'Books owned'], ['book_to_buy', 'Books to buy'], ['upload', 'Uploads and notes']];
const STATES = ['found', 'approved', 'parked', 'rejected', 'captured', 'failed'];
const RIGHTS = [['own', 'own'], ['open_licence', 'open licence'], ['permission_held', 'permission held'], ['copyrighted', 'copyrighted']];
const PERM_LABEL = { allowed: 'allowed', ask_first: 'ask first', blocked: 'blocked' };
const OPEN = new Set(['found', 'approved', 'parked']);

export async function render(ctx) {
  const { rid, main, query } = ctx;
  let leads = (await call('leads.list', { research_id: rid })).leads;
  const unread = await call('leads.unread', { research_id: rid });
  let filter = { state: query.state || null, kind: query.kind || null, perm: query.perm || null };
  let selId = query.sel || null;
  const sync = (push) => setQuery({ state: filter.state, kind: filter.kind, perm: filter.perm, sel: selId }, { push });
  main.className = 'l-wide';
  const center = h('section', { class: 'pane center' });
  const side = h('aside', { class: 'pane side' });
  const activeKind = query.perm === 'unread' ? 'sites_by_hand' : query.perm ? 'permission_to_record' : query.kind === 'book_to_buy' ? 'books_to_buy' : 'leads_to_approve';
  main.append(rail(activeKind), center, side);

  const visible = () => leads.filter(l => (!filter.state || l.state === filter.state) && (!filter.kind || l.kind === filter.kind)
    && (!filter.perm || filter.perm === 'unread' || l.permission.status === filter.perm));

  const WHY = { not_read: ['not read', 'A database the app reads only in a browser, and only when asked.'],
    refused: ['refused', 'The site refused the app\u2019s request.'], blocked: ['blocked', 'The site\u2019s terms or robots file forbid reading it.'] };
  // Sites the app cannot read stay in plain sight: a person can search them and bring back what they find.
  function unreadPanel(openAll) {
    const ss = unread.sites;
    if (!ss.length) return null;
    const c = unread.counts;
    return h('details', { class: 'box unread', open: true },
      h('summary', {}, `The app cannot read ${ss.length} site${ss.length === 1 ? '' : 's'} for this place`,
        h('span', { class: 'muted', style: { fontWeight: 400 } }, ` \u00b7 ${[c.not_read && `${c.not_read} not read`, c.refused && `${c.refused} refused`, c.blocked && `${c.blocked} blocked`].filter(Boolean).join(' \u00b7 ')}`)),
      h('p', { class: 'muted', style: { margin: '6px 0 10px', fontSize: '12.5px' } },
        'Nothing from these sites reaches the research unless a person looks. Open or search each one, then add what you find on the right: a link, a note, or a file.'),
      h('div', { class: 'unread-list' }, ss.map(s => h('div', { class: 'unread-row' },
        h('div', { class: 'u-h' }, h('b', {}, s.site), chip(WHY[s.why][0], s.why === 'blocked' ? 'blocked' : 'ask_first'),
          s.pages.length ? h('span', { class: 'muted' }, `${s.pages.length} known page${s.pages.length === 1 ? '' : 's'}`) : null),
        h('div', { class: 'muted u-why', title: WHY[s.why][1] }, s.detail),
        h('div', { class: 'u-links' }, s.look.map(k => h('a', { class: 'btn-s', href: k.url, target: '_blank', rel: 'noopener noreferrer' }, k.label))),
        s.pages.length ? h('details', { open: !!openAll }, h('summary', { class: 'muted' }, 'known pages'),
          h('ul', {}, s.pages.map(pg => h('li', {}, ext(pg.url), ' ', h('span', { class: 'muted' }, short(pg.title, 70)))))) : null))));
  }

  function drawCenter() {
    clear(center);
    const vis = visible();
    if (!vis.find(l => l.id === selId)) selId = vis[0]?.id || null;
    const counts = Object.fromEntries(STATES.map(s => [s, leads.filter(l => l.state === s).length]));
    const fb = (label, key, val) => h('button', { class: 'fbtn', 'aria-pressed': String(filter[key] === val), onclick: () => { filter = { state: null, kind: null, perm: null, [key]: filter[key] === val ? null : val }; sync(true); drawCenter(); drawSide(); } }, label);
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Survey · leads'), h('h1', {}, `${leads.length} leads`),
        h('div', { class: 'muted', style: { fontSize: '13px' } }, 'Nothing is captured until a person approves the lead. Default databases come pre-approved; ask-first sites stay parked until you record the permission.'),
        h('div', { class: 'hdr-actions' }, startButton(rid, 'survey.run', 'Run the survey…', () => go(href(rid, 'leads'))))),
      h('div', { class: 'filters' }, h('button', { class: 'fbtn', 'aria-pressed': String(!filter.state && !filter.kind && !filter.perm), onclick: () => { filter = {}; sync(true); drawCenter(); drawSide(); } }, 'All'),
        STATES.filter(s => counts[s]).map(s => fb(`${s} ${counts[s]}`, 'state', s)),
        h('span', { class: 'fsep' }), unread.sites.length ? fb(`cannot read ${unread.sites.length}`, 'perm', 'unread') : null, fb(`ask first ${leads.filter(l => l.permission.status === 'ask_first').length}`, 'perm', 'ask_first'),
        KINDS.filter(([k]) => leads.some(l => l.kind === k) || filter.kind === k).map(([k, label]) => fb(`${label.toLowerCase()} ${leads.filter(l => l.kind === k).length}`, 'kind', k))),
    );
    const up = unreadPanel(filter.perm === 'unread');
    if (up) center.append(up);
    if (filter.perm === 'unread') return;
    for (const [kind, label] of KINDS) {
      const ls = vis.filter(l => l.kind === kind);
      if (!ls.length) continue;
      center.append(h('div', { class: 'lead-group' },
        h('div', { class: 'lg-h' }, h('h2', {}, label), h('span', { class: 'c' }, String(ls.length))),
        ls.map(l => h('div', { class: `lead s-${l.state}${l.id === selId ? ' on' : ''}`, dataset: { id: l.id }, onclick: () => { selId = l.id; sync(false); drawCenter(); drawSide(); } },
          h('span', { class: 'tick ' + ({ approved: 'y', captured: 'c', parked: 'p', rejected: 'x', failed: 'f' }[l.state] || '') }),
          h('div', { style: { minWidth: 0 } }, h('div', { class: 'nm' }, l.title), h('div', { class: 'dm' }, l.url ? domain(l.url) : (l.isbn ? `ISBN ${l.isbn}` : short(l.notes, 80)))),
          h('div', { class: 'chips' }, chip(l.language || '?', 'lang'), chip(PERM_LABEL[l.permission.status] || l.permission.status, l.permission.status),
            chip((l.rights || 'no rights label').replace(/_/g, ' ')), chip(l.state, 's-' + l.state),
            l.needs_browser ? browserChip(l.needs_browser_reason) : null)))));
    }
    if (!vis.length) center.append(h('div', { class: 'empty' }, h('b', {}, 'No leads match this filter.'), 'Pick another filter, or add a lead on the right.'));
    center.querySelector('.lead.on')?.scrollIntoView({ block: 'nearest' });
  }

  async function act(name, extra = {}) {
    const l = leads.find(x => x.id === selId);
    if (!l) return;
    try {
      await call(name, { research_id: rid, lead_id: l.id, ...extra });
      toast(`${{ 'leads.approve': 'Approved', 'leads.park': 'Parked', 'leads.reject': 'Rejected', 'leads.set_kind': 'Kind of source saved' }[name]}: ${l.title}`);
      leads = (await call('leads.list', { research_id: rid })).leads;
      await refresh();
      drawCenter(); drawSide();
    } catch (e) { toast(e.message, true); }
  }

  function drawSide() {
    clear(side);
    const l = leads.find(x => x.id === selId);
    if (l) {
      const open = OPEN.has(l.state);
      const perm = h('textarea', { placeholder: 'Who said yes, when, on what terms' });
      const rightsSel = h('select', {}, h('option', { value: '' }, 'keep the current label'), RIGHTS.map(([v, t]) => h('option', { value: v }, t)));
      side.append(h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, `${l.kind.replace(/_/g, ' ')} · ${l.id}`), h('h2', { style: { textTransform: 'none', letterSpacing: 0, fontSize: '19px' } }, l.title)),
        h('div', { class: 'pane-b' },
          h('dl', { class: 'kv' },
            h('dt', {}, 'Address'), h('dd', {}, l.url ? ext(l.url) : '—'),
            h('dt', {}, 'Language'), h('dd', {}, l.language || '—'),
            h('dt', {}, 'Permission'), h('dd', {}, chip(PERM_LABEL[l.permission.status], l.permission.status), ' ', l.permission.basis || ''),
            l.permission.contact ? [h('dt', {}, 'Contact'), h('dd', {}, l.permission.contact)] : null,
            h('dt', {}, 'Rights'), h('dd', {}, (l.rights || 'not labelled').replace(/_/g, ' ')),
            h('dt', { title: 'Used to say whether the reading agents have been scored on this kind of source. Set by a person; never guessed.' }, 'Kind of source'),
            h('dd', {}, h('select', { class: 'inp', style: { padding: '1px 4px' }, onchange: e => act('leads.set_kind', { kind: e.target.value || null }) },
              h('option', { value: '' }, 'unknown'), ['database', 'blog', 'guidebook', 'forum', 'scan'].map(k => h('option', { value: k, selected: l.source_kind === k }, k)))),
            h('dt', {}, 'State'), h('dd', {}, chip(l.state, 's-' + l.state), l.state_reason ? ` ${l.state_reason}` : ''),
            l.needs_browser ? [h('dt', {}, 'Pages'), h('dd', {}, browserChip(l.needs_browser_reason), ' ', l.needs_browser_reason || '')] : null,
            h('dt', {}, 'Found by'), h('dd', {}, actorName(l.found_by), l.found_in_run ? ` · ${l.found_in_run}` : '', l.found_via?.query ? ` · “${l.found_via.query}”` : ''),
            l.isbn ? [h('dt', {}, 'ISBN'), h('dd', {}, l.isbn)] : null,
            l.notes ? [h('dt', {}, 'Notes'), h('dd', { style: { whiteSpace: 'pre-wrap' } }, l.notes)] : null),
          open ? h('div', { class: 'form' },
            l.permission.status === 'ask_first' ? h('label', { class: 'field' }, 'Permission received (human only; needed to approve an ask-first site)', perm) : null,
            h('label', { class: 'field' }, 'Rights label on approval', rightsSel),
            h('div', { class: 'row wrap' },
              h('button', { class: 'btn primary', onclick: () => act('leads.approve', { ...(perm.value.trim() ? { permission: perm.value.trim() } : {}), ...(rightsSel.value ? { rights: rightsSel.value } : {}) }) }, 'Approve', h('span', { class: 'k' }, 'a')),
              h('button', { class: 'btn', onclick: () => act('leads.park') }, 'Park', h('span', { class: 'k' }, 'p')),
              h('button', { class: 'btn danger', onclick: () => act('leads.reject') }, 'Reject', h('span', { class: 'k' }, 'x'))))
            : h('p', { class: 'note' }, `This lead is ${l.state}; only the capture stage changes it now.`)));
    }
    side.append(addForms());
  }

  function addForms() {
    const kind = h('select', {}, [['website', 'Link to a website'], ['social', 'Social post'], ['database', 'Database'], ['book_owned', 'Book I own'], ['book_to_buy', 'Book to buy'], ['note', 'Note']].map(([v, t]) => h('option', { value: v }, t)));
    const title = h('input', { placeholder: 'Title' }), url = h('input', { placeholder: 'https://…' });
    const lang = h('input', { placeholder: (state.brief?.languages || []).join(', '), maxlength: 3, style: { width: '70px' } });
    const rights = h('select', {}, h('option', { value: '' }, 'rights (optional)'), RIGHTS.map(([v, t]) => h('option', { value: v }, t)));
    const isbn = h('input', { placeholder: 'ISBN (books)' }), notes = h('textarea', { placeholder: 'Notes (a note needs this)' });
    const add = async () => {
      const p = { research_id: rid, kind: kind.value, title: title.value.trim() };
      if (url.value.trim()) p.url = url.value.trim();
      if (lang.value.trim()) p.language = lang.value.trim().toLowerCase();
      if (rights.value) p.rights = rights.value;
      if (isbn.value.trim()) p.isbn = isbn.value.trim();
      if (notes.value.trim()) p.notes = notes.value.trim();
      try {
        const r = await call('leads.add', p);
        toast(r.outcome === 'new' ? `Added: ${p.title}` : `Already listed (${r.outcome})`);
        leads = (await call('leads.list', { research_id: rid })).leads;
        if (r.lead) selId = r.lead.id;
        await refresh(); drawCenter(); drawSide();
      } catch (e) { toast(e.message, true); }
    };
    const ffile = h('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp,application/pdf' }), ftitle = h('input', { placeholder: 'Title' });
    const frights = h('select', {}, h('option', { value: '' }, 'choose the rights…'), RIGHTS.map(([v, t]) => h('option', { value: v }, t)));
    const ftype = h('select', {}, h('option', { value: '' }, 'type from the file'), ['pdf', 'photo', 'sketch'].map(v => h('option', { value: v }, v)));
    ffile.addEventListener('change', () => { if (!ftitle.value && ffile.files[0]) ftitle.value = ffile.files[0].name.replace(/\.[^.]+$/, ''); });
    const attach = async () => {
      const f = ffile.files[0];
      if (!f) { toast('Choose a file first.', true); return; }
      if (!frights.value) { toast('Choose a rights label: it decides whether the file may ever be published.', true); frights.focus(); return; }
      if (f.size > 30 * 1024 * 1024) { toast('That file is larger than 30 MB.', true); return; }
      try {
        const r = await upload({ research_id: rid, title: ftitle.value.trim() || f.name, rights: frights.value, input_type: ftype.value }, f);
        toast(r.outcome === 'new' ? `Attached: ${ftitle.value.trim() || f.name} (text: ${r.text_status})` : 'That file is already attached');
        leads = (await call('leads.list', { research_id: rid })).leads;
        if (r.lead) selId = r.lead.id;
        await refresh(); drawCenter(); drawSide();
      } catch (e) { toast(e.message, true); }
    };
    return h('div', { class: 'pane-b' },
      h('details', { class: 'box', open: !selId },
        h('summary', {}, 'Add a link, book or note'),
        h('div', { class: 'form', style: { marginTop: '10px' } }, h('label', { class: 'field' }, 'Kind', kind), h('label', { class: 'field' }, 'Title', title),
          h('label', { class: 'field' }, 'Address', url), h('div', { class: 'two' }, h('label', { class: 'field' }, 'Language', lang), h('label', { class: 'field' }, 'Rights', rights)),
          h('label', { class: 'field' }, 'ISBN', isbn), h('label', { class: 'field' }, 'Notes', notes),
          h('div', {}, h('button', { class: 'btn primary', onclick: add }, 'Add lead')))),
      h('details', { class: 'box' },
        h('summary', {}, 'Attach a file (photo, PDF, sketch)'),
        h('div', { class: 'form', style: { marginTop: '10px' } },
          h('p', { class: 'muted', style: { margin: 0, fontSize: '12px' } }, 'A JPEG, PNG or WebP photo, or a PDF, up to 30 MB. It is stored privately as a capture with the rights label you choose; there is no default.'),
          h('label', { class: 'field' }, 'File', ffile), h('label', { class: 'field' }, 'Title', ftitle),
          h('div', { class: 'two' }, h('label', { class: 'field' }, 'Rights', frights), h('label', { class: 'field' }, 'Input type', ftype)),
          h('div', {}, h('button', { class: 'btn primary', onclick: attach }, 'Attach file')))));
  }

  drawCenter(); drawSide();
  const move = d => { const vis = visible(); const i = vis.findIndex(l => l.id === selId); selId = vis[Math.max(0, Math.min(vis.length - 1, i + d))]?.id; sync(false); drawCenter(); drawSide(); };
  setKeys([
    [['j', 'k'], 'lead', e => move(e.key === 'j' ? 1 : -1)],
    ['a', 'approve', () => { const l = leads.find(x => x.id === selId); if (l?.permission.status === 'ask_first') side.querySelector('textarea')?.focus(); else act('leads.approve'); }],
    ['p', 'park', () => act('leads.park')],
    ['x', 'reject', () => act('leads.reject')],
  ]);
}

// Survey: leads grouped by kind. Approve, park or reject; add a link, book or note;
// attach a local file with a rights label. Nothing is captured until a human approves.
import { call, upload } from '../api.js';
import { h, clear, chip, browserChip, domain, toast, ext, actorName, short, confirmDlg, about } from '../dom.js';
import { state, rail, setKeys, refresh, go, href, setQuery } from '../app.js';
import { startButton } from '../runs.js';

const KINDS = [['database', 'Databases'], ['website', 'Websites'], ['social', 'Social'], ['search_result', 'Search results'],
  ['book_owned', 'Books owned'], ['book_to_buy', 'Books to buy'], ['upload', 'Uploads and notes']];
const STATES = ['found', 'approved', 'parked', 'rejected', 'captured', 'failed'];
const RIGHTS = [['own', 'own'], ['open_licence', 'open licence'], ['permission_held', 'permission held'], ['copyrighted', 'copyrighted']];
const PERM_LABEL = { allowed: 'allowed', ask_first: 'ask first', blocked: 'blocked' };
const OPEN = new Set(['found', 'approved', 'parked']);
const MANY = 40;   // a search-results group with more leads than this starts with every route closed
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const fromSearch = l => l.found_via?.template === 'routesearch';

export async function render(ctx) {
  const { rid, main, query } = ctx;
  // both at once: neither needs the other
  const [listed, unread] = await Promise.all([call('leads.list', { research_id: rid }), call('leads.unread', { research_id: rid })]);
  let leads = listed.leads;
  let filter = { state: query.state || null, kind: query.kind || null, perm: query.perm || null, src: query.src || null, route: query.route || null };
  let selId = query.sel || null;
  const sync = (push) => setQuery({ state: filter.state, kind: filter.kind, perm: filter.perm, src: filter.src, route: filter.route, sel: selId }, { push });
  main.className = 'l-wide';
  const center = h('section', { class: 'pane center' });
  const side = h('aside', { class: 'pane side' });
  const activeKind = query.perm === 'unread' ? 'sites_by_hand' : query.perm ? 'permission_to_record' : query.kind === 'book_to_buy' ? 'books_to_buy' : 'leads_to_approve';
  main.append(rail(activeKind), center, side);

  const visible = () => leads.filter(l => (!filter.state || l.state === filter.state) && (!filter.kind || l.kind === filter.kind)
    && (!filter.perm || filter.perm === 'unread' || l.permission.status === filter.perm) && (!filter.src || fromSearch(l)) && (!filter.route || l.route === filter.route));

  // Search results tied to a route sit under one collapsible header per route.
  const collapseAll = leads.filter(l => l.route).length > MANY;
  const openRoutes = new Set(), seenRoutes = new Set();
  const routeKey = l => l.route ? `r:${l.route}` : 'none';
  const isOpen = key => { if (!seenRoutes.has(key)) { seenRoutes.add(key); if (!collapseAll) openRoutes.add(key); } return openRoutes.has(key); };
  const routeNames = () => {
    const m = new Map();
    for (const l of leads) {
      if (!l.route || m.has(l.route)) continue;
      const n = /^route search for (.+?) \(/.exec(l.notes || '');
      if (n) m.set(l.route, n[1]);
    }
    return m;
  };
  const fallbackName = id => String(id).split('/').pop().replace(/-/g, ' ');
  const routeName = (id, names = routeNames()) => names.get(id) || fallbackName(id);
  function subgroups(ls) {
    const by = new Map();
    for (const l of ls) { const k = routeKey(l); if (!by.has(k)) by.set(k, { key: k, route: l.route || null, leads: [] }); by.get(k).leads.push(l); }
    const names = routeNames();
    const out = [...by.values()];
    for (const g of out) g.name = g.route ? routeName(g.route, names) : 'not tied to a route';
    return out.sort((a, b) => (a.route ? 0 : 1) - (b.route ? 0 : 1) || a.name.localeCompare(b.name));
  }
  const tied = ls => ls.some(l => l.route);
  // the leads in the order they are drawn, without those hidden inside a closed route
  function ordered() {
    const out = [];
    for (const [kind] of KINDS) {
      const ls = visible().filter(l => l.kind === kind);
      if (tied(ls)) { for (const g of subgroups(ls)) if (isOpen(g.key)) out.push(...g.leads); }
      else out.push(...ls);
    }
    return out;
  }
  { const l0 = leads.find(l => l.id === selId) || (filter.route ? leads.find(l => l.route === filter.route) : null); if (l0?.route) isOpen(routeKey(l0)), openRoutes.add(routeKey(l0)); }

  const WHY = { not_read: ['not read', 'A database the app reads only in a browser, and only when asked.'],
    refused: ['refused', 'The site refused the app\u2019s request.'], blocked: ['blocked', 'The site\u2019s terms or robots file forbid reading it.'] };
  // Sites the app cannot read are rows like every other lead: pick one, the right side says what to do.
  const siteId = s => `site:${s.site}`;
  const selSite = () => unread.sites.find(s => siteId(s) === selId);
  function siteRow(s) {
    return h('div', { class: `lead${siteId(s) === selId ? ' on' : ''}`, dataset: { id: siteId(s) }, onclick: () => select(siteId(s)) },
      h('span', { class: 'tick' }),
      h('div', { style: { minWidth: 0 } }, h('div', { class: 'nm' }, s.site), h('div', { class: 'dm' }, s.pages.length ? plural(s.pages.length, 'known page') : 'no page known yet')),
      h('div', { class: 'chips' }, chip(WHY[s.why][0], s.why === 'blocked' ? 'blocked' : 'ask_first'), chip('read it yourself')));
  }
  function unreadGroup() {
    const ss = unread.sites;
    if (!ss.length) return null;
    return h('div', { class: 'lead-group' },
      h('div', { class: 'lg-h' }, h('h2', { title: 'Nothing from these sites reaches the research unless a person looks.' }, 'Sites to read yourself'), h('span', { class: 'c' }, String(ss.length))),
      ss.map(siteRow));
  }
  // a click on a row: mark it and show it on the right; the list is not drawn again, so nothing moves
  function select(id) {
    selId = id; sync(false);
    center.querySelectorAll('.lead.on').forEach(e => e.classList.remove('on'));
    center.querySelector(`.lead[data-id="${CSS.escape(id)}"]`)?.classList.add('on');
    drawSide();
  }
  let lastOrder = [];

  function drawCenter(reveal = false) {
    const y = center.scrollTop;
    clear(center);
    const vis = visible();
    const showSites = !filter.state && !filter.kind && !filter.src && !filter.route && (!filter.perm || filter.perm === 'unread');
    const ids = [...(showSites ? unread.sites.map(siteId) : []), ...(filter.perm === 'unread' ? [] : ordered().map(l => l.id))];
    if (!ids.includes(selId)) {
      // the row just decided left this list: go to the one that came after it, not back to the top
      const at = lastOrder.indexOf(selId);
      selId = (at >= 0 && lastOrder.slice(at + 1).find(i => ids.includes(i))) || (filter.perm === 'unread' ? ids[0] : ordered()[0]?.id) || ids[0] || null;
    }
    lastOrder = ids;
    const nSearch = leads.filter(fromSearch).length;
    const counts = Object.fromEntries(STATES.map(s => [s, leads.filter(l => l.state === s).length]));
    const fb = (label, key, val) => h('button', { class: 'fbtn', 'aria-pressed': String(filter[key] === val), onclick: () => { filter = { state: null, kind: null, perm: null, src: null, route: null, [key]: filter[key] === val ? null : val }; sync(true); center.scrollTop = 0; drawCenter(); drawSide(); } }, label);
    center.append(
      h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Survey · leads'), h('h1', {}, `${leads.length} leads`),
        about('leads', 'Nothing is captured until a person approves the lead. Default databases come pre-approved; ask-first sites stay parked until you record the permission.'),
        h('div', { class: 'hdr-actions' }, startButton(rid, 'survey.run', 'Run the survey…', () => go(href(rid, 'leads'))),
          h('a', { class: 'btn-s', href: href(rid, 'sitelabels'), style: { textDecoration: 'none' } }, 'Label the sites: good or junk'))),
      h('div', { class: 'filters' }, h('button', { class: 'fbtn', 'aria-pressed': String(!filter.state && !filter.kind && !filter.perm && !filter.src && !filter.route), onclick: () => { filter = {}; sync(true); drawCenter(); drawSide(); } }, 'All'),
        filter.route ? fb(`only route: ${routeName(filter.route)} ×`, 'route', filter.route) : null,
        STATES.filter(s => counts[s]).map(s => fb(`${s} ${counts[s]}`, 'state', s)),
        h('span', { class: 'fsep' }), unread.sites.length ? fb(`read yourself ${unread.sites.length}`, 'perm', 'unread') : null, fb(`ask first ${leads.filter(l => l.permission.status === 'ask_first').length}`, 'perm', 'ask_first'),
        KINDS.filter(([k]) => leads.some(l => l.kind === k) || filter.kind === k).map(([k, label]) => fb(`${label.toLowerCase()} ${leads.filter(l => l.kind === k).length}`, 'kind', k)),
        nSearch || filter.src ? [h('span', { class: 'fsep' }), fb(`from route search ${nSearch}`, 'src', 'routesearch')] : null),
    );
    const up = showSites ? unreadGroup() : null;
    if (up) center.append(up);
    if (filter.perm === 'unread') { center.scrollTop = y; return; }
    for (const [kind, label] of KINDS) {
      const ls = vis.filter(l => l.kind === kind);
      if (!ls.length) continue;
      center.append(h('div', { class: 'lead-group' },
        h('div', { class: 'lg-h' }, h('h2', {}, label), h('span', { class: 'c' }, String(ls.length))),
        tied(ls) ? subgroups(ls).map(routeBlock) : ls.map(leadRow)));
    }
    if (!vis.length) center.append(h('div', { class: 'empty' }, h('b', {}, 'No leads match this filter.'), 'Pick another filter, or add a lead on the right.'));
    center.scrollTop = y;        // drawn again after a decision: stay where the reader was
    if (reveal) center.querySelector('.lead.on')?.scrollIntoView({ block: 'nearest' });
  }

  function leadRow(l) {
    return h('div', { class: `lead s-${l.state}${l.id === selId ? ' on' : ''}`, dataset: { id: l.id }, onclick: () => select(l.id) },
      h('span', { class: 'tick ' + ({ approved: 'y', captured: 'c', parked: 'p', rejected: 'x', failed: 'f' }[l.state] || '') }),
      h('div', { style: { minWidth: 0 } }, h('div', { class: 'nm' }, l.title), h('div', { class: 'dm' }, l.url ? domain(l.url) : (l.isbn ? `ISBN ${l.isbn}` : short(l.notes, 80)))),
      h('div', { class: 'chips' }, fromSearch(l) && l.found_via.backend ? h('span', { class: 'chip via', title: 'Found by the route search through this search service' }, l.found_via.backend) : null,
        chip(l.language || '?', 'lang'), chip(PERM_LABEL[l.permission.status] || l.permission.status, l.permission.status),
        chip((l.rights || 'no rights label').replace(/_/g, ' ')), chip(l.state, 's-' + l.state),
        l.needs_browser ? browserChip(l.needs_browser_reason) : null));
  }

  function routeBlock(g) {
    const open = isOpen(g.key);
    const found = g.leads.filter(l => l.state === 'found');
    const allowed = found.filter(l => l.permission.status === 'allowed');
    const body = h('div', { class: 'rt-body', hidden: !open }, g.leads.map(leadRow));
    const toggle = h('button', { class: 'rt-toggle', 'aria-expanded': String(open), onclick: () => {
      const now = !openRoutes.has(g.key);
      if (now) openRoutes.add(g.key); else openRoutes.delete(g.key);
      toggle.setAttribute('aria-expanded', String(now)); body.hidden = !now;
    } }, h('span', { class: 'rt-caret', 'aria-hidden': 'true' }), h('span', { class: 'rt-name' }, g.name),
      h('span', { class: 'rt-n' }, plural(g.leads.length, 'lead'), ' \u00b7 ', `${found.length} found`));
    const btns = [];
    if (g.route && allowed.length) btns.push(h('button', { class: 'btn-s', onclick: e => bulk(g, 'approve', allowed, btns, e.currentTarget) }, `Approve the ${allowed.length} allowed`));
    if (g.route && found.length) btns.push(h('button', { class: 'btn-s rt-quiet', onclick: e => bulk(g, 'reject', found, btns, e.currentTarget) }, `Reject the ${found.length}`));
    return h('div', { class: 'rt' }, h('div', { class: 'rt-h' }, toggle, btns.length ? h('span', { class: 'rt-acts' }, btns) : null), body);
  }

  let working = false;
  // One lead after another, so a failure stops it at a known place; the list is reloaded once at the end.
  async function bulk(g, mode, targets, btns, btn) {
    if (working) return;
    const approve = mode === 'approve';
    const what = approve ? plural(targets.length, 'allowed lead') : plural(targets.length, 'lead');
    const ok = await confirmDlg(approve ? `Approve ${what}?` : `Reject ${what}?`,
      h('p', {}, approve ? `Approve ${what} found for \u201c${g.name}\u201d? Only leads whose site allows reading are included; none of the others is touched.`
        : `Reject ${what} found for \u201c${g.name}\u201d that no one has decided on yet? You can still add a link by hand later.`),
      approve ? `Approve ${targets.length}` : `Reject ${targets.length}`);
    if (!ok) return;
    working = true;
    const label = btn.textContent;
    btns.forEach(b => { b.disabled = true; });
    let done = 0;
    try {
      for (const l of targets) {
        btn.textContent = `${approve ? 'Approving' : 'Rejecting'} ${done + 1} of ${targets.length}\u2026`;
        await call(approve ? 'leads.approve' : 'leads.reject', { research_id: rid, lead_id: l.id });
        done++;
      }
      toast(`${approve ? 'Approved' : 'Rejected'} ${plural(done, 'lead')} for ${g.name}`);
    } catch (e) {
      toast(`${approve ? 'Approved' : 'Rejected'} ${done} of ${targets.length}, then it stopped: ${e.message}`, true);
    }
    try {
      leads = (await call('leads.list', { research_id: rid })).leads;
      await refresh();
    } catch (e) { toast(e.message, true); }
    working = false;
    btn.textContent = label; btns.forEach(b => { b.disabled = false; });
    drawCenter(); drawSide();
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

  // The right side always has the same three parts: what this is, what is asked of you
  // (with the buttons), then the details.
  const ask = (title, lines, ...rest) => h('div', { class: 'ask' }, h('div', { class: 'eyebrow' }, 'What you are asked'), h('h3', {}, title),
    lines?.length ? h('ul', {}, lines.map(([b, t]) => h('li', {}, h('b', {}, b), ' ', t))) : null, rest);

  function drawSide() {
    const y = side.scrollTop;
    clear(side);
    const site = selSite();
    const l = site ? null : leads.find(x => x.id === selId);
    if (site) drawSite(site);
    if (l) {
      const open = OPEN.has(l.state);
      const askFirst = l.permission.status === 'ask_first';
      const perm = h('textarea', { placeholder: 'Who said yes, when, on what terms' });
      const rightsSel = h('select', {}, h('option', { value: '' }, 'keep the current label'), RIGHTS.map(([v, t]) => h('option', { value: v }, t)));
      const buttons = h('div', { class: 'row wrap' },
        h('button', { class: 'btn primary', onclick: () => act('leads.approve', { ...(perm.value.trim() ? { permission: perm.value.trim() } : {}), ...(rightsSel.value ? { rights: rightsSel.value } : {}) }) }, 'Approve', h('span', { class: 'k' }, 'a')),
        h('button', { class: 'btn', onclick: () => act('leads.park') }, 'Park', h('span', { class: 'k' }, 'p')),
        h('button', { class: 'btn danger', onclick: () => act('leads.reject') }, 'Reject', h('span', { class: 'k' }, 'x')));
      const book = l.kind === 'book_to_buy' || l.kind === 'book_owned';
      const question = l.state === 'found' ? (book ? 'Is this book worth using for this place?' : l.url ? 'Should the app read this page?' : 'Should this be used?')
        : l.state === 'approved' ? 'Approved. Nothing more is needed.' : 'Parked. Decide when you are ready.';
      const lines = [['Approve:', l.url ? 'the page is fetched at Capture and its facts are read.' : 'it is kept as a source for this place.'],
        ['Park:', 'kept in the list, nothing is fetched. Decide later.'], ['Reject:', 'never fetched, and left out of the count.']];
      side.append(h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, l.kind.replace(/_/g, ' ')), h('h2', { style: { textTransform: 'none', letterSpacing: 0, fontSize: '19px' } }, l.title),
          l.url ? h('div', { class: 'side-url' }, ext(l.url, short(l.url, 64))) : null),
        h('div', { class: 'pane-b' },
          open ? ask(question, l.state === 'approved' ? [['Park or Reject', 'only if you changed your mind.']] : lines,
            askFirst ? h('label', { class: 'field' }, 'This site asks first. Write the permission you received (person only)', perm) : null,
            buttons,
            h('details', { class: 'ask-more' }, h('summary', { class: 'muted' }, 'Change the rights label when approving'), h('label', { class: 'field' }, 'Rights label', rightsSel)))
            : ask(`This lead is ${l.state}.`, null, h('p', { class: 'muted', style: { margin: 0 } }, 'Only the capture stage changes it now. Nothing is asked of you.')),
          h('div', { class: 'eyebrow side-sub' }, 'Details'),
          h('dl', { class: 'kv' },
            h('dt', {}, 'Permission'), h('dd', {}, chip(PERM_LABEL[l.permission.status], l.permission.status), ' ', l.permission.basis || ''),
            l.permission.contact ? [h('dt', {}, 'Contact'), h('dd', {}, l.permission.contact)] : null,
            h('dt', {}, 'Rights'), h('dd', {}, (l.rights || 'not labelled').replace(/_/g, ' ')),
            h('dt', {}, 'State'), h('dd', {}, chip(l.state, 's-' + l.state), l.state_reason ? ` ${l.state_reason}` : ''),
            h('dt', {}, 'Language'), h('dd', {}, l.language || '—'),
            l.needs_browser ? [h('dt', {}, 'Pages'), h('dd', {}, browserChip(l.needs_browser_reason), ' ', l.needs_browser_reason || '')] : null,
            l.route ? [h('dt', {}, 'Found for route'), h('dd', {}, routeName(l.route), l.found_via?.query ? h('div', { class: 'muted' }, `Query: “${l.found_via.query}”`) : null)] : null,
            h('dt', {}, 'Found by'), h('dd', {}, actorName(l.found_by), l.found_in_run ? ` · ${l.found_in_run}` : '', l.found_via?.query ? ` · “${l.found_via.query}”` : ''),
            l.isbn ? [h('dt', {}, 'ISBN'), h('dd', {}, l.isbn)] : null,
            l.notes ? [h('dt', {}, 'Notes'), h('dd', { style: { whiteSpace: 'pre-wrap' } }, l.notes)] : null,
            h('dt', { title: 'Used to say whether the reading agents have been scored on this kind of source. Set by a person; never guessed.' }, 'Kind of source'),
            h('dd', {}, h('select', { class: 'inp', style: { padding: '1px 4px' }, onchange: e => act('leads.set_kind', { kind: e.target.value || null }) },
              h('option', { value: '' }, 'unknown'), ['database', 'blog', 'guidebook', 'forum', 'scan'].map(k => h('option', { value: k, selected: l.source_kind === k }, k)))),
            h('dt', {}, 'Id'), h('dd', { class: 'mono muted' }, l.id))));
    }
    side.append(addForms(!!site));
    side.scrollTop = keepSide === selId ? y : 0;      // the same row drawn again stays put; a new row starts at its top
    keepSide = selId;
  }
  let keepSide = null;

  // a site the app cannot read: the same three parts
  function drawSite(s) {
    side.append(h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'site the app cannot read'), h('h2', { style: { textTransform: 'none', letterSpacing: 0, fontSize: '19px' } }, s.site)),
      h('div', { class: 'pane-b' },
        ask('Look at this site yourself, then add what you find.',
          [['1.', 'Open or search the site with the buttons here.'], ['2.', 'For each useful page, add a link, a note or a file below.'], ['3.', 'There is nothing to approve here. The site stays listed so it is not forgotten.']],
          h('div', { class: 'row wrap' }, s.look.map(k => h('a', { class: 'btn-s', href: k.url, target: '_blank', rel: 'noopener noreferrer', style: { textDecoration: 'none' } }, k.label)))),
        h('div', { class: 'eyebrow side-sub' }, 'Details'),
        h('dl', { class: 'kv' },
          h('dt', {}, 'Why not read'), h('dd', {}, chip(WHY[s.why][0], s.why === 'blocked' ? 'blocked' : 'ask_first'), ' ', WHY[s.why][1]),
          h('dt', {}, 'Recorded'), h('dd', {}, s.detail),
          h('dt', {}, 'Known pages'), h('dd', {}, s.pages.length ? h('ul', { class: 'side-pages' }, s.pages.map(pg => h('li', {}, ext(pg.url, short(pg.title || pg.url, 60))))) : 'none'))));
  }

  function addForms(openAdd = false) {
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
      h('details', { class: 'box', open: openAdd || !selId },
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

  drawCenter(true); drawSide();
  const move = d => { const i = lastOrder.indexOf(selId); const id = lastOrder[Math.max(0, Math.min(lastOrder.length - 1, i + d))]; if (!id) return; select(id); center.querySelector('.lead.on')?.scrollIntoView({ block: 'nearest' }); };
  setKeys([
    [['j', 'k'], 'lead', e => move(e.key === 'j' ? 1 : -1)],
    ['a', 'approve', () => { const l = leads.find(x => x.id === selId); if (l?.permission.status === 'ask_first') side.querySelector('textarea')?.focus(); else act('leads.approve'); }],
    ['p', 'park', () => act('leads.park')],
    ['x', 'reject', () => act('leads.reject')],
  ]);
}

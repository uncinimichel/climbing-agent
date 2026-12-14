// Survey: leads grouped by kind. Approve, park or reject; add a link, book or note;
// attach a local file with a rights label. Nothing is captured until a human approves.
// Drawn in the shared frame (js/shell.js): the leads in the middle, what the picked one is
// beside it, the three answers (and the permission to write for an ask-first site) in the
// action bar. Adding a lead, attaching a file and running the survey are in the menu, each
// behind its own dialog. The filters are the tags.
import { call, upload } from '../api.js';
import { h, clear, chip, browserChip, domain, toast, ext, actorName, short, confirmDlg, about } from '../dom.js';
import { state, refresh, go, href, setQuery } from '../app.js';
import { frame, stepLink } from '../shell.js';
import { startStage } from '../runs.js';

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
  const activeKind = query.perm === 'unread' ? 'sites_by_hand' : query.perm ? 'permission_to_record' : query.kind === 'book_to_buy' ? 'books_to_buy' : 'leads_to_approve';
  const f = frame(main, { kind: activeKind, eyebrow: 'Survey', title: 'Leads' });
  const center = f.work;
  // both at once: neither needs the other
  const [listed, unread] = await Promise.all([call('leads.list', { research_id: rid }), call('leads.unread', { research_id: rid })]);
  let leads = listed.leads;
  let filter = { state: query.state || null, kind: query.kind || null, perm: query.perm || null, src: query.src || null, route: query.route || null };
  let selId = query.sel || null;
  const sync = (push) => setQuery({ state: filter.state, kind: filter.kind, perm: filter.perm, src: filter.src, route: filter.route, sel: selId }, { push });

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

  const WHY = { not_read: ['not read yet', 'Allowed, but not read for this place: the standard roster run leaves this database out.'],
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
  // a click on a row: mark it and show it beside; the list is not drawn again, so nothing moves
  function select(id, reveal = false) {
    if (id === selId) return;
    selId = id; sync(false);
    drawPicked(reveal);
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
    const cap = w => w[0].toUpperCase() + w.slice(1);
    f.setCount(leads.length ? { done: leads.length - counts.found, total: leads.length, unit: 'leads', word: 'decided' } : null);
    // the tags are the filters: one at a time, a second press on the same one shows all again
    const on = ['route', 'state', 'perm', 'kind', 'src'].find(k => filter[k]);
    const active = on ? `${on}:${filter[on]}` : null;
    f.setTags([{ id: null, label: 'All', n: leads.length },
      filter.route ? { id: `route:${filter.route}`, label: `Only route: ${routeName(filter.route)} ×` } : null,
      ...STATES.filter(s => counts[s]).map(s => ({ id: `state:${s}`, label: cap(s), n: counts[s] })),
      unread.sites.length ? { id: 'perm:unread', label: 'Read yourself', n: unread.sites.length } : null,
      { id: 'perm:ask_first', label: 'Ask first', n: leads.filter(l => l.permission.status === 'ask_first').length },
      ...KINDS.filter(([k]) => leads.some(l => l.kind === k) || filter.kind === k).map(([k, label]) => ({ id: `kind:${k}`, label, n: leads.filter(l => l.kind === k).length })),
      nSearch || filter.src ? { id: 'src:routesearch', label: 'From route search', n: nSearch } : null].filter(Boolean),
    active, id => {
      filter = { state: null, kind: null, perm: null, src: null, route: null };
      if (id && id !== active) { const at = id.indexOf(':'); filter[id.slice(0, at)] = id.slice(at + 1); }
      sync(true); center.scrollTop = 0; drawCenter();
    });
    const up = showSites ? unreadGroup() : null;
    if (up) center.append(up);
    if (filter.perm === 'unread') { center.append(foot()); center.scrollTop = y; drawPicked(reveal); return; }
    for (const [kind, label] of KINDS) {
      const ls = vis.filter(l => l.kind === kind);
      if (!ls.length) continue;
      center.append(h('div', { class: 'lead-group' },
        h('div', { class: 'lg-h' }, h('h2', {}, label), h('span', { class: 'c' }, String(ls.length))),
        tied(ls) ? subgroups(ls).map(routeBlock) : ls.map(leadRow)));
    }
    if (!vis.length) center.append(h('div', { class: 'empty' }, h('b', {}, 'No leads match this filter.'), 'Pick another filter above, or add a lead from the ⋯ menu.'));
    center.append(foot());
    center.scrollTop = y;        // drawn again after a decision: stay where the reader was
    drawPicked(reveal);
  }
  const foot = () => h('div', { class: 'fr-list-foot' },
    about('leads', 'Nothing is captured until a person approves the lead. Default databases come pre-approved; ask-first sites stay parked until you record the permission. Keys: a approves, s parks (it was p), x rejects.'));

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
    drawCenter();
  }

  let busy = false;
  async function act(name, extra = {}) {
    const l = leads.find(x => x.id === selId);
    if (!l || busy) return;
    busy = true; f.setBusy(true);
    try {
      await call(name, { research_id: rid, lead_id: l.id, ...extra });
      toast(`${{ 'leads.approve': 'Approved', 'leads.park': 'Parked', 'leads.reject': 'Rejected', 'leads.set_kind': 'Kind of source saved' }[name]}: ${l.title}`);
      leads = (await call('leads.list', { research_id: rid })).leads;
      refresh();   // the strip and the left list catch up behind; the next item does not wait for them
    } catch (e) { toast(e.message, true); }
    busy = false; drawCenter();
  }

  const dl = (...rows) => h('dl', { class: 'kv' }, rows.filter(Boolean).map(([k, ...v]) => [h('dt', {}, k), h('dd', {}, v)]));
  const head = (eyebrow, title, url) => [h('div', { class: 'eyebrow' }, eyebrow), h('p', { class: 'fr-what' }, h('b', {}, title)),
    url ? h('p', { class: 'side-url' }, ext(url, short(url, 64))) : null];

  // beside: what the picked lead is. Looking only; the answers are in the action bar.
  function besideLead(l) {
    const open = OPEN.has(l.state);
    return h('div', { class: 'fr-b' }, head(l.kind.replace(/_/g, ' '), l.title, l.url),
      open ? [h('h2', {}, 'What each answer does'), h('ul', {},
        h('li', {}, h('b', {}, 'Approve: '), l.url ? 'the page is fetched at Capture and its facts are read.' : 'it is kept as a source for this place.'),
        h('li', {}, h('b', {}, 'Park: '), 'kept in the list, nothing is fetched. Decide later.'),
        h('li', {}, h('b', {}, 'Reject: '), 'never fetched, and left out of the count.'))] : null,
      h('h2', {}, 'Details'),
      dl(['Permission', chip(PERM_LABEL[l.permission.status], l.permission.status), ' ', l.permission.basis || ''],
        l.permission.contact ? ['Contact', l.permission.contact] : null,
        ['Rights', (l.rights || 'not labelled').replace(/_/g, ' ')],
        ['State', chip(l.state, 's-' + l.state), l.state_reason ? ` ${l.state_reason}` : ''],
        ['Language', l.language || '—'],
        l.needs_browser ? ['Pages', browserChip(l.needs_browser_reason), ' ', l.needs_browser_reason || ''] : null,
        l.route ? ['Found for route', routeName(l.route), l.found_via?.query ? h('div', { class: 'muted' }, `Query: “${l.found_via.query}”`) : null] : null,
        ['Found by', actorName(l.found_by), l.found_via?.query ? ` · “${l.found_via.query}”` : ''],
        l.isbn ? ['ISBN', l.isbn] : null,
        l.notes ? ['Notes', h('span', { style: { whiteSpace: 'pre-wrap' } }, l.notes)] : null,
        ['Kind of source', l.source_kind || 'unknown', h('div', { class: 'muted' }, 'Set by a person, never guessed. Change it from the ⋯ menu.')]),
      h('details', { class: 'fr-more' }, h('summary', { class: 'muted' }, 'Where this came from'),
        dl(['Id', h('span', { class: 'mono' }, l.id)], l.found_in_run ? ['Found in run', h('span', { class: 'mono' }, l.found_in_run)] : null)));
  }

  // a site the app cannot read
  function besideSite(s) {
    return h('div', { class: 'fr-b' }, head('site the app cannot read', s.site),
      h('h2', {}, 'What to do'),
      h('ul', {}, h('li', {}, 'Open or search the site with the links here.'), h('li', {}, 'For each useful page, add a link, a note or a file.'),
        h('li', {}, 'There is nothing to approve here. The site stays listed so it is not forgotten.')),
      h('p', { class: 'row wrap' }, s.look.map(k => h('a', { class: 'btn-s', href: k.url, target: '_blank', rel: 'noopener noreferrer', style: { textDecoration: 'none' } }, k.label))),
      h('h2', {}, 'Details'),
      dl(['Why not read', chip(WHY[s.why][0], s.why === 'blocked' ? 'blocked' : 'ask_first'), ' ', WHY[s.why][1]],
        ['Recorded', s.detail],
        ['Known pages', s.pages.length ? h('ul', { class: 'side-pages' }, s.pages.map(pg => h('li', {}, ext(pg.url, short(pg.title || pg.url, 60))))) : 'none']));
  }

  // The mark, the panel beside, the question, the action bar and the menu follow the picked row.
  function drawPicked(reveal = false) {
    center.querySelectorAll('.lead.on').forEach(e => e.classList.remove('on'));
    const row = selId ? center.querySelector(`.lead[data-id="${CSS.escape(selId)}"]`) : null;
    if (row) { row.classList.add('on'); if (reveal) row.scrollIntoView({ block: 'nearest' }); }
    const site = selSite();
    const l = site ? null : leads.find(x => x.id === selId);
    const i = lastOrder.indexOf(selId);
    const before = stepLink(rid, activeKind, -1), after = stepLink(rid, activeKind, 1);
    f.setNav({
      pos: lastOrder.length && i >= 0 ? `${i + 1} / ${lastOrder.length}` : '',
      prev: i > 0 ? () => select(lastOrder[i - 1], true) : null,
      next: i >= 0 && i < lastOrder.length - 1 ? () => select(lastOrder[i + 1], true) : null,
      prevStep: before && { name: before.name, go: () => go(before.hash) },
      nextStep: after && { name: after.name, go: () => go(after.hash) },
    });
    f.setMenu([
      { label: 'Add a link, book or note…', fn: addLead },
      { label: 'Attach a file (photo, PDF, sketch)…', fn: attachFile },
      l && OPEN.has(l.state) ? { label: 'Approve with another rights label…', fn: () => approveWithRights(l) } : null,
      l ? { label: 'Set the kind of source…', fn: () => setKind(l) } : null,
      { label: 'Run the survey…', fn: () => startStage(rid, 'survey.run', { onDone: () => go(href(rid, 'leads')) }) },
      { label: 'Build the route list from the databases…', fn: () => startStage(rid, 'roster.build', { onDone: () => go(href(rid, 'roster')) }) },
      { label: 'Label the sites: good or junk', fn: () => go(href(rid, 'sitelabels')) },
    ]);
    permEl = null;
    if (site) {
      f.setAsk(site.why === 'not_read' ? 'You have permission for this site, but the app has not read it for this place: it is not in the standard roster run. Look at it yourself, then add what you find.'
        : site.why === 'blocked' ? 'The app may not read this site. Look at it yourself, then add what you find.'
          : 'The site refused the app. Look at it yourself, then add what you find.');
      f.setBeside(besideSite(site), selId);
      f.setActions([{ label: 'Add what you found…', key: 'a', hint: 'add a lead', tone: 'primary', fn: addLead }]);
      return;
    }
    if (!l) {
      f.setAsk('Nothing is picked.');
      f.setBeside(h('div', { class: 'fr-b' }, h('p', { class: 'muted' }, 'Pick a lead in the list, or add one from the ⋯ menu.')), null);
      f.setActions([{ label: 'Add a link, book or note…', fn: addLead }]);
      return;
    }
    f.setBeside(besideLead(l), selId);
    if (!OPEN.has(l.state)) {
      f.setAsk(`This lead is ${l.state}. Nothing is asked of you.`);
      f.setActions([], 'Only the capture stage changes it now.');
      return;
    }
    const book = l.kind === 'book_to_buy' || l.kind === 'book_owned';
    f.setAsk(l.state === 'found' ? (book ? 'Is this book worth using for this place?' : l.url ? 'Should the app read this page?' : 'Should this be used?')
      : l.state === 'approved' ? 'Approved. Nothing more is needed; park or reject it only if you changed your mind.' : 'Parked. Decide when you are ready.');
    const askFirst = l.permission.status === 'ask_first';
    if (askFirst) permEl = h('input', { class: 'inp', placeholder: 'This site asks first. Write the permission you received: who said yes, when, on what terms', 'aria-label': 'Permission received' });
    f.setActions([
      { label: 'Approve', key: 'a', hint: 'approve', tone: 'primary', fn: () => approve(l) },
      { label: 'Park', key: 's', hint: 'park', fn: () => act('leads.park') },
      { label: 'Reject', key: 'x', hint: 'reject', tone: 'danger', fn: () => act('leads.reject') },
    ], permEl ? h('div', { class: 'fr-act-form' }, permEl) : null);
  }
  let permEl = null;
  // An ask-first site is approved only with the permission a person wrote: nothing is sent without it.
  function approve(l, rights = null) {
    const perm = permEl ? permEl.value.trim() : '';
    if (l.permission.status === 'ask_first' && !perm) { toast('This site asks first: write the permission you received, then approve.', true); permEl?.focus(); return; }
    act('leads.approve', { ...(perm ? { permission: perm } : {}), ...(rights ? { rights } : {}) });
  }
  async function approveWithRights(l) {
    if (l.permission.status === 'ask_first' && !(permEl && permEl.value.trim())) { toast('This site asks first: write the permission you received, then approve.', true); permEl?.focus(); return; }
    const sel = h('select', { class: 'inp', 'aria-label': 'Rights label' }, h('option', { value: '' }, 'Pick a rights label…'), RIGHTS.map(([v, t]) => h('option', { value: v }, t)));
    const ok = await confirmDlg(`Approve “${short(l.title, 60)}” with another rights label`, h('div', { class: 'form' },
      h('p', {}, h('b', {}, l.title)), h('p', { class: 'muted' }, `Now: ${(l.rights || 'not labelled').replace(/_/g, ' ')}.`), h('label', { class: 'field' }, 'Rights label', sel)), 'Approve', { ready: () => !!sel.value });
    if (ok) approve(l, sel.value);
  }
  async function setKind(l) {
    const sel = h('select', { class: 'inp', 'aria-label': 'Kind of source' }, h('option', { value: '' }, 'unknown'), ['database', 'blog', 'guidebook', 'forum', 'scan'].map(k => h('option', { value: k, selected: l.source_kind === k }, k)));
    const ok = await confirmDlg(`Kind of source of “${short(l.title, 60)}”`, h('div', { class: 'form' }, h('p', {}, h('b', {}, l.title)),
      h('p', { class: 'muted' }, 'Used to say whether the reading agents have been scored on this kind of source. Set by a person; never guessed.'),
      h('label', { class: 'field' }, 'Kind of source', sel)), 'Save');
    if (ok && (sel.value || null) !== (l.source_kind || null)) act('leads.set_kind', { kind: sel.value || null });
  }

  // The two forms open in a dialog from the menu. What was typed stays until it is saved, so a
  // refused save (or a dialog closed by mistake) loses nothing.
  let addForm = null, fileForm = null;
  async function reloadTo(r) {
    leads = (await call('leads.list', { research_id: rid })).leads;
    if (r.lead) { selId = r.lead.id; filter = { state: null, kind: null, perm: null, src: null, route: null }; sync(false); }
    await refresh(); drawCenter(true);
  }
  async function addLead() {
    if (!addForm) {
      const kind = h('select', {}, [['website', 'Link to a website'], ['social', 'Social post'], ['database', 'Database'], ['book_owned', 'Book I own'], ['book_to_buy', 'Book to buy'], ['note', 'Note']].map(([v, t]) => h('option', { value: v }, t)));
      const title = h('input', { placeholder: 'Title' }), url = h('input', { placeholder: 'https://…' });
      const lang = h('input', { placeholder: (state.brief?.languages || []).join(', '), maxlength: 3, style: { width: '70px' } });
      const rights = h('select', {}, h('option', { value: '' }, 'rights (optional)'), RIGHTS.map(([v, t]) => h('option', { value: v }, t)));
      const isbn = h('input', { placeholder: 'ISBN (books)' }), notes = h('textarea', { placeholder: 'Notes (a note needs this)' });
      const err = h('p', { class: 'fr-dlg-err', role: 'alert', hidden: true });
      addForm = { kind, title, url, lang, rights, isbn, notes, err, body: h('div', { class: 'form' }, err, h('label', { class: 'field' }, 'Kind', kind), h('label', { class: 'field' }, 'Title', title),
        h('label', { class: 'field' }, 'Address', url), h('div', { class: 'two' }, h('label', { class: 'field' }, 'Language', lang), h('label', { class: 'field' }, 'Rights', rights)),
        h('label', { class: 'field' }, 'ISBN', isbn), h('label', { class: 'field' }, 'Notes', notes)) };
    }
    const a = addForm;
    for (;;) {
      if (!await confirmDlg('Add a link, book or note', a.body, 'Add lead')) return;
      const p = { research_id: rid, kind: a.kind.value, title: a.title.value.trim() };
      if (a.url.value.trim()) p.url = a.url.value.trim();
      if (a.lang.value.trim()) p.language = a.lang.value.trim().toLowerCase();
      if (a.rights.value) p.rights = a.rights.value;
      if (a.isbn.value.trim()) p.isbn = a.isbn.value.trim();
      if (a.notes.value.trim()) p.notes = a.notes.value.trim();
      try {
        const r = await call('leads.add', p);
        toast(r.outcome === 'new' ? `Added: ${p.title}` : `Already listed (${r.outcome})`);
        addForm = null;
        await reloadTo(r);
        return;
      } catch (e) { a.err.textContent = e.message; a.err.hidden = false; }
    }
  }
  async function attachFile() {
    if (!fileForm) {
      const ffile = h('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp,application/pdf' }), ftitle = h('input', { placeholder: 'Title' });
      const frights = h('select', {}, h('option', { value: '' }, 'choose the rights…'), RIGHTS.map(([v, t]) => h('option', { value: v }, t)));
      const ftype = h('select', {}, h('option', { value: '' }, 'type from the file'), ['pdf', 'photo', 'sketch'].map(v => h('option', { value: v }, v)));
      ffile.addEventListener('change', () => { if (!ftitle.value && ffile.files[0]) ftitle.value = ffile.files[0].name.replace(/\.[^.]+$/, ''); });
      const err = h('p', { class: 'fr-dlg-err', role: 'alert', hidden: true });
      fileForm = { ffile, ftitle, frights, ftype, err, body: h('div', { class: 'form' }, err,
        h('p', { class: 'muted', style: { margin: 0, fontSize: '12px' } }, 'A JPEG, PNG or WebP photo, or a PDF, up to 30 MB. It is stored privately as a capture with the rights label you choose; there is no default.'),
        h('label', { class: 'field' }, 'File', ffile), h('label', { class: 'field' }, 'Title', ftitle),
        h('div', { class: 'two' }, h('label', { class: 'field' }, 'Rights', frights), h('label', { class: 'field' }, 'Input type', ftype))) };
    }
    const a = fileForm;
    const say = m => { a.err.textContent = m; a.err.hidden = false; };
    for (;;) {
      // the rights label decides whether the file may ever be published: no file goes without one
      if (!await confirmDlg('Attach a file', a.body, 'Attach file', { ready: () => !!a.ffile.files[0] && !!a.frights.value })) return;
      const file = a.ffile.files[0];
      if (!file) { say('Choose a file first.'); continue; }
      if (!a.frights.value) { say('Choose a rights label: it decides whether the file may ever be published.'); continue; }
      if (file.size > 30 * 1024 * 1024) { say('That file is larger than 30 MB.'); continue; }
      try {
        const name = a.ftitle.value.trim() || file.name;
        const r = await upload({ research_id: rid, title: name, rights: a.frights.value, input_type: a.ftype.value }, file);
        toast(r.outcome === 'new' ? `Attached: ${name} (text: ${r.text_status})` : 'That file is already attached');
        fileForm = null;
        await reloadTo(r);
        return;
      } catch (e) { say(e.message); }
    }
  }

  drawCenter(true);
}

// Starting a stage from the browser. First a plan (what it will do, what it costs, whether the
// agent behind it has passed its eval gate), then an explicit confirm; an ungated run needs a
// second, separate tick. While it runs the API holds the request open; the run card polls the
// research status so you can see the run appear and its files grow.
import { call, dataChanged } from './api.js';
import { h, clear, toast, confirmDlg, fmtVal, short } from './dom.js';

const RUN_KEY = 'rd-running';
// what the stage says it is doing now (research.status "now"): one plain line, with "part 2 of 5" when it counts
const nowLine = (st, stage) => { const n = st?.now?.[stage]; if (!n) return null;
  return h('div', { class: 'rc-now', dataset: { runNow: stage } }, h('b', {}, n.step), n.total ? ` · part ${Math.min(n.total, (n.done || 0) + 1)} of ${n.total}` : '', n.detail ? h('span', { class: 'muted' }, ` · ${n.detail}`) : ''); };
const saveRun = r => { try { r ? localStorage.setItem(RUN_KEY, JSON.stringify(r)) : localStorage.removeItem(RUN_KEY); } catch { /* private mode */ } };
const loadRun = () => { try { return JSON.parse(localStorage.getItem(RUN_KEY) || 'null'); } catch { return null; } };
const serverTime = ts => Date.parse(String(ts || '').replace(/([+-]\d\d)(\d\d)$/, '$1:$2'));

// the two search backends side by side: the agent's own web search (no paid quota) and the
// paid search service (its quota is shared with another project, which keeps a reserve)
export function backendCosts(pl, chosen, onPick) {
  const c = pl.costs || {};
  const a = c.agent || {}, s = c.serpapi || {}, q = s.quota || pl.quota || {};
  // with onPick the two boxes are a choice; without it they only inform, and must not look like buttons
  const opt = (id, title, rows) => h(onPick ? 'label' : 'div', { class: 'bk' + (onPick ? '' : ' info') + (onPick && chosen === id ? ' on' : '') },
    h('span', { class: 'row' }, onPick ? h('input', { type: 'radio', name: 'backend', value: id, checked: chosen === id, onchange: () => onPick(id) }) : null, h('b', {}, title),
      id === 'agent' ? h('span', { class: 'chip allowed' }, 'default') : null),
    h('dl', { class: 'kv bk-kv' }, rows.map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)])));
  return h('div', { class: 'bk-pair' },
    opt('agent', 'Agent web search', [['Agent calls', `${a.agent_calls ?? pl.searches}`], ['Paid searches', '0'],
      ['Per run', `at most ${a.per_run_cap ?? '?'}${a.runs != null ? `, so ${a.runs} runs` : ''}`], ['Note', a.note || '']]),
    opt('serpapi', 'Search service (paid quota)', [['Searches', `${s.searches ?? pl.searches}`],
      ['Quota left', q.left != null ? `${q.left}` : (pl.quota_error ? `could not be read: ${pl.quota_error}` : pl.backend === 'serpapi' ? 'not available' : onPick ? 'shown when you pick this box' : 'shown in the start dialog when you pick it')],
      ['Reserve', q.reserve != null ? `${q.reserve} kept for the other project` : '—'],
      ['Per day', q.daily_limit != null ? `${q.daily_limit} (${q.spent_today ?? 0} spent today)${s.days != null ? `, so ${s.days} days` : ''}` : '—']]));
}

export const RUNNABLE = [
  { action: 'survey.run', stage: 'survey', label: 'Survey', line: 'Find leads: web and social searches in each language, judged by the survey agent.' },
  { action: 'roster.build', stage: 'roster', label: 'Roster', line: 'List every known crag and route from the climbing databases. No model.' },
  { action: 'capture.run', stage: 'capture', label: 'Capture', line: 'Fetch approved leads (and, if you say so, run the name searches). Stored privately, verbatim.' },
  { action: 'extract.run', stage: 'extract', label: 'Extract', line: 'Read each captured page into native records, every value with its quote.' },
  { action: 'match.run', stage: 'match', label: 'Match', line: 'Group records from different sources that are the same route; you confirm.' },
  { action: 'normalise.run', stage: 'normalise', label: 'Normalise', line: 'Write drafts: metres, one grade ladder, an English reading aid beside the original.' },
];
const STATUS_KEY = { survey: 'survey', roster: 'roster', capture: 'capture', extract: 'extract', match: 'match', normalise: 'draft' };

let running = null; // one run at a time from this tab

export function gateLine(g) {
  return h('div', { class: 'gl ' + (g.open ? 'open' : 'closed') }, h('b', {}, `${g.agent} agent`),
    g.open ? ' passed its eval' : ` has not passed its eval: ${g.reason}`);
}

export async function startStage(rid, action, { onDone } = {}) {
  if (running) { toast(`${running.label} is still running; wait for it to finish.`, true); return; }
  const meta = RUNNABLE.find(r => r.action === action);
  let plan;
  try { plan = await call('web.stage_plan', { research_id: rid, stage: action }); } catch (e) { toast(e.message, true); return; }
  const confirm = h('input', { type: 'checkbox', class: 'cb' });
  const ungated = h('input', { type: 'checkbox', class: 'cb' });
  const search = h('input', { type: 'checkbox', class: 'cb' });
  let backend = 'agent';
  // the site crawl limits: how far capture goes on each site a lead belongs to
  const num = (v, min, max) => h('input', { type: 'number', class: 'inp', value: v, min, max, style: { width: '84px' } });
  const sitePages = num(500, 1, 5000), siteDepth = num(2, 0, 6), siteSearches = num(500, 0, 5000), maxFetches = num(500, 0, 2000);
  const bkSlot = h('div', {});
  // picking the paid service reads its quota, so the choice is made on numbers
  const drawBk = () => clear(bkSlot).append(backendCosts(plan.plan, backend, async id => { backend = id; drawBk();
    if (id === 'serpapi' && plan.plan.backend !== 'serpapi' && !plan.plan.quota_error) {
      try { plan.plan = await call('capture.plan', { research_id: rid, backend: 'serpapi' }); } catch (e) { plan.plan = { ...plan.plan, quota_error: e.message }; }
      if (backend === 'serpapi') drawBk();
    } }));
  const nothing = plan.todo === 0;
  // roster: which databases are read. Three always; UKClimbing and theCrag only when ticked, and only once their lead is approved.
  const EXTRA_DB = [['ukc', 'UKClimbing', 'ukclimbing.com'], ['thecrag', 'theCrag', 'thecrag.com']];
  const extra = [];
  if (action === 'roster.build') {
    const leads = await call('leads.list', { research_id: rid }).then(r => r.leads).catch(() => []);
    for (const [id, label, site] of EXTRA_DB) {
      const lead = leads.find(l => l.default_database && (l.url || '').includes(site));
      const ok = lead?.state === 'approved';
      extra.push({ id, label, ok, box: h('input', { type: 'checkbox', class: 'cb', checked: ok, disabled: !ok, dataset: { rosterSource: id } }) });
    }
  }
  const body = h('div', { class: 'runplan' },
    h('p', { class: 'rp-does' }, plan.does),
    h('div', { class: 'eyebrow' }, 'What it costs'),
    h('ul', { class: 'rp-cost' }, plan.cost.map(c => h('li', {}, c))),
    h('div', { class: 'eyebrow' }, 'Eval gate'),
    plan.gates.length ? h('div', { class: 'rp-gates' }, plan.gates.map(gateLine)) : h('p', { class: 'muted', style: { margin: '2px 0 8px' } }, 'No agent behind this stage, so no gate.'),
    nothing ? h('div', { class: 'okbox' }, 'Nothing is waiting for this stage. Starting it would do nothing.') : null,
    action === 'roster.build' ? [h('div', { class: 'eyebrow' }, 'Databases it reads'),
      h('p', { class: 'muted', style: { margin: '2px 0 6px', fontSize: '12.5px' } }, 'Always: Camptocamp, OpenStreetMap, OpenBeta, and the routes already curated inside the circle.'),
      extra.map(x => h('label', { class: 'rp-tick' }, x.box, h('span', {}, h('b', {}, `Also read ${x.label}. `),
        x.ok ? 'Its lead is approved. It is read in a browser, slowly: at most 5 crags and 40 pages in one run.' : 'Not possible yet: approve its lead on the Leads screen first.')))] : null,
    action === 'capture.run' && plan.plan?.searches ? [h('div', { class: 'eyebrow' }, `Name searches · ${plan.plan.searches} waiting`), bkSlot,
      h('label', { class: 'rp-tick' }, search, h('span', {}, `Also run the name searches now, with the backend chosen above (the queue pauses at its limit).`))] : null,
    action === 'capture.run' ? [h('div', { class: 'eyebrow' }, 'Site crawl limits'),
      h('p', { class: 'muted', style: { margin: '2px 0 6px', fontSize: '12.5px' } }, 'From each approved lead, code looks for that site\'s other pages about this research\'s crags and routes. Database sites are not crawled.'),
      h('div', { class: 'row wrap', style: { gap: '14px', marginBottom: '8px' } },
        h('label', {}, 'Pages per site ', sitePages), h('label', {}, 'Link steps ', siteDepth), h('label', { title: 'Most requests in this run, over all sites; the next run carries on' }, 'Fetches this run ', maxFetches),
        h('label', { title: 'Used only when the name searches are on and a site\'s own page list gives nothing' }, 'Site searches ', siteSearches)),
      h('p', { class: 'muted', style: { margin: '0 0 8px', fontSize: '11.5px' } }, 'Set pages per site to 1 to fetch only the lead pages themselves.')] : null,
    h('label', { class: 'rp-tick' }, confirm, h('span', {}, h('b', {}, 'I confirm: '), `start ${meta.label.toLowerCase()} now, from this computer.`)),
    plan.needs_ungated ? h('label', { class: 'rp-tick warn' }, ungated, h('span', {}, h('b', {}, 'Run ungated. '),
      'The agent has not passed its eval. Everything it writes is stamped “ungated”; review shows it and publishing needs a second acceptance.')) : null);
  if (action === 'capture.run' && plan.plan) drawBk();
  const ok = await confirmDlg(`Start ${meta.label}?`, body, `Start ${meta.label.toLowerCase()}`,
    { wide: true, ready: () => !nothing && confirm.checked && (!plan.needs_ungated || ungated.checked) });
  if (!ok) return;
  const params = { research_id: rid };
  if (plan.needs_ungated) params.ungated = true;
  if (action === 'roster.build') { const srcs = extra.filter(x => x.ok && x.box.checked).map(x => x.id); if (srcs.length) params.sources = srcs; }
  if (action === 'capture.run') {
    params.search = search.checked; if (search.checked) params.backend = backend;
    const int = (el, d, min, max) => { const n = parseInt(el.value, 10); return Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : d; };
    params.site_pages = int(sitePages, 500, 1, 5000); params.site_depth = int(siteDepth, 2, 0, 6);
    params.max_site_searches = int(siteSearches, 500, 0, 5000); params.max_fetches = int(maxFetches, 500, 0, 2000);
  }
  run(rid, meta, params, onDone);
}

// Start a stage whose confirmation was already given on the screen that calls this (the
// new-research screen: its Start button says what starts, and carries the ungated tick).
export function runStage(rid, action, params = {}, onDone) {
  if (running) { toast(`${running.label} is still running; wait for it to finish.`, true); return; }
  run(rid, RUNNABLE.find(r => r.action === action), { research_id: rid, ...params }, onDone);
}

async function run(rid, meta, params, onDone) {
  const card = runCard();
  const t0 = Date.now();
  running = { label: meta.label };
  const before = await call('research.status', { research_id: rid }).catch(() => null);
  const runsBefore = new Set(before?.runs?.[meta.stage] || []);
  saveRun({ rid, action: meta.action, ungated: !!params.ungated, t0, runsBefore: [...runsBefore] });
  let done = false, result = null, error = null;
  const p = call(meta.action, params).then(r => { result = r; }).catch(e => { error = e; }).finally(() => { done = true; });
  const draw = (st) => {
    const secs = Math.round((Date.now() - t0) / 1000);
    const newRuns = (st?.runs?.[meta.stage] || []).filter(r => !runsBefore.has(r));
    const s = st?.stages?.[STATUS_KEY[meta.stage]] || {};
    clear(card).append(
      h('div', { class: 'rc-h' }, h('span', { class: 'rc-bar' + (done ? (error ? ' err' : ' ok') : '') }, h('i')), h('b', {}, `${meta.label}${params.ungated ? ' (ungated)' : ''}`),
        h('span', { class: 'muted' }, done ? (error ? 'failed' : 'finished') : 'running', ` · ${secs}s`)),
      h('div', { class: 'rc-b mono' }, newRuns.length ? `run ${newRuns.join(', ')}` : 'waiting for the run to start…',
        s.files != null ? ` · ${s.files} files` : s.leads != null ? ` · ${s.leads} leads` : s.routes != null ? ` · ${s.routes} routes` : ''),
      done ? null : nowLine(st, meta.stage),
      done ? h('div', { class: 'rc-r' }, error ? error.message : short(summary(result), 240)) : null,
      done ? h('button', { class: 'btn small', onclick: () => card.remove() }, 'Close') : null);
  };
  draw(before);
  while (!done) {
    await new Promise(r => setTimeout(r, 1500));
    draw(await call('research.status', { research_id: rid }).catch(() => null));
  }
  await p;
  draw(await call('research.status', { research_id: rid }).catch(() => null));
  running = null;
  saveRun(null);
  if (error) toast(`${meta.label} failed: ${error.message}`, true); else toast(`${meta.label} finished`);
  onDone && onDone(result);
}

function summary(r) {
  if (!r) return '';
  const skip = new Set(['research_id', 'records', 'drafts', 'lineage', 'params']);
  return Object.entries(r).filter(([k, v]) => !skip.has(k) && v != null && typeof v !== 'object').map(([k, v]) => `${k.replace(/_/g, ' ')}: ${fmtVal(v)}`).join(' · ')
    + (Array.isArray(r.drafts) ? ` · ${r.drafts.length} drafts` : '') + (Array.isArray(r.records) ? ` · ${r.records.length} records` : '');
}

function runCard() {
  let box = document.getElementById('runcards');
  if (!box) { box = h('div', { id: 'runcards', class: 'runcards', 'aria-live': 'polite' }); document.body.append(box); }
  const c = h('div', { class: 'runcard' });
  box.append(c);
  return c;
}

// the panel on the home screen: every startable stage, its gate, one start button each
export async function stagePanel(rid, onDone) {
  const g = await call('web.gates').catch(() => null);
  return h('div', { class: 'stagepanel' }, RUNNABLE.map(r => {
    const ags = g?.stages?.[r.action] || [];
    const closed = ags.filter(a => !g.agents[a]?.open);
    return h('div', { class: 'sp-row' },
      h('div', {}, h('b', {}, r.label), h('div', { class: 'muted' }, r.line),
        h('div', { class: 'sp-gate' }, ags.length ? (closed.length ? h('span', { class: 'chip gate' }, `${closed.join(', ')}: not passed · ungated`) : h('span', { class: 'chip allowed' }, `${ags.join(', ')}: passed`)) : h('span', { class: 'chip' }, 'no agent'))),
      h('button', { class: 'btn small', onclick: () => startStage(rid, r.action, { onDone }) }, 'Start…'));
  }));
}

export function startButton(rid, action, label, onDone) {
  return h('button', { class: 'btn small', onclick: () => startStage(rid, action, { onDone }) }, label);
}

// after a reload: the request that started the run is gone, but the run goes on in the API.
// Poll the action log until that start has finished.
export async function resumeRuns() {
  const r = loadRun();
  if (!r || running) return;
  const meta = RUNNABLE.find(x => x.action === r.action);
  if (!meta || Date.now() - r.t0 > 12 * 3600e3) { saveRun(null); return; }
  running = { label: meta.label };
  dataChanged('start');    // a run seen again after a reload: the counts are read again until it ends
  const card = runCard();
  const draw = (st, fin) => {
    const secs = Math.round((Date.now() - r.t0) / 1000);
    const newRuns = (st?.runs?.[meta.stage] || []).filter(x => !r.runsBefore.includes(x));
    const s = st?.stages?.[STATUS_KEY[meta.stage]] || {};
    clear(card).append(
      h('div', { class: 'rc-h' }, h('span', { class: 'rc-bar' + (fin ? (fin.outcome !== 'ok' ? ' err' : ' ok') : '') }, h('i')), h('b', {}, `${meta.label}${r.ungated ? ' (ungated)' : ''}`),
        h('span', { class: 'muted' }, fin ? (fin.outcome !== 'ok' ? 'failed' : 'finished') : 'running', ` · ${secs}s`)),
      h('div', { class: 'rc-b mono' }, newRuns.length ? `run ${newRuns.join(', ')}` : 'waiting for the run to start…',
        s.files != null ? ` · ${s.files} files` : s.leads != null ? ` · ${s.leads} leads` : ''),
      fin ? null : nowLine(st, meta.stage),
      h('div', { class: 'rc-r muted' }, 'Picked up again after the page was reloaded: progress comes from the research status and the action log.'),
      fin?.error ? h('div', { class: 'rc-r' }, short(fin.error, 240)) : null,
      fin ? h('button', { class: 'btn small', onclick: () => card.remove() }, 'Close') : null);
  };
  for (;;) {
    const [st, sr] = await Promise.all([call('research.status', { research_id: r.rid }).catch(() => null),
      call('web.stage_runs', { research_id: r.rid }).catch(() => null)]);
    const fin = (sr?.finished || []).find(e => e.action === r.action && serverTime(e.at) >= r.t0 - 120e3);
    draw(st, fin);
    if (fin) { saveRun(null); running = null; dataChanged('end'); toast(`${meta.label} ${fin.outcome === 'ok' ? 'finished' : 'failed'}`, fin.outcome !== 'ok'); return; }
    await new Promise(res => setTimeout(res, 2000));
  }
}

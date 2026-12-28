// The browser door: every call acts as the human the API is running for. The reviewer's
// name (typed once, kept in this browser) goes in X-Research-User; it sets only the name,
// never the kind of actor.
import { cloud, authHeaders, signedOut, renew } from './cloud.js';   // on the server: waits here until signed in and awake
export const USER_KEY = 'rd-user';
export function userName() { try { return localStorage.getItem(USER_KEY) || ''; } catch { return ''; } }
export function setUserName(n) { try { localStorage.setItem(USER_KEY, n); } catch { /* private mode */ } }
export const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9 ._'-]{0,39}$/;
// The human key (research/humankey.py): when the owner has set one, a request counts as a
// person only with it. Asked for once, kept for this tab only (sessionStorage).
const KEY = 'rd-human-key';
const humanKey = () => { try { return sessionStorage.getItem(KEY) || ''; } catch { return ''; } };
const userHeaders = () => { const n = userName(), k = humanKey();
  return { ...(n && NAME_RE.test(n) ? { 'x-research-user': n } : {}), ...(k ? { 'x-research-key': k } : {}), ...authHeaders() }; };
function askKey() {
  const k = window.prompt('This action is for a person only, and a human key is set.\nType your passphrase (kept for this tab only):');
  if (!k) return false;
  try { sessionStorage.setItem(KEY, k); } catch { /* private mode */ }
  return true;
}

// the login's pass ran out: get the next one and send once more (a refused call did nothing)
async function sent(send) {
  const r = await send();
  return cloud && r.status === 401 && await renew() ? send() : r;
}

async function body(r, name) {
  let b = null;
  try { b = await r.json(); } catch { /* empty */ }
  if (cloud && r.status === 401) { signedOut(); throw new Error('You are signed out: sign in again.'); }
  if (cloud && r.status >= 502) throw new Error('The server is asleep or starting. Reload the page to wake it.');
  if (!r.ok) {
    const d = b && b.detail;
    throw new Error(typeof d === 'string' ? d : Array.isArray(d) ? d.map(x => `${(x.loc || []).slice(-1)[0]}: ${x.msg}`).join('; ') : `${name} failed (${r.status})`);
  }
  return b;
}

// Actions that only read (each checked with a store that refuses writes, 2026-12-11). Any
// other call may change data, so the shell's counts are out of date until read again
// (app.js). An action missing here only costs a reload, never a wrong count.
const READS = new Set(['research.list', 'research.status', 'brief.get', 'brief.lookup', 'inbox.list', 'inbox.counts', 'inbox.stamp',
  'web.overview', 'web.gates', 'web.drafts', 'web.records', 'web.audit', 'web.published_map', 'web.published', 'web.capture',
  'web.pictures', 'web.picture', 'web.rules', 'web.system', 'web.stage_plan', 'web.usage', 'models.status', 'web.stage_runs', 'web.geocode', 'roster.get', 'roster.databases', 'roster.outside',
  'leads.list', 'leads.unread', 'names.list', 'routesearch.list', 'routesearch.get', 'routesearch.plan', 'sitelabels.list',
  'match.list', 'review.get', 'web.route_pictures', 'web.pictures_to_place', 'web.page_pictures', 'verify.get', 'capture.plan', 'capture.status', 'lineage.trace', 'training.overview', 'training.agent',
  'training.facts_list', 'training.pages_list', 'training.grades_list', 'training.prose_list', 'disputes.list', 'disputes.picture', 'vocabulary.list',
  'changes.list', 'corrections.list', 'debug.calls', 'debug.call', 'debug.log', 'supervisor.get', 'supervisor.list']);
// writes its own chat and nothing a screen counts
const OWN_FILES = new Set(['supervisor.ask']);
export const isRead = (name, params) => READS.has(name) || (name === 'publish.route' && params?.check === true);
// told 'start' and 'end' of every call that may write, and 'changed' when a run seen elsewhere ended
const writeHooks = [];
export function onWrite(fn) { writeHooks.push(fn); }
export function dataChanged(ev = 'changed') { writeHooks.forEach(f => f(ev)); }

export async function call(name, params = {}) {
  const send = () => fetch(`/api/actions/${encodeURIComponent(name)}`, {
    method: 'POST', headers: { 'content-type': 'application/json', ...userHeaders() }, body: JSON.stringify(params),
  });
  const writes = !isRead(name, params) && !OWN_FILES.has(name);
  if (writes) dataChanged('start');
  try {
    let r = await sent(send);
    if (r.status === 403) {      // refused as "not a person": the key is missing or wrong; ask once and try again
      const d = await r.clone().json().catch(() => null);
      if (d && /no-key:/.test(d.detail || '')) {
        try { sessionStorage.removeItem(KEY); } catch { /* private mode */ }
        if (askKey()) r = await send();
      }
    }
    // on the server a long run is answered with a job: ask for it until it has ended
    for (let lost = 0; r.status === 202;) {
      const { job } = await r.json();
      for (;;) {
        try { r = await sent(() => fetch(`/api/jobs/${job}`, { headers: userHeaders() })); if (r.status < 502) break; } catch { /* the network dropped */ }
        if (++lost > 30) throw new Error(`${name}: the server stopped answering`);
        await new Promise(res => setTimeout(res, 2000));
      }
    }
    return await body(r, name);
  } finally {
    if (writes) dataChanged('end');
  }
}

// a screen that holds things shown to a person only asks for the key itself (a read is never refused)
export function askHumanKey() { return askKey(); }

export async function actor() {
  const r = await sent(() => fetch('/api/actions', { headers: userHeaders() }));
  if (!r.ok) throw new Error('the API is not answering');
  const d = await r.json();
  return { ...d.actor, human_key: !!d.human_key };
}

// one file to /api/upload (multipart); the API checks the type by content and calls input.add
export async function upload(fields, file) {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) if (v != null && v !== '') fd.append(k, v);
  fd.append('file', file, file.name);
  dataChanged('start');
  try {
    const r = await sent(() => fetch('/api/upload', { method: 'POST', headers: userHeaders(), body: fd }));
    return await body(r, 'upload');
  } finally { dataChanged('end'); }
}

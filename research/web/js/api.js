// The browser door: every call acts as the human the API is running for. The reviewer's
// name (typed once, kept in this browser) goes in X-Research-User; it sets only the name,
// never the kind of actor.
export const USER_KEY = 'rd-user';
export function userName() { try { return localStorage.getItem(USER_KEY) || ''; } catch { return ''; } }
export function setUserName(n) { try { localStorage.setItem(USER_KEY, n); } catch { /* private mode */ } }
export const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9 ._'-]{0,39}$/;
// The human key (research/humankey.py): when the owner has set one, a request counts as a
// person only with it. Asked for once, kept for this tab only (sessionStorage).
const KEY = 'rd-human-key';
const humanKey = () => { try { return sessionStorage.getItem(KEY) || ''; } catch { return ''; } };
const userHeaders = () => { const n = userName(), k = humanKey();
  return { ...(n && NAME_RE.test(n) ? { 'x-research-user': n } : {}), ...(k ? { 'x-research-key': k } : {}) }; };
function askKey() {
  const k = window.prompt('This action is for a person only, and a human key is set.\nType your passphrase (kept for this tab only):');
  if (!k) return false;
  try { sessionStorage.setItem(KEY, k); } catch { /* private mode */ }
  return true;
}

async function body(r, name) {
  let b = null;
  try { b = await r.json(); } catch { /* empty */ }
  if (!r.ok) {
    const d = b && b.detail;
    throw new Error(typeof d === 'string' ? d : Array.isArray(d) ? d.map(x => `${(x.loc || []).slice(-1)[0]}: ${x.msg}`).join('; ') : `${name} failed (${r.status})`);
  }
  return b;
}

export async function call(name, params = {}) {
  const send = () => fetch(`/api/actions/${encodeURIComponent(name)}`, {
    method: 'POST', headers: { 'content-type': 'application/json', ...userHeaders() }, body: JSON.stringify(params),
  });
  let r = await send();
  if (r.status === 403) {      // refused as "not a person": the key is missing or wrong; ask once and try again
    const d = await r.clone().json().catch(() => null);
    if (d && /no-key:/.test(d.detail || '')) {
      try { sessionStorage.removeItem(KEY); } catch { /* private mode */ }
      if (askKey()) r = await send();
    }
  }
  return body(r, name);
}

export async function actor() {
  const r = await fetch('/api/actions', { headers: userHeaders() });
  if (!r.ok) throw new Error('the API is not answering');
  const d = await r.json();
  return { ...d.actor, human_key: !!d.human_key };
}

// one file to /api/upload (multipart); the API checks the type by content and calls input.add
export async function upload(fields, file) {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) if (v != null && v !== '') fd.append(k, v);
  fd.append('file', file, file.name);
  const r = await fetch('/api/upload', { method: 'POST', headers: userHeaders(), body: fd });
  return body(r, 'upload');
}

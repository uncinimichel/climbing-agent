// The browser door: every call acts as the human the API is running for. The reviewer's
// name (typed once, kept in this browser) goes in X-Research-User; it sets only the name,
// never the kind of actor.
export const USER_KEY = 'rd-user';
export function userName() { try { return localStorage.getItem(USER_KEY) || ''; } catch { return ''; } }
export function setUserName(n) { try { localStorage.setItem(USER_KEY, n); } catch { /* private mode */ } }
export const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9 ._'-]{0,39}$/;
const userHeaders = () => { const n = userName(); return n && NAME_RE.test(n) ? { 'x-research-user': n } : {}; };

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
  const r = await fetch(`/api/actions/${encodeURIComponent(name)}`, {
    method: 'POST', headers: { 'content-type': 'application/json', ...userHeaders() }, body: JSON.stringify(params),
  });
  return body(r, name);
}

export async function actor() {
  const r = await fetch('/api/actions', { headers: userHeaders() });
  if (!r.ok) throw new Error('the API is not answering');
  return (await r.json()).actor;
}

// one file to /api/upload (multipart); the API checks the type by content and calls input.add
export async function upload(fields, file) {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) if (v != null && v !== '') fd.append(k, v);
  fd.append('file', file, file.name);
  const r = await fetch('/api/upload', { method: 'POST', headers: userHeaders(), body: fd });
  return body(r, 'upload');
}

// On the server only (config.js sets window.RESEARCH_CLOUD): sign in, and wake the server when
// it sleeps. Everything that calls the API imports this module, so nothing runs before both.
export const cloud = window.RESEARCH_CLOUD || null;    // { region, clientId, login }
// The login is remembered in this browser (Michel, 2026-12-28): a pass good for an hour, and the
// renewal that gets the next one, good for 90 days, until he signs out or is taken off the list.
const TOKEN = 'rd-login', STAY = 'rd-stay';
const read = k => { try { return localStorage.getItem(k) || ''; } catch { return ''; } };
const keep = (k, v) => { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch { /* private mode */ } };
const token = () => read(TOKEN);
const left = () => { try { return JSON.parse(atob(token().split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).exp - Date.now() / 1000; } catch { return 0; } };   // seconds
export const authHeaders = () => (cloud && token() ? { authorization: `Bearer ${token()}` } : {});
export function signedOut() { keep(TOKEN, ''); location.reload(); }     // the page starts again and renews, or asks
const ask = (path, body, more = {}) => fetch(`https://${cloud.login}/oauth2/${path}`, { method: 'POST',
  headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams({ client_id: cloud.clientId, ...body }), ...more });

// a new pass: true when there is one. Asked by several calls at once, it is fetched once.
let renewing = null;
export function renew() {
  if (!cloud || !read(STAY)) return Promise.resolve(false);
  return renewing ||= (async () => {
    try {
      const r = await ask('token', { grant_type: 'refresh_token', refresh_token: read(STAY) });
      const d = await r.json().catch(() => ({}));
      if (r.ok && d.id_token) { keep(TOKEN, d.id_token); if (d.refresh_token) keep(STAY, d.refresh_token); return true; }
      if (d.error === 'invalid_grant') { keep(TOKEN, ''); keep(STAY, ''); }     // over, or taken off the list
    } catch { /* no network: the renewal is kept for the next try */ }
    return false;
  })().finally(() => { renewing = null; });
}
export async function signOut() {
  const stay = read(STAY);
  keep(TOKEN, ''); keep(STAY, '');
  if (stay) await ask('revoke', { token: stay }, { keepalive: true }).catch(() => {});
  location.reload();
}

const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
function panel(...kids) {
  let p = document.getElementById('cloud-panel');
  if (!p) { p = el('section', { id: 'cloud-panel', className: 'cloud-panel' }); document.getElementById('main').before(p); document.body.classList.add('at-door'); }
  p.replaceChildren(...kids);
  return p;
}

// Google: the pool sends the person to Google and back here with a one-time code, which only the
// tab that started it can exchange (PKCE). Who may come in is decided in the pool.
const ASKED = 'rd-google';
const b64 = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const HOME = location.origin + '/';
async function toGoogle() {
  const verifier = b64(crypto.getRandomValues(new Uint8Array(48))), state = b64(crypto.getRandomValues(new Uint8Array(24)));
  sessionStorage.setItem(ASKED, JSON.stringify({ verifier, state, hash: location.hash }));
  const challenge = b64(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier)));
  location.assign(`https://${cloud.login}/oauth2/authorize?` + new URLSearchParams({ identity_provider: 'Google', response_type: 'code',
    client_id: cloud.clientId, redirect_uri: HOME, scope: 'openid email', state, code_challenge: challenge, code_challenge_method: 'S256' }));
}
// Back from Google: keeps the login, or gives the sentence to show. '' when nobody came back.
async function fromGoogle() {
  const q = new URLSearchParams(location.search);
  if (!q.has('state') || !(q.has('code') || q.has('error'))) return '';
  let asked = null;
  try { asked = JSON.parse(sessionStorage.getItem(ASKED)); sessionStorage.removeItem(ASKED); } catch { /* handled below */ }
  history.replaceState(null, '', '/' + (asked?.hash || ''));
  if (!asked || asked.state !== q.get('state')) return 'That Google sign-in was not started in this tab. Try again.';
  if (q.has('error')) return /not on the list/.test(q.get('error_description') || '') ? 'This Google address is not on the list of people who may come in.' : 'Google sign-in did not finish. Try again.';
  try {
    const r = await ask('token', { grant_type: 'authorization_code', code: q.get('code'), redirect_uri: HOME, code_verifier: asked.verifier });
    const d = await r.json();
    if (!r.ok || !d.id_token) throw new Error();
    keep(TOKEN, d.id_token); keep(STAY, d.refresh_token);
    return '';
  } catch { return 'Google sign-in did not finish. Try again.'; }
}

// Google is the only way in (Michel, 2026-12-28). It leaves the page, so there is nothing to wait for.
function signIn(problem) {
  const said = el('p', { className: 'muted' }, problem || 'Only Google addresses on the list can come in.');
  said.setAttribute('role', 'status');
  const google = el('button', { className: 'btn primary', type: 'button' }, 'Sign in with Google');
  google.addEventListener('click', () => { google.disabled = true; toGoogle(); });
  panel(el('h1', {}, 'Research desk'), google, said);
  google.focus();
  return new Promise(() => {});
}

const ping = async () => { try { return (await fetch('/api/actions', { headers: authHeaders() })).status; } catch { return 0; } };

async function wake() {
  const said = el('p', { className: 'muted' }, 'It sleeps when nobody uses it, so it costs nothing. Waking takes one to three minutes.');
  said.setAttribute('role', 'status');
  const go = el('button', { className: 'btn primary', type: 'button' }, 'Wake the server');
  panel(el('h1', {}, 'The server is asleep'), said, go);
  await new Promise(res => go.addEventListener('click', res, { once: true }));
  go.disabled = true;
  for (let i = 0; i < 80; i++) {
    said.textContent = `Waking… ${i * 5}s`;
    if (i % 6 === 0) {       // asked again: a server that was still falling asleep cannot start yet
      const r = await fetch('/wake', { method: 'POST', headers: authHeaders() }).catch(() => null);
      if (r && r.status === 401 && !await renew()) return signedOut();
    }
    await new Promise(res => setTimeout(res, 5000));
    const s = await ping();
    if (s === 200 || s === 401) return;
  }
  said.textContent = 'It did not wake in time. Reload the page to try again.';
  await new Promise(() => {});
}

if (cloud) {
  const problem = await fromGoogle();
  let refused = 0;
  for (;;) {
    if (left() < 300 && !await renew() && left() <= 0) await signIn(problem);
    const s = await ping();
    if (s === 200) break;
    if (s === 401) { keep(TOKEN, ''); if (refused++) keep(STAY, ''); continue; }      // refused twice: ask, never go round for ever
    await wake();
  }
  document.getElementById('cloud-panel')?.remove();
  document.body.classList.remove('at-door');
  // a page left open stays signed in; a phone that was asleep renews when it is looked at again
  const ahead = () => { if (left() < 600) renew(); };
  setInterval(ahead, 240e3);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) ahead(); });
}

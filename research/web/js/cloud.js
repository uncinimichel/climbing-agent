// On the server only (config.js sets window.RESEARCH_CLOUD): sign in, and wake the server when
// it sleeps. Everything that calls the API imports this module, so nothing runs before both.
export const cloud = window.RESEARCH_CLOUD || null;    // { region, clientId, login }
const TOKEN = 'rd-login';                              // kept for this tab only
const token = () => { try { return sessionStorage.getItem(TOKEN) || ''; } catch { return ''; } };
export const authHeaders = () => (cloud && token() ? { authorization: `Bearer ${token()}` } : {});
export function signedOut() { try { sessionStorage.removeItem(TOKEN); } catch { /* private mode */ } location.reload(); }

const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
function panel(...kids) {
  let p = document.getElementById('cloud-panel');
  if (!p) { p = el('section', { id: 'cloud-panel', className: 'cloud-panel' }); document.getElementById('main').before(p); document.body.classList.add('at-door'); }
  p.replaceChildren(...kids);
  return p;
}

async function cognito(op, body) {
  const r = await fetch(`https://cognito-idp.${cloud.region}.amazonaws.com/`, { method: 'POST',
    headers: { 'content-type': 'application/x-amz-json-1.1', 'x-amz-target': `AWSCognitoIdentityProviderService.${op}` }, body: JSON.stringify(body) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.message || 'Sign-in failed');
  return d;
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
    const r = await fetch(`https://${cloud.login}/oauth2/token`, { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ grant_type: 'authorization_code', client_id: cloud.clientId, code: q.get('code'), redirect_uri: HOME, code_verifier: asked.verifier }) });
    const d = await r.json();
    if (!r.ok || !d.id_token) throw new Error();
    sessionStorage.setItem(TOKEN, d.id_token);
    return '';
  } catch { return 'Google sign-in did not finish. Try again.'; }
}

function signIn(problem) {
  return new Promise(done => {
    const email = el('input', { className: 'inp', type: 'email', autocomplete: 'username', required: true, id: 'cl-email' });
    const pass = el('input', { className: 'inp', type: 'password', autocomplete: 'current-password', required: true, id: 'cl-pass' });
    const said = el('p', { className: 'muted' }, problem || 'Or use the same email and password as the Curation Studio.');
    said.setAttribute('role', 'status');
    const go = el('button', { className: 'btn primary', type: 'submit' }, 'Sign in');
    const google = el('button', { className: 'btn', type: 'button' }, 'Sign in with Google');
    google.addEventListener('click', () => { google.disabled = true; toGoogle(); });
    const form = el('form', {}, el('h1', {}, 'Research desk'), ...(cloud.login ? [google] : []), el('label', {}, 'Email', email), el('label', {}, 'Password', pass), go, said);
    form.addEventListener('submit', async e => {
      e.preventDefault();
      go.disabled = true;
      try {
        const d = await cognito('InitiateAuth', { AuthFlow: 'USER_PASSWORD_AUTH', ClientId: cloud.clientId, AuthParameters: { USERNAME: email.value.trim(), PASSWORD: pass.value } });
        if (!d.AuthenticationResult) throw new Error('This login needs a new password first: open the Curation Studio once and set it there.');
        sessionStorage.setItem(TOKEN, d.AuthenticationResult.IdToken);
        done();
      } catch (err) { said.textContent = err.message; go.disabled = false; }
    });
    panel(form);
    (cloud.login ? google : email).focus();
  });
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
      if (r && r.status === 401) return signedOut();
    }
    await new Promise(res => setTimeout(res, 5000));
    const s = await ping();
    if (s === 200 || s === 401) return;
  }
  said.textContent = 'It did not wake in time. Reload the page to try again.';
  await new Promise(() => {});
}

if (cloud) {
  let problem = await fromGoogle();
  for (;;) {
    if (!token()) { await signIn(problem); problem = ''; }
    const s = await ping();
    if (s === 200) break;
    if (s === 401) { sessionStorage.removeItem(TOKEN); continue; }
    await wake();
  }
  document.getElementById('cloud-panel')?.remove();
  document.body.classList.remove('at-door');
}

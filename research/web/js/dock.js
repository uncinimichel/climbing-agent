// The panel on every screen: Ask (a chat with the supervisor, which reads everything and
// changes nothing) and Debug (every call an agent made, with its reasoning). It lives
// outside the screen, so it stays open while you move around.
import { call } from './api.js';
import { h, $, clear, toast, ago } from './dom.js';

const KEEP = 'rd-dock', CHAT = 'rd-chat';
const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const save = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } };
const newId = () => [...crypto.getRandomValues(new Uint8Array(6))].map(x => x.toString(16).padStart(2, '0')).join('');
const secs = s => s == null ? '' : s < 60 ? `${Math.round(s)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
const researchOpen = () => { const p = location.hash.replace(/^#\/?/, '').split('?')[0].split('/'); return p[0] === 'r' && p[3] ? p.slice(1, 4).map(decodeURIComponent).join('/') : null; };

let tab = null, timer = null, gen = 0;      // gen: an answer for a panel that was closed or changed is dropped
const later = (fn, ms) => { clearTimeout(timer); const g = gen; timer = setTimeout(() => { if (g === gen) fn(); }, ms); };

export function startDock() {
  $('#dock-ask').addEventListener('click', () => show(tab === 'ask' ? null : 'ask'));
  $('#dock-debug').addEventListener('click', () => show(tab === 'debug' ? null : 'debug'));
  $('#dock').addEventListener('keydown', e => { if (e.key === 'Escape') show(null); });
  const was = load(KEEP, null);
  if (was && innerWidth >= 1200) show(was, false);
}

export function show(t, focus = true) {
  const from = tab;
  tab = t; gen++; clearTimeout(timer);
  save(KEEP, t);
  $('#dock-ask').setAttribute('aria-expanded', String(t === 'ask'));
  $('#dock-debug').setAttribute('aria-expanded', String(t === 'debug'));
  document.body.classList.toggle('dock-open', !!t);
  const box = clear($('#dock'));
  box.hidden = !t;
  window.dispatchEvent(new Event('resize'));      // maps on the screen take their new width
  if (!t) { if (from) $(`#dock-${from}`).focus(); return; }
  box.append(h('div', { class: 'dock-h' },
    h('h2', {}, t === 'ask' ? 'Supervisor' : 'Debug'), h('span', { class: 'spacer' }),
    t === 'ask' ? [h('button', { class: 'linklike', type: 'button', onclick: () => chats() }, 'Earlier chats'), h('button', { class: 'linklike', type: 'button', onclick: () => { save(CHAT, newId()); show('ask'); } }, 'New chat')] : null,
    h('button', { class: 'dock-x', type: 'button', 'aria-label': 'Close the panel', onclick: () => show(null) }, '×')),
  h('div', { class: 'dock-b', id: 'dock-b' }));
  if (t === 'ask') chat(focus); else calls();
}
const bodyBox = () => $('#dock-b');

// ---------------------------------------------------------------- the supervisor
const EXAMPLES = ['What is waiting for me?', 'What failed since yesterday?', 'Which agents cannot run yet, and why?'];

async function chat(focus) {
  let id = load(CHAT, null);
  if (!/^[0-9a-f]{12}$/.test(id || '')) save(CHAT, id = newId());
  const g = gen, box = bodyBox();
  const log = h('div', { class: 'dock-log', role: 'log', 'aria-label': 'Conversation' });
  const inp = h('textarea', { class: 'inp', rows: '3', maxlength: '4000', 'aria-label': 'Your question', placeholder: 'Ask about a research, an agent or a run' });
  const go = h('button', { class: 'btn primary', type: 'submit' }, 'Ask');
  const form = h('form', { class: 'dock-form' }, inp, h('div', { class: 'row' }, h('span', { class: 'muted' }, 'It can read everything and change nothing.'), h('span', { class: 'spacer' }), go));
  box.append(log, form);
  let shown = '', asking = false;

  const message = m => h('div', { class: `msg ${m.role}` },
    h('div', { class: 'msg-t' }, m.text),
    m.role === 'person' ? null : h('div', { class: 'msg-f muted' }, [m.role === 'failed' ? 'No answer' : null, m.service, m.at ? ago(m.at) : null].filter(Boolean).join(' · '),
      m.call ? h('button', { class: 'linklike', type: 'button', onclick: () => { show('debug'); openCall(m.call); } }, 'Its reasoning') : null));
  const draw = c => {
    const key = JSON.stringify([c.messages.length, c.answering, c.now]);
    if (key === shown) return;
    const atEnd = !shown || log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    shown = key;
    clear(log);
    if (!c.messages.length) log.append(h('div', { class: 'dock-empty' }, h('p', {}, 'Ask what is going on, what an agent did, or what the pages say about a route.'),
      EXAMPLES.map(x => h('button', { class: 'btn-s', type: 'button', onclick: () => { inp.value = x; form.requestSubmit(); } }, x))));
    log.append(...c.messages.map(message));
    if (c.answering) log.append(h('div', { class: 'msg working', role: 'status' }, h('div', { class: 'msg-t' }, 'Looking…'),
      (c.now || []).map(s => h('div', { class: 'muted now' }, s.kind === 'tool' ? doing(s.name) : s.text))));
    if (atEnd) log.scrollTop = log.scrollHeight;
  };
  const read = async () => {
    try { const { chat: c } = await call('supervisor.get', { chat_id: id }); if (g !== gen) return; if (asking && !c.answering) return later(read, 1000); draw(c); if (c.answering) later(read, 1500); go.disabled = c.answering; }
    catch (e) { if (g === gen && !asking) clear(log).append(h('p', { class: 'note' }, e.message)); }
  };
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const text = inp.value.trim();
    if (!text || go.disabled) return;
    go.disabled = asking = true; inp.value = '';
    later(read, 700);
    try { const { chat: c } = await call('supervisor.ask', { chat_id: id, text, screen: location.hash.slice(0, 300) || '#/' }); asking = false; if (g === gen) { clearTimeout(timer); draw(c); } }
    catch (err) { asking = false; if (g === gen) { if (!inp.value) inp.value = text; } toast(err.message, true); }
    if (g === gen) { go.disabled = false; inp.focus(); }
  });
  inp.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  await read();
  if (focus && g === gen) inp.focus();
}

async function chats() {
  gen++; clearTimeout(timer);
  const g = gen, box = clear(bodyBox());
  try {
    const d = await call('supervisor.list', {});
    if (g !== gen) return;
    box.append(h('div', { class: 'dock-list' }, d.chats.length ? d.chats.map(c => h('button', { class: 'dock-row', type: 'button', onclick: () => { save(CHAT, c.id); show('ask'); } },
      h('b', {}, c.title), h('span', { class: 'muted' }, `${c.by} · ${ago(c.last)}`))) : h('p', { class: 'muted' }, 'No chats yet.')));
  } catch (e) { box.append(h('p', { class: 'note' }, e.message)); }
}

// ---------------------------------------------------------------- debug
const filter = { state: '', here: false };
const STATE = { running: 'running', ok: 'answered', error: 'failed', limit: 'stopped by a limit', stopped: 'stopped' };
const who = c => (c.agents || []).length > 2 ? `${c.agents.length} agents in one call` : (c.agents || ['helper']).join(', ');

async function calls() {
  const g = gen, box = clear(bodyBox()), rid = researchOpen();
  const list = h('div', { class: 'dock-list' });
  const sel = h('select', { class: 'inp', 'aria-label': 'Which calls', onchange: e => { filter.state = e.target.value; read(); } },
    [['', 'All calls'], ['running', 'Running now'], ['failed', 'Failed or stopped'], ['ok', 'Answered']].map(([v, l]) => h('option', { value: v, selected: v === filter.state }, l)));
  box.append(h('div', { class: 'dock-tools' }, sel, rid ? h('label', {}, h('input', { type: 'checkbox', checked: filter.here, onchange: e => { filter.here = e.target.checked; read(); } }), ' This research only') : null), list);
  let shown = '';
  const read = async () => {
    try {
      const d = await call('debug.calls', { limit: 60, ...(filter.state ? { state: filter.state } : {}), ...(filter.here && rid ? { research_id: rid } : {}) });
      if (g !== gen) return;
      const key = JSON.stringify(d.calls);
      if (key !== shown) {
        shown = key;
        const top = list.scrollTop;
        clear(list).append(...(d.calls.length ? d.calls.map(row) : [h('p', { class: 'muted' }, filter.state || filter.here ? 'No call matches.' : 'No calls yet. Start a stage or ask the supervisor, and each call shows here while it runs.')]));
        list.scrollTop = top;
      }
      later(read, d.calls.some(c => c.state === 'running') ? 3000 : 10000);
    } catch (e) { if (g === gen) { clear(list).append(h('p', { class: 'note' }, e.message)); later(read, 10000); } }
  };
  const row = c => h('button', { class: `dock-row st-${c.state}`, type: 'button', dataset: { call: c.id }, title: (c.agents || []).join(', '), onclick: () => openCall(c.id) },
    h('b', {}, who(c)), h('span', { class: 'st' }, `${STATE[c.state] || c.state} · ${secs(c.seconds)}`),
    h('span', { class: 'muted wide' }, [c.action, c.page].filter(Boolean).join(' · ')), h('span', { class: 'muted wide' }, ago(c.at), c.error ? h('span', { class: 'err' }, ` · ${c.error}`) : null));
  read();
}

const DOING = { debug_facts: 'Searching every record', debug_calls: 'Looking at the agents’ calls', debug_call: 'Reading one call of an agent', debug_log: 'Reading the log of what was run' };
const doing = n => { n = (n || '').replace(/^mcp__research__/, ''); return DOING[n] || `Reading ${n.replace(/_/g, ' ')}`; };

const KIND = { reasoning: 'Reasoning', tool: 'Used a tool', result: 'What the tool returned', answer: 'Answer' };

export async function openCall(id) {
  gen++; clearTimeout(timer);
  const g = gen, box = clear(bodyBox()), head = h('div', { class: 'dock-call' }), list = h('div', { class: 'dock-steps' });
  box.append(h('div', { class: 'dock-tools' }, h('button', { class: 'linklike', type: 'button', onclick: () => { gen++; calls(); } }, '‹ All calls')), head, list);
  let n = 0, drawn = '';
  const step = s => {
    const text = s.kind === 'tool' || s.kind === 'answer' ? pretty(s.text) : s.text;
    const long = s.kind === 'result' || text.length > 3000;
    const pre = h('div', { class: 'step-t' }, text, s.cut ? h('p', { class: 'muted' }, `Cut here: ${s.cut} characters in all.`) : null);
    const title = [KIND[s.kind] || s.kind, s.name ? `: ${s.name.replace(/^mcp__research__/, '')}` : '', h('span', { class: 'muted' }, ` ${secs(s.s)}`)];
    return long ? h('details', { class: `step ${s.kind}` }, h('summary', {}, title, h('span', { class: 'muted' }, ` · ${text.length.toLocaleString('en-GB')} characters`)), pre)
      : h('div', { class: `step ${s.kind}` }, h('div', { class: 'step-h' }, title), pre);
  };
  const read = async () => {
    try {
      const { call: c } = await call('debug.call', { id });
      if (g !== gen) return;
      const key = JSON.stringify([c.state, c.seconds]);
      if (key !== drawn) {
        drawn = key;
        const t = c.tokens;
        clear(head).append(h('b', {}, (c.agents || ['helper']).join(', ')), h('p', {}, `${STATE[c.state] || c.state} · ${secs(c.seconds)} · ${c.model}`),
          h('p', { class: 'muted' }, [c.action, c.research_id, c.page].filter(Boolean).join(' · ')),
          t ? h('p', { class: 'muted' }, `${(t.input + t.cache_write + t.cache_read).toLocaleString('en-GB')} tokens in, ${t.output.toLocaleString('en-GB')} out${c.usd != null ? ` · about $${c.usd.toFixed(3)}` : ''}`) : null,
          c.error ? h('p', { class: 'note err' }, c.error) : null, c.note ? h('p', { class: 'note' }, c.note) : null,
          c.sealed ? null : [h('p', { class: 'muted' }, 'Reasoning is the model’s own summary of its thinking. The full thinking is never given out.'), sent()]);
      }
      for (; n < c.steps.length; n++) list.append(step(c.steps[n]));
      if (c.state === 'running') later(read, 2000);
      else if (!c.steps.some(s => s.kind === 'reasoning') && !c.sealed && !list.querySelector('.none')) list.append(h('p', { class: 'muted none' }, 'The model gave no reasoning for this call.'));
    } catch (e) { if (g === gen) box.append(h('p', { class: 'note' }, e.message)); }
  };
  const sent = () => { const d = h('details', { class: 'step' }, h('summary', {}, 'What it was sent'));
    d.addEventListener('toggle', async () => { if (!d.open || d.dataset.got) return; d.dataset.got = '1';
      try { const { call: c } = await call('debug.call', { id, with_prompt: true }); d.append(h('div', { class: 'step-t' }, c.prompt || 'Not kept.')); } catch (e) { toast(e.message, true); } });
    return d; };
  read();
}
const pretty = t => { try { return JSON.stringify(JSON.parse(t), null, 1); } catch { return t; } };

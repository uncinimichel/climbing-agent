// New research: a place name, then the point and the radius on the map, then start.
// The preview asks the API (web.geocode) to look the name up with the very geocoder brief.open
// uses, without minting anything, so the point you see is the point that will be stored.
import { call } from '../api.js';
import { h, clear, toast } from '../dom.js';
import { setKeys, href, go } from '../app.js';
import { runStage } from '../runs.js';
import { makeMap } from '../map.js';

export async function render({ main }) {
  const [list, gates] = await Promise.all([call('research.list').then(r => r.research), call('web.gates').catch(() => null)]);
  // the survey's agents that have not passed their test: starting then needs the person's say
  const closed = ((gates?.stages || {})['survey.run'] || []).filter(a => !gates.agents[a]?.open);
  main.style.gridTemplateColumns = '248px minmax(420px,520px) minmax(0,1fr)';
  const place = h('input', { class: 'inp', placeholder: 'e.g. Tre Cime di Lavaredo, Fair Head, Puig Campana', style: { flex: 1 } });
  const radius = h('input', { type: 'range', min: '1', max: '40', step: '1', value: '6', style: { flex: 1 } });
  const radiusN = h('input', { class: 'inp', type: 'number', min: '1', max: '500', value: '6', style: { width: '80px' } });
  const langs = h('input', { class: 'inp', placeholder: 'filled in from the place, plus English' });
  const minp = h('input', { class: 'inp', type: 'number', min: '1', value: '2', style: { width: '80px' } });
  const hits = h('div', {});
  const startBtn = h('button', { class: 'btn primary', disabled: true }, 'Start the research');
  const ungated = h('input', { type: 'checkbox', class: 'cb' });
  const saveOnly = h('button', { class: 'btn link', type: 'button', disabled: true }, 'Save the place without searching');
  const twins = h('div', {});
  const canStart = () => !!chosen && cands.length + (legacy ? 1 : 0) > 0 && (!closed.length || ungated.checked);
  const sync = () => { startBtn.disabled = !canStart(); saveOnly.disabled = !chosen; };
  ungated.addEventListener('change', sync);
  const mapEl = h('div', { class: 'lmap', style: { height: '100%' } });
  let chosen = null, map = null, marker = null, circle = null, boxNote = null;

  const rail = h('aside', { class: 'pane rail' }, h('div', { class: 'rail-h' }, h('span', { class: 'eyebrow' }, 'Researches')),
    h('ul', { class: 'q' }, list.map(r => h('li', {}, h('a', { class: 'qi', href: href(r.research_id) }, h('span', { class: 'stage' }, r.research_id.split('/').slice(0, 2).join(' · ').replace(/-/g, ' ')), h('span', { class: 't' }, r.place), h('span', { class: 'm' }, h('span', {}, `${r.radius_km} km`), h('span', { class: 'mono' }, r.research_id.split('-').pop())))))));
  const center = h('section', { class: 'pane center' },
    h('div', { class: 'pane-h' }, h('div', { class: 'eyebrow' }, 'Place'), h('h1', {}, 'New research'),
      h('div', { class: 'muted', style: { fontSize: '13px' } }, 'Name a place. The app finds its point; you set how far around it to look. Starting saves these settings and starts the survey, which searches the web for sources.')),
    h('div', { class: 'pane-b form' },
      h('label', { class: 'field' }, '1 · Place', h('div', { class: 'row' }, place, h('button', { class: 'btn', onclick: lookup }, 'Find'))),
      hits, twins,
      h('label', { class: 'field' }, '2 · Radius in kilometres (drive time comes later)', h('div', { class: 'row' }, radius, radiusN),
        h('span', { class: 'muted', style: { fontSize: '12px' } }, 'A large area such as a national park is centred on its middle, which may be far from the climbing: the route list will say which crags lie outside the circle.')),
      h('div', { class: 'two' }, h('label', { class: 'field' }, 'Languages (codes, comma separated)', langs), h('label', { class: 'field' }, 'Search routes with at least … pitches', minp)),
      closed.length ? h('label', { class: 'rp-tick warn', dataset: { ungatedTick: '1' } }, ungated, h('span', {}, h('b', {}, 'Run the survey ungated. '),
        `The ${closed.join(', ')} agent has not passed its test. Everything it writes is marked “ungated”; review shows it and publishing needs a second acceptance.`)) : null,
      h('div', { class: 'row', style: { marginTop: '6px', gap: '14px' } }, startBtn, saveOnly),
      h('p', { class: 'muted', style: { fontSize: '12px', margin: '6px 0 0' } }, '3 · Start saves the place and starts the survey: web and social searches in each language, on this computer. Pages are fetched only after you approve them.')));
  const right = h('aside', { class: 'pane side', style: { padding: '14px', display: 'flex', flexDirection: 'column' } }, mapEl,
    boxNote = h('div', { class: 'map-note' }, 'The point is the geocoder’s answer for the name; the circle is the radius the scrapers will use as a box, trimmed by distance.'));
  main.append(rail, center, right);
  map = makeMap(mapEl, { center: [46.5, 11.5], zoom: 5 });

  const setR = (v, fromNum) => { radius.value = String(Math.min(40, v)); if (!fromNum) radiusN.value = String(v); draw(); };
  radius.addEventListener('input', () => setR(Number(radius.value)));
  radiusN.addEventListener('input', () => setR(Number(radiusN.value) || 1, true));
  place.addEventListener('keydown', e => { if (e.key === 'Enter') lookup(); });
  place.addEventListener('input', () => { startBtn.disabled = true; saveOnly.disabled = true; });

  function draw() {
    if (!map || !chosen) return;
    const L = window.L;
    const ll = [Number(chosen.lat), Number(chosen.lon)];
    marker?.remove(); circle?.remove();
    marker = L.marker(ll, { icon: L.divIcon({ className: '', html: '<div class="mk-src"></div>', iconSize: [14, 14], iconAnchor: [7, 7] }) }).addTo(map).bindTooltip(chosen.display_name);
    circle = L.circle(ll, { radius: Number(radiusN.value) * 1000, color: '#2C6FC4', weight: 1.5, fillOpacity: 0.06, dashArray: '5 5' }).addTo(map);
    map.fitBounds(circle.getBounds(), { padding: [20, 20] });
    const km = Number(radiusN.value);
    const dlat = km / 111.32, dlon = km / (111.32 * Math.max(Math.cos(ll[0] * Math.PI / 180), 0.01));
    clear(boxNote).append(h('b', {}, `${km} km around the point`), ` · box ${(ll[0] - dlat).toFixed(3)}, ${(ll[1] - dlon).toFixed(3)} to ${(ll[0] + dlat).toFixed(3)}, ${(ll[1] + dlon).toFixed(3)} · drag the slider to change it before you start.`);
  }

  // Candidates from brief.lookup; the person picks one before anything is created.
  let cands = [], sel = 0, legacy = false;
  const osmLink = c => `https://www.openstreetmap.org/?mlat=${c.lat}&mlon=${c.lon}#map=11/${c.lat}/${c.lon}`;
  function choose(i) {
    sel = Math.max(0, Math.min(cands.length - 1, i));
    chosen = cands[sel];
    if (!langs.value.trim() || langs.dataset.auto === '1') { langs.value = (chosen.languages || []).join(', '); langs.dataset.auto = '1'; }
    showCands(); draw(); showTwins(); sync();
  }
  // a research whose circle already covers this point: said before another is started
  const km = (a, b) => { const R = 6371, r = x => x * Math.PI / 180, dl = r(b.lat - a.lat), dn = r(b.lon - a.lon);
    return 2 * R * Math.asin(Math.sqrt(Math.sin(dl / 2) ** 2 + Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(dn / 2) ** 2)); };
  function showTwins() {
    clear(twins);
    if (!chosen) return;
    const near = list.filter(r => r.lat != null && r.lon != null && km({ lat: Number(chosen.lat), lon: Number(chosen.lon) }, r) <= Math.max(r.radius_km, 1));
    if (!near.length) return;
    twins.append(h('div', { class: 'warnbox', dataset: { twins: String(near.length) } }, h('b', {}, near.length === 1 ? 'A research already covers this place. ' : `${near.length} researches already cover this place. `),
      'Starting another repeats the same searches. ', near.map((r, i) => [i ? ', ' : '', h('a', { href: href(r.research_id) }, `Open ${r.place} (${r.radius_km} km)`)]), '.'));
  }
  function showCands() {
    clear(hits);
    hits.append(h('div', { class: 'eyebrow' }, cands.length === 1 ? 'One place found. Check the country before you start.' : `${cands.length} places found. Pick the one you mean (up/down or j/k, Enter to start).`));
    cands.forEach((c, i) => hits.append(h('div', { class: 'box geo-hit', style: { cursor: 'pointer', margin: '6px 0', padding: '9px 12px', borderLeft: i === sel ? '3px solid var(--conf)' : '3px solid transparent' }, onclick: () => choose(i) },
      h('div', { style: { fontWeight: 600 } }, c.name, h('span', { class: 'muted', style: { fontWeight: 400 } }, ` · ${c.country}${c.region && c.region !== c.country ? ', ' + c.region : ''}${c.kind ? ' · ' + c.kind.replace(/_/g, ' ') : ''}`)),
      h('div', { class: 'muted', style: { fontSize: '12.5px' } }, c.display_name),
      h('div', { class: 'muted mono', style: { fontSize: '12px' } }, `${c.lat.toFixed(5)}, ${c.lon.toFixed(5)}`,
        c.box_km ? ` · about ${c.box_km[0]} x ${c.box_km[1]} km` : '', ' · ',
        h('a', { href: osmLink(c), target: '_blank', rel: 'noopener', onclick: e => e.stopPropagation() }, 'see on the map')))));
    hits.append(h('p', { class: 'muted', style: { fontSize: '11.5px', margin: '6px 0 0' } }, 'Not the place you meant? Add the region or country and look again. The radius can change until you start.'));
  }
  place.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' && cands.length) { e.preventDefault(); choose(sel + 1); }
    else if (e.key === 'ArrowUp' && cands.length) { e.preventDefault(); choose(sel - 1); }
  });
  document.addEventListener('keydown', onKey);
  function onKey(e) {
    if (!document.body.contains(main)) { document.removeEventListener('keydown', onKey); return; }
    if (e.target.closest && e.target.closest('input,textarea,select')) return;
    if (!cands.length) return;
    if (e.key === 'j') choose(sel + 1); else if (e.key === 'k') choose(sel - 1);
    else if (e.key === 'Enter' && !e.target.closest('a,button')) start();
  }

  async function lookup() {
    const q = place.value.trim();
    if (!q) { place.focus(); return; }
    // Enter again on an unchanged name, with a candidate chosen, opens it.
    if (chosen && !startBtn.disabled && q === lastQ) { start(); return; }
    clear(hits).append(h('div', { class: 'muted' }, 'Looking it up with the app’s geocoder (OpenStreetMap)…'));
    startBtn.disabled = true; chosen = null; cands = []; legacy = false; lastQ = q;
    try {
      let r;
      try { r = await call('brief.lookup', { place: q, limit: 5 }); }
      catch (e) {
        if (!/permission|not in permissions|not allowed|denied|unknown action|not found|404|403/i.test(e.message)) throw e;
        return legacyLookup(q);
      }
      clear(hits);
      if (!r.candidates.length) { hits.append(h('div', { class: 'warnbox' }, `No place called “${q}”. Add the region or country, for example “Fair Head, Northern Ireland”.`)); return; }
      cands = r.candidates; langs.dataset.auto = langs.value.trim() ? '0' : '1';
      choose(0);
      sync();
    } catch (e) { clear(hits).append(h('div', { class: 'warnbox' }, `The lookup failed: ${e.message}`)); }
  }
  let lastQ = '';

  // The earlier behaviour, kept for when brief.lookup is not yet permitted.
  async function legacyLookup(q) {
    legacy = true;
    const r = await call('web.geocode', { place: q, radius_km: Number(radiusN.value) || 6 });
    clear(hits);
    if (!r.found) { hits.append(h('div', { class: 'warnbox' }, `No place called “${q}”. Add the region or country, for example “Fair Head, Northern Ireland”.`)); return; }
    chosen = r.hit;
    if (!langs.value.trim()) langs.value = r.languages.join(', ');
    hits.append(h('div', { class: 'box geo-hit' },
      h('div', { class: 'eyebrow' }, 'The point this research will store'),
      h('div', { style: { fontWeight: 600, margin: '3px 0' } }, r.hit.name),
      h('div', { class: 'muted', style: { fontSize: '12.5px' } }, r.hit.display_name),
      h('dl', { class: 'kv', style: { margin: '8px 0 0' } },
        h('dt', {}, 'Point'), h('dd', { class: 'mono' }, `${r.hit.lat.toFixed(5)}, ${r.hit.lon.toFixed(5)}`),
        h('dt', {}, 'Region'), h('dd', {}, `${r.hit.region}, ${r.hit.country}`),
        h('dt', {}, 'Research id'), h('dd', { class: 'mono' }, r.research_id_preview))));
    draw(); showTwins(); sync();
  }

  async function start(ev, survey = true) {
    if (!chosen || (survey ? startBtn.disabled : saveOnly.disabled)) return;
    const p = { place: place.value.trim(), radius_km: Number(radiusN.value), min_pitches: Number(minp.value) || 2 };
    if (!legacy) Object.assign(p, { lat: chosen.lat, lon: chosen.lon, display_name: chosen.display_name,
      country_code: chosen.country_code, country: chosen.country, region: chosen.region });
    const l = langs.value.split(/[\s,]+/).map(s => s.trim().toLowerCase()).filter(Boolean);
    if (l.length) p.languages = l;
    startBtn.disabled = true; saveOnly.disabled = true;
    try {
      const r = await call('brief.open', p);
      if (!survey) { toast(`Saved ${r.research_id}. Nothing is searched yet.`); go(href(r.research_id)); return; }
      toast(`Started ${r.research_id}: the survey is running`);
      // the survey starts at once; the leads screen fills when it ends
      runStage(r.research_id, 'survey.run', closed.length ? { ungated: true } : {}, () => go(href(r.research_id, 'leads')));
      go(href(r.research_id, 'leads'));
    } catch (e) { toast(e.message, true); sync(); }
  }
  startBtn.addEventListener('click', start);
  saveOnly.addEventListener('click', e => start(e, false));
  setKeys([['Enter', 'find the place, then start', null], ['j/k', 'next / previous place', null]]);
  place.focus();
}

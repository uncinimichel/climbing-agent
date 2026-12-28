// Leaflet over OpenStreetMap tiles. Provenance inks match the rest of the app:
// a yellow diamond is from a source, a blue ring was placed by a curator.
import { h } from './dom.js';

export function makeMap(el, { center, zoom = 13 } = {}) {
  const L = window.L;
  if (!L) { el.append(h('div', { class: 'loading' }, 'The map library did not load (needs the network for Leaflet and tiles).')); return null; }
  const map = L.map(el, { zoomControl: true, attributionControl: true, scrollWheelZoom: true });
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
  }).addTo(map);
  map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
  if (center) map.setView(center, zoom);
  // a map drawn while its panel is not shown (a phone shows one panel at a time) has no size to
  // fit to: it fits when it is first seen
  const fit = map.fitBounds.bind(map);
  let waiting = null;
  map.fitBounds = (...a) => { waiting = el.clientWidth ? null : a; return fit(...a); };
  map.on('resize', () => { if (waiting && el.clientWidth) { const a = waiting; waiting = null; fit(a[0], { ...a[1], animate: false }); } });
  // the container is often sized after insertion
  requestAnimationFrame(() => map.invalidateSize());
  setTimeout(() => map.invalidateSize(), 250);
  return map;
}

const icon = (cls, size) => window.L.divIcon({ className: '', html: `<div class="${cls}"></div>`, iconSize: [size, size], iconAnchor: [size / 2, size / 2] });
export const srcIcon = () => icon('mk-src', 14);
export const curIcon = () => icon('mk-cur', 16);
export const cragIcon = () => icon('mk-crag', 12);

export function lineStyle(origin) {
  const s = getComputedStyle(document.documentElement);
  return origin === 'placed_by_curator'
    ? { color: s.getPropertyValue('--cur-line').trim() || '#2C6FC4', weight: 4, dashArray: '8 6' }
    : { color: s.getPropertyValue('--src-line').trim() || '#C99A00', weight: 4 };
}

// GeoJSON-ish geometry [lon, lat] -> a Leaflet layer
export function featureLayer(f, { draggable = false } = {}) {
  const L = window.L;
  const g = f.geometry;
  if (!g || !Array.isArray(g.coordinates)) return null;
  if (g.type === 'Point') {
    const [lon, lat] = g.coordinates;
    return L.marker([lat, lon], { icon: f.origin === 'placed_by_curator' ? curIcon() : srcIcon(), keyboard: false, draggable });
  }
  if (g.type === 'LineString') {
    return L.polyline(g.coordinates.map(([lon, lat]) => [lat, lon]), lineStyle(f.origin));
  }
  return null;
}

export function setHot(layer, on) {
  if (!layer) return;
  if (layer.getElement && layer.getElement()) layer.getElement().classList.toggle('mk-hot', on);
  if (layer.setStyle) layer.setStyle({ weight: on ? 8 : 4 });
  if (on && layer.bringToFront) layer.bringToFront();
}

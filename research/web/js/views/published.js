// Published: every drafted or published route of a research on a map and in a list, published
// ones in one colour and the rest in another. A published route opens as a multi-pitch.com style
// card and page; a route not yet published opens its review. Read only.
import { call } from '../api.js';
import { state, href, go, setQuery, setKeys } from '../app.js';
import { renderPublished } from '../published-core.js';

export async function render({ rid, main, query }) {
  const data = await call('web.published_map', { research_id: rid });
  main.className = 'l-pub';
  const place = state.brief?.place;
  const pictures = new Map();
  const ui = renderPublished(main, data, {
    place: place?.name ? `${place.name}` : rid,
    center: place ? [place.lat, place.lon] : null,
    sort: query.sort, rev: query.rev === '1', q: query.q, hide: query.list === 'hidden',
    sel: query.sel, full: query.full === '1',
    links: [{ text: 'Routes ready to publish', href: href(rid, 'review?show=ready') }],
    onReview: r => go(href(rid, `review/${r.crag}/${r.route}`)),
    // private pictures load too: the app is local, and the page marks them as private
    picture: async pic => {
      if (!pictures.has(pic.picture)) {
        pictures.set(pic.picture, call('web.picture', { research_id: rid, key: pic.picture })
          .then(p => `data:${p.content_type};base64,${p.data}`).catch(() => null));
      }
      return pictures.get(pic.picture);
    },
    onState: s => setQuery({ sort: s.sort === 'published' ? null : s.sort, rev: s.rev ? '1' : null, q: s.q || null,
      list: s.hide ? 'hidden' : null, sel: s.sel, full: s.full ? '1' : null }, { push: false }),
  });
  setKeys(ui.keys);
}

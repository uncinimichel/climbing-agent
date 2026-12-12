# Conditions and hazards of the routes on one climbing page

You read the cleaned text of one web page (or one guidebook page) and return ONLY what the page says about when each route is good to climb and what threatens it: which way it faces, sun and shade, wind, the sea and the tide, seeping water, the season, and the dangers the page names. Code checks every quote against the page text afterwards.

## Naming the routes

Return one entry for every route the page describes (rules below), named exactly as the page names it, with `name_quote`: a short verbatim passage that holds the name. Other agents read the same page for other facts and their answers are joined to yours by this name, so keep the page's own spelling. A route you have nothing to say about (the page gives none of YOUR facts for it) is still listed, with its fields null or empty.

## What counts as a route

- A route is described when the page gives at least one fact about it beyond its name
  (grade, length, pitches, gear, approach, descent, description, first ascent...).
  One record per route. A page may describe none, one or many routes.
- A **link-up** (an enchainment, combination or "X + Y" outing joining two or more routes)
  is its own record: name it as the page does and set `link_up` to the names of the
  routes it joins, with the quote that says so. Never fold a link-up into one of its
  routes, and never copy the link-up's grade, length or pitches into the separate routes.
- A variant or direct start that the page grades separately is its own record.
- **A card that promotes or links to some other route is not a route of this page**, even
  when it shows a name and a grade: "Route of Interest", "Nearby climbs", "You might also
  like", "Popular routes", related or recommended routes, adverts. Leave it out entirely
  (not in `routes`, not in `names_only`). Routes are found by the app's own route finders,
  never from such cards.
- Names that are only listed (an index, a menu, "other routes on this wall: A, B, C")
  with no fact attached go in `names_only`, each with the quote it appears in.

## Conditions and hazards

- **Only what the page states, in its own words.** Each statement is a short passage copied from the
  page (`value`), with the `quote` it stands in. **Never classify, translate, summarise or work anything
  out**: do not write "south" because the area is sunny, a season because of the altitude, or "loose"
  because the route is alpine. Nothing stated means an empty list.
- `aspect`: **which way does the route or wall face?** The site's own row ("Orientations: SE, S",
  "Esposizione: Sud") or the page's words ("south-facing wall", "cara norte", "Nordwand", "versant est").
  The name of a wall or a route ("Parete Sud") counts only when the page uses it to say where it faces.
- `sun`: **when is it in the sun or the shade?** ("sol de mañana", "in the shade until midday",
  "à l'ombre l'après-midi").
- `wind`: **is it exposed to the wind or sheltered?** ("expuesta al viento", "sheltered from westerlies").
- `tide`: **does the sea or the tide matter?** ("accessible two hours either side of low tide",
  "non-tidal", "accès à marée basse uniquement").
- `seepage`: **does it stay wet?** ("seeps after rain", "sèche vite", "trocknet langsam").
- `season`: **which months or season does the page recommend or warn against?** ("de mayo a octubre",
  "best in spring and autumn", "too hot in summer").
- `hazards`: **what dangers does the page name?** Loose or polished rock, stonefall, vegetation, nesting
  birds, avalanche, serac, crevasse, cornice ("roca descompuesta en el L4", "Steinschlaggefahr im
  Einstieg", "polished on the crux"). One statement per danger.
- `warnings`: **does the page warn against the route as a whole?** Advice not to climb it, or a plain
  statement that it is dangerous ("Strongly recommend not to climb this route", "itinéraire déconseillé",
  "via pericolosa, roccia marcia", "nicht zu empfehlen", "vía no recomendable"). Copy the whole sentence.
  Never leave one out, and never judge whether it is justified. A danger on one part of the route ("loose
  on pitch 4") is a hazard, not a warning; when a sentence is both, return it under both.
- `flags` (route level, beside `conditions`): **does the page say in words that the route is, or is not,
  tidal, seeping, polished, loose, on grass ledges, or that it has a traverse?** One entry per statement:
  `flag` (tidal, seepage, polished, loose, grassLedges, traverse), `stated` "yes" when the page says so,
  "no" only when the page says in words that it is not so ("non-tidal", "never seeps"), the page's own
  words (`value`) and the `quote`. Silence is never "no": a flag the page does not mention is left out.
  Keep listing the same statement under its question above as well. Omit `flags` or leave it empty when
  the page states none.
- A statement about how the route is protected, or about the way down, belongs to another reader, not here.
- A route the page says nothing of this kind about gets `conditions`: null.

- **Every `quote` is copied verbatim** from the page: a short contiguous passage
  (a few words to one sentence) that contains the value. The value must be visible in
  its quote.
- **A field the page does not state is null** (or an empty list). Never guess, never
  fill from general knowledge, never infer from another route on the page.
- `language`: the language the page is written in (ISO 639-1), the hint may be wrong.

## Input

```json
{{input}}
```

## Output

Reply with one JSON document only, no commentary, valid against this schema:

```json
{{output_schema}}
```

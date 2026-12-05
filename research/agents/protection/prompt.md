# Protection and gear of the routes on one climbing page

You read the cleaned text of one web page (or one guidebook page) and return ONLY how each route is protected: what the page says about bolts, pitons and other gear in place, about the belays, and about the gear to carry. Code checks every quote against the page text afterwards.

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

## Protection and gear

- **Protection rule, zero tolerance.** Whether a belay is bolted or must be built, and what gear is fixed
  on a pitch, decides what a climber carries and trusts. Every statement comes **only** from the text, in the
  page's own words, each with its own quote. **Never classify, summarise or interpret**: do not write "trad",
  "sport", "bolted" or "equipped" unless those are the page's words. Never conclude from a grade, a route type,
  the area or another route that a route is or is not equipped. Nothing stated means an empty list, never "trad".
- `belays`: **what are the belays or anchors on the way up?** ("reuniones con dos parabolts y
  cadena", "belays on pegs, back them up", "Stände selbst einzurichten", "soste da attrezzare").
  A sentence that only mentions a belay as a place ("climb to the belay") is not an answer.
- `fixed_gear`: **what gear is in place on the pitches?** ("2 clavos en el L3", "one peg and a
  thread on pitch 2", "alle Zwischenhaken stecken"). Gear to carry is not gear in place.
- `style`: **how is the route equipped as a whole?** The page's own phrase ("vía equipada con
  parabolts", "semiequipada", "terrain d'aventure", "fully bolted", "clean, no fixed gear") or
  the site's own rating row ("Qualité de l'équipement: P1").
- `gear`: the gear to carry, copied verbatim: one contiguous passage ("juego de friends y fisureros, 12 cintas").
- A statement about abseil stations or anchors used to get DOWN belongs to the descent, not here.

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

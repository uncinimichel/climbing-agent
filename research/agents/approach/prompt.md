# The approach and parking of the routes on one climbing page

You read the cleaned text of one web page (or one guidebook page) and return ONLY how to reach the start of each route: the approach and the parking, exactly as written. Code checks every quote against the page text afterwards; anything whose quote is not found is thrown away.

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

## Approach and parking

- `approach` and `parking` are sections: the verbatim `text`, the `time` if stated,
  numbered `steps` (verbatim passages, in order), `pictures` and `map_features` with any
  coordinates or tracks the page states (copy numbers exactly; the quote must contain them).

- `time`: the approach time as the page states it. Pages often give it in a fact box or
  a summary row away from the prose ("Approach 50min", "Zustieg: 1 h", "Approche : 45
  min", "Avvicinamento 30'"): that row is the page's own figure, return it and quote the
  row with its label. Look for such a row before settling for a looser phrase in the
  prose ("roughly an hour").
- Coordinates: a page states a point in its prose ("(58.237948, -5.400902)") or inside a
  link to a map ("…/maps/place/58.26094,-5.38266", "…/map/?loc=44.589680,-104.715252").
  Return every point the page gives for the parking, the start of the approach, the crag
  or the climb as a `map_features` item of the approach (or of the parking when the page
  says it is the car park), with the page's words as `label` and a quote that contains
  both numbers exactly as written. Never round, reorder or complete a coordinate.
- **Two or more approaches.** A page may give several ways in, each from its own
  starting point ("From the valley 3 Std. 30 Min., from the hut 0:15 Min.", "From Les
  Etages allow a few hours; or sleep at the Refuge du Soreiller, 20 minutes from the
  base", "Either from the Chalets de Bises ... Or via the Chevenne chalets"). Then return
  **every one** in `ways` of the approach, never only one and never run together:
  `value` is the page's own words for that approach, `quote` the passage that holds them,
  `from` the place it starts from in the page's words, `time` its own time if the page
  gives one. With `ways` filled, the approach's own `time` is null: no time is chosen and
  none are added up. `text` still holds the whole passage. A page with one approach has
  no `ways`. A time in the heading ("Access 1h") does not mean there is one approach: read
  the text under it, and when it gives two ways in (two paragraphs starting "Either from
  ..." and "Or via ...", "2 possibilités", "two options"), return both in `ways`. The
  heading's time then belongs to a way only if the page ties it to that way ("1hr from the
  parking" at the end of the first one); otherwise it is left out of every way.
- The way DOWN from a route is not the approach: leave it out.
- `difficulty` of the approach: only when the page says in words how hard the approach is
  ("easy walk", "aproximación fácil", "an involved scramble"). The page's own words as
  `value` with the `quote`. Never work it out from a time or a distance. Else null.
- `flags` (route level): only when the page says in words that the route or its start is
  reached by boat or by swimming (`flag` "boat", `stated` "yes"), or says in words that it
  is not ("no boat needed": `stated` "no"), with the page's words (`value`) and the `quote`.
  Silence is never "no": omit `flags` or leave it empty when the page says nothing of it.

- Text fields (`gear`, `access_text`, `restriction_text`, `first_ascent`, `description`,
  pitch `description`, section `text`, `steps`, abseil `anchor`) are **copied verbatim**:
  one contiguous passage from the page, character for character. Do not join separate
  passages, do not summarise.

- **Every `quote` is copied verbatim** from the page: a short contiguous passage
  (a few words to one sentence) that contains the value. The value must be visible in
  its quote.
- **A field the page does not state is null** (or an empty list). Never guess, never
  fill from general knowledge, never infer from another route on the page.
- `language`: the language the page is written in (ISO 639-1), the hint may be wrong.

## Pictures

The input lists the pictures on the page with alt text, caption and nearby text. Tie a
picture key to a route, pitch, approach, parking or descent **only when its caption, alt
text or nearby text says what it shows** ("topo of pitch 3", "the descent gully"). An
untied picture is simply left out. Use the keys exactly as given.

## Input

```json
{{input}}
```

## Output

Reply with one JSON document only, no commentary, valid against this schema:

```json
{{output_schema}}
```

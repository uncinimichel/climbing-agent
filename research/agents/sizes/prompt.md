# Lengths and pitch counts of the routes on one climbing page

You read the cleaned text of one web page (or one guidebook page) and return ONLY sizes: each route's climbing length, its heights and altitudes, its stated pitch count and each pitch's length, exactly as written. Code checks every quote against the page text afterwards; anything whose quote is not found is thrown away.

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

## Values as written

- `length`: the climbing length of the route, the number and the unit as the page writes
  it ("155 m" gives 155 and "m"). **Only a length**: "300 m of climbing", "250 m, 8
  pitches", "Length: 120 m", "sviluppo 400 m". A height difference or an altitude is
  never the length, even when it is the only number on the page.
- `heights`: every height or altitude the page states, each under its own name, with its
  quote. Leave out what is not stated; never work one out from another.
  - `climbing_height`: vertical height of the climbing section ("Difficulties height
    difference", "Dénivelé des difficultés", "Dislivello delle difficoltà", "Wandhöhe").
  - `elevation_gain` / `elevation_loss`: height gain or loss of the whole outing.
  - `approach_height`: height gain of the approach.
  - `elevation_min` / `elevation_max`: lowest and highest altitude.
  - `climbing_start_elevation`: altitude where the climbing starts.
- `pitch_count`: only a count the page states ("4 largos", "6 pitches"). A pitch list
  alone is not a count; leave the count null and fill `pitches`.

- Per pitch: list EVERY pitch the page numbers (a pitch table row, "L3", "Pitch 3"), each
  with its length when the page states one and null when it does not. The list is how
  the number of pitches is known when the page states no count, so a pitch without a
  length is still listed. Never add a pitch the page does not number.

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

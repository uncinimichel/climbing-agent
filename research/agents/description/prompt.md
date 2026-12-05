# Routes on one climbing page: which they are and how the page describes them

You read the cleaned text of one web page (or one guidebook page) and return which climbing routes it describes, where each one is, and the page's own description of it. You return NO grades, lengths, pitch counts, descent, approach or gear: other agents read those. Code checks every quote against the page text afterwards; anything whose quote is not found is thrown away.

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

- `crag` and `sector`: the crag, tower, peak or cliff the route is on and the sector, face or part of it, as the page names them, each with its quote.
- `rock_type`: the rock the page names for this route or its crag ("granite", "calcaire",
  "gneiss", "Kalk"), in the page's words, with its quote. Null when the page names none.
- `climbing_type`: what the page calls the climbing on this route, in the page's own words,
  with its quote. It may name the kind (trad or "terrain d'aventure", sport or "deportiva",
  bouldering, aid or "artificial", top rope, deep water solo or "psicobloc", alpine, ice,
  mixed, snow, via ferrata or "Klettersteig", scrambling) and whether it is one pitch or
  several ("couenne", "grande voie", "via lunga", "Mehrseillängen", "big wall"). The value
  must stand word for word inside its quote, as ONE contiguous passage: never join words
  from two rows or two sentences ("Activités: escalade" and "Type de voie: grande voie"
  are two rows; give "grande voie", the row that names the kind or the form, not
  "escalade, grande voie"). When one passage names two things ("multi-pitch sport"), copy
  that passage.
  **Only words the page uses.** Never work it out from the grade, the gear, the bolts or
  the area: a page that does not name it gives null.
- `history`: the page's account of the route's history, copied verbatim as one contiguous
  passage (who attempted it, later ascents, how it got its name). The first ascent itself
  goes in `first_ascent`. Null when the page has none.
- `link_up`: set only for a link-up, to the names of the routes it joins, with the quote that says so.
- Per pitch: its number and its description, only as stated.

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

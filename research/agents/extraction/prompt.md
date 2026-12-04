# Extraction: routes on one climbing page, exactly as written

You read the cleaned text of one web page (or one guidebook page) and return every
climbing route it describes, as the page writes it. Code checks every quote you give
against the page text afterwards; anything whose quote is not found is thrown away.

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

- Keep the original language, units and notation. No translation, no conversion, no
  tidying beyond dropping surrounding punctuation.
- **Grades: the original first, then its parts.** This holds for the route and for every
  pitch.
  - `grade.original`: the passage that prints the grades, copied verbatim from the first
    grade to the last. It is one line ("TD+ II/X2 P2/E1 A1/7a>6a", "E2 5b", "6b+ (6a obl.)")
    or the adjacent rating rows of a fact box ("Global rating: D+ Free rating: 6a ...
    Exposure: E1"), labels included.
  - `grade.value`: the main difficulty grade inside it: the free-climbing grade when one
    is printed ("6b+ (6a obl.)" gives "6b+", "TD 6a>5c A0" gives "6a", "E2 5b" gives
    "E2 5b"); only when no free grade is printed, the overall grade ("AD").
  - `grade.parts`: every grade in the passage under the key of **its own scale**. Leave
    out what is not printed. Never convert, never fill one part from another.
    - `free`: each free-climbing grade with its system ("6a" french, "VI+" uiaa, "5.10a"
      yds, the "5b" of "E2 5b" uk_technical). Two systems printed side by side are two
      items. System null when the page does not make it clear. "V-", "V", "V+" are
      free grades in either system: french on a sport list that continues "6a, 6a+",
      uiaa beside VI and VII; null when the page does not show which.
    - `obligatory`: the hardest grade that cannot be avoided by pulling on gear ("6a obl.",
      the 5c of "6a>5c").
    - `aid`: A0 ... A5, C0 ... C5 (the A0 of "7b>A0" or "6a/A0").
    - `alpine`: the overall alpine grade (F, PD, AD, D, TD, ED with + or -, or the page's
      own letters such as WS, ZS, SS).
    - `british_adjectival`: M, D, VD, S, HS, VS, HVS, E1 ... (the E2 of "E2 5b").
    - `commitment` (I ... VI), `objective_danger` (X1 ...), `equipment` (P1, P1+ ...),
      `exposure` (E1 ...): Camptocamp-style ratings.
    - `other`: any other grade printed there (ice WI4, mixed M5, "R", "X").
  - `parts` is never empty: a plain grade such as "IV+" or "4c" is one `free` item.
  - The same symbol can belong to two scales. Decide from the label or the position on
    the line, never from the symbol alone: "E1" after a P rating or labelled exposure is
    `exposure`, "E1 5b" is `british_adjectival`; "D" beside a French grade on an alpine
    route is `alpine`, "D" on a British crag is `british_adjectival`; "II" labelled
    commitment is `commitment`, "II" as the climbing difficulty is `free` (uiaa).
- `grade.system`: the system of `value`, only when the page names it (UIAA, French,
  British, YDS...) or the notation can belong to one system only (for example "E2 5b",
  "5.10a"); else null.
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
- Per pitch: its number, length, grade and description, only as stated. A grade given for
  a single move ("one move of V+") is not the pitch grade. A grade list such as
  "5b, 6a, 6a+" is read position by position as pitches 1, 2, 3.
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

## Approach, parking, descent

- `approach` and `parking` are sections: the verbatim `text`, the `time` if stated,
  numbered `steps` (verbatim passages, in order), `pictures` and `map_features` with any
  coordinates or tracks the page states (copy numbers exactly; the quote must contain them).
- **Descent rule, zero tolerance.** A wrong abseil length or position can kill a climber.
  Every way down, every abseil (its position, length and anchor), the abseil count, the
  rope length, the stations and the descent line come **only** from the text, each with
  its own quote. **Never classify, summarise or interpret the descent**: every value is
  the page's own words or a number that is in the quote. If the page says "abseil the
  route" and nothing else, give that as a method and leave count, abseils and rope length
  null or empty. Never compute a count from a list, never assume a rope length from
  abseil lengths, never assume abseils match pitches. If anything about the descent is
  unclear, leave that part null. One unquoted descent fact makes the code reject the
  whole descent section.
- `methods`: each way down the page states, as a separate item; `value` is the page's
  own words for it (for example "Abstieg zu Fuß über den Normalweg", "3 doppie"), never a
  category such as "abseil" or "mixed" unless those are the page's words. Two stated ways
  down are two items. The code tags them itself from the words.
- `stations`: sentences that say abseil stations, anchors, rings or fixed gear exist on
  the descent ("dank vieler Abseilstellen", "soste attrezzate"), in the page's words. A
  station existing is **not** a statement that the descent is by abseil: do not put it in
  `methods` unless the page also says that is how you get down.
- Descent `map_features` have no kind: give the page's words as `label`, the quote and
  any stated coordinates. The code decides the kind from the words.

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

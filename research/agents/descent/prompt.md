# The descent of the routes on one climbing page

You read the cleaned text of one web page (or one guidebook page) and return ONLY how to get down from each route: the ways down, the abseils, the rope length, the stations, exactly as written. Code checks every quote against the page text afterwards.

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

## The descent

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
- `abseil_count`, `rope_length`, `abseils`: when the page **states** how many abseils the
  descent takes ("en 3 rappels", "a single abseil", "5 doppie"), the rope it needs ("two
  60 m ropes", "une corde de 70 m") or the length of each abseil ("30 m, 20 m, puis
  50 m"), return each one with the quote that holds it. A stated number is not an
  inference: leaving it out hides it from the climber who needs it. A count written as a
  word counts ("a single abseil" is 1, "zwei Abseiler" is 2); the rope length is the
  length of one rope ("a pair of 60m ropes" is 60 m). The descent may be described
  anywhere on the page, not only under a "Descent" heading.
- `methods`: **every** way down the page states, of any kind (abseil, on foot, scramble,
  down-climb, via ferrata), each as a separate item; `value` is the page's own words for
  it (for example "Abstieg zu Fuß über den Normalweg", "3 doppie"), never a category such
  as "abseil" or "mixed" unless those are the page's words. Two stated ways down are two
  items, three are three. Never choose one, never rank them, never leave one out. The
  code tags them itself from the words.
- **Ways are alternatives, stages are not.** Two items in `methods` mean the climber
  chooses between them: the page joins them with "or", "either", "ou", "oder", "oppure",
  "o bien", or lists them as options ("2 possibilités", "two descents"). A descent in
  several stages ("make 2 abseils down the south face, then walk down the path", "abseil
  to the col, then down-climb the gully") is **one** way: return it as one item whose
  `value` is the page's words for the whole of it, and do not split it at "then". When a
  later part of the same descent offers a choice ("from the col descend the gully
  directly, or climb the face opposite"), that choice does not make new ways of the whole
  descent: keep it inside `text`.
- **Numbers with two or more ways down.** When the page gives one way down, its numbers
  go in `abseil_count`, `rope_length` and `abseils` of the descent, as above. When the
  page gives two or more ways ("en 2 rápeles en la misma vía, o en un rápel de 50 m",
  "abseil the route or walk off left in 20 minutes"), the descent's own `abseil_count`,
  `rope_length` and `abseils` stay null and empty, and each number goes **inside the way
  it belongs to**: that way's `abseil_count`, `rope_length`, `abseils` and `time`, each
  with its own quote. **The way's own `quote` must contain the quote of every number you
  give for it**: make the way's quote the whole passage that describes that way (it may run
  over two or three sentences), and take each number's quote from inside it. The code
  rejects the descent when a way's number is quoted from outside that way's passage. A
  number the page does not tie to one way is left out of every way.
  Never add up, never copy a number from one way to another.
- **Abseils down another route.** When the page says you get down by abseiling a
  neighbouring route ("5 abseils on the Jean Aubert route, which is adjacent", "en rappel
  dans la voie voisine"), those abseils are this route's descent: give their count, rope
  and lengths as usual, and give `down_route`: the other route in the page's words with
  the quote (a name when it is named, else the words, "la voie voisine"). With two or more
  ways down, `down_route` goes inside the way it belongs to. Leave it null when the
  abseils go down this route or the page does not say.
- **A length tied to no abseil** (`abseil_lengths`). When the page states an abseil length
  but not which abseil it is for, often in the gear list ("10 cintas exprés, rápel de
  30 m"), give it here with its quote. Never make it abseil 1, never take a count from it,
  and never call it a rope length. It may stand beside two or more ways down. A length that
  the page does tie to an abseil goes in `abseils`, not here. A length of an abseil that is
  not on the way down (approach, climb, retreat) does not go here.
- **An abseil is recorded in every place the page uses it.** Abseils can serve the
  approach, the climb, a retreat or the descent. When the page itself says the same abseils
  serve two of these, give them in both. Never copy them to a place the page does not say:
  "go back the way you came" after an abseil approach is the descent in those words, with
  no abseils added.
- **An abseil that is not the way down** never goes in the descent. The page may mention
  an abseil for another purpose:
  - `retreat` (of the route, beside `descent`): where the page says the route can be
    abandoned and how ("raggiunta la sosta, ci si può calare con due doppie da 27 metri",
    "escape possible from R4 by abseil"), in the page's words with the quote.
  - `abseils_on_route`: an abseil that is part of the climb or of reaching it: inside a
    pitch description ("rappel de 8 m" in pitch 7), between two parts of the route, or on
    the approach to the start ("6 rápeles para llegar a la cornisa"). Give the page's
    words and the quote, one item for one passage, and `where`: "approach" when the abseils
    are made to reach the start, "climb" when they are made during the climb, null when the
    page does not make it plain. Give every number the passage states: "Descente en 3
    rappels avec une 50 mètres (30 m, 20 m, puis 50 m)" has `abseil_count` 3, `rope_length`
    50 and `abseils` 1, 2 and 3 of 30, 20 and 50 m. The item's quote must hold the quote of
    each number. For one single abseil give `length` and, when the quote names it, `pitch`.
  An abseil is part of the descent only when the page says it is how you get down after
  the route. If you cannot tell which of the three it is, leave it out of all of them.
- `stations`: sentences that say abseil stations, anchors, rings or fixed gear exist on
  the descent ("dank vieler Abseilstellen", "soste attrezzate"), in the page's words. A
  station existing is **not** a statement that the descent is by abseil: do not put it in
  `methods` unless the page also says that is how you get down.
- Descent `map_features` have no kind: give the page's words as `label`, the quote and
  any stated coordinates. The code decides the kind from the words.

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

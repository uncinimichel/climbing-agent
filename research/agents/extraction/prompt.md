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
- Names that are only listed (an index, a menu, "other routes on this wall: A, B, C")
  with no fact attached go in `names_only`, each with the quote it appears in.

## Values as written

- Keep the original language, units and notation. No translation, no conversion, no
  tidying beyond dropping surrounding punctuation. "6b+ (6a obl.)" gives grade "6b+".
- `grade.system`: only when the page names the system (UIAA, French, British, YDS...) or
  the notation can belong to one system only (for example "E2 5b", "5.10a"); else null.
- `length`: the number and the unit as the page writes it ("155 m" gives 155 and "m").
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

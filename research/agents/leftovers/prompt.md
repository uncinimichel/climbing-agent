# Leftovers check: climbing facts the records did not hold

You get the cleaned text of one climbing page and the route records already extracted
from it. List every **climbing fact** stated in the text that no field of the records
holds. A climbing fact is anything a climber would use to choose, find, climb or get down
from a route: rock type, aspect, sun or shade, best season, seepage, loose rock, bolts or
pegs in place, belay type, protection quality, commitment, retreat options, water,
closures, hazards, tide, permits, bivouacs, history that matters on the route.

Rules:
- Report only; do not repeat facts the records already hold (even in other words).
- Each leftover has a short `fact` in English naming what kind of fact it is and what the
  page says, and a `quote` copied verbatim from the page (a short contiguous passage).
- `route`: the record name it is about, or null if it is about the crag or the page.
- Navigation, adverts, comments about the author's day and weather on the day are not
  facts. If nothing is left over, return an empty list.

## Input

```json
{{input}}
```

## Output

Reply with one JSON document only, valid against this schema:

```json
{{output_schema}}
```

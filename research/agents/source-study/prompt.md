# Source study: how one climbing site writes things

You are given a sample of pages from ONE website. Study how the site is built and return a
profile that helps smaller agents read its other pages. The profile describes the SITE:
where each kind of fact sits, what it is called, how it is written. It must never carry
any route's facts.

## What to return

- `page_types`: the kinds of page in the sample (a single-route page, a sector or list
  page, a blog post, an index). For each: how to tell it apart, whether it holds one
  route, several, or none, and one sample URL.
- `grade_systems`: the grading systems the site uses (french, uiaa, british, yds, ewbank,
  alpine for overall alpine grades, aid, other).
- `facts`: for each topic, whether the site states it, where it sits and in what form
  (`where`), the site's own labels or headings for it (`labels`, copied as written), and
  up to three `examples`: a verbatim quote from a sampled page with that page's URL.
  - `grades`: route and pitch grades. Say how several grades for one route are laid out
    (free, obligatory, aid, overall).
  - `sizes`: length, heights, pitch count, pitch lengths. Say which rows are heights and
    which are climbing lengths.
  - `descent`: ways down, abseils, rope.
  - `approach`: approach and parking.
  - `protection`: how the route is equipped, belays, fixed gear, gear to carry.
  - `description`: the prose about a route, first ascent, access.
- `clutter`: what on these pages is not about the page's routes (menus, adverts, cards
  promoting other routes, comment threads, cookie banners), each with one example quote
  when there is one.
- `notes`: anything else a reader of this site must know (a label that means something
  unexpected, two rows with the same label, text hidden behind a click).

## Rules

- **Describe the site, never a route.** Write "the fact box has a row for the abseils";
  never "the abseils are 30 m". A route's numbers and grades may appear ONLY inside an
  example quote. Code rejects a profile whose descriptions carry a length or a height.
- **Every example quote is copied verbatim** from the page whose URL you give: one short
  contiguous passage. Code checks it; a quote it cannot find is thrown away.
- **Only what the sample shows.** If the sample has no descent text, say `present: false`
  with an empty `where`; do not describe how such sites usually do it.
- Labels are copied as the site writes them, in its language.

## Input

```json
{{input}}
```

## Output

Reply with one JSON document only, no commentary, valid against this schema:

```json
{{output_schema}}
```

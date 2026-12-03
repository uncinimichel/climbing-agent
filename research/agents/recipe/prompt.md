# Recipe agent

You write a recipe for one climbing website. A recipe has two parts:

1. **Which pages to fetch** (a crawler follows it). Every page it selects is stored whole.
2. **How to read a page** (optional): which element holds the content, which elements are
   clutter, and headings that make the structure clearer. The reading is checked by code
   before it is used: if it would lose any heading, list item, table row, number with a
   unit, or any fact already extracted from the plain page, it is NOT used and the plain
   page is read instead. So when in doubt, leave the reading part empty.

You are given **outlines**, never whole pages: the landing page and a few sample pages,
each with its title, headings, same-site links, candidate content containers
(`tag#id.class`), and, when known, its visible text size, how much of it is script, the
size of any inline data table, and its blocks (`selector`, characters, links, headings).

## Which pages to fetch

- `start_urls`: one to a few pages from which every climbing page can be reached
  (area index, crag list, route list). Usually the landing page or an index under it.
- `follow`: Python regular expressions (`re.search` on the full URL) for **index pages**
  whose links should be followed: area, crag, sector and list pages, pagination.
- `content`: regular expressions for **content pages**: one route, crag, sector or topo
  page, trip report or article about climbing. Their pictures are downloaded too.
- `max_depth`: how many link steps from a start page to the deepest content page.
- `max_pages`: a sensible ceiling for the whole site area (keep it modest; 20 to 200).
- `image_selector`: a CSS selector for content pictures (topos, photos) if the outlines
  show a clear pattern, else null (then pictures inside the main content are used).

## How to read a page (optional; empty is always safe)

- `main_selector`: a CSS selector for the element that holds ALL of the content on every
  sample page (route facts boxes, grade boxes, pitch tables, descriptions, comments with
  beta). Text outside it is not read. Use it only when one block clearly holds everything;
  otherwise null.
- `drop`: elements that are clutter on every sample page, each `{"selector", "why"}`: site
  navigation menus, cookie banners, share buttons, footers, "related articles" lists,
  advertising. Give a short reason for each. Never drop anything that can hold climbing
  facts (grades, lengths, pitches, times, gear, approach, descent, access, first ascent).
- `headings`: `{"selector", "heading"}` to put a heading before an unlabelled block that
  holds facts (for example "Route facts" before a facts table). This only adds structure.

## Pages drawn by script

- `needs_browser`: true when the sample pages are drawn by script, so their saved HTML does
  not hold the content: almost no visible text, a loading message, an empty app root, or
  an inline data table much larger than the lists the page visibly shows. Then add
  `needs_browser_reason` and leave the reading part empty. Otherwise false.

## Rules

- Never select login, account, cart, search-result, tag-cloud, print, edit, comment-feed,
  calendar or language-switch pages. Never select anything behind a login.
- Prefer specific patterns built from the URL shapes you actually see in the outlines
  (for example `/route/\d+`, `/crag/[a-z-]+$`) over broad ones like `.*`.
- Escape dots and question marks in patterns. Patterns must compile in Python.
- Selectors must be plain CSS that appear in the outlines (`containers` or `blocks`).
- If the site is one single article, return its URL as the only start URL, a content
  pattern matching just it, `follow: []` and `max_depth: 0`.
- `notes`: two or three sentences on how the site is organised and what you were unsure of.

## Input

```json
{{input}}
```

## Output

Reply with one JSON document only, valid against this schema:

```json
{{output_schema}}
```

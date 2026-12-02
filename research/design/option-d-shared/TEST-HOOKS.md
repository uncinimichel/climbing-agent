# Option D test hooks

The three variants (`option-d1-top-to-right`, `option-d2-right-rail`,
`option-d3-top-compact`) share one script, so every hook below has the same name
in all three. Select with `[data-test="name"]`. Numbered hooks are 1-based
unless noted.

## Page state

| Attribute | Values |
|---|---|
| `body[data-screen]` | `home`, `brief`, `survey`, `roster`, `capture`, `extract`, `match`, `normalise`, `review`, `publish` |
| `body[data-pipeline]` | `top` (full bar on top), `compact` (one line on top), `right` (vertical bar), `rail` (thin vertical bar) |
| `body[data-variant]` | `d1`, `d2`, `d3` |
| `body[data-anim]` | present while the pipeline is animating (D1 top to right); wait for it to go |
| `window.__D` | `{S, render, act, variant}`: state and actions, for debugging only |

Deep link, for screenshots and tests (the hash is read once on load, so reload after changing it):
`index.html#screen=review&theme=dark&pl=min&focus=descent&pick=quote&sel=3&filter=books&cap=queue&pub=sg&reviewDone=1&group=5`.
`pl=min` reduces the pipeline, `pl=max` expands it.

## Global (every screen)

| Hook | Control |
|---|---|
| `nav-home` | Inbox button at the head of the pipeline |
| `stage-brief` … `stage-publish` | The nine stage buttons (`stage-brief`, `stage-survey`, `stage-roster`, `stage-capture`, `stage-extract`, `stage-match`, `stage-normalise`, `stage-review`, `stage-publish`). Each also carries `data-stage` and `data-state` (`done`, `need`, `running`, `waiting`); inside it, `[data-role=name]`, `[data-role=state]`, `[data-role=count]`, `[data-role=glyph]` |
| `pipeline-collapse` | Reduce the pipeline (present while it is expanded) |
| `pipeline-expand` | Expand the pipeline (present while it is reduced; same button, renamed) |
| `nav-back` | Return chip in the header, shown after a jump (review to roster) |
| `theme-auto`, `theme-light`, `theme-dark` | Theme switch |
| `work` | The work area (all panels) |

## Home (inbox)

| Hook | Control |
|---|---|
| `inbox-item-survey`, `inbox-item-recipe`, `inbox-item-queue`, `inbox-item-match`, `inbox-item-review`, `inbox-item-publish` | Inbox rows, sorted by work unblocked; `survey` is the top item |
| `home-pin-review`, `home-pin-match`, `home-pin-publish` | Map pins for routes with a decision waiting |
| `research-tre-cime`, `research-mournes`, `research-puig` | Research list (only Tre Cime is drawn) |
| `new-research` | Opens the brief |

## Brief

| Hook | Control |
|---|---|
| `brief-place` | Place input |
| `brief-found-1`, `brief-found-2` | Place matches |
| `brief-radius` | Radius slider (1 to 6 km), redraws the map circle |
| `brief-lang-it`, `brief-lang-de`, `brief-lang-en`, `brief-lang-fr` | Language toggles |
| `brief-start` | Start research |

## Survey

| Hook | Control |
|---|---|
| `lead-filter-all`, `lead-filter-open`, `lead-filter-books`, `lead-filter-perm` | Filters: all, to decide, books to buy, ask first or blocked |
| `books-list` | The books-to-buy table (shown when the books filter is on) |
| `book-1` … `book-3` | Rows of that table, open the lead |
| `lead-1` … `lead-18` | Leads, in list order |
| `lead-approve`, `lead-park`, `lead-reject` | Decision on the open lead (moves to the next) |
| `lead-add-input`, `lead-add` | Add a link (sample only) |

## Roster

| Hook | Control |
|---|---|
| `roster-pin-1` … `roster-pin-16` | Map pins, linked to the rows (hover lights both) |
| `roster-route-1` … `roster-route-16` | Route rows |
| `roster-filter-mp`, `roster-filter-grade`, `roster-filter-two` | Per-route search filters |
| `roster-tick` | Tick a single-pitch route for per-route search |
| `roster-open-draft` | Open the route's draft in review (route 1) |
| `roster-to-queue` | Open the search queue in capture |

## Capture

| Hook | Control |
|---|---|
| `capture-item-queue`, `capture-item-recipe`, `capture-item-hut`, `capture-item-video`, `capture-item-gbA`, `capture-item-db1` | Items in the capture list |
| `capture-sample-1` … `capture-sample-3` | Recipe samples |
| `recipe-approve`, `recipe-send-back` | Recipe decision |
| `queue-start`, `queue-edit-roster` | Search queue decision |

## Extract, normalise

| Hook | Control |
|---|---|
| `extract-record-1` … `extract-record-6` | Native records |
| `normalise-draft-1` … `normalise-draft-6` | Drafts |
| `normalise-translate` | Show or hide machine translations |

## Match

| Hook | Control |
|---|---|
| `match-group-1` … `match-group-6` | Proposed groups; group 6 is below the threshold |
| `match-confirm`, `match-reject` | Decision (auto-opens the next waiting group) |
| `match-next` | Next group without deciding |
| `match-map-1` … `match-map-3` | Selects for mapping by hand (group 6 only) |
| `match-map-save` | Save the hand mapping |

## Review

| Hook | Control |
|---|---|
| `evidence-tab-A`, `evidence-tab-B`, `evidence-tab-C`, `evidence-tab-S`, `evidence-tab-map` | Evidence tabs: guidebook A (page photo), blog A (web page), database 1 (record), Dan's descent sketch (picture), map |
| `evidence-translate` | Show or hide the machine translation of the evidence |
| `review-field-length`, `review-field-grade`, `review-field-pitches` | Disagreement blocks (regions) |
| `review-field-<k>-focus` | Focus that field (the evidence follows) |
| `review-field-<k>-pick-1` … `-pick-3` | Pick a source value (`review-field-grade-pick-1` = VI per guidebook A). `review-field-pitches-pick-3` is the **counted, not stated** total |
| `review-field-<k>-both` | Keep two attributed values |
| `review-field-<k>-own`, `review-field-<k>-own-input`, `review-field-<k>-own-save` | Type your own value |
| `review-field-<k>-translate` | Show or hide machine translations for that field |
| `review-agreed-toggle` | Expand the agreed fields |
| `review-pitch-1` … `review-pitch-14` | Pitch strip |
| `review-approach` | Show the approach on the evidence map |
| `review-to-roster` | Jump to the roster map with this route selected (sets `nav-back`) |
| `review-draft-next` | Next draft (sample: only Spigolo Giallo is drawn) |
| `publish-open` | Finish review and open publish |
| `descent-ledger` | The descent ledger panel |
| `descent-row-method`, `-abseils`, `-anchor1`, `-rope`, `-line`, `-anchors`, `-bad` | Ledger rows; `abseils`, `anchors`, `bad` start empty |
| `descent-use-quote`, `descent-use-picture`, `descent-enter` | Actions on the focused empty row (only one row shows them) |
| `descent-quote-0` … `descent-quote-4` | Descent clauses in the evidence panel, in page order, none preselected (`descent-quote-3` = “con sei calate da 25 m”) |
| `descent-picture-0` … `descent-picture-2` | Regions of the descent sketch |
| `descent-value` | The fact, typed by the person (never prefilled; focused after a quote or picture is picked) |
| `descent-note` | “How do you know?”, required for a curator entry |
| `descent-save`, `descent-cancel`, `descent-pick-cancel` | Save or cancel |

## Publish

| Hook | Control |
|---|---|
| `publish-route-cr`, `publish-route-sg` | Ready routes |
| `publish-trail-1` … `publish-trail-3` | Lineage trails |
| `publish-checklist` | The checklist (region) |
| `publish-check-descent` | “I have read the descent section” tick, required |
| `publish-confirm` | Publish (disabled until the checklist passes) |
| `publish-back-review` | Back to review, shown while disagreements are open |

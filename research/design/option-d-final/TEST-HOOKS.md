# Design D final: test hooks

`option-d-final/` keeps the hooks of D1–D3 (same names, same meaning) except where
noted under **Changed in the final**. Select with `[data-test="name"]`.
Numbered hooks are 1-based unless noted.

## Changed in the final

| Hook | Change |
|---|---|
| `pipeline-collapse`, `pipeline-expand` | **Removed.** Replaced by `pipeline-detail`, a labelled header button: “Show stage detail” / “Hide stage detail”. `aria-pressed` says which. On top it switches one line ↔ two lines; on the right it switches the narrow bar ↔ the wide bar. |
| `pipeline-dock` | **New.** Header button “Dock right” / “Dock top”. Remembered in localStorage key `research-desk-d-final` (`{dock, detailTop, wideRight}`). |
| `pipeline-legend`, `legend-popover`, `legend-close` | **New.** Legend button in the header, works in every pipeline state. `pipeline-legend-inline` is the legend inside the wide right bar. |
| `shortcuts-open`, `shortcuts-popover`, `shortcuts-close` | **New.** Footer “? All shortcuts” (also the `?` key). The footer shows as many shortcuts as fit, current screen first. |
| `status` | **New.** Footer status line; replaces the floating toast so nothing covers an action. |
| `descent-quote-0` … `-4` | Now whole-line buttons. One click records the statement's own words as the fact (in its language, attributed, with the reviewer's name); no typing, no `descent-save` for quotes. |
| `descent-undo` | **New.** Undo on the row just recorded. |
| `descent-row-translate` | **New.** Machine translation of a recorded quote, behind a click. |
| `descent-show-map` | **New.** “Show descent on the map” link in the evidence panel (the panel no longer switches tabs by itself). |
| `descent-value`, `descent-note`, `descent-save` | Only for “Enter as curator” (value plus the required note) and “Use a picture” (value after marking a region). |
| `evidence-collapse`, `evidence-expand` | **New.** Collapse the review evidence panel to a 44 px tab strip and back; in the strip, `evidence-tab-*` reopen it on that tab. |
| `lead-position` | **New.** “Lead 5 of 18 · first of 10 undecided”. |
| `book-shop-1` … `-3`, `book-shop` | **New.** Shop link per book (sample URLs) in the books table and in a book's lead detail. |
| `publish-descent`, `publish-descent-empty` | **New.** The descent facts as they will be published, with the sign-off `publish-check-descent` inside the same box; empty facts are a neutral warning row. |
| `pipeline-width` | **New (fix round).** Header button “Narrow bar” / “Wide bar”, shown only when docked right. Stage detail and bar width are separate settings; docking changes neither. |
| `inbox-headline`, `inbox-count-<id>` | **New.** Inbox headline (“22 decisions waiting”) and each row's count. One unit everywhere: decisions waiting for a person. Badge = headline = sum of the stage counts. |
| `finish-note` | **New.** Beside `publish-open` when disagreements are open; the button then reads “Finish with N open”. Such a route is never counted as ready. |
| `match-undo`, `match-decided` | **New.** After Confirm / Reject / Save mapping the group stays on screen with “✓ Confirmed by Michel”, Undo, and `match-next` (“Next group”, focused). Match no longer jumps to the next group by itself. |
| `review-field-<k>-undo` | **New.** Undo on a decided field. |
| `descent-recorded-note` | **New.** “Recorded as written by the source (Italian). Not converted to numbers.” |
| `publish-blockers` | **New.** Every reason publishing is blocked, in one live list beside `publish-confirm`; Shift+Enter when blocked repeats it in `status`. |
| `book-buy-1` … `-3` | **New.** “Buy” link on each book row in the Survey list. |
| keys | `u` undoes the last decision (match decision, field pick, descent fact). After `q` focus is on the first statement; ↑ ↓ move, Enter records, Escape cancels with a status message. |
| `title` on stages | The floating tooltip is gone (it covered headings); each stage's full state line is in `title` and `aria-label`. `body[data-fit]` can now be 0 to 4 (3 = the word “Inbox” hidden, 4 = need words hidden). |
| `nav-back` | Now appears on every detour from the draft under review (any stage, the inbox, the roster map), until you return to it. |

## Page state

| Attribute | Values |
|---|---|
| `body[data-screen]` | `home`, `brief`, `survey`, `roster`, `capture`, `extract`, `match`, `normalise`, `review`, `publish` |
| `body[data-pipeline]` | `line` (one line on top, default), `top` (two lines on top), `right` (wide right bar), `narrow` (104 px right bar) |
| `body[data-dock]` | `top`, `right` |
| `body[data-fit]` | words dropped to fit the one-line strip: `0` none, `1` state words of stages that do not need a person, `2` tighter spacing, `3` the word “Inbox”, `4` need words too |
| `body[data-variant]` | `final` |
| `window.__D` | `{S, render, act, variant}`: state and actions, for debugging only |

Deep link, for screenshots and tests (the hash is read once on load, so reload after changing it):
`index.html#screen=review&theme=dark&dock=right&pl=min&focus=descent&pick=quote&filter=books&cap=queue&pub=sg&reviewDone=1&reviewSeen=1&group=5&ev=collapsed&recorded=3`.
`dock` overrides the remembered dock; `pl=min` hides stage detail (and narrows the right bar), `pl=max` shows it (wide bar); `bar=wide|narrow` sets the right bar alone; `recorded=3` opens review with quote 3 already recorded.

## Global (every screen)

| Hook | Control |
|---|---|
| `nav-home` | Inbox button at the head of the pipeline |
| `stage-brief` … `stage-publish` | The nine stage buttons (`stage-brief`, `stage-survey`, `stage-roster`, `stage-capture`, `stage-extract`, `stage-match`, `stage-normalise`, `stage-review`, `stage-publish`). Each also carries `data-stage`, `data-state` (`done`, `need`, `running`, `waiting`) and `data-tip` (the full state line shown on hover or focus); inside it, `[data-role=name]`, `[data-role=state]`, `[data-role=count]`, `[data-role=glyph]`. For a stage that needs a person the count is the open count and the state words say what is open (“10” “to decide”) |
| `pipeline-detail` | Show / hide stage detail |
| `pipeline-dock` | Dock right / dock top |
| `pipeline-legend` | Legend |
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
| `descent-quote-0` … `descent-quote-4` | Descent statements in the evidence panel, in page order, none preselected; one click records that statement's words (`descent-quote-3` = “con sei calate da 25 m”) |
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

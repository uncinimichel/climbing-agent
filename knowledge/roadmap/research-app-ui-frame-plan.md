# Research app: one frame for every stage (plan)

Status: reviewed by the implementing session against b3810e53 on 2026-12-12; its changes are folded in below. Step 1 may start.
Mockup: `research/web/experiments/workflow.html` (sample data only, untracked).

## Goal

A person who has never seen the app can open a research and work from Brief to Publish without
reading an explanation first. Every screen has the same frame, so it is learned once. The work
inside the frame differs by stage, because the stages differ.

## What Michel has agreed

1. Three panels on every screen: steps of the stage (left), the work (middle), what you look at
   while you work (right). No decision buttons on the right; the picture lightbox, quote
   navigation, external links and map drawing stay usable there.
2. The top bar shows the nine stages as stations on one line: done, current, not yet. No counts
   and no cut-off text in it.
3. The middle panel changes with the kind of work. Four kinds: decide, fill in, tick a list,
   start a run. A stage that needs nothing from him says so and offers Continue.
4. One action bar pinned at the bottom of the middle panel, main button first.
5. Previous and next by buttons and by the left and right arrow keys, on every screen.
6. One set of tags that are also the filters: click a tag on an item or in the chip row.
7. Less on screen: one sentence above the work, one warning per screen, secondary actions behind
   one menu, no file paths or run ids in the working view.

## What must not change (from the implementing session)

These are checked at every merge. A simpler screen may not drop any of them.

- Human key: `api.js call()` stays the only door. The key lives only in that tab's
  sessionStorage, is never prefilled or logged. "signing as ..." stays in the footer.
- Person-only actions stay one explicit action each. No new bulk button or held key may fire
  them in a loop; the one bulk action that exists (leads, "Approve the N allowed") stays behind
  its confirm dialog. Continue, next, previous and the arrow keys never write anything and never
  start a run. On a "start a run" screen `a` may open the plan dialog but never confirms it.
- "Done, nothing needs you" is derived from the inbox items and the stage state together. A
  stage whose run never happened or failed is not done.
- `frame()` makes no calls. Every new read action is added to `READS` in `api.js` and to the
  table in `perf.py`. Screen reads never go to the network.
- A click or arrow that only changes the selection does not rebuild the list or move the scroll.
- Warnings, descent, ungated marks and counts are never hidden behind a disclosure.
- A refused person-only action is never retried another way.
- Descent, abseils and ropes are never prefilled or suggested. The descent block has no default.
- Every value is shown with its quote and the capture it came from.
- Ungated output: list rows get one banner per screen instead of a tag per row. The per-field
  mark on a review draft stays, and the per-route acceptance at publish stays exactly as it is.
- Grades as written, never converted. "Not stated" is shown as not stated.
- Pictures keep their rights and credit tag; private ones stay marked; nothing is attached by
  the app.
- Out-of-date marks stay and are never fixed automatically.
- Every kind of fact is safety-critical, not only descent.
- Lineage (file, run, capture) is one click away, in a details drawer.
- Held-back test items are never shown outside the Agents screens they are on today.
- Every action that takes `seen_version` keeps passing it.
- No native alert or confirm apart from the existing key prompt.
- No schema or API change. If one turns out to be needed, stop and ask Michel.

## Design

### The frame (new `js/shell.js`)

One function owns the layout. A view hands it built elements and no longer makes its own panes.
It is called once per screen and returns handles; a change of selection updates parts through
the handles and leaves the work panel mounted.

```
frame({
  stage, step,            // which station and which step are current
  title, count,           // "Approve leads", {done, total}
  ask,                    // one sentence
  tags, filter,           // chip row; the same chips are drawn on items
  work,                   // the middle: an element the view builds
  beside,                 // the right panel: element, read-only
  actions,                // [{label, key, fn, tone, personOnly}], main first
  nav: {prev, next, pos}, // previous / next, position "3 / 107"
  menu,                   // secondary actions (run the survey, rebuild, archive)
  warning,                // at most one banner
  details                 // lineage drawer content
})
// returns { work, setBeside(el), setActions([...]), setNav({...}), setTitle(t), setCount(c),
//           setTags(tags, active), setWarning(w) }
// An action may be disabled with a reason ("already captured: nothing is asked of you").
```

- It keeps `rail()` as the left panel, changed to list the steps of the current stage in
  pipeline order with what is left in each. "Other stages" stays collapsed underneath.
- It draws the action bar and registers its keys through `setKeys()`, so keys are still ignored
  while typing.
- Left and right arrows call `nav.prev` and `nav.next`. They are ignored inside inputs,
  selects, textareas, dialogs (the lightbox too), details/summary and any Leaflet container.
  `j` and `k` stay as aliases.
- At the first or last item, previous and next go to the neighbouring step, then the
  neighbouring stage. This only changes the address; it never writes.

### Stages and steps (one table)

A client table `STEPS` replaces the three tables that drift today (`INBOX_LINK`, `RAIL_STAGES`,
`SCREEN_STAGE`). Each row: stage, step id, inbox kinds it covers, the view, the kind of work.

| Stage | Steps | Kind |
|---|---|---|
| Brief | Name the place | fill in |
| Survey | Leads to approve · Guidebooks · Sites to read yourself · Permissions · Site labels | decide |
| Roster | Choose routes · Other names | tick a list · decide |
| Capture | Search budget and start · Sources | start a run |
| Extract | Read the pages (automatic) · Pages that need a browser | start a run |
| Match | Matches to confirm · Groups by hand · Matches to recheck | decide |
| Normalise | Write the drafts (automatic) | start a run |
| Review | Fields · Descent · Position · Pictures · Audit findings · Crags · Out of date | decide · fill in |
| Publish | Checklist per route · Verify · Published routes | start a run |

Audit findings are steps of Review. Verify is a step of Publish. Rules and Agents stay outside
the nine. The help text is corrected to say this.

Names other files import from `app.js` are kept (`inboxHref`, `stageRank`, `href`, `setQuery`,
`setRest`, `go`, `rail`, `setKeys`, `refresh`, `state`, `stageHref`, `stageOf`). Every address
that works today keeps resolving; when a step gets a new address, `parse()` redirects the old
one. All `STEPS` rows go in during step 1 so later view merges do not touch the table.

The strip shows a state per stage from the same data as today (`stageStates()`), drawn as
stations. The counts move to the step list and the title. The full count stays in the tooltip.

### Keys

One set everywhere: `a` main action, `s` later, `x` no, arrows or `j` `k` to move, `?` help.
This replaces `a` `p` `x` on leads (`p` for park becomes `s`). Screens with more actions (review:
own value, descent, draw point) keep their extra keys, listed after the common ones. Match
(`c` `r` `m`) and site labels (`g` `x` `u`) move to the common keys where the meaning is the
same and keep the rest as extras. Taken globally: `t` `n` `?` `i`.

### Tags and filters

`chips(tags, active)` in the shell. Tags come from the item's own fields (state, kind, language,
permission, crag). The chip row always starts with All, then To do, Done, Later. The active
filter is kept in the address with `setQuery`, as leads does today. Changing step clears it.

### Counts

`inbox.list` items are the single source for anything called "waiting". The title of a step
shows `done of total` for that step only. Where a screen shows a larger set (all 172 leads), it
says what the set is ("172 found, 107 need you").

## Order of work

Branch `ui-frame` in a worktree. Small merges to main, each with the full suite green and a
browser pass on real data without pressing person-only buttons. Pull with rebase first. No stash.

1. **Shell.** `js/shell.js` with `frame()`, `chips()`, the action bar, navigation and `STEPS`.
   Strip redrawn as stations. No view moves yet; existing views keep working.
   Tests: strip has nine stations and no truncated text; arrows do nothing inside an input;
   a plain screen change still does not re-read the shell; `inbox.counts` and `inbox.list`
   agree for one research. Existing browser tests keep their selectors or are updated in the
   same merge.
2. **Small screens:** sitelabels, names, sources, crags.
3. **Leads and pictures.** The "What you are asked" box becomes the action bar; the right panel
   loses its decision buttons. Pictures become one row per picture grouped by source page, and
   the question becomes "which route, and where".
4. **Roster, Capture, Extract** become three stages with their own steps, using `runs.js`
   dialogs unchanged. Normalise likewise. The `?stage=` links redirect.
5. **Match.**
6. **Home and inbox.** One "Continue" button per research that opens the first step that needs
   him; the rest listed below. Fix "roster-7 undefined" in last runs. Cache `training.overview`
   in the client.
7. **Review, publish, verify.** Split review into steps (fields, descent, position, pictures)
   with no API change. Descent gets its own step with the page beside it. Publish checklist and
   verify keep their behaviour. This is the riskiest step and goes last among the stages; the
   list above is walked line by line before merging.
8. **Agents.** The queues move into the frame as steps. The overview shows "Waiting for you"
   first and the explanation collapsed. Rules gets the frame header only.
9. **Tidy.** Help text, theme switch into the avatar menu, glossary and "About this screen"
   blocks into help, old `shots/` removed or regenerated.

Each step is its own merge, checked in the browser in both light and dark. Steps 2 to 5 can be
done by separate agents once step 1 is in, provided none touches `app.js`, `shell.js` or `STEPS`.

## Notes from the review of step 1

- Until the other screens move into the frame, the strip shows state only and the count of each
  step is in the rail.
- `stepLink()` passes over steps done on the same screen. Going forward it lands on the next
  step where something waits (Michel, 2026-12-12); when nothing waits further on, on the plain
  next step.
- In the strip: green is done, amber needs you, the ring marks the current stage.
- `j` and `k` stay in the footer beside the arrows.
- Rebase on main before each merge; the daily report job commits there.

## Decisions for Michel

- Keys change from `a` `p` `x` to `a` `s` `x`.
- "Ungated" becomes one banner per screen; acceptance at publish is unchanged.
- File paths and run ids move into a details drawer.

## What was built (2026-12-12)

Every step went to main after a review by the implementing session and a green full suite.

In the frame: other names, site labels, route search, crags, leads, pictures (each picture
once under its page, from `web.page_pictures`), the route list, capture and extract (three
steps at `roster`, `roster?stage=capture`, `roster?stage=extract`), match, the list of
drafts, audit findings, one draft, the safety check, the publish checklist, and the agents
queues (with the agents' own navigation on the left and no panel beside). The research home
has one Continue to the first decision in pipeline order.

Rules that came out of the reviews and now hold everywhere:

- A key held down never acts twice. `app.js` ignores a repeating key unless it moves (the
  arrows, j, k); the frame guards its action keys as well.
- Keys: `a` the main answer, `s` the second, `x` no; arrows or k / j move. The help lists the
  keys these replaced.
- Next step lands on the next step where something waits; the left rail also lists the
  stage's steps that carry no count.
- On one draft, the action bar only opens other screens and carries no key; every decision
  stays in its card; the count is of disagreements settled, with the descent said in words
  beside it; no key can mark a descent fact (tested).
- A picture goes to the descent only through its own confirmation.
- The agents queues that hold held-back test items are looked at on made-up data only.

Left out, on purpose:

- The published map keeps its own layout.
- No row of section links on the draft screen: on every other screen that row filters.
- The agents overview and the single agent page are not in the frame.
- The map's own tools (finish a line, save a moved line) stay on the map.
- The front page (list of researches) and the brief (new research) screen are not in the frame.
- No CSS was deleted: the older layout rules are still used by the front page, the published
  map, Rules, the agents overview and the dialogs.

Added after the section above was written: the agents overview opens with what the screen is
for and one link to the first queue that waits; the agents queues keep their narrow-window
layout (under 900 px the navigation is not drawn and a link leads back).

Open for Michel: `research/web/experiments/workflow.html` (the mockup) is untracked; commit it
or remove it.

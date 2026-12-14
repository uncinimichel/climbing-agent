# Research app: UX walk after the frame rework (2026-12-13)

A test person went through one research on a throwaway copy of the data, by mouse: every
stage and step, then real decisions (leads, names, a match, a crag, pictures, a draft, the
publish checklist, the words queue). Recorded as a video. This is the fix list from it.

## The rule for words (Michel, 2026-12-13)

- **A source's words stay as written** through Extract, Match and the draft. They are
  evidence. Nothing here asks to change them.
- **They converge to one standard term for publishing.** The stage that converges them shows
  the standard term beside the source's words, so the person sees both and decides. Where an
  agent proposes the standard term, it is an agent like the others: it has tests and evals
  and can be trained.
- **The app's own words are not source text.** Labels, buttons and the names of things are
  the same on every screen at every stage.

## Fixes, in order

1. **Done: a decision took about 1 second to show.** The next item waited for the strip and
   the left list to be counted again. It now shows as soon as the list is read (0.2 to 0.4 s
   on Altea); the counts catch up behind. Leads, names, match, crags.
2. **Done: one system's name over a grade written in two notations.** Match showed "V+ y 6a+"
   with the system "French". The grade catalogue says V+ could be French written in roman
   figures (usual on Spanish topos) or UIAA, so the label is not proven wrong, but nothing
   on screen showed the doubt. Match now writes under the grade which symbols are not on the
   named scale and what they could be. Nothing is decided by code. Still to do: the same
   note on the draft and the roster, and a code check on the route agent's answer so the
   doubt becomes a training signal.
3. **Done: a left screen's keys on the next screen.** Leaving the pictures screen while it
   still read put its keys on the draft: the hints, and the keys themselves (`a` = on the
   route). A frame now sets keys only while it is on screen.
4. **The standard term beside the source's words on a draft.**
   - Climbing type: the draft shows "escalada deportiva"; the kind the catalogue reads from
     it (sport) is not shown beside it.
   - Grades: the roster writes "6a+ (french) · obligatory 6a · alpine TD", match writes
     "6a+ / French", the draft writes "6a+" with no system. One way to write a grade and its
     system, and one spelling of the system's name.
5. **Pictures.**
   - The pictures screen knows "Linked by a reader to: <route>" but does not pre-select it.
   - On a draft the pictures are a small strip cut off at the right, with no larger view.
   - While a picture loads, its box looks like a broken image.
6. **The app's own words, one each.**
   - The person: "human", "person" and "curator" are all used.
   - "Descent" and "Way down".
   - "Previous step / Next step", "Previous screen / Next screen", "Next draft".
7. **Plain words on the publish checklist.** It shows `descent.abseil_count`, `choice=type`,
   `verify.run`, `accept_ungated=true`. Also "ungated", "slug", "eval" on many screens.
8. **Numbers that do not agree on the leads screen.** "258" in the left list, "Found 285" on
   the chip, "65 of 350 decided" in the header, "1 / 19" in the pager.
9. **Screens not yet like the others.**
   - On Brief the left list shows the other researches, not steps.
   - Publish on the strip opens the full map, laid out differently.
   - The words queue has its buttons on each card, not in the bottom bar, and no a/s/x keys.
   - A draft has "Next draft" twice and two buttons for the publish checklist.

## Added 2026-12-14 (Michel started a new research and nothing happened)

10. **Done: Start research is one step.** The new-research screen saved the place and stopped;
    the survey had to be found under "Start a stage". Start now saves the place and starts the
    survey, and lands on the leads screen. When the survey agent has not passed its test the
    screen carries the ungated tick, so the person still says so. "Save the place without
    searching" stays as a quiet second choice. A place that was saved but never searched shows
    one button, "Start the survey…".
11. **Done: "Brief" is called "Place".** It is the settings of one research (place, radius,
    languages, route filter), not a step with work in it.
12. **Done: a place an existing research already covers is said before starting.**
13. **Settings in two places only.** Place: everything about one research. Settings:
    everything shared (today spread over Rules, Agents and the site decisions inside Survey).
    Layout to propose; not built.
14. **An agent's page has about 20 buttons** and the one that matters (run its test) sits in
    the middle. Make the next thing to do obvious.

## Bugs and gaps Michel reported on 2026-12-14 (Peak District research)

Kept as one list. "Done" means fixed, tested and pushed.

15. **Done: empty cards in Judge test answers.** Held-back answers were drawn as empty cards
    in a tab without the key. They are left out and one line offers "Type my key".
16. **Done: the top text of Judge test answers filled the screen.** Two short lines now; the
    long text is at the foot.
17. **Done: a picture case shows the site, page and route the picture came from.** No caption
    or alt text was kept with the 300 test pictures, so none can be shown.
18. **Done: guide page merged into topo line** (six picture kinds).
19. **Done: the front page manages researches.** Start a new one, remove one from the list,
    bring it back. Nothing is deleted from disk.
20. **Done: a running survey says what it is doing.** Same for the roster build (item 23).
21. **Done: "allowed" and "not read" for the same site.** UKClimbing and theCrag are allowed
    but were never read for the place; the screen said "the app cannot read this site".
22. **Done: the roster start names the databases it reads**, with ticks for UKClimbing and
    theCrag (possible once their lead is approved). The roster can also be started from the
    Leads screen menu. Before, nothing on screen could ask for them.
23. **Done: the roster screen said "built from the climbing databases over the brief's box".**
    Plain words now, and the run card shows the step while the build runs.
24. **Open: Peak District roster is almost empty (6 crags, 0 routes).** Cause found: only
    Camptocamp, OpenStreetMap and OpenBeta were read. They hold almost nothing for England
    (OpenStreetMap gave six crag names and no routes). UKClimbing and theCrag were approved
    but not read (item 22), and the circle is 6 km around one point while the Peak District is
    about 50 km across. To do: rebuild with UKClimbing ticked; say on the roster screen when
    an approved database was not read; warn when the standard databases return no routes.
25. **Open: a browser database is capped at 5 crags and 40 pages a run**, and the cap cannot
    be changed on screen. Too small for a place like the Peak District.
26. **Open: the same source listed several times on a crag** ("osm osm osm osm" on Bamford
    Edge).
27. **Open: "Irish climbing wiki" is an approved standard database on an English research.**
28. **Open: Capture start, search service box.** Two boxes are shown but "Search service
    (paid quota)" cannot be chosen. Either make it work or do not show it.
29. **Open: Capture start does not show the real usage.** Show how much of the subscription
    and of the paid quota is used and left, so the choice means something.
30. **Open: every limit of a stage should be tunable where the stage is started**, the same
    way as in Settings (crawl limits are there; roster caps, search counts, survey numbers
    are not). Goes with item 13 (settings in one place).
31. **Open: only Survey and Roster report progress.** Capture, Extract, Match and Normalise
    still show only seconds and counts.
32. **Open: the route search in Capture and Survey is a model call with no test and no gate**
    (found while drawing the architecture report).

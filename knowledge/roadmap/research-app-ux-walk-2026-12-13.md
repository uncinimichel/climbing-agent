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

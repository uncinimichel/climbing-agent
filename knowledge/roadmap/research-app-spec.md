# Research app spec — from "research this place" to a curated route

> **Purpose:** the design for one app that takes a place name and ends with human-curated,
> fully sourced route records. Agreed with Michel in a one-question-at-a-time grilling on
> 2026-12-01 (26 questions). Logged as decision #41 in [decisions.md](decisions.md).
> **Status:** 🔜 **Planned** — nothing here is built. First build is the thin slice in
> [Build order](#build-order).
> **Supersedes:** the Curation Studio as the curation interface (it stays running until
> the new review form can edit every existing route) and extends the `ingest/` CLI
> ([ingestion-plan.md](ingestion-plan.md), `ingest/README.md`).

## Principles

1. **Independent stages.** Each stage has one input contract and one output contract (files
   under the research folder), its own tests and evals, and can be run and improved alone.
2. **Share infrastructure only.** Storage, ids, the runner, the permission table and the
   eval harness are shared. Each stage keeps its own judgement (prompts, rules, gold sets).
3. **Nothing is lost.** Raw captures are stored verbatim. Everything derived can be rebuilt.
4. **Lineage end to end.** Every artefact carries the research id and the run that made it.
   A curated field traces back to the page, picture or person it came from.
5. **No inference on descent.** See [The descent rule](#the-descent-rule).
6. **Humans publish.** Only records a human published are trusted (decision #32 stands).
7. **Local first, no extra cost.** Agents run through the `claude` command on the
   subscription, one at a time, saving to disk.

## Stages

| # | Verb | Produces (noun) | Done by | Uses a model |
|---|------|-----------------|---------|--------------|
| 1 | **Brief** | Research file: place, point, radius, id | Human | no |
| 2 | **Survey** | Leads, grouped by kind | Survey agent + default databases + human | yes |
| 3 | **Roster** | List of every known crag and route name | Database scrapers (code) | no |
| 4 | **Capture** | Raw pages, pictures, files, verbatim | Scrapers, site crawl, uploads | none (code) |
| 5 | **Extract** | Native record per route per source | Extraction + picture agents | yes |
| 6 | **Match** | Scored groups of records that are one route | Matching agent, human confirms | yes |
| 7 | **Normalise** | Draft: English, metres, ladder position | Code + a translation call | translation only |
| 8 | **Review** | Decisions per field | Human | no |
| 9 | **Publish** | Curated record, versioned | Human | no |

### 1. Brief

- Input: a place name. The app looks it up and puts a point on the map.
- The human sets a radius in kilometres (drive time from the point comes later; it needs a
  routing service). The radius is turned into a box for the scrapers and results are
  trimmed by distance.
- Opening a place mints the **research id**. One long-lived research file per place; every
  later action is a numbered run inside it.
- Languages default to the place's local languages plus English, editable in the brief.

### 2. Survey

- The survey agent searches the web and social media in each language. The default
  databases are always included. The human can add links, photos, books and notes.
- Leads live in one JSON file in the research folder. Each lead has a **kind** (database,
  website, social, search result, book owned, book to buy, upload), a language, a
  **permission status** (allowed, ask first, blocked — from robots.txt, terms and recorded
  permissions), a **rights label** (see [Rights](#rights)) and a **state** (found,
  approved, parked, rejected, captured, failed).
- **Nothing is scraped until a human approves the lead.** Default databases are pre-ticked.
  Ask-first sites stay parked with the contact recorded.
- "Books to buy" is its own list, so the climbing can be checked against a guidebook.

### 3. Roster

- Built deterministically from the database scrapers: the seven existing adapters
  (`ukc`, `thecrag`, `openbeta`, `climbook`, `camptocamp`, `falesiait`, `irishwiki`) plus a
  new OpenStreetMap adapter (from a filtered regional extract, not the public query
  server). Wikidata is used for name lookup only.
- Route names found later on crawled sites are added to the roster and the search loop
  runs again for them.

### 4. Capture

- **Databases:** hand-written deterministic scrapers. A changed site raises an error.
- **Search by name:** each roster route is searched by name in the local languages and
  English, across web, social and the human's own inputs. Pages found become leads
  attached to that route.
  - Every crag gets a crag-level search. Per-route search runs only for routes passing a
    filter set in the research file (default: multi-pitch) plus any ticked by hand.
  - Before running, the budget is shown ("about N searches of M remaining") and confirmed.
  - Searches run as a queue with a daily limit; it pauses and resumes over several days.
  - Two search backends behind one interface: the recorded search service (exact lineage,
    used for the per-route queue) and the agent's own web search (used in Survey). Free
    channels already tested (Reddit archive, theCrag feed) are used where they apply.
- **Every other site is crawled by code, with no agent and no per-site plan** (decided
  2026-12-03, replacing the recipe agent). When a page of a site is found, code looks for the
  other pages of that site worth capturing: the site's own page list (sitemap), searches
  restricted to the site, and a guided walk of its links, all steered by the crag and route
  names of this research. Every fetched page is stored whole and read the same way.
  - The limits (pages per site, link steps, site searches) are parameters of the capture
    run, set from the API, the web app or MCP. Defaults: 500 pages, 2 steps, 500 searches.
  - Pages with no grade and no climbing word are kept but not sent to Extract.
  - Approving a lead means approving that crawl of its site.
  - Books and uploads have a fixed built-in handling per input type (PDF, photo of a page,
    sketch).
  - No logins, no workarounds for blocks. A page that cannot be fetched is marked failed
    with the reason.
- **Storage:** raw HTML, images and files exactly as fetched. A cleaned text copy is
  derived for the extraction agent and can be regenerated at any time. Overlapping
  researches share captures by page address.

### 5. Extract

- Output: one **native record** per route per source page. Values stay as written
  (original language, units, grade plus grading system). Every field carries the quote or
  picture it came from. A field the source does not state is empty, never guessed.
- **Grades keep the original, then its parts** (decided 2026-12-04). The passage the
  source prints is always stored as it is. Beside it, each grade in the passage is stored
  under the name of its own scale: free grades (each with its system), obligatory, aid,
  overall alpine, British adjectival, commitment, objective danger, gear quality,
  exposure, and anything else printed. Two scales that share a symbol (E1, D, II) never
  collide, so a page that prints two systems keeps both. Nothing is converted at this
  stage. This holds for the route and for every pitch.
- **Heights keep their own names** (decided 2026-12-04). A height or altitude the source
  states (height of the climbing section, height gain, approach height, lowest and
  highest altitude) is stored under its own name. The route length is filled only from a
  climbing length the source states, never from a height.
- **Seen on sources, not yet in the record** (the discovery list, kept so nothing is
  forgotten; each needs a human's yes before it becomes a field):
  1. **Protection and gear in place** (wanted next, Michel 2026-12-04; it belongs with
     gear, not with the grade). How a route is protected: fully bolted, partly equipped
     ("semiequipada"), trad, aid; what fixed gear is on the pitches (bolts, pitons, pegs,
     threads and slings); what the belays are (bolts with chain or rings, pitons, or build
     your own). Common on the pages already captured: "equipada", "parabolt", "clavos",
     "reuniones con parabolt/cadena", "semiequipada", "desequipado".
  2. **Quality stars** (UKC, theCrag).
  3. **Comments, logged ascents and user beta** (UKC), kept apart from the page's own
     description.
  4. **Social signals:** grade votes, ascent styles, popularity.
  5. **Hedged or per-move grade remarks** ("free it would be about 6a/+?"): today they
     stay inside the description; never the route's grade.
  6. **Rope and logistics rows** (rope type and length, number of abseils as a fact-box
     row): descent facts, under the descent rule.
  7. **Sun and shade, topo number, season.** (Rock type, the kind of climbing and the
     route's history became fields on 2026-12-04, read by the description agent.)
- **Safety facts (decided 2026-12-04).** A wrong belay, abseil or length can kill. The
  strict rule that covers descent, abseils and rope length is widened to belays, anchors,
  pitch lengths and fixed gear: only the source's own words with a quote, never inferred,
  never resolved between sources by the app, and decided by a person. Built: the safety
  check (Verify) covers descent, protection and pitch lengths.
- **Tide and hazards are safety facts too (Michel, 2026-12-05).** "That's as important as
  the other stuff like the abseiling: a wrong tide timing and you can be trapped in the
  water." What a source says about the tide and the dangers it names (loose rock,
  stonefall, and so on) is kept in its own words, checked against the page by the
  verifier, and a red row blocks publishing like a descent fact. Aspect, sun, wind,
  seepage and season are not safety facts.
- **Source study, a stage of its own (approved 2026-12-04, not yet built).** Run once per
  new site: a frontier model reads a sample of its pages and writes a profile (where each
  fact sits, its grading system, how it writes descents, its clutter), proposes gold for
  a person to confirm, and tunes the cheaper agents against it. Until the site passes its
  own evals, what is read from it is marked as from an unproven source.
  8. **More that Camptocamp gives as its own fields** (seen 2026-12-05, not yet fields of
     the record): the shape of the terrain (ridge, pillar, face, couloir, goulotte,
     glacier), the style of the rock (slab, vertical, overhang, roof, crack or corner),
     the shape of the outing (loop, traverse, return the same way), glacier gear.
- **Kinds of climbing, forms and rocks** (2026-12-05). The record keeps the source's own
  words. A catalogue in code (`research/climbtypes.py`) names them with the codes of the
  project's data dictionary: the kind (trad, sport, bouldering, aid, top rope, deep water
  solo, alpine, ice, mixed, snow, via ferrata, scrambling), the form, which is a property
  and not a kind (single pitch, multi-pitch, big wall), and the rock. A kind is recognised
  from its word. One value is derived by Michel's rule: a route the guide says to bring
  nuts and cams for is trad, with or without some protection already in place.
- **All properties of a climb** are listed in `knowledge/data/climb-properties.md`.
- **Conditions and hazards** (built 2026-12-05). A seventh topic agent, `conditions`,
  reads aspect, sun, wind, tide, seepage, season and hazards as the page's own words;
  code tags them by keyword (`research/conditions.py`). Pass marks accepted by Michel on
  2026-12-05: aspect found 90%, aspect right 95%. On 91 held-back Camptocamp pages it
  scored 100% and 100%, but its gate stays closed until there is aspect gold from a
  second site; the other six questions have no gold yet.
- **The vocabulary is public and in step with the code.** `research/ontology.py` prints
  every code, word and pattern the code uses to
  `knowledge/data/climbing-ontology.md` (on the public site); a test fails when the page
  and the code differ.
- **Proposed words wait for a person in the app** (Michel, 2026-12-05). A value the
  catalogues recognise that is not in the data dictionary is a proposal
  (`research/vocabulary.py`). An independent agent, `vocabulary`, looks each one up on
  the web and reports whether it is an established term, with its sources; code lowers
  "established" to "not sure" unless two different sites support it. The report is
  advice. A person accepts, rejects or asks for more with a note on the Rules screen
  (`vocabulary.decide`, human only), and every research's inbox shows what waits. An
  accepted value enters the dictionary by a code change.
- **The schema grows during discovery.** When a source prints a kind of value there is
  no field for, a named field is added (with a human's yes) instead of forcing the value
  into an existing field. The aim is one schema that can hold every site's way of
  describing a climb, so normalising later is a mapping between named things.
- The record starts from the Costa Blanca route record (name, crag, sector, grade, length,
  pitch count, per-pitch list, gear, approach, descent, access and restriction text, first
  ascent, language, source address, evidence) and gains:
  - **Per pitch:** number, length, grade, description, pictures.
  - **Approach, parking and descent as full sections:** step-by-step text, their own
    pictures, and map features (parking, start of route, belay and abseil anchors,
    top-out, approach path, descent path). How to get down is explicit: walk off, scramble
    or abseil, with number and length of abseils.
- The database scrapers emit the same record, so every later stage sees one shape.
- The **picture agent** labels each image's kind (topo with line, diagram, guidebook page,
  route photo, approach photo, people, junk) and legibility. Tying a picture to a route,
  pitch or descent is done in extraction, which sees the caption and surrounding text.
- **The schema is under test, not assumed complete.** A leftovers check reads the raw page
  beside the record and lists climbing facts the record had no field for. Recurring
  leftovers become new fields (a human decision) and the gold set is updated.

### 6. Match

- The matching agent scores whether records from different sources are the same route. It
  must cope with names in different languages and with lengths, pitch counts and grades
  that disagree between sources.
- At or above the threshold: proposed as a group, shown with reasons, **confirmed by a
  human**. Below it: the human maps the records by hand.
- Manual mappings go back into the matching gold set and the agent is re-evaluated.
- Known failure to guard against: link-up pages folded into a single route (10.8% wrong
  merges on the Costa Blanca shortlist).

### 7. Normalise

- Code, not an agent: units to metres; each grade placed on one internal difficulty
  ladder.
- One small model call: translation to English, with the original kept beside it.
- The native grade is always stored and shown. The British technical equivalent is shown
  marked approximate. The adjectival part appears only when a source states it or a human
  sets it. The viewer can switch grading system.

### 8. Review

- One form per route, disagreements first. Each field is pre-filled with the
  best-supported value and shows how many sources agree. Disputed fields are open at the
  top with each source's value, original wording and a link to the capture. Agreed fields
  are collapsed. Pitches are reviewed pitch by pitch with their pictures.
- The human accepts, picks another source's value, or types their own. **A field may hold
  more than one attributed value** when the human cannot decide (100 m per source A,
  150 m per source B).
- Map features: stated coordinates and tracks are pre-seeded, with OpenStreetMap footpaths
  as a guide. Anything not stated is drawn by the human. Every point and line is marked
  "from source" or "placed by curator".

### 9. Publish

- Writes a new version of the curated record into the existing record store and key
  layout. It lists the uncurated records and human decisions it was built from.
- Uncurated records are never replaced or moved. Many uncurated versions (one per source,
  one per re-extraction) feed one curated route with its own version history.
- Versions: a version number inside the record, numbered files locally, S3 versioning in
  the cloud.

## The descent rule

Abseil positions, abseil lengths and counts, anchors, rope length needed and the descent
line come **only** from a source (with the quote or picture attached) or from a human.
They are never inferred, estimated or auto-resolved. Guidebook pictures with descriptions
and hand-drawn sketches are first-class sources. In evals this rule has **zero
tolerance**: one invented or altered descent fact fails the extraction run regardless of
its score. A wrong abseil position or length can kill the climber.

## Ids and storage keys

The research id is readable and built from place names; it never changes. The stage is a
folder around it, so any path shows the place, the stage and the source. The same layout
is used on disk locally and in S3.

```
research/<country>/<region>/<place>-<suffix>/
    brief.json
    leads.json
    roster.json
    capture/<source>/…        raw, private
    extract/<source>/…        native records
    match/…                   groups, scores, confirmations
    draft/<crag>/<route>.json normalised drafts
record/<country>/<region>/<crag>/<route>.json    curated (existing scheme, decision #40)
```

Every artefact carries `research_id` and `run` (for example `extract-2`). A curated record
carries the ids of the uncurated records it was built from and the actor of each decision.

## Agents

Five agents and one code step. Each agent is a plain folder: prompt, input and output
schema, tools it may use, gold set, pass mark. A small runner executes them one at a time
through the `claude` command and saves to disk.

| Agent | Input | Output | First gold set |
|-------|-------|--------|----------------|
| Survey | Brief | Leads | The 124 evaluated Costa Blanca sites (`ingest/research/costa-blanca/`) |
| Extraction | Cleaned capture | Native records | 40 Costa Blanca pages + leftovers check |
| Picture | Image | Kind, legibility | 300 Costa Blanca images |
| Matching | Records from several sources | Scored groups | 500 Costa Blanca match labels |

Why they are separate: each has a different input and a different way of failing, so each
needs its own gold set and score, and each can be re-run without the others.

### Evals: a hard gate

- Each agent has a pass mark on a held-back test set it never sees while being tuned.
- Any change to prompt, model or schema re-runs the eval. An agent that fails cannot feed
  drafts.
- Human review corrections flow back into the gold sets.
- Code parts (database scrapers, site crawl, unit and grade conversion) have ordinary
  tests.
- End-to-end gold: the five Dolomites climbs hand-written on multi-pitch.com (Vajolet
  Towers, Grande Fermeda, Sella Towers, two on Sass Pordoi). The integration agent runs
  the whole chain on them and compares against the hand-written record. multi-pitch.com
  and the legacy records for those climbs are excluded as inputs during these runs.

### Self-improvement loops

- One recurring loop per stage: sample real outputs, run the eval, check every citation
  against the capture, propose improvements.
- A loop may change **only its own prompt and examples**, as a proposal with before and
  after scores. It tunes on the development half of the gold set.
- Off-limits to loops: gold sets, pass marks, the scorer, schemas, other stages. A loop
  that thinks one is wrong files a note for a human.
- The reviewing model accepts a proposal only if the held-back score holds and the descent
  rule has no failures. Changes to schemas, gold sets or pass marks always need a human.
- Each loop has a daily budget.
- A separate **integration agent** runs the whole chain in a loop and checks that stages
  still fit together and that lineage survives end to end.

### Portability

One agent (extraction) is wired into Strands Agents early and run once against Bedrock or
an API key, to prove the same folder works there and to learn the cost of a research in
the cloud. Scoring stays independent of the framework.

## Three doors, one core

```
browser ──► /api ──┐
command line ──────┼──► core library ──► disk locally / S3 deployed
agent ───► MCP ────┘
```

- The web app, the command line and an MCP server expose the same stage actions.
- The interface is **desktop only**. Phones and other devices drive the pipeline through
  an agent or a Claude Code session using the MCP tools.

### Permission table

A JSON file, one line per action, naming which actor may perform it. Enforced in three
layers: human-only actions are not registered as MCP tools; the core library checks the
actor on every action; every action is logged with its actor in the lineage.

| Open to agents | Human only, in the web app |
|----------------|----------------------------|
| Open a research, run any stage, read status and results | Confirm or reject a match |
| Add inputs (links, photos, notes) | Decide a disputed field |
| Approve or park leads, set filters and budgets | Anything in the descent and abseil section |
| Prepare suggestions for the human-only actions | Publish |

Locally an agent with file access could bypass the table, so it is a convention plus the
log. It becomes real enforcement once storage is only reachable through the service.

## Rights

Every input carries a rights label: **own**, **open licence**, **permission held**,
**copyrighted**.

- Everything is stored privately and shown as evidence in review.
- Curated text is written fresh from the facts, never copied from a copyrighted source.
  Each fact cites where it came from.
- Only pictures labelled own, open licence or permission held can appear in a curated
  record. Others stay as private evidence with a link to the source.
- Raw captures never reach the public site (the standing condition of the scraping
  permissions).

## Web app

- **Back end:** the existing FastAPI service, extended with the stage actions.
- **Front end:** React with TypeScript, built to static files. Served from a private S3
  bucket behind CloudFront when deployed; served by the Python service on localhost.
- **One address:** CloudFront routes `/api/` to the service and everything else to the
  static files, so no CORS applies. Direct photo upload to S3 uses the existing bucket
  rule.
- **Design:** new, from first principles, modern, dark and light themes. Two or three
  options are drawn and one chosen before any front-end code.
- **Users:** Michel and Dan both review and publish. No lock; each version records who
  saved it, and a save warns if the route changed since it was opened.

## Existing record and old Studio

- The new app publishes into the same curated record the trip planner reads. The record
  format gains the new sections; the 221 existing routes stay valid, marked legacy.
- The existing routes also enter the pipeline as inputs: each becomes a source record
  labelled own, and goes through matching and review like any other source.
- The old Studio is switched off once the new review form can open and edit every
  existing route.

## Build order

1. **Thin slice, local only.** Every stage in its simplest form, brief to one published
   route, run from the command line and MCP with files on disk. Place: **Tre Cime di
   Lavaredo** (Italian, German, English; UIAA grades; Camptocamp gives the roster a
   deterministic source). The five Dolomites climbs are the scored check. The interface
   design pass runs alongside; the front end is built once the slice proves the data
   shapes.
2. **Web app for viewing and reviewing.** Front end and API on AWS behind the login. The
   pipeline and agents keep running locally on the subscription and push results to S3.
3. **Pipeline in the cloud,** once the Strands proof has shown what a research costs
   there. Long-running queues need a home other than short-lived functions.

## Defaults assumed without asking (red-pen these)

- Kilometres first; drive time later.
- Per-route search filter defaults to multi-pitch routes.
- Languages are taken from the place's country plus English.
- Version number inside the curated record; S3 versioning in the cloud.
- A save warns (does not block) when someone else saved the same route meanwhile.
- OpenStreetMap is the one new default database; Wikidata is name lookup only.
- The recorded search service runs the per-route queue; the agent's own search runs in
  Survey.

## Open items

- Costa Blanca: port the evals, gold sets, blog extraction and picture labelling from the
  private `costa-blanca-climbing` repo. Its data stays private.
- Gold set for the survey agent.
- The matching threshold and each agent's pass mark.
- Where long-running queues run in the cloud (step 3).

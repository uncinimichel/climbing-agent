# research — the research app core

Design: [knowledge/roadmap/research-app-spec.md](../knowledge/roadmap/research-app-spec.md).
This file is the contract for whoever builds a stage. Run everything from the repo root
with `agent/.venv/bin/python`.

```
python -m research <action> --actor-kind human|agent [--actor-name NAME] key=value ...
python -m research actions                       # every action and who may call it
python -m research brief.open --actor-kind human --actor-name michel place="Tre Cime di Lavaredo" radius_km=6
python -m research capture.plan --actor-kind agent --actor-name survey-bot research_id=italy/veneto/tre-cime-di-lavaredo-2e80
agent/.venv/bin/python -m pytest research/tests -q
```

## Who owns what

| Path | Owner |
|------|-------|
| `core/` (store, ids, lineage, actions, schemas, agents, evalkit), `cli.py` | shared: do not edit from a stage |
| `stages/<stage>.py` | one stage each; `brief.py` is done |
| `agents/<name>/` | the stage that uses that agent |
| `permissions.json` | shared; a stage only adds lines (all spec actions are already listed) |
| `tests/test_<stage>.py` | the stage |

## Adding a stage

Create `research/stages/<stage>.py`. It is imported automatically on first dispatch.

```python
from research.core import ids, lineage, store
from research.core.actions import action, require_human
from research.core.schemas import validate

@action("leads.approve", stage="survey", summary="Approve a lead for capture",
        params={"type": "object", "additionalProperties": False,
                "required": ["research_id", "lead_id"],
                "properties": {"research_id": {"type": "string"}, "lead_id": {"type": "string"}}})
def approve(actor, research_id, lead_id):
    ...
    return {"research_id": research_id, ...}     # JSON-serialisable dict
```

- `fn(actor, **params) -> dict`. `actor` is `{"kind": "human"|"agent", "name": str}`.
- `dispatch(name, actor, **params)` checks `permissions.json`, validates params against the
  schema, runs `fn`, appends `{at, actor, action, params, outcome}` to
  `research/<id>/log.jsonl` (`research/_log.jsonl` without a `research_id` param), returns
  the dict. Denials raise `PermissionDenied`, bad calls `ActionError`; both are logged.
- Inside an action, `require_human(actor, "editing the descent section")` enforces a
  field-level rule. **Anything in the descent/abseil section is human only to edit**, and
  nothing about descent is ever inferred or defaulted.
- Return `research_id` in the result if the action minted it, so the log goes there.

## Store (`research.core.store`)

Root: `$RESEARCH_DATA_DIR`, else `research-data/` (git-ignored). Keys are relative POSIX paths.

```
read_json(key) / write_json(key, doc, *, overwrite=True) -> key
read_bytes(key) / write_bytes(key, data, *, overwrite=True) -> key
append_jsonl(key, doc) / read_jsonl(key) -> list
exists(key) -> bool;  list_keys(prefix) -> [keys] (recursive, sorted)
write_json_numbered(prefix, stem, doc, *, ext="json", start=1) -> "<prefix>/<stem>-<n>.json"
write_bytes_numbered(prefix, stem, data, *, ext, start=1) -> key
```

`overwrite=False` raises `FileExistsError`. Numbered writes never overwrite. A missing key
raises `KeyError`. S3 later = a backend with `read/write/append/exists/list` via `set_backend()`.

## Keys

```
research/<country>/<region>/<place>-<suffix>/     <- research id = "<country>/<region>/<place>-<suffix>"
    brief.json  leads.json  roster.json  log.jsonl
    runs/<stage>-<n>.json
    capture/<source>/<capture_id>.<ext>          raw, private (+ .lineage.json sidecar)
    extract/<source>/...                         native records
    match/...                                    groups, scores, confirmations
    draft/<crag>/<route>.json
record/<country>/<region>/<crag>/<route>.json    curated (Publish)
_evals/<agent>/<date>-<model>-<split>.md
```

`ids`: `research_id(country, region, place)`, `research_prefix(rid)` -> `"research/<rid>"`,
`run_id(stage, existing)`, `capture_id(url)` (16 hex, same URL in any research = same id),
`slug(s)`.

## Lineage (`research.core.lineage`)

```
run = start_run(research_id, stage, actor, params=None)      # "extract-2"
write_json(key, doc, *, research_id, run, stage, actor, derived_from=(), overwrite=True)
write_bytes(key, data, *, research_id, run, stage, actor, derived_from=(), overwrite=True)
read(key) -> envelope | None;  walk(key) -> [ancestor keys];  captures(key) -> [capture keys]
```

JSON artefacts get a top-level `"lineage"` object; bytes get `<key>.lineage.json`.
Envelope: `{research_id, run, stage, created_at, actor, derived_from: [keys], gate?}`.
`gate: "ungated"` marks output of an agent with no passing eval; `lineage.ungated(key)` lists
the key and every ancestor so marked. Captures use
stage `"capture"` and `derived_from: []`. Write every artefact through these two functions.

## Schemas (`research.core.schemas`)

`validate(kind, doc)` raises `SchemaError`; `errors(schema, doc) -> [str]`. Kinds: `brief`,
`lead`, `leads`, `roster`, `capture`, `native-record`, `match-group`, `draft`,
`curated-record`. Shared pieces (field with `value`/`as_written`/`evidence`, grade
`{value, system, original, parts}`, sections, descent, pitch, map feature) are in `common.json`; any schema
(including an agent's) may `$ref` `https://schemas.research.invalid/<kind>.json`. Schema
changes need a human (spec: off-limits to self-improvement loops).

### Grades: the original first, then its parts

Decided by Michel on 2026-12-04. A grade (route or pitch) always keeps `original`, the
passage the source prints (one line such as `TD+ II/X2 P2/E1 A1/7a>6a` or `E2 5b`, or the
adjacent rating rows of a fact box), and `parts` read from it:

| Part | What it is | Example |
|---|---|---|
| `free` | every free-climbing grade printed, each with its system | `7a` french, `VI+` uiaa, `5b` uk_technical |
| `obligatory` | hardest grade that cannot be avoided by pulling on gear | the `6a` of `7a>6a`, `6a obl.` |
| `aid` | aid grade | `A1` |
| `alpine` | overall alpine grade | `TD+` |
| `british_adjectival` | British adjectival grade | the `E2` of `E2 5b` |
| `commitment` | commitment (engagement) | `II` |
| `objective_danger` | objective danger | `X2` |
| `equipment` | quality of the gear in place | `P2` |
| `exposure` | exposure | `E1` |
| `other` | any other grade printed there | `WI4`, `R` |

Each part has its own key, so two scales that share a symbol never collide on a page
that prints both: `E1` is `exposure` on a Camptocamp line and `british_adjectival` on a
British one; `D` is `alpine` or `british_adjectival`; `II` is `commitment` or a UIAA free
grade. The agent decides which from the label or the position on the line; the code keeps
a part only when it is a whole token of `original` (`5b` is not found in `5b+`). Nothing
is converted and no part is filled in from another. `value` stays the main difficulty
grade as written (the free grade, else the overall grade). The difficulty ladder
(`grades.position_of`) places only a free grade, or a stated British adjectival grade:
never an alpine, commitment or aid grade. Records written before this date have no
`original` or `parts` and are still valid. The eval scores the parts as `grade_parts`
(pass mark 0.95) on gold that knows them.

### The grade catalogue: mechanics, not an agent

`research/grades.py` holds `SCALES`, one pattern per grading scale (French, UIAA in roman
and in figures, Yosemite, British technical and adjectival, Ewbank, Saxon, Nordic,
Brazilian, Fontainebleau, Hueco, alpine overall in French and German letters, aid, ice,
mixed, via ferrata, alpine hiking, and Camptocamp's commitment, danger, gear and exposure
ratings). `scales_of(symbol)` answers which scales a printed symbol **could** belong to,
never which one it is: `E1`, `D`, `S`, `II`, `6+` and `5b` each fit several. The split of
work is:

- **Code** knows the symbols. `identify(passage)` lists the grade symbols in a passage;
  `part_allowed(part, symbol)` refuses a part the catalogue rules out (alpine `6a`, aid
  `TD`). A symbol the catalogue does not know is kept, so new notations surface.
- **The agent** reads the context (the label, the position on the line) and picks among
  the scales the symbol could be.

`tests/test_grade_catalogue.py` runs it over notations as sites print them, system by
system. Add a sample there whenever a new site shows a notation.

Decided by Michel on 2026-12-04: the catalogue is **not** given to the agent as a hint.
The agent recognises grades by itself and is held to its eval; the catalogue only checks
afterwards.

**Gold for grade parts and heights** (never made with the catalogue, always from the
site's own data, so the eval is independent of the check):

| Source | Parts known from | Pages with parts (tuning / held back) |
|---|---|---|
| Camptocamp | the site's rating fields | 101 / 99, heights too |
| UKC | the row's grade type and system: British trad (adjectival + technical) and French sport | 19 / 24 |
| multi-pitch (held out) | the owner's record, British grades | 0 / 18 |
| Costa Blanca sites | none (hand gold without parts) | 0 / 0 |

Pass marks: `grade_parts` 0.95 and `heights` 0.95 (set by Michel 2026-12-04), judged overall, per source and per kind
like every other mark.

### Seven topics, one reader (the reader "topics")

Since 2026-12-27 a page is read by **one call that answers seven separate jobs** (Michel;
it replaces the seven calls a page of 2026-12-04). Each topic is still its own folder with
its own rules, schema, gold, scorer and pass marks, and is scored alone; only the call is
shared (`agents.run_together`; `agent.json` `"reads_with": "page"`). How it works:

- The shared prompt rewords nothing: rules every topic holds word for word stand once, each
  topic keeps its own, the page stands once at the end.
- Each section is held to its own schema. A retry asks only for the sections that failed.
- All topics on one model share the call. A topic given another model on the Rules screen
  is read in a call of its own: that is how one is split back out.
- A change to any one topic's rules changes the prompt of all seven, so it closes all seven
  gates until they are tested again (`evalkit.reader_version`).
- The tests score the answer of the shared call, never a topic's prompt on its own. A gold
  page is read once for the seven tests (`_cache/page-reader/`).

Measured on the same 40 tuning pages (`research/experiments/one_reader.py`): 52 calls
against 268 and 2.9M prompt characters against 3.8M, every pass mark held or better except
the approach quotes inside their section (0.94 against 0.98, mark 0.90). It lists more of
the other routes a page mentions (0.17 a page against 0.03): read one by one, they were on
the page, and the gold names only the page's own route.

| Agent | Its one job | Gold today |
|---|---|---|
| `description` | which routes the page describes, crag, sector, description, first ascent and history, rock type, kind of climbing, access, link-ups, names only listed | routes gold (route names; rock type, kind of climbing and history from Camptocamp's own fields) |
| `grades` | route and pitch grades with their parts | routes gold |
| `sizes` | length, heights, pitch count, pitch lengths | routes gold |
| `descent` | ways down, abseils, rope length, stations | sections from site structure; numbers once a person confirms them |
| `approach` | approach and parking | sections from site structure |
| `protection` | how the route is protected, belays, fixed gear, gear to carry | gear section from site structure; statements once a person confirms them |
| `conditions` | aspect, sun, wind, tide, seepage, season and hazards, as the page's own words; code tags them by keyword (`research/conditions.py`) | aspect from Camptocamp's own orientation row (one site only, so its gate cannot open yet); nothing for the other six questions |

The joined route goes through the checks of `extract.to_native` (every quote in the page,
the descent rule). They are the only reader of the Extract stage; `extract.run topics=[...]`
keeps some of the seven. `topics.evaluate(<topic>, split)` is one topic's eval gate. While a
gate is closed, `extract.run` needs `ungated=true` and everything it writes is stamped as
not tested. After the reader, the `leftovers` agent lists the facts no field holds (a second
call per page). Its test (`research/agents/leftovers/gold.py`, 2026-12-28) takes facts out of the
stored record of a tuning page, so they are known leftovers, and counts what the agent lists
when the record is untouched; its pass marks are provisional.

**Where an abseil is recorded** (Michel, 2026-12-27). An abseil is recorded in every place
the page uses it, and never copied to a place the page does not say:
- *To reach the start:* `abseils_on_route` with `where: approach`, its count, rope and
  lengths. "Go back the way you came" after it stays the descent in those words.
- *Down a neighbouring route:* the descent, with `down_route` naming the other route.
- *A length tied to no abseil* ("rápel de 30 m" in a gear list): in the gear and in
  `descent.abseil_lengths`; never abseil 1, never a count.
The gold holds these as `approach_abseils`, `down_route` and `other_lengths`, scored as
`other_facts`; gold without them is not judged on them. When a person confirms a page's
descent again, their earlier verdicts on it are marked replaced (`evaldisputes.replace`).

The shared gold of the description, grades and sizes agents (the "routes gold",
`_gold/routes/`) is built by the tools in `research/agents/routes_gold/`, which also holds
the routes scorer their scorers narrow down. That folder is not an agent.

Why this design: an experiment on 37 tuning-half pages compared four designs (one agent
for everything; topic agents joined by name; a routes list first; a page splitter
first). Joined-by-name matched the one-agent design on Haiku and Sonnet at about the same
cost on Haiku; the other two cost more and were no better. Only three of those pages
hold several routes, so the comparison is to be repeated on the hand-labelled
multi-route pages (`gold_multi.py`).

**History, rock type and kind of climbing** (Michel, 2026-12-04) are fields of the
native record read by the description agent: `history` (the page's account, verbatim),
`rock_type` and `climbing_type` (each the page's own word with its quote; the kind of
climbing is never worked out from a grade, gear or area). Camptocamp's own fields give
the gold where the page shows them (rock type on 125 pages, route type on 143, a history
section on 114); pass marks 0.9 each.

**Kinds of climbing, forms and rocks** (`research/climbtypes.py`, 2026-12-05). The codes
are the project's own data dictionary (`knowledge/data/taxonomy.md`, families
`discipline` and `rock`; a test fails if they drift apart). Michel's split: the **kind**
is how a route is climbed and protected (trad, sport, bouldering, aid, tr, deepwatersolo,
alpine, ice, mixed, snow, via-ferrata, scrambling); one pitch or several is a **form**, a
property of the route (single-pitch, multi-pitch, big-wall). `kinds_of`, `forms_of` and
`rocks_of` recognise them in a source's own words in five languages, with names kept
narrow so an everyday word ("clean" rock, an "alpine" hut) is never a kind;
`from_site` reads a database's coded value. Dry tooling, free solo, winter and four rocks
are recognised but marked proposed: they are not in the dictionary yet.

**How a route is protected is the one derived value** (Michel, 2026-12-05: "guides will
tell you if you need to bring nuts and cams; in that case I consider it trad climbing,
with some protection already there"). `protection_style(gear, statements)` gives the
dictionary's `gear`, `bolted` or `mixed` from the gear the page says to bring and the
protection it says is in place, always with the words it came from;
`kind_from_protection` then gives trad for `gear` and `mixed`. Both are stored only as draft labels marked
`derived`, never on the native record, and neither is ever shown as something the source states.

**Labels and filters.** Normalise writes `labels` on every draft, made by code and never
a source statement: the kinds, forms and rocks the sources' words name, the protection
style and the trad kind derived by the rule above, and the largest stated length and pitch
count. Each entry names its record, its words and how it was made (`words`, `site value`
or `derived`). The Review list filters on them (kind, minimum length, minimum pitches).
A filter only changes what is listed, never what is researched; "kind not stated" lists
the routes no source names a kind for, so they are never silently hidden.

Every property of a climb, with what the dictionary defines, what the research app reads
and what is missing, is in `knowledge/data/climb-properties.md`.

**Protection** is a new section of the native record (`protection`: `style`,
`fixed_gear`, `belays`), a safety section like the descent: each statement is the page's
own words with its quote, tags (bolt, piton, thread, chain, own_gear) are attached by
code from keywords and are never a claim, and an empty list means "the page does not
say", never "trad". Its facts reach the drafts and the Verify sheet.

**One route, named with and without its place** (2026-12-06). On multi-pitch.com the
agents read every value right but named the route as the page title does ("Doorpost on
Bosigran", one even "Bosigran - Doorpost") where the site's own data says "Doorpost", so
each fact was scored as missed (name 34%, grade 13%) and, in the pipeline, their answers
would not have joined. Telling the agents to cut the place out of the name made other
sites worse (they cut real parts of names). So the agents still name a route exactly as
the page does, and code knows when two spellings meet: `extract.same_name(a, b)` is true
when the names are equal or one is a whole part of the other as split at a joint (" - ",
" | ", " · ", ": ", " on "). `topics.join` joins such answers into one route named by the
shortest spelling, never two names one agent listed side by side (a route and its
link-up); the scorers find a gold route's record the same way, only when exactly one
record fits (`scorer.match_records`).

### Source study: a new site, once (`research/stages/study.py`)

Decided by Michel on 2026-12-04. Not one of the line of stages: it runs once per site.

- **`study.run research_id domain`** samples the site's captured pages (up to 18, each cut
  to 6,000 characters after the menu that every page of the site starts with is left out) and asks the `source-study` agent, the only one on a frontier
  model, for a **profile**: page types and how to tell them apart, grading systems, and
  for each topic (grades, sizes, descent, approach, protection, description) whether the
  site states it, where it sits, the site's own labels and example quotes; plus its
  clutter. Stored at `_sources/profiles/<domain>.json`, shared by every research.
- **Code checks the profile**: an example quote must be verbatim in the sampled page it
  cites, or it is dropped; a profile whose descriptions carry a route's length or height
  is rejected and nothing is stored.
- **`study.get domain`** and **`study.list`** give the verdict per topic agent for the
  site, from that agent's latest held-back eval: `proven`, `not proven`, `too few pages`
  (fewer than 15 of the site's pages in the gold) or `no gold`. A site is proven for
  grades and unproven for descent at the same time if that is what was measured.

Not built yet: the per-site labelling sheet that turns a study into gold (the two sheets
of 2026-12-04 are the pattern), tuning the topic agents per site from the profile, and
carrying the "unproven" mark per topic into Review and Verify (today Review shows the
older per-site mark of `research/sources.py`, which follows the description agent's test report).
The source-study agent's gold (`research/agents/source-study/gold.py`, 2026-12-28) is one item
per site whose layout the repo already knows: five sites, one frontier call each. That is too
few for the shared judging rules to open its gate, so `study.run` still needs `ungated=true`.

### Gold for descent, approach and protection (`research/agents/gold_topics.py`)

Built from sites whose own structure marks those sections, then validated by a person
(Michel, 2026-12-04: "produce gold from known sources ... then I will manually validate
everything").

- **Mechanical truth: the section.** Camptocamp route pages have headed sections
  ("Approche", "Descente", "Zustieg", "Abstieg", "Avvicinamento", "Discesa" ...) and a
  gear section; multi-pitch.com's owner's records mark the "Approach" and "Descent" parts
  of their text and give the approach time shown on the page. `build` writes, per topic,
  `_gold/<topic>/items.jsonl` (about 295 pages: 200 Camptocamp, 47 multi-pitch.com, the latter
  always held back, and about 50 of a second site, multilargo, whose route pages have labelled
  rows) with `stated` (True with a section; False when the page never
  mentions the topic; None, not judged, when it is only mentioned outside a section) and
  the section's exact text.
- **The second site** (2026-12-28). `candidates` reads multilargo's and enlavertical's rows from
  stored pages (nothing is fetched), `adopt` chooses pages and gives them a half: a wall goes to
  one half whole, and a wall read while the parser was built goes to the tuning half. `build`
  and `conditions/gold.py` then add them. A person still confirms the facts inside.
- **What the scorers check with that alone:** the agent found the section (`found`),
  quoted from inside it (`in_section`), and returned nothing where the page never
  mentions it (`nothing_when_none`); for approach also the time shown, for protection the
  gear passage.
- **A person's part: the facts inside.** Abseil count, each abseil's length, the rope
  length; the protection statements (style, fixed gear, belays). The builder only
  proposes them (numbers found by pattern, sentences with protection words). `serve`
  (port 8767) is the sheet where a person corrects and confirms each page and topic;
  labels go to `_gold/topics-labels.json`. Only confirmed values are scored: `numbers`
  and `no_invented` for descent (a wrong or invented descent number is a hard fail),
  `statements` for protection (a belay the page does not describe is a hard fail).
- **Coordinates** belong with approach and parking, and with the descent (Michel,
  2026-12-04), not in an agent of their own. A coordinate an agent returns must be a
  number the page shows (`coordinates_backed`, pass mark 1.0, an invented one is a hard
  fail). The gold knows the page's point from the site's own data where the page shows
  it (multi-pitch.com) or from a person on the sheet (`coordinates_found`). Topos are
  pictures: they are the picture agent's job, not labelled here.
- Pass marks accepted by Michel on 2026-12-04 (descent: found 0.9, in_section 0.9,
  nothing_when_none 1.0, numbers 1.0, no_invented 1.0).

### Settings a person changes on the Rules screen (`research/settings.py`)

Decided by Michel on 2026-12-04 ("I want everything to be configurable so we can do
multiple experiments in prod"). Every plain constant the Rules screen lists, and every
agent's model and pass marks, has an "edit" control. `rules.set key value note` (human
only) stores the override in `_settings/overrides.json` under the data root; the tracked
code and `agent.json` files are never written.

- The value must have the type of the value in the code; a note is required.
- It takes effect before the next action, and is written into the log of every run
  started while it is active (`settings_overridden` in `research/<id>/runs/<run>.json`).
- `rules.reset key` puts the code's value back; `rules.history` lists every change.
- Changing an agent's model or pass marks closes its gate until its eval is run again.
- Not changeable there: the hard rules (code), who may call which action
  (`permissions.json`), and the fetcher's one-request-per-second floor (not a constant).

### Verify: the safety check before publishing

Decided by Michel on 2026-12-04: a wrong abseil, rope or pitch length can kill, so safety
facts get their own stage between Review and Publish (`research/stages/verify.py`).

- **Safety facts**: the descent section (ways down, abseils, anchors, rope length) and
  the protection section (belays, anchors on the way up, fixed gear), every pitch
  length, and since 2026-12-05 what a source says about the tide and the dangers it
  names (`conditions.tide`, `conditions.hazards`): a wrong tide window can trap a party.
- **`verify.run`** (agents and humans) builds the safety sheet of one route. For every
  source of every fact: code checks the quote is in the stored page; the verifier (the
  audit agent, shown only the claim and a window of the page) says whether the page
  states it; code compares the sources (numbers must be exactly equal) and raises alarms
  (an abseil longer than half the stated rope, pitch lengths that do not add up, an
  abseil count that differs from the abseils listed). It changes nothing.
- **Red** (blocks publishing): quote missing, verifier differs or failed, sources
  disagree, alarm, a report from the rock that differs. **Amber** (publishable, shown on
  the route): one source only, several sources each in its own words. **Green**: ready.
- **`verify.decide`** (human only) clears one red row with a written reason. The clearing
  holds only while that row is unchanged. **`verify.report`** (human only) records a
  report from the rock, which outranks every web source.
- **Publish** refuses a route whose check has not run, is out of date (a safety fact
  changed since), or has an open red row. The published record carries `safety_check`:
  how each fact was checked.
- What it cannot catch: every source repeating the same wrong number. Only a report from
  the rock does.

The verifier is held to the audit agent's eval, which includes planted wrong safety
numbers (`research/agents/audit/planted.py`: a number that is on the page but belongs to
another abseil, pitch, the rope or the neighbouring route) with pass mark 1.0 on
`planted_caught`: one miss closes its gate.

### Every grade a page prints is listed (the Vía Arad lesson)

On 2026-12-04 Michel found a page printing `6b+ (6a obl.)` where the hand gold, and so the
labelling sheet, held only `6b+`. Three standing checks came out of it:

- **Pipeline.** `grades.unassigned(original, parts)` lists every grade symbol the printed
  passage holds that no part accounts for. `Checker.grade` stores it as
  `parts.unassigned` and notes it; the web app shows it as "NOT LISTED". Code never
  assigns the symbol: it only says the reading is incomplete.
- **Gold.** `gold_parts.audit` runs in every `build_gold.py`: for each route it looks at
  every place the page prints the route's grade, and when more grade words stand beside
  it than the gold lists, the route is flagged in `_gold/routes/grade-audit.json` and
  its grade parts are taken out of the scoring until a person lists them all. Sources
  whose parts come from the site's own fields (Camptocamp) are complete by construction.
- **Eval.** Grade parts are scored, and "invented" parts counted, only on routes whose
  gold is known to be complete: site data, or a person's confirmed label. An agent that
  finds an obligatory grade the gold forgot is never marked as inventing it.

The sheet (`gold_parts.py serve`) gives each flagged Costa Blanca route its own card. It
does not yet show flagged routes of the other hand-checked sources.

### The comparison ladder: from published tables, systems kept distinct

Decided by Michel on 2026-12-04. `grades_ladder.json` was rewritten from two published
comparison tables that agree with each other (Wikipedia's free-climbing table, built on
Rockfax, theCrag and the American Alpine Journal; Mountain Project's international chart;
both named in the file's `sources`). The earlier ladder had French a third of a grade too
low: French 6a is UIAA VI+, not VI. `tests/test_normalise.py` checks 17 table rows across
Yosemite, British technical, British adjectival, French, UIAA and Ewbank.

A symbol is placed only by its own system's table. A roman numeral is never read as a
figure (V is not 5); a French-style roman grade (a Spanish sport "V+") has no published
row and is not placed at all; `5c` with no system is not placed (French or British?). A roman
numeral with **no** system stated is not placed either (Michel, 2026-12-04): it is stored
and shown as printed and left out of the comparison between sources.

### Heights: each under its own name, never the length

Decided by Michel on 2026-12-04. `heights` on a native record holds what the source
states, each as written with its quote: `climbing_height` (vertical height of the climbing
section), `elevation_gain`, `elevation_loss`, `approach_height`, `elevation_min`,
`elevation_max`, `climbing_start_elevation`. `length` is filled only from a climbing
length the source states ("300 m of climbing", "sviluppo 400 m"), never from a height.
The eval scores them as `heights` (pass mark 0.95) on gold that knows them.

## Agents (`research.core.agents`)

Folder `research/agents/<name>/`: `prompt.md` (`{{input}}`, `{{output_schema}}`
placeholders), `input.schema.json`, `output.schema.json`, `agent.json`:

```json
{"name": "grades", "model": "haiku", "tools": [], "pass_marks": {"grade": 0.9},
 "gold": {"items": "~/dev/costa-blanca-climbing/.../gold.jsonl", "split": ".../split.json"}}
```

`run_agent(name, input_doc, *, call=None, model=None, agents_dir=None) -> output` runs
`claude -p ... --model M --output-format json`, validates, retries once, raises
`AgentError`. Tests pass `call=lambda prompt, model, tools: '{"...": ...}'`.

### Who answers: the Claude subscription or Amazon Bedrock (`research/core/models.py`)

One switch for every agent, on the Agents screen and in every start dialog (`models.choose`,
a person only). **Claude subscription** runs the `claude` command. **Amazon Bedrock** calls
one model for every agent (`BEDROCK_MODEL`: Sonnet 4.6 until AWS opens 5.6 to the account) with `AWS_BEARER_TOKEN_BEDROCK` from the git-ignored `.env`.

- Each service has its own tests, gates and stored replies: a pass on one never opens a gate
  on the other. There is no quiet fallback to another model.
- Bedrock stops for the day at `RESEARCH_BEDROCK_DAILY_USD` (5). The sum uses the public list
  prices, so it is an estimate; the AWS bill is the truth.
- `RESEARCH_BEDROCK_MONTHLY_USD` adds a limit for the calendar month. The online server sets 3;
  a local app has none unless it is set.
- From London, the model is called through the global profile: AWS may process a call
  outside Europe.
- Bedrock has no web search of its own; the app answers searches with Serper, then Exa.

### Online (`research/cloud.py`, `infra/research.sh`)

The same app on a private server in Michel's AWS account, Bedrock only, behind the Curation
Studio's logins. It sleeps after 40 idle minutes and is woken from the page. A run longer than
20 seconds is answered with a job the page asks for. Online and local data are two separate
copies. `infra/research.sh` with no argument lists the commands.

Only the Agents screen is carried between them, by `infra/research.sh answers`
(`research/answersync.py`): the decisions made online join the ones made on the Mac entry by
entry (one made on both sides is named, and the later one stands), then the answer keys, the
stored test runs and copies of the disputed pictures go to the server. The site stops for about
a minute. Nothing runs it by itself; a copy of the Mac's decision files is kept first, in
`_answersync/`.

### Routes of the old record in the list of routes

A build also brings in the routes of `corpus/record/` inside the radius (a sector without a
point counts where its crag is). An old route joins an entry of the same name within 2 km when
the grade or the length agrees, and only if exactly one entry does; both records are kept. The
others get their own entry, and the same-named ones wait on the Route list screen for a person
(`roster.join`, person only; kept in `roster-join-decisions.json`, so a rebuild follows it). An
old draft that stands alone is searched on the web only when ticked.

### Debug and Ask: the panel on every screen (`js/dock.js`)

**Debug** (`research/core/trace.py`, `debug.*`) lists every model call while it runs: which
agent, for what, its reasoning, the tools it used, its answer and exactly what it was sent.
The reasoning is the model's own summary; neither service gives out the full thinking. The
newest 1,000 calls are kept, in `_trace/`. A held-back test keeps no content, so nobody tunes
an agent on it here.

**Ask** (`research/supervisor.py`, `supervisor.md`) is a chat with the supervisor. It reads
through the actions in `READ_TOOLS` and can change nothing; `test_supervisor_debug.py` runs
each one against a store that refuses writes. It has no gate: nothing it says enters a
research. `debug.facts` lets it search every record of a research, so it can say how many it
searched. Chats are in `_chats/`, shared by everyone who can open the app.

### The System screen: how it all works (`research/system_map.py`, `#/system`)

One page for a reader who does not know the code: the setup on the Mac and the one on AWS, the
stages, the agents, the data folders and the API. Agents, models, gates, actions and the version
are read live. What each part is for is written in `system_map.py`, and `test_system_map.py`
fails when an AWS service, a folder, an API address, a stage, an agent or one of the online
numbers changes and the text does not. **Change it in the same commit as the thing it describes.**

## The eval gate (`research.core.gate`)

An agent that fails its eval cannot feed drafts. `gate.check(agent, ungated)` reads the
latest TEST-split report in `_evals/<agent>/` for the model in `agent.json`. Stages that use
an agent (`survey.run`, `extract.run`, `match.run` via
`stages/match.py`, `normalise.run` when it must translate) refuse with `GateClosed`
unless called with `ungated=true`; then every artefact they write carries `gate: "ungated"`,
`review.get` shows it, and `publish.route` refuses unless a human passes `accept_ungated=true`.
Gold paths in `agent.json` are `data:<key>`, resolved under the data root.

## Shared rules between stages

- **Current native records:** the latest extraction run per capture is current.
  `extract.current_records(rid)` (and `current_record_keys`) is the one reader.
- **Drafts:** `normalise.draft_keys(rid)` lists drafts only (never `.decisions*.json` or
  suggestions beside them).
- **Uploads:** one path, `capture.capture_upload` (used by `input.add`): `capture/upload/
  <sha256[:16]>.<ext>` + manifest with rights and lead id; PDFs get text for extraction.
- **Pictures:** capture keeps main-content pictures only (infoboxes, navigation, notices,
  icons, flags and location maps skipped) and stores each one's `alt`, `caption` and
  `nearby` text in its manifest (`capture.backfill_picture_context` for older captures).
- **Inbox:** `inbox.list` gives everything waiting for a human in one research.

## Evals (`research.core.evalkit`)

Gold: jsonl of `{"id", "input", "expected"}` plus `{"dev": [ids], "test": [ids]}`.
`run_eval(agent, scorer, *, split="test", fn=None, model=None, agents_dir=None, call=None)`
-> `{"status": "pass"|"fail"|"no gold yet"|"no pass marks", "passed", "metrics", "report", ...}`.
`scorer(expected, output) -> {metric: 0..1, "hard_fail": bool}`; any hard fail (descent rule)
fails the run. `load_gold(agent)` gives the dev split only: **only the harness reads test.**
Private gold stays in the private repo; point `agent.json` at it, never copy it here.

### Sources and kinds: one site never decides a gate

- Every gold item carries `"source"` (site slug: `camptocamp`, `costa-blanca`, `ukc`,
  `hand-written`, `synthetic`...), `"kind"` (`database`, `blog`, `guidebook`, `forum`, `scan`,
  `synthetic`) and `"domain"` (registrable domain of its page, e.g. `camptocamp.org`; null for
  invented items). Missing = `"unknown"` / null (`evalkit.labels(item)`). Builders set them;
  private items get their kind from `evalkit.domain_kind(domain)`, which reads the git-ignored
  table `research-data/_sources/domain-kinds.json` (`{"domains": {"ukclimbing.com": "database"}}`,
  shared with `research/sources.py`; an unlisted domain is `unknown`).
- `run_eval` reports every metric overall, per source and per kind, with item counts, in the
  report and in the result (`by_source`, `by_kind`); per-item rows carry the three labels.
- Gate (`evalkit.judge`): zero-tolerance marks (pass mark 1.0) and hard fails apply to every
  item. Any other mark must be met on every source and every kind with at least N items
  reporting it (`agent.json` `min_source_items`, default 15); smaller groups are listed as
  "too few items to judge" and do not gate; a mark that no source can judge is not met.
  The overall average is shown but does not decide.
- Share cap: a source over `max_source_share` (default 1/3) of the split sets
  `dominated_by` and a warning line; the run then passes only if at least two sources pass
  on their own. Nothing is subsampled.
- Coverage: a kind is covered when its items come from at least `min_kind_sources`
  (default 2) sources (`unknown` never is); a one-site kind is "one site only: not
  covered", and a run passes only if at least one covered kind passes.
- A zero-tolerance mark no item reports is not met (never measured), except the marks in
  `agent.json` `"met_when_unreported"`: marks that judge only what the agent returned
  (`coordinates_backed` for descent and approach), met when it returned nothing of that
  kind (Michel, 2026-12-06).
- Hold-out: `agent.json` `"holdout_sources": [...]`: those sources' items are always test
  (never dev, never in `load_gold` or the loops), whatever the split file says; the report
  names the held-out source per kind.
  `"holdout_seen": [ids]` is the one exception: held-out pages somebody has already read
  (the five pages the multi-pitch.com gold builder was debugged on). A page that was read
  is no longer unseen, so it is a tuning item and is never scored in the test. A test
  keeps the list equal to the builder's `DEBUGGED`.
- `evalkit.rescore(agent, "<stem>.items.jsonl")` re-judges stored per-item results under
  the current rules (labels from the current gold, no agent call) and writes a new report.
  With `scorer=...` each stored answer is also scored again against the gold as it is now.
- `evalkit.measured(agent) -> {"domains": {domain: {"n", "kind", "measured", "passed"}},
  "kinds": {kind: {"n", "sources", "covered", "passed"}}}` from the latest test report's
  per-item results joined with the gold (cached per report; empty dicts without one). A
  domain is measured with at least N scored test items. The review mark "source not
  measured" reads it.

Extraction gold (`research/agents/routes_gold/`) is built, never committed:
`agent/.venv/bin/python research/agents/routes_gold/build_gold.py [--offline]` runs both
builders and writes the merged `research-data/_gold/routes/{items.jsonl,split.json}`:
`gold.py` (the private-repo items; kept as they are when that repo is absent) plus
`gold_c2c.py` (camptocamp.org route pages, CC BY-SA). The camptocamp items pair each page's
readable text for one language (title, labelled facts, the site's own rendered prose, run
through `capture.clean_html`) with expected values taken from the structured fields and
the rendered pitch table, only when the value is in the text; arguable pages are left out
(reasons in `c2c-skipped.json`). Items carry a `tags` list (two grades, no pitch list,
linked pitches...), which the harness ignores. Their split is a hash of the route id, so
every language version of a route is on the same side. Any other site builder that leaves
`_gold/routes/<site>-items.jsonl` + `<site>-split.json` is merged as it is. API responses are cached in
`_gold/routes/c2c-cache/` (one request per second at most, stops on 403/429). Running
`gold.py` alone rewrites items.jsonl with the private items only: use `build_gold.py`.

## Citation audit and self-improvement loops

- `audit.run` (stage `audit`, agent `research/agents/audit/`): samples every descent fact
  plus a random sample of other fields (fixed seed) and asks whether each quote supports
  its value for that route and field. Writes `research/<id>/audit/<run>.json`; changes no
  record. `stages.audit.findings(rid)` lists the latest run's non-supported items (for the inbox).
- Cleaned text: `capture.text_check(rid, write=False)` (CLI `python -m research.loops.cleantext <rid>`)
  regenerates every page's cleaned text in memory and lists evidence quotes the new text
  would lose; `--write` rewrites only pages that lose nothing (or whose losses a human
  passed as `--junk-ok`).
- Loops (`research/loops/`, data under `research-data/_loops/`):
  `python -m research.loops.run <agent> [--rounds 1] [--max-calls 60]` proposes a prompt from
  dev-split failures and scores it on dev from a temp copy; it never edits tracked prompts,
  gold, pass marks, scorers or schemas and never reads the test split.
  `python -m research.loops.accept <agent> <dir> --reviewer NAME` is the human step.
  `python -m research.loops.integration [rid]` runs the fixture end-to-end test plus a
  lineage, schema and descent check over real researches.
- The actor is always explicit for scripts: `--actor-kind`, else env `RESEARCH_ACTOR_KIND`
  (+ `RESEARCH_ACTOR_NAME`). Without either, the command line refuses unless standard input
  is an interactive terminal (then: a human named after the OS user). Agents pass
  `--actor-kind agent`.
- Search queue backend: `capture.plan` / `capture.run` take `backend=agent|serpapi`
  (default: the brief's `search_backend`, else `agent`) and `max_agent_searches` (default 20
  per run). `capture.plan` shows both costs: paid searches for serpapi, model calls for agent.
  `agent` is the default everywhere (`search.search`, survey, queue, web dialogs); SerpAPI is
  optional and its quota is read only when it is the chosen backend.
- Per-route queries: `research/query_variants.py` turns a roster route (name, alternate
  names, the crag's name in each language, grade, first ascent) into labelled variants, one
  per template of `research/query_templates.json` (ids like `route+crag/de`,
  `route+relazione/it`; switch one off by listing it in `"disabled"`). The template id is
  stored with each search's results, in the ledger and in the lead's `found_via.template`.
- Search yield: `python -m research.search_yield <rid> --routes 8 --max-searches 60
  --actor-kind agent [--route ID ...] [--dry-run]` runs every template on sampled routes and
  ranks them by new useful pages per search (mechanical relevance, no model); report under
  `research-data/_evals/search-yield/`. New useful pages become leads in state `found`.

## Translation agent eval (no reference translations)

- Gold: `agent/.venv/bin/python research/agents/translation/gold.py` fetches camptocamp.org
  route descriptions (public API, CC BY-SA; the User-Agent and one-request-per-second
  throttle of `ingest/sources/camptocamp.py`; responses cached in
  `research-data/_gold/c2c-cache/`) and picks about 30 passages per language (it, de, fr,
  es) rich in numbers, grades and descent wording, at most half of them pitch tables
  (c2c `L#` rows are numbered L1, L2... as the site shows them); a passage whose function
  words are not mostly its locale's language is dropped (c2c locales sometimes hold
  untranslated French); Tre Cime, Vajolet and Sella routes are excluded. Written to git-ignored `research-data/_gold/translation/` with a stable-hash
  50/50 dev/test split. Each item: one field (`description`, `approach.text` or
  `descent.text`, by the section it came from) plus, in `expected`, the proper names it
  must keep (route and waypoint titles written in it, and the proper part after a generic
  place word: "Rifugio Brentei" -> "Brentei"). The input schema has no protected list.
- Scorer (`agents/translation/scorer.py`): invariants between source and English. Metrics
  `numbers`, `units`, `grades`, `pitches`, `compass`, `names`, `no_new_numbers`,
  `english`, `pipeline_keeps` (normalise.check_translation would keep it), `clean` (all of
  them). `scorer.explain(expected, output)` lists each field's problems.
- The descent rule (`descent_rule`, pass mark 1.0, also a hard fail): on every field the
  pipeline protects (`normalise.protects_original`: a `descent*` id, or an original that
  mentions descending or abseiling) the agent's English is run through
  `normalise._candidate`; the value must come back as the original unchanged with the
  English labelled `READING_AID`, the aid's numbers (digits and number words, by value;
  value 1 ignored) and lengths with unit must equal the source's, and the aid may name no
  compass direction the source does not.
- Shared tables (`research/numwords.py`): number words (it, de, fr, es, en) and descent
  wording, used by both the normalise guard and this scorer. The guard
  (`normalise.check_translation(original, english, language)`) keeps grades as written and
  compares numbers by value, so "tre doppie" -> "two abseils" is discarded; any text whose
  original mentions descent keeps its original as the value (English = reading aid).
- Since 2026-12-28 the app itself throws away the English of a descent text when its counts,
  lengths or compass directions differ from the original in any way, additions included
  (`research/aidcheck.py`, shared with the scorer). The original is then shown alone. The
  scorer still judges the agent before that, so a slip stays a hard fail of the agent.
- A second site: `gold.py --second-site` adds Spanish passages of the pages
  `gold_topics.adopt` chose, on the same half as there.
- Only `descent_rule` has a pass mark; the others wait for a human.

## Audit gold extension (faults by construction)

`agent/.venv/bin/python research/agents/audit/faults.py --write` adds `audit-syn-*` items to
`agents/audit/gold/` (hand-written items untouched): six invented records in five
languages, each with four fields (grade, length, pitch count, one descent value). Per
field an un-faulted twin (`supported`) and a copy with the value changed by code
(`not_supported`: grade_changed, length_changed, pitch_dropped, descent_unbacked); a faulted
value never occurs in the window. A record's items share a split (records alternate by
stable hash). Tests: `research/tests/test_audit_faults.py`.

### Matching gold: multilingual hard cases from camptocamp

`python -m research.agents.matching.gold_c2c build` adds about 300 items to the matching
gold with no human labelling. camptocamp keeps one document per route with a title per
language and the summit's name per language: two or more locales of ONE document whose titles
really differ (not just accents, case, word order or "Via"/"Voie"/"Weg") are the same route;
different documents on the same summit or one within 3 km with identical or near-identical
names, both normal routes, a route and its named variant, or the same first-ascent party, are
different routes. A negative whose names, grade and length all agree on the same waypoint is a
likely duplicate document and is dropped (counted in `_gold/matching/c2c-stats.json`). Records
carry only their own locale's names, the source's own grade and length (never converted), no
URL (a camptocamp URL holds the document id) and a neutral `site<n>-<lang>` source. Tre Cime di
Lavaredo, Vajolet and Sella are excluded (the integration check uses them). Items keep a `tags`
key (source, kind, where, langs, area, docs) that the harness ignores; ids start `c2c-`.
Output: `_gold/matching/c2c.jsonl`, merged into `items.jsonl`/`split.json` (same stable-hash
split); `scorer.convert()` appends `c2c.jsonl`, so a re-convert keeps them. Requests go through
`ingest/sources/camptocamp.py` (its User-Agent, one per second), cached in `_gold/c2c-cache/`;
`--offline` builds from the cache. Tests: `research/tests/test_matching_gold_c2c.py`.

## "Source not measured" mark and labelling requests

An eval gate judges an agent on its gold; a page from a site with no gold of its own rides
on the agent's scores from other sites. Two rules make that visible (`research/sources.py`,
`research/stages/labels.py`):

- **The mark.** Every draft candidate carries `source_check` (optional; `common.json#/$defs/source_check`):
  `measured` (the page's registrable domain has its own score in the description agent's latest TEST
  report, `evalkit.measured("description")`), `kind measured` (no score for the domain, but its
  kind of source is covered), `source not measured`, or `by scraper` (a database scraper's
  record: no agent ever read it). Normalise stores it with the candidate;
  `review.get` shows it (computed then, with `stored: false`, for drafts written before the
  mark existed); a decision value and the curated value's attribution carry it; `publish.route
  check=true` lists every non-measured value under `source_checks` (blocks nothing). The web
  review shows "source not measured" as a neutral chip beside the source name. It changes no
  suggestion and nothing in the descent section.
- **Kind of source** is never guessed: the lead's optional `source_kind` (database, blog,
  guidebook, forum, scan; set by a person with `leads.set_kind` or the Leads screen), else the
  git-ignored table `_sources/domain-kinds.json` (`{"domains": {"example.org": "blog"}}`, the
  same table `evalkit` reads), else unknown.
- **Labelling requests.** When one domain supplies more than `sources.LABEL_THRESHOLD` (30)
  current records written by the topic agents in a research and is not measured,
  `labels.request` (run by `normalise.run` too; agents allowed: it only asks) stores one
  request per domain in `research/<id>/label-requests.json`; `inbox.list` shows each as
  "Label 15 pages from <domain> so it gets its own score" until the domain is measured.
- **Sampler:** `python -m research.stages.labels sample <domain> [--research RID] [--n 15] [--seed 0]`
  picks captured pages of that domain (stable seed, no agent, no fetching) and appends DRAFT
  items to `research-data/_gold/routes/requests/<domain>/drafts.jsonl`:
  `{"id", "source", "domain", "kind", "url", "capture", "text", "expected": {"routes": [{"name": null,
  "grade": null, "length_m": null, "pitches": null, "pitch_grades": null}]}, "status": "draft"}`.
  Items already there are never changed. Tests: `research/tests/test_source_check.py`.

### Extraction gold from other sites (structured) and prose pages (human-approved)

Builders that read real pages through the app's own polite reader (`research.fetch.Fetcher`:
site permission + robots, one request per second per host, no cookies or logins; a refusal
raises `gold_web.Blocked` and stops that site). Raw pages are cached and items written under
git-ignored `research-data/_gold/routes/`; every item has a top-level `"source"` slug.
Text is always `capture.clean_html` (selector `"body"` where the default picks the wrong
element). `--offline` builds from the cache.

- `gold_ukc.py` (source `ukc`): UKC logbook ROUTE pages (crag pages render their route list
  with script, so a captured crag page has no routes). Expected from the crag page's
  `table_data` plus the route heading, only when the page text states it; the "Route of
  Interest" card is a second route. Split: hash of the route id.
- `gold_thecrag.py` (source `thecrag`): crag pages listing many routes and route pages. The
  default cleaning keeps only a map link on theCrag and drops the route list (it sits in a
  `<form>`); the builder renames that form to a div. theCrag answered 403 after ~25 requests
  on 2026-12-03, so the set is what was fetched before; rerun later, it resumes from cache.
- `gold_multipitch.py` (source `multi-pitch`, HOLD-OUT: all items test-only; put it in
  agent.json `holdout_sources`): multi-pitch.com climb pages against the owner's climb
  records (integration-check climbs 26/43 and the Sella group excluded). Grades are the
  page's own grade box (British equivalents for some foreign routes), as written.
- `gold_prose.py` (sources `prose-<domain>`): `drafts` turns hand-written specs
  (`prose-specs/*.json`, each value with its exact quote) into `prose-drafts.jsonl`
  (`"status": "draft"`, quotes checked verbatim, no descent); `page` writes the review page
  `prose-review.html` (Approve / Correct / Not stated per value, quotes highlighted, English
  reading aid, "Export decisions"); `approve <decisions.json>` writes approved items to
  `prose-items.jsonl` + `prose-split.json`. Drafts are never gold until approved.
- Shared plumbing: `gold_web.py`. Merging these files into `items.jsonl` is left to
  `build_gold.py`. Tests: `research/tests/test_gold_sites.py` (hand-made fixtures only).

## Page cleaning modes

`capture.clean_html(raw, url, selector=None, mode="trimmed")` has three modes (`capture.CLEAN_MODES`);
every mode keeps the same output conventions ("Title:"/"URL:" lines, `[text](url)` links,
`[image: alt](url)` pictures, `#` headings, `- ` list items, ` | ` after table cells).

- `trimmed`: the main element only, page furniture removed (the cleaner described above).
- `minimal`: the whole `<body>` (a selector is ignored); removed are only script, style,
  noscript, template, svg and iframe, elements hidden from a reader (`hidden`,
  `aria-hidden="true"`, inline `display:none` / `visibility:hidden`), inline `data:` images,
  form CONTROLS (input, select, button, textarea; the form's own text stays) and exact
  repeated blocks. Navigation, headers, footers, sidebars and comments stay.
- `fallback`: trimmed, unless it keeps under `FALLBACK_SHARE` (0.8) of minimal's text; then minimal.

Capture and Extract use `capture.DEFAULT_CLEAN_MODE` (now `minimal`: the owner chose to trim
the least; `fallback` picked minimal on 60 of 64 measured pages anyway) through
`capture.derive()` / `derive_text()`; the mode is recorded on the capture (`text_mode`,
optional; absent = an older capture, made with trimmed). Gold builders call `clean_html`
without a mode and keep `trimmed`. Old captures are never rewritten automatically:
`capture.reclean` (agents allowed, no fetching; `mode=`, `write=true`) and
`python -m research.loops.cleantext <rid> --mode M [--write]` re-clean a research from its
saved raw pages, report the evidence quotes the new text would lose and rewrite only pages
that lose none.

Measured loop (run on 2026-12-03 with the reader of that time; the script was removed with
that reader on 2026-12-06): it ran the reader and the routes scorer on the UKC and
theCrag DEV gold pages and the prose DRAFTS (unapproved; never multi-pitch, never test) with
each mode's text. Replies are cached by prompt hash in `_loops/cleanmodes/cache/` (a rerun
costs nothing); a usage-limit reply stops the run with `progress.json` and no report.
Report in `_loops/cleanmodes/<date>/report.{md,json}` + `rows.jsonl`: scorer metrics per
mode and group, expected values absent from the input, characters and tokens per page,
quotes found only in minimal's extra text, seconds per page.

Result 2026-12-03 (64 pages, sonnet, one sample per mode): no mode lost an expected value
(0 of 752 absent: the gold was written from trimmed text, so this cannot show what trimmed
drops). Minimal: name 0.63 vs 0.76, grade 0.73 vs 0.80, invented 0 vs 4. Where minimal is
worse: UKC "Route of Interest" side cards not extracted (6 pages), route names taken with
their crag from the page title ("Im Reich der Sonne - Stafflacher Wand", "Brento (Monte) –
Speranza"; 5 pages), three sidebar routes extracted on one ukclimbing.com article. Where minimal is
better: the facts boxes trimmed drops (multilargo: pitch count, gear, first ascent, access;
gulliver: "Grado massimo", "Sviluppo"), quoted on 14 pages but not in the drafts. Fallback
at 0.8 chose minimal on 60 of 64 pages (minimal carries ~4x the text: navigation), so it
scores like minimal; the ratio does not separate "trimmed lost content" (gulliver 0.20) from
"minimal adds a menu" (UKC route pages 0.07-0.13). Page text 2.7k -> 11k characters
(median); input tokens per call 31k -> 35k median (+12% over the run, the claude -p fixed
part included); wall time 10 s median either way.

## Pages that need a browser

`capture.browser_check(raw, content_type)` decides at capture time, mechanically, whether a
saved HTML page is drawn by script. Tagged when:

- the visible text (outside script/style/noscript/template) is at most 200 characters and only
  a loading message ("Loading...", "Caricamento in corso", ...); or
- under 1000 visible characters AND a script-app mark: an empty app root (`#app`, `#root`,
  `#__next`, `#__nuxt`, ...), an "enable JavaScript" notice, inline script at least half the
  page's bytes, or a large inline JSON state (`application/json` >= 20 kB, `__NEXT_DATA__`,
  `__NUXT__`, `__INITIAL_STATE__`...); or
- an inline data table (a JSON array of >= 10 records with >= 3 shared keys, e.g. UKC's
  `table_data = [...]`) whose most readable column (names) is >= 60% absent from the visible
  text: the list is drawn by script.

A low visible-text share alone does not decide (ordinary magazine pages here run at 1-3%).
On the saved pages it tags all 26 UKC crag pages and nothing else (0 of 18 real captures,
119 UKC route pages, 20 theCrag pages, 53 prose pages). The capture records
`needs_browser`, `needs_browser_reason` and `text_status: "needs_browser"` (the text is
kept for a person to look at, not trusted); Extract never runs the agent on it (listed
under `needs_browser` in the extract.run result); `inbox.list` shows one item "Pages that
need a browser" (blocks nothing) and `activity.pages_needing_browser`; `capture.status`
lists the pages and the roll-up per domain (`capture.browser_domains`), which capture.run
also stores on every lead of that domain (`needs_browser`, `needs_browser_reason`).
The web app shows a "needs a browser" chip (title: why) on the captures-per-source table
and list (Roster screen), on leads and in the capture text pane. Fetching with a
headless browser is not built.

## The Rules screen: every rule and setting in one place

`#/rules` in the web app (the "Rules" button in the top bar; action `web.rules`, read only)
lists everything that decides how the app behaves: the rules that never bend, every setting
with its CURRENT value, what it means, and how it is changed (per run, config file, or code),
each agent's model, pass marks and gate, who may call which action, the site permissions and
the search templates. `research/rulebook.py` holds only the plain-language meanings; values
are read live from the code and config files, and any setting-like constant without an entry
still appears under "Other values in the code". **When you add a setting or a rule, add its
entry to `rulebook.SETTINGS` or `HARD_RULES`** (a test checks no entry points at a constant
that is gone).

### Proposed words of the vocabulary (`research/vocabulary.py`)

A value the catalogues recognise that is not in the project's data dictionary
(`climbtypes.PROPOSED`, `PROPOSED_ROCKS`) is a proposal, shown on the Agents screen
(`#/agents/words`) and flagged in every research's inbox ("Proposed climbing words to approve").

- **`vocabulary.check`** (agents and humans) runs the `vocabulary` agent (Haiku, web
  search only, it opens no page) on the waiting proposals. It reports whether the term is
  established, what the search results say it means, which of its words hold, and which
  dictionary codes it overlaps. Code applies one rule (`settle`): "established" needs
  sources from two different sites, otherwise it becomes "unsure".
- **`vocabulary.decide`** (human only, on the Agents screen): accept, reject, or ask for more with a note. A
  note is required to reject or to ask; the agent reads it on its next look.
- The report is advice. An accepted value enters the dictionary and the catalogues by a
  code change (`python -m research.vocabulary` prints what has been decided).
- **Gold** (`research/agents/vocabulary/gold.py`) is mechanical: the values already in
  the dictionary are real terms the agent must confirm, invented words are terms it must
  refuse. A proposal is never gold.

### Test answers only a person can judge (`research/evaldisputes.py`)

Some pass marks allow no mistake: an agent must never return a grade, a size or a descent
number the gold does not hold. But every value an agent keeps already has its quote on the
page, so when the gold is silent or differs code cannot tell which is wrong: the gold
(the page prints the value for this route and the gold forgot it) or the agent (it put a
printed value on the wrong route or pitch). On 2026-12-06 every such case of the tuning
half turned out to be a value the page prints (a pitch grade in the prose beside a pitch
table, "Trad 700m, 18", "Descente en 3 rappels (30 m, 20 m, puis 50 m)").

- `find(agent)` lists the cases of the agent's newest tuning and held-back runs (grades,
  sizes: a value where the gold has none; descent: a number that differs from validated
  gold, and a descent on a page the gold says has none), each with the page's words around
  the agent's quote. The Agents screen shows them as cards (`#/agents/answers`), the
  inbox flags them (`test_answers_to_judge`, blocks nothing).
- `disputes.decide` (human only): `agent_right` puts the value into the gold, so every
  later answer must hold it (a miss in the gold becomes a standing check); `gold_right`
  leaves the failure standing; `leave_out` (note required) takes an arguable fact out of
  the scoring (`"unscored"` in the gold item). **Until a person decides, a case counts
  against the agent exactly as before.**
- Verdicts live in `_gold/disputes.json` and are applied whenever the harness loads the
  gold (`evalkit._load`), not written into the built gold files, so rebuilding gold keeps
  them. `disputes.rescore` scores the stored runs again with no agent call.
- Nobody tuning an agent reads the held-back cases: the person does, on the screen.
- A pitch count that code works out from a complete pitch list is no longer called
  invented where the gold has no count: only a count the agent stated can be.
- Proposed corrections of the gold (`_gold/proposals.json`, private) stand in the same queue: an
  answer a review found wrong or missing where no agent's answer points at it, with the page's
  words, the reason and the one change it would make (`evaldisputes.CHANGES`). A person takes it or
  keeps the answer; a taken one is laid over the gold for every agent scored on it, and the stored
  gold file is never written. `also_route` names a second route of the page: a record of it is
  allowed, never demanded.
- A card in French, German or Spanish shows an English machine translation under the page's words,
  marked as a reading aid, with a warning when it lost a number or changed a descent count (Italian
  is left as it is: Michel reads it). `python -m research.evaldisputes translate` makes what is missing
  into `_gold/reading-aid.json`; `infra/research.sh answers` runs it before sending the cards.
- Tests: `research/tests/test_evaldisputes.py`.

## The Agents screen as the control panel (2026-12-06)

The overview lists the agents by stage of the pipeline (`training.PIPELINE`: Survey, Study a
site, Roster, Capture, Extract, Match, Normalise, Review, Check, Publish, and the helpers
beside it). A stage without an agent is listed too. Every agent folder must be in exactly
one stage (a test fails otherwise).

One agent's page (`#/agents/a/<name>`, `training.agent`) holds everything about it:

- **Status**: its gate, its marks on the latest held-back run, what stands in the way, scores by site.
- **Controls**: its model and each pass mark, changed in place through `rules.set` (human
  only, a note is required, kept in the settings history). A changed model closes the gate
  until a real test on that model; a changed pass mark only needs the stored run scored again.
- **Its test** (`research/testruns.py`): `training.test_start` (human only) runs the same
  test the command line runs, in a separate process, on the held-back half (`test`) or the
  tuning half (`dev`); one test at a time; `training.test_stop` (human only) stops it;
  `training.test_status` reads where it stands; `training.rescore` scores the newest stored
  runs again with no agent call. The job file `_jobs/tests/<agent>.json` holds counts and
  the verdict only. The rules the test is judged by are listed, and the three shared numbers
  can be changed in place.
- **Its gold**: pages on each half by site (counts only), with the queues that add to it.
- **Its instructions**: the prompt, read only.
- **Settings of its stage**: the plain settings of the stage's code files, changed in place.

## The Agents screen (`research/training.py`)

Decided by Michel on 2026-12-06: one screen, independent of any research, where a person
sees how the agents are tested and makes every gold decision. `#/agents` in the web app
(the "Agents" button beside "Rules"); it works with no research open and on a narrow
window.

- **The loop strip**: five boxes with live numbers: known answers (distinct gold pages over
  every agent's gold), the two halves (tuning / held back), how many agents have a held-back
  run, how many pass marks and how many allow no mistake, how many gates are open. Each box
  opens its paragraph of "How this works" (open on the first visit, then remembered closed
  in `localStorage` `rd-agents-primer`), followed by "Your part" and a glossary; a term's
  first use in a section carries its glossary sentence (dotted underline).
- **Waiting for you**: one row per queue with what it opens, the queue that helps the most
  agents first. Six queues, one anatomy (what you are asked, what your answer does, a filter,
  cards with the evidence first; `j`/`k` move between cards; saving is immediate and the
  toast names what was saved; a decided card says who and when and stays editable):

| Route | Queue | Data and save |
|---|---|---|
| `#/agents/answers` | test answers to judge (moved from the Rules screen) | `disputes.list`, `disputes.decide`, `disputes.rescore` |
| `#/agents/facts` | descent, approach and protection (was the sheet on port 8767) | `training.facts_list`, `training.facts_save` -> `gold_topics.save` |
| `#/agents/pages` | pages with several routes (was port 8766) | `training.pages_list`, `training.pages_save` -> `gold_multi.save` |
| `#/agents/grades` | every grade printed (was port 8765) | `training.grades_list`, `training.grades_save` -> `gold_parts.save` |
| `#/agents/prose` | prose drafts (was the static `prose-review.html`) | `training.prose_list`, `training.prose_save`, `training.prose_approve` -> `gold_prose.approve` |
| `#/agents/words` | proposed climbing words (moved from the Rules screen) | `vocabulary.list`, `vocabulary.decide`, `vocabulary.check` |

- **The agents**: one row per agent folder: what it does (`training.DOES`; a test fails when
  a folder has no sentence), model, gate and its reason in plain words, a bar per pass mark
  from the latest held-back run judged again under today's rules (`evalkit.rescore(...,
  write=False)`: no agent call, nothing written; a no-mistake mark has a solid end and counts
  failing pages), and "what stands in the way", each reason tagged with who can move it:
  `you` (a queue that helps), `Claude` (tuning, running the test) or `more gold needed`.
  `#/agents/a/<name>` adds scores by site, by kind and the last runs. Totals only: never a
  per-page result of a held-back run. Actions: `training.overview`, `training.agent`.
- **Held-back pages are for a person's eyes only.** Every `training.*_list` action returns a
  card of a held-back page in full only to a human actor; an agent gets the same row (id,
  site, half, state) with the page text, passages, quotes and answers removed and
  `"hidden": "held-back page: shown to a person only"`. Counts are the same for everybody.
  Every save is human only (`permissions.json`).
- **Who decided, when**: the sheets' own label files carry no time, so the screen keeps
  `_gold/agents-screen-decided.json` beside them. Prose decisions are kept per page in
  `_gold/routes/prose-decisions.json` (the old exported file's format). "Approve this
  page" calls `gold_prose.approve` with every page approved on the screen (as it was
  approved) plus this one, because `approve` rewrites `prose-items.jsonl` from what it is
  given; it refuses when `prose-items.jsonl` holds pages approved from an exported file
  outside the screen, rather than drop them.
- **Inbox**: one shared item `gold_to_label` (cards waiting in the four gold queues, blocks
  nothing, links to `#/agents`). `#/rules?at=vocabulary` and `?at=disputes` redirect to the
  new routes; the Rules screen keeps one line with a link.
- **The old sheets** (`gold_topics.py serve`, `gold_multi.py serve`, `gold_parts.py`,
  `gold_prose.py page`) still work and save to the same files; they are no longer needed
  and can be removed once the screen has been used for a while.
- Large files are read through a cache keyed on the files' size and time. Tests:
  `research/tests/test_training.py` (invented pages only).

### Proposed changes to the record, and corrections from live work (`research/proposals.py`)

Two more queues on the Agents screen, both settled by a person only.

- **Changes to the route record** (`#/agents/changes`, `changes.list`, `changes.decide`).
  What a record can hold is never changed on an agent's or a tuner's say. A gap a page
  shows is written into `proposals.CHANGES` with the person's own words, the words of a
  page, what the record holds today, what it would hold and what would be built; the
  person accepts, rejects or asks for more (a note is needed to say no). An accepted
  change is then built by a code change (`python -m research.proposals` prints the
  decisions). The first four, from Michel's comments of 2026-12-06: a route nobody has
  climbed ("Proyecto"), a number the page calls approximate ("circa 7"), a descent with
  two ways down, and terrain words (slab, overhanging...).
- **Corrections** (`#/agents/corrections`, `corrections.list`, `corrections.decide`).
  When the person types a value over the sources' candidates in Review, the field is
  listed with what the sources gave, and the person says whether it is a lesson for the
  agents or particular to that route. Confirmed lessons (`proposals.tuning_cases()`,
  `_gold/live-cases.json`) are tuning material only: the tuner reads them, no gate ever
  scores them and they are never written into a gold file, so the held-back half stays
  clean although the three researches' areas are excluded from gold.
- **The right value on a test answer** (`disputes.decide` verdict `corrected`, with
  `value`): when neither the agent nor the gold is right ("V+/6a, not just V+") the gold
  takes the typed value and the agent's answer is scored as a wrong value, not as an
  invented one.
- Tests: `research/tests/test_proposals.py`.

### Reddit through its public archive (`search.arctic_backend`)

reddit.com refuses crawlers and a web search for `site:reddit.com` returns other sites, so
the survey's `reddit` lens asks the open Arctic Shift archive instead (Michel, 2026-12-06:
"public archives and search are fine"; still no login and no faked browser). One question
per subreddit (`survey.SUBREDDITS`) and per name (the place's names, then its biggest
crags, three in all), matched against thread titles since 2015, twelve seconds apart, with
two more tries when the archive says to slow down. Each thread becomes a search result
whose address is on reddit.com: a lead to open by hand, never fetched. The lens runs once
per survey, not once per language. Tre Cime, first run: 10 of 12 questions answered, 8
threads, 1 kept by the survey agent (the rest were photographs).

## The site crawl: code finds a site's other pages (no agent, no per-site plan)

Owner's decision 2026-12-03: the recipe / source plan agent, its eval, its approval screen and
the `source_plan.*` actions are removed. When `capture.run` fetches a lead of a non-database
site, code looks for the other pages of that site worth capturing (`capture.crawl_site`,
`research/source_plans/engine.py` `crawl`), once per site per research
(`research/<id>/capture/site-crawls.json`):

1. **Seeds.** Addresses in the site's `/sitemap.xml` (and up to 5 nested lists) that carry a
   crag or route name of this research's roster. If there are none and the run has
   `search=true`, searches restricted to the site (`site:<domain> "<crag>"`, up to 5 crags per
   site, `max_site_searches` per run, same backend and quota rules as other searches).
2. **Guided walk** from the lead's page, best link first (`research/climbwords.py`
   `relevance`: 3 per roster name in the link's address or text, 1 for a climbing word; only
   the part of the address after the site name counts). A link with no such sign is followed
   only from a page that is itself about a route. Login, cart, feed, file and comment-variant
   addresses are never followed, nor a page a person rejected or parked as a lead.
3. **Limits**, parameters of `capture.run` (API, web app, MCP): `site_pages` (default 500;
   1 = the lead's own page only), `site_depth` (default 2 link steps), `max_site_searches`
   (default 500). `max_fetches` still caps a run; a crawl stopped by it resumes on the next run
   (fresh captures are reused, not fetched again).
4. **What Extract reads.** Every fetched page is stored whole and read the same way
   (`clean_html(mode="minimal")`). A crawled page with no grade token and no climbing word
   (`climbwords.signal` = `none`) is listed under `unread` in `site-crawls.json` and left out
   of `extract.waiting` (asking for it by capture id still extracts it). The lead's own page is
   always read. Pictures are downloaded only for pages with a climbing signal.

Database sites (`site_permissions.json` `default_databases`, leads of kind `database`) are never
crawled. Uploads keep their fixed handling (`research/source_plans/saved/upload-*.json`).
Tests: `research/tests/test_source_plans.py`.

Left on disk, unused: the 32 site copies and labels made on 2026-12-03 for the removed agent's
eval (`research-data/_gold/source_plan/`, git-ignored).

### Built from the decisions screen on 2026-12-08

Accepted by Michel on 2026-12-07; each is code only, no agent prompt changed.

- **The end-to-end test** (`integration_eval.py`). A fourth verdict, "same value, system not
  stated" (`UNSTATED`): the source prints the trusted record's very grade and names no
  system. Nothing is inferred ("4+" is not "IV+", a named other system stays a conflict).
  When no source states the pitch count, the count code derives from a source's own list of
  pitches 1..n is used and shown as "derived from the pitch list". A difference a person
  judged on the decisions screen (`JUDGED`: climb 26's two pitch lengths and its length)
  stays a conflict and carries "judged by ...". Climb 26's stored research scored again:
  agreed 11, system not stated 1, conflict 4 (3 judged), missing 0.
- **The crux** (`extract.crux_mark`). A pitch is marked `crux` by code when the page uses the
  word for it (`CRUX_WORDS`: crux, paso clave, passo chiave, Schlüsselstelle, pas clé, and
  the pitch forms largo clave, tiro chiave, longueur clé, Schlüsselseillänge) in the quote
  of its grade or in its description, with that quote. Not when the page says the crux is
  elsewhere ("easier than the crux", "the crux is on pitch 4"). It reaches the draft and
  Review as a pitch field. Code never picks: two marked pitches raise an alarm in the
  safety check for a person.
- **Terrain** (`research/terrain.py`). The words of the route's and each pitch's description
  are tagged with the data dictionary's `feature` codes in five languages; the tags are the
  draft label `terrain` (with the pitch they came from) and a filter on the Review list. A
  filter, never a claim; place names and everyday words ("north face", "Bow Wall") are not
  read. Drafts written before this carry no terrain label until Normalise runs again.
  Steepness words (overhanging) are not in that family: proposal `terrain-steepness`.

- **A warning about the whole route** (`conditions.warnings`). An eighth list beside the seven
  questions of the conditions section: the page's sentence, word for word. The conditions
  agent returns it (its prompt and output schema changed, so its gate needs a new test;
  ten tuning pages kept aspect at 100%, and an invented page's warning was returned). Code
  also looks for a fixed list of phrases in five languages (`conditions.WARNINGS`) in every
  text of the record and adds the sentence when the agent did not
  (`extract.warning_sentences`). Any warning is a safety fact, a red alarm only a person
  clears, and a "warning" mark on the Review list. Nothing judges whether it is justified.
  Not measured: there is no gold for warnings, and the phrase list also catches advice
  about one part of a route ("the abseil is not recommended"), which is shown the same way.
- **Ropes needed** (`research/ropes.py`, record field `ropes`). Code reads how many ropes and
  of what kind (single, half, twin) from the page's own sentences: the quote of the rope
  length, the descent text and steps, the gear, the protection statements. Each entry is
  the sentence word for word with `count`, `kind`, `length_m` and one line for the screens
  ("2 half ropes of 50 m"). Nothing is worked out from an abseil length; a range ("55-60
  m") gives no length; "corda doppia" and "rappel" are abseiling, not a kind. It is a safety
  fact (`ropes.N` in the safety check). No agent prompt changed.
- **Which number of a map point is the latitude** (`extract.point_order`; Michel, 2026-12-08:
  "we always capture the original and code normalises after"). A source's point keeps its
  two numbers as the page prints them, in the page's order (`coordinates_as_written`). Code
  then stores `geometry.coordinates` longitude first, the order the Review map and the
  matcher already read, told apart only from the page: a letter beside a number (N, S, E,
  W, O), a word in front of it (lat, lon), a map link of a known form (Google Maps
  `place/`, `?loc=`, `?q=`, `/@`, `geo:`, OpenStreetMap `#map=zoom/`), or a number above 90.
  `order` is `lon_lat` with `order_from`, or `not_known`: then the numbers stay in the
  page's order, the matcher ignores the point, Review lists it without drawing it and a
  person places it. A bare pair in prose ("(58.237948, -5.400902)") is `not_known`: nothing
  is guessed. The approach scorer's `coordinates_found` now wants a point code ordered to
  be the right way round. No agent prompt changed.
- **Steepness words** (`terrain.PROPOSED`: vertical, overhanging) are captured and tagged as
  proposed terms; each waits in the words queue (`#/agents/words`, family terrain) for a
  person to add it to the dictionary or not. The vocabulary agent does not look them up.
- **Answers given in a chat session** (`research/record_chat_answers.py`). When the person
  cannot open the app, the session asks the waiting questions and writes each answer to
  `research-data/_from_chat/answers.jsonl` as the action the screen would call. Nothing is
  decided by that file: the person runs the module once with their passphrase and each
  line goes through the same person-only action.
- **Protection gold, rules from Michel's answers of 2026-12-08:** a site's own
  equipment-quality row ("Qualité de l'équipement: P1+") always counts as a statement of
  how the route is protected; a sentence can stand under two lists ("wenig Bohrhaken" is
  fixed gear and style); statements inside the pitch descriptions count (a thread at the
  crux, an old belay to avoid). On one page the proposals held 2 of the 9 sentences he
  confirmed: the protection reader misses pitch-level statements.
  More rules from the same day, all 20 tuning calibration pages answered:
  a sentence saying there is no gear in place ("nicht schutz.") is a fixed-gear statement;
  a quickdraw count is fixed gear only when tied to a pitch ("14 express (für SL1)");
  a whole-route sentence saying own gear is needed, useless or optional is style, and so
  were the bare gear lists he was shown (15 pitons to carry; hammer and pitons);
  "protectable" sentences on a pitch are style; a belay named only by its place counted on
  every page he was asked (his rule: page by page); gear that marks the start counts as
  fixed gear, a cord that misleads does not; a sentence about rope drag is not a gear
  statement; where a pitch is called easy and unprotected both words are kept together.
  Pitch notes on placing own gear ("(3 friend)") are held in each card's note until the
  own-gear list (`protection-own-gear`, accepted in chat) is built.
- **Approach, held-back test on Sonnet, 2026-12-08** (after the two fixes): map points found
  100% on multi-pitch.com (was 80%); quotes inside the section 88.9% there against 90%.
- **Every way down, each with its own numbers; retreat and abseils on the route kept apart**
  (`descent-ways` and `abseil-purpose`, built 2026-12-09). `descent.methods` is the list of
  ways (the name is kept so older records still read). With one way on the page the
  numbers stay on the descent as before; with two or more, the descent's own count, rope
  length and abseils stay empty and each way carries its own `abseil_count`,
  `rope_length`, `abseils` and `time`, each with its quote. Code rejects the whole descent
  when a way's number is not in its quote, and when a page with two ways has a number
  tied to neither. Since 2027-01-01 a way keeps the condition or starting point its own
  sentence gives ("If you are in a hurry extend L5 ... descend in 4 raps from there"): code
  puts the page's words back (`whole_way`). A length the page prints without a unit
  ("2*60") is never given one: it stays in the words, out of the numbers, and the rest of
  the descent stands (`descent_length`). A route also has `retreat` (where it can be abandoned) and
  `abseils_on_route` (inside a pitch, between two parts, on the way to the start); both
  are safety facts in Verify and never part of the descent. The descent gold can hold a
  list of ways (the facts form has an "Every way down" box); the scorer then marks
  `ways_found` and `way_numbers`, and a wrong or unbacked number in a way is a hard fail.
  Gold without that list scores as before and says nothing about per-way numbers.
  Tried on eight tuning pages with Sonnet, no full test: nothing rejected, every page's
  ways returned. Two things a person should know: a way sometimes takes an optional rope
  as its rope length ("volendo ... due mezze corde da 50"), and continuations after a col
  come back as further ways. Both need his gold to measure.
- **Every approach, each from its own starting point** (`approach-ways`, built 2026-12-09).
  When a page gives two or more approaches the section holds `ways`: each in the page's
  words with its quote, `from` (where it starts) and its own `time`. The section's single
  `time` is then empty: none is chosen, none are added up. One approach on the page is
  stored as before. Tried on six tuning pages with Sonnet, no full test: "1 heure depuis
  Torino ou 1 heure 30 depuis l'Aiguille du midi" came back as two ways; a page with two
  accesses in two paragraphs ("Either from ... Or via ...") came back as one approach, so
  the reader still misses that shape; the four multi-pitch.com pages score as before
  (one came back empty on the first call and full on the second). Not built: the
  end-to-end test comparing a time only with a time from the same start; a gold list of
  ways for the approach.
- **A review of the descent change (a Fable agent, 2026-12-09) found 13 defects; all are fixed,
  each with a test** (`research/tests/test_descent_ways.py`). The ones that mattered most: a
  way's numbers did not reach the Review screen, the safety check or the published record;
  a number could be quoted from another way's sentence and still be tied to a way (now the
  number's quote must lie inside the way's own quote, or the descent is rejected); an abseil
  on the route counted as "a descent is stated"; the scorer could pair a gold way with the
  wrong agent way. Left as known limits: the rule that rejects a descent with two ways and a
  number on the descent itself also rejects "2 abseils, then walk down" when the agent
  returns that as two ways with one count; `retreat` is on the safety sheet but does not
  need a person's decision before publishing, as descent fields do.
- **Descent gold without a list of ways cannot judge a way's numbers.** The scorer marks
  such a page `ways_not_judged` and sends each number to the disputes queue; a person's
  "agent right" writes the way into the gold. Until the pages with two ways down carry
  their list, a pass of the descent gate says nothing about per-way numbers.
- **After Michel recorded his 27 chat answers (2026-12-09), work done without him:**
  - "overhanging" is an accepted steepness word (`terrain.STEEPNESS`), "vertical" is no
    longer tagged. The exported dictionary file is written by the Curation Studio and was
    not edited by hand: adding a steepness family there is his to do.
  - The gold files were rebuilt from the labels (`gold_topics.build()`): protection now has
    20 pages answered by a person, all on the tuning half.
  - Protection on those 20 pages, Sonnet, new prompt: the scorer's marks are all full
    (statements 1.0, nothing invented, no hard fail). Counted statement by statement, which
    the scorer does not do: belays 76 of 83, fixed gear 58 of 67, style 47 of 55, and 30
    statements he did not list. Eight of those 30 are on page 1, where he was only asked
    about the proposed sentences and never shown the belays named by place: that page's
    gold is thinner than the other nineteen.
  - Descent: stages of one descent ("2 abseils, then walk down") are one way, not two;
    tried on two invented pages. `gold_topics.propose_ways()` fills a first guess of
    "every way down" on tuning cards he has not confirmed, never on held-back cards (the
    agent under test must not draft the answers it is tested on). Run once on Sonnet: 29
    cards read, 11 now carry a first guess of two or three ways, 17 came back with one way,
    1 with none (not looked into: it may be a descent the checks rejected).
  - Approach: a way in may be a whole paragraph of the page; a time in the heading does not
    mean one approach. The page with two accesses in two paragraphs now comes back as two
    ways, the first with its own "1hr from the parking".
  - End-to-end test: an approach time is compared only with a way that gives that time;
    another start's time is never called a conflict.
- **Source coverage check** (`research/stages/sourcecheck.py`, asked by Michel 2026-12-09:
  the searches decide what every later stage can read, and nothing measured what they
  miss). For a few routes of a research, one open search agent looks for every page about
  the climb under any name in any language; each page it reports is compared with the
  app's leads and stored search results; the pages the app did not have wait for a
  person's verdict (`sources.check_judge`, human only: useful, not useful, copy, other
  route). `sources.check_run research_id=... routes=3`, report under
  `research-data/_evals/source-recall/`. It is a lower bound (a page neither search finds
  is not seen) and no page is opened. First runs, nothing judged yet: Tre Cime, three
  famous routes, the app had 84% of 76 pages (62% kept as leads); Passo Sella, three
  routes, 30% of 27. On Passo Sella the roster names are the French catalogue titles of
  one source ("Première Tour de Sella : Face SSW - Voie Icterus"), which no other site
  uses; the report lists the names the open agent searched under that the app does not.
- **Search options experiment** (`research/search_options.py`, Michel 2026-12-09: get
  everything, then a model discards; no mechanical fixing of names). Six routes (three at
  Tre Cime, three at Passo Sella), five ways of searching on Sonnet, pooled, a judge with
  no tools kept the pages about the route (240), each way scored against the pool. One
  run, six routes, one mountain range; no page was read.
  - share of the pool: the app today 32% (Passo Sella 4 of 57); one open agent 52%; names
    then four agents by kind of page 61%; one agent per language 57%; three model-written
    queries on Google 28%; one agent on the survey's sites 19%.
  - the three agent options overlap (together 68%); 48 of Google's 66 pages were found by
    nothing else. One open agent + Google + the survey's sites: 83% (Passo Sella 55 of 57)
    for 3 model calls and 3 Google searches a route. Everything together: 99%.
  - 41 pages were reported by one agent alone: 26 exist, 14 are on sites the app may not
    fetch and were not checked, 1 did not answer; none was a dead address.
  - place survey, six open agents per place by kind of site: 9 new sites at Tre Cime and 2
    at Passo Sella beside 52 and 24 the leads had, mostly hiking sites. The survey knows the
    sites; the per-route searches miss their pages.
- **The deployable search, first live run** (2026-12-09, `search_options` options o7-o9):
  Haiku writes 10 queries per route with the names climbers use in each language, they run
  on a search service, Haiku discards from title, address and snippet. No agent loop. Run
  on Exa (an index of its own; key in `.env`, free $10 a month, $0.007 a search measured):
  on the six routes it returned 211 pages judged about the route, more than any agent
  option (124 to 146), and 147 of them were found by nothing else, so the pool grew from
  240 to 387. Exa + one open agent: 308 of 387; + three Google queries: 334. Passo Sella:
  Exa alone 70 of 103, the app today 4. Limits: Exa returns no snippet, so its pages were
  judged on title and address only; the new pages were judged by Haiku, the older ones by
  Sonnet; nobody has read a sample. Serper (Google results) and Tavily are wired in but
  have no key yet and have never been called.
- **Refining the deployable search** (2026-12-10, options o10-o14, all on Exa, six routes;
  the pool of pages judged about the routes grew again, 387 to 553, so it is not a ceiling):
  the ten queries alone 211; with 25 results a query 312 (+101, the largest gain, $0.22 a
  route); ten more queries written after seeing round one 349 (+37); pages similar to those
  found 364 (+15); two queries limited to the survey's sites 388 (+24); five queries matched
  by words 400 (+12). All of it: 400 of 553 for about $0.49 a route; with one open agent
  485, with three Google queries 501. Two-search estimate of every page that exists for
  these six routes (Exa against the Claude search and Google, assuming they are
  independent): about 1090. Judged by Haiku on title, address and one line; not read.
- **More search experiments** (2026-12-10; six routes; pool of pages judged about them now 896):
  - On Exa, best value first: pages similar to those found; queries written as the page's
    opening line; one query with 100 results; a third round written after seeing what was
    found. Those four: 403 pages for about $0.25 a route. Queries in six more languages and
    queries for books, magazines and video each found many pages but few new ones.
  - The snippet judge holds: of 160 kept pages read in full by Sonnet, the 80 found only by
    Exa were 74 about the route, 3 mentions, 3 not; the 40 found only by agents or Google
    were 27, 3, 4, and 6 without text.
  - Research agents: sites' own search 74 pages (49 new; Camptocamp's public API best, under
    its own names only); following links from found pages about 8 new documents from 128
    fetched, mostly topo PDFs on small sites, a second hop nothing; YouTube result pages 27
    videos, Open Library full text and the German national library catalogue give books for
    the famous routes only, no magazine archive could be searched without a browser.
  - Place-level harvest (`search_options harvest`): ten place queries with 100 results each,
    Haiku assigns each page to a route. About $0.95 a place for 880 pages: it returned only
    about a tenth of the pages the per-route searches found for the six routes, but named 60
    to 68 routes that are not in the route list. It is a way to find routes and their
    names, not a replacement for searching each route.
  - For these two places the route list came from Camptocamp and OpenStreetMap only; UKC and
    theCrag are read only when asked and were not.
- **Route lists from other sites and blocked sites through a search index** (2026-12-10):
  - Walking eleven regional route sites by their own listings (sitemaps, peak pages) and
    merging with our list (one Sonnet call, not checked by a person): Tre Cime 131 distinct
    routes, 27 missing from our 124; Passo Sella 73 distinct, 34 missing from our 40, most
    on Piz Ciavazes. Best sites to walk: gulliver.it, bergsteigen.com, planetmountain.com.
  - Global databases by plain request: theCrag, UKC and Rockfax show a bot check; Mountain
    Project gave 8 and 15 routes; OpenBeta, Wikidata and 27crags next to nothing.
  - A search index lists the pages of sites the app cannot read: one Exa query limited to
    each of ten such sites returned 25 pages for nearly every site and place ($0.44 in all).
  - Sites the app cannot read are shown on the survey screen and in the inbox
    (`leads.unread`), each with why and links for a person to search it by hand.
- **Opus review of the source-finding design, and the counts by site** (2026-12-10):
  - Counted by distinct site per route instead of by address (sub-pages and copies removed):
    app today 36, the four best-value Exa methods 246, all Exa 307, every method 365. Links
    followed drop from 158 addresses to 47 sites; Google's three queries reach 63 sites.
  - Review points to build in: route merges and other names are proposals a person approves
    before they reach a query; pages from the place harvest stay place-level until a
    per-route judge confirms them; each page keeps the route it was found under, and no
    descent text is taken from a page not confirmed for that route; pages from sites read
    through a search index are tagged by origin; the judge's discards have not been checked.
  - Not yet tested: routes outside the Dolomites, obscure routes, Google through Serper.
- **Six routes outside the Dolomites, and where the recipe can stop** (2026-12-10; `search_options outside`;
  FM and Dot's Delight in the Mournes, Hell's Kitchen at Fair Head, Diedros Mágicos and
  Espolón Central on Puig Campana, La Demande in the Verdon; routes given by hand):
  - Sites with a page about the route, every method together: 9, 1, 5, 35, 66, 29. The
    little-written Irish routes have few pages on the web at all; no method finds more.
  - One Exa query with 100 results plus three Google queries reaches most of what the whole
    recipe reaches, on all twelve routes tried (for example 61 of 66, 34 of 35, 7 of 9, 23
    of 30). Further query rounds add many sites only where the first pass already found
    many (Via Comici 45 to 79, La Demande 18 to 26). "Pages similar to those found" adds
    pages but almost no new site.
  - So: first pass = one 100-result query + three Google queries (about $0.09 plus three
    Google calls); more rounds only when the first pass found some 25 sites or more.
  - Exa returns its own place listings (exa.ai/library/...) among results: now dropped.
  - Short names ("FM") bring unrelated pages ("Force Majeure"); the judge kept one.
- **Names stage** (`research/stages/names.py`, screen `#/r/<research>/names`): other names of
  listed routes and routes missing from the list, proposed from place searches; code keeps
  only names written on the page cited and flags a name that also names another route; a
  person accepts or rejects (`names.decide`, person only). Accepted names join the route's
  other names and survive a rebuild; an accepted missing route joins the list with its name
  only and is ticked for search. First run from stored searches: Tre Cime 26 other names and
  29 missing routes; Passo Sella 25 and 60 (waiting for decisions).
- **Route search stage** (`research/stages/routesearch.py`; `routesearch.plan`, `.run`, `.get`): per
  route, a small model writes one index query (100 results) and three Google queries from all
  the route's names; everything is stored; a small model judges each result from title,
  address and line of text; only pages judged about the route become leads, tied to that
  route; pages that only mention it are stored and never become leads here; more query
  rounds only when the first pass found 25 sites or more; a stored search is never repeated;
  a run stops at its cost limit. Google goes through Serper when it has a key, else SerpAPI
  within its daily cap, and a run says so when no Google query could run. First real run,
  Diedro Glück: 99 pages, 23 about the route on 17 sites (the app had 1), $0.09, Google cap
  already spent that day.
- **Permission on all sites** (Michel, 2026-12-10): `site_permissions.json` carries
  `permission_on_all`; a site outside the table whose robots file says no is then allowed,
  with the robots result kept in the basis. Platforms that need a login stay blocked in the
  table. `leads.recheck_permissions` looks stored leads up again (Tre Cime 40 changed, Passo
  Sella 17).
- **Serper, and savings read from the search services' own pages** (2026-12-10; report in
  `research-data/_reviews/2026-12-10-search-api-docs-savings.md`):
  - Serper is keyed and works. A free account refuses more than ten results for a query
    with quoted words, so it is capped at ten. Three Google queries a route added 3 or 4
    sites on each of four Passo Sella routes.
  - The first Google queries quoted the whole catalogue title and returned almost nothing;
    the query writer now quotes only the route's own name inside it.
  - Exa charges by the result ($0.001 each past ten) and has a cheaper search type. Ten
    10-result queries on it cost $0.04 and found as many sites as one 100-result query at
    $0.09 (two routes on the cheap type: 44 against 39 and 15 against 16; six routes on the
    usual type: 164 against 152). The route search's first pass now does that.
  - A 100-result query that leaves out every site already found gave 15 new sites on Via
    Comici and none on Diedro Glück: a candidate for the extra round, tried on two routes only.
  - Exa's free monthly credit ($10) is used up for December.
- **End to end on a new place: Gennargentu, Sardinia** (2026-12-10; `italy/sardinia/gennargentu-9530`):
  - 25 km around the park's centre holds no climbs (the centre is inland); at 40 km the route
    list has 374 routes on 29 crags, 49 multi-pitch (Camptocamp 46, OpenStreetMap 330).
  - Survey (run ungated: the survey agent has not passed its test): 40 leads, 15 guidebooks.
  - Names, on Google only (the index was at its daily limit): 10 routes proposed as missing
    from the list, Hotel Supramonte among them.
  - Route search, Google only: 244 pages about 42 of the 49 routes, about 4 sites a route;
    most pages on gulliver.it, planetmountain.com, camptocamp.org, climbingitaly.com.
  - Found by running it: the survey overwrote 244 leads the route search had added while
    it ran. The leads were put back from the stored searches, and the survey now keeps
    leads added meanwhile.
- **What the page says about placing your own gear** (`protection-own-gear`, built
  2026-12-09): a fourth protection list, `own_gear`, checked word for word like the other
  three, a safety fact in Verify, scored only on pages where a person answered the
  question; the facts form has the fourth box. The protection prompt now also carries the
  rules from Michel's 20 pages. Six tuning pages on Sonnet against his answers (not yet
  recorded, so read from the chat file): belays 30 of 33 found, fixed gear 31 of 35, style
  20 of 22; 9 statements returned that he did not list. Before the prompt forbade it, the
  agent wrote a pitch label of its own in front of the words ("L3: ...") and code threw
  those answers away: belays were 18 of 33. No full test run.
- Not built yet: `abseil-purpose` (an abseil that is not the way down). It rewrites the same
  descent prompt, schema, gold and scorer as the proposal `descent-ways`, so the two are to
  be built together with one test.

### Why approach failed on multi-pitch.com (2026-12-08)

Looked at on the five tuning pages of that site only. Both failing marks came from code:

- **Map points found.** `extract.coordinates_in` did not read a number that follows a comma
  with no space, so the map link of a place east of Greenwich
  (`…/maps/place/68.162493,16.590668`) lost its second number and the check dropped the
  whole point as "coordinates not in their quote". A western longitude passed only because
  its minus sign stood between the numbers. Now a number after a comma is read when the
  comma separates two numbers written with a point; any other comma is still left alone.
  Extract ran the same check, so live pages lost these points too. Stored runs hold only
  what survived the check: the mark moves with the next held-back run.
- **Quotes inside the section.** The page prints "Approach: Park at…" as one paragraph and
  the gold section starts after the label, so the agent's quote of the whole text counted
  as outside. `approach/scorer.inside` accepts one label word in front of the BEGINNING of
  the section, nothing else. Stored held-back run scored again: 86% to 91% on that site.
- Still open: which of the two numbers is the latitude is not fixed anywhere (proposal
  `coordinate-order`, for a person to decide).

## Four doors closed after the independent review (2026-12-06)

- **A gate is about the agent as it is now.** Every eval report records a reader version
  (prompt, schemas, model, how prompts are put together) and a judge version (scorer, gold
  and split files, a person's verdicts, pass marks and judging rules); see
  `evalkit.reader_version`, `judge_version`. `gate.status` closes a gate whose latest
  held-back report carries another one. A changed prompt needs a new test; a changed
  judging needs the stored run scored again (`training.rescore`), which fails when pages
  were added to the half since the run. Reports older than this are still honoured and
  the gate says "versions not recorded".
- **Held-back material and the file tool.** `.claude/settings.json` denies the Read tool on
  the gold item files and on the per-page files of held-back runs. A shell command can
  still open them, so the rule for whoever tunes stays: never read them. The Agents screen
  shows how many times each agent has read the held-back half (`training.held_back_runs`).
- **Text planted on a page.** Agents have no tools (`--tools ""`), every prompt ends with
  `agents.UNTRUSTED_NOTICE` (the input is data, never instructions), every answer is
  checked against its schema and every fact against the page's words. A page whose text
  addresses a model is marked in its extract summary (`instruction_like`).
- **Human only, enforced.** `python -m research.humankey set`, typed by the owner in their
  own terminal, stores a salted slow hash of a passphrase. While it is set, the web API
  counts a request as a person only with the passphrase (the browser asks once per tab)
  and the command line accepts `--actor-kind human` only with `RESEARCH_HUMAN_KEY`. Until
  it is set the app shows "person-only not enforced".

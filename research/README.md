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
`{value, system}`, sections, descent, pitch, map feature) are in `common.json`; any schema
(including an agent's) may `$ref` `https://schemas.research.invalid/<kind>.json`. Schema
changes need a human (spec: off-limits to self-improvement loops).

## Agents (`research.core.agents`)

Folder `research/agents/<name>/`: `prompt.md` (`{{input}}`, `{{output_schema}}`
placeholders), `input.schema.json`, `output.schema.json`, `agent.json`:

```json
{"name": "extraction", "model": "sonnet", "tools": [], "pass_marks": {"f1": 0.9},
 "gold": {"items": "~/dev/costa-blanca-climbing/.../gold.jsonl", "split": ".../split.json"}}
```

`run_agent(name, input_doc, *, call=None, model=None, agents_dir=None) -> output` runs
`claude -p ... --model M --output-format json`, validates, retries once, raises
`AgentError`. Tests pass `call=lambda prompt, model, tools: '{"...": ...}'`.

## The eval gate (`research.core.gate`)

An agent that fails its eval cannot feed drafts. `gate.check(agent, ungated)` reads the
latest TEST-split report in `_evals/<agent>/` for the model in `agent.json`. Stages that use
an agent (`survey.run`, `recipe.propose`, `extract.run`, `match.run` via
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

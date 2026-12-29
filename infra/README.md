# infra/ — AWS CDK (Python) for the multi-user trip planner

Infrastructure-as-code for the multi-user platform (plan:
`~/.claude/plans/shimmering-wandering-cupcake.md`, decision #36): Cognito auth,
DynamoDB + S3 data layer, HTTP API + Lambdas, and an isolated test stage.

## Layout

- `app.py` — CDK app entry; instantiates the four stacks in `eu-west-2`.
- `stacks/auth_stack.py` — Cognito user pool, Google IdP, groups, Hosted UI (M1).
- `stacks/data_stack.py` — DynamoDB tables (Trips / FlightCache / Quota / Jobs) + S3 (M2/M3).
- `stacks/api_stack.py` — HTTP API, JWT authorizer, Lambdas importing `engine/` via a layer (M2+).
- `stacks/test_stack.py` — fully separate test pool/stage/tables (M5).

M0 ships the stacks empty (they synth, deploy nothing meaningful) so every later
milestone lands as a reviewable diff against a working `cdk synth`.

## Working locally

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
npx aws-cdk@2 synth        # from this directory; no AWS credentials needed
```

The CDK CLI is an npm package (`npx aws-cdk@2`); the application code stays pure
Python. CI synths on every change to `infra/**` (`.github/workflows/infra.yml`).

Nothing is deployed automatically: `cdk deploy` is a manual, deliberate step.

## Bring it all up / tear it all down

Two scripts own the whole lifecycle — both idempotent, both safe to re-run:

```
./up.sh            # bootstrap (if needed) + deploy the corpus DB + load schema & corpus  (~35 min)
./down.sh          # destroy the corpus DB stack + delete its final snapshots            (~10 min)
./down.sh --all    # ALSO remove the CDKToolkit bootstrap — account left completely empty
```

What they cover, and don't:

- **`up.sh` deploys only `ClimbingAgentCorpusDb`** (Aurora PostgreSQL 16.13
  Serverless v2, scale-to-zero, TLS forced, port 5432 open to this machine's
  public IP only, credentials in Secrets Manager `climbing-agent/corpus-db`).
  The app stacks (auth/data/api/test) are plan-stage skeletons and are never
  deployed by script — each needs an explicit, deliberate `cdk deploy`.
- **No backups needed before `down.sh`** — `db/corpus.json` in git is the
  source of truth; `up.sh` rebuilds the cloud copy from it (proven 16 Jul
  2026: 220 routes, 181 areas). `down.sh` asks you to type `destroy` first.
- **Prerequisites**: aws CLI logged in, node/npx, python3, and the local
  `climbing-db` container running (`colima start`, then `cd db &&
  docker-compose up -d`) — the data load borrows its psql client.
- **Cost while up**: ~£0 idle; ~$0.12/ACU-hour only while querying.
  Cost while down: £0 (plus ~£0 for CDKToolkit's empty bucket unless you
  used `--all`).
- **Status right now: everything is DOWN** (torn down 16 Jul 2026,
  Michel: "keep all local with docker for the moment").

Aurora PostgreSQL Serverless v2 with **scale-to-zero**: ~£0 idle (storage
pennies), ~$0.12/ACU-hour only while queried, ~15s resume on first statement.
Cloud home for the taxonomies + climbs corpus (decisions #34/#35/#36); the
local Colima DB stays the day-to-day default.

- Credentials: Secrets Manager `climbing-agent/corpus-db` (host/port/user/password).
- Load / rebuild the cloud copy: `db/cloud-apply.sh` (schema + seeds + corpus.json restore).
- Point any db/ tool at it: set `DATABASE_URL` (see cloud-apply.sh for the DSN shape).
- Access is locked to one IP. When the home IP changes:

```
NEW_IP=$(curl -s https://checkip.amazonaws.com)
SG=$(aws cloudformation describe-stacks --stack-name ClimbingAgentCorpusDb \
  --query "Stacks[0].Outputs[?OutputKey=='SecurityGroupId'].OutputValue" --output text)
aws ec2 authorize-security-group-ingress --group-id "$SG" --protocol tcp --port 5432 --cidr "$NEW_IP/32"
```

(then optionally revoke the old rule with `revoke-security-group-ingress`).


## The research app online (`ClimbingAgentResearch`, 27 Dec 2026)

The research app's address is https://climbing-studio.micheluncini.com (since 2026-12-28).
`research.sh address` makes its certificate and DNS records from `research-address.yaml`
(stack `climbing-research-address`, us-east-1). CloudFront's own name forwards to it.

`./research.sh` is the one command: `deploy`, `push-data` (first time only), `key NAME`,
`status`, `wake`, `sleep`, `restart`, `log`, `pull-data DIR`, `answers` (the Agents
screen's decisions and answer keys, both ways), `destroy`. The design and the
costs are at the top of `stacks/research_stack.py`. The deploy policy `ClimbingAgentCdkExec`
was widened for it (v6): EC2 in London, roles named `ClimbingAgentResearch*`, its settings
and its buckets.

## Sign in with Google (28 Dec 2026)

It is the only way in; password sign-in is off (`with_google` in `stacks/login_stack.py`). A browser remembers the login for 90 days (`research/web/js/cloud.js`); signing out, or `remove EMAIL`, ends it. Only addresses on a list get in: `./google-login.sh allow EMAIL`, `remove EMAIL`, `list`. The
Google app (project `research-desk-519107`) is in testing, so an address must also be a test
user there. The pool, its sign-in address and the check live in `stacks/login_stack.py`.

The stack is still called `ClimbingAgentStudio`: it was the Curation Studio's, which was taken
offline and deleted on 28 Dec 2026. Only the login is left in it, and the pool refuses to be
deleted. **Never destroy that stack: the research app's logins live there.**

## AWS identities (18 Jul 2026)

Day-to-day CLI runs as the least-privilege user **`climbing-agent`**
(`[default]` profile) — it can read/write the corpus S3 bucket and nothing
else. Deploys and account administration use the **`admin`** profile
(`asyncloop`): `AWS_PROFILE=admin ./up.sh` etc. The 2020 admin key is
deactivated (kept ~a week for rollback, then delete); root MFA is enabled.

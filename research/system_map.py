"""How the whole system works, for the System screen (web.system; Michel, 2026-12-28: "a page
that explains all the architecture, one local, the other in AWS, with the db, API and agents").

Read live, so they cannot go stale: the agents, their models and gates, the actions and who may
call them, which service answers, the version. Written here by hand: what each part is for.
research/tests/test_system_map.py holds the written part to the code: it fails when an AWS
service, a data folder, an address of the API, a stage or an agent is added or removed, or a
number below changes, and this file does not say so. Change this file in the same commit.

No account numbers, resource ids, keys or people's addresses here: only what a part does.
"""
from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Numbers of the online setup. The infrastructure's own files are not on the server, so they are
# repeated here and the test compares them with infra/.
ONLINE = {"server": "t4g.small", "disk_gb": 16, "idle_min": 40, "copy_min": 10, "versions_days": 60,
          "pass_h": 1, "remembered_days": 90, "month_usd": 3, "wait_s": 20}

# A box: name, what it does, kind (person, door, app, data, model, outside), and what it is made of.
def _b(name, does, kind, made=""):
    return {"name": name, "does": does, "kind": kind, "made": made}


APP = [
    _b("API", "Receives every click as one named action and sends back the answer.", "app", "FastAPI"),
    _b("Action layer", "Checks who is asking and what they may do, then writes it in the log.", "app", "research/core/actions.py"),
    _b("Stages", "The code that does the work of each stage: fetching, checking quotes, grouping, drafting.", "app", "research/stages/"),
    _b("Agent runner", "Checks the agent's gate, sends it the page and refuses an answer of the wrong shape.", "app", "research/core/agents.py"),
]
SITES = _b("Climbing websites", "Pages and pictures, at most one request a second per site. No logins; a site that refuses is left alone.", "outside")
SEARCH = _b("Search services", "Find pages about a place or a route, under a daily limit.", "outside", "Serper, Exa")


def setups() -> list[dict]:
    from research.core import models
    n = ONLINE
    return [
        {"id": "mac", "title": "On your Mac",
         "line": "One program on your computer. Nobody else can open it, and the agents can use your Claude subscription.",
         "rows": [
             {"boxes": [_b("Your browser", "The screens, at 127.0.0.1:8895. Only this computer can open that address.", "person"),
                        _b("Terminal", "The same actions as typed commands.", "door", "python -m research"),
                        _b("Claude and other agents", "The same actions through MCP, without the ones only a person may do.", "door", "research/mcp_server.py")]},
             {"arrow": "every request is one named action", "frame": "The app, one Python program", "boxes": APP},
             {"arrow": "reads, writes and asks", "boxes": [
                 _b("Data on your disk", "Everything the app knows, as files. Never in the public code.", "data", "research-data/"),
                 _b("Claude", f"Your subscription through the claude command, or {models.BEDROCK_NAME} on AWS. You choose on the Agents screen.", "model"),
                 SITES, SEARCH]}]},
        {"id": "aws", "title": "Online, on AWS",
         "line": "The same program on a small private server in London. It sleeps when nobody uses it, so it costs little.",
         "rows": [
             {"boxes": [_b("Your browser or phone", "climbing-studio.micheluncini.com", "person"),
                        _b("Google sign-in", f"The only way in, for allowed addresses. This browser stays signed in for {n['remembered_days']} days.", "door", "Cognito")]},
             {"arrow": "HTTPS only", "boxes": [
                 _b("Front door", "One address for everything. It sends each request to one of the three below.", "door", "CloudFront, Certificate Manager")]},
             {"arrow": "one of three ways", "boxes": [
                 _b("The screens", "The page itself: private files, handed out by the front door.", "door", "S3"),
                 _b("/api", "Your clicks, over a private link. The server takes no connection from the internet.", "door", "VPC origin"),
                 _b("/wake", "Starts the server when it is asleep. Needs a sign-in too.", "door", "API Gateway, Lambda")]},
             {"arrow": "through /api, with your sign-in checked", "frame": f"The server, the same program as on your Mac · sleeps after {n['idle_min']} idle minutes",
              "made": f"EC2 {n['server']}", "boxes": APP},
             {"arrow": "reads, writes and asks", "boxes": [
                 _b("Data on the server's disk", f"The same files as on the Mac, but a separate copy. Only the Agents screen's decisions and answer keys are carried between the two, when asked (infra/research.sh answers). {n['disk_gb']} GB, encrypted.", "data", "EBS"),
                 _b("Safety copy", f"The data again, every {n['copy_min']} minutes and before sleeping. Old versions are kept {n['versions_days']} days.", "data", "S3"),
                 _b("Claude on AWS", f"{models.BEDROCK_NAME} for every agent, stopped at ${n['month_usd']} a month by the app's own estimate.", "model", "Bedrock"),
                 _b("Settings and keys", "Read when the app starts. Keys are stored encrypted.", "data", "Parameter Store"),
                 SITES, SEARCH]}]}]


DIFFERENCES = [
    ("Who can open it", "Only this computer", "Only allowed Google accounts, from anywhere"),
    ("Who you are", "The name you type in the app", "The Google account you signed in with"),
    ("Agents run on", "Your Claude subscription or AWS, your choice", "AWS only"),
    ("Limit on agent cost", "The subscription's own limits; a daily limit on AWS", f"${ONLINE['month_usd']} a month, by the app's estimate"),
    ("Data", "research-data/ on your disk", f"The server's disk, copied every {ONLINE['copy_min']} minutes"),
    ("When it runs", "While the app is started on your Mac", f"Wakes when you open it, sleeps after {ONLINE['idle_min']} idle minutes"),
    ("A long run", "The page waits for it", f"After {ONLINE['wait_s']} seconds the page gets a job number and keeps asking"),
    ("New version", "Restart the app", "infra/research.sh deploy, by hand"),
]

# The nine stages of the strip (js/steps.js). `agents` come from research/training.py PIPELINE.
STAGES = [
    {"id": "brief", "title": "Place", "screen": "", "code": "Finds the point on the map and keeps the area.", "you": "Name the place and set the radius.", "writes": "brief.json"},
    {"id": "survey", "title": "Survey", "screen": "leads", "code": "Runs the searches and merges the results into one list of leads.", "you": "Approve each lead before anything is fetched. Record permissions.", "writes": "leads.json, survey/"},
    {"id": "roster", "title": "Roster", "screen": "roster", "code": "Reads the climbing databases and lists every crag and route in the area.", "you": "Tick the routes to research. Decide other names.", "writes": "roster.json, names/"},
    {"id": "capture", "title": "Capture", "screen": "roster", "code": "Fetches approved pages and pictures and stores them exactly as they came.", "you": "Set the search budget.", "writes": "capture/, routesearch/"},
    {"id": "extract", "title": "Extract", "screen": "roster", "code": "Checks every quote against the page. A value without its quote is thrown away.", "you": "Start the run.", "writes": "extract/"},
    {"id": "match", "title": "Match", "screen": "match", "code": "Groups records that may be the same route.", "you": "Confirm, reject or map each match.", "writes": "match/"},
    {"id": "normalise", "title": "Normalise", "screen": "review", "code": "Builds one draft per route, in metres and on one grade ladder. The original words stay beside it. English of a descent text that changes a number or a direction is thrown away.", "you": "Nothing to decide.", "writes": "draft/"},
    {"id": "review", "title": "Review", "screen": "review", "code": "Shows the sources side by side and lists what is out of date.", "you": "Decide every field. The descent is yours alone.", "writes": "draft/, audit/"},
    {"id": "publish", "title": "Publish", "screen": "published", "code": "Checks every descent fact and pitch length again, then runs the checklist.", "you": "Clear each red row with a reason, then publish.", "writes": "verify/, record/"},
]
# working agents no stage checks the gate of (no gate.check for them in the code)
UNCHECKED = ("websearch", "leftovers")
# groups of PIPELINE that share a stage of the strip; the helpers belong to none
SHARES = {"study": "survey", "audit": "review"}

READING = [
    ("One stored page", "Its cleaned text, with its pictures listed."),
    ("One call, seven jobs", "The seven page readers are asked together, each with its own rules and its own answer."),
    ("Code checks", "Each quote must be in the page and each number in its quote. What fails is dropped and noted."),
    ("One record per route", "The seven answers are joined by route name and saved with their quotes."),
]
EARNING = [
    ("Known answers", "Pages whose right answers a person or the site's own data has settled."),
    ("Tuning half", "Used to improve the agent's instructions."),
    ("Held-back test", "Pages nobody tunes on. Only you can start it."),
    ("Gate", "Open when every pass mark is met. Closed, a stage runs only if you accept \"ungated\", and its output is marked."),
]

# (folder or file, what it holds, who writes it)
PLACE_DATA = [
    ("brief.json", "The place, its point and radius", "you"),
    ("leads.json", "Every source found, and your decision on it", "Survey, you"),
    ("survey/", "What each survey run found", "Survey"),
    ("roster.json", "The crags and routes of the area", "Roster, you"),
    ("names/", "Other names of routes, and your answers", "Roster, you"),
    ("routesearch/", "The searches made for each route", "Capture"),
    ("capture/", "Pages, pictures and files exactly as fetched. Private", "Capture"),
    ("extract/", "One record per route and page, every value with its quote", "Extract"),
    ("match/", "Groups of records that are one route, and your answers", "Match, you"),
    ("draft/", "One draft per route with your decisions", "Normalise, you"),
    ("audit/", "Values whose quote may not support them", "Review"),
    ("verify/", "The safety check of descents and pitch lengths", "Publish, you"),
    ("runs/", "One file for each run: when, by whom, with which settings", "every stage"),
    ("log.jsonl", "Every action on this place, with who did it", "the action layer"),
]
SHARED_DATA = [
    ("research/", "One folder for each place, laid out as above", "every stage"),
    ("record/", "The published routes, one file each", "you, at Publish"),
    ("uploads/", "Files you uploaded", "you"),
    ("_gold/", "Pages with known answers, for testing the agents", "you, the gold tools"),
    ("_evals/", "Every test report", "the tests"),
    ("_settings/", "Settings you changed, and which service answers", "you"),
    ("_sources/", "What was learned about each website", "Survey"),
    ("_vocabulary/", "Proposed climbing words and your answers", "agents, you"),
    ("_answersync/", "What the Mac and the online app last exchanged of the Agents screen's decisions", "code"),
    ("_proposals/", "Proposed changes to what a route can hold", "Claude, you"),
    ("_search/", "How many paid searches were made", "Capture, Survey"),
    ("_usage/", "Every agent call and its estimated cost", "the agent runner"),
    ("_trace/", "What each agent was sent and answered: the Debug panel", "the agent runner"),
    ("_chats/", "Chats with the supervisor", "you"),
    ("_jobs/", "Background work such as a running test", "the app"),
    ("_cache/", "Agent answers kept, so the same page is not paid for twice", "the agent runner"),
    ("_loops/", "Attempts at improving an agent's instructions", "the tuning tools"),
    ("_experiments/", "One-off comparisons", "the tuning tools"),
    ("_perf/", "Speed measurements of the screens", "the speed tests"),
]

ENDPOINTS = [
    ("GET /api/actions", "Lists every action, and whether you may call it"),
    ("POST /api/actions/{name}", "Runs one action. Nearly every click is this"),
    ("POST /api/upload", "Takes one picture or PDF, at most 30 MB"),
    ("GET /api/jobs/{jid}", "Online only: the answer of a long run, when it is ready"),
]
CLICK = [
    ("You press a button", "The screen sends one named action, such as match.confirm, with its values."),
    ("The app checks who you are", "Online from your Google sign-in. If you have set a passphrase, only a request that carries it counts as a person."),
    ("It checks the permission", "Each action is for a person, or for a person and agents. The values must have the right shape."),
    ("It does the work", "The stage's code reads and writes files. If it needs an agent, the gate is checked first."),
    ("It writes the log", "Who, what and when, also when the answer was no."),
]


@lru_cache(maxsize=1)
def version() -> str:
    """The commit this copy runs: written by the deploy, or asked of git."""
    f = ROOT / "VERSION"
    if f.exists():
        return f.read_text().strip()
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


TEST_STATES = [
    ("passed", "Its last final test met every mark, and nothing changed since."),
    ("test again", "Its model, instructions, marks or test pages changed after its last final test, so that test no longer counts."),
    ("not tested", "No final test has been run on the service in use now. A test on your subscription says nothing about AWS."),
    ("too few pages", "It met the marks that could be judged, but the test needs more pages, or pages from a second website."),
    ("missed a mark", "Its last final test found too many mistakes, or one that is never allowed."),
]


def test_state(gate_open: bool, reason: str | None, report: str | None) -> str:
    """Where an agent's test stands, in one of the words of TEST_STATES. Only the report's own list of unmet
    marks is read, never a page or an answer."""
    from research.core import store
    if gate_open:
        return "passed"
    if not report:
        return "not tested"
    if "status is" not in (reason or ""):
        return "test again"
    text = store.read_bytes(report).decode("utf-8", "replace")
    unmet = [x[2:] for x in text.partition("Not met:")[2].partition("\n## ")[0].splitlines() if x.startswith("- ")]
    pages_only = [x for x in unmet if "no source has" in x or "of the split" in x or "no kind is covered" in x]
    return "too few pages" if unmet and len(pages_only) == len(unmet) else "missed a mark"


def build() -> dict:
    from research import cloud, rulebook, training
    from research.core import actions, agents, models
    st = models.status()
    on_aws = st["backend"] == "bedrock"
    place = {a: SHARES.get(s["id"], s["id"]) for s in training.PIPELINE for a in s["agents"]}
    rows = [{"agent": a["agent"], "stage": place.get(a["agent"]), "does": training.DOES.get(a["agent"], ""),
             "model": st["bedrock"]["name"] if on_aws else str(a["model"] or "").capitalize(), "gate_open": a["gate_open"],
             "test": test_state(a["gate_open"], a["gate_reason"], a["report"]),
             "together": agents.load(a["agent"])["config"].get("reads_with") == "page", "searches": "WebSearch" in a["tools"]}
            for a in rulebook.agents_table()]
    order = [s["id"] for s in STAGES] + ["helpers"]
    rows.sort(key=lambda r: (order.index(r["stage"]) if r["stage"] in order else 99, not r["together"], r["agent"]))
    acts = [{"name": a["name"], "stage": a["stage"], "summary": a["summary"], "person_only": "agent" not in a["actors"]} for a in actions.list_actions()]
    pairs = lambda xs: [{"name": n, "does": d} for n, d in xs]                         # noqa: E731
    files = lambda xs: [{"name": n, "holds": h, "by": b} for n, h, b in xs]             # noqa: E731
    return {"here": "aws" if cloud.on() else "mac", "version": version(), "answers": {"label": st["label"], "backend": st["backend"]},
            "setups": setups(), "differences": [{"what": w, "mac": m, "aws": a} for w, m, a in DIFFERENCES],
            "stages": [{**s, "agents": [r["agent"] for r in rows if r["stage"] == s["id"]]} for s in STAGES],
            "reading": pairs(READING), "earning": pairs(EARNING), "agents": rows,
            "place_data": files(PLACE_DATA), "shared_data": files(SHARED_DATA),
            "endpoints": pairs(ENDPOINTS), "click": pairs(CLICK), "unchecked": list(UNCHECKED), "test_states": [{"name": n, "means": m} for n, m in TEST_STATES], "actions": acts}

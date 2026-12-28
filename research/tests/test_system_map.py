"""The System screen tells the truth: its written part (research/system_map.py) is compared with
the code and the infrastructure. A failure here means: something changed, so change the text."""
import json
import re
from pathlib import Path

from research import cloud, system_map as sm, training
from research.core import actions

ROOT = Path(__file__).resolve().parents[2]
STACK = (ROOT / "infra/stacks/research_stack.py").read_text()
SERVER = {p.name: p.read_text() for p in (ROOT / "infra/research-server").glob("*.sh")}
CODE = {p: p.read_text() for p in (ROOT / "research").rglob("*.py") if "tests" not in p.parts}

# what each AWS module the stack imports is called on the page
SERVICES = {"apigatewayv2": "API Gateway", "certificatemanager": "Certificate Manager", "cloudfront": "CloudFront", "cognito": "Cognito",
            "ec2": "EC2", "lambda": "Lambda", "s3": "S3", "ssm": "Parameter Store"}
PLUMBING = {"apigatewayv2_authorizers", "apigatewayv2_integrations", "cloudfront_origins", "iam", "s3_assets", "s3_deployment"}


def test_every_aws_service_is_drawn():
    used = set(re.findall(r"from aws_cdk import aws_(\w+)", STACK)) - PLUMBING
    assert used == set(SERVICES), "a service was added or removed: update system_map.setups() and SERVICES here"
    aws = json.dumps(next(s for s in sm.setups() if s["id"] == "aws"))
    assert not [n for n in [*SERVICES.values(), "Bedrock", "EBS"] if n not in aws]


def test_the_numbers_are_the_real_ones():
    n = sm.ONLINE
    assert f'InstanceType("{n["server"]}")' in STACK
    assert re.search(rf"BlockDeviceVolume\.ebs\(\s*{n['disk_gb']}, encrypted=True", STACK)
    assert f"noncurrent_version_expiration=cdk.Duration.days({n['versions_days']})" in STACK
    assert f"id_token_validity=cdk.Duration.hours({n['pass_h']})" in STACK
    assert f"refresh_token_validity=cdk.Duration.days({n['remembered_days']})" in STACK
    assert f'"$idle" -ge {n["idle_min"] * 60} ]' in SERVER["idle.sh"]
    assert f"timer backup {n['copy_min']}min" in SERVER["install.sh"]
    assert f"RESEARCH_BEDROCK_MONTHLY_USD={n['month_usd']} " in SERVER["prepare.sh"]
    assert "RESEARCH_MODEL_BACKENDS=bedrock\n" in SERVER["prepare.sh"]
    assert cloud.WAIT_S == n["wait_s"]
    host = re.search(r'^HOST = "(.+)"', STACK, re.M)[1]
    assert host in json.dumps(sm.setups())


def test_every_address_of_the_api_is_listed():
    from research.api import app
    real = {f"{m} {r.path}" for r in app.routes if r.path.startswith("/api") for m in r.methods - {"HEAD"}}
    assert real == {e[0] for e in sm.ENDPOINTS}


def test_every_data_folder_is_listed():
    used = {m for t in CODE.values() for m in re.findall(r"""["'](_[a-z][a-z-]+)/""", t)}
    assert not {f"{u}/" for u in used} - {x[0] for x in sm.SHARED_DATA}
    inside = {m for t in CODE.values() for m in re.findall(r"research_prefix\(\w+\)\}/([a-z_-]+)/", t)}
    assert not {f"{u}/" for u in inside} - {x[0] for x in sm.PLACE_DATA}


def test_the_stages_and_agents_are_the_apps_own():
    js = (ROOT / "research/web/js/steps.js").read_text()
    strip = re.findall(r"\{ id: '(\w+)', label: '(\w+)', screen: '(\w*)' \}", js)
    assert strip == [(s["id"], s["title"], s["screen"]) for s in sm.STAGES]
    d = sm.build()
    folders = {p.parent.name for p in (ROOT / "research/agents").glob("*/agent.json")}
    assert {a["agent"] for a in d["agents"]} == folders
    shown = {a for s in d["stages"] for a in s["agents"]}
    assert folders - shown == set(next(s for s in training.PIPELINE if s["id"] == "helpers")["agents"])
    assert all(a["does"] for a in d["agents"])
    checked = " ".join(re.findall(r"gate\.check(?:_all)?\((.+?), ungated", " ".join(CODE.values())))
    assert all(a in folders and f'"{a}"' not in checked for a in sm.UNCHECKED)
    saved = {w for s in sm.STAGES for w in s["writes"].split(", ")}
    assert saved <= {x[0] for x in sm.PLACE_DATA + sm.SHARED_DATA}


def test_it_says_which_copy_and_service_and_holds_nothing_private(monkeypatch):
    d = actions.dispatch("web.system", {"kind": "human", "name": "t"})
    assert d["here"] == "mac" and len(d["actions"]) == len(actions.list_actions())
    person_only = {a["name"] for a in d["actions"] if a["person_only"]}
    assert {"match.confirm", "publish.route", "review.decide"} <= person_only and "leads.list" not in person_only
    monkeypatch.setenv("RESEARCH_AUTH", "cognito")
    monkeypatch.setenv("RESEARCH_MODEL_BACKENDS", "bedrock")
    online = sm.build()
    assert online["here"] == "aws" and online["answers"]["backend"] == "bedrock"
    assert len({a["model"] for a in online["agents"]}) == 1
    text = json.dumps(online)
    assert not re.search(r"\b\d{12}\b|arn:aws|eu-west-2_|\bi-0[0-9a-f]{8}|@[a-z]+\.com", text)


def test_a_closed_gate_says_why(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    from research.core import store
    say = sm.test_state
    assert say(True, "passed", "x") == "passed" and say(False, "no test-split eval report", None) == "not tested"
    assert say(False, "latest test-split eval is for model a, agent now uses b", "x") == "test again"
    pages = "Not met:\n\n- found: no source has 15 items reporting it\n- x.org is 95% of the split and 1 source\n\n## Overall\n"
    store.write_bytes("_evals/a/r.md", pages.encode())
    store.write_bytes("_evals/a/s.md", pages.replace("## Overall", "- 1 hard fail(s)\n\n## Overall").encode())
    fail = "latest test-split eval status is fail"
    assert say(False, fail, "_evals/a/r.md") == "too few pages" and say(False, fail, "_evals/a/s.md") == "missed a mark"
    words = {n for n, _ in sm.TEST_STATES}
    assert {a["test"] for a in sm.build()["agents"]} <= words

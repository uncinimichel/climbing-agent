"""The app on the server: nobody gets in without a login the pool signed, a long run is
answered with a job, and idle time counts only when nothing runs."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from research import api, cloud
from research.core import actions

KEY, OTHER = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
POOL = "eu-west-2_test"
ISS = f"https://cognito-idp.eu-west-2.amazonaws.com/{POOL}"


def token(key=KEY, alg="RS256", **over):
    c = {"sub": "s1", "aud": "client", "iss": ISS, "token_use": "id", "email": "ann@example.org", "exp": time.time() + 600, **over}
    return jwt.encode({k: v for k, v in c.items() if v is not None}, key, algorithm=alg)


@pytest.fixture
def server(monkeypatch, tmp_path):
    for k, v in {"RESEARCH_AUTH": "cognito", "RESEARCH_PUBLIC_HOST": "desk.example", "RESEARCH_USER_POOL": POOL,
                 "RESEARCH_USER_CLIENT": "client", "RESEARCH_DATA_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(cloud, "_signing_key", lambda t: KEY.public_key())
    return TestClient(api.app, base_url="https://desk.example")


def auth(t):
    return {"authorization": f"Bearer {t}"}


def test_no_login_no_answer(server):
    for r in (server.get("/api/actions"), server.post("/api/actions/research.list", json={}), server.get("/api/jobs/x"),
              server.post("/api/upload", data={"research_id": "x", "title": "t", "rights": "own"}, files={"file": b"x"})):
        assert r.status_code == 401


@pytest.mark.parametrize("bad", [dict(key=OTHER), dict(aud="another-app"), dict(iss="https://evil.example"), dict(exp=1.0),
                                 dict(token_use="access"), dict(exp=None), dict(key="x" * 32, alg="HS256")])
def test_a_login_from_elsewhere_is_refused(server, bad):
    assert server.get("/api/actions", headers=auth(token(**bad))).status_code == 401


def test_the_login_gives_the_name_not_the_browser(server):
    r = server.get("/api/actions", headers={**auth(token()), "x-research-user": "Somebody Else"})
    assert r.status_code == 200 and r.json()["actor"] == {"kind": "human", "name": "ann"}


def test_only_the_public_address_is_answered(server):
    assert server.get("/api/actions", headers={**auth(token()), "host": "localhost"}).status_code == 403
    assert server.get("/api/actions", headers={**auth(token()), "origin": "https://evil.example"}).status_code == 403


def test_a_long_run_is_answered_with_a_job_only_its_owner_can_read(server, monkeypatch):
    monkeypatch.setattr(cloud, "WAIT_S", 0.05)

    def slow(name, actor, params):
        time.sleep(0.4)
        return {"done": name}
    monkeypatch.setattr(api, "_dispatch", slow)
    r = server.post("/api/actions/extract.run", json={}, headers=auth(token()))
    assert r.status_code == 202
    at = f"/api/jobs/{r.json()['job']}"
    assert server.get(at, headers=auth(token(email="bob@example.org"))).status_code == 404
    assert cloud.idle_s() == 0.0
    for _ in range(40):
        r = server.get(at, headers=auth(token()))
        if r.status_code != 202:
            break
    assert r.json() == {"done": "extract.run"}


def test_errors_keep_their_status_through_a_job(server):
    r = server.post("/api/actions/no.such", json={}, headers=auth(token()))
    assert r.status_code == 404 and "unknown action" in r.json()["detail"]


def test_idle_counts_only_when_nothing_runs(server, monkeypatch):
    monkeypatch.setattr(cloud, "_last_use", time.monotonic() - 500)
    monkeypatch.setattr(cloud, "_jobs", {})
    assert cloud.idle_s() >= 500
    monkeypatch.setitem(actions.RUNNING, -5, ("extract.run", 0.0))
    assert cloud.idle_s() == 0.0


def test_at_home_nothing_changes(monkeypatch, tmp_path):
    monkeypatch.delenv("RESEARCH_AUTH", raising=False)
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(tmp_path))
    c = TestClient(api.app, base_url="http://localhost")
    assert c.get("/api/actions").json()["actor"]["kind"] == "human" and c.get("/api/jobs/x").status_code == 404


def test_only_listed_google_addresses_get_a_login(monkeypatch):
    """The pool's own check (infra/stacks/studio_stack.py), read from the file: CDK is not installed here."""
    import re
    import sys
    import types
    from pathlib import Path
    src = (Path(__file__).parents[2] / "infra/stacks/studio_stack.py").read_text()
    scope = {}
    ssm = types.SimpleNamespace(get_parameter=lambda Name: {"Parameter": {"Value": "ann@example.org,nobody"}})
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda n: ssm))
    monkeypatch.setenv("LIST", "/x")
    exec(re.search(r'ONLY_LISTED = """(.*?)"""', src, re.S)[1], scope)
    ask = lambda source, **a: scope["handler"]({"triggerSource": source, "request": {"userAttributes": a}}, None)
    assert ask("PreSignUp_ExternalProvider", email="Ann@Example.org")
    for a in ({"email": "eve@example.org"}, {"email": "nobody"}, {"email": ""}, {}):
        with pytest.raises(Exception, match="not on the list"):
            ask("PreSignUp_ExternalProvider", **a)
    assert ask("PreSignUp_AdminCreateUser", email="eve@example.org")       # made by Michel, by hand

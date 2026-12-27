"""What changes when the app runs on the server instead of on Michel's computer.

Off by default. RESEARCH_AUTH=cognito turns it on, with:

    RESEARCH_PUBLIC_HOST   the address people open (host only); any other Host is refused
    RESEARCH_USER_POOL     the Cognito user pool (the Curation Studio's: Michel and Dan)
    RESEARCH_USER_CLIENT   this app's client id in that pool

Who is calling: every /api request must carry a login token signed by the pool. The token,
never the browser's word, gives the name. There is no other way in, so a caller is a person
who signed in; the MCP door and the command line are not reachable from outside.

Long runs: the network in front closes a request after a minute, and a stage takes many. A
call that is not finished in WAIT_S is answered with a job id, and the browser asks for it.

Sleeping: idle_s() says how long nobody used the app and nothing ran; the server stops itself
on it (infra/research-server), so it costs nothing while asleep.
"""
from __future__ import annotations

import os
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor

WAIT_S = 20.0
KEEP_S = 6 * 3600        # how long a finished job's answer waits for its browser
_jobs: dict[str, dict] = {}
_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=32, thread_name_prefix="action")
_last_use = time.monotonic()
_keys = None


class NotSignedIn(Exception):
    pass


def on() -> bool:
    return os.environ.get("RESEARCH_AUTH") == "cognito"


def public_host() -> str:
    return (os.environ.get("RESEARCH_PUBLIC_HOST") or "").lower()


def _signing_key(token: str):
    global _keys
    import jwt
    if _keys is None:
        _keys = jwt.PyJWKClient(_issuer() + "/.well-known/jwks.json", cache_keys=True, timeout=10)
    return _keys.get_signing_key_from_jwt(token).key


def _issuer() -> str:
    pool = os.environ["RESEARCH_USER_POOL"]
    return f"https://cognito-idp.{pool.split('_', 1)[0]}.amazonaws.com/{pool}"


def person(authorization: str | None) -> dict:
    """The signed-in person of an "Authorization: Bearer <id token>" header."""
    import jwt
    kind, _, token = (authorization or "").partition(" ")
    if kind.lower() != "bearer" or not token:
        raise NotSignedIn("sign in first")
    try:
        c = jwt.decode(token, _signing_key(token), algorithms=["RS256"], audience=os.environ["RESEARCH_USER_CLIENT"],
                       issuer=_issuer(), options={"require": ["exp", "iss", "aud", "sub"]})
    except jwt.PyJWTError as e:
        raise NotSignedIn(f"sign in again ({type(e).__name__})") from None
    if c.get("token_use") != "id":
        raise NotSignedIn("sign in again (wrong kind of token)")
    name = re.sub(r"[^A-Za-z0-9 ._'-]+", " ", str(c.get("name") or str(c.get("email") or "").split("@")[0])).strip()[:40]
    global _last_use
    _last_use = time.monotonic()
    return {"kind": "human", "name": name or c["sub"][:40]}


# ---------------------------------------------------------------- long runs --

def start(who: str, fn, *args) -> str:
    jid = secrets.token_urlsafe(16)
    with _lock:
        for k in [k for k, j in _jobs.items() if j["ended"] and time.monotonic() - j["ended"] > KEEP_S]:
            del _jobs[k]
        job = _jobs[jid] = {"who": who, "ended": None}

    def run():
        try:
            return fn(*args)
        finally:
            job["ended"] = time.monotonic()
    job["future"] = _pool.submit(run)
    return jid


def job(jid: str, who: str):
    """The job's future, only for the person who started it."""
    j = _jobs.get(jid)
    return j["future"] if j and j["who"] == who else None


# ---------------------------------------------------------------- sleeping --

def idle_s() -> float:
    from research import testruns
    from research.core import actions
    if actions.RUNNING or any(not j["ended"] for j in list(_jobs.values())) or testruns.running():
        return 0.0
    return time.monotonic() - _last_use

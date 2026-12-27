"""Web door: FastAPI over the action registry (spec "Three doors, one core").

    GET  /api/actions          every action with its params and allowed actors
    POST /api/actions/{name}   run it; the JSON body is the params
    POST /api/upload           one file from the browser (multipart: file, research_id, title,
                               rights; optional input_type, language, notes), then input.add

    agent/.venv/bin/python -m research.api      # http://127.0.0.1:8895

The actor never comes from the request body. Locally the app is single-user: the
actor is the human named by env RESEARCH_USER (default "local"); the browser may send the
reviewer's name in the X-Research-User header, which sets ONLY the name (a short plain
string), never the kind: this door is always a human. current_actor() is
the one place a verified login identity replaces that later. Agents use the MCP
door (research.mcp_server), which is always an agent.

Localhost only: binds 127.0.0.1 and refuses a Host that is not localhost (DNS
rebinding) and a cross-site Origin on writes, as the Curation Studio does.
Static files are served from research/web/ when that folder exists.

On the server (RESEARCH_AUTH=cognito, research/cloud.py) every request needs a login, only
the public address is answered, and a long action is answered with a job to ask for.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles

from research import cloud
from research.core import actions, store
from research.core.schemas import SchemaError

WEB_DIR = Path(__file__).resolve().parent / "web"
PORT = 8895
OK_HOSTS = {"localhost", "127.0.0.1"}
RESERVED = {"actor", "actor_kind", "actor_name", "kind_of_actor"}

app = FastAPI(title="Research app")


USER_HEADER = "x-research-user"
KEY_HEADER = "x-research-key"   # the human key (research/humankey.py), when one is set
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._'-]{0,39}$")


def current_actor(request: Request) -> dict:
    """Who is calling. Single-user local mode: always a human. The X-Research-User header
    (the name typed into the browser) may set the NAME only; the kind is never taken from
    the client. Replace this one function with a verified login identity."""
    if cloud.on():
        try:
            me = cloud.person(request.headers.get("authorization"))
        except cloud.NotSignedIn as e:
            raise HTTPException(401, str(e))
        from research import humankey
        if humankey.is_set() and not humankey.check(request.headers.get(KEY_HEADER)):
            return {"kind": "agent", "name": f"no-key:{me['name']}"}
        return me
    name = os.environ.get("RESEARCH_USER") or "local"
    sent = (request.headers.get(USER_HEADER) or "").strip()
    if sent:
        if not NAME_RE.match(sent):
            raise HTTPException(400, "X-Research-User must be a plain name: letters, digits, space . _ ' -, at most 40 characters")
        name = sent
    from research import humankey
    if humankey.is_set() and not humankey.check(request.headers.get(KEY_HEADER)):
        # a human key is set and this request does not carry it: not a person
        return {"kind": "agent", "name": f"no-key:{name}"}
    return {"kind": "human", "name": name}


@app.middleware("http")
async def localhost_only(request: Request, call_next):
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
    ok = {cloud.public_host()} - {""} if cloud.on() else OK_HOSTS
    if cloud.on() and request.url.path == "/healthz":      # asked on the server itself; the network in front passes only /api
        return JSONResponse({"idle_s": round(cloud.idle_s())})
    if host not in ok:
        return JSONResponse({"detail": "this app answers localhost only"}, status_code=403)
    origin = request.headers.get("origin")
    if origin and (urlparse(origin).hostname or "").lower() not in ok:
        return JSONResponse({"detail": "cross-origin requests are not allowed"}, status_code=403)
    return await call_next(request)


@app.get("/api/actions")
def list_actions(request: Request):
    actor = current_actor(request)
    from research import humankey
    return {"actor": actor, "human_key": humankey.is_set(),
            "actions": [{**a, "allowed": actor["kind"] in a["actors"]} for a in actions.list_actions()]}


@app.post("/api/actions/{name}")
async def run_action(name: str, request: Request):
    raw = await request.body()
    try:
        params = (await request.json()) if raw.strip() else {}
    except ValueError:
        raise HTTPException(400, "body must be JSON")
    if not isinstance(params, dict):
        raise HTTPException(400, "body must be a JSON object of params")
    if RESERVED & set(params):
        raise HTTPException(400, f"the actor is not a param: remove {sorted(RESERVED & set(params))}")
    # stages run for minutes: off the event loop, so status polls and other screens keep answering
    if cloud.on():
        actor = await run_in_threadpool(current_actor, request)
        return await _job_answer(cloud.start(actor["name"], _dispatch, name, actor, params), actor["name"])
    out = await run_in_threadpool(_dispatch, name, current_actor(request), params)
    # sent as is: dispatch has checked the result is plain JSON, and FastAPI's own encoder
    # took 30 ms over a large result for the same bytes (2026-12-11)
    return JSONResponse(out)


async def _job_answer(jid: str, who: str):
    """The action's answer (or its error) when it is ready in time, else its job id."""
    fut = cloud.job(jid, who)
    if fut is None:
        raise HTTPException(404, "this run is not known any more: the server was restarted, or its answer is too old. The research shows what it saved.")
    done, _ = await asyncio.wait({asyncio.wrap_future(fut)}, timeout=cloud.WAIT_S)
    if not done:
        return JSONResponse({"job": jid}, status_code=202)
    return JSONResponse(fut.result())


@app.get("/api/jobs/{jid}")
async def job(jid: str, request: Request):
    if not cloud.on():
        raise HTTPException(404, "jobs are used on the server only")
    actor = await run_in_threadpool(current_actor, request)
    return await _job_answer(jid, actor["name"])


def _dispatch(name: str, actor: dict, params: dict):
    try:
        return actions.dispatch(name, actor, **params)
    except actions.PermissionDenied as e:
        raise HTTPException(403, str(e))
    except actions.ActionError as e:
        raise HTTPException(404 if str(e).startswith("unknown action") else 400, str(e))
    except (LookupError, FileNotFoundError) as e:
        raise HTTPException(404, str(e).strip("'\""))
    except (SchemaError, ValueError, TypeError, FileExistsError) as e:
        raise HTTPException(400, f"{type(e).__name__}: {e}")


# -- upload from the browser -----------------------------------------------------------

UPLOAD_CAP = 30 * 1024 * 1024
# checked against the file's first bytes, never only its name or the browser's claim
UPLOAD_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "application/pdf": ".pdf"}


def sniff(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def _safe_name(name: str, ext: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(name or "upload").stem).strip(".-")[:80] or "upload"
    return stem + ext


@app.post("/api/upload")
async def upload(request: Request, file: UploadFile = File(...), research_id: str = Form(...),
                 title: str = Form(...), rights: str = Form(...), input_type: str | None = Form(None),
                 language: str | None = Form(None), notes: str | None = Form(None)):
    """One file per request. Saved under <data root>/uploads/<sha256[:16]>/<name>, then
    input.add stores it as a capture with its rights label (required, no default)."""
    actor = current_actor(request)
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > UPLOAD_CAP + 64 * 1024:
        raise HTTPException(413, "file too large: at most 30 MB")
    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data += chunk
        if len(data) > UPLOAD_CAP:
            raise HTTPException(413, "file too large: at most 30 MB")
    if not data:
        raise HTTPException(400, "the file is empty")
    ctype = sniff(bytes(data[:16]))
    if ctype is None:
        raise HTTPException(415, "only JPEG, PNG, WebP pictures and PDF files can be uploaded (checked by content)")
    sha = hashlib.sha256(data).hexdigest()[:16]
    rel = f"uploads/{sha}/{_safe_name(file.filename or '', UPLOAD_TYPES[ctype])}"
    store._check(rel)
    path = (store.root() / rel)
    if not path.resolve().is_relative_to(store.root().resolve()):
        raise HTTPException(400, "bad upload path")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(data))
    params = {"research_id": research_id, "path": str(path), "title": title, "rights": rights}
    for k, v in (("input_type", input_type), ("language", language), ("notes", notes)):
        if v:
            params[k] = v
    out = await run_in_threadpool(_dispatch, "input.add", actor, params)
    return {**out, "stored": rel, "content_type": ctype, "bytes": len(data)}


class _FreshFiles(StaticFiles):
    """The screens' own files, always checked against the disk: without this the browser
    keeps an old script for hours and shows an old screen after an update (seen 2026-12-10)."""

    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        r.headers["Cache-Control"] = "no-cache"
        return r


if WEB_DIR.is_dir():
    app.mount("/", _FreshFiles(directory=WEB_DIR, html=True), name="web")


def main() -> None:
    import uvicorn
    host = os.environ.get("RESEARCH_BIND") or "127.0.0.1" if cloud.on() else "127.0.0.1"   # open only with logins on
    uvicorn.run(app, host=host, port=int(os.environ.get("RESEARCH_PORT") or PORT))


if __name__ == "__main__":
    main()

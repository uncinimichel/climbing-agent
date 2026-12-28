"""Agent door: an MCP server over stdio, standard library only (no `mcp` package).

JSON-RPC 2.0, one message per line. Methods: initialize, notifications/initialized,
tools/list, tools/call, ping. Tools are generated from the action registry, ONLY for
actions permissions.json allows agents: human-only actions (review.decide,
publish.route, match.confirm, ...) are never listed and calling one is an error.
Tool names replace "." with "_" (leads.approve -> leads_approve); input schemas are
the action params. The actor is always {"kind": "agent", "name": $RESEARCH_AGENT_NAME
or "mcp"}; nothing in a call can change it. Results come back as JSON text content.

Ready-to-paste .mcp.json snippet (run from the repo root):

    {
      "mcpServers": {
        "research": {
          "command": "agent/.venv/bin/python",
          "args": ["-m", "research.mcp_server"]
        }
      }
    }
"""
from __future__ import annotations

import json
import os
import sys

from research import supervisor
from research.core import actions

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "research", "version": "0.1"}


def actor() -> dict:
    return {"kind": "agent", "name": os.environ.get("RESEARCH_AGENT_NAME") or "mcp"}


def _read_only() -> bool:
    return os.environ.get(supervisor.ENV_ONLY) == "1"


def tool_name(action_name: str) -> str:
    return action_name.replace(".", "_")


def agent_tools() -> dict[str, dict]:
    """tool name -> action entry, agent-allowed actions only. The supervisor's own server
    (research/supervisor.py) offers its reading tools and no other."""
    if _read_only():
        return supervisor.tools()
    return {tool_name(a["name"]): a for a in actions.list_actions("agent")}


def tools_list() -> list[dict]:
    return [{"name": n, "description": a["summary"], "inputSchema": a["params"]}
            for n, a in agent_tools().items()]


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def call_tool(name: str, arguments: dict) -> dict:
    tools = agent_tools()
    if name not in tools:
        raise RpcError(-32602, f"unknown tool {name!r} (human-only actions are not available to agents)")
    if not isinstance(arguments, dict):
        raise RpcError(-32602, "arguments must be an object")
    try:
        if _read_only():
            return {"content": [{"type": "text", "text": supervisor.run_tool(name, arguments)}], "isError": False}
        result = actions.dispatch(tools[name]["name"], actor(), **arguments)
        return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}], "isError": False}
    except Exception as e:  # tool errors are results the model can read, not protocol errors
        return {"content": [{"type": "text", "text": json.dumps({"error": type(e).__name__, "message": str(e)})}],
                "isError": True}


def handle(msg: dict) -> dict | None:
    """One JSON-RPC message -> response (None for notifications)."""
    mid = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}
    if mid is None:  # notification (notifications/initialized, cancelled, ...)
        return None
    try:
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                      "capabilities": {"tools": {"listChanged": False}}, "serverInfo": SERVER_INFO}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": tools_list()}
        elif method == "tools/call":
            result = call_tool(params.get("name"), params.get("arguments") or {})
        else:
            raise RpcError(-32601, f"method not found: {method}")
    except RpcError as e:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": e.code, "message": str(e)}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    actions.load_stages()
    for line in stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            if not isinstance(msg, dict):
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
            else:
                resp = handle(msg)
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()


if __name__ == "__main__":
    serve()

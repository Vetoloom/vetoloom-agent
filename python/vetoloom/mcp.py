"""VetoLoom MCP server with one tool, issue_refund. No dependencies.

    uvx vetoloom                  (or: vetoloom-mcp, python -m vetoloom.mcp)
    env: VETOLOOM_AGENT_KEY, optional VETOLOOM_URL

Claude Desktop / any MCP client:
    {"mcpServers": {"vetoloom": {"command": "python", "args": ["-m", "vetoloom.mcp"],
                                 "env": {"VETOLOOM_AGENT_KEY": "..."}}}}
"""
from __future__ import annotations

import json
import sys

from . import TOOL_DESCRIPTION, TOOL_NAME, TOOL_PARAMETERS, VetoLoom, VetoLoomError, __version__
from .integrations import call_tool


def _reply(out, message_id, result=None, error=None):
    message = {"jsonrpc": "2.0", "id": message_id}
    if error is not None:
        message["error"] = error
    else:
        message["result"] = result
    out.write(json.dumps(message) + "\n")
    out.flush()


def serve(stdin=None, stdout=None, vl=None):
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    client = vl
    for line in stdin:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        method, message_id = message.get("method"), message.get("id")
        if message_id is None:
            continue  # notifications need no answer
        if method == "initialize":
            version = (message.get("params") or {}).get("protocolVersion", "2025-06-18")
            _reply(stdout, message_id, {"protocolVersion": version, "capabilities": {"tools": {}},
                                        "serverInfo": {"name": "vetoloom", "version": __version__}})
        elif method == "tools/list":
            _reply(stdout, message_id, {"tools": [{"name": TOOL_NAME, "description": TOOL_DESCRIPTION,
                                                   "inputSchema": TOOL_PARAMETERS}]})
        elif method == "tools/call":
            params = message.get("params") or {}
            if params.get("name") != TOOL_NAME:
                _reply(stdout, message_id, error={"code": -32602, "message": "Unknown tool"})
                continue
            try:
                client = client or VetoLoom()
                result = call_tool(client, params.get("arguments") or {})
            except VetoLoomError as error:
                result = {"status": "not_done", "reason": str(error),
                          "what_to_do": "No refund was made. Tell the customer a person will look at it."}
            failed = result.get("status") not in ("completed", "waiting_for_approval", "in_progress",
                                                  "resolved_with_store_credit")
            _reply(stdout, message_id, {"content": [{"type": "text", "text": json.dumps(result, indent=2)}],
                                        "isError": failed})
        elif method == "ping":
            _reply(stdout, message_id, {})
        else:
            _reply(stdout, message_id, error={"code": -32601, "message": "Method not found"})


def main():
    """Console entry point: `vetoloom` / `vetoloom-mcp`."""
    serve()


if __name__ == "__main__":
    main()

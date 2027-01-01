# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""MCP server for Claude Code: the running controller's part design.

Claude Code starts it (the repo's .mcp.json, or `claude mcp add lyemna
-- python3 <this file>`) and talks MCP to it over stdin / stdout; it
passes each tool call to the controller's Claude Code link
(design_link.py) over the private local socket. Plain Python, no
package to install: the MCP framing here is the little JSON-RPC that
tools need (initialize, tools/list, tools/call, ping).

The tools only reach the part's node graph and pictures of it, as the
Nodes view does: never the machine.
"""

import json
import os
import socket
import sys
import tempfile
from pathlib import Path

SERVER_NAME = "lyemna-controller"
SERVER_VERSION = "0.48.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
TIMEOUT_S = 60.0
MAX_REPLY_BYTES = 32 * 1024 * 1024

NOT_RUNNING = ("The Lyemna controller isn't running on this computer, or its CAD Kernel plugin (0.48.0 or "
               "later) isn't enabled. Start the controller (python3 main.py) and try again.")

TOOLS = [
    {"name": "get_design_guide",
     "description": "How the controller's parametric part graph works and every node type with its pins, "
                    "values and ranges. Read it before writing a graph.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "get_part_graph",
     "description": "The part open in the controller's Design section: its node graph (nodes, links), "
                    "whether it can be changed with nodes, its features and the last 3D build's outcome.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "set_part_graph",
     "description": "Replace the part's node graph. It is checked as if built by hand (every required "
                    "input wired, compiles to 3D features); a refusal says why. Applied at once as one "
                    "Undo step on the controller; the 3D build follows.",
     "inputSchema": {"type": "object", "properties": {
         "graph": {"type": "object", "description": "{\"nodes\": [...], \"links\": [...]}, as get_part_graph "
                                                    "returns it."}},
         "required": ["graph"]}},
    {"name": "screenshot",
     "description": "A picture of the controller's Design 3D view (view=3d) or of the Nodes view (view=nodes).",
     "inputSchema": {"type": "object", "properties": {"view": {"type": "string", "enum": ["3d", "nodes"]}}}},
    {"name": "undo", "description": "Undo the Design page's last edit.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "redo", "description": "Redo the edit Undo took back.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def link_name():
    """The same place design_link.server_name() listens on."""
    if sys.platform == "win32":
        return rf"\\.\pipe\lyemna-design-{os.environ.get('USERNAME', 'user')}"
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and Path(runtime).is_dir():
        return str(Path(runtime) / "lyemna-design.sock")
    return str(Path(tempfile.gettempdir()) / f"lyemna-design-{os.getuid()}.sock")


def ask_controller(request, name=None):
    """One request to the controller's link; its reply (a dict).
    RuntimeError when the controller can't be reached."""
    name = name or link_name()
    line = json.dumps(request).encode("utf-8") + b"\n"
    try:
        if sys.platform == "win32":
            with open(name, "r+b", buffering=0) as pipe:
                pipe.write(line)
                data = b""
                while not data.endswith(b"\n") and len(data) <= MAX_REPLY_BYTES:
                    chunk = pipe.read(65536)
                    if not chunk:
                        break
                    data += chunk
        else:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(TIMEOUT_S)
                sock.connect(name)
                sock.sendall(line)
                data = b""
                while not data.endswith(b"\n") and len(data) <= MAX_REPLY_BYTES:
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    data += chunk
    except (FileNotFoundError, ConnectionRefusedError):
        raise RuntimeError(NOT_RUNNING) from None
    except OSError as exc:
        raise RuntimeError(f"No answer from the controller: {exc}") from None
    try:
        reply = json.loads(data)
    except ValueError:
        raise RuntimeError("The controller's answer couldn't be read.") from None
    if not isinstance(reply, dict):
        raise RuntimeError("The controller's answer couldn't be read.")
    return reply


def _text(text, error=False):
    return {"content": [{"type": "text", "text": text}], "isError": error}


def call_tool(name, args, ask=ask_controller):
    """An MCP tools/call result for tool `name`."""
    if not isinstance(args, dict):
        args = {}
    ops = {"get_design_guide": {"op": "catalog"}, "get_part_graph": {"op": "get_graph"},
           "set_part_graph": {"op": "set_graph", "graph": args.get("graph")},
           "screenshot": {"op": "screenshot", "view": args.get("view", "3d")},
           "undo": {"op": "undo"}, "redo": {"op": "redo"}}
    if name not in ops:
        return _text(f"No tool {name!r}.", True)
    try:
        reply = ask(ops[name])
    except RuntimeError as exc:
        return _text(str(exc), True)
    if not reply.get("ok"):
        return _text(str(reply.get("error", "The controller refused it.")), True)
    if name == "get_design_guide":
        return _text(str(reply.get("guide", "")))
    if name == "screenshot":
        return {"content": [{"type": "image", "data": reply.get("png_base64", ""), "mimeType": "image/png"}],
                "isError": False}
    reply.pop("ok", None)
    return _text(json.dumps(reply, indent=1))


def handle(message, ask=ask_controller):
    """One JSON-RPC message → its response, or None for a notification."""
    if not isinstance(message, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    method, msg_id = message.get("method"), message.get("id")
    if msg_id is None:
        return None                                 # notifications/initialized and the like
    params = message.get("params") if isinstance(message.get("params"), dict) else {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                  "instructions": "Design parts on the Lyemna CNC controller: read get_design_guide, then "
                                  "get_part_graph, then set_part_graph; check the result with screenshot."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        result = call_tool(params.get("name"), params.get("arguments"), ask)
    else:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"No method {method}"}}
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            response = handle(message)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()

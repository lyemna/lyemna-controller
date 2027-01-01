# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Claude tab through Claude Code (no Qt): the operator's own Claude
Code, logged in with their own Claude plan, does the work; no API key.

For the operator's own use on their own computer: Claude Code runs as
`claude -p` (headless), one run per message, the conversation carried on
with --resume. It gets only the design tools (mcp_server.py, through the
plugin's Claude Code link): no files, no shell (--tools "", the lyemna
tools alone allowed, every other tool refused without asking). It runs
in an empty folder of the plugin's data, so no project's CLAUDE.md or
settings come in. Claude sets the graph itself through the link (one
Undo step each); this module only reports what happened.

Not for customers' machines as a product feature: a product may not run
on its users' Claude subscriptions (docs/dev/cad-kernel-plugin.md).
"""

import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .assistant import AssistantError, clean_request

HERE = Path(__file__).resolve().parent
MCP_SERVER = HERE / "mcp_server.py"
RUN_DIR = "claude-code"         # in the plugin's data folder: empty, the runs' working folder
TIMEOUT_S = 600.0               # a whole answer (several tool calls)
MAX_LINE_BYTES = 8 * 1024 * 1024
TOOLS = ("get_design_guide", "get_part_graph", "set_part_graph", "screenshot", "undo", "redo")
ALLOWED = ",".join(f"mcp__lyemna__{t}" for t in TOOLS)
SYSTEM = ("You are the Claude tab of the Lyemna CNC controller's Design section: the operator chats with you on "
          "the controller's screen to design a part. Build or change the part with the lyemna tools (read "
          "get_design_guide once, then get_part_graph, then set_part_graph; a screenshot of the 3D view to check "
          "it when useful). Units are millimetres. Answer in one to three short sentences, in the operator's "
          "language: say what you made or changed. You have no other tools: no files, no shell, no machine.")
_STEPS = {"get_design_guide": "Reading the node types…", "get_part_graph": "Reading the part…",
          "set_part_graph": "Setting the graph…", "screenshot": "Looking at the 3D view…",
          "undo": "Undo…", "redo": "Redo…"}


def find_cli():
    """The `claude` program: LYEMNA_CLAUDE, then the PATH, the native
    installer's place, then the copy inside the VS Code extension (the
    newest); None without one."""
    env = os.environ.get("LYEMNA_CLAUDE")
    if env:
        return env if Path(env).is_file() else None
    name = "claude.exe" if sys.platform == "win32" else "claude"
    found = shutil.which(name)
    if found:
        return found
    home = Path.home()
    for path in (home / ".local" / "bin" / name, home / ".claude" / "local" / name):
        if path.is_file():
            return str(path)
    copies = sorted(glob.glob(str(home / ".vscode*" / "extensions" / "anthropic.claude-code-*" / "resources"
                                  / "native-binary" / name)), key=_version_key)
    return copies[-1] if copies else None


def _version_key(path):
    tail = Path(path).parts[-4].rsplit("-", 2)[0].split("claude-code-")[-1]
    try:
        return tuple(int(n) for n in tail.split("."))
    except ValueError:
        return (0,)


def command(cli, session_id=None):
    """The `claude -p` command line (the message goes on stdin)."""
    mcp = {"mcpServers": {"lyemna": {"command": sys.executable, "args": [str(MCP_SERVER)]}}}
    cmd = [cli, "-p", "--output-format", "stream-json", "--verbose",
           "--tools", "", "--mcp-config", json.dumps(mcp), "--strict-mcp-config",
           "--allowedTools", ALLOWED, "--permission-mode", "dontAsk",
           "--disable-slash-commands", "--setting-sources", "user",
           "--append-system-prompt", SYSTEM]
    if session_id:
        cmd += ["--resume", session_id]
    return cmd


class CodeChat:
    """The conversation through Claude Code: one `claude -p` run per
    message, the next resuming the last one's session."""

    def __init__(self, cli, data_folder, run=None):
        self.cli = cli
        self.folder = Path(data_folder) / RUN_DIR
        self.session_id = None
        self._run = run or self._popen

    def clear(self):
        self.session_id = None

    def ask(self, text, progress=None):
        """Claude's words for `text`; `progress(text)` hears each step
        (a tool used, a graph refused, a part updated). AssistantError
        when the run failed (the conversation then stays where it was)."""
        text = clean_request(text)
        progress = progress or (lambda _t: None)
        self.folder.mkdir(parents=True, exist_ok=True)
        result, session, names = None, None, {}
        for event in self._run(command(self.cli, self.session_id), text, self.folder):
            kind = event.get("type")
            session = event.get("session_id") or session
            if kind == "assistant":
                for block in (event.get("message") or {}).get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        tool = str(block.get("name", "")).rsplit("__", 1)[-1]
                        names[block.get("id")] = tool
                        progress(_STEPS.get(tool, f"{tool}…"))
            elif kind == "user":
                for block in (event.get("message") or {}).get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_result" \
                            and names.get(block.get("tool_use_id")) == "set_part_graph":
                        progress(_graph_result(block))
            elif kind == "result":
                result = event
        if result is None:
            raise AssistantError("Claude Code stopped without an answer: try again.", "api")
        said = str(result.get("result") or "").strip()
        if result.get("is_error") or result.get("subtype") != "success":
            low = said.lower()
            if "login" in low or "log in" in low or "api key" in low or "auth" in low:
                raise AssistantError("Claude Code isn't logged in: run `claude` once in a terminal and log "
                                     "in with your Claude account.", "auth")
            if "limit" in low:
                raise AssistantError(f"Your Claude plan's limit is reached: {said[:200]}", "rate")
            raise AssistantError(f"Claude Code: {said[:300] or 'the run failed.'}", "api")
        if session:
            self.session_id = session
        return said

    def _popen(self, cmd, text, folder):
        """Run Claude Code, yield its stream-json events."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        # Your plan's login, not a key that happens to be in the environment.
        env.pop("ANTHROPIC_API_KEY", None)
        try:
            # stderr not read: a full pipe would stall the run.
            proc = subprocess.Popen(cmd, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, env=env)
        except OSError as exc:
            raise AssistantError(f"Claude Code couldn't start: {exc}", "sdk") from None
        try:
            proc.stdin.write(text.encode("utf-8"))
            proc.stdin.close()
            import threading  # noqa: PLC0415
            timer = threading.Timer(TIMEOUT_S, proc.kill)
            timer.start()
            try:
                for raw in proc.stdout:
                    if len(raw) > MAX_LINE_BYTES:
                        continue
                    try:
                        event = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(event, dict):
                        yield event
                proc.wait()
            finally:
                timer.cancel()
            if proc.returncode not in (0, None) and proc.returncode < 0:
                raise AssistantError("Claude Code took too long and was stopped.", "network")
        finally:
            if proc.poll() is None:
                proc.kill()


def _graph_result(block):
    """A progress line for set_part_graph's result."""
    content = block.get("content")
    if isinstance(content, list):
        content = " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    text = str(content or "")
    if block.get("is_error"):
        return f"Fixing the graph ({text[:200]})"
    try:
        data = json.loads(text)
        n, k = int(data["nodes"]), int(data["features"])
    except (ValueError, KeyError, TypeError):
        return "Part updated (Undo takes it back)."
    return f"Part updated: {n} nodes, {k} feature{'s' if k != 1 else ''} (Undo takes it back)."

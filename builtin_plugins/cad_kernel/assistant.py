# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Ask Claude (no Qt): a part described in words, built as a node graph.

The Nodes view's Ask Claude bar sends what the operator typed, with the
current graph as JSON, to Claude (claude-opus-5-5). Claude answers with
the whole new graph through one tool, set_graph; the graph is checked
here exactly as a saved one is (DesignNodes.from_dict, every required
input wired, compile_model3d), and a graph that doesn't check out goes
back to Claude with the reason, so it fixes it (MAX_ROUNDS times at
most). The last graph that checked out is the answer; the bar puts it in
the part at once, one Undo step.

Claude only ever writes a graph: no machine, no file, no G-code. The
catalog it is told about is made from design_nodes.CATALOG, so a new
node type reaches it without a change here.

The conversation stays while the plugin runs (so "make it 10 mm
thicker" works) and is only ever appended to: thinking blocks are given
back as they came. A question that fails is taken out whole, and a long
conversation starts again (MAX_MESSAGES).

The request itself runs in assistant_worker.py, in its own process,
with the SDK installed in the plugin's data folder (install_sdk). The
API key is the operator's own: saved in the data folder, readable by
the controller's user only (save_key), or the SDK's own credentials
(ANTHROPIC_API_KEY, `ant auth login`). What is sent: the request and the
graph, nothing about the machine.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import design_nodes as dn

HERE = Path(__file__).resolve().parent
WORKER = HERE / "assistant_worker.py"
REQUIREMENTS = HERE / "requirements-claude.txt"
SDK_DIR = "claude-sdk"          # in the plugin's data folder
KEY_FILE = "claude_key"         # in the plugin's data folder, mode 0600
MAX_REQUEST_CHARS = 2000        # what the operator types
MAX_ROUNDS = 4                  # graphs Claude may send for one question
MAX_MESSAGES = 60               # a longer conversation starts again
REQUEST_TIMEOUT_S = 300.0       # one API request (the worker's own is 240 s)
INSTALL_TIMEOUT_S = 900.0
MAX_REPLY_BYTES = 4 * 1024 * 1024
KEY_MIN, KEY_MAX = 20, 400
TOOL_NAME = "set_graph"


class AssistantError(RuntimeError):
    """A question that couldn't be answered; the text is for the operator.
    kind: "auth", "rate", "network", "api", "sdk", "refusal", "request"."""

    def __init__(self, message, kind="api"):
        super().__init__(message)
        self.kind = kind


# -- what Claude is told ---------------------------------------------------------------

def _port_text(port):
    if port.type == "number":
        text = f"{port.name}: number = {dn.format_value(port.default)}"
        if port.low > -dn.MAX_VALUE or port.high < dn.MAX_VALUE:
            text += f" [{dn.format_value(port.low)} .. {dn.format_value(port.high)}]"
        return text
    if port.type == "option":
        return f"{port.name}: option = {port.default} ({' | '.join(port.options)})"
    if port.type == "text":
        return f"{port.name}: text = {port.default!r}"
    if port.multi:
        return f"{port.name}: {port.type} (several wires: one link per sketch into the same pin)"
    return f"{port.name}: {port.type}" + ("" if port.required else " (optional wire)")


def catalog_text():
    """Every node type, its inputs and outputs, as the system prompt lists
    them."""
    lines = []
    for category in dn.CATEGORIES:
        lines.append(f"## {category}")
        for node_type, spec in dn.CATALOG.items():
            if spec.category != category:
                continue
            ins = "; ".join(_port_text(p) for p in spec.inputs) or "none"
            outs = "; ".join(f"{p.name}: {p.type}" for p in spec.outputs) or "none"
            lines.append(f"- {node_type} ({spec.title}): {spec.description}\n  inputs: {ins}\n  outputs: {outs}")
    return "\n".join(lines)


def system_prompt():
    return f"""You design parts for a CNC router's controller (Lyemna) as a parametric node graph. The \
operator describes a part, or a change to the current one; you answer by calling {TOOL_NAME} once with the \
whole new graph, then say in one or two short sentences what you made. Units are millimetres.

How the graph works:
- Nodes make values and shapes and pass them along wires, from an output pin to an input pin of the same \
type. Pins are written "<node id>.<pin name>". An input takes one wire at most; no loops.
- number, option and text inputs have their own value (set it in "values") unless a number wire feeds them. \
plane, sketch and body inputs must be wired unless marked optional.
- A sketch is passed along a chain: Plane -> Sketch -> Rectangle -> Circle -> ... -> Extrude. Each shape \
node takes the sketch, adds its shape and passes it on as "result". A shape inside another is a hole in it \
(a circle inside a rectangle makes a plate with a hole). Shapes are centred on their x, y in the sketch plane.
- Extrude makes a body from the sketch's closed shapes. Wire an existing body into "target" with operation \
"cut" to cut a pocket or a through hole into it (extrude the cut's own sketch on an Offset Plane at the top \
of the body, or on the same plane with the full distance), "join" to add a boss, "intersect" to keep the \
common part.
- Fillet and Chamfer (Features) round or bevel a body's edges, chosen by a rule (side, start, end, feature, \
all). Sketch Fillet and Sketch Chamfer round a sketch's corners. Keep radii smaller than the walls they round.
- Construction (a Sketch node) turns the shape wired in just before (shapes "last", or "all") into a \
dotted guide, never extruded: keep "convert" (default) makes the shape the guide, "copy" leaves it a shape \
and adds a guide copy; "offset" moves the guide (negative: inside). Its "points" output gives the \
guide's points, chosen with "at" (corners, centres or all). Wire them into a Rectangle's or Circle's "points" to draw one copy at every \
point (x, y then move each copy). A hole in each corner of a plate: Rectangle (plate) -> Construction \
(shapes last, keep copy, offset -10, at corners) -> Circle points; or Rectangle (plate) -> Rectangle \
(the hole pattern's size) -> Construction (defaults) -> Circle points.
- Wire numbers you'd want to change together (a thickness used twice, a hole spacing) from one Number node, \
and use Add / Subtract / Multiply / Divide to work positions out of sizes, so the part stays parametric. \
Give such Number nodes a "label" (the size's name, e.g. "Thickness").
- End with a Part node wired from the final body.
- Node ids: lowercase letters, digits and _ (start with a letter, at most 40 characters), e.g. "rect1". Keep \
the ids of nodes you keep from the current graph, so the operator's layout and names stay.

The graph JSON:
{{"nodes": [{{"id": "plane1", "type": "plane_xy"}}, {{"id": "rect1", "type": "rectangle", "values": \
{{"width": 80, "height": 40}}, "label": "Plate"}}, ...], "links": [{{"from": "plane1.plane", "to": \
"sketch1.plane"}}, ...]}}
"values" holds only the inputs you change from the defaults. "label" and "eye" are optional.

If {TOOL_NAME} answers with an error, fix the graph and call it again. If the request isn't about a part \
these nodes can make (a lathe part, text, a 3D surface), say so in a sentence and don't call the tool. Never \
claim the part was made unless {TOOL_NAME} answered that it was.

Node types:
{catalog_text()}
"""


TOOLS = [{
    "name": TOOL_NAME,
    "description": ("Replace the part's node graph with this one. The graph is checked as if built by hand: "
                    "the answer is the number of nodes and 3D features made, or the reason it was refused."),
    "input_schema": {
        "type": "object",
        "properties": {
            "graph": {
                "type": "object",
                "description": "The whole graph: {\"nodes\": [...], \"links\": [...]}.",
                "properties": {
                    "nodes": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"id": {"type": "string"}, "type": {"type": "string",
                                                                           "enum": sorted(dn.CATALOG)},
                                       "values": {"type": "object"}, "label": {"type": "string"},
                                       "eye": {"type": "boolean"}},
                        "required": ["id", "type"]}},
                    "links": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"from": {"type": "string"}, "to": {"type": "string"}},
                        "required": ["from", "to"]}},
                },
                "required": ["nodes", "links"],
            },
        },
        "required": ["graph"],
    },
}]


# -- the graph Claude sends ---------------------------------------------------------------

def check_graph(data):
    """(DesignNodes, feature count) for the graph Claude sent; NodeError
    with the reason it can't be the part."""
    if isinstance(data, str):
        # Some answers put the graph in as JSON text.
        try:
            data = json.loads(data)
        except ValueError:
            raise dn.NodeError("The graph isn't valid JSON.") from None
    doc = dn.DesignNodes.from_dict(data)
    if not doc.types:
        raise dn.NodeError("The graph has no nodes.")
    problems = doc.problems()
    if problems:
        raise dn.NodeError(" ".join(text for _level, text, _pin in problems[:10]))
    features = dn.compile_model3d(doc)
    if not features:
        raise dn.NodeError("The graph makes no 3D feature: add an Extrude (and a Part).")
    return doc, len(features)


def clean_request(text):
    """What the operator typed, checked: ValueError with the reason."""
    if not isinstance(text, str):
        raise ValueError("Type what to make.")
    text = "".join(c for c in text if c in "\n\t" or ord(c) >= 32 and ord(c) != 127).strip()
    if not text:
        raise ValueError("Type what to make.")
    if len(text) > MAX_REQUEST_CHARS:
        raise ValueError(f"At most {MAX_REQUEST_CHARS} characters.")
    return text


@dataclass
class Answer:
    doc: object                 # the new DesignNodes, or None (Claude made no graph)
    text: str                   # what Claude said
    model: str = ""             # the model that answered (a fallback may have)
    tries: int = 0              # graphs sent for this question


class Conversation:
    """The questions asked while the plugin runs. `call(request)` sends one
    request ({"system", "messages", "tools"}) and returns Claude's message
    as a dict (worker_call; a fake one in the tests)."""

    def __init__(self, call):
        self._call = call
        self.messages = []

    def clear(self):
        self.messages = []

    def ask(self, text, doc, progress=None):
        """Claude's Answer to `text` about the current graph `doc`.
        AssistantError when it couldn't answer; the conversation is then as
        it was before. `progress(text)` hears of each graph refused (Claude
        then fixes it), for a chat that shows it is still at work."""
        text = clean_request(text)
        if len(self.messages) > MAX_MESSAGES:
            self.messages = []
        start = len(self.messages)
        graph = json.dumps(doc.to_dict(), separators=(",", ":")) if doc is not None and doc.types else "(empty)"
        self.messages.append({"role": "user", "content": [
            {"type": "text", "text": f"The current node graph:\n{graph}\n\nThe operator asks:\n{text}"}]})
        try:
            return self._answer(progress or (lambda _text: None))
        except BaseException:
            # A question half answered (a tool call without its result)
            # would make every later request fail: taken out whole.
            del self.messages[start:]
            raise

    def _answer(self, progress):
        made, tries, model = None, 0, ""
        for round_ in range(MAX_ROUNDS + 1):
            message = self._call({"system": system_prompt(), "messages": self.messages, "tools": TOOLS})
            if not isinstance(message, dict) or not isinstance(message.get("content"), list):
                raise AssistantError("Claude's answer couldn't be read.", "api")
            model = str(message.get("model") or "")
            if message.get("stop_reason") == "refusal":
                raise AssistantError("Claude declined this request: say it another way.", "refusal")
            content = message["content"]
            # Given back exactly as it came (thinking blocks included).
            self.messages.append({"role": "assistant", "content": content})
            uses = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]
            if message.get("stop_reason") != "tool_use" or not uses:
                break
            results = []
            for block in uses:
                result = {"type": "tool_result", "tool_use_id": block.get("id", "")}
                if block.get("name") != TOOL_NAME:
                    result.update(content=f"No tool {block.get('name')!r}: use {TOOL_NAME}.", is_error=True)
                else:
                    tries += 1
                    graph = block.get("input", {}).get("graph") if isinstance(block.get("input"), dict) else None
                    try:
                        made, count = check_graph(graph)
                    except dn.NodeError as exc:
                        result.update(content=f"Refused: {exc}", is_error=True)
                        progress(f"Fixing the graph ({exc})")
                    else:
                        result["content"] = (f"Done: {len(made.types)} nodes, {count} 3D feature"
                                             f"{'s' if count != 1 else ''}. The part shows it now.")
                results.append(result)
            self.messages.append({"role": "user", "content": results})
            if round_ == MAX_ROUNDS:
                break
        last = self.messages[-1] if self.messages[-1]["role"] == "assistant" else self.messages[-2]
        said = " ".join(b.get("text", "") for b in last["content"]
                        if isinstance(b, dict) and b.get("type") == "text").strip()
        if made is None and tries:
            said = (said + " " if said else "") + "(No graph that works came out of it: the part is unchanged.)"
        return Answer(made, said, model, tries)


# -- the API key (the operator's own) ------------------------------------------------------

def check_key(text):
    """A pasted key, trimmed: ValueError when it can't be one."""
    key = (text or "").strip()
    if not KEY_MIN <= len(key) <= KEY_MAX or not all(33 <= ord(c) <= 126 for c in key):
        raise ValueError("That doesn't look like an API key (console.anthropic.com › API keys).")
    return key


def key_path(data_folder):
    return Path(data_folder) / KEY_FILE


def save_key(data_folder, key):
    """Write the key readable by this user only, atomically."""
    key = check_key(key)
    folder = Path(data_folder)
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".claude_key.", dir=folder)      # mode 0600
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(key + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, key_path(folder))
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def load_key(data_folder):
    """The saved key, or None. A key file others can read or that isn't
    this user's is not used (AssistantError): it may have been copied in
    or opened up."""
    path = key_path(data_folder)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise AssistantError(f"{path} isn't a plain file: remove it and save the key again.", "auth")
    if os.name != "nt" and (info.st_mode & 0o077 or info.st_uid != os.getuid()):
        raise AssistantError(f"{path} can be read by others: remove it and save the key again.", "auth")
    try:
        return check_key(path.read_text(encoding="ascii"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise AssistantError("The saved API key can't be read: save it again.", "auth") from None


def forget_key(data_folder):
    key_path(data_folder).unlink(missing_ok=True)


# -- the SDK, in the data folder -------------------------------------------------------------

def sdk_path(data_folder):
    return Path(data_folder) / SDK_DIR


def sdk_installed(data_folder):
    return (sdk_path(data_folder) / "anthropic" / "__init__.py").is_file()


def install_sdk(data_folder, report):
    """pip the pinned SDK (requirements-claude.txt, hashes, no other
    package) into the data folder; `report(line)` gets pip's lines.
    RuntimeError on failure (nothing half made is left)."""
    folder = Path(data_folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = sdk_path(folder)
    work = Path(tempfile.mkdtemp(prefix=".claude-sdk.", dir=folder))
    command = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
               "--no-deps", "--require-hashes", "--only-binary=:all:", "--target", str(work),
               "-r", str(REQUIREMENTS)]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   env={k: v for k, v in os.environ.items() if not k.startswith("PIP_")})
        try:
            for line in process.stdout:
                report(line.rstrip()[:300])
            process.wait(timeout=INSTALL_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            process.kill()
            raise RuntimeError("The install took too long.") from None
        if process.returncode != 0:
            raise RuntimeError("pip couldn't install the Claude SDK (see the lines above).")
        if target.exists():
            shutil.rmtree(target)
        os.replace(work, target)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


def remove_sdk(data_folder):
    target = sdk_path(data_folder)
    if target.is_dir() and target.parent == Path(data_folder):
        shutil.rmtree(target, ignore_errors=True)


def worker_call(data_folder):
    """The `call` of a Conversation: each request in a new worker process."""
    def call(request):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        key = load_key(data_folder)
        if key:
            env["ANTHROPIC_API_KEY"] = key
        sdk = sdk_path(data_folder) if sdk_installed(data_folder) else ""
        try:
            done = subprocess.run([sys.executable, "-I", str(WORKER), "--sdk", str(sdk)],
                                  input=json.dumps(request).encode("utf-8"), capture_output=True,
                                  timeout=REQUEST_TIMEOUT_S, env=env, check=False)
        except subprocess.TimeoutExpired:
            raise AssistantError("Claude took too long to answer: try again.", "network") from None
        except OSError as exc:
            raise AssistantError(f"The request couldn't start: {exc}", "sdk") from None
        if len(done.stdout) > MAX_REPLY_BYTES:
            raise AssistantError("Claude's answer is too big.", "api")
        try:
            reply = json.loads(done.stdout or b"{}")
        except ValueError:
            reply = {}
        if not isinstance(reply, dict) or "ok" not in reply:
            tail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
            raise AssistantError(f"The request failed. {tail[0][:300]}", "sdk")
        if not reply["ok"]:
            raise AssistantError(str(reply.get("error", "The request failed."))[:600], str(reply.get("kind", "api")))
        return reply.get("message")
    return call

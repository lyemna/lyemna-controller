# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Ask Claude in the CAD Kernel plugin's Nodes view (assistant.py,
assistant_worker.py, node_view.AskClaudeBar): the prompt, the graph
check and retry loop, the conversation kept append-only, the key file,
the worker process (with a stand-in SDK: no network), and the answer
put into the part."""

import copy
import importlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
import unittest.mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Plugins made here open no Claude Code link (a running controller's socket).
os.environ["LYEMNA_DESIGN_LINK"] = "0"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PLUGIN = ROOT / "builtin_plugins" / "cad_kernel"


def _module(name):
    package = "cad_kernel_testpkg"
    if package not in sys.modules:
        pkg = types.ModuleType(package)
        pkg.__path__ = [str(PLUGIN)]
        sys.modules[package] = pkg
    return importlib.import_module(f"{package}.{name}")


dn = _module("design_nodes")
asst = _module("assistant")

PLATE = {
    "nodes": [{"id": "plane1", "type": "plane_xy"}, {"id": "sketch1", "type": "sketch"},
              {"id": "rect1", "type": "rectangle", "values": {"width": 120, "height": 80}, "label": "Plate"},
              {"id": "hole1", "type": "circle", "values": {"diameter": 6, "x": 50, "y": 30}},
              {"id": "ext1", "type": "extrude", "values": {"distance": 10}}, {"id": "part1", "type": "part"}],
    "links": [{"from": "plane1.plane", "to": "sketch1.plane"}, {"from": "sketch1.sketch", "to": "rect1.sketch"},
              {"from": "rect1.result", "to": "hole1.sketch"}, {"from": "hole1.result", "to": "ext1.sketch"},
              {"from": "ext1.body", "to": "part1.body"}],
}
BROKEN = {"nodes": [{"id": "sketch1", "type": "sketch"}], "links": []}


def _reply(*blocks, stop="end_turn", model="claude-opus-5-5"):
    return {"role": "assistant", "model": model, "stop_reason": stop, "content": list(blocks)}


def _tool(graph, use_id="tu1", name="set_graph"):
    return {"type": "tool_use", "id": use_id, "name": name, "input": {"graph": graph}}


class FakeCall:
    """Replies in turn; keeps a deep copy of every request it got."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, request):
        self.requests.append(copy.deepcopy(request))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class PromptTest(unittest.TestCase):
    def test_catalog_lists_every_node_type(self):
        text = asst.catalog_text()
        for node_type, spec in dn.CATALOG.items():
            self.assertIn(f"- {node_type} ({spec.title})", text)
        self.assertIn("operation: option = join (join | cut | intersect)", text)
        prompt = asst.system_prompt()
        self.assertIn(asst.TOOL_NAME, prompt)
        self.assertEqual(prompt, asst.system_prompt())          # stable: cached
        self.assertEqual(asst.TOOLS[0]["name"], asst.TOOL_NAME)
        enum = asst.TOOLS[0]["input_schema"]["properties"]["graph"]["properties"]["nodes"]["items"][
            "properties"]["type"]["enum"]
        self.assertEqual(sorted(enum), sorted(dn.CATALOG))

    def test_requests_are_cleaned(self):
        self.assertEqual(asst.clean_request("  a plate\x00\x1b  "), "a plate")
        for bad in ("", "   ", None, "x" * (asst.MAX_REQUEST_CHARS + 1)):
            with self.assertRaises(ValueError):
                asst.clean_request(bad)


class GraphCheckTest(unittest.TestCase):
    def test_a_good_graph(self):
        doc, count = asst.check_graph(PLATE)
        self.assertEqual(len(doc.types), 6)
        self.assertEqual(count, 1)
        self.assertEqual(doc.label("rect1"), "Plate")
        doc2, _ = asst.check_graph(json.dumps(PLATE))           # as JSON text
        self.assertEqual(doc2.to_dict(), doc.to_dict())

    def test_bad_graphs_say_why(self):
        for graph, words in ((BROKEN, "wire a plane"), ({"nodes": [], "links": []}, "no nodes"),
                             ("{oops", "valid JSON"), ({"nodes": [{"id": "x1", "type": "laser"}], "links": []},
                                                      "No node type"),
                             ({"nodes": PLATE["nodes"][:3], "links": PLATE["links"][:2]}, "no 3D feature")):
            with self.assertRaises(dn.NodeError) as caught:
                asst.check_graph(graph)
            self.assertIn(words, str(caught.exception))


class ConversationTest(unittest.TestCase):
    def test_a_refused_graph_goes_back_then_the_fixed_one_is_the_answer(self):
        thinking = {"type": "thinking", "thinking": "", "signature": "sig=="}
        call = FakeCall(_reply(thinking, _tool(BROKEN, "a"), stop="tool_use"),
                        _reply(_tool(PLATE, "b"), stop="tool_use"),
                        _reply({"type": "text", "text": "A 120 × 80 plate with a hole."}))
        conv = asst.Conversation(call)
        answer = conv.ask("a plate with a hole", None)
        self.assertEqual(sorted(answer.doc.types), sorted(n["id"] for n in PLATE["nodes"]))
        self.assertEqual(answer.text, "A 120 × 80 plate with a hole.")
        self.assertEqual(answer.tries, 2)
        self.assertEqual(answer.model, "claude-opus-5-5")
        # The refusal's reason went back as an error result.
        second = call.requests[1]["messages"]
        result = second[-1]["content"][0]
        self.assertEqual((result["tool_use_id"], result["is_error"]), ("a", True))
        self.assertIn("wire a plane", result["content"])
        # Append-only: each request starts with the previous one, the
        # thinking block given back as it came.
        for before, after in zip(call.requests, call.requests[1:]):
            self.assertEqual(after["messages"][:len(before["messages"])], before["messages"])
        self.assertEqual(second[1]["content"][0], thinking)
        self.assertIn("(empty)", call.requests[0]["messages"][0]["content"][0]["text"])

    def test_the_next_question_carries_the_current_graph(self):
        call = FakeCall(_reply({"type": "text", "text": "ok"}), _reply({"type": "text", "text": "ok"}))
        conv = asst.Conversation(call)
        conv.ask("hello", None)
        doc = dn.DesignNodes.from_dict(PLATE)
        answer = conv.ask("make it thicker", doc)
        self.assertIsNone(answer.doc)
        text = call.requests[1]["messages"][-1]["content"][0]["text"]
        self.assertIn('"rect1"', text)
        self.assertIn("make it thicker", text)
        self.assertEqual(len(call.requests[1]["messages"]), 3)

    def test_failures_leave_the_conversation_as_it_was(self):
        conv = asst.Conversation(FakeCall(_reply({"type": "text", "text": "hi"})))
        conv.ask("hello", None)
        kept = copy.deepcopy(conv.messages)
        conv._call = FakeCall(_reply(_tool(PLATE), stop="tool_use"),
                              asst.AssistantError("No connection", "network"))
        with self.assertRaises(asst.AssistantError):
            conv.ask("a plate", None)
        self.assertEqual(conv.messages, kept)
        conv._call = FakeCall(_reply(stop="refusal"))
        with self.assertRaises(asst.AssistantError) as caught:
            conv.ask("something", None)
        self.assertEqual(caught.exception.kind, "refusal")
        self.assertEqual(conv.messages, kept)

    def test_rounds_are_limited_and_other_tools_refused(self):
        replies = [_reply(_tool(BROKEN, f"t{i}"), stop="tool_use") for i in range(asst.MAX_ROUNDS + 1)]
        call = FakeCall(*replies)
        conv = asst.Conversation(call)
        answer = conv.ask("a plate", None)
        self.assertIsNone(answer.doc)
        self.assertIn("unchanged", answer.text)
        self.assertEqual(len(call.requests), asst.MAX_ROUNDS + 1)
        self.assertEqual(conv.messages[-1]["role"], "user")      # every tool call has its result
        call = FakeCall(_reply(_tool(PLATE, "x", name="rm_rf"), stop="tool_use"),
                        _reply({"type": "text", "text": "sorry"}))
        answer = asst.Conversation(call).ask("a plate", None)
        self.assertIsNone(answer.doc)
        self.assertIn("No tool", call.requests[1]["messages"][-1]["content"][0]["content"])


class KeyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / "data"

    def tearDown(self):
        self.tmp.cleanup()

    def test_saved_for_this_user_only(self):
        key = "sk-ant-api03-" + "a" * 40
        self.assertIsNone(asst.load_key(self.folder))
        asst.save_key(self.folder, f"  {key}\n")
        path = asst.key_path(self.folder)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(asst.load_key(self.folder), key)
        self.assertEqual([p.name for p in self.folder.iterdir()], [asst.KEY_FILE])   # no temp file left
        if os.name != "nt":
            path.chmod(0o644)
            with self.assertRaises(asst.AssistantError):
                asst.load_key(self.folder)
        asst.forget_key(self.folder)
        self.assertIsNone(asst.load_key(self.folder))

    def test_bad_keys(self):
        for bad in ("", "short", "sk-ant has spaces in it, too many", "x" * 500, "sk-ant-é" + "a" * 30):
            with self.assertRaises(ValueError):
                asst.check_key(bad)


FAKE_SDK = '''
import json, os, sys

class AnthropicError(Exception): pass
class APIError(AnthropicError): pass
class APIConnectionError(APIError): pass
class APIStatusError(APIError):
    status_code = 500
    message = "server"
class AuthenticationError(APIStatusError): pass
class PermissionDeniedError(APIStatusError): pass
class RateLimitError(APIStatusError): pass
class BadRequestError(APIStatusError): pass

class _Msg:
    def __init__(self, data): self._data = data
    def to_dict(self): return self._data

class _Messages:
    def create(self, **kw):
        if os.environ.get("ANTHROPIC_API_KEY") == "bad":
            raise AuthenticationError("bad key")
        kw["key"] = os.environ.get("ANTHROPIC_API_KEY")
        return _Msg({"role": "assistant", "stop_reason": "end_turn", "model": kw["model"],
                     "content": [{"type": "text", "text": json.dumps(kw)}]})

class Anthropic:
    def __init__(self, **kw):
        self.beta = type("B", (), {"messages": _Messages()})()
'''


class WorkerTest(unittest.TestCase):
    """assistant_worker.py in its own process, with a stand-in SDK."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        sdk = asst.sdk_path(self.data) / "anthropic"
        sdk.mkdir(parents=True)
        (sdk / "__init__.py").write_text(textwrap.dedent(FAKE_SDK))

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_request_as_sent(self):
        asst.save_key(self.data, "sk-ant-test-" + "k" * 30)
        message = asst.worker_call(self.data)({"system": "S", "messages": [{"role": "user", "content": "hi"}],
                                               "tools": asst.TOOLS})
        sent = json.loads(message["content"][0]["text"])
        self.assertEqual(sent["model"], "claude-opus-5-5")
        self.assertEqual(sent["key"], "sk-ant-test-" + "k" * 30)
        self.assertEqual(sent["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(sent["fallbacks"], "default")
        self.assertIn("server-side-fallback-2026-07-01", sent["betas"])
        self.assertEqual(sent["tool_choice"], {"type": "auto"})
        self.assertNotIn("thinking", sent)                        # Opus 5.5: always on

    def test_failures_come_back_as_words(self):
        call = asst.worker_call(self.data)
        os.environ["ANTHROPIC_API_KEY"] = "bad"
        try:
            with self.assertRaises(asst.AssistantError) as caught:
                call({"system": "S", "messages": [], "tools": []})
        finally:
            del os.environ["ANTHROPIC_API_KEY"]
        self.assertEqual(caught.exception.kind, "auth")
        worker = [sys.executable, "-I", str(asst.WORKER), "--sdk", str(self.data / "none")]
        done = subprocess.run(worker, input=b"[]", capture_output=True, check=False)
        self.assertEqual(json.loads(done.stdout)["kind"], "request")
        done = subprocess.run(worker, input=b'{"system": "", "messages": [], "tools": []}', capture_output=True,
                              check=False)
        if not asst.sdk_installed(self.data / "none"):
            reply = json.loads(done.stdout)
            self.assertIn(reply["kind"], ("sdk", "auth", "network", "api"))

    def test_requirements_are_pinned_with_hashes(self):
        text = asst.REQUIREMENTS.read_text()
        packages = [line for line in text.splitlines() if line and not line.startswith(("#", " "))]
        self.assertIn("anthropic==2.18.0 \\", packages)
        for line in packages:
            self.assertRegex(line, r"^[a-z0-9-]+==[0-9.]+ \\$")
        self.assertEqual(text.count("--hash=sha256:") >= len(packages), True)


class ChatTabTest(unittest.TestCase):
    """The Claude tab with the real plugin (PluginManager): lines kept on
    the plugin, an answer put into the part (one edit), refusals said."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import shutil

        from cnc_ui.design_feed import DesignFeed
        from cnc_ui.nccam import design
        from cnc_ui.plugins import PluginManager

        self.tmp = tempfile.TemporaryDirectory()
        plugins = Path(self.tmp.name) / "plugins"
        shutil.copytree(PLUGIN, plugins / "cad_kernel", ignore=shutil.ignore_patterns("__pycache__"))
        self.feed = DesignFeed()
        self.feed.publish(design.to_dict(design.Design()))
        self.saved = []
        self.feed.model3dRequested.connect(self._apply)
        state = types.SimpleNamespace(load=lambda: {"cad_kernel"}, save=lambda ids: None)
        self.env = unittest.mock.patch.dict(os.environ, {"LYEMNA_CAD_PYTHON": str(Path(self.tmp.name) / "none")})
        self.env.start()
        self.manager = PluginManager(plugins_dir=plugins, state=state, design_feed=self.feed)
        self.manager.start()
        self.plugin = next(p for m, p in self.manager.running() if m.id == "cad_kernel")

    def tearDown(self):
        self.manager.shutdown()
        self.feed.model3dRequested.disconnect(self._apply)
        self.env.stop()
        self.tmp.cleanup()

    def _apply(self, model3d):
        self.saved.append(model3d)
        self.feed.publish(dict(self.feed.latest(), model3d=model3d))

    def _answer(self, doc, text):
        # The plugin reads the answer's fields only: the test copy of
        # assistant.Answer does.
        self.plugin.events.assistantAnswered.emit(asst.Answer(doc, text, "claude-opus-5-5", 1))

    def test_the_tab_and_an_answer(self):
        from PySide6.QtWidgets import QWidget

        parent = QWidget()
        panel = self.manager.create_design_panel("cad_kernel", parent)
        chat = panel.chat
        self.assertIsNotNone(chat)
        panel.show_tab("claude")
        self.assertTrue(chat._examples.isVisibleTo(chat))         # empty: the examples
        doc, _ = asst.check_graph(PLATE)
        self.plugin.chat_note("you", "a plate")
        self._answer(dn.DesignNodes.from_dict(doc.to_dict()), "A 120 × 80 plate.")
        self.assertEqual(len(self.saved), 1)                      # one edit: one Undo
        model3d = self.feed.latest()["model3d"]
        self.assertEqual((model3d[0]["type"], [f["type"] for f in model3d[1:]]), ("nodes", ["extrude"]))
        self.assertEqual([line["who"] for line in self.plugin.chat_log], ["you", "claude", "note"])
        self.assertIn("Part updated: 6 nodes, 1 feature", self.plugin.chat_log[-1]["text"])
        self.assertEqual(chat._shown, 3)
        self.assertFalse(chat._examples.isVisibleTo(chat))
        # Busy: Send off.
        self.plugin.events.assistantBusy.emit(True)
        self.assertFalse(chat.send_btn.isEnabled())
        self.plugin.events.assistantBusy.emit(False)
        # A failure, a refused graph's progress: lines, the part stays.
        self.plugin.events.assistantFailed.emit("No connection")
        self.plugin.events.assistantLine.emit("Fixing the graph (sketch1: wire a plane)")
        self.assertEqual([line["who"] for line in self.plugin.chat_log[-2:]], ["error", "note"])
        self._answer(None, "I can't make text.")
        self.assertEqual(len(self.saved), 1)
        # A tab made again (theme change) shows the same lines.
        again = self.manager.create_design_panel("cad_kernel", parent)
        self.assertEqual(again.chat._shown, len(self.plugin.chat_log))
        # New chat: lines gone, the part stays.
        self.plugin.new_claude_chat()
        self.assertEqual(self.plugin.chat_log, [])
        self.assertEqual(chat._shown, 0)
        self.assertEqual(chat._lines.count(), 1)                  # the stretch only
        self.assertEqual(len(self.saved), 1)

    def test_lines_kept_are_limited(self):
        mod = sys.modules[type(self.plugin).__module__]
        for i in range(mod.MAX_CHAT_LINES + 5):
            self.plugin.chat_note("note", f"line {i}")
        self.assertEqual(len(self.plugin.chat_log), mod.MAX_CHAT_LINES)
        self.assertEqual(self.plugin.chat_log[-1]["text"], f"line {mod.MAX_CHAT_LINES + 4}")

    def test_a_part_made_with_the_3d_tools_is_refused(self):
        self.feed.publish(dict(self.feed.latest(), model3d=[{"type": "extrude", "distance": 5.0}]))
        with self.assertRaises(ValueError):
            self.plugin.ask_claude("a plate")
        self.assertEqual(self.plugin.chat_log, [])


mcp = _module("mcp_server")


class McpServerTest(unittest.TestCase):
    """mcp_server.py: the MCP messages Claude Code sends, with a stand-in
    controller."""

    def test_handshake_and_tools(self):
        init = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2025-06-18", "capabilities": {}}})
        self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", init["result"]["capabilities"])
        self.assertIsNone(mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        names = [t["name"] for t in mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
        self.assertEqual(names, ["get_design_guide", "get_part_graph", "set_part_graph", "screenshot", "undo", "redo"])
        self.assertEqual(mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "nope"})["error"]["code"], -32601)

    def test_calls_go_to_the_controller(self):
        sent = []

        def ask(request):
            sent.append(request)
            if request["op"] == "screenshot":
                return {"ok": True, "png_base64": "iVBOR"}
            if request["op"] == "set_graph":
                return {"ok": False, "error": "sketch1: wire a plane into plane."}
            return {"ok": True, "graph": {"nodes": [], "links": []}}
        call = lambda name, args=None: mcp.handle(  # noqa: E731
            {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": name, "arguments": args or {}}},
            ask)["result"]
        self.assertIn('"graph"', call("get_part_graph")["content"][0]["text"])
        refused = call("set_part_graph", {"graph": BROKEN})
        self.assertTrue(refused["isError"])
        self.assertIn("wire a plane", refused["content"][0]["text"])
        self.assertEqual(sent[-1], {"op": "set_graph", "graph": BROKEN})
        shot = call("screenshot", {"view": "nodes"})["content"][0]
        self.assertEqual((shot["type"], shot["mimeType"], shot["data"]), ("image", "image/png", "iVBOR"))
        self.assertTrue(call("rm_rf")["isError"])

    def test_no_controller(self):
        result = mcp.call_tool("get_part_graph", {}, lambda r: mcp.ask_controller(r, "/nonexistent/x.sock"))
        self.assertTrue(result["isError"])
        self.assertIn("isn't running", result["content"][0]["text"])


class DesignLinkTest(unittest.TestCase):
    """design_link.py: the controller's end, with the Design page's part
    (a DesignFeed), over a real local socket."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])
        cls.link_mod = _module("design_link")

    def setUp(self):
        from cnc_ui.design_feed import DesignFeed
        from cnc_ui.nccam import design
        from cnc_ui.plugins import DesignApi

        self.tmp = tempfile.TemporaryDirectory()
        self.old_runtime = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = self.tmp.name
        self.feed = DesignFeed()
        self.feed.publish(design.to_dict(design.Design()))
        self.saved = []
        self.feed.model3dRequested.connect(self._apply)
        log = types.SimpleNamespace(warning=lambda *a: None)
        self.plugin = types.SimpleNamespace(
            context=types.SimpleNamespace(design=DesignApi(self.feed, ["design"]), log=lambda *a: None, logger=log),
            bodies=["Body 1"], last_build_message="", design_view=lambda: None, nodes_widget=lambda: None)
        self.link = self.link_mod.DesignLink(self.plugin)

    def tearDown(self):
        self.link.stop()
        self.feed.model3dRequested.disconnect(self._apply)
        self.link.deleteLater()
        self.app.processEvents()
        if self.old_runtime is None:
            os.environ.pop("XDG_RUNTIME_DIR", None)
        else:
            os.environ["XDG_RUNTIME_DIR"] = self.old_runtime
        self.tmp.cleanup()

    def _apply(self, model3d):
        self.saved.append(model3d)
        self.feed.publish(dict(self.feed.latest(), model3d=model3d))

    def _op(self, **request):
        return self.link.handle(json.dumps(request).encode())

    def test_set_and_get_the_graph(self):
        self.assertIn("set_graph", self._op(op="catalog")["guide"])
        refused = self._op(op="set_graph", graph=BROKEN)
        self.assertFalse(refused["ok"])
        self.assertEqual(self.saved, [])
        done = self._op(op="set_graph", graph=PLATE)
        self.assertTrue(done["ok"], done)
        self.assertEqual((done["nodes"], done["features"]), (6, 1))
        self.assertEqual(len(self.saved), 1)                     # one Undo step
        got = self._op(op="get_graph")
        self.assertEqual(sorted(n["id"] for n in got["graph"]["nodes"]), sorted(n["id"] for n in PLATE["nodes"]))
        self.assertFalse(got["hand_made"])
        self.assertEqual(got["features"], 1)
        for bad in (b"not json", b"[]", b'{"op": "__init__"}', b'{"op": "delete_files"}'):
            self.assertFalse(self.link.handle(bad)["ok"])
        self.assertFalse(self._op(op="screenshot")["ok"])          # no 3D view here

    def test_over_the_socket_for_this_user_only(self):
        import threading

        self.assertTrue(self.link.start(), self.link.error)
        path = Path(self.link.name)
        self.assertEqual(path.parent, Path(self.tmp.name))
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0)
        replies = []
        client = threading.Thread(target=lambda: replies.append(mcp.ask_controller({"op": "hello"})))
        client.start()
        while client.is_alive():
            self.app.processEvents()
            client.join(0.01)
        self.assertEqual(replies[0]["protocol"], self.link_mod.PROTOCOL)
        self.assertTrue(replies[0]["ok"])
        # A second controller doesn't take the first one's link.
        second = self.link_mod.DesignLink(self.plugin)
        self.assertFalse(second.start())
        self.assertIn("another controller", second.error)
        self.assertTrue(path.exists())
        second.deleteLater()


cc = _module("claude_code")


class ClaudeCodeTest(unittest.TestCase):
    """claude_code.py: the Claude tab through the operator's own Claude
    Code (headless runs), with stand-in runs."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_command_allows_only_the_design_tools(self):
        cmd = cc.command("/usr/bin/claude")
        self.assertEqual(cmd[:2], ["/usr/bin/claude", "-p"])
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")                # no built-in tool
        self.assertIn("--strict-mcp-config", cmd)
        self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "dontAsk")
        allowed = cmd[cmd.index("--allowedTools") + 1].split(",")
        self.assertTrue(allowed and all(t.startswith("mcp__lyemna__") for t in allowed))
        mcp = json.loads(cmd[cmd.index("--mcp-config") + 1])
        self.assertEqual(list(mcp["mcpServers"]), ["lyemna"])
        self.assertTrue(mcp["mcpServers"]["lyemna"]["args"][0].endswith("mcp_server.py"))
        self.assertNotIn("--resume", cmd)
        self.assertEqual(cc.command("c", "abc")[-2:], ["--resume", "abc"])

    def test_find_cli(self):
        exe = Path(self.tmp.name) / "claude"
        exe.write_text("")
        with unittest.mock.patch.dict(os.environ, {"LYEMNA_CLAUDE": str(exe)}):
            self.assertEqual(cc.find_cli(), str(exe))
        with unittest.mock.patch.dict(os.environ, {"LYEMNA_CLAUDE": str(exe) + ".none"}):
            self.assertIsNone(cc.find_cli())

    def test_a_run_its_steps_and_the_next_resumes(self):
        runs = []
        events = [
            {"type": "system", "subtype": "init", "session_id": "s1"},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "a", "name": "mcp__lyemna__set_part_graph", "input": {}}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "a", "is_error": True,
                 "content": [{"type": "text", "text": "sketch1: wire a plane into plane."}]}]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "b", "name": "mcp__lyemna__set_part_graph", "input": {}}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "b", "content": '{"nodes": 6, "features": 1}'}]}},
            {"type": "result", "subtype": "success", "is_error": False, "result": "A plate.", "session_id": "s1"},
        ]

        def run(cmd, text, folder):
            runs.append((cmd, text, folder))
            yield from events
        chat = cc.CodeChat("claude", self.tmp.name, run=run)
        steps = []
        self.assertEqual(chat.ask("a plate", steps.append), "A plate.")
        self.assertEqual(steps, ["Setting the graph…", "Fixing the graph (sketch1: wire a plane into plane.)",
                                 "Setting the graph…", "Part updated: 6 nodes, 1 feature (Undo takes it back)."])
        self.assertEqual(runs[0][1], "a plate")
        self.assertTrue(runs[0][2].is_dir())                             # its own empty folder
        self.assertEqual(chat.session_id, "s1")
        chat.ask("thicker")
        self.assertEqual(runs[1][0][-2:], ["--resume", "s1"])
        chat.clear()
        chat.ask("again")
        self.assertNotIn("--resume", runs[2][0])

    def test_failures_say_what_to_do(self):
        def failing(text):
            def run(cmd, _text, _folder):
                yield {"type": "result", "subtype": "success", "is_error": True, "result": text, "session_id": "x"}
            return run
        for said, kind in (("Not logged in · Please run /login", "auth"), ("You've hit your usage limit", "rate"),
                           ("Something broke", "api")):
            chat = cc.CodeChat("claude", self.tmp.name, run=failing(said))
            with self.assertRaises(asst.AssistantError) as caught:
                chat.ask("a plate")
            self.assertEqual(caught.exception.kind, kind)
            self.assertIsNone(chat.session_id)                            # the conversation didn't move
        chat = cc.CodeChat("claude", self.tmp.name, run=lambda *a: iter(()))
        with self.assertRaises(asst.AssistantError):
            chat.ask("a plate")


if __name__ == "__main__":
    unittest.main()

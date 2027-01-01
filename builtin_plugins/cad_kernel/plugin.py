# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""CAD Kernel plugin: the part designer's design as an exact solid
(OpenCASCADE through OCP), and STEP export to step_files - inside the
Design section, not on a tab of its own:

- create_design_view: the 3D view in the Design section's left column,
  where the 2D drawing is. The Design page's 2D | 3D switch (shown once
  this plugin runs) swaps the two. It looks and moves like the machine's
  3D view (view.py). The model is built only while it is shown.
- create_design_tools: Export STEP... (Install Kernel while the kernel is
  missing) in the view's top-right corner, next to 2D | 3D.
- create_design_panel: in 3D, the right column shows a CAD toolbar
  (ribbon.py: Model, and Sketch after New Sketch) instead of the
  designer's values; 2D brings them back.
- Sketching with the mouse on a flat face, then Extrude (Join / Cut):
  sketch.py (the model), sketcher.py (mouse, snapping, the feature). The
  3D features go into the design's model3d (context.design.set_model3d),
  so they are saved in the .lyd file and Undo on the 2D page undoes them.

Everything kernel-related lives in this folder:
- worker.py runs in the kernel's own Python (.venv-cad here), as its own
  process: OCP needs VTK 9.6.2, and a crash in it can't stop the app;
- client.py / session.py start it and talk to it;
- kernel_setup.py installs it (Install Kernel; pinned by hash) into the
  plugin's data folder, plugins/.cad_kernel.data/venv, so an update of
  the plugin keeps it and uninstalling removes it.

It needs only the `design` permission: it reads the design and writes
STEP files to step_files. It never talks to the machine.
"""

import math
import os
import threading
from pathlib import Path

import shiboken6

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSplitter, QVBoxLayout, QWidget

from cnc_ui import design_view_config
from cnc_ui.plugins import Plugin
from cnc_ui.theme import BORDER, BUTTON_STYLE, PLAY_BUTTON_STYLE

from . import kernel_setup
from .client import CadKernel
from .look import apply_look, look_colors
from .edge_tool import EdgeTool
from .extrude_tool import ExtrudeTool
from .history import History, HistoryBar
from .plane_tool import PlaneTool
from .session import CadSession
from .sketcher import Sketcher
from .ribbon import CadModelPanel
from .sketch_panel import ViewPanel
from .view import CadView

_REBUILD_MS = 350       # after the designer's last change
_HISTORY_MS = 80        # after the History marker's last move (a drag passes many steps)
_NODES_MIN_HEIGHT = 220  # the graph under the 3D view: its bar and two cards
# A build slower than this goes to the log, with its timings: the place to
# look when the 3D view feels slow on a Pi.
SLOW_BUILD_S = 10.0
_PAD = " QPushButton { padding: 0 14px; }"
_INSTALL_TEXT = ("The CAD kernel isn't installed yet.\n"
                 "Install Kernel (top right) downloads it: about 1 GB on disk.")
# Linux: installed for the whole machine, once (kernel_setup.USER_INSTALL).
_SYSTEM_INSTALL_TEXT = ("The CAD kernel isn't installed on this machine.\n"
                        "Your administrator installs it once for all users:\n"
                        "sudo python3 tools/install_cad_kernel.py")
_ADD_3D_TEXT = ("3D design needs the CAD engine (OpenCASCADE, about 1 GB on the disk, free). "
                "Your administrator installs it once for this computer. In a terminal, in the "
                "controller's folder:\n\n"
                "sudo python3 tools/install_cad_kernel.py\n\n"
                "Then start the controller again. Until then, Design draws 2D parts.")


def _body_names(reply):
    """The bodies' names from a build reply, checked (the worker's pipe is
    trusted no more than a file): short plain text, at most 500."""
    names = []
    for body in (reply.get("bodies") or [])[:500] if isinstance(reply.get("bodies"), list) else []:
        name = body.get("name") if isinstance(body, dict) else None
        if isinstance(name, str) and 0 < len(name) <= 60 and name.isprintable():
            names.append(name)
    return names


_MAX_NODE_EDGES = 5000         # numbered edges kept per Fillet / Chamfer node


def _node_edges(reply):
    """{node id: [(x, y, z) of each numbered edge's middle]} from a build
    reply: each node-made Fillet / Chamfer's input edges, the numbers the
    3D view shows while it is selected. Checked (the worker's pipe is
    trusted no more than a file); anything odd is left out."""
    raw = (reply.get("mesh") or {}).get("node_edges") if isinstance(reply.get("mesh"), dict) else None
    out = {}
    if not isinstance(raw, dict):
        return out
    for node, mids in list(raw.items())[:300]:
        if not isinstance(node, str) or not 0 < len(node) <= 60 or not isinstance(mids, list):
            continue
        points = []
        for mid in mids[:_MAX_NODE_EDGES]:
            if (isinstance(mid, list) and len(mid) == 3
                    and all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c)
                            for c in mid)):
                points.append(tuple(float(c) for c in mid))
            else:
                points = None
                break
        if points is not None:
            out[node] = points
    return out


MAX_CHAT_LINES = 200            # the Claude tab's lines kept while the plugin runs

class _Events(QObject):
    kernelChanged = Signal()        # installed, or install started / ended
    installLine = Signal(str)       # install progress
    message = Signal(str, bool)     # text, is an error
    draftChanged = Signal()         # a preview started, changed or ended
    nodesShown = Signal(bool)       # the Nodes view on or off (corner tools' Nodes)
    nodeFocusRequested = Signal(str)  # show and select this node (the Browser's double tap)
    userDataFocusRequested = Signal(str)  # the User Data tab on this input's control
    nodeEdgesChanged = Signal()     # a build gave the Fillet / Chamfer nodes' edge numbers
    # Ask Claude (assistant.py): busy on / off, an answer, a failure, an
    # install line. From a worker thread: queued to the UI thread.
    assistantBusy = Signal(bool)
    assistantAnswered = Signal(object)  # assistant.Answer
    assistantFailed = Signal(str)
    assistantLine = Signal(str)
    chatChanged = Signal()          # a line added to (or the chat cleared in) the Claude tab


class CadKernelPlugin(Plugin):
    """Owns the kernel session (one worker process per plugin run: the
    Design view and tools are re-created on a theme change, the warm
    worker stays) and the install."""

    def __init__(self, context):
        super().__init__(context)
        self.events = _Events()
        self.session = CadSession(kernel=CadKernel())
        self.installing = False
        # The last model's face table (for picking a sketch face) and size.
        self.faces = []
        # Each edge's middle point (N, 3), in the order of the model's
        # lines: what Fillet / Chamfer store of the edges picked.
        self.edge_mids = None
        # Each edge's faces, tangent chain and body (lists in the same
        # order, or None): Fillet / Chamfer's selection modes.
        self.edge_faces = None
        self.edge_chains = None
        self.edge_bodies = None
        # The part's bodies (names, in the order they were made) as the
        # last build gave them: the Browser's Bodies.
        self.bodies = []
        # Each node-made Fillet / Chamfer's input edges (their middles,
        # numbered from 1): _node_edges, for the view's Numbers.
        self.node_edges = {}
        self._bounds = None
        self.session.built.connect(self._on_built)
        self.session.failed.connect(self._on_failed)
        self.session.stopped.connect(self._on_stopped)
        # The part's steps and the marker (history.py). Before the tools and
        # the views: each design change reaches it first.
        self.history = History(self)
        self.sketcher = Sketcher(self)
        # The 3D view (left column) and the Model / Sketch toolbar its
        # bottom shows (made by the right column's panel; place_toolbar).
        self._design_view = None
        self._toolbar = None
        self._panel = None              # the right column's (CadModelPanel)
        # A preview: the design's 3D features with the one being set up
        # (Extrude, Fillet, Chamfer, before OK), or None. Built and shown,
        # never saved: OK writes the design, Cancel drops it.
        self._draft = None
        self.edge_tool = EdgeTool(self)
        self.extrude_tool = ExtrudeTool(self)
        self.plane_tool = PlaneTool(self)
        # The Nodes view (experimental, node_view.py) in place of the 3D
        # view: off until the corner tools' Nodes button turns it on.
        self.nodes_shown = False
        # Ask Claude: the conversation lasts while the plugin runs (the
        # bar is made again on a theme change); one question at a time.
        self._conversation = None
        self._code_chat = None          # claude_code.CodeChat (Claude Code backend)
        self.assistant_busy = False
        self.chat_log = []
        self.events.assistantAnswered.connect(self._on_claude_answer)
        self.events.assistantLine.connect(self._on_claude_line)
        self.events.assistantFailed.connect(self._on_claude_failed)
        # The last 3D build's outcome, in words (the Claude Code link
        # reports it: a fillet too big shows only in the build).
        self.last_build_message = ""
        # Claude Code link (design_link.py): Claude Code on this computer
        # reads and sets the part's node graph through a private socket.
        self.link = None
        # LYEMNA_DESIGN_LINK=0: no link (the tests make many plugins, and
        # must never touch a running controller's socket).
        try:
            if os.environ.get("LYEMNA_DESIGN_LINK", "1") == "0":
                raise ImportError("off (LYEMNA_DESIGN_LINK=0)")
            from .design_link import DesignLink  # noqa: PLC0415

            self.link = DesignLink(self)
            if not self.link.start():
                context.logger.warning("Claude Code link not started: %s", self.link.error)
                self.link = None
        except ImportError as exc:      # off, or no QtNetwork in this PySide build
            context.logger.info("Claude Code link not started: %s", exc)

    def _on_failed(self, message, tag):
        if tag != "export":
            self.last_build_message = f"3D build failed: {message}"
        self.context.logger.warning("%s failed: %s", "STEP export" if tag == "export" else "3D build", message)

    def _on_stopped(self, message, _tag):
        # The worker itself failed (crash, hang, memory): Problems tab and
        # the log, so it can be found after the fact; the next build starts
        # a new worker.
        self.context.logger.error("CAD kernel worker: %s", message)
        self.context.report_problem(message)

    def _on_built(self, result):
        took = result.round_trip_s or 0.0
        if took >= SLOW_BUILD_S:
            t = result.timings
            self.context.log(
                f"slow 3D build: {took:.1f} s (model {t.get('build_s', 0):.1f} s, mesh {t.get('mesh_s', 0):.1f} s, "
                f"STEP {t.get('step_s', 0):.1f} s), {len(result.triangles) if result.triangles is not None else 0} "
                f"triangles, kernel {result.memory_mb or 0:.0f} MB")
        if result.tag != "draft" and result.points is not None:
            self.last_build_message = f"3D built: {len(_body_names(result.reply))} body(ies), {took:.1f} s"
        if result.tag == "draft":
            # A preview: the saved part's faces and edges stay the ones to
            # pick (a fillet's edges keep their numbers while it previews).
            return
        if result.points is not None:
            self.bodies = _body_names(result.reply)
            self.faces = list(result.faces)
            self.edge_mids = result.edge_mids
            self.edge_faces = getattr(result, "edge_faces", None)
            self.edge_chains = getattr(result, "edge_chains", None)
            bodies = getattr(result, "edge_bodies", None)
            self.edge_bodies = [int(b) for b in bodies] if bodies is not None else None
            self.edge_tool.model_rebuilt()
            self.node_edges = _node_edges(result.reply)
            self.events.nodeEdgesChanged.emit()
            self._bounds = ((result.points.min(axis=0), result.points.max(axis=0)) if len(result.points)
                            else None)

    def part_size(self):
        """The part's largest size (mm), for the sketch grid and view."""
        if self._bounds is None:
            design = self.context.design.current() or {}
            if design.get("base3d", "design") == "empty":
                return 100.0
            plate = design.get("plate", {"width": 200.0, "depth": 100.0})
            return float(max(plate["width"], plate["depth"]))
        low, high = self._bounds
        return float(max(high - low))

    def design_ready(self):
        """Is there 3D to show? On Linux only with the engine installed;
        on Windows the 3D view itself has Install Kernel."""
        return kernel_setup.USER_INSTALL or self.session.available()

    def create_design_view(self, parent):
        view = CadDesignView(self, parent)
        self.sketcher.attach_view(view.view)
        self.edge_tool.attach_view(view.view)
        self._design_view = view
        if self._toolbar is not None and shiboken6.isValid(self._toolbar):
            view.set_toolbar(self._toolbar)
        return view

    def design_view(self):
        """The 3D view (CadView) while it exists, else None."""
        view = self._design_view
        return view.view if view is not None and shiboken6.isValid(view) else None

    def place_toolbar(self, toolbar):
        """The panel's toolbar, at the bottom of the 3D view (now, or when
        the view is made)."""
        self._toolbar = toolbar
        view = self._design_view
        if view is not None and shiboken6.isValid(view):
            view.set_toolbar(toolbar)

    def create_design_tools(self, parent):
        return CadDesignTools(self, parent)

    def create_design_panel(self, parent):
        self._panel = CadModelPanel(self, parent)
        return self._panel

    def edit_feature(self, index):
        """Feature `index`'s values in the floating panel (the History bar's
        double tap; the Browser's goes to the panel itself)."""
        if self._panel is not None and shiboken6.isValid(self._panel):
            self._panel.edit_feature(index)

    def read_cam_step(self, path):
        """ncCam ("cam" permission): the STEP file at `path` read by the
        kernel - exact surfaces, B-splines included, meshed for machining
        (worker.cam_mesh). Blocking, on ncCam's worker thread; the kernel's
        lock keeps it from mixing with a design build. None while the
        kernel isn't installed: ncCam reads the file itself then."""
        if not self.session.available():
            return None
        return self.session.kernel.request("read_step", path=str(Path(path).resolve()))

    def deactivate(self):
        self.history.pause()
        if self.link is not None:
            self.link.stop()
            self.link = None
        self.session.shutdown()

    def nodes_widget(self):
        """The Nodes view (NodesEditor) while it exists, else None."""
        view = self._design_view
        if view is None or not shiboken6.isValid(view):
            return None
        nodes = getattr(view, "_nodes", None)
        return nodes if nodes is not None and shiboken6.isValid(nodes) else None

    # -- install ------------------------------------------------------------

    def install(self):
        if self.installing or not kernel_setup.USER_INSTALL:
            return
        self.installing = True
        self.events.kernelChanged.emit()

        def run():
            error = ""
            self.context.log("installing the CAD kernel")
            try:
                kernel_setup.install(self.events.installLine.emit)
            except Exception as exc:  # noqa: BLE001 - shown to the operator
                error = str(exc) or type(exc).__name__
                self.context.logger.error("CAD kernel install failed: %s", error)
            else:
                self.context.log("CAD kernel installed")
            # Signals cross back to the UI thread.
            self.events.message.emit(f"The CAD kernel could not be installed: {error}" if error
                              else "The CAD kernel is installed.", bool(error))
            self._finish_install()

        threading.Thread(target=run, daemon=True, name="cad-kernel-install").start()

    # -- Ask Claude (assistant.py) ----------------------------------------------

    def _assistant_folder(self):
        folder = self.context.data_folder
        if not folder:
            raise RuntimeError("This plugin has no data folder.")
        return folder

    def claude_backend(self):
        """"code": the operator's own Claude Code (logged in with their
        Claude plan, no API key), when it is on this computer and the
        Claude Code link runs; else "api" (an API key).
        LYEMNA_CLAUDE_BACKEND=api forces the key."""
        from . import claude_code  # noqa: PLC0415

        if os.environ.get("LYEMNA_CLAUDE_BACKEND") == "api":
            return "api"
        return "code" if claude_code.find_cli() and self.link is not None else "api"

    def claude_ready(self):
        """True when the Claude SDK is installed in the data folder."""
        from . import assistant  # noqa: PLC0415

        try:
            return assistant.sdk_installed(self._assistant_folder())
        except RuntimeError:
            return False

    def claude_has_key(self):
        """A saved key, or the SDK's environment key: no need to ask."""
        from . import assistant  # noqa: PLC0415

        if os.environ.get("ANTHROPIC_API_KEY"):
            return True
        try:
            return assistant.load_key(self._assistant_folder()) is not None
        except (assistant.AssistantError, RuntimeError):
            return False

    def save_claude_key(self, key):
        """Save (or with "" forget) the operator's API key; ValueError."""
        from . import assistant  # noqa: PLC0415

        if key:
            assistant.save_key(self._assistant_folder(), key)
            self.context.log("Claude API key saved")
        else:
            assistant.forget_key(self._assistant_folder())

    def new_claude_chat(self):
        """Forget the conversation and its lines (the part stays)."""
        if self.assistant_busy:
            return
        if self._conversation is not None:
            self._conversation.clear()
        if self._code_chat is not None:
            self._code_chat.clear()
        self.chat_log = []
        self.events.chatChanged.emit()

    def chat_note(self, who, text):
        """A line in the Claude tab: who is "you", "claude", "note" or
        "error". Kept on the plugin (the tab is made again on a theme
        change); the oldest go past MAX_CHAT_LINES."""
        self.chat_log.append({"who": who, "text": str(text)[:4000]})
        del self.chat_log[:-MAX_CHAT_LINES]
        self.events.chatChanged.emit()

    def _run_assistant(self, name, work):
        """`work()` on a worker thread, Busy around it; a failure's text
        goes to assistantFailed."""
        if self.assistant_busy:
            return
        self.assistant_busy = True
        self.events.assistantBusy.emit(True)

        def run():
            from . import assistant  # noqa: PLC0415

            try:
                work()
            except (assistant.AssistantError, RuntimeError, ValueError, OSError) as exc:
                self.context.logger.warning("Ask Claude: %s", exc)
                self.events.assistantFailed.emit(str(exc) or type(exc).__name__)
            finally:
                self.assistant_busy = False
                self.events.assistantBusy.emit(False)

        threading.Thread(target=run, daemon=True, name=name).start()

    def install_claude(self):
        """Install the pinned Claude SDK in the data folder (background)."""
        from . import assistant  # noqa: PLC0415

        folder = self._assistant_folder()

        def work():
            self.context.log("installing the Claude SDK")
            # pip's lines go to the log, not the chat.
            assistant.install_sdk(folder, lambda line: self.context.logger.debug("pip: %s", line))
            self.context.log("Claude SDK installed")
            self.events.assistantLine.emit("The Claude software is installed: ask away.")
        self.chat_note("note", "Installing the Claude software (about 50 MB)…")
        self._run_assistant("claude-sdk-install", work)

    def ask_claude(self, text):
        """Send `text` with the part's graph to Claude (a worker thread);
        the answer goes into the part on the UI thread (_on_claude_answer).
        ValueError (shown to the operator) when it can't be asked now."""
        from . import assistant  # noqa: PLC0415
        from .node_view import hand_made, load_graph  # noqa: PLC0415

        text = assistant.clean_request(text)
        model3d = list((self.context.design.current() or {}).get("model3d") or [])
        if hand_made(model3d):
            raise ValueError("This part was made with the 3D tools: Claude builds parts with nodes. Start a "
                             "new design (New, on the 2D page) first.")
        if self.claude_backend() == "code":
            self._ask_claude_code(text)
            return
        try:
            doc, _positions = load_graph(model3d)
        except assistant.dn.NodeError:
            doc = assistant.dn.DesignNodes()
        if self._conversation is None:
            self._conversation = assistant.Conversation(assistant.worker_call(self._assistant_folder()))
        conversation = self._conversation
        self.chat_note("you", text)

        def work():
            answer = conversation.ask(text, doc, self.events.assistantLine.emit)
            self.context.log(f"Ask Claude: {answer.tries} graph(s), {'applied' if answer.doc else 'no change'}"
                             f" ({answer.model})")
            self.events.assistantAnswered.emit(answer)
        self._run_assistant("claude-ask", work)

    def _ask_claude_code(self, text):
        """Through Claude Code: it sets the graph itself over the link (on
        this, the UI thread, while the run waits on its worker thread)."""
        from . import assistant, claude_code  # noqa: PLC0415

        cli = claude_code.find_cli()
        if self._code_chat is None or self._code_chat.cli != cli:
            self._code_chat = claude_code.CodeChat(cli, self._assistant_folder())
        chat = self._code_chat
        self.chat_note("you", text)

        def work():
            said = chat.ask(text, self.events.assistantLine.emit)
            self.context.log("Claude tab: Claude Code answered")
            self.events.assistantAnswered.emit(assistant.Answer(None, said, "Claude Code", 0))
        self._run_assistant("claude-code-ask", work)

    def _on_claude_answer(self, answer):
        if answer.text:
            self.chat_note("claude", answer.text)
        if answer.doc is None:
            return
        from .design_link import apply_graph  # noqa: PLC0415

        try:
            nodes, features, problem = apply_graph(self, answer.doc)
        except (ValueError, RuntimeError) as exc:      # NodeError, or the design refused it
            self.chat_note("error", f"The part wasn't changed: {exc}")
            return
        text = f"Part updated: {nodes} nodes, {features} feature{'s' if features != 1 else ''} (Undo takes it back)."
        self.chat_note("error" if problem else "note", f"{text} {problem}".strip())

    def _on_claude_line(self, text):
        if text:
            self.chat_note("note", text)

    def _on_claude_failed(self, text):
        self.chat_note("error", text)

    def _finish_install(self):
        self.installing = False
        self.events.kernelChanged.emit()

    # -- building -------------------------------------------------------------

    def show_nodes(self, on):
        """The Nodes view (the part as a node graph) or the 3D view."""
        on = bool(on)
        if on != self.nodes_shown:
            if on:
                self.history.to_end()       # the graph shows the whole part it makes
            self.nodes_shown = on
            self.events.nodesShown.emit(on)

    def show_user_data(self, pin):
        """The User Data tab, on input `pin`'s control (a double tap on its
        mark in the Nodes view)."""
        self.events.userDataFocusRequested.emit(str(pin))

    def focus_node(self, name):
        """The Nodes view on, node `name` shown and selected in it."""
        self.show_nodes(True)
        self.events.nodeFocusRequested.emit(str(name))

    def set_node_eye(self, node, shown):
        """A node's eye from outside the Nodes view (the Browser's eye on
        what it made): one graph edit, one Undo step."""
        from .node_view import edit_graph  # noqa: PLC0415

        def change(doc, _controls):
            doc.set_eye(node, shown)
        return edit_graph(self, change)

    def graph_node(self, index):
        """The node that made 3D feature `index`, or None (a feature added
        with the 3D tools, or a part without a graph)."""
        from .node_view import node_for_feature  # noqa: PLC0415

        model3d = list((self.context.design.current() or {}).get("model3d") or [])
        return node_for_feature(model3d, index) if 0 <= index < len(model3d) else None

    def sketch_node(self, index):
        """The Sketch node feature `index`'s sketch starts from, or None."""
        node = self.graph_node(index)
        if node is None:
            return None
        from .node_view import load_graph, sketch_node_for  # noqa: PLC0415
        from . import design_nodes as dn  # noqa: PLC0415

        try:
            doc, _positions = load_graph((self.context.design.current() or {}).get("model3d"))
        except dn.NodeError:
            return node
        return sketch_node_for(doc, node)

    def has_graph(self):
        """True when the part is made with nodes (the graph owns it: the
        3D tools are off for it)."""
        from .node_view import graph_entry  # noqa: PLC0415

        design = self.context.design.current() or {}
        return graph_entry(design.get("model3d")) is not None

    def graph_feature(self, index):
        """True when 3D feature `index` is the node graph's (it changes only
        with nodes; the features the 3D tools add after it don't)."""
        from .node_view import from_graph  # noqa: PLC0415

        model3d = list((self.context.design.current() or {}).get("model3d") or [])
        return 0 <= index < len(model3d) and from_graph(model3d, index)

    # -- undo / redo ---------------------------------------------------------------

    def can_undo(self):
        """While sketching, the sketch's own history (Sketcher.undo); else
        the Design page's (each 3D feature added, changed or deleted)."""
        if self.sketcher.state == "sketching":
            return self.sketcher.can_undo()
        return self.context.design.history()[0]

    def can_redo(self):
        if self.sketcher.state == "sketching":
            return self.sketcher.can_redo()
        return self.context.design.history()[1]

    def undo(self):
        if self.sketcher.state == "sketching":
            self.sketcher.undo()
        elif self.can_undo():
            self.context.design.undo()

    def redo(self):
        if self.sketcher.state == "sketching":
            self.sketcher.redo()
        elif self.can_redo():
            self.context.design.redo()

    def set_draft(self, model3d):
        """Preview these 3D features (a list), or stop previewing (None)."""
        draft = None if model3d is None else [dict(f) for f in model3d]
        if draft == self._draft:
            return
        self._draft = draft
        self.events.draftChanged.emit()

    def draft(self):
        return self._draft

    def build(self, step_path=None):
        """Build the designer's current design (and write a STEP file), or
        the preview while one is set (never for a STEP file: that is the
        saved part)."""
        if not self.session.available():
            return False
        design = self.context.design.current()
        if design is None:
            return False
        history = getattr(self, "history", None)
        if step_path is None and self._draft is not None:
            draft = self._draft
            if history is not None:
                draft = history.built_draft(list(design.get("model3d") or []), draft)
            self.session.request_build(dict(design, model3d=draft), name=design.get("name", "part"),
                                       tag="draft")
            return True
        if step_path is None and history is not None and history.rolled_back():
            # Up to the History marker. A STEP file is always the whole part.
            design = dict(design, model3d=history.built(list(design.get("model3d") or [])))
        self.session.request_build(design, step_path=step_path, name=design.get("name", "part"),
                                   tag="export" if step_path else "preview")
        return True


class CadDesignView(QWidget):
    """The Design section's 3D view (left column)."""

    # The node graph in the whole window (its Full screen button): the app
    # hides the top bar, the sidebar and the pages, as for the machine 3D
    # view's fullscreen; the 3D view above the graph hides here.
    fullscreenToggled = Signal(bool)

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        self._active = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self._layout = layout
        self.view = CadView(self)
        # The 3D view on top; while the Nodes view is on (plugin.show_nodes)
        # the graph sits under it in the toolbar's place, so each edit's
        # part shows above the graph. A splitter: drag the bar between them.
        # The Nodes view is made the first time it is shown.
        self._split = QSplitter(Qt.Vertical)
        self._split.setChildrenCollapsible(False)
        self._split.setHandleWidth(10)
        self._split.setStyleSheet(
            f"QSplitter::handle:vertical {{ background: {BORDER}; margin: 3px 120px; border-radius: 2px; }}")
        self._split.addWidget(self.view)
        self._nodes = None
        layout.addWidget(self._split, stretch=1)
        # The part's steps under the view (not over it: the bottom corners
        # are the gizmo's and the status line's).
        self.history_bar = HistoryBar(plugin, self)
        layout.addWidget(self.history_bar)
        # The sketch's options / the selection, floating over the view.
        self.panel = ViewPanel(plugin, self.view)
        self.view.add_overlay(self.panel)
        # Esc cancels the shape being drawn (only while this 3D view shows).
        self._escape = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._escape.setContext(Qt.WindowShortcut)
        self._escape.activated.connect(plugin.sketcher.escape)
        # Undo / Redo (the sketch's while sketching, else the design's):
        # only while this 3D view shows; a text field keeps its own.
        self._history_keys = []
        # Fixed keys, not QKeySequence.Undo / Redo: those are the same keys
        # on some systems, and two shortcuts on one key fire neither.
        for keys, slot in (("Ctrl+Z", plugin.undo), ("Ctrl+Y", plugin.redo), ("Ctrl+Shift+Z", plugin.redo)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.WindowShortcut)
            shortcut.activated.connect(slot)
            self._history_keys.append(shortcut)
        # The Model / Sketch toolbar (set_toolbar): under the view, or above
        # it (Settings > Design > Viewport > Toolbar, followed at once).
        self._toolbar_box = QVBoxLayout()
        self._toolbar_box.setContentsMargins(0, 0, 0, 0)
        self._toolbar_top = design_view_config.load()["toolbar_place"] == "top"
        if self._toolbar_top:
            layout.insertLayout(0, self._toolbar_box)
        else:
            layout.addLayout(self._toolbar_box)
        design_view_config.add_listener(self._on_design_view)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_REBUILD_MS)
        self._timer.timeout.connect(self._build)
        plugin.context.design.designChanged.connect(self._on_design_changed)
        plugin.session.built.connect(self._on_built)
        plugin.session.failed.connect(self._on_failed)
        plugin.events.kernelChanged.connect(self._refresh_hint)
        plugin.events.installLine.connect(self._on_install_line)
        plugin.events.message.connect(self._on_message)
        plugin.events.draftChanged.connect(self._on_draft_changed)
        plugin.history.changed.connect(self._on_history)
        plugin.events.nodesShown.connect(self._on_nodes_shown)
        plugin.events.nodeFocusRequested.connect(self._on_node_focus)
        # The saved part's last result: shown again when a preview fails.
        self._saved = None
        self._refresh_hint()
        self._on_nodes_shown(plugin.nodes_shown)

    def _on_nodes_shown(self, on):
        if on and self._nodes is None:
            from .node_view import NodesEditor  # noqa: PLC0415

            self._nodes = NodesEditor(self._plugin)
            self._nodes.setMinimumHeight(_NODES_MIN_HEIGHT)
            self._nodes.fullscreenToggled.connect(self._on_nodes_fullscreen)
            self._split.addWidget(self._nodes)
            # The graph a little taller than the 3D view (it holds the work).
            total = max(2 * _NODES_MIN_HEIGHT, self._split.height())
            self._split.setSizes([total * 45 // 100, total - total * 45 // 100])
        if self._nodes is not None:
            if not on and self._nodes.is_fullscreen():
                self._nodes.set_fullscreen(False)     # Quit Nodes: the usual layout back
            self._nodes.setVisible(on)
            if not on:
                self._draw_part_sketches()
        # The graph has its own order: no History bar under it.
        self.history_bar.setVisible(not on)
        # The Model / Sketch toolbar's place is the graph's while it shows.
        for i in range(self._toolbar_box.count()):
            widget = self._toolbar_box.itemAt(i).widget()
            if widget is not None:
                widget.setVisible(not on)

    def _on_nodes_fullscreen(self, on):
        """The graph alone in the window, or the 3D view above it again."""
        self.view.setVisible(not on)
        self.fullscreenToggled.emit(bool(on))

    def _on_node_focus(self, name):
        self._on_nodes_shown(True)
        self._nodes.focus_node(name)

    def _on_design_view(self, values):
        """Settings saved: the toolbar moved above or under the view. Only
        the layout item moves; the toolbar isn't built again. The toolbar
        keeps the theme's colours (not the Panel Colour)."""
        top = design_view_config.clean(values)["toolbar_place"] == "top"
        if top == self._toolbar_top:
            return
        self._toolbar_top = top
        self._layout.removeItem(self._toolbar_box)
        if top:
            self._layout.insertLayout(0, self._toolbar_box)
        else:
            self._layout.addLayout(self._toolbar_box)

    def toolbar_on_top(self):
        return self._toolbar_top

    def set_toolbar(self, toolbar):
        while self._toolbar_box.count():
            old = self._toolbar_box.takeAt(0).widget()
            if old is not None and old is not toolbar:
                old.setParent(None)
        self._toolbar_box.addWidget(toolbar)
        toolbar.setVisible(not self._plugin.nodes_shown)

    # The top bar's Undo / Redo while this view shows (the app's
    # ProjectController): the same steps as Ctrl+Z / Ctrl+Y here.
    def undo(self):
        self._plugin.undo()

    def redo(self):
        self._plugin.redo()

    def can_undo(self):
        return self._plugin.can_undo()

    def can_redo(self):
        return self._plugin.can_redo()

    # The top bar's File menu (the app's ProjectController asks when it
    # opens): Export STEP…, once the kernel is there.
    def file_actions(self):
        session = self._plugin.session
        if not session.available():
            return []
        return [("Export STEP…", self._export_step, not session.busy())]

    def _export_step(self, *_args):
        export_step(self._plugin, self)

    def set_active(self, active):
        """Shown (3D) or hidden (2D): builds only while shown."""
        self._active = bool(active)
        if self._active:
            self._build()
            if not self._plugin.session.available():
                # The 3D view is up now: say again why there is no solid.
                self._refresh_hint()
        else:
            self._timer.stop()
            self._plugin.history.pause()

    def shutdown(self):
        self._timer.stop()
        self._plugin.history.pause()
        self._plugin.sketcher.detach_view(self.view)
        self._plugin.edge_tool.detach_view(self.view)
        self.view.shutdown()

    def _refresh_hint(self):
        if self._plugin.session.available():
            self.view.set_hint("Building the 3D model…")
            if self._active:
                self._build()
        elif not self._plugin.installing:
            self.view.set_hint(_INSTALL_TEXT if kernel_setup.USER_INSTALL else _SYSTEM_INSTALL_TEXT,
                               warning=True)

    def _on_install_line(self, text):
        self.view.set_hint(f"Installing the CAD kernel…\n{text}")

    def _on_message(self, text, error):
        if self._active or error:
            self.view.set_status(text)

    def _on_design_changed(self, _design):
        if self._active:
            self._timer.start(_REBUILD_MS)
        if self._nodes is None or not self._nodes.isVisible():
            self._draw_part_sketches()

    def _draw_part_sketches(self):
        """The node sketches whose eye is on (the Nodes view draws them
        itself while it shows)."""
        from .node_view import draw_part_sketches  # noqa: PLC0415

        draw_part_sketches(self._plugin, self.view)

    def _on_history(self, rebuild):
        if rebuild and self._active:
            self._timer.start(_HISTORY_MS)

    def _on_draft_changed(self):
        # A preview's values changed (or it ended): build it (or the saved
        # part) after the same pause as a design change.
        if self._active:
            self._timer.start(_REBUILD_MS)

    def _build(self):
        design = self._plugin.context.design.current()
        if design is not None:
            plate = design["plate"]
            self.view.set_plate(plate["width"], plate["depth"], plate["thickness"])
            self.view.set_scene(design.get("base3d", "design") == "empty")
        self._plugin.build()

    def _on_built(self, result):
        if result.points is None:
            return
        if result.tag == "draft":
            if self._plugin.draft() is None:
                return  # the preview ended while it was building
            self.view.show_draft(result.points, result.triangles, result.lines)
            volume = f" · {result.volume / 1000:.1f} cm³" if result.volume is not None else ""
            self.view.set_status(f"Preview (not saved until OK){volume}")
            return
        self._saved = result
        # Faces and bodies first: show_model leaves out the bodies hidden in
        # the Browser.
        self.view.set_face_ids(result.face_ids)
        self.view.set_bodies(result.face_bodies, result.edge_bodies)
        self.view.show_model(result.points, result.triangles, result.lines)
        history = self._plugin.history
        if history.rolled_back():
            self.view.set_status(f"History: step {history.position()} of {len(history.steps())}. New features go "
                                 "in here; Export STEP writes the whole part.")
            return
        if result.reply.get("empty"):
            self.view.set_status("Empty part: New Sketch, pick a plane, draw, then Extrude (Join).")
            return
        info = self._plugin.session.info()
        t = result.timings
        parts = [f"OpenCASCADE {info.get('version', '')}".strip(),
                 f"model {t.get('build_s', 0):.2f} s", f"mesh {t.get('mesh_s', 0):.2f} s"]
        if "step_s" in t:
            parts.append(f"STEP {t['step_s']:.2f} s")
        parts.append(f"{len(result.triangles):,} triangles")
        if result.volume is not None:
            parts.append(f"{result.volume / 1000:.1f} cm³")
        if result.memory_mb:
            parts.append(f"kernel {result.memory_mb:.0f} MB")
        if info.get("load_s") is not None:
            parts.append(f"start {info['load_s']:.1f} s")
        self.view.set_status(" · ".join(parts))

    def _on_failed(self, message, tag):
        if tag == "preview":
            self.view.set_status(f"3D model: {message}")
        elif tag == "draft" and self._plugin.draft() is not None:
            # The values can't be made (a fillet too large…): the saved part
            # again, and why, until they change.
            saved = self._saved
            if saved is not None:
                self.view.show_draft(saved.points, saved.triangles, saved.lines)
            self.view.set_status(f"Preview: {message}")


def export_step(plugin, parent):
    """Ask a file name in step_files and write the part there as STEP (the
    build's result: CadDesignTools' dialogs)."""
    from cnc_ui.widgets.message_dialog import ask_confirm, ask_text, show_error  # noqa: PLC0415

    design = plugin.context.design.current()
    if design is None:
        show_error(parent, "Export STEP", "There is no part to export yet.")
        return
    name = ask_text(parent, "Export STEP", "File name in step_files (.step is added):",
                    design.get("name", "part"), "Export")
    if name is None:
        return
    try:
        path = plugin.context.design.step_path(name)
    except ValueError as exc:
        show_error(parent, "Export STEP", str(exc))
        return
    if path.exists() and not ask_confirm(
        parent, "Export STEP", f"“{path.name}” already exists. Replace it?",
        confirm="Replace", cancel="Cancel", destructive=True,
    ):
        return
    plugin.build(step_path=str(path))


class CadDesignTools(QWidget):
    """Install Kernel, in the Design view's top-right corner next to
    2D | 3D, and the dialogs of an export (File › Export STEP… in the top
    bar, CadDesignView.file_actions) and of the kernel's messages. Nodes
    is in the 3D toolbar's Sketch group (ribbon.py)."""

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._install = self._button("Install Kernel", self._ask_install, PLAY_BUTTON_STYLE)
        self._install.setToolTip("Download the CAD kernel (OpenCASCADE) for the 3D model and STEP export")
        row.addWidget(self._install)
        # Shown on the 2D designer (design_ready is False there).
        self._add_3d = self._button("Add 3D…", self._explain_3d)
        self._add_3d.setToolTip("How to get 3D design and STEP export")
        row.addWidget(self._add_3d)
        plugin.events.kernelChanged.connect(self._refresh)
        plugin.session.busyChanged.connect(self._on_busy)
        plugin.session.built.connect(self._on_built)
        plugin.session.failed.connect(self._on_failed)
        plugin.session.stopped.connect(self._on_stopped)
        plugin.events.message.connect(self._on_message)
        self._refresh()
        # Over the view too: in the Panel Colour (Settings > Design > Viewport).
        self._look = look_colors(design_view_config.load()["panel_look"])
        apply_look(self, self._look)
        design_view_config.add_listener(self._on_design_view)

    def _on_design_view(self, values):
        self._look = look_colors(design_view_config.clean(values)["panel_look"])
        apply_look(self, self._look)

    @staticmethod
    def _button(text, slot, style=BUTTON_STYLE):
        button = QPushButton(text)
        button.setFixedHeight(36)
        button.setStyleSheet(style + _PAD)
        button.clicked.connect(slot)
        return button

    def _refresh(self):
        available = self._plugin.session.available()
        self._install.setVisible(not available and kernel_setup.USER_INSTALL)
        self._add_3d.setVisible(not self._plugin.design_ready())
        self._install.setEnabled(not self._plugin.installing)
        self._install.setText("Installing…" if self._plugin.installing else "Install Kernel")

    def _on_busy(self, _busy):
        self._refresh()

    def _explain_3d(self):
        from cnc_ui.widgets.message_dialog import show_info  # noqa: PLC0415

        show_info(self, "3D Design", _ADD_3D_TEXT)

    def _ask_install(self):
        from cnc_ui.widgets.message_dialog import ask_confirm  # noqa: PLC0415

        if ask_confirm(
            self, "Install CAD Kernel",
            "Download and install the CAD kernel (OpenCASCADE, about 1 GB on disk) into the CAD "
            "Kernel plugin's folder? Every package is checked against its pinned hash.\n\n"
            "It takes several minutes of network and disk work. It runs at low priority, but "
            "it is best done while no program is running on the machine.",
            confirm="Install", cancel="Cancel",
        ):
            self._plugin.install()

    def _on_message(self, text, error):
        if error:
            from cnc_ui.widgets.message_dialog import show_error  # noqa: PLC0415

            self._plugin.context.report_problem(text)
            show_error(self, "CAD Kernel", text)

    def _on_built(self, result):
        if result.step:
            from cnc_ui.widgets.message_dialog import show_info  # noqa: PLC0415

            show_info(self, "Export STEP", f"Saved step_files/{Path(result.step).name} "
                      f"({(result.step_bytes or 0) / 1024:.0f} KB). ncCam can open it.")

    def _on_failed(self, message, tag):
        if tag == "export":
            from cnc_ui.widgets.message_dialog import show_error  # noqa: PLC0415

            show_error(self, "Export STEP", message)

    def _on_stopped(self, message, tag):
        # An export already got its dialog (_on_failed). A preview's stop
        # gets one only while the 3D view is on screen: nobody should be
        # interrupted elsewhere (e.g. on the Machine page during a job) by
        # a part they aren't looking at; Problems has it either way.
        if tag == "export" or not self.isVisible():
            return
        from cnc_ui.widgets.message_dialog import show_error  # noqa: PLC0415

        show_error(self, "CAD Kernel", message)


def create_plugin(context):
    return CadKernelPlugin(context)

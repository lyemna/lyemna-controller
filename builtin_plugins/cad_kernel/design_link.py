# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Claude Code link: the running controller's part, for Claude Code.

Claude Code (the operator's own, on the same computer, with its own
subscription) starts mcp_server.py, which connects here. Claude then
reads the node catalog and the part's graph, sends a new graph, looks at
the 3D view and Undoes, as the operator would in the Nodes view. The app
calls no API and holds no key.

Transport: a QLocalServer (a Unix socket in $XDG_RUNTIME_DIR, a named
pipe on Windows), for this user only (UserAccessOption; the runtime
folder is 0700 too). No TCP port: nothing on the network can reach it.
One JSON object per line each way: {"op": ..., ...} → {"ok": true, ...}
or {"ok": false, "error": ...}.

What it may do, on purpose, is only what the Nodes view does: the part's
graph and the 3D picture. Never the machine, files or G-code.
"""

import base64
import json
import os
import sys
import tempfile
from pathlib import Path

import shiboken6

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from . import assistant
from . import design_nodes as dn

PROTOCOL = 1
MAX_LINE_BYTES = 2 * 1024 * 1024
MAX_SHOT_PX = 1600              # a screenshot's longest side


def server_name():
    """Where the link listens: a socket path (Linux) or a pipe name
    (Windows); mcp_server.py works out the same."""
    if sys.platform == "win32":
        return f"lyemna-design-{os.environ.get('USERNAME', 'user')}"
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and Path(runtime).is_dir():
        return str(Path(runtime) / "lyemna-design.sock")
    return str(Path(tempfile.gettempdir()) / f"lyemna-design-{os.getuid()}.sock")


def apply_graph(plugin, doc):
    """Put graph `doc` in the part as the Nodes view would (one Undo
    step): the cards of the nodes kept stay where they were. Returns
    (nodes, features, compile error); NodeError on a part made with the
    3D tools."""
    from .node_view import graph_entry, hand_made, load_graph, load_user_data, part_model3d, split_part  # noqa: PLC0415

    model3d = list((plugin.context.design.current() or {}).get("model3d") or [])
    if hand_made(model3d):
        raise dn.NodeError("This part was made with the 3D tools: nodes can't change it. Start a new "
                           "design on the controller (New) first.")
    positions, controls = {}, []
    if graph_entry(model3d) is not None:
        old, positions = load_graph(model3d)
        controls = load_user_data(model3d, old)
    kept = {n: xy for n, xy in positions.items() if n in doc.types}
    previous, added = split_part(model3d)
    new, error = part_model3d(doc, kept if len(kept) * 2 >= len(doc.types) else {}, previous, added, controls)
    plugin.context.design.set_model3d(new)
    return len(doc.types), new[0]["count"], error


class DesignLink(QObject):
    """The listening end in the app; started with the plugin."""

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.UserAccessOption)
        self._server.newConnection.connect(self._on_connection)
        self._buffers = {}
        self.name = server_name()
        self.error = ""

    def start(self):
        # Another controller of this user already listens: leave it its
        # link (removing its socket would cut Claude Code off from it).
        probe = QLocalSocket()
        probe.connectToServer(self.name)
        if probe.waitForConnected(200):
            probe.disconnectFromServer()
            self.error = "another controller has the Claude Code link"
            return False
        # A socket left by a controller that crashed: remove it (only ours,
        # in our own runtime folder).
        QLocalServer.removeServer(self.name)
        if not self._server.listen(self.name):
            self.error = self._server.errorString()
            return False
        return True

    def stop(self):
        sockets, self._buffers = list(self._buffers), {}
        for socket in sockets:
            if shiboken6.isValid(socket):
                # Its slots first: abort() emits disconnected, and the
                # link may be going away with the plugin.
                socket.blockSignals(True)
                socket.abort()
                socket.deleteLater()
        self._server.close()

    def _on_connection(self):
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            self._buffers[socket] = b""
            socket.readyRead.connect(lambda s=socket: self._on_ready(s))
            socket.disconnected.connect(lambda s=socket: self._drop(s))

    def _drop(self, socket):
        self._buffers.pop(socket, None)
        if shiboken6.isValid(socket):
            socket.deleteLater()

    def _on_ready(self, socket):
        if socket not in self._buffers:
            return
        data = self._buffers[socket] + bytes(socket.readAll().data())
        while b"\n" in data:
            line, data = data.split(b"\n", 1)
            reply = self.handle(line)
            socket.write(json.dumps(reply).encode("utf-8") + b"\n")
            socket.flush()
        if len(data) > MAX_LINE_BYTES:
            socket.write(json.dumps({"ok": False, "error": "Request too big."}).encode() + b"\n")
            socket.disconnectFromServer()
            data = b""
        if socket in self._buffers:
            self._buffers[socket] = data

    # -- requests -----------------------------------------------------------------

    def handle(self, line):
        """One request line → its reply (a dict)."""
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or not isinstance(request.get("op"), str):
                raise ValueError
        except ValueError:
            return {"ok": False, "error": "Each line must be a JSON object with an op."}
        op = request["op"]
        handler = getattr(self, f"_op_{op}", None) if op.isidentifier() else None
        if handler is None:
            return {"ok": False, "error": f"No op {op!r}."}
        try:
            return dict(handler(request), ok=True)
        except (dn.NodeError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - one bad request must not stop the link
            self._plugin.context.logger.warning("design link %s: %s", op, exc)
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def _op_hello(self, _request):
        return {"protocol": PROTOCOL, "app": "Lyemna controller", "plugin": "cad_kernel"}

    def _op_catalog(self, _request):
        """The node types and the rules (the Ask Claude system prompt)."""
        return {"guide": assistant.system_prompt()}

    def _op_get_graph(self, _request):
        from .node_view import graph_entry, hand_made, load_graph  # noqa: PLC0415

        design = self._plugin.context.design.current() or {}
        model3d = list(design.get("model3d") or [])
        doc, _positions = load_graph(model3d)
        error = ""
        if doc.types:
            try:
                dn.compile_model3d(doc)
            except dn.NodeError as exc:
                error = str(exc)
        entry = graph_entry(model3d)
        return {"graph": doc.to_dict(), "hand_made": hand_made(model3d),
                "features": entry.get("count", 0) if entry else 0, "problem": error,
                "design_name": str(design.get("name", ""))[:100], "bodies": list(self._plugin.bodies)[:50],
                "last_build": self._plugin.last_build_message}

    def _op_set_graph(self, request):
        doc, _count = assistant.check_graph(request.get("graph"))
        nodes, features, error = apply_graph(self._plugin, doc)
        self._plugin.context.log(f"Claude Code link: graph set ({nodes} nodes)")
        return {"nodes": nodes, "features": features, "problem": error,
                "note": "Applied as one Undo step. The 3D build runs now: use screenshot or get_graph's "
                        "last_build to see the result."}

    def _op_undo(self, _request):
        self._plugin.context.design.undo()
        return {"note": "Undone (the Design page's Undo)."}

    def _op_redo(self, _request):
        self._plugin.context.design.redo()
        return {"note": "Redone."}

    def _op_screenshot(self, request):
        """The Design 3D view (or the Nodes view) as a PNG."""
        which = request.get("view", "3d")
        if which not in ("3d", "nodes"):
            raise ValueError("view is 3d or nodes.")
        widget = self._plugin.nodes_widget() if which == "nodes" else None
        if which == "3d":
            view = self._plugin.design_view()
            png = view.snapshot_png() if view is not None and hasattr(view, "snapshot_png") else None
            if not png:
                raise ValueError("The 3D view isn't open: open Design on the controller (3D).")
        else:
            if widget is None or not widget.isVisible():
                raise ValueError("The Nodes view isn't open: press Nodes in the Design 3D view.")
            image = widget.grab().toImage()
            if max(image.width(), image.height()) > MAX_SHOT_PX:
                image = image.scaled(MAX_SHOT_PX, MAX_SHOT_PX, aspectMode=1, mode=1)
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.WriteOnly)
            image.save(buffer, "PNG")
            png = bytes(data.data())
        return {"png_base64": base64.b64encode(png).decode("ascii")}

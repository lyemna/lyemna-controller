# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The CAD kernel for the UI: builds run on a background thread, results
come back as Qt signals on the UI thread.

One session per running plugin (the plugin object, not its page), so a
theme rebuild, which re-creates the page, keeps the kernel process and
its warm start. The plugin stops it in deactivate().

While a build runs, a newer request replaces any waiting one, so typing a
value or dragging through several edits builds only the latest design.
"""

import threading
import time

from PySide6.QtCore import QObject, Signal

from .client import (CadKernel, CadKernelError, decode_bodies, decode_edge_links, decode_edge_mids, decode_faces,
                     decode_mesh)


class CadResult:
    """A finished build: the mesh (numpy), the edges and the figures."""

    def __init__(self, reply, points, triangles, lines, request):
        self.reply = reply
        self.points = points
        self.triangles = triangles
        self.lines = lines
        self.tag = request.get("tag")
        self.step = reply.get("step")
        self.step_bytes = reply.get("step_bytes")
        self.volume = reply.get("volume_mm3")
        self.timings = dict(reply.get("timings") or {})
        self.memory_mb = reply.get("memory_mb")
        self.round_trip_s = request.get("round_trip_s")
        self.face_ids, self.faces = (decode_faces(reply, len(triangles)) if triangles is not None
                                     else (None, []))
        # Each line's middle point: what a fillet / chamfer keeps of an edge.
        self.edge_mids = decode_edge_mids(reply, len(lines)) if triangles is not None else None
        # Which body each face and each edge (line) is on: one body hidden
        # in the Browser hides just its triangles and lines.
        self.face_bodies, self.edge_bodies = (decode_bodies(reply, self.faces, len(lines))
                                              if triangles is not None else (None, None))
        # Each line's faces and tangent chain: Fillet / Chamfer's Face,
        # Tangent chain and Body selection modes.
        self.edge_faces, self.edge_chains = (decode_edge_links(reply, len(lines), len(self.faces))
                                             if triangles is not None else (None, None))


class CadSession(QObject):
    built = Signal(object)          # CadResult
    failed = Signal(str, object)    # message, the request's tag
    # The worker stopped, hung or couldn't start (CadKernelError.serious):
    # also sent with failed; the plugin logs it and lists it in Problems.
    stopped = Signal(str, object)   # message, the request's tag
    busyChanged = Signal(bool)

    def __init__(self, kernel=None, parent=None):
        super().__init__(parent)
        self.kernel = kernel or CadKernel()
        self._pending = None
        self._busy = False
        self._lock = threading.Lock()
        self._closed = False

    def available(self):
        return self.kernel.available()

    def busy(self):
        return self._busy

    def info(self):
        return dict(self.kernel.info)

    def request_build(self, design_dict, step_path=None, mesh=True, name="part", tag=None):
        """Build this design (a design.to_dict) in the background; `tag` comes
        back with the result, so the caller knows which request it was."""
        request = {"design": design_dict, "step": step_path, "mesh": mesh, "name": name, "tag": tag}
        with self._lock:
            if self._closed:
                return
            if self._busy:
                # A STEP export must not be dropped for a later preview.
                if self._pending is None or self._pending.get("step") is None or step_path is not None:
                    self._pending = request
                return
            self._busy = True
        self.busyChanged.emit(True)
        threading.Thread(target=self._run, args=(request,), daemon=True, name="cad-build").start()

    def _run(self, request):
        while request is not None:
            start = time.perf_counter()
            try:
                reply = self.kernel.build(request["design"], request["step"], request["mesh"], request["name"])
                points, triangles, lines = decode_mesh(reply) if request["mesh"] else (None, None, [])
                request["round_trip_s"] = time.perf_counter() - start
                self.built.emit(CadResult(reply, points, triangles, lines, request))
            except CadKernelError as exc:
                self.failed.emit(str(exc), request.get("tag"))
                if exc.serious:
                    self.stopped.emit(str(exc), request.get("tag"))
            with self._lock:
                request, self._pending = self._pending, None
                if request is None or self._closed:
                    self._busy = False
                    request = None
        self.busyChanged.emit(False)

    def shutdown(self):
        """Stop the kernel process (the app is closing)."""
        with self._lock:
            self._closed = True
            self._pending = None
        self.kernel.close()

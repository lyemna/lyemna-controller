# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The plugin's side of the CAD kernel: finds the kernel's Python, starts
worker.py in it as a separate process, and sends it requests. No Qt, so
it can be tested on its own (tests/test_cad_kernel_plugin.py).

Why a separate process: the kernel (OpenCASCADE through OCP) needs its own
VTK version, it takes ~2 s and a few hundred MB to load, and a crash in it
must never take down the controller. The process starts on the first
request (not with the app) and is stopped with the app.

The kernel's Python is, in order:
- the LYEMNA_CAD_PYTHON environment variable (an existing file);
- the machine's kernel, SYSTEM_KERNEL (/opt/lyemna/cad-kernel), installed
  once by the administrator (sudo tools/install_cad_kernel.py): the
  system Python runs the worker with that folder added to the worker's own
  import path only (--kernel-path), so the app keeps Debian's VTK. Used
  only when the folder is root-owned and nobody else can write to it, and
  was made for this Python version (kernel.json);
- venv in the plugin's data folder, plugins/.cad_kernel.data (Install
  Kernel makes it, kernel_setup.py; Windows, or an older install): an
  update of the plugin keeps it, uninstalling the plugin removes it.
Without one, `available()` is False.
"""

import collections
import json
import os
import queue
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKER = HERE / "worker.py"
# plugins/.cad_kernel.data/venv (the app's context.data_folder for this plugin).
# Built in, the code isn't in plugins/, but its data still is.
DATA = ((HERE.parents[1] / "plugins" if HERE.parent.name == "builtin_plugins" else HERE.parent)
        / f".{HERE.name}.data")
VENV = DATA / "venv"
# The machine-wide kernel (Linux): tools/install_cad_kernel.py puts the
# pinned packages here with pip --target, and kernel.json next to them.
SYSTEM_KERNEL = Path("/opt/lyemna/cad-kernel")
SYSTEM_MARKER = "kernel.json"
START_TIMEOUT = 90.0        # s: the first start on a Pi imports a lot
REQUEST_TIMEOUT = 180.0     # s: a design with hundreds of copies
MAX_REPLY_BYTES = 128 * 1024 * 1024
# Free memory (MemAvailable) needed to start the worker: it takes ~250 MB
# warm; below this the controller itself would be squeezed.
MIN_FREE_MB = 600
EXIT_MEMORY = 86            # worker.EXIT_MEMORY: it passed its memory limit


class CadKernelError(RuntimeError):
    """The kernel isn't installed, didn't start, or failed a request; the
    message is fit to show the operator. `serious`: the worker stopped,
    hung or couldn't start (not just a design it refused), worth the
    Problems tab and the log."""

    def __init__(self, message, serious=False):
        super().__init__(message)
        self.serious = serious


def available_memory_mb():
    """MemAvailable from /proc/meminfo (Linux), or None."""
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024.0
    except (OSError, ValueError, IndexError):
        pass
    return None


def stop_reason(returncode, detail):
    """The operator's words for a worker that ended mid-request."""
    if returncode == EXIT_MEMORY:
        return ("The CAD kernel stopped: this part needs more memory than the kernel may use "
                "on this computer. Use fewer copies or features, or export it in parts.")
    if returncode is not None and returncode < 0 and -returncode == 9:
        return "The CAD kernel was stopped by the system (probably out of memory)."
    return f"The CAD kernel stopped ({detail})."


def venv_python(venv=VENV):
    venv = Path(venv)
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")


def root_only(path):
    """`path` and every folder above it are owned by root and writable by
    nobody else (no symlinks): code imported from there can't have been
    changed by the controller's user. Same check as worker.root_only."""
    if os.name == "nt" or not hasattr(os, "geteuid"):
        return False
    path = Path(path)
    if not path.is_absolute():
        return False
    for part in (path, *path.parents):
        try:
            info = os.lstat(part)
        except OSError:
            return False
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            return False
    return True


def system_kernel(folder=SYSTEM_KERNEL):
    """The machine-wide kernel folder when it's usable from this Python,
    else None."""
    folder = Path(folder)
    if not (folder / "OCP").is_dir() or not root_only(folder):
        return None
    try:
        marker = json.loads((folder / SYSTEM_MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    # Compiled for one Python (cp313...): another one can't load it.
    wanted = f"{sys.version_info[0]}.{sys.version_info[1]}"
    return folder if isinstance(marker, dict) and marker.get("python") == wanted else None


def find_kernel():
    """(python, kernel folder or None) for the worker, or (None, None)
    when the kernel isn't installed."""
    env = os.environ.get("LYEMNA_CAD_PYTHON", "").strip()
    if env:
        path = Path(env)
        return (path, None) if path.is_file() else (None, None)
    folder = system_kernel()
    if folder is not None and sys.executable:
        return Path(sys.executable), folder
    path = venv_python()
    return (path, None) if path.is_file() else (None, None)


def find_python():
    """The kernel's Python, or None when the kernel isn't installed."""
    return find_kernel()[0]


class CadKernel:
    def __init__(self, python=None, worker=WORKER, start_timeout=START_TIMEOUT,
                 request_timeout=REQUEST_TIMEOUT):
        self._python = Path(python) if python else None
        self._worker = Path(worker)
        self._start_timeout = start_timeout
        self._request_timeout = request_timeout
        self._process = None
        self._replies = None
        self._stderr = collections.deque(maxlen=40)
        self._lock = threading.Lock()
        self._next_id = 1
        self.info = {}              # the worker's hello (version, load_s)

    def python(self):
        return self._python or find_python()

    def kernel_path(self):
        """The machine-wide kernel folder the worker adds to its path, or
        None (a venv, or a given python)."""
        return None if self._python else find_kernel()[1]

    def available(self):
        return self.python() is not None

    def running(self):
        return self._process is not None and self._process.poll() is None

    # -- process ----------------------------------------------------------

    def _start(self):
        python = self.python()
        if python is None:
            raise CadKernelError(
                "The CAD kernel isn't installed: tap Install Kernel on this page.")
        free = available_memory_mb()
        if free is not None and free < MIN_FREE_MB:
            raise CadKernelError(
                f"Not enough free memory to start the CAD kernel ({free:.0f} MB free, "
                f"{MIN_FREE_MB} MB needed). Close other programs, or restart the controller.",
                serious=True)
        # Below normal priority, so a build never slows the controller; on
        # Linux the worker lowers itself (worker.be_gentle).
        flags = (subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
                 if os.name == "nt" else 0)
        try:
            # -I: the worker's Python ignores PYTHON* variables, the user
            # site-packages and the current folder (no stray module loads).
            kernel_path = self.kernel_path()
            extra = ["--kernel-path", str(kernel_path)] if kernel_path else []
            self._process = subprocess.Popen(
                [str(python), "-I", str(self._worker), *extra, "--parent", str(os.getpid())],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                # Not the plugin's folder: on Windows a process's current
                # folder can't be replaced, so a running worker would block
                # updating the plugin.
                cwd=tempfile.gettempdir(), creationflags=flags,
            )
        except OSError as exc:
            raise CadKernelError(f"The CAD kernel could not start: {exc}", serious=True) from None
        self._replies = queue.Queue()
        threading.Thread(target=self._read_stdout, args=(self._process, self._replies),
                         daemon=True, name="cad-stdout").start()
        threading.Thread(target=self._read_stderr, args=(self._process,),
                         daemon=True, name="cad-stderr").start()
        hello = self._wait(self._start_timeout, "start")
        if not hello.get("ready"):
            self.close()
            raise CadKernelError(str(hello.get("error") or "The CAD kernel didn't start."), serious=True)
        self.info = hello

    @staticmethod
    def _read_stdout(process, replies):
        while True:
            try:
                line = process.stdout.readline(MAX_REPLY_BYTES + 1)
            except (OSError, ValueError):  # closed by close()
                line = b""
            if not line:
                replies.put(None)  # the worker ended
                return
            if len(line) > MAX_REPLY_BYTES:
                replies.put({"ok": False, "error": "The kernel's reply is too large."})
                return
            try:
                reply = json.loads(line)
            except ValueError:
                reply = {"ok": False, "error": "The kernel sent an unreadable reply."}
            replies.put(reply if isinstance(reply, dict) else {"ok": False, "error": "Bad reply."})

    def _read_stderr(self, process):
        try:
            for line in process.stderr:
                self._stderr.append(line.decode("utf-8", "replace").rstrip()[:300])
        except (OSError, ValueError):  # closed by close()
            pass

    def _wait(self, timeout, what):
        try:
            reply = self._replies.get(timeout=timeout)
        except queue.Empty:
            self.close()
            raise CadKernelError(f"The CAD kernel didn't answer ({what}) in {timeout:.0f} s; it was stopped.",
                                 serious=True) from None
        if reply is None:
            detail = self._stderr[-1] if self._stderr else "no message"
            returncode = None
            if self._process is not None:
                try:
                    returncode = self._process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
            self.close()
            raise CadKernelError(stop_reason(returncode, detail), serious=True)
        return reply

    def close(self):
        process, self._process = self._process, None
        if process is None:
            return
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        # The reader threads end on the closed pipes.
        for pipe in (process.stdout, process.stderr):
            try:
                pipe.close()
            except OSError:
                pass

    # -- requests ---------------------------------------------------------

    def request(self, op, **payload):
        """Send one request and wait for its reply (blocking: call it off
        the UI thread). Raises CadKernelError on any failure."""
        with self._lock:
            if not self.running():
                self._start()
            rid = self._next_id
            self._next_id += 1
            line = json.dumps({"id": rid, "op": op, **payload}, separators=(",", ":")) + "\n"
            try:
                self._process.stdin.write(line.encode("utf-8"))
                self._process.stdin.flush()
            except OSError:
                self.close()
                raise CadKernelError("The CAD kernel stopped.", serious=True) from None
            reply = self._wait(self._request_timeout, op)
            if reply.get("id") != rid:
                self.close()
                raise CadKernelError("The CAD kernel's reply doesn't match the request; it was restarted.",
                                     serious=True)
            if not reply.get("ok"):
                raise CadKernelError(str(reply.get("error") or "The CAD kernel failed.")[:500])
            return reply

    def build(self, design_dict, step_path=None, mesh=True, name="part"):
        payload = {"design": design_dict, "mesh": bool(mesh), "name": str(name)[:80]}
        if step_path is not None:
            payload["step"] = str(Path(step_path).resolve())
        return self.request("build", **payload)


def decode_mesh(reply):
    """The build reply's mesh as numpy arrays: points (N, 3), triangles
    (M, 3), and the edges as a list of (K, 3) polylines."""
    import base64

    import numpy as np

    m = reply.get("mesh") or {}

    def array(key, dtype):
        raw = base64.b64decode(m.get(key, ""), validate=True)
        return np.frombuffer(raw, dtype=dtype)

    points = array("points", "<f4").astype(np.float64).reshape(-1, 3)
    triangles = array("triangles", "<u4").astype(np.int64).reshape(-1, 3)
    if len(triangles) and (triangles.max() >= len(points)):
        raise CadKernelError("The kernel's mesh is broken.")
    edge_points = array("edge_points", "<f4").astype(np.float64).reshape(-1, 3)
    counts = m.get("edge_counts", [])
    if not isinstance(counts, list) or sum(int(c) for c in counts) != len(edge_points):
        raise CadKernelError("The kernel's edges are broken.")
    lines, start = [], 0
    for c in counts:
        lines.append(edge_points[start:start + int(c)])
        start += int(c)
    return points, triangles, lines


def decode_edge_mids(reply, edge_count):
    """Each edge's middle point (edge_count, 3), in the order of
    decode_mesh's lines, or None from a worker without them (< 0.8.0)."""
    import base64

    import numpy as np

    raw = (reply.get("mesh") or {}).get("edge_mids")
    if not raw:
        return None if edge_count else np.zeros((0, 3))
    mids = np.frombuffer(base64.b64decode(raw, validate=True), dtype="<f8").reshape(-1, 3)
    if len(mids) != edge_count:
        raise CadKernelError("The kernel's edges are broken.")
    return mids


def decode_edge_links(reply, edge_count, face_count):
    """Each edge's faces (a tuple of face indices) and tangent chain (an
    int), in the order of decode_mesh's lines, checked; (None, None) from
    a worker that doesn't send them (< plugin 0.38.0): Fillet / Chamfer
    then pick edges one by one."""
    mesh = reply.get("mesh") or {}
    faces, chains = mesh.get("edge_faces"), mesh.get("edge_chains")
    if faces is None or chains is None:
        return None, None
    if (not isinstance(faces, list) or not isinstance(chains, list)
            or len(faces) != edge_count or len(chains) != edge_count):
        raise CadKernelError("The kernel's edges are broken.")
    edge_faces = []
    for row in faces:
        if (not isinstance(row, list) or len(row) > 8 or any(
                isinstance(f, bool) or not isinstance(f, int) or not 0 <= f < face_count for f in row)):
            raise CadKernelError("The kernel's edges are broken.")
        edge_faces.append(tuple(row))
    if any(isinstance(c, bool) or not isinstance(c, int) or not 0 <= c < max(1, edge_count) for c in chains):
        raise CadKernelError("The kernel's edges are broken.")
    return edge_faces, list(chains)


def decode_bodies(reply, faces, edge_count):
    """Which body each face and each edge is on (two numpy int arrays,
    indices into the reply's `bodies`), checked; all 0 from a worker that
    doesn't say (one body)."""
    import numpy as np

    names = reply.get("bodies") if isinstance(reply.get("bodies"), list) else []
    count = max(1, len(names))
    face_bodies = np.zeros(len(faces), dtype=np.int64)
    for i, face in enumerate(faces):
        body = face.get("body", 0) if isinstance(face, dict) else 0
        if isinstance(body, bool) or not isinstance(body, int) or not 0 <= body < count:
            raise CadKernelError("The kernel's bodies are broken.")
        face_bodies[i] = body
    edges = (reply.get("mesh") or {}).get("edge_bodies")
    if edges is None:
        edge_bodies = np.zeros(edge_count, dtype=np.int64)
    else:
        if not isinstance(edges, list) or len(edges) != edge_count or any(
                isinstance(b, bool) or not isinstance(b, int) or not 0 <= b < count for b in edges):
            raise CadKernelError("The kernel's bodies are broken.")
        edge_bodies = np.array(edges, dtype=np.int64)
    return face_bodies, edge_bodies


def decode_faces(reply, triangle_count):
    """Each triangle's face index (numpy), and the face table (list of
    dicts: planar, origin, normal), checked against each other."""
    import base64

    import numpy as np

    m = reply.get("mesh") or {}
    ids = np.frombuffer(base64.b64decode(m.get("face_ids", ""), validate=True), dtype="<u4").astype(np.int64)
    faces = reply.get("faces") or []
    if len(ids) != triangle_count or not isinstance(faces, list) or (len(ids) and ids.max() >= len(faces)):
        raise CadKernelError("The kernel's faces are broken.")
    return ids, faces



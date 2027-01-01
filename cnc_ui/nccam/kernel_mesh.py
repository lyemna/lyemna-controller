# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A part read by a plugin's CAD kernel, checked and turned into ncCam's
Mesh (the same one step_reader.read_step makes).

A plugin with the "cam" permission (the CAD Kernel plugin) reads STEP
files with OpenCASCADE: any surface, B-splines included, which ncCam's own
reader refuses, meshed finer. Its reply is the kernel worker's "read_step"
answer (builtin_plugins/cad_kernel/worker.py, cam_mesh):

    {"mesh": {"points": b64 float64 xyz, "triangles": b64 uint32 abc,
              "face_ids": b64 uint32 per triangle},
     "faces": [{"kind", "area", "normal" | "origin" + "axis" + "radius" +
                "outward", ...}], "units": "mm"}

Plugin code is trusted only as far as the operator trusts it, and its
reply comes from another process: everything is checked here (sizes,
finite numbers, indices, known kinds) before the planner sees it. A bad
reply raises KernelMeshError, and ncCam reads the file itself.

No Qt here (tests/test_nccam_kernel.py).
"""

import base64
import binascii
import math

import numpy as np

from .step_reader import MAX_TRIANGLES, Face, Mesh

MAX_FACES = 20_000
MAX_COORDINATE = 10_000.0   # mm from the file's origin
MAX_REPLY_POINTS = 3 * MAX_TRIANGLES
KINDS = frozenset({"plane", "cylinder", "cone", "sphere", "torus", "bspline", "bezier",
                   "revolution", "extrusion", "offset", "other"})
_REVOLVED = frozenset({"cylinder", "cone", "sphere", "torus"})


class KernelMeshError(ValueError):
    """The plugin's reply can't be used; the message is for the operator."""


def _array(data, key, dtype, width, limit):
    raw = data.get(key)
    if not isinstance(raw, str) or len(raw) > 4 * (limit * width * np.dtype(dtype).itemsize) // 3 + 8:
        raise KernelMeshError(f"The kernel's {key} are missing or too large.")
    try:
        buffer = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        raise KernelMeshError(f"The kernel's {key} are not readable.") from None
    item = np.dtype(dtype).itemsize * width
    if len(buffer) % item:
        raise KernelMeshError(f"The kernel's {key} are cut short.")
    values = np.frombuffer(buffer, dtype=dtype)
    return values.reshape(-1, width) if width > 1 else values


def _vector(value, what, unit=False):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise KernelMeshError(f"The kernel's {what} is not a 3D vector.")
    try:
        v = np.array([float(c) for c in value])
    except (TypeError, ValueError):
        raise KernelMeshError(f"The kernel's {what} is not a 3D vector.") from None
    if not np.isfinite(v).all() or np.abs(v).max() > MAX_COORDINATE:
        raise KernelMeshError(f"The kernel's {what} is out of range.")
    if unit:
        n = float(np.linalg.norm(v))
        if n < 1e-9:
            raise KernelMeshError(f"The kernel's {what} has no direction.")
        v = v / n
    return v


def _number(value, what, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or not low <= value <= high:
        raise KernelMeshError(f"The kernel's {what} is out of range.")
    return float(value)


def _face(index, info):
    if not isinstance(info, dict):
        raise KernelMeshError("The kernel's faces are broken.")
    kind = info.get("kind")
    if kind not in KINDS:
        raise KernelMeshError(f"The kernel's face {index} has an unknown kind.")
    face = Face(index, kind, area=_number(info.get("area", 0.0), "face area", 0.0, 1e12))
    if kind == "plane":
        face.normal = _vector(info.get("normal"), "face normal", unit=True)
    elif kind in _REVOLVED:
        face.origin = _vector(info.get("origin"), "face origin")
        face.axis = _vector(info.get("axis"), "face axis", unit=True)
        face.radius = _number(info.get("radius", 0.0), "face radius", 0.0, MAX_COORDINATE)
        outward = info.get("outward", True)
        if not isinstance(outward, bool):
            raise KernelMeshError("The kernel's faces are broken.")
        face.outward = outward
    return face


def mesh_from_reply(reply, name=""):
    """The Mesh in a "read_step" reply, or KernelMeshError."""
    if not isinstance(reply, dict) or not isinstance(reply.get("mesh"), dict):
        raise KernelMeshError("The kernel's reply has no mesh.")
    if reply.get("units", "mm") != "mm":
        raise KernelMeshError("The kernel's mesh is not in millimetres.")
    data = reply["mesh"]
    points = _array(data, "points", "<f8", 3, MAX_REPLY_POINTS)
    triangles = _array(data, "triangles", "<u4", 3, MAX_TRIANGLES)
    face_ids = _array(data, "face_ids", "<u4", 1, MAX_TRIANGLES)
    faces = reply.get("faces")
    if not isinstance(faces, list) or not 0 < len(faces) <= MAX_FACES:
        raise KernelMeshError("The kernel's faces are missing or too many.")
    if len(triangles) == 0 or len(triangles) > MAX_TRIANGLES:
        raise KernelMeshError("The kernel's mesh is empty or too large.")
    if len(face_ids) != len(triangles):
        raise KernelMeshError("The kernel's faces don't match its triangles.")
    if not np.isfinite(points).all() or np.abs(points).max() > MAX_COORDINATE:
        raise KernelMeshError("The kernel's points are out of range.")
    if int(triangles.max()) >= len(points) or int(face_ids.max()) >= len(faces):
        raise KernelMeshError("The kernel's mesh is broken.")
    mesh = Mesh(points.astype(np.float64).copy(), triangles.astype(np.int64), face_ids.astype(np.int64),
                [_face(i, f) for i, f in enumerate(faces)], name)
    size = mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)
    if size.max() < 0.01:
        raise KernelMeshError("The kernel's part is empty.")
    return mesh


def read_part(path, kernel_reader=None):
    """The part in the STEP file at `path`: through `kernel_reader` (the
    plugin's, see PluginManager.cam_step_reader) when there is one, else -
    or when it fails or can't read now - with ncCam's own reader. The
    mesh's first warning says which read it, so the operator knows whether
    the exact kernel geometry is used."""
    from pathlib import Path  # noqa: PLC0415

    from .step_reader import StepError, read_step  # noqa: PLC0415

    path = Path(path)
    if kernel_reader is None:
        return read_step(path)
    try:
        result = kernel_reader(path)
        name, reply = result if result is not None else (None, None)
        if reply is not None:
            mesh = mesh_from_reply(reply, path.stem)
            mesh.warnings.insert(0, f"Read with the CAD kernel ({name}): exact surfaces, fine mesh.")
            return mesh
    except Exception as exc:  # noqa: BLE001 - any plugin failure falls back
        why = str(exc).strip().splitlines()[0][:200] if str(exc).strip() else type(exc).__name__
        try:
            mesh = read_step(path)
        except StepError as own:
            raise StepError(f"{own} (The CAD kernel couldn't read it either: {why})") from None
        mesh.warnings.insert(0, f"The CAD kernel couldn't read it ({why}); read by ncCam instead.")
        return mesh
    return read_step(path)

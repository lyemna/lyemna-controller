# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The CAD kernel worker: a part design to an exact solid (OpenCASCADE),
its display mesh and edges, and a STEP file.

It runs in its own process, in the machine-wide kernel folder
(/opt/lyemna/cad-kernel, --kernel-path) or a venv (requirements-cad.txt),
started by cnc_ui/cad/client.py, never imported by the app: OCP needs its
own VTK, and a crash in the kernel must not take the controller down. So
this file uses only the standard library and OCP, nothing from cnc_ui.

Protocol: one JSON object per line. The worker first writes a hello
({"ready": true, "version": ..., "load_s": ...}), then answers each request
({"id": n, "op": ...}) with one line ({"id": n, "ok": true, ...} or
{"id": n, "ok": false, "error": "..."}). The real stdout is kept for the
protocol; anything OCCT prints goes to stderr, so it can't corrupt a reply.

The design was checked by the app (cnc_ui/nccam/design.py); it is checked
again here (types, finite numbers, limits), since this process should not
trust its pipe more than the app trusts a file.

The solid follows the same rules as the designer's height grid
(design_geometry.heights), feature by feature, in order:
- the base is the plate, or the union of the outlines;
- through cuts and through holes remove everything inside;
- pockets and holes remove from their depth up;
- an island sets the height back to its depth inside the base.

With base3d "empty" none of that: the 3D part starts from nothing (the
origin planes) and the first join makes it.

Then the design's 3D features (model3d), in order, on the part's bodies
(a list: the plate is Body1; an empty start has none):
- extrude: closed sketch profiles on a plane (origin, normal, X direction;
  profile points in that plane's u, v; segments L line, A arc, C circle,
  B cubic Bezier for a spline). Operation: new (a body of its own), join
  (merged with the bodies it touches, or a new body when it touches
  none), cut (from every body) or intersect (every body keeps what is
  inside it). Direction: one side, two sides (`distance2` the other way)
  or symmetric (`distance` on each side). Extent: distance; all (as far
  as the bodies go that way); to (up to the plane of a flat face, `to`:
  origin and normal, one side only). New body and join go outward along
  the normal, cut and intersect inward; `flip` turns that round. A
  profile listed in `holes` is cut out of the profiles around it. Files
  from before: mode join / cut, `through` (cut) is extent all.

The mesh reply also says which face each triangle belongs to and, for
flat faces, the face's plane (a sketch goes on a flat face).

"read_step" is for ncCam (the plugin's "cam" permission): a STEP file the
operator opened there, meshed finer than the display mesh (CAM_*), with
each face's type and axis as ncCam's own reader gives them
(cnc_ui/nccam/step_reader.Face). The kernel reads any surface, B-splines
included, which ncCam's reader refuses. The app checks the reply again
(cnc_ui/nccam/kernel_mesh.py).
"""

import base64
import json
import math
import os
import stat
import struct
import sys
import time

MAX_REQUEST_BYTES = 8 * 1024 * 1024
MAX_SIZE = 5000.0
MIN_SIZE = 0.01
MAX_FEATURES = 2000
MAX_POINTS = 100
MAX_COPIES = 500
MAX_INSTANCES = 4 * MAX_COPIES
MAX_TRIANGLES = 2_000_000
MAX_3D_FEATURES = 500
MAX_LOOPS = 200
MAX_SEGMENTS = 400
MAX_FACES = 20_000
MAX_EDGE_REFS = 100     # edges one fillet or chamfer may pick
# A fillet / chamfer keeps each picked edge as a point on it (the edge's
# middle, sent with the mesh as edge_mids). At each build the edge through
# that point, within this distance (mm), is the one rounded: edges have no
# names that survive a rebuild, a point on them does as long as the part
# under it doesn't move.
EDGE_MATCH_TOL = 0.01
# A node-made Fillet / Chamfer (design_nodes) picks its edges by a rule,
# worked out at each build on the body as it is then: the extrude's sides
# (lines along its direction), its start (on its sketch plane) or end (its
# far face), every edge it made (on its tool solid's surface), the whole
# body, or edges by number (edges() order, the numbers the view shows).
EDGE_RULES = ("side", "start", "end", "feature", "all", "numbers")
MAX_EDGE_NUMBER = 10000
# An edge is on the extrude's surface / plane when its sample points are
# this close (mm): the booleans leave it within FUZZY.
RULE_TOL = 1e-3
# The controller comes first: this process runs below normal priority
# (NICE) so the UI and LinuxCNC's task never wait for a build, and it ends
# itself (EXIT_MEMORY) above memory_limit_mb() rather than push the
# machine's computer into swapping or the out-of-memory killer.
NICE = 10
EXIT_MEMORY = 86
MEMORY_CHECK_S = 0.25
FEATURE_KINDS = ("outline", "pocket", "through", "hole", "island")
SHAPE_FIELDS = {
    "rect": ("cx", "cy", "width", "depth", "radius", "angle"),
    "circle": ("cx", "cy", "diameter"),
    "slot": ("x1", "y1", "x2", "y2", "width"),
    "polygon": ("cx", "cy", "sides", "size", "angle"),
}
# Mesh quality: chord deviation (mm) and angle (rad) of the display mesh.
LINEAR_DEFLECTION = 0.02
ANGULAR_DEFLECTION = 0.25
EDGE_DEFLECTION = 0.02
# Fillet / Chamfer's Tangent chain mode: edges meeting at less than this
# angle (degrees) run on smoothly, so one tap takes them all.
CHAIN_ANGLE_DEG = 1.0
# ncCam: the mesh is the toolpaths' geometry, so finer than the display's:
# a round chamfer's lower edge is followed by a V-bit.
CAM_LINEAR_DEFLECTION = 0.01
CAM_ANGULAR_DEFLECTION = 0.1
MAX_STEP_BYTES = 64 * 1024 * 1024
STEP_SUFFIXES = (".step", ".stp")
# Boolean tolerance: shapes that touch exactly (an island on a pocket's
# wall) are merged instead of leaving slivers.
FUZZY = 1e-5


class InputError(ValueError):
    """The request can't be used; the message is shown to the operator."""


# -- the kernel (imported once, timed) ------------------------------------------

K = {}


def load_kernel():
    """Import the OCP modules this worker uses; returns the seconds it took."""
    start = time.perf_counter()
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeVertex,
        BRepBuilderAPI_MakeWire,
    )
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeHalfSpace, BRepPrimAPI_MakePrism
    from OCP.collections import Array1_gp_Pnt, IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher, List_TopoDS_Shape
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    from OCP.Geom import Geom_BezierCurve
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
    from OCP.GeomAbs import GeomAbs_CurveType
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_ReturnStatus
    from OCP.Interface import Interface_Static
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.STEPControl import STEPControl_StepModelType, STEPControl_Writer
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_Orientation, TopAbs_SOLID, TopAbs_VERTEX
    from OCP.TopExp import TopExp, TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS, TopoDS_Compound

    K.update(locals())
    K.pop("start")
    return time.perf_counter() - start


def kernel_version():
    try:
        from importlib.metadata import version

        return version("cadquery-ocp")
    except Exception:  # noqa: BLE001 - only informative
        return "unknown"


def peak_memory_mb():
    """This process's peak memory (working set / max RSS), in MB."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

            counters = Counters()
            counters.cb = ctypes.sizeof(Counters)
            # Declared types: a HANDLE is 64-bit; the default int would cut it.
            current = ctypes.windll.kernel32.GetCurrentProcess
            current.restype = wintypes.HANDLE
            info = ctypes.windll.psapi.GetProcessMemoryInfo
            info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            info.restype = wintypes.BOOL
            if info(current(), ctypes.byref(counters), counters.cb):
                return counters.PeakWorkingSetSize / 1e6
            return None
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0  # KB on Linux
    except Exception:  # noqa: BLE001 - only informative
        return None


# -- checking the design ----------------------------------------------------------


def _num(value, what, low=-MAX_SIZE, high=MAX_SIZE):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{what} must be a number.")
    value = float(value)
    if not math.isfinite(value) or not low <= value <= high:
        raise InputError(f"{what} is out of range.")
    return value


def check_design(data):
    """The design dict (design.to_dict) with every number checked; raises
    InputError. Returns (plate, features) as plain dicts; the 3D features
    are checked by check_model3d."""
    if not isinstance(data, dict) or data.get("format") != "lyemna-design" or data.get("version") != 1:
        raise InputError("Not a Lyemna part design (version 1).")
    plate = data.get("plate")
    if not isinstance(plate, dict):
        raise InputError("The plate is missing.")
    plate = {k: _num(plate.get(k), f"Plate {k}", MIN_SIZE) for k in ("width", "depth", "thickness")}
    features = data.get("features")
    if not isinstance(features, list) or len(features) > MAX_FEATURES:
        raise InputError("Too many features.")
    out = []
    instances = 0
    for i, f in enumerate(features):
        what = f"Feature {i + 1}"
        if not isinstance(f, dict) or f.get("kind") not in FEATURE_KINDS:
            raise InputError(f"{what}: unknown feature.")
        shape = f.get("shape")
        if not isinstance(shape, dict):
            raise InputError(f"{what}: the shape is missing.")
        kind = shape.get("kind")
        if kind == "polyline":
            points = shape.get("points")
            if not isinstance(points, list) or not 3 <= len(points) <= MAX_POINTS:
                raise InputError(f"{what}: a polyline needs 3 to {MAX_POINTS} points.")
            params = {"points": []}
            for p in points:
                if not isinstance(p, list) or len(p) not in (2, 3):
                    raise InputError(f"{what}: bad point.")
                params["points"].append([_num(p[0], what), _num(p[1], what),
                                         _num(p[2], what, -10.0, 10.0) if len(p) == 3 else 0.0])
        elif kind in SHAPE_FIELDS:
            params = {}
            for name in SHAPE_FIELDS[kind]:
                default = 0.0 if name in ("radius", "angle") else None
                low, high = (3, 64) if name == "sides" else (-MAX_SIZE, MAX_SIZE)
                params[name] = _num(shape.get(name, default), f"{what}: {name}", low, high)
        else:
            raise InputError(f"{what}: unknown shape.")
        depth = _num(f.get("depth", 0.0), f"{what}: depth", 0.0, plate["thickness"])
        flags = {}
        for name in ("through", "hidden", "mirror_x", "mirror_y"):
            value = f.get(name, False)
            if not isinstance(value, bool):
                raise InputError(f"{what}: {name} must be true or false.")
            flags[name] = value
        pattern = f.get("pattern")
        if pattern is not None:
            if not isinstance(pattern, dict) or pattern.get("kind") not in ("linear", "circular"):
                raise InputError(f"{what}: unknown pattern.")
            count = pattern.get("count", 2)
            if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_COPIES:
                raise InputError(f"{what}: bad pattern count.")
            pattern = {"kind": pattern["kind"], "count": count,
                       "spacing": _num(pattern.get("spacing", 10.0), what),
                       "angle": _num(pattern.get("angle", 0.0), what, -360.0, 360.0),
                       "cx": _num(pattern.get("cx", 0.0), what), "cy": _num(pattern.get("cy", 0.0), what)}
        copies = (pattern["count"] if pattern else 1) * (2 if flags["mirror_x"] else 1) * (2 if flags["mirror_y"] else 1)
        instances += copies
        if instances > MAX_INSTANCES:
            raise InputError("The patterns make too many copies.")
        out.append({"kind": f["kind"], "shape": {"kind": kind, **params}, "depth": depth,
                    "pattern": pattern, **flags})
    return plate, out


def _vector(value, what, unit=False):
    if not isinstance(value, list) or len(value) != 3:
        raise InputError(f"{what} must be [x, y, z].")
    v = [_num(x, what, -MAX_SIZE * 10, MAX_SIZE * 10) for x in value]
    if unit:
        length = math.sqrt(sum(x * x for x in v))
        if length < 1e-9:
            raise InputError(f"{what} has no direction.")
        v = [x / length for x in v]
    return v


def _check_plane(plane, what):
    if not isinstance(plane, dict):
        raise InputError(f"{what}: the sketch plane is missing.")
    origin = _vector(plane.get("origin"), f"{what}: plane origin")
    normal = _vector(plane.get("normal"), f"{what}: plane normal", unit=True)
    xdir = _vector(plane.get("xdir"), f"{what}: plane X direction", unit=True)
    # Make X exactly perpendicular to the normal (Gram-Schmidt).
    dot = sum(a * b for a, b in zip(xdir, normal))
    xdir = [a - dot * b for a, b in zip(xdir, normal)]
    length = math.sqrt(sum(x * x for x in xdir))
    if length < 1e-6:
        raise InputError(f"{what}: the plane's X direction is along its normal.")
    xdir = [x / length for x in xdir]
    ydir = [normal[1] * xdir[2] - normal[2] * xdir[1], normal[2] * xdir[0] - normal[0] * xdir[2],
            normal[0] * xdir[1] - normal[1] * xdir[0]]
    return {"origin": origin, "normal": normal, "xdir": xdir, "ydir": ydir}


def _point2(value, what):
    if not isinstance(value, list) or len(value) != 2:
        raise InputError(f"{what}: a point is [u, v].")
    return (_num(value[0], what), _num(value[1], what))


def _check_loops(loops, what):
    if not isinstance(loops, list) or not 1 <= len(loops) <= MAX_LOOPS:
        raise InputError(f"{what}: a sketch needs 1 to {MAX_LOOPS} closed profiles.")
    out = []
    for loop in loops:
        if not isinstance(loop, list) or not 1 <= len(loop) <= MAX_SEGMENTS:
            raise InputError(f"{what}: a profile has 1 to {MAX_SEGMENTS} segments.")
        segments = []
        for seg in loop:
            if not isinstance(seg, list) or not seg or seg[0] not in ("L", "A", "C", "B"):
                raise InputError(f"{what}: unknown profile segment.")
            if seg[0] == "L" and len(seg) == 3:
                segments.append(("L", _point2(seg[1], what), _point2(seg[2], what)))
            elif seg[0] == "B" and len(seg) == 5:
                segments.append(("B",) + tuple(_point2(p, what) for p in seg[1:]))
            elif seg[0] == "A" and len(seg) == 4:
                segments.append(("A", _point2(seg[1], what), _point2(seg[2], what), _point2(seg[3], what)))
            elif seg[0] == "C" and len(seg) == 3:
                segments.append(("C", _point2(seg[1], what), _num(seg[2], what, MIN_SIZE / 2, MAX_SIZE)))
            else:
                raise InputError(f"{what}: bad profile segment.")
        if any(s[0] == "C" for s in segments) and len(segments) != 1:
            raise InputError(f"{what}: a circle is a profile on its own.")
        out.append(segments if _area(segments) >= 0 else _reverse(segments))
    return out


EXTRUDE_MODES = ("new", "join", "cut", "intersect")
DIRECTIONS = ("one", "two", "symmetric")
EXTENTS = ("distance", "to", "all")
MAX_NAME = 60


def _check_name(value, what, label):
    """An optional name (a body's): short plain text, or ""."""
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > MAX_NAME or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise InputError(f"{what}: the {label} is text of up to {MAX_NAME} characters.")
    return value.strip()


def _check_edge_rule(rule, what, ops):
    """A node-made Fillet / Chamfer's edge rule, checked; its extrude (for
    side / start / end / feature) found among the features before it."""
    if not isinstance(rule, dict):
        raise InputError(f"{what}: bad edge rule.")
    edges = rule.get("edges")
    if edges not in EDGE_RULES:
        raise InputError(f"{what}: the edges are one of {', '.join(EDGE_RULES)}.")
    body = _check_name(rule.get("body"), what, "body name")
    if not body:
        raise InputError(f"{what}: name the body to round.")
    out = {"edges": edges, "body": body, "numbers": [], "source": None}
    if edges == "numbers":
        numbers = rule.get("numbers")
        if (not isinstance(numbers, list) or not 1 <= len(numbers) <= MAX_EDGE_REFS
                or not all(isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= MAX_EDGE_NUMBER
                           for n in numbers)):
            raise InputError(f"{what}: 1 to {MAX_EDGE_REFS} edge numbers, from 1 up.")
        out["numbers"] = sorted(set(numbers))
    elif edges != "all":
        name = _check_name(rule.get("of"), what, "extrude name")
        source = next((op for op in reversed(ops) if op["type"] == "extrude" and name and op.get("node") == name),
                      None)
        if source is None:
            raise InputError(f"{what}: its extrude {name!r} isn't before it.")
        out["source"] = source
    if rule.get("shapes") is not None and edges != "numbers":
        out["shapes"] = _check_rule_shapes(rule["shapes"], what)
    return out


MAX_RULE_SHAPES = 500


def _check_rule_shapes(shapes, what):
    """A Fillet / Chamfer node's shapes (the sketch its edges must lie
    over): a plane and lines / rects / circles / arcs, every number
    finite; InputError otherwise."""
    def vector(v):
        return (isinstance(v, list) and len(v) == 3
                and all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) for c in v))

    def point(p):
        return (isinstance(p, list) and len(p) == 2
                and all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) for c in p))

    def number(n):
        return isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)

    if not isinstance(shapes, dict):
        raise InputError(f"{what}: bad shapes.")
    plane, entities = shapes.get("plane"), shapes.get("entities")
    if not isinstance(plane, dict) or not all(vector(plane.get(k)) for k in ("origin", "normal", "xdir")):
        raise InputError(f"{what}: bad shapes plane.")
    if not isinstance(entities, list) or not 1 <= len(entities) <= MAX_RULE_SHAPES:
        raise InputError(f"{what}: 1 to {MAX_RULE_SHAPES} shapes.")
    out = []
    for e in entities:
        kind = e.get("kind") if isinstance(e, dict) else None
        if kind in ("line", "rect") and point(e.get("p1")) and point(e.get("p2")):
            out.append({"kind": kind, "p1": list(e["p1"]), "p2": list(e["p2"])})
        elif kind in ("circle", "arc") and point(e.get("c")) and number(e.get("r")) and e["r"] > 0:
            out.append({"kind": kind, "c": list(e["c"]), "r": e["r"]})
        else:
            raise InputError(f"{what}: bad shape in shapes.")
    n, x = plane["normal"], plane["xdir"]
    y = [n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0]]
    return {"origin": list(plane["origin"]), "x": list(x), "y": y, "entities": out}


def _segment_distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 <= 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _shape_distance(p, e):
    """How far the plane point `p` is from shape `e` (an arc as its whole
    circle: an edge over the arc's circle elsewhere is rare and harmless)."""
    if e["kind"] in ("circle", "arc"):
        return abs(math.hypot(p[0] - e["c"][0], p[1] - e["c"][1]) - e["r"])
    if e["kind"] == "line":
        return _segment_distance(p, e["p1"], e["p2"])
    (x1, y1), (x2, y2) = e["p1"], e["p2"]
    corners = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    return min(_segment_distance(p, corners[k], corners[(k + 1) % 4]) for k in range(4))


def _over_shapes(edges, shapes):
    """The edges (edge, curve) whose points, seen square onto the shapes'
    plane, all lie on one of its shapes."""
    o, x, y = shapes["origin"], shapes["x"], shapes["y"]
    out = []
    for edge, curve in edges:
        first, last = curve.FirstParameter(), curve.LastParameter()
        ok = True
        for s in (0.2, 0.5, 0.8):
            q = curve.Value(first + (last - first) * s)
            d = (q.X() - o[0], q.Y() - o[1], q.Z() - o[2])
            p = (sum(a * b for a, b in zip(d, x)), sum(a * b for a, b in zip(d, y)))
            if min(_shape_distance(p, e) for e in shapes["entities"]) > RULE_TOL:
                ok = False
                break
        if ok:
            out.append(edge)
    return out


def check_model3d(value):
    """The design's 3D features, each checked; InputError otherwise."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_3D_FEATURES:
        raise InputError("Too many 3D features.")
    ops = []
    for i, f in enumerate(value):
        what = f"3D feature {i + 1}"
        if not isinstance(f, dict):
            raise InputError(f"{what} is not valid.")
        kind = f.get("type")
        hidden = f.get("hidden", False)
        if not isinstance(hidden, bool):
            raise InputError(f"{what}: hidden must be true or false.")
        if kind == "extrude":
            mode = f.get("mode")
            if mode not in EXTRUDE_MODES:
                raise InputError(f"{what}: an extrude makes a new body, joins, cuts or intersects.")
            through = f.get("through", False)
            flip = f.get("flip", False)
            if not isinstance(through, bool) or not isinstance(flip, bool):
                raise InputError(f"{what}: through / flip must be true or false.")
            direction = f.get("direction", "one")
            if direction not in DIRECTIONS:
                raise InputError(f"{what}: the direction is one side, two sides or symmetric.")
            # Before Extent Type: a cut "through" all.
            extent = f.get("extent", "all" if (through and mode == "cut") else "distance")
            if extent not in EXTENTS:
                raise InputError(f"{what}: the extent is a distance, to an object, or all.")
            if extent == "to" and direction != "one":
                raise InputError(f"{what}: To Object extrudes on one side only.")
            to = None
            if extent == "to":
                target = f.get("to")
                if not isinstance(target, dict):
                    raise InputError(f"{what}: pick the face to extrude up to.")
                to = {"origin": _vector(target.get("origin"), f"{what}: object point"),
                      "normal": _vector(target.get("normal"), f"{what}: object normal", unit=True)}
            loops = _check_loops(f.get("loops"), what)
            holes = f.get("holes", [])
            if not isinstance(holes, list) or not all(
                    isinstance(h, int) and not isinstance(h, bool) and 0 <= h < len(loops) for h in holes):
                raise InputError(f"{what}: bad hole list.")
            if len(set(holes)) == len(loops):
                raise InputError(f"{what}: every profile is a hole.")
            distance = _num(f.get("distance"), f"{what}: distance", MIN_SIZE, MAX_SIZE) \
                if extent == "distance" else 0.0
            distance2 = _num(f.get("distance2"), f"{what}: distance 2", MIN_SIZE, MAX_SIZE) \
                if extent == "distance" and direction == "two" else 0.0
            ops.append({"type": "extrude", "plane": _check_plane(f.get("plane"), what), "loops": loops,
                        "holes": sorted(set(holes)), "mode": mode, "direction": direction, "extent": extent,
                        "to": to, "flip": flip, "distance": distance, "distance2": distance2,
                        "body": _check_name(f.get("body"), what, "body name"),
                        "node": _check_name(f.get("node"), what, "node name"),
                        "number": i + 1, "hidden": hidden})
        elif kind == "plane":
            # A construction plane (Offset Plane): only something to sketch
            # on or extrude up to; checked, not part of the solid.
            _vector(f.get("origin"), f"{what}: plane origin")
            _vector(f.get("normal"), f"{what}: plane normal", unit=True)
            _check_name(f.get("name"), what, "plane name")
        elif kind == "nodes":
            # The part's node graph (design_nodes, the Nodes view): the
            # features it compiled to follow it; nothing to build here.
            if not isinstance(f.get("graph"), dict):
                raise InputError(f"{what}: bad node graph.")
        elif kind in ("fillet", "chamfer"):
            size = _num(f.get("size"), f"{what}: size", MIN_SIZE, MAX_SIZE)
            op = {"type": kind, "size": size, "hidden": hidden, "number": i + 1,
                  "node": _check_name(f.get("node"), what, "node name")}
            if f.get("rule") is not None:
                op["rule"] = _check_edge_rule(f["rule"], what, ops)
            else:
                refs = f.get("edges")
                if not isinstance(refs, list) or not 1 <= len(refs) <= MAX_EDGE_REFS:
                    raise InputError(f"{what}: pick 1 to {MAX_EDGE_REFS} edges.")
                op["edges"] = [_vector(r, f"{what}: edge") for r in refs]
            ops.append(op)
        elif kind == "combine":
            # A node graph's Combine Bodies / Part: the bodies named,
            # fused into one body of its own name.
            names = f.get("bodies")
            if not isinstance(names, list) or not 1 <= len(names) <= MAX_COMBINE:
                raise InputError(f"{what}: combine 1 to {MAX_COMBINE} bodies.")
            names = [_check_name(n, what, "body name") for n in names]
            body = _check_name(f.get("body"), what, "body name")
            if not body or not all(names):
                raise InputError(f"{what}: name the bodies to combine and the body they make.")
            ops.append({"type": "combine", "bodies": names, "body": body, "number": i + 1, "hidden": hidden,
                        "node": _check_name(f.get("node"), what, "node name")})
        else:
            raise InputError(f"{what}: unknown 3D feature {kind!r}.")
    return ops


MAX_COMBINE = 100


def apply_combine(bodies, op):
    """The bodies with those `op` names fused into one, named op["body"],
    where the first of them was. A name no longer there (its extrude
    turned off, or joined into another body) is skipped; none there:
    the bodies as they are."""
    wanted = set(op["bodies"])
    picked = [i for i, (name, _s) in enumerate(bodies) if name in wanted]
    if not picked:
        return bodies
    first = picked[0]
    shape = bodies[first][1]
    if len(picked) > 1:
        shape = boolean("fuse", [shape], [bodies[i][1] for i in picked[1:]])
    return [[op["body"], shape] if i == first else [name, s] for i, (name, s) in enumerate(bodies)
            if i == first or i not in picked]


# -- shapes as exact segments ------------------------------------------------------
#
# A shape is a closed loop of segments in the plate frame, counterclockwise:
# ("L", p, q) a line, ("A", p, m, q) an arc through m, ("C", c, r) a circle.
# Copies are 2x3 affine transforms (rotations, translations, mirrors); they
# keep arcs as arcs, so the copies stay exact.


def _rot(p, c, degrees):
    if not degrees:
        return p
    a = math.radians(degrees)
    dx, dy = p[0] - c[0], p[1] - c[1]
    return (c[0] + dx * math.cos(a) - dy * math.sin(a), c[1] + dx * math.sin(a) + dy * math.cos(a))


def _polar(c, r, degrees):
    a = math.radians(degrees)
    return (c[0] + r * math.cos(a), c[1] + r * math.sin(a))


def _loop(path):
    """Segments from a list of ("P", point) and ("M", arc midpoint) items,
    closed back to the first point; zero-length lines are skipped."""
    segments = []
    n = len(path)
    starts = [i for i, item in enumerate(path) if item[0] == "P"]
    for k, start in enumerate(starts):
        p, q = path[start][1], path[starts[(k + 1) % len(starts)]][1]
        mid = path[start + 1][1] if start + 1 < n and path[start + 1][0] == "M" else None
        if mid is not None:
            segments.append(("A", p, mid, q))
        elif math.hypot(q[0] - p[0], q[1] - p[1]) > 1e-9:
            segments.append(("L", p, q))
    return segments


def shape_segments(shape):
    k = shape
    kind = shape["kind"]
    if kind == "circle":
        return [("C", (k["cx"], k["cy"]), k["diameter"] / 2)]
    if kind == "rect":
        c = (k["cx"], k["cy"])
        w, d, r = k["width"] / 2, k["depth"] / 2, k["radius"]
        hx, hy = w - r, d - r
        path = []
        for (sx, sy), a0 in (((1, -1), -90.0), ((1, 1), 0.0), ((-1, 1), 90.0), ((-1, -1), 180.0)):
            corner = (c[0] + sx * hx, c[1] + sy * hy)
            if r > 1e-9:
                path += [("P", _polar(corner, r, a0)), ("M", _polar(corner, r, a0 + 45.0))]
                path.append(("P", _polar(corner, r, a0 + 90.0)))
            else:
                path.append(("P", (c[0] + sx * w, c[1] + sy * d)))
        path = [(t, _rot(p, c, k["angle"])) for t, p in path]
        # Remove the repeated points between an arc's end and the next start.
        clean = []
        for item in path:
            if clean and item[0] == "P" and clean[-1][0] == "P" and \
                    math.hypot(item[1][0] - clean[-1][1][0], item[1][1] - clean[-1][1][1]) < 1e-9:
                continue
            clean.append(item)
        if len(clean) > 1 and clean[-1][0] == "P" and \
                math.hypot(clean[-1][1][0] - clean[0][1][0], clean[-1][1][1] - clean[0][1][1]) < 1e-9:
            clean.pop()
        return _loop(clean)
    if kind == "slot":
        p1, p2, r = (k["x1"], k["y1"]), (k["x2"], k["y2"]), k["width"] / 2
        a = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
        return _loop([
            ("P", _polar(p1, r, a - 90)), ("P", _polar(p2, r, a - 90)), ("M", _polar(p2, r, a)),
            ("P", _polar(p2, r, a + 90)), ("P", _polar(p1, r, a + 90)), ("M", _polar(p1, r, a + 180)),
        ])
    if kind == "polygon":
        n = int(round(k["sides"]))
        r = k["size"] / 2
        return _loop([("P", _polar((k["cx"], k["cy"]), r, k["angle"] + 360.0 * i / n)) for i in range(n)])
    if kind == "polyline":
        pts = shape["points"]
        path = []
        for i, (x, y, bulge) in enumerate(pts):
            path.append(("P", (x, y)))
            if abs(bulge) > 1e-9:
                qx, qy = pts[(i + 1) % len(pts)][:2]
                length = math.hypot(qx - x, qy - y)
                if length > 1e-9:
                    # The arc's middle: off the chord's middle by the sagitta,
                    # to the right for a counterclockwise (positive) bulge.
                    s = bulge * length / 2
                    left = (-(qy - y) / length, (qx - x) / length)
                    path.append(("M", ((x + qx) / 2 - left[0] * s, (y + qy) / 2 - left[1] * s)))
        segments = _loop(path)
        return segments if _area(segments) >= 0 else _reverse(segments)
    raise InputError(f"Unknown shape {kind!r}.")


def _area(segments):
    """Signed area of the loop through its points and arc middles (the sign
    is all that's used)."""
    pts = []
    for s in segments:
        if s[0] == "C":
            return 1.0
        pts += [s[1], s[2]] if s[0] == "A" else list(s[1:4]) if s[0] == "B" else [s[1]]
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def _reverse(segments):
    out = []
    for s in reversed(segments):
        if s[0] == "L":
            out.append(("L", s[2], s[1]))
        elif s[0] == "A":
            out.append(("A", s[3], s[2], s[1]))
        elif s[0] == "B":
            out.append(("B", s[4], s[3], s[2], s[1]))
        else:
            out.append(s)
    return out


def instances(feature, plate):
    """The feature's copies as 2x3 transforms (rows), itself first - the
    same order and maths as design_geometry.instances."""
    base = [((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))]
    pattern = feature["pattern"]
    if pattern is not None and pattern["count"] > 1:
        base = []
        if pattern["kind"] == "linear":
            a = math.radians(pattern["angle"])
            for i in range(pattern["count"]):
                base.append(((1.0, 0.0, i * pattern["spacing"] * math.cos(a)),
                             (0.0, 1.0, i * pattern["spacing"] * math.sin(a))))
        else:
            full = abs(abs(pattern["angle"]) - 360.0) < 1e-6
            step = pattern["angle"] / (pattern["count"] if full else max(1, pattern["count"] - 1))
            cx, cy = pattern["cx"], pattern["cy"]
            for i in range(pattern["count"]):
                t = math.radians(step * i)
                c, s = math.cos(t), math.sin(t)
                base.append(((c, -s, cx - c * cx + s * cy), (s, c, cy - s * cx - c * cy)))

    def compose(m, t):  # m @ t, both 2x3 affine
        return tuple(tuple(m[r][0] * t[0][col] + m[r][1] * t[1][col] + (m[r][2] if col == 2 else 0.0)
                           for col in range(3)) for r in range(2))

    out = list(base)
    if feature["mirror_x"]:
        m = ((-1.0, 0.0, plate["width"]), (0.0, 1.0, 0.0))
        out += [compose(m, t) for t in out]
    if feature["mirror_y"]:
        m = ((1.0, 0.0, 0.0), (0.0, -1.0, plate["depth"]))
        out += [compose(m, t) for t in out]
    return out


def transform(segments, t):
    def tp(p):
        return (t[0][0] * p[0] + t[0][1] * p[1] + t[0][2], t[1][0] * p[0] + t[1][1] * p[1] + t[1][2])

    out = []
    for s in segments:
        if s[0] == "C":
            out.append(("C", tp(s[1]), s[2]))
        else:
            out.append((s[0],) + tuple(tp(p) for p in s[1:]))
    det = t[0][0] * t[1][1] - t[0][1] * t[1][0]
    return out if det > 0 else _reverse(out)  # a mirror turns the loop round


# -- solids -------------------------------------------------------------------------


def _pnt(p, z):
    return K["gp_Pnt"](p[0], p[1], z)


_XY = {"origin": [0.0, 0.0, 0.0], "normal": [0.0, 0.0, 1.0], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]}


def _plane_pnt(plane, p, offset):
    o, x, y, n = plane["origin"], plane["xdir"], plane["ydir"], plane["normal"]
    return K["gp_Pnt"](*[o[k] + p[0] * x[k] + p[1] * y[k] + offset * n[k] for k in range(3)])


def prism_on(plane, segments, start, length):
    """The loop (u, v in `plane`) moved `start` mm along the normal, then
    extruded `length` mm along it (negative: the other way)."""
    wire = K["BRepBuilderAPI_MakeWire"]()
    for s in segments:
        if s[0] == "L":
            edge = K["BRepBuilderAPI_MakeEdge"](_plane_pnt(plane, s[1], start), _plane_pnt(plane, s[2], start)).Edge()
        elif s[0] == "A":
            arc = K["GC_MakeArcOfCircle"](*(_plane_pnt(plane, p, start) for p in s[1:])).Value()
            edge = K["BRepBuilderAPI_MakeEdge"](arc).Edge()
        elif s[0] == "B":
            poles = K["Array1_gp_Pnt"](1, 4)
            for k, p in enumerate(s[1:], 1):
                poles.SetValue(k, _plane_pnt(plane, p, start))
            edge = K["BRepBuilderAPI_MakeEdge"](K["Geom_BezierCurve"](poles)).Edge()
        else:
            axis = K["gp_Ax2"](_plane_pnt(plane, s[1], start), K["gp_Dir"](*plane["normal"]))
            edge = K["BRepBuilderAPI_MakeEdge"](K["gp_Circ"](axis, s[2])).Edge()
        wire.Add(edge)
    if not wire.IsDone():
        raise InputError("A shape's outline isn't closed.")
    face = K["BRepBuilderAPI_MakeFace"](wire.Wire(), True)
    if not face.IsDone():
        raise InputError("A shape can't be made into a face.")
    n = plane["normal"]
    return K["BRepPrimAPI_MakePrism"](face.Face(), K["gp_Vec"](*(c * length for c in n))).Shape()


def prism(segments, z0, z1):
    """The loop at Z z0 extruded up to z1."""
    return prism_on(_XY, segments, z0, z1 - z0)


def _diagonal(shape):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    low, high = box.CornerMin(), box.CornerMax()
    return math.dist((low.X(), low.Y(), low.Z()), (high.X(), high.Y(), high.Z()))


def _solid_count(shape):
    explorer = K["TopExp_Explorer"](shape, K["TopAbs_SOLID"])
    count = 0
    while explorer.More():
        count += 1
        explorer.Next()
    return count


def _reach(bodies, plane, sign):
    """How far (mm) the bodies go from the sketch plane along sign x its
    normal (0 when nothing is that way): Extent All's length."""
    o, n = plane["origin"], plane["normal"]
    far = 0.0
    for _name, shape in bodies:
        box = K["Bnd_Box"]()
        K["BRepBndLib"].Add_s(shape, box)
        low, high = box.CornerMin(), box.CornerMax()
        for x in (low.X(), high.X()):
            for y in (low.Y(), high.Y()):
                for z in (low.Z(), high.Z()):
                    far = max(far, sign * ((x - o[0]) * n[0] + (y - o[1]) * n[1] + (z - o[2]) * n[2]))
    return far


def _extent(op, bodies, side):
    """The extrude's span [a, b] in mm along side x normal (side: which
    way the first side goes)."""
    what = f"Extrude (3D feature {op['number']})"
    cut = op["mode"] == "cut"
    if op["extent"] == "all":
        def far(sign):
            reach = _reach(bodies, op["plane"], sign)
            if reach <= FUZZY:
                raise InputError(f"{what}: there is nothing that way to extrude through (Extent All).")
            # A cut goes 1 mm past the part (no face left exactly on its
            # far side); material added stops at the part's end.
            return reach + (1.0 if op["mode"] in ("cut", "intersect") else 0.0)
    if op["direction"] == "symmetric":
        if op["extent"] == "all":
            return -far(-side), far(side)
        return -op["distance"], op["distance"]
    if op["direction"] == "two":
        if op["extent"] == "all":
            return -far(-side), far(side)
        return -op["distance2"], op["distance"]
    # One side. A cut starts 1 mm behind the sketch: no face of the tool
    # lies exactly on the part's face it starts from.
    back = -1.0 if cut else 0.0
    if op["extent"] == "all":
        return back, far(side)
    if op["extent"] == "to":
        diagonal = max((_diagonal(s) for _n, s in bodies), default=0.0)
        ahead = op["to"]["origin"]
        o, n = op["plane"]["origin"], op["plane"]["normal"]
        gap = abs(sum((ahead[k] - o[k]) * n[k] for k in range(3)))
        return back, 2 * (diagonal + gap) + 10.0
    return back, op["distance"]


def _up_to(tool, op):
    """Extent To Object: the tool's part on the sketch's side of the
    picked face's plane (a half-space bounded by it)."""
    what = f"Extrude (3D feature {op['number']})"
    target, plane = op["to"], op["plane"]
    o, n = plane["origin"], plane["normal"]
    t, m = target["origin"], target["normal"]
    side = sum((o[k] - t[k]) * m[k] for k in range(3))
    if abs(side) < 1e-6:
        raise InputError(f"{what}: the sketch lies on the face picked for To Object: pick another face.")
    pln = K["gp_Pln"](K["gp_Pnt"](*t), K["gp_Dir"](*m))
    face = K["BRepBuilderAPI_MakeFace"](pln).Face()
    half = K["BRepPrimAPI_MakeHalfSpace"](face, K["gp_Pnt"](*o)).Solid()
    kept = boolean("common", [tool], [half])
    if _solid_count(kept) == 0 or volume(kept) < 1e-9:
        raise InputError(f"{what}: the face picked for To Object isn't ahead of the sketch: "
                         "pick a face the other way, or Reverse Direction.")
    return kept


def _touch(a, b):
    """Do two solids overlap or touch (a join merges them)?"""
    box_a, box_b = K["Bnd_Box"](), K["Bnd_Box"]()
    K["BRepBndLib"].Add_s(a, box_a)
    K["BRepBndLib"].Add_s(b, box_b)
    box_a.Enlarge(1e-4)
    if box_a.IsOut(box_b):
        return False
    distance = K["BRepExtrema_DistShapeShape"](a, b)
    if distance.IsDone() and distance.Value() <= 1e-6:
        return True
    # One wholly inside the other: their outlines are apart, they overlap.
    return volume(boolean("common", [a], [b])) > 1e-9


def extrude_tool(op, bodies):
    """The solid an extrude adds or removes: the profiles (holes cut out
    of them) swept over its span."""
    outward = -1.0 if op["flip"] else 1.0
    # New body and join grow outward; cut and intersect go into the part.
    side = -outward if op["mode"] in ("cut", "intersect") else outward
    a, b = _extent(op, bodies, side)
    start, length = side * a, side * (b - a)
    plane = op["plane"]
    outers = [prism_on(plane, loop, start, length) for i, loop in enumerate(op["loops"]) if i not in op["holes"]]
    holes = [prism_on(plane, op["loops"][i], start, length) for i in op["holes"]]
    tool = outers[0] if len(outers) == 1 else boolean("fuse", outers[:1], outers[1:])
    if holes:
        tool = boolean("cut", [tool], holes)
    if op["extent"] == "to":
        tool = _up_to(tool, op)
    return tool


def apply_extrude(bodies, op, counter):
    """The bodies ([name, shape] each) after this extrude; `counter` the
    number for the next automatic body name ([n], moved on)."""
    what = f"Extrude (3D feature {op['number']})"
    mode = op["mode"]
    if mode in ("cut", "intersect") and not bodies:
        raise InputError(f"Nothing to {mode} yet: the first extrude of an empty part joins "
                         "or makes a new body.")
    tool = extrude_tool(op, bodies)
    # A node-made Fillet / Chamfer after it finds "its" edges on this.
    op["_tool"] = tool

    def new_body():
        name = op["body"] or f"Body{counter[0]}"
        counter[0] += 1
        return bodies + [[name, tool]]

    if mode == "new":
        return new_body()
    if mode == "join":
        touching = [i for i, (_n, shape) in enumerate(bodies) if _touch(shape, tool)]
        if not touching:
            return new_body()   # nothing to join yet: a body of its own
        first = touching[0]
        merged = boolean("fuse", [bodies[first][1]], [tool] + [bodies[i][1] for i in touching[1:]])
        return [[name, merged if i == first else shape] for i, (name, shape) in enumerate(bodies)
                if i == first or i not in touching]
    out = []
    for name, shape in bodies:
        if mode == "cut":
            result = boolean("cut", [shape], [tool]) if _touch(shape, tool) else shape
        else:
            result = boolean("common", [shape], [tool]) if _touch(shape, tool) else None
        if result is not None and _solid_count(result) and volume(result) > 1e-9:
            out.append([name, result])
    if mode == "intersect" and not out:
        raise InputError(f"{what}: Intersect leaves nothing: the profiles don't overlap any body that way.")
    return out


def unify(solid):
    """One face per flat area or cylinder, one edge per straight or round
    run, instead of the pieces each boolean left."""
    u = K["ShapeUpgrade_UnifySameDomain"](solid, True, True, False)
    u.Build()
    return u.Shape()


def find_edges(solid, points, what):
    """The solid's edge through each point (within EDGE_MATCH_TOL), each
    once; InputError when one is gone."""
    found, missing = match_edges(solid, points)
    if missing:
        raise InputError(f"{what}: its edge {missing[0] + 1} is gone (the part changed under it). "
                         "Delete this feature and pick its edges again.")
    return found


def match_edges(solid, points):
    """(the solid's edges through the points, each once; the indices of
    the points on none of its edges)."""
    edge_map = K["IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher"]()
    K["TopExp"].MapShapes_s(solid, K["TopAbs_EDGE"], edge_map)
    boxes = {}
    found, seen, missing = [], set(), []
    for n, (x, y, z) in enumerate(points):
        point = K["gp_Pnt"](x, y, z)
        vertex = K["BRepBuilderAPI_MakeVertex"](point).Vertex()
        best, best_distance = None, EDGE_MATCH_TOL
        for i in range(1, edge_map.Extent() + 1):
            if i not in boxes:
                box = K["Bnd_Box"]()
                K["BRepBndLib"].Add_s(edge_map.FindKey(i), box)
                box.Enlarge(EDGE_MATCH_TOL)
                boxes[i] = box
            if boxes[i].IsOut(point):
                continue
            edge = K["TopoDS"].Edge(edge_map.FindKey(i))
            distance = K["BRepExtrema_DistShapeShape"](vertex, edge)
            if distance.IsDone() and distance.Value() <= best_distance:
                best, best_distance = i, distance.Value()
        if best is None:
            missing.append(n)
        elif best not in seen:
            seen.add(best)
            found.append(K["TopoDS"].Edge(edge_map.FindKey(best)))
    return found, missing


def _round_edges(solid, found, op, what):
    fillet = op["type"] == "fillet"
    maker = K["BRepFilletAPI_MakeFillet" if fillet else "BRepFilletAPI_MakeChamfer"](solid)
    for edge in found:
        maker.Add(op["size"], edge)
    try:
        maker.Build()
        done = maker.IsDone()
    except Exception:  # noqa: BLE001 - OCCT raises StdFail_NotDone on some shapes
        done = False
    if not done:
        raise InputError(f"{what}: the kernel can't {'round' if fillet else 'bevel'} these edges by "
                         f"{op['size']:g} mm. Try a smaller size, or fewer edges at a time.")
    return maker.Shape()


def numbered_edges(shape):
    """The shape's edges as edges() lists them (the view's order, so its
    numbers): [(edge, curve)], degenerate ones and those that can't be
    drawn left out."""
    edge_map = K["IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher"]()
    K["TopExp"].MapShapes_s(shape, K["TopAbs_EDGE"], edge_map)
    out = []
    for i in range(1, edge_map.Extent() + 1):
        edge = K["TopoDS"].Edge(edge_map.FindKey(i))
        if K["BRep_Tool"].Degenerated_s(edge):
            continue
        curve = K["BRepAdaptor_Curve"](edge)
        sampler = K["GCPnts_QuasiUniformDeflection"](curve, EDGE_DEFLECTION)
        if not sampler.IsDone() or sampler.NbPoints() < 2:
            continue
        out.append((edge, curve, sampler))
    return out


def _seams(shape):
    """The edges where a face meets itself (a cylinder's seam): not edges
    of the part to round."""
    seams = []
    faces = K["TopExp_Explorer"](shape, K["TopAbs_FACE"])
    while faces.More():
        face = K["TopoDS"].Face(faces.Current())
        inner = K["TopExp_Explorer"](face, K["TopAbs_EDGE"])
        while inner.More():
            edge = K["TopoDS"].Edge(inner.Current())
            if K["BRep_Tool"].IsClosed_s(edge, face):
                seams.append(edge)
            inner.Next()
        faces.Next()
    return seams


def _faces_of(shape):
    """The shape's faces as one compound: its surface (a distance to a
    solid is 0 inside it, to its faces only on them)."""
    builder = K["BRep_Builder"]()
    out = K["TopoDS_Compound"]()
    builder.MakeCompound(out)
    faces = K["TopExp_Explorer"](shape, K["TopAbs_FACE"])
    while faces.More():
        builder.Add(out, faces.Current())
        faces.Next()
    return out


def _offsets(shape, origin, normal):
    """The shape's vertices' heights along `normal` from `origin`."""
    out = []
    vertices = K["TopExp_Explorer"](shape, K["TopAbs_VERTEX"])
    while vertices.More():
        p = K["BRep_Tool"].Pnt_s(K["TopoDS"].Vertex(vertices.Current()))
        out.append(sum((c - o) * n for c, o, n in zip((p.X(), p.Y(), p.Z()), origin, normal)))
        vertices.Next()
    return out


def rule_edges(solid, rule, what):
    """The edges of `solid` a node-made Fillet / Chamfer's rule takes,
    only those over its shapes when a sketch is wired into them."""
    found = _rule_edges(solid, rule, what)
    shapes = rule.get("shapes")
    if shapes is None:
        return found
    return _over_shapes([(edge, K["BRepAdaptor_Curve"](edge)) for edge in found], shapes)


def _rule_edges(solid, rule, what):
    numbered = numbered_edges(solid)
    if rule["edges"] == "numbers":
        last = rule["numbers"][-1]
        if last > len(numbered):
            raise InputError(f"{what}: edge {last}: the body has {len(numbered)} edges.")
        return [numbered[n - 1][0] for n in rule["numbers"]]
    seams = _seams(solid)
    candidates = [(edge, curve) for edge, curve, _s in numbered if not any(edge.IsSame(s) for s in seams)]
    if rule["edges"] == "all":
        return [edge for edge, _curve in candidates]
    source = rule["source"]
    tool = source.get("_tool")
    if tool is None:
        raise InputError(f"{what}: its extrude is turned off (its eye): turn it on, or pick the edges by number.")
    plane = source["plane"]
    origin, normal = plane["origin"], plane["normal"]
    surface = _faces_of(tool)
    box = K["Bnd_Box"]()
    K["BRepBndLib"].Add_s(tool, box)
    box.Enlarge(RULE_TOL)
    ends = sorted({round(h, 6) for h in _offsets(tool, origin, normal)})
    ends = [h for h in (ends[:1] + ends[-1:]) if abs(h) > RULE_TOL] if ends else []
    line = K["GeomAbs_CurveType"].GeomAbs_Line
    out = []
    for edge, curve in candidates:
        first, last = curve.FirstParameter(), curve.LastParameter()
        points = [curve.Value(first + (last - first) * s) for s in (0.2, 0.5, 0.8)]
        if any(box.IsOut(p) for p in points):
            continue
        on_tool = True
        for p in points:
            distance = K["BRepExtrema_DistShapeShape"](K["BRepBuilderAPI_MakeVertex"](p).Vertex(), surface)
            if not distance.IsDone() or distance.Value() > RULE_TOL:
                on_tool = False
                break
        if not on_tool:
            continue
        heights = [sum((c - o) * n for c, o, n in zip((p.X(), p.Y(), p.Z()), origin, normal)) for p in points]
        kind = rule["edges"]
        if kind == "feature":
            out.append(edge)
        elif kind == "start":
            if all(abs(h) <= RULE_TOL for h in heights):
                out.append(edge)
        elif kind == "end":
            if any(all(abs(h - end) <= RULE_TOL for h in heights) for end in ends):
                out.append(edge)
        elif curve.GetType() == line:            # side: a line along the extrude
            a, b = curve.Value(first), curve.Value(last)
            d = (b.X() - a.X(), b.Y() - a.Y(), b.Z() - a.Z())
            length = math.sqrt(sum(x * x for x in d))
            if length > RULE_TOL and abs(sum(x * n for x, n in zip(d, normal))) / length > 1 - 1e-6:
                out.append(edge)
    return out


def edge_mids_of(solid):
    """Each numbered edge's middle point, [x, y, z] (numbered_edges order)."""
    out = []
    for _edge, curve, _sampler in numbered_edges(solid):
        mid = curve.Value((curve.FirstParameter() + curve.LastParameter()) / 2)
        out.append([mid.X(), mid.Y(), mid.Z()])
    return out


def _apply_rule_op(bodies, op, what):
    rule = op["rule"]
    index = next((k for k, (name, _s) in enumerate(bodies) if name == rule["body"]), None)
    if index is None:
        raise InputError(f"{what}: there is no body {rule['body']!r} to round (turned off, or cut away).")
    solid = unify(bodies[index][1])
    # The numbers the view shows for this node: its input body's edges.
    op["_input_mids"] = edge_mids_of(solid)
    found = rule_edges(solid, rule, what)
    if not found:
        raise InputError(f"{what}: no {rule['edges']} edges on {rule['body']}: pick other edges.")
    if len(found) > MAX_EDGE_REFS:
        raise InputError(f"{what}: {len(found)} edges; at most {MAX_EDGE_REFS} at a time.")
    return [[name, _round_edges(solid, found, op, what) if k == index else shape]
            for k, (name, shape) in enumerate(bodies)]


def apply_edge_op(bodies, op):
    """Round (fillet) or bevel (chamfer) the picked edges by op["size"],
    on whichever body each one is."""
    fillet = op["type"] == "fillet"
    what = f"{'Fillet' if fillet else 'Chamfer'} (3D feature {op['number']})"
    if not bodies:
        raise InputError(f"{what}: there is no part yet.")
    if op.get("rule") is not None:
        return _apply_rule_op(bodies, op, what)
    points = op["edges"]
    left = set(range(len(points)))
    out = []
    for name, shape in bodies:
        # The edges were picked on the unified part the view showed.
        solid = unify(shape)
        mine = sorted(left)
        found, missing = match_edges(solid, [points[i] for i in mine])
        if not found:
            out.append([name, shape])
            continue
        left -= {mine[k] for k in range(len(mine)) if k not in set(missing)}
        out.append([name, _round_edges(solid, found, op, what)])
    if left:
        raise InputError(f"{what}: its edge {min(left) + 1} is gone (the part changed under it). "
                         "Delete this feature and pick its edges again.")
    return out


def _list(shapes):
    out = K["List_TopoDS_Shape"]()
    for s in shapes:
        out.Append(s)
    return out


def boolean(op, arguments, tools):
    algo = {"cut": K["BRepAlgoAPI_Cut"], "fuse": K["BRepAlgoAPI_Fuse"],
            "common": K["BRepAlgoAPI_Common"]}[op]()
    algo.SetArguments(_list(arguments))
    algo.SetTools(_list(tools))
    algo.SetFuzzyValue(FUZZY)
    algo.SetRunParallel(True)
    algo.Build()
    if not algo.IsDone():
        raise InputError(f"The kernel could not {op} the shapes.")
    return algo.Shape()


def build_bodies(plate, features, ops=(), base3d="design"):
    """The part's bodies, [name, solid] each (unified), in the order they
    were made; [] for an empty start with nothing extruded yet."""
    bodies = []
    counter = [1]
    if base3d != "empty":
        bodies = [["Body1", _plate_solid(plate, features)]]
        counter = [2]
    for op in ops:
        if op["hidden"]:
            continue
        if op["type"] == "extrude":
            bodies = apply_extrude(bodies, op, counter)
        elif op["type"] == "combine":
            bodies = apply_combine(bodies, op)
        else:
            bodies = apply_edge_op(bodies, op)
    # Clean edges in the view (the ones a fillet picks) and a smaller STEP
    # file.
    return [[name, unify(shape)] for name, shape in bodies]


def build_solid(plate, features, ops=(), base3d="design"):
    """The part as one shape (its one body, or a compound of them), or
    None (an empty start with nothing joined yet)."""
    return compound([shape for _name, shape in build_bodies(plate, features, ops, base3d)])


def compound(shapes):
    """One shape for the mesh, the edges and the STEP file: the body
    itself, or a compound of several; None for none."""
    if not shapes:
        return None
    if len(shapes) == 1:
        return shapes[0]
    builder = K["BRep_Builder"]()
    out = K["TopoDS_Compound"]()
    builder.MakeCompound(out)
    for shape in shapes:
        builder.Add(out, shape)
    return out


def _plate_solid(plate, features):
    """The 2D design's plate with its features (the designer's rules)."""
    top = plate["thickness"]
    visible = [f for f in features if not f["hidden"]]

    def prisms(f, z0, z1):
        loop = shape_segments(f["shape"])
        return [prism(transform(loop, t), z0, z1) for t in instances(f, plate)]

    outlines = [f for f in visible if f["kind"] == "outline"]
    if outlines:
        pieces = [p for f in outlines for p in prisms(f, 0.0, top)]
        base = pieces[0] if len(pieces) == 1 else boolean("fuse", pieces[:1], pieces[1:])
    else:
        base = K["BRepPrimAPI_MakeBox"](K["gp_Pnt"](0, 0, 0), plate["width"], plate["depth"], top).Shape()
    solid = base
    above = top + 1.0
    for f in visible:
        kind = f["kind"]
        if kind == "outline":
            continue
        if kind == "through" or (kind == "hole" and f["through"]):
            solid = boolean("cut", [solid], prisms(f, -1.0, above))
        elif kind in ("pocket", "hole"):
            solid = boolean("cut", [solid], prisms(f, top - f["depth"], above))
        elif kind == "island":
            level = top - f["depth"]
            if f["depth"] > 0:
                solid = boolean("cut", [solid], prisms(f, level, above))
            if level > 0:
                region = prisms(f, 0.0, level)
                fill = boolean("common", region, [base])
                solid = boolean("fuse", [solid], [fill])
    return solid


# -- mesh, edges, volume, STEP ------------------------------------------------------


def _b64(fmt, values):
    return base64.b64encode(struct.pack(f"<{len(values)}{fmt}", *values)).decode("ascii")


def _face_info(face, reversed_):
    """A flat face's plane (a point in it, its outward normal), or None."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_SurfaceType

    surface = BRepAdaptor_Surface(face)
    if surface.GetType() != GeomAbs_SurfaceType.GeomAbs_Plane:
        return {"planar": False}
    d = surface.Plane().Axis().Direction()
    normal = [d.X(), d.Y(), d.Z()]
    if face.Orientation() == reversed_:
        normal = [-c for c in normal]
    props = K["GProp_GProps"]()
    K["BRepGProp"].SurfaceProperties_s(face, props)
    c = props.CentreOfMass()
    return {"planar": True, "origin": [c.X(), c.Y(), c.Z()], "normal": normal, "area": props.Mass()}


def mesh(shape, face_info=None, linear=LINEAR_DEFLECTION, angular=ANGULAR_DEFLECTION):
    """Points, triangles, each triangle's face index, and the face table
    (`face_info(face, reversed_)` for each face; the design's by default)."""
    face_info = face_info or _face_info
    K["BRepMesh_IncrementalMesh"](shape, linear, False, angular, True)
    points, triangles, face_ids, faces = [], [], [], []
    explorer = K["TopExp_Explorer"](shape, K["TopAbs_FACE"])
    reversed_ = K["TopAbs_Orientation"].TopAbs_REVERSED
    while explorer.More():
        face = K["TopoDS"].Face(explorer.Current())
        location = K["TopLoc_Location"]()
        tri = K["BRep_Tool"].Triangulation_s(face, location)
        if len(faces) >= MAX_FACES:
            raise InputError("The part has too many faces to show.")
        face_index = len(faces)
        faces.append(face_info(face, reversed_))
        if tri is not None:
            trsf = location.Transformation()
            base = len(points) // 3
            for i in range(1, tri.NbNodes() + 1):
                p = tri.Node(i).Transformed(trsf)
                points += [p.X(), p.Y(), p.Z()]
            flip = face.Orientation() == reversed_
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                if flip:
                    b, c = c, b
                triangles += [base + a - 1, base + b - 1, base + c - 1]
                face_ids.append(face_index)
            if len(triangles) // 3 > MAX_TRIANGLES:
                raise InputError("The part's mesh is too large to show.")
        explorer.Next()
    return points, triangles, face_ids, faces


def edges(shape, links=None):
    """Each edge once, as a polyline (for the dark outlines in the view),
    and its exact middle point (x, y, z), which a fillet or chamfer keeps to
    find the edge again.

    With a `links` dict, it also gets, for the Fillet / Chamfer selection
    modes: "faces", each edge's faces (indices in TopExp_Explorer order,
    as mesh() numbers them), and "chains", each edge's tangent chain (the
    edges that run on smoothly from it, as one number per chain)."""
    edge_map = K["IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher"]()
    K["TopExp"].MapShapes_s(shape, K["TopAbs_EDGE"], edge_map)
    points, counts, mids = [], [], []
    kept = []           # (edge map index, curve) of each edge sent
    # numbered_edges' order: a node-made Fillet / Chamfer's numbers.
    for edge, curve, sampler in numbered_edges(shape):
        i = edge_map.FindIndex(edge)
        for j in range(1, sampler.NbPoints() + 1):
            p = sampler.Value(j)
            points += [p.X(), p.Y(), p.Z()]
        counts.append(sampler.NbPoints())
        mid = curve.Value((curve.FirstParameter() + curve.LastParameter()) / 2)
        mids += [mid.X(), mid.Y(), mid.Z()]
        kept.append((i, curve))
    if links is not None:
        links["faces"] = _edge_faces(shape, edge_map, kept)
        links["chains"] = _tangent_chains(kept)
    return points, counts, mids


def _edge_faces(shape, edge_map, kept):
    """Each kept edge's faces: a face's edges are found in the edge map
    (its hasher ignores orientation, so the two uses of an edge meet)."""
    row = {index: k for k, (index, _curve) in enumerate(kept)}
    result = [[] for _ in kept]
    explorer = K["TopExp_Explorer"](shape, K["TopAbs_FACE"])
    face = 0
    while explorer.More():
        inner = K["TopExp_Explorer"](explorer.Current(), K["TopAbs_EDGE"])
        while inner.More():
            k = row.get(edge_map.FindIndex(inner.Current()))
            if k is not None and face not in result[k]:
                result[k].append(face)
            inner.Next()
        face += 1
        explorer.Next()
    return result


def _tangent_chains(kept):
    """A chain number for each kept edge: edges that meet end to end with
    the same direction there (within CHAIN_ANGLE_DEG) share one, the way a
    rounded rectangle's sides and corners do."""
    ends = []           # (point, unit tangent pointing out of the edge)
    for _index, curve in kept:
        mine = []
        for u, sign in ((curve.FirstParameter(), -1.0), (curve.LastParameter(), 1.0)):
            p, v = K["gp_Pnt"](), K["gp_Vec"]()
            curve.D1(u, p, v)
            n = v.Magnitude()
            t = (v.X() / n * sign, v.Y() / n * sign, v.Z() / n * sign) if n > 1e-12 else None
            mine.append(((p.X(), p.Y(), p.Z()), t))
        ends.append(mine)
    parent = list(range(len(kept)))

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    # Bucketed by the rounded end point: a part has thousands of edges at
    # most, and only the ends that touch are compared.
    buckets = {}
    for k, mine in enumerate(ends):
        for p, t in mine:
            key = tuple(round(c / EDGE_MATCH_TOL) for c in p)
            buckets.setdefault(key, []).append((k, p, t))
    cos_max = math.cos(math.radians(CHAIN_ANGLE_DEG))
    for items in buckets.values():
        for a in range(len(items)):
            for b in range(a + 1, len(items)):
                ka, pa, ta = items[a]
                kb, pb, tb = items[b]
                if ka == kb or ta is None or tb is None or math.dist(pa, pb) > EDGE_MATCH_TOL:
                    continue
                # Smooth: one edge's way out is the other's way in.
                if -(ta[0] * tb[0] + ta[1] * tb[1] + ta[2] * tb[2]) >= cos_max:
                    parent[root(ka)] = root(kb)
    return [root(k) for k in range(len(kept))]


def _face_count(shape):
    """The faces TopExp_Explorer visits in `shape` (as mesh() does)."""
    explorer = K["TopExp_Explorer"](shape, K["TopAbs_FACE"])
    count = 0
    while explorer.More():
        count += 1
        explorer.Next()
    return count


def volume(shape):
    props = K["GProp_GProps"]()
    K["BRepGProp"].VolumeProperties_s(shape, props)
    return props.Mass()


def write_step(shape, path, name):
    """AP214 in mm, written next to `path` then renamed (atomic)."""
    path = os.path.abspath(path)
    if not path.lower().endswith((".step", ".stp")):
        raise InputError("A STEP file name ends in .step or .stp.")
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        raise InputError("The STEP folder doesn't exist.")
    K["Interface_Static"].SetCVal_s("write.step.schema", "AP214IS")
    K["Interface_Static"].SetCVal_s("write.step.unit", "MM")
    K["Interface_Static"].SetCVal_s("write.step.product.name", name[:80] or "part")
    writer = K["STEPControl_Writer"]()
    writer.Transfer(shape, K["STEPControl_StepModelType"].STEPControl_AsIs)
    tmp = path + ".tmp"
    if writer.Write(tmp) != K["IFSelect_ReturnStatus"].IFSelect_RetDone:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise InputError("The STEP file could not be written.")
    os.replace(tmp, path)
    return os.path.getsize(path)


# -- STEP files for ncCam ------------------------------------------------------------


def read_step_file(path):
    """The shape in the STEP file at `path` (mm), checked: a STEP file of
    at most MAX_STEP_BYTES, with a shape of a sane size."""
    if not isinstance(path, str) or not path or len(path) > 1024 or "\x00" in path:
        raise InputError("Bad STEP file name.")
    if not path.lower().endswith(STEP_SUFFIXES):
        raise InputError("Only .step / .stp files are read.")
    if not os.path.isfile(path):
        raise InputError("The STEP file can't be opened.")
    if os.path.getsize(path) > MAX_STEP_BYTES:
        raise InputError(f"The STEP file is larger than {MAX_STEP_BYTES // (1024 * 1024)} MB.")
    from OCP.STEPControl import STEPControl_Reader

    K["Interface_Static"].SetCVal_s("xstep.cascade.unit", "MM")
    reader = STEPControl_Reader()
    if reader.ReadFile(path) != K["IFSelect_ReturnStatus"].IFSelect_RetDone:
        raise InputError("The CAD kernel can't read this STEP file.")
    if reader.TransferRoots() == 0:
        raise InputError("The STEP file has no shape in it.")
    shape = reader.OneShape()
    if shape.IsNull():
        raise InputError("The STEP file has no shape in it.")
    box = K["Bnd_Box"]()
    K["BRepBndLib"].Add_s(shape, box)
    if box.IsVoid():
        raise InputError("The STEP file has no solid in it.")
    low, high = box.CornerMin(), box.CornerMax()
    largest = max(high.X() - low.X(), high.Y() - low.Y(), high.Z() - low.Z())
    if largest > MAX_SIZE or largest < MIN_SIZE:
        raise InputError(f"The part is {largest:.0f} mm: more than {MAX_SIZE:.0f} mm, or empty.")
    return shape


def _cam_face_info(face, reversed_):
    """A face as ncCam's reader describes it: kind (plane, cylinder, cone,
    sphere, torus, or the kernel's word for a free-form surface), the
    outward normal of a plane, the axis (origin, direction) and radius of a
    surface of revolution, whether it faces away from its axis (a boss, not
    a hole), and its area."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepTools import BRepTools
    from OCP.GeomAbs import GeomAbs_SurfaceType as T

    surface = BRepAdaptor_Surface(face)
    kind = surface.GetType()
    flip = face.Orientation() == reversed_
    props = K["GProp_GProps"]()
    K["BRepGProp"].SurfaceProperties_s(face, props)
    info = {"kind": "other", "area": props.Mass()}

    def vec(d):
        return [d.X(), d.Y(), d.Z()]

    if kind == T.GeomAbs_Plane:
        normal = vec(surface.Plane().Axis().Direction())
        info.update(kind="plane", normal=[-c for c in normal] if flip else normal)
        return info
    if kind == T.GeomAbs_Cylinder:
        info["kind"], axis, radius = "cylinder", surface.Cylinder().Axis(), surface.Cylinder().Radius()
    elif kind == T.GeomAbs_Cone:
        cone = surface.Cone()
        info["kind"], axis, radius = "cone", cone.Axis(), cone.RefRadius()
        info["semi_angle"] = cone.SemiAngle()
    elif kind == T.GeomAbs_Sphere:
        info["kind"], axis, radius = "sphere", surface.Sphere().Position().Axis(), surface.Sphere().Radius()
    elif kind == T.GeomAbs_Torus:
        info["kind"], axis, radius = "torus", surface.Torus().Axis(), surface.Torus().MajorRadius()
    else:
        info["kind"] = {T.GeomAbs_BSplineSurface: "bspline", T.GeomAbs_BezierSurface: "bezier",
                        T.GeomAbs_SurfaceOfRevolution: "revolution",
                        T.GeomAbs_SurfaceOfExtrusion: "extrusion",
                        T.GeomAbs_OffsetSurface: "offset"}.get(kind, "other")
        return info
    origin, direction = axis.Location(), axis.Direction()
    info.update(origin=[origin.X(), origin.Y(), origin.Z()], axis=vec(direction), radius=radius)
    # Away from the axis or toward it, at the middle of the face.
    u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
    p, du, dv = K["gp_Pnt"](), K["gp_Vec"](), K["gp_Vec"]()
    surface.D1((u0 + u1) / 2, (v0 + v1) / 2, p, du, dv)
    n = du.Crossed(dv)
    if flip:
        n.Reverse()
    axis_vec = K["gp_Vec"](direction)
    rel = K["gp_Vec"](origin, p)
    radial = rel.Subtracted(axis_vec.Multiplied(rel.Dot(axis_vec)))
    info["outward"] = bool(n.Dot(radial) >= 0)
    return info


def cam_mesh(path):
    """The read_step reply: the part's fine mesh, float64, with its faces."""
    t = time.perf_counter()
    shape = read_step_file(path)
    read_s = time.perf_counter() - t
    t = time.perf_counter()
    pts, tris, face_ids, faces = mesh(shape, _cam_face_info, CAM_LINEAR_DEFLECTION, CAM_ANGULAR_DEFLECTION)
    if not tris:
        raise InputError("The kernel made no mesh from this STEP file.")
    return {"mesh": {"points": _b64("d", pts), "triangles": _b64("I", tris), "face_ids": _b64("I", face_ids)},
            "faces": faces, "units": "mm", "triangle_count": len(tris) // 3,
            "timings": {"read_s": read_s, "mesh_s": time.perf_counter() - t},
            "memory_mb": peak_memory_mb()}


# -- requests ---------------------------------------------------------------------


def handle(request):
    op = request.get("op")
    if op == "ping":
        return {"version": kernel_version(), "memory_mb": peak_memory_mb()}
    if op == "read_step":
        return cam_mesh(request.get("path"))
    if op != "build":
        raise InputError(f"Unknown request {op!r}.")
    timings = {}
    t = time.perf_counter()
    design = request.get("design")
    plate, features = check_design(design)
    ops = check_model3d(design.get("model3d"))
    base3d = design.get("base3d", "design")
    if base3d not in ("empty", "design"):
        raise InputError("The 3D start is empty or design.")
    bodies = build_bodies(plate, features, ops, base3d)
    shape = compound([solid for _name, solid in bodies])
    if shape is None:
        # An empty part: nothing to show or export yet.
        if request.get("step") is not None:
            raise InputError("The part is empty: sketch and extrude something first.")
        timings["build_s"] = time.perf_counter() - t
        reply = {"volume_mm3": 0.0, "empty": True, "timings": timings, "memory_mb": peak_memory_mb(), "faces": [],
                 "bodies": []}
        if request.get("mesh", True):
            reply["mesh"] = {"points": "", "triangles": "", "face_ids": "", "edge_points": "", "edge_counts": [],
                             "edge_mids": ""}
            reply["triangle_count"] = 0
        return reply
    if K["BRepCheck_Analyzer"](shape).IsValid() is False:
        raise InputError("The kernel made an invalid solid from this design.")
    timings["build_s"] = time.perf_counter() - t
    reply = {"volume_mm3": volume(shape),
             "bodies": [{"name": name, "volume_mm3": volume(solid)} for name, solid in bodies]}
    if request.get("mesh", True):
        t = time.perf_counter()
        pts, tris, face_ids, faces = mesh(shape)
        # Which body each face and edge is on (the Browser hides one body):
        # the compound holds the bodies in order, so its faces come body
        # by body; the edges are listed body by body.
        face_bodies = [i for i, (_name, solid) in enumerate(bodies) for _f in range(_face_count(solid))]
        if len(face_bodies) == len(faces):
            for face, body in zip(faces, face_bodies):
                face["body"] = body
        epts, counts, mids, edge_bodies, edge_faces, edge_chains = [], [], [], [], [], []
        face_base = chain_base = 0
        for i, (_name, solid) in enumerate(bodies):
            links = {}
            p, c, m = edges(solid, links)
            epts += p
            counts += c
            mids += m
            edge_bodies += [i] * len(c)
            # Numbered in the whole part: the bodies' faces come in order.
            edge_faces += [[face_base + f for f in fs] for fs in links["faces"]]
            edge_chains += [chain_base + n for n in links["chains"]]
            face_base += _face_count(solid)
            chain_base += len(c)
        timings["mesh_s"] = time.perf_counter() - t
        reply["mesh"] = {"points": _b64("f", pts), "triangles": _b64("I", tris),
                         "face_ids": _b64("I", face_ids),
                         "edge_points": _b64("f", epts), "edge_counts": counts,
                         "edge_mids": _b64("d", mids), "edge_bodies": edge_bodies,
                         "edge_faces": edge_faces, "edge_chains": edge_chains}
        # Each node-made Fillet / Chamfer's input body's edges (middle
        # points, numbered from 1 in this order): the numbers the view
        # shows while that node is selected.
        node_edges = {op["node"]: op["_input_mids"] for op in ops if op.get("node") and "_input_mids" in op}
        if node_edges:
            reply["mesh"]["node_edges"] = node_edges
        reply["faces"] = faces
        reply["triangle_count"] = len(tris) // 3
    step = request.get("step")
    if step is not None:
        if not isinstance(step, str) or len(step) > 1024 or "\x00" in step:
            raise InputError("Bad STEP file name.")
        t = time.perf_counter()
        reply["step_bytes"] = write_step(shape, step, str(request.get("name", "part")))
        reply["step"] = step
        timings["step_s"] = time.perf_counter() - t
    reply["timings"] = timings
    reply["memory_mb"] = peak_memory_mb()
    return reply


def memory_limit_mb():
    """A quarter of the computer's memory, 800 to 2000 MB: room for the
    largest designs the limits above allow (~250 MB is typical), and far
    from what the controller and LinuxCNC need."""
    try:
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e6
    except (AttributeError, OSError, ValueError):  # Windows: no sysconf
        return 2000.0
    return max(800.0, min(2000.0, total * 0.25))


def be_gentle():
    """Lower this process's CPU priority and offer it first to Linux's
    out-of-memory killer (oom_score_adj 1000), so that if memory runs out
    anyway the kernel worker goes, not the controller. Both only lower
    this process's standing, so they need no privilege. On Windows the
    client starts it below normal priority instead."""
    if hasattr(os, "nice"):
        try:
            os.nice(NICE)
        except OSError:
            pass
    try:
        with open("/proc/self/oom_score_adj", "w", encoding="ascii") as f:
            f.write("1000")
    except OSError:
        pass


def _watch_memory(limit_mb):
    """End the worker (exit EXIT_MEMORY, a line on stderr) when its resident
    memory passes `limit_mb`; the client tells the operator why. Linux
    only (/proc); elsewhere the computer has room enough."""
    import threading

    if not os.path.exists("/proc/self/statm"):
        return
    page = os.sysconf("SC_PAGE_SIZE")

    def watch():
        while True:
            time.sleep(MEMORY_CHECK_S)
            try:
                with open("/proc/self/statm", encoding="ascii") as f:
                    rss = int(f.read().split()[1]) * page / 1e6
            except (OSError, ValueError, IndexError):
                return
            if rss > limit_mb:
                sys.stderr.write(f"memory limit: {rss:.0f} MB used, limit {limit_mb:.0f} MB\n")
                sys.stderr.flush()
                os._exit(EXIT_MEMORY)

    threading.Thread(target=watch, daemon=True, name="memory-watch").start()


def _parent_alive(pid):
    if os.name == "nt":
        import ctypes

        synchronize = 0x00100000
        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(synchronize, False, pid)
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) != 0  # 0: it has ended
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def parse_args(argv):
    """{"parent": pid or None, "kernel_path": folder or None} from
    `[--kernel-path <folder>] --parent <pid>`; anything else is ignored
    (the worker still answers, without those)."""
    args, rest = {"parent": None, "kernel_path": None}, list(argv[1:])
    while len(rest) >= 2:
        flag, value = rest.pop(0), rest.pop(0)
        if flag == "--parent" and value.isdigit():
            args["parent"] = int(value)
        elif flag == "--kernel-path":
            args["kernel_path"] = value
    return args


def root_only(path):
    """`path` and every folder above it are owned by root and writable by
    nobody else (no symlinks). Same check as client.root_only, repeated
    here: this process doesn't take its command line on trust either."""
    if os.name == "nt" or not hasattr(os, "geteuid") or not os.path.isabs(path):
        return False
    part = os.path.normpath(path)
    while True:
        try:
            info = os.lstat(part)
        except OSError:
            return False
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            return False
        parent = os.path.dirname(part)
        if parent == part:
            return True
        part = parent


def use_kernel_path(folder):
    """The machine-wide kernel (pip --target folder, see client.py): first
    on this process's import path, so its VTK wins over the system one.
    Only here, never in the app."""
    if folder is None:
        return
    if not root_only(folder):
        raise RuntimeError(f"{folder} is not a root-owned, read-only kernel folder")
    sys.path.insert(0, os.path.normpath(folder))


def _watch_parent(pid):
    """Exit when the app that started this worker is gone (it crashed or was
    killed): a closed pipe isn't always seen (the venv's python.exe is a
    launcher with a child), and a left-over kernel would hold memory."""
    import threading

    if pid is None:
        return

    def watch():
        while True:
            time.sleep(2.0)
            if not _parent_alive(pid):
                os._exit(0)

    threading.Thread(target=watch, daemon=True, name="parent-watch").start()


def main():
    args = parse_args(sys.argv)
    _watch_parent(args["parent"])
    be_gentle()
    limit_mb = memory_limit_mb()
    _watch_memory(limit_mb)
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())  # OCCT's prints go to stderr
    sys.stdout = sys.stderr

    def send(obj):
        protocol.write(json.dumps(obj, separators=(",", ":")) + "\n")
        protocol.flush()

    try:
        use_kernel_path(args["kernel_path"])
        load_s = load_kernel()
    except Exception as exc:  # noqa: BLE001 - reported to the app, then exit
        send({"ready": False, "error": f"The CAD kernel can't load: {exc}"})
        return 2
    send({"ready": True, "version": kernel_version(), "load_s": load_s, "memory_mb": peak_memory_mb(),
          "memory_limit_mb": limit_mb})

    stdin = sys.stdin.buffer
    while True:
        line = stdin.readline(MAX_REQUEST_BYTES + 1)
        if not line:
            return 0
        if len(line) > MAX_REQUEST_BYTES:
            send({"id": None, "ok": False, "error": "Request too large."})
            return 1  # the rest of that line can't be resynchronised
        rid = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise InputError("A request is a JSON object.")
            rid = request.get("id")
            if not isinstance(rid, int):
                raise InputError("A request needs an integer id.")
            send({"id": rid, "ok": True, **handle(request)})
        except InputError as exc:
            send({"id": rid, "ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001 - a kernel failure ends this request only
            send({"id": rid, "ok": False, "error": f"Kernel error: {type(exc).__name__}: {exc}"})


if __name__ == "__main__":
    sys.exit(main())

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Read a STEP file (ISO 10303-21, AP203/AP214/AP242 B-rep) into a
triangle mesh.

Written here rather than taken from Open CASCADE: OCC bindings are a large
native dependency with no package for every machine this runs on (the
Raspberry Pi). Parts milled from the top on a router are prismatic, and
CAD exports them with analytic surfaces, so this reader covers:

- surfaces: plane, cylinder, cone, sphere, torus
- edges: line, circle, ellipse, polyline, B-spline (rational or not)
- solids: manifold solid B-rep, B-rep with voids, shell-based surface model
- units: millimetre, metre, inch (the file's LENGTH_UNIT)

A face on a free-form (B-spline) surface is refused with a clear message:
the CAM never guesses at a surface it can't read.

A file is untrusted input (from a USB stick), so it is size-limited, read
with a tokenizer that never evaluates anything, and resolved without
recursion on entity references beyond fixed shapes.

Each face is triangulated in its own (u, v) parameter space: the boundary
loops are sampled to a chord tolerance, mapped to (u, v), triangulated
there (VTK's contour triangulator handles the holes), refined on curved
surfaces, then mapped back to 3D.
"""

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

# A router part is a few MB at most; tokens take ~20x the file in memory.
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_ENTITIES = 2_000_000
MAX_TRIANGLES = 2_000_000
_MAX_NESTING = 32
# Chord tolerance of curved edges and surfaces (mm): well under a router's
# accuracy, and few enough triangles for the Raspberry Pi.
CHORD_TOLERANCE = 0.02
_MAX_ARC_STEP = math.radians(10)
_MIN_ARC_STEP = math.radians(1)


class StepError(ValueError):
    """The file can't be read; the message is fit to show the operator."""


# -- Part 21 tokenizer and parser ------------------------------------------


class Ref(int):
    """A reference to another entity (#123)."""


class Enum(str):
    """An enumeration value (.T., .MILLI., ...), stored without the dots."""


_TOKEN = re.compile(
    r"""
    (?P<ws>\s+)
  | (?P<comment>/\*.*?\*/)
  | (?P<string>'(?:[^']|'')*')
  | (?P<ref>\#\d+)
  | (?P<enum>\.[A-Za-z_][A-Za-z0-9_]*\.)
  | (?P<number>[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<keyword>!?[A-Za-z_][A-Za-z0-9_]*)
  | (?P<binary>"[0-9A-Fa-f]*")
  | (?P<punct>[(),=;*$])
    """,
    re.S | re.X,
)


def _tokens(text):
    pos = 0
    end = len(text)
    match = _TOKEN.match
    while pos < end:
        m = match(text, pos)
        if m is None:
            line = text.count("\n", 0, pos) + 1
            raise StepError(f"Unreadable STEP data at line {line}.")
        pos = m.end()
        kind = m.lastgroup
        if kind in ("ws", "comment"):
            continue
        yield kind, m.group(kind)


class _Parser:
    def __init__(self, tokens):
        self._tokens = tokens
        self._i = 0

    def _next(self):
        if self._i >= len(self._tokens):
            raise StepError("The STEP file ends in the middle of an entity.")
        token = self._tokens[self._i]
        self._i += 1
        return token

    def _peek(self):
        return self._tokens[self._i] if self._i < len(self._tokens) else (None, None)

    def _expect(self, value):
        kind, text = self._next()
        if text != value:
            raise StepError(f"Malformed STEP data: expected '{value}', found '{text}'.")

    def entities(self):
        result = {}
        while self._i < len(self._tokens):
            kind, text = self._next()
            if kind == "keyword" and text.upper() == "ENDSEC":
                self._expect(";")
                break
            if kind != "ref":
                raise StepError(f"Malformed STEP data: expected an entity, found '{text}'.")
            number = int(text[1:])
            self._expect("=")
            kind, text = self._peek()
            if text == "(":
                self._next()
                parts = []
                while self._peek()[1] != ")":
                    name = self._next()[1].upper()
                    parts.append((name, self._args(0)))
                self._next()
                entity = ("", parts)  # a complex entity: its parts, by name
            else:
                name = self._next()[1].upper()
                entity = (name, self._args(0))
            self._expect(";")
            result[number] = entity
            if len(result) > MAX_ENTITIES:
                raise StepError("The STEP file has too many entities.")
        return result

    def _args(self, depth):
        if depth > _MAX_NESTING:
            raise StepError("The STEP data is nested too deeply.")
        self._expect("(")
        values = []
        if self._peek()[1] == ")":
            self._next()
            return values
        while True:
            values.append(self._value(depth))
            kind, text = self._next()
            if text == ")":
                return values
            if text != ",":
                raise StepError(f"Malformed STEP data near '{text}'.")

    def _value(self, depth):
        kind, text = self._peek()
        if text == "(":
            return self._args(depth + 1)
        self._next()
        if kind == "ref":
            return Ref(int(text[1:]))
        if kind == "number":
            return float(text)
        if kind == "string":
            return text[1:-1].replace("''", "'")
        if kind == "enum":
            return Enum(text[1:-1].upper())
        if text in ("$", "*"):
            return None
        if kind == "keyword":  # a typed value, e.g. LENGTH_MEASURE(1.E-07)
            return (text.upper(), self._args(depth + 1))
        if kind == "binary":
            return text
        raise StepError(f"Malformed STEP data near '{text}'.")


def parse_entities(text):
    """{entity number: (TYPE, args)} from the DATA section of a STEP file.
    A complex entity's TYPE is "" and its args are [(TYPE, args), ...]."""
    head = text.lstrip()[:64].upper()
    if not head.startswith("ISO-10303-21"):
        raise StepError("This is not a STEP file (no ISO-10303-21 header).")
    match = re.search(r"\bDATA\s*(\([^;]*\))?\s*;", text)
    if match is None:
        raise StepError("The STEP file has no DATA section.")
    # Stop at the section's end: the trailer ("END-ISO-10303-21;") isn't
    # Part 21 data.
    end = re.compile(r"\bENDSEC\s*;").search(text, match.end())
    data = text[match.end():end.end() if end else len(text)]
    return _Parser(list(_tokens(data))).entities()


# -- Geometry -------------------------------------------------------------


def _unit(vector):
    v = np.asarray(vector, dtype=float)
    n = np.linalg.norm(v)
    if n < 1e-12:
        raise StepError("The STEP file has a zero-length direction.")
    return v / n


@dataclass(frozen=True)
class Frame:
    origin: np.ndarray
    x: np.ndarray
    y: np.ndarray
    z: np.ndarray


def _frame(origin, axis, ref):
    z = _unit(axis if axis is not None else (0.0, 0.0, 1.0))
    x = np.asarray(ref if ref is not None else (1.0, 0.0, 0.0), dtype=float)
    x = x - np.dot(x, z) * z
    if np.linalg.norm(x) < 1e-9:  # ref parallel to the axis: any perpendicular
        x = np.cross(z, (1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0))
    x = _unit(x)
    return Frame(np.asarray(origin, dtype=float), x, np.cross(z, x), z)


def _arc_step(radius):
    if radius <= CHORD_TOLERANCE:
        return _MAX_ARC_STEP
    step = 2.0 * math.acos(max(-1.0, 1.0 - CHORD_TOLERANCE / radius))
    return min(_MAX_ARC_STEP, max(_MIN_ARC_STEP, step))


class _Line:
    def sample(self, start, end, forward):
        return np.array([start, end])


class _Conic:
    """Circle (r1 == r2) or ellipse in its placement's XY plane."""

    def __init__(self, frame, r1, r2):
        self.frame, self.r1, self.r2 = frame, r1, r2

    def angle(self, p):
        d = np.asarray(p) - self.frame.origin
        return math.atan2(np.dot(d, self.frame.y) / self.r2, np.dot(d, self.frame.x) / self.r1)

    def point(self, t):
        f = self.frame
        t = np.asarray(t, dtype=float)[:, None]
        return f.origin + self.r1 * np.cos(t) * f.x + self.r2 * np.sin(t) * f.y

    def sample(self, start, end, forward):
        a0, a1 = self.angle(start), self.angle(end)
        closed = np.linalg.norm(np.asarray(start) - np.asarray(end)) < 1e-7
        if forward:
            sweep = (a1 - a0) % (2 * math.pi)
        else:
            sweep = -((a0 - a1) % (2 * math.pi))
        if closed or abs(sweep) < 1e-9:
            sweep = 2 * math.pi if forward else -2 * math.pi
        n = max(2, int(math.ceil(abs(sweep) / _arc_step(max(self.r1, self.r2)))))
        points = self.point(a0 + sweep * np.linspace(0.0, 1.0, n + 1))
        points[0], points[-1] = start, end  # exactly the vertices: loops close
        return points


class _Polyline:
    def __init__(self, points):
        self.points = np.asarray(points, dtype=float)

    def sample(self, start, end, forward):
        i0 = int(np.argmin(np.linalg.norm(self.points - start, axis=1)))
        i1 = int(np.argmin(np.linalg.norm(self.points - end, axis=1)))
        step = 1 if i1 >= i0 else -1
        points = self.points[i0:i1 + step if i1 + step >= 0 else None:step]
        if len(points) < 2:
            return np.array([start, end])
        points = points.copy()
        points[0], points[-1] = start, end
        return points


class _BSpline:
    """A B-spline curve, sampled densely once; an edge takes the part of it
    between its two vertices."""

    def __init__(self, degree, controls, knots, weights=None):
        controls = np.asarray(controls, dtype=float)
        if degree < 1 or len(controls) <= degree or len(knots) != len(controls) + degree + 1:
            raise StepError("The STEP file has an invalid B-spline curve.")
        self.points = self._evaluate(degree, controls, np.asarray(knots, float), weights)

    @staticmethod
    def _evaluate(p, controls, knots, weights):
        if weights is not None:
            w = np.asarray(weights, dtype=float)[:, None]
            controls = np.hstack([controls * w, w])
        lo, hi = knots[p], knots[len(knots) - p - 1]
        spans = max(1, len(controls) - p)
        ts = np.linspace(lo, hi, min(4000, 48 * spans + 1))
        out = []
        for t in ts:  # de Boor
            k = int(np.searchsorted(knots, t, side="right") - 1)
            k = min(max(k, p), len(controls) - 1)
            d = [controls[j + k - p].copy() for j in range(p + 1)]
            for r in range(1, p + 1):
                for j in range(p, r - 1, -1):
                    i = j + k - p
                    denom = knots[i + p - r + 1] - knots[i]
                    alpha = 0.0 if denom == 0 else (t - knots[i]) / denom
                    d[j] = (1.0 - alpha) * d[j - 1] + alpha * d[j]
            out.append(d[p])
        out = np.asarray(out)
        if weights is not None:
            out = out[:, :3] / out[:, 3:4]
        return out

    def sample(self, start, end, forward):
        pts = self.points
        i0 = int(np.argmin(np.linalg.norm(pts - start, axis=1)))
        i1 = int(np.argmin(np.linalg.norm(pts - end, axis=1)))
        closed = np.linalg.norm(np.asarray(start) - np.asarray(end)) < 1e-7
        if closed:
            seq = np.vstack([pts[i0:], pts[1:i0 + 1]]) if forward else \
                np.vstack([pts[i0::-1], pts[-2:i0 - 1 if i0 else None:-1]])
        elif forward:
            seq = pts[i0:i1 + 1] if i1 >= i0 else np.vstack([pts[i0:], pts[1:i1 + 1]])
        else:
            seq = pts[i0:i1 - 1 if i1 else None:-1] if i0 >= i1 else \
                np.vstack([pts[i0::-1], pts[-2:i1 - 1 if i1 else None:-1]])
        if len(seq) < 2:
            return np.array([start, end])
        seq = seq.copy()
        seq[0], seq[-1] = start, end
        return seq


# Surfaces: u, v parameters; normals point the surface's own way (the face
# flips them with its same_sense flag).


class _Plane:
    kind = "plane"
    periodic_u = periodic_v = False

    def __init__(self, frame):
        self.frame = frame

    def to_uv(self, p):
        d = p - self.frame.origin
        return np.column_stack([d @ self.frame.x, d @ self.frame.y])

    def from_uv(self, uv):
        f = self.frame
        return f.origin + uv[:, :1] * f.x + uv[:, 1:2] * f.y

    def normal(self, uv):
        return np.tile(self.frame.z, (len(uv), 1))

    def steps(self):
        return None, None

    def scale(self, uv):
        return 1.0, 1.0


class _Revolved:
    """Shared by the surfaces of revolution about the frame's Z axis."""

    periodic_u = True
    periodic_v = False

    def __init__(self, frame):
        self.frame = frame

    def _local(self, p):
        d = p - self.frame.origin
        return d @ self.frame.x, d @ self.frame.y, d @ self.frame.z

    def _radial(self, u):
        f = self.frame
        return np.cos(u)[:, None] * f.x + np.sin(u)[:, None] * f.y


class _Cylinder(_Revolved):
    kind = "cylinder"

    def __init__(self, frame, radius):
        super().__init__(frame)
        self.radius = radius

    def to_uv(self, p):
        x, y, z = self._local(p)
        return np.column_stack([np.arctan2(y, x), z])

    def from_uv(self, uv):
        return (self.frame.origin + self.radius * self._radial(uv[:, 0])
                + uv[:, 1:2] * self.frame.z)

    def normal(self, uv):
        return self._radial(uv[:, 0])

    def steps(self):
        return _arc_step(self.radius), None

    def scale(self, uv):
        return max(self.radius, 1e-3), 1.0


class _Cone(_Revolved):
    kind = "cone"

    def __init__(self, frame, radius, semi_angle):
        super().__init__(frame)
        self.radius, self.angle = radius, semi_angle

    def to_uv(self, p):
        x, y, z = self._local(p)
        return np.column_stack([np.arctan2(y, x), z])

    def _r(self, v):
        return self.radius + v * math.tan(self.angle)

    def from_uv(self, uv):
        r = self._r(uv[:, 1])[:, None]
        return self.frame.origin + r * self._radial(uv[:, 0]) + uv[:, 1:2] * self.frame.z

    def normal(self, uv):
        return (math.cos(self.angle) * self._radial(uv[:, 0])
                - math.sin(self.angle) * self.frame.z)

    def apex_v(self):
        t = math.tan(self.angle)
        return -self.radius / t if abs(t) > 1e-12 else None

    def steps(self):
        return _arc_step(self.radius), None

    def scale(self, uv):
        return max(abs(self._r(float(np.mean(uv[:, 1])))), 1e-3), 1.0


class _Sphere(_Revolved):
    kind = "sphere"

    def __init__(self, frame, radius):
        super().__init__(frame)
        self.radius = radius

    def to_uv(self, p):
        x, y, z = self._local(p)
        return np.column_stack([np.arctan2(y, x), np.arcsin(np.clip(z / self.radius, -1, 1))])

    def from_uv(self, uv):
        cv = np.cos(uv[:, 1:2])
        return (self.frame.origin + self.radius * cv * self._radial(uv[:, 0])
                + self.radius * np.sin(uv[:, 1:2]) * self.frame.z)

    def normal(self, uv):
        cv = np.cos(uv[:, 1:2])
        return cv * self._radial(uv[:, 0]) + np.sin(uv[:, 1:2]) * self.frame.z

    def steps(self):
        step = _arc_step(self.radius)
        return step, step

    def scale(self, uv):
        return self.radius, self.radius


class _Torus(_Revolved):
    kind = "torus"
    periodic_v = True

    def __init__(self, frame, major, minor):
        super().__init__(frame)
        self.major, self.minor = major, minor

    def to_uv(self, p):
        x, y, z = self._local(p)
        u = np.arctan2(y, x)
        return np.column_stack([u, np.arctan2(z, np.hypot(x, y) - self.major)])

    def from_uv(self, uv):
        r = self.major + self.minor * np.cos(uv[:, 1:2])
        return (self.frame.origin + r * self._radial(uv[:, 0])
                + self.minor * np.sin(uv[:, 1:2]) * self.frame.z)

    def normal(self, uv):
        return (np.cos(uv[:, 1:2]) * self._radial(uv[:, 0])
                + np.sin(uv[:, 1:2]) * self.frame.z)

    def steps(self):
        return _arc_step(self.major + self.minor), _arc_step(self.minor)

    def scale(self, uv):
        return self.major + self.minor, self.minor


# -- The model ------------------------------------------------------------


@dataclass
class Face:
    """One B-rep face. `normal` is the outward normal of a planar face;
    `axis`/`origin`/`radius` describe a cylinder or cone; `outward` is True
    when the face's normal points away from its axis (a boss), False when
    it points at it (a hole)."""

    index: int
    kind: str
    normal: np.ndarray = None
    origin: np.ndarray = None
    axis: np.ndarray = None
    radius: float = 0.0
    outward: bool = True
    area: float = 0.0


@dataclass
class Mesh:
    vertices: np.ndarray        # (N, 3) mm
    triangles: np.ndarray       # (M, 3) vertex indices
    triangle_face: np.ndarray   # (M,) index into faces
    faces: list = field(default_factory=list)
    name: str = ""
    warnings: list = field(default_factory=list)

    @property
    def bounds(self):
        return self.vertices.min(axis=0), self.vertices.max(axis=0)


class _Reader:
    def __init__(self, entities):
        self.e = entities
        self.scale = self._length_scale()
        self._edge_cache = {}
        self.warnings = []

    # entity access

    def get(self, ref, *types):
        if not isinstance(ref, Ref) or ref not in self.e:
            raise StepError(f"The STEP file refers to a missing entity (#{ref}).")
        name, args = self.e[ref]
        if types and name not in types:
            raise StepError(f"The STEP file has a {name or 'complex entity'} "
                            f"where a {' or '.join(types)} is expected (#{ref}).")
        return name, args

    def complex_part(self, ref, part):
        name, args = self.e.get(ref, ("", []))
        if name == part:
            return args
        if name == "":
            for n, a in args:
                if n == part:
                    return a
        return None

    def _length_scale(self):
        for name, args in self.e.values():
            parts = args if name == "" else [(name, args)]
            names = {n for n, _ in parts}
            if "LENGTH_UNIT" not in names:
                continue
            for n, a in parts:
                if n == "SI_UNIT" and len(a) >= 2 and a[1] == "METRE":
                    prefix = {None: 1000.0, "MILLI": 1.0, "CENTI": 10.0, "DECI": 100.0,
                              "KILO": 1e6, "MICRO": 1e-3}
                    if a[0] not in prefix:
                        raise StepError(f"Unsupported length unit prefix: {a[0]}.")
                    return prefix[a[0]]
                if n == "CONVERSION_BASED_UNIT":
                    label = str(a[0]).strip().upper() if a else ""
                    if label in ("INCH", "IN"):
                        return 25.4
                    if label in ("FOOT", "FT"):
                        return 304.8
                    if label in ("MILLIMETRE", "MILLIMETER", "MM"):
                        return 1.0
                    raise StepError(f"Unsupported length unit: {label or 'unnamed'}.")
        return 1.0  # no unit given: STEP's usual millimetre

    # points and placements

    def point(self, ref):
        _, args = self.get(ref, "CARTESIAN_POINT")
        coords = [float(c) for c in args[1]]
        coords += [0.0] * (3 - len(coords))
        return np.array(coords[:3]) * self.scale

    def direction(self, ref):
        if ref is None:
            return None
        _, args = self.get(ref, "DIRECTION")
        coords = [float(c) for c in args[1]] + [0.0, 0.0]
        return _unit(coords[:3])

    def frame(self, ref):
        _, args = self.get(ref, "AXIS2_PLACEMENT_3D")
        return _frame(self.point(args[1]), self.direction(args[2]), self.direction(args[3]))

    def vertex(self, ref):
        _, args = self.get(ref, "VERTEX_POINT")
        return self.point(args[1])

    # curves

    def curve(self, ref, depth=0):
        name, args = self.e.get(ref, (None, None))
        if name in ("SURFACE_CURVE", "SEAM_CURVE", "INTERSECTION_CURVE"):
            if depth > 4:  # a curve wrapping itself: a crafted or broken file
                raise StepError(f"The STEP file has a curve that refers to itself (#{ref}).")
            return self.curve(args[1], depth + 1)
        if name == "LINE":
            return _Line()
        if name == "CIRCLE":
            r = float(args[2]) * self.scale
            return _Conic(self.frame(args[1]), r, r)
        if name == "ELLIPSE":
            return _Conic(self.frame(args[1]), float(args[2]) * self.scale,
                          float(args[3]) * self.scale)
        if name == "POLYLINE":
            return _Polyline([self.point(p) for p in args[1]])
        if name == "B_SPLINE_CURVE_WITH_KNOTS":
            return self._bspline(args[1], args[2], args[6], args[7], None)
        if name == "":
            spline = self.complex_part(ref, "B_SPLINE_CURVE")
            knots = self.complex_part(ref, "B_SPLINE_CURVE_WITH_KNOTS")
            rational = self.complex_part(ref, "RATIONAL_B_SPLINE_CURVE")
            if spline is not None and knots is not None:
                return self._bspline(spline[0], spline[1], knots[0], knots[1],
                                     rational[0] if rational else None)
        raise StepError(f"Unsupported edge curve: {name or 'complex entity'} (#{ref}).")

    def _bspline(self, degree, controls, mults, knots, weights):
        expanded = []
        for m, k in zip(mults, knots):
            expanded += [float(k)] * int(m)
        return _BSpline(int(degree), [self.point(p) for p in controls], expanded, weights)

    def edge_points(self, ref):
        """Points of an EDGE_CURVE from its start vertex to its end."""
        if ref in self._edge_cache:
            return self._edge_cache[ref]
        _, args = self.get(ref, "EDGE_CURVE")
        start, end = self.vertex(args[1]), self.vertex(args[2])
        points = self.curve(args[3]).sample(start, end, args[4] != "F")
        self._edge_cache[ref] = points
        return points

    def loop(self, ref):
        """A face boundary's points in order (not repeating the first), or
        None for a degenerate loop (a single vertex: a cone's apex)."""
        name, args = self.get(ref, "EDGE_LOOP", "VERTEX_LOOP", "POLY_LOOP")
        if name == "VERTEX_LOOP":
            return None
        if name == "POLY_LOOP":
            return np.array([self.point(p) for p in args[1]])
        chunks = []
        for oriented in args[1]:
            _, oe = self.get(oriented, "ORIENTED_EDGE")
            pts = self.edge_points(oe[3])
            chunks.append(pts if oe[4] != "F" else pts[::-1])
        if not chunks:
            return None
        points = np.vstack([c[:-1] for c in chunks])
        return points if len(points) >= 2 else None

    # surfaces

    def surface(self, ref):
        name, args = self.e.get(ref, (None, None))
        if name == "PLANE":
            return _Plane(self.frame(args[1]))
        if name == "CYLINDRICAL_SURFACE":
            return _Cylinder(self.frame(args[1]), float(args[2]) * self.scale)
        if name == "CONICAL_SURFACE":
            return _Cone(self.frame(args[1]), float(args[2]) * self.scale,
                         self._angle(args[3]))
        if name == "SPHERICAL_SURFACE":
            return _Sphere(self.frame(args[1]), float(args[2]) * self.scale)
        if name == "TOROIDAL_SURFACE":
            return _Torus(self.frame(args[1]), float(args[2]) * self.scale,
                          float(args[3]) * self.scale)
        kind = (name or "complex surface").replace("_", " ").lower()
        raise StepError(
            f"This part has a free-form surface ({kind}, #{ref}). ncCam reads flat, "
            "cylindrical, conical, spherical and toroidal faces only."
        )

    def _angle(self, value):
        value = float(value)
        for name, args in self.e.values():
            parts = args if name == "" else [(name, args)]
            names = {n for n, _ in parts}
            if "PLANE_ANGLE_UNIT" in names and "CONVERSION_BASED_UNIT" in names:
                return math.radians(value)  # degrees
        return value

    # faces

    def faces(self):
        """(face ref, surface ref, same_sense, [bound refs]) for every face of
        every solid/shell in the file."""
        shells = []
        for number, (name, args) in self.e.items():
            if name in ("MANIFOLD_SOLID_BREP", "BREP_WITH_VOIDS"):
                shells.append(args[1])
                if name == "BREP_WITH_VOIDS":
                    shells.extend(args[2])
            elif name == "SHELL_BASED_SURFACE_MODEL":
                shells.extend(args[1])
        seen = set()
        out = []
        for shell in shells:
            sname, sargs = self.get(shell, "CLOSED_SHELL", "OPEN_SHELL", "ORIENTED_CLOSED_SHELL")
            if sname == "ORIENTED_CLOSED_SHELL":
                sname, sargs = self.get(sargs[2], "CLOSED_SHELL")
            for face in sargs[1]:
                if face in seen:
                    continue
                seen.add(face)
                fname, fargs = self.get(face, "ADVANCED_FACE", "FACE_SURFACE")
                out.append((face, fargs[2], fargs[3] != "F", fargs[1]))
        if not out:
            raise StepError("The STEP file has no solid or surface to machine.")
        return out


def _unwrap_loop(uv, periodic_u, periodic_v):
    """Make a periodic parameter continuous along a loop; returns (uv,
    winding), winding being the number of turns the loop makes in u."""
    uv = uv.copy()
    winding = 0
    for col, periodic in ((0, periodic_u), (1, periodic_v)):
        if not periodic:
            continue
        uv[:, col] = np.unwrap(uv[:, col])
        closing = uv[0, col] - uv[-1, col]
        jump = closing - (math.atan2(math.sin(closing), math.cos(closing)))
        if col == 0:
            winding = int(round(-jump / (2 * math.pi)))
    return uv, winding


def _triangulate(loops):
    """Triangles (K, 3) of indices into the stacked loop points, for 2D
    polygons with holes. VTK's contour triangulator finds which loop is a
    hole itself."""
    import vtk  # noqa: PLC0415 - heavy; only needed here

    points = vtk.vtkPoints()
    lines = vtk.vtkCellArray()
    offset = 0
    for loop in loops:
        n = len(loop)
        for u, v in loop:
            points.InsertNextPoint(float(u), float(v), 0.0)
        lines.InsertNextCell(n + 1)
        for i in range(n):
            lines.InsertCellPoint(offset + i)
        lines.InsertCellPoint(offset)
        offset += n
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(lines)
    tri = vtk.vtkContourTriangulator()
    tri.SetInputData(poly)
    tri.Update()
    out = tri.GetOutput()
    polys = out.GetPolys()
    ids = vtk.vtkIdList()
    triangles = []
    polys.InitTraversal()
    # The output has its own point list (same order as the input's).
    mapping = None
    if out.GetNumberOfPoints() != offset:
        out_pts = np.array([out.GetPoint(i)[:2] for i in range(out.GetNumberOfPoints())])
        in_pts = np.vstack(loops)
        mapping = [int(np.argmin(np.sum((in_pts - p) ** 2, axis=1))) for p in out_pts]
    while polys.GetNextCell(ids):
        cell = [ids.GetId(i) for i in range(ids.GetNumberOfIds())]
        if mapping is not None:
            cell = [mapping[i] for i in cell]
        for i in range(1, len(cell) - 1):  # fan, in case of a polygon cell
            triangles.append((cell[0], cell[i], cell[i + 1]))
    return np.array(triangles, dtype=np.int64).reshape(-1, 3)


def _signed_area(loop):
    x, y = loop[:, 0], loop[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _triangulate_curved(loops, scale, steps):
    """(uv, triangles) for a curved face: a constrained Delaunay
    triangulation in (u, v) scaled to millimetres, so a cylinder's strip
    pairs facing boundary points instead of fanning across the face (which
    the contour triangulator does, and which then needs many splits).
    Doubly curved faces get interior points too."""
    import vtk  # noqa: PLC0415

    su, sv = scale
    scaled = [loop * [su, sv] for loop in loops]
    outer = max(range(len(scaled)), key=lambda i: abs(_signed_area(scaled[i])))
    oriented = []
    for i, loop in enumerate(scaled):
        ccw = _signed_area(loop) > 0
        # vtkDelaunay2D: the outer boundary counterclockwise, holes clockwise.
        oriented.append(loop if ccw == (i == outer) else loop[::-1])
    uv = np.vstack(oriented)
    if steps[0] is not None and steps[1] is not None:
        lo, hi = uv.min(axis=0), uv.max(axis=0)
        du, dv = steps[0] * su, steps[1] * sv
        gu = np.arange(lo[0] + du / 2, hi[0], du)
        gv = np.arange(lo[1] + dv / 2, hi[1], dv)
        if len(gu) * len(gv) <= 200_000:
            grid = np.array([(u, v) for u in gu for v in gv]).reshape(-1, 2)
            uv = np.vstack([uv, grid])
    points = vtk.vtkPoints()
    for u, v in uv:
        points.InsertNextPoint(float(u), float(v), 0.0)
    polys = vtk.vtkCellArray()
    offset = 0
    for loop in oriented:
        polys.InsertNextCell(len(loop))
        for i in range(len(loop)):
            polys.InsertCellPoint(offset + i)
        offset += len(loop)
    cloud = vtk.vtkPolyData()
    cloud.SetPoints(points)
    source = vtk.vtkPolyData()
    source.SetPoints(points)
    source.SetPolys(polys)
    delaunay = vtk.vtkDelaunay2D()
    delaunay.SetInputData(cloud)
    delaunay.SetSourceData(source)
    delaunay.Update()
    out = delaunay.GetOutput()
    ids = vtk.vtkIdList()
    triangles = []
    for c in range(out.GetNumberOfCells()):
        out.GetCellPoints(c, ids)
        if ids.GetNumberOfIds() == 3:
            triangles.append((ids.GetId(0), ids.GetId(1), ids.GetId(2)))
    return uv / [su, sv], np.array(triangles, dtype=np.int64).reshape(-1, 3)


def _refine(uv, triangles, step_u, step_v):
    """Split triangles until no edge spans more than the surface's angular
    step, so a curved face follows its surface, not just its boundary."""
    if step_u is None and step_v is None:
        return uv, triangles
    uv = list(map(tuple, uv))
    tris = [tuple(t) for t in triangles]
    midpoints = {}

    def mid(a, b):
        key = (min(a, b), max(a, b))
        if key not in midpoints:
            pa, pb = uv[a], uv[b]
            uv.append(((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2))
            midpoints[key] = len(uv) - 1
        return midpoints[key]

    def excess(a, b):
        # How many steps the edge spans (> 1: too long).
        du = abs(uv[a][0] - uv[b][0]) / step_u if step_u else 0.0
        dv = abs(uv[a][1] - uv[b][1]) / step_v if step_v else 0.0
        return max(du, dv)

    # Longest-edge bisection: each split adds one triangle, so the count
    # grows with the surface's curvature, not exponentially.
    for _ in range(24):
        out = []
        split_any = False
        for a, b, c in tris:
            edges = ((excess(a, b), a, b, c), (excess(b, c), b, c, a), (excess(c, a), c, a, b))
            worst, p, q, r = max(edges)
            if worst > 1.0:
                m = mid(p, q)
                out += [(p, m, r), (m, q, r)]
                split_any = True
            else:
                out.append((a, b, c))
        tris = out
        if not split_any or len(tris) > MAX_TRIANGLES // 4:
            break
    return np.array(uv), np.array(tris, dtype=np.int64)


def _face_loops(reader, surface, bounds):
    """The face's boundary loops as (3D points, uv) pairs, periodic
    parameters made continuous, and loops that go once around a surface
    of revolution joined into one strip polygon."""
    loops3d, uvs, windings = [], [], []
    for bound in bounds:
        _, bargs = reader.get(bound, "FACE_BOUND", "FACE_OUTER_BOUND")
        pts = reader.loop(bargs[1])
        if pts is None:
            continue
        uv, winding = _unwrap_loop(surface.to_uv(pts), surface.periodic_u, surface.periodic_v)
        loops3d.append(pts)
        uvs.append(uv)
        windings.append(winding)
    around = [i for i, w in enumerate(windings) if w != 0]
    if not around:
        return uvs
    if len(around) > 2:
        raise StepError("A face goes around its surface more than twice; it can't be read.")
    strips = []
    for i in around:  # each as u ascending over one full turn
        uv = uvs[i] if windings[i] > 0 else uvs[i][::-1]
        start = int(np.argmin(np.mod(uv[:, 0], 2 * math.pi)))
        uv = np.vstack([uv[start:], uv[:start] + [2 * math.pi, 0.0]])
        uv = uv - [2 * math.pi * math.floor(uv[0, 0] / (2 * math.pi)), 0.0]
        strips.append(np.vstack([uv, uv[:1] + [2 * math.pi, 0.0]]))
    if len(strips) == 2:
        a, b = strips
        polygon = np.vstack([a, b[::-1]])
    else:  # one turn: closed by the cone's apex or the sphere's pole
        a = strips[0]
        if isinstance(surface, _Cone) and surface.apex_v() is not None:
            v_end = surface.apex_v()
        elif isinstance(surface, _Sphere):
            v_end = math.copysign(math.pi / 2, np.mean(a[:, 1]) or 1.0)
        else:
            raise StepError("A curved face has an open boundary; it can't be read.")
        polygon = np.vstack([a, [[a[-1, 0], v_end], [a[0, 0], v_end]]])
    others = [uvs[i] for i in range(len(uvs)) if i not in around]
    return [polygon] + others


def _dedupe(uv):
    keep = np.ones(len(uv), dtype=bool)
    keep[1:] = np.any(np.abs(np.diff(uv, axis=0)) > 1e-9, axis=1)
    if len(uv) > 1 and np.all(np.abs(uv[-1] - uv[0]) <= 1e-9):
        keep[-1] = False
    return uv[keep]


# Edge points above which a display model leaves a face unrefined.
_DISPLAY_REFINE_POINTS = 400


def read_step(path, skip_unsupported=False):
    """The part in `path` as a Mesh (millimetres). Raises StepError with a
    message for the operator when the file can't be used.

    `skip_unsupported` (display only, e.g. a fixture model for the Zones):
    faces on surfaces this reader can't follow (free-form B-spline...) are
    left out and counted in the mesh's warnings, instead of refusing the
    file. Never for ncCam: a part it can't read exactly must not be cut."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise StepError(f"Can't open {path.name}: {exc.strerror}.") from None
    if size > MAX_FILE_BYTES:
        raise StepError(f"{path.name} is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    text = path.read_bytes().decode("latin-1")
    mesh = mesh_from_text(text, skip_unsupported)
    mesh.name = path.stem
    return mesh


def mesh_from_text(text, skip_unsupported=False):
    reader = _Reader(parse_entities(text))
    all_vertices, all_triangles, triangle_face, faces = [], [], [], []
    count = 0
    skipped = 0
    unsupported = 0
    for face_ref, surface_ref, same_sense, bounds in reader.faces():
        try:
            surface = reader.surface(surface_ref)
        except StepError:
            if not skip_unsupported:
                raise
            unsupported += 1
            continue
        try:
            loops = [_dedupe(uv) for uv in _face_loops(reader, surface, bounds)]
            loops = [uv for uv in loops if len(uv) >= 3]
            if not loops:
                continue
            tris = np.zeros((0, 3), dtype=np.int64)
            if surface.kind != "plane":
                uv, tris = _triangulate_curved(loops, surface.scale(np.vstack(loops)),
                                               surface.steps())
            if len(tris) == 0:
                uv = np.vstack(loops)
                tris = _triangulate(loops)
        except StepError:
            if not skip_unsupported:
                raise
            unsupported += 1
            continue
        except Exception:  # noqa: BLE001 - a face VTK can't triangulate
            tris = np.zeros((0, 3), dtype=np.int64)
        if len(tris) == 0:
            skipped += 1
            continue
        # A display model (skip_unsupported) doesn't refine a face whose edges
        # are already finely sampled (a thread, a knurl: thousands of points):
        # refining those runs past a second each and millions of triangles,
        # for no visible gain. ncCam always refines (its height map needs it).
        if not (skip_unsupported and len(uv) > _DISPLAY_REFINE_POINTS):
            uv, tris = _refine(uv, tris, *surface.steps())
        xyz = surface.from_uv(uv)
        # Face normal: the surface's, flipped when the face runs against it.
        sign = 1.0 if same_sense else -1.0
        centroids = uv[tris].mean(axis=1)
        wanted = sign * surface.normal(centroids)
        geometric = np.cross(xyz[tris[:, 1]] - xyz[tris[:, 0]], xyz[tris[:, 2]] - xyz[tris[:, 0]])
        flip = np.einsum("ij,ij->i", geometric, wanted) < 0
        tris[flip] = tris[flip][:, ::-1]
        area = 0.5 * float(np.linalg.norm(geometric, axis=1).sum())

        index = len(faces)
        face = Face(index, surface.kind, area=area)
        if surface.kind == "plane":
            face.normal = sign * surface.frame.z
        else:
            face.origin = surface.frame.origin
            face.axis = surface.frame.z
            face.radius = getattr(surface, "radius", 0.0)
            face.outward = same_sense
        faces.append(face)
        all_vertices.append(xyz)
        all_triangles.append(tris + count)
        triangle_face.append(np.full(len(tris), index, dtype=np.int32))
        count += len(xyz)
        if sum(len(t) for t in all_triangles) > MAX_TRIANGLES:
            raise StepError("The part is too detailed to mesh (over 2 million triangles).")
    if not faces:
        raise StepError("No face of the part could be read."
                        + (f" {unsupported} are free-form surfaces." if unsupported else ""))
    mesh = Mesh(np.vstack(all_vertices), np.vstack(all_triangles), np.concatenate(triangle_face), faces)
    if skipped:
        mesh.warnings.append(f"{skipped} face(s) could not be meshed and are missing.")
    if unsupported:
        mesh.warnings.append(f"{unsupported} free-form face(s) are left out (shown as gaps).")
    return mesh

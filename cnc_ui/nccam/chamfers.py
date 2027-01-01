# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Chamfers: sloped faces a V-bit cuts in one pass along their lower edge.

A face is a chamfer when every one of its triangles has the same slope
(within CONSTANT_SLOPE): a tilted plane, a cone (a chamfered round edge or
a hole's countersink), or a kernel's B-spline face along a curved outline.
A fillet's slope changes across it, so it is not one: it stays a "sloped
face" for the 3D finishing pass.

A V-bit whose half angle is the chamfer's angle from vertical cuts it
exactly when its tip runs along the chamfer's lower edge: the cone then
lies on the face (on a planar chamfer it touches along one line, on a
round one it is inside the curve). So a chamfer is kept as that edge,
chained into polylines, with the horizontal direction away from the part
at each point (where the tip's flat goes, and where the tip moves when the
chamfer is cut in several passes).

Faces with the same angle and heights are one Chamfer: a rectangle's four
sloped planes and the cones at its rounded corners chain into one loop.

No Qt here (tests/test_nccam_chamfers.py).
"""

import math
from dataclasses import dataclass, field

import numpy as np

CONSTANT_SLOPE = 1.0        # degrees a chamfer's triangles may differ by
MIN_ANGLE, MAX_ANGLE = 10.0, 80.0   # from vertical: 20° to 160° V-bits
MIN_HEIGHT = 0.05           # mm
_KEY = 1e-4                 # mm: vertex positions that are the same point
_ARC_STEP = math.radians(1.0)   # a round chamfer's edge, resampled


@dataclass
class ChamferPath:
    points: np.ndarray      # (N, 3) the lower edge, part frame
    air: np.ndarray         # (N, 2) unit, horizontal, away from the part
    closed: bool

    @property
    def length(self):
        pts = np.vstack([self.points, self.points[:1]]) if self.closed else self.points
        return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())


@dataclass
class Chamfer:
    angle: float            # degrees from vertical: a V-bit's half angle
    top: float              # mm, part frame
    bottom: float
    faces: list = field(default_factory=list)
    paths: list = field(default_factory=list)

    @property
    def height(self):
        return self.top - self.bottom

    @property
    def width(self):
        """Horizontal size (mm): the "1 mm" of a 1 mm × 45° chamfer."""
        return self.height * math.tan(math.radians(self.angle))

    @property
    def size(self):
        """The width as it would be drawn (0.05 mm steps): a mesh's facets
        make a 2 mm chamfer measure 1.99."""
        return round(round(self.width / 0.05) * 0.05, 2)

    @property
    def tip_angle(self):
        """The included angle of the V-bit that cuts it."""
        return 2 * self.angle

    @property
    def length(self):
        return sum(p.length for p in self.paths)


@dataclass
class _Face:
    index: int
    angle: float
    bottom: float
    top: float
    edges: list             # [(p, q, air, arc)] lower boundary edges
    arc: tuple = None       # (cx, cy, radius) for a vertical cone


def _slopes(v, tris):
    n = np.cross(v[tris[:, 1]] - v[tris[:, 0]], v[tris[:, 2]] - v[tris[:, 0]])
    area = np.linalg.norm(n, axis=1)
    ok = area > 1e-12
    n = n[ok] / area[ok, None]
    return n, area[ok], ok


def _face_chamfer(part, face):
    """A _Face when `face` is a chamfer, else None."""
    mesh = part.mesh
    tris = mesh.triangles[mesh.triangle_face == face.index]
    if len(tris) == 0:
        return None
    v = part.vertices
    normals, area, ok = _slopes(v, tris)
    if len(normals) == 0 or (normals[:, 2] <= 0.02).any():
        return None
    vertical_cone = (face.kind == "cone" and face.axis is not None and face.origin is not None
                     and abs(face.axis[2]) > 0.9999)
    if vertical_cone:
        # A coarse mesh's facets on a small cone differ by more than
        # CONSTANT_SLOPE, but its vertices lie on the cone: radius against
        # height is a straight line, whose slope is the cone's.
        pts = v[np.unique(tris)]
        radius = np.hypot(pts[:, 0] - face.origin[0], pts[:, 1] - face.origin[1])
        if np.ptp(pts[:, 2]) < MIN_HEIGHT:
            return None
        fit = np.polyfit(pts[:, 2], radius, 1)
        if np.abs(np.polyval(fit, pts[:, 2]) - radius).max() > 0.01:
            return None
        angle = math.degrees(math.atan(abs(float(fit[0]))))
    else:
        slope = np.degrees(np.arccos(np.clip(normals[:, 2], -1.0, 1.0)))
        mean = float(np.average(slope, weights=area))
        if np.abs(slope - mean).max() > CONSTANT_SLOPE:
            return None
        angle = 90.0 - mean
    if not MIN_ANGLE <= angle <= MAX_ANGLE:
        return None
    zs = v[np.unique(tris), 2]
    bottom, top = float(zs.min()), float(zs.max())
    if top - bottom < MIN_HEIGHT:
        return None
    # The face's boundary: edges of one triangle only. Vertices by position,
    # so a mesh with duplicated vertices along a seam still closes.
    tris = tris[ok]
    keys = {}
    ids = np.empty(tris.shape, dtype=np.int64)
    for k, idx in enumerate(tris.ravel()):
        key = tuple(np.round(v[idx] / _KEY).astype(np.int64))
        ids.flat[k] = keys.setdefault(key, idx)
    count = {}
    owner = {}
    for t, (a, b, c) in enumerate(ids):
        for p, q in ((a, b), (b, c), (c, a)):
            e = (min(p, q), max(p, q))
            count[e] = count.get(e, 0) + 1
            owner[e] = t
    tol = max(0.005, 0.002 * (top - bottom))
    arc = None
    if face.kind == "cone" and face.axis is not None and abs(face.axis[2]) > 0.9999:
        arc = (float(face.origin[0]), float(face.origin[1]))
    edges = []
    for e, n in count.items():
        if n != 1:
            continue
        p, q = v[e[0]], v[e[1]]
        if abs(p[2] - bottom) > tol or abs(q[2] - bottom) > tol:
            continue
        air = normals[owner[e], :2]
        size = float(np.hypot(*air))
        if size < 1e-6:
            continue
        edges.append((p.copy(), q.copy(), air / size))
    if not edges:
        return None
    if arc is not None:
        pts = np.array([e[0][:2] for e in edges] + [e[1][:2] for e in edges])
        radius = float(np.median(np.hypot(pts[:, 0] - arc[0], pts[:, 1] - arc[1])))
        arc = (arc[0], arc[1], radius) if radius > 1e-3 else None
    return _Face(face.index, angle, bottom, top, edges, arc)


def _chain(edges, arcs):
    """Polylines from unordered edges [(p, q, air, face)]: ChamferPaths.
    `arcs` {face: (cx, cy, r)} resamples a vertical cone's edges on its
    circle, so a round chamfer is cut round, not as the mesh's facets."""
    def key(p):
        return tuple(np.round(np.asarray(p[:2]) / _KEY).astype(np.int64))

    at = {}
    for i, (p, q, _air, _face) in enumerate(edges):
        at.setdefault(key(p), []).append(i)
        at.setdefault(key(q), []).append(i)
    used = np.zeros(len(edges), dtype=bool)
    paths = []
    # Open chains first (start at an end), then the loops.
    starts = [i for i in range(len(edges))
              if len(at[key(edges[i][0])]) == 1 or len(at[key(edges[i][1])]) == 1]
    for first in starts + list(range(len(edges))):
        if used[first]:
            continue
        p, q, air, face = edges[first]
        if len(at[key(q)]) == 1 and len(at[key(p)]) > 1:
            p, q = q, p     # walk away from the open end
        used[first] = True
        points, airs, faces = [p, q], [air, air], [face]
        while True:
            nxt = [i for i in at[key(points[-1])] if not used[i]]
            if not nxt:
                break
            i = nxt[0]
            used[i] = True
            a, b, air_i, face_i = edges[i]
            if key(a) != key(points[-1]):
                a, b = b, a
            airs[-1] = airs[-1] + air_i
            points.append(b)
            airs.append(air_i)
            faces.append(face_i)
        closed = len(points) > 3 and key(points[0]) == key(points[-1])
        if closed:
            airs[0] = airs[0] + airs[-1]
            points, airs = points[:-1], airs[:-1]
        pts = np.array(points, dtype=float)
        air = np.array(airs, dtype=float)
        air /= np.maximum(np.linalg.norm(air, axis=1), 1e-12)[:, None]
        pts, air = _resample_arcs(pts, air, faces, arcs, closed)
        if len(pts) >= 2:
            paths.append(ChamferPath(pts, air, closed))
    return paths


def _resample_arcs(pts, air, faces, arcs, closed):
    """Insert points along the circle between consecutive points of a
    vertical cone's edge (segment i belongs to faces[i])."""
    if not arcs or not any(f in arcs for f in faces):
        return pts, air
    out_p, out_a = [], []
    n = len(pts)
    segments = n if closed else n - 1
    for i in range(segments):
        a, b = pts[i], pts[(i + 1) % n]
        out_p.append(a)
        out_a.append(air[i])
        face = faces[i] if i < len(faces) else None
        if face not in arcs:
            continue
        cx, cy, r = arcs[face]
        t0 = math.atan2(a[1] - cy, a[0] - cx)
        t1 = math.atan2(b[1] - cy, b[0] - cx)
        dt = (t1 - t0 + math.pi) % (2 * math.pi) - math.pi
        steps = int(abs(dt) / _ARC_STEP)
        for k in range(1, steps + 1):
            t = t0 + dt * k / (steps + 1)
            c, s = math.cos(t), math.sin(t)
            out_p.append(np.array([cx + r * c, cy + r * s, a[2]]))
            # Away from the part: outward for a boss, inward for a hole.
            sign = 1.0 if (air[i][0] * c + air[i][1] * s) >= 0 else -1.0
            out_a.append(np.array([sign * c, sign * s]))
    if not closed:
        out_p.append(pts[-1])
        out_a.append(air[-1])
    return np.array(out_p), np.array(out_a)


def find_chamfers(part, faces):
    """The chamfers among `faces` (indices of the part's sloped faces), in
    the part frame. Faces of the same angle and heights make one Chamfer."""
    by_index = {f.index: f for f in part.mesh.faces}
    found = [c for c in (_face_chamfer(part, by_index[i]) for i in faces if i in by_index) if c]
    groups = []
    for f in sorted(found, key=lambda f: (f.angle, f.bottom, f.top)):
        for g in groups:
            if (abs(g[0].angle - f.angle) <= 0.5 and abs(g[0].bottom - f.bottom) <= 0.01
                    and abs(g[0].top - f.top) <= 0.01):
                g.append(f)
                break
        else:
            groups.append([f])
    chamfers = []
    for g in groups:
        edges = [(p, q, air, f.index) for f in g for p, q, air in f.edges]
        arcs = {f.index: f.arc for f in g if f.arc is not None}
        angle = float(np.mean([f.angle for f in g]))
        chamfers.append(Chamfer(round(angle, 2), max(f.top for f in g), min(f.bottom for f in g),
                                [f.index for f in g], _chain(edges, arcs)))
    chamfers.sort(key=lambda c: (c.angle, -c.top, c.bottom))
    return chamfers

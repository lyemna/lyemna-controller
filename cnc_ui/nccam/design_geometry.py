# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A part design's geometry: shapes to outlines, features to heights, and
the Part and Features ncCam plans on.

No polygon booleans: each feature is applied, in order, to a height grid
(the same grid ncCam plans on), cell by cell. A cell takes a feature when
its centre is inside the feature's outline, the same rule ncCam uses for a
STEP part's faces. Holes are also kept exactly (centre, diameter), so ncCam
drills or spirals them at their true size.

All depths are measured down from the plate's top.
"""

import math
from dataclasses import dataclass

import numpy as np

from . import model
from .heightmap import NO_PART, Grid, nearest

CHORD = 0.01            # mm: arcs are sampled this close
_MAX_ARC_POINTS = 720


def _arc_points(center, radius, a0, sweep):
    """Points on an arc (start included, end excluded)."""
    if radius <= 0:
        return np.zeros((0, 2))
    step = 2 * math.acos(max(-1.0, 1 - CHORD / radius)) if radius > CHORD else math.pi / 2
    n = max(2, min(_MAX_ARC_POINTS, int(math.ceil(abs(sweep) / max(step, 1e-4)))))
    t = a0 + sweep * np.arange(n) / n
    return np.column_stack([center[0] + radius * np.cos(t), center[1] + radius * np.sin(t)])


def _rotate(points, center, degrees):
    if not degrees:
        return points
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    d = points - center
    return np.column_stack([center[0] + c * d[:, 0] - s * d[:, 1], center[1] + s * d[:, 0] + c * d[:, 1]])


def _bulge_segment(p, q, bulge):
    """Points from p towards q (q excluded): straight, or the arc of
    `bulge` (tan of a quarter of its angle; positive is counterclockwise)."""
    if abs(bulge) < 1e-9:
        return np.array([p])
    p, q = np.asarray(p, float), np.asarray(q, float)
    chord = q - p
    length = float(np.linalg.norm(chord))
    sagitta = bulge * length / 2
    left = np.array([-chord[1], chord[0]]) / length
    radius = (length * length / 4 + sagitta * sagitta) / (2 * sagitta)
    center = (p + q) / 2 + left * (radius - sagitta)
    a0 = math.atan2(p[1] - center[1], p[0] - center[0])
    return _arc_points(center, abs(radius), a0, 4 * math.atan(bulge))


def shape_ring(shape):
    """The shape's outline as a closed ring (N, 2), counterclockwise, the
    first point not repeated."""
    k = shape.params
    if shape.kind == "circle":
        return _arc_points((k["cx"], k["cy"]), k["diameter"] / 2, 0.0, 2 * math.pi)
    if shape.kind == "rect":
        cx, cy, w, d, r = k["cx"], k["cy"], k["width"], k["depth"], k["radius"]
        hx, hy = w / 2 - r, d / 2 - r
        if r <= 0:
            ring = np.array([[cx - w / 2, cy - d / 2], [cx + w / 2, cy - d / 2],
                             [cx + w / 2, cy + d / 2], [cx - w / 2, cy + d / 2]])
        else:
            parts = []
            for (sx, sy), a0 in (((1, -1), -math.pi / 2), ((1, 1), 0.0),
                                 ((-1, 1), math.pi / 2), ((-1, -1), math.pi)):
                parts.append(_arc_points((cx + sx * hx, cy + sy * hy), r, a0, math.pi / 2))
                corner_end = np.array([[cx + sx * hx + r * math.cos(a0 + math.pi / 2),
                                        cy + sy * hy + r * math.sin(a0 + math.pi / 2)]])
                parts.append(corner_end)
            ring = np.vstack(parts)
        return _rotate(ring, np.array([cx, cy]), k.get("angle", 0.0))
    if shape.kind == "slot":
        p1, p2 = np.array([k["x1"], k["y1"]]), np.array([k["x2"], k["y2"]])
        r = k["width"] / 2
        a = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
        return np.vstack([
            _arc_points(p2, r, a - math.pi / 2, math.pi), [p2 + r * np.array([math.cos(a + math.pi / 2), math.sin(a + math.pi / 2)])],
            _arc_points(p1, r, a + math.pi / 2, math.pi), [p1 + r * np.array([math.cos(a - math.pi / 2), math.sin(a - math.pi / 2)])],
        ])
    if shape.kind == "polygon":
        n = int(k["sides"])
        t = math.radians(k.get("angle", 0.0)) + 2 * math.pi * np.arange(n) / n
        r = k["size"] / 2
        return np.column_stack([k["cx"] + r * np.cos(t), k["cy"] + r * np.sin(t)])
    if shape.kind == "polyline":
        pts = k["points"]
        parts = [_bulge_segment(pts[i][:2], pts[(i + 1) % len(pts)][:2], pts[i][2])
                 for i in range(len(pts))]
        ring = np.vstack(parts)
        area = 0.5 * float(np.sum(ring[:, 0] * np.roll(ring[:, 1], -1) - np.roll(ring[:, 0], -1) * ring[:, 1]))
        return ring if area >= 0 else ring[::-1]
    raise ValueError(f"unknown shape {shape.kind!r}")


def shape_center(shape):
    k = shape.params
    if shape.kind == "slot":
        return ((k["x1"] + k["x2"]) / 2, (k["y1"] + k["y2"]) / 2)
    if shape.kind == "polyline":
        pts = np.array([p[:2] for p in k["points"]])
        return tuple(pts.mean(axis=0))
    return (k["cx"], k["cy"])


# -- copies: patterns and mirrors ---------------------------------------------


def instances(feature, plate):
    """The 2x3 affine transforms of a feature's copies (itself first)."""
    base = [np.array([[1.0, 0, 0], [0, 1.0, 0]])]
    pattern = feature.pattern
    if pattern is not None and pattern.count > 1:
        base = []
        if pattern.kind == "linear":
            a = math.radians(pattern.angle)
            for i in range(pattern.count):
                base.append(np.array([[1.0, 0, i * pattern.spacing * math.cos(a)],
                                      [0, 1.0, i * pattern.spacing * math.sin(a)]]))
        else:
            full = abs(abs(pattern.angle) - 360.0) < 1e-6
            step = pattern.angle / (pattern.count if full else max(1, pattern.count - 1))
            for i in range(pattern.count):
                t = math.radians(step * i)
                c, s = math.cos(t), math.sin(t)
                cx, cy = pattern.cx, pattern.cy
                base.append(np.array([[c, -s, cx - c * cx + s * cy], [s, c, cy - s * cx - c * cy]]))
    out = list(base)
    if feature.mirror_x:  # left-right: x -> width - x
        m = np.array([[-1.0, 0, plate.width], [0, 1.0, 0], [0, 0, 1.0]])
        out += [(m @ np.vstack([t, [0, 0, 1]]))[:2] for t in out]
    if feature.mirror_y:  # front-back: y -> depth - y
        m = np.array([[1.0, 0, 0], [0, -1.0, plate.depth], [0, 0, 1.0]])
        out += [(m @ np.vstack([t, [0, 0, 1]]))[:2] for t in out]
    return out


def _apply(transform, points):
    return points @ transform[:, :2].T + transform[:, 2]


def feature_rings(feature, plate):
    ring = shape_ring(feature.shape)
    return [_apply(t, ring) for t in instances(feature, plate)]


def feature_centers(feature, plate):
    c = np.array([shape_center(feature.shape)])
    return [tuple(_apply(t, c)[0]) for t in instances(feature, plate)]


# -- rasterizing --------------------------------------------------------------


def fill_mask(ring, grid, offset=(0.0, 0.0)):
    """Cells whose centre is inside `ring` (even-odd), the ring in the part
    frame and the grid in a frame where the part's origin is at `offset`."""
    mask = np.zeros(grid.shape, dtype=bool)
    ring = np.asarray(ring, float) + np.asarray(offset[:2], float)
    a, b = ring, np.roll(ring, -1, axis=0)
    ys = grid.ys()
    rows = np.flatnonzero((ys >= ring[:, 1].min()) & (ys <= ring[:, 1].max()))
    for r in rows:
        y = ys[r]
        crossing = ((a[:, 1] <= y) & (b[:, 1] > y)) | ((b[:, 1] <= y) & (a[:, 1] > y))
        if not crossing.any():
            continue
        xa, ya, xb, yb = a[crossing, 0], a[crossing, 1], b[crossing, 0], b[crossing, 1]
        xs = np.sort(xa + (y - ya) * (xb - xa) / (yb - ya))
        for x0, x1 in zip(xs[::2], xs[1::2]):
            c0 = max(0, int(math.ceil((x0 - grid.x0) / grid.cell - 0.5)))
            c1 = min(grid.nx - 1, int(math.floor((x1 - grid.x0) / grid.cell - 0.5)))
            if c1 >= c0:
                mask[r, c0:c1 + 1] = True
    return mask


def _feature_mask(feature, plate, grid, offset):
    mask = np.zeros(grid.shape, dtype=bool)
    for ring in feature_rings(feature, plate):
        mask |= fill_mask(ring, grid, offset)
    return mask


def heights(design, grid, offset=(0.0, 0.0)):
    """The part's top heights on `grid` (NO_PART where there is no part),
    with the part frame's origin at `offset` in the grid's frame."""
    plate = design.plate
    top = plate.thickness
    visible = [f for f in design.features if not f.hidden]
    outlines = [f for f in visible if f.kind == "outline"]
    if outlines:
        base = np.zeros(grid.shape, dtype=bool)
        for f in outlines:
            base |= _feature_mask(f, plate, grid, offset)
    else:
        rect = np.array([[0.0, 0.0], [plate.width, 0.0], [plate.width, plate.depth], [0.0, plate.depth]])
        base = fill_mask(rect, grid, offset)
    out = np.where(base, top, NO_PART)
    for f in visible:
        if f.kind == "outline":
            continue
        mask = _feature_mask(f, plate, grid, offset)
        if f.kind == "through" or (f.kind == "hole" and f.through):
            out[mask] = NO_PART
        elif f.kind in ("pocket", "hole"):
            sel = mask & (out != NO_PART)
            out[sel] = np.minimum(out[sel], top - f.depth)
        elif f.kind == "island":
            out[mask & base] = top - f.depth
    return out


# -- for ncCam ----------------------------------------------------------------


# -- a smooth display mesh ------------------------------------------------------
#
# Signed distances (positive inside) per shape, combined in feature order
# for each height level, then contoured with marching squares: the edges
# follow the shapes' true curves, interpolated between grid points, instead
# of the grid's stair-steps.


def _segment_distance(px, py, a, b):
    """Distance from points to segments a->b, (N,) x (M,) -> (N, M)."""
    ax, ay = a[:, 0][None, :], a[:, 1][None, :]
    dx, dy = (b[:, 0] - a[:, 0])[None, :], (b[:, 1] - a[:, 1])[None, :]
    length2 = np.maximum(dx * dx + dy * dy, 1e-18)
    t = np.clip(((px[:, None] - ax) * dx + (py[:, None] - ay) * dy) / length2, 0.0, 1.0)
    return np.hypot(px[:, None] - (ax + t * dx), py[:, None] - (ay + t * dy))


def _ring_sdf(ring, px, py):
    a, b = ring, np.roll(ring, -1, axis=0)
    dist = np.full(px.shape, np.inf)
    inside = np.zeros(px.shape, dtype=bool)
    for start in range(0, len(a), 64):  # chunks: bounded memory
        sa, sb = a[start:start + 64], b[start:start + 64]
        dist = np.minimum(dist, _segment_distance(px, py, sa, sb).min(axis=1))
        ya, yb = sa[:, 1][None, :], sb[:, 1][None, :]
        crossing = ((ya <= py[:, None]) & (yb > py[:, None])) | ((yb <= py[:, None]) & (ya > py[:, None]))
        with np.errstate(divide="ignore", invalid="ignore"):
            xs = sa[:, 0][None, :] + (py[:, None] - ya) * (sb[:, 0] - sa[:, 0])[None, :] / (yb - ya)
        inside ^= (np.count_nonzero(crossing & (xs > px[:, None]), axis=1) % 2).astype(bool)
    return np.where(inside, dist, -dist)


def _shape_sdf(shape, px, py):
    """Signed distance to the shape's edge, positive inside. Exact for the
    analytic shapes; from the sampled outline for polygons and polylines."""
    k = shape.params
    if shape.kind == "circle":
        return k["diameter"] / 2 - np.hypot(px - k["cx"], py - k["cy"])
    if shape.kind == "rect":
        a = math.radians(k.get("angle", 0.0))
        c, s = math.cos(a), math.sin(a)
        x, y = px - k["cx"], py - k["cy"]
        lx, ly = np.abs(c * x + s * y), np.abs(-s * x + c * y)
        r = k["radius"]
        qx, qy = lx - (k["width"] / 2 - r), ly - (k["depth"] / 2 - r)
        outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
        return -outside
    if shape.kind == "slot":
        a = np.array([[k["x1"], k["y1"]]])
        b = np.array([[k["x2"], k["y2"]]])
        return k["width"] / 2 - _segment_distance(px, py, a, b)[:, 0]
    return _ring_sdf(shape_ring(shape), px, py)


def _feature_sdf(feature, plate, px, py):
    """The union of the feature's copies (max of their distances)."""
    out = np.full(px.shape, -np.inf)
    for t in instances(feature, plate):
        # Back to the shape's own frame: p' = A^-1 (p - b).
        inverse = np.linalg.inv(t[:, :2])
        qx = inverse[0, 0] * (px - t[0, 2]) + inverse[0, 1] * (py - t[1, 2])
        qy = inverse[1, 0] * (px - t[0, 2]) + inverse[1, 1] * (py - t[1, 2])
        out = np.maximum(out, _shape_sdf(feature.shape, qx, qy))
    return out


def _level_fields(design, px, py):
    """[(z, field)]: for each height z of the part, from the top down, a
    field positive where the part is at least z high."""
    plate = design.plate
    top = plate.thickness
    visible = [f for f in design.features if not f.hidden]
    outlines = [f for f in visible if f.kind == "outline"]
    if outlines:
        base = np.max([_feature_sdf(f, plate, px, py) for f in outlines], axis=0)
    else:
        base = np.minimum(np.minimum(px, plate.width - px), np.minimum(py, plate.depth - py))
    levels = {top}
    for f in visible:
        if f.kind in ("pocket", "island") or (f.kind == "hole" and not f.through):
            levels.add(top - f.depth)
    levels = sorted((z for z in levels if z > 1e-9), reverse=True)
    fields = {z: base.copy() for z in levels}
    for f in visible:
        if f.kind == "outline":
            continue
        m = _feature_sdf(f, plate, px, py)
        cut = f.kind == "through" or (f.kind == "hole" and f.through)
        for z, s in fields.items():
            if cut or (f.kind in ("pocket", "hole") and top - f.depth < z - 1e-9):
                np.minimum(s, -m, out=s)            # removed below z
            elif f.kind == "island":
                if top - f.depth >= z - 1e-9:
                    np.maximum(s, np.minimum(m, base), out=s)   # back up to z
                else:
                    np.minimum(s, -m, out=s)
    return [(z, fields[z]) for z in levels]


def smooth_mesh(design, cells_along=400):
    """A smooth display mesh of the design: each height's top face
    (triangulated between its edges and the next height's) and the walls
    down to the next height, all along contours of the level fields."""
    from .step_reader import Face, Mesh, _triangulate  # noqa: PLC0415

    plate = design.plate
    cell = max(plate.width, plate.depth) / max(50, int(cells_along))
    grid = Grid.covering(0.0, 0.0, plate.width, plate.depth, cell, margin=3 * cell)
    xs, ys = grid.xs(), grid.ys()
    px = np.tile(xs, grid.ny)
    py = np.repeat(ys, grid.nx)
    levels = _level_fields(design, px, py)
    from .heightmap import contours  # noqa: PLC0415

    def loops(field):
        return [ring for _, ring in contours(field.reshape(grid.shape), grid, [0.0]) if len(ring) >= 3]

    # Walls: the edge of "at least this high". Faces: "at least this high,
    # not as high as the level above" - one field, so an edge both share
    # (the outline) isn't a loop twice.
    rings = [loops(field) for _, field in levels]
    face_rings = [loops(field if i == 0 else np.minimum(field, -levels[i - 1][1]))
                  for i, (_, field) in enumerate(levels)]
    verts, tris, tface, faces = [], [], [], []
    count = 0

    def add(points, triangles, face):
        nonlocal count
        verts.append(points)
        tris.append(triangles + count)
        tface.append(np.full(len(triangles), face, dtype=np.int32))
        count += len(points)

    wall_face = len(levels)
    for i, (z, _) in enumerate(levels):
        faces.append(Face(i, "plane", normal=np.array([0.0, 0.0, 1.0])))
        face_loops = face_rings[i]
        if face_loops:
            try:
                t = _triangulate(face_loops)
            except Exception:  # noqa: BLE001 - a degenerate contour: no top face
                t = np.zeros((0, 3), dtype=np.int64)
            if len(t):
                flat = np.vstack(face_loops)
                add(np.column_stack([flat, np.full(len(flat), z)]), t, i)
        lower = levels[i + 1][0] if i + 1 < len(levels) else 0.0
        for ring in rings[i]:
            n = len(ring)
            nxt = np.roll(ring, -1, axis=0)
            quad = np.stack([np.column_stack([ring, np.full(n, lower)]),
                             np.column_stack([nxt, np.full(n, lower)]),
                             np.column_stack([nxt, np.full(n, z)]),
                             np.column_stack([ring, np.full(n, z)])], axis=1).reshape(-1, 3)
            b = np.arange(n) * 4
            add(quad, np.concatenate([np.column_stack([b, b + 1, b + 2]),
                                      np.column_stack([b, b + 2, b + 3])]), wall_face)
    faces.append(Face(wall_face, "plane", normal=np.array([1.0, 0.0, 0.0])))
    # The bottom, on the bed: where there is any material at all (the
    # lowest level's edge: the outline less the through openings), so the
    # part is closed when seen from below.
    if rings and rings[-1]:
        try:
            t = _triangulate(rings[-1])
        except Exception:  # noqa: BLE001 - a degenerate contour: no bottom
            t = np.zeros((0, 3), dtype=np.int64)
        if len(t):
            bottom_face = len(faces)
            faces.append(Face(bottom_face, "plane", normal=np.array([0.0, 0.0, -1.0])))
            flat = np.vstack(rings[-1])
            add(np.column_stack([flat, np.zeros(len(flat))]), t[:, ::-1], bottom_face)
    if not verts:
        raise ValueError("The design has no material left: check the outline and the through cuts.")
    return Mesh(np.vstack(verts), np.vstack(tris).astype(np.int64),
                np.concatenate(tface), faces, design.name)


@dataclass
class DesignPart:
    """A design as ncCam's part (model.Part's place): `heights_on` gives
    the exact heights on any grid; the mesh is only for the 3D view."""

    design: object
    mesh: object
    size: np.ndarray
    rotation: np.ndarray

    @property
    def vertices(self):
        return self.mesh.vertices

    def heights_on(self, grid, offset):
        return heights(self.design, grid, offset)


def _holes(design, h, grid):
    """The design's holes as ncCam's model.Hole, each with the height above
    it just before it is cut."""
    plate = design.plate
    top = plate.thickness
    out = []
    for i, f in enumerate(design.features):
        if f.hidden or f.kind != "hole":
            continue
        # The heights before this hole: the features up to it.
        partial = design.copy()
        partial.features = list(design.features[:i])
        current = heights(partial, grid)
        d = f.shape.params["diameter"]
        for cx, cy in feature_centers(f, plate):
            above = float(nearest(current, grid, [(cx, cy)])[0])
            if above == NO_PART:
                continue
            bottom = 0.0 if f.through else top - f.depth
            if above <= bottom + 1e-6:
                continue
            out.append(model.Hole(cx, cy, d, above, bottom, f.through))
    return out


def to_ncam(design, mesh_cells=400):
    """(DesignPart, model.Features) for ncCam. `mesh_cells`: the 3D view's
    mesh quality (cells along the longer side, Settings > 3D View)."""
    plate = design.plate
    size = np.array([plate.width, plate.depth, plate.thickness])
    cell = model.planning_cell(size)
    grid = Grid.covering(0.0, 0.0, plate.width, plate.depth, cell, margin=4 * cell)
    h = heights(design, grid)
    if not np.isfinite(h).any():
        raise ValueError("The design has no material left: check the outline and the through cuts.")
    holes = _holes(design, h, grid)
    floors = {round(plate.thickness - f.depth, 4) for f in design.features
              if not f.hidden and f.depth > 0 and f.kind in ("pocket", "island", "hole")
              and not (f.kind == "hole" and f.through)}
    features = model.build_features(grid, h, plate.thickness, holes, sorted(floors))
    mesh = smooth_mesh(design, mesh_cells)
    return DesignPart(design, mesh, size, np.eye(3)), features

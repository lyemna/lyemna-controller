# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The part as it will sit on the machine, and what there is to cut.

`orient` turns the chosen side up and puts the part's bounding box corner
at the origin (part frame: X right, Y back, Z up, bottom at Z 0). `analyze`
finds, looking down Z:

- holes: full cylinders on a vertical axis, open from above;
- pockets (a floor), openings (through) and steps (open to the side):
  areas of the outline lower than the top, holes left out;
- the outline, which the cut-out follows;
- faces a 3-axis cut from the top can't make exactly: sloped or curved
  faces (left as steps) and undercuts (faces looking down, above the
  bottom).
"""

import math
from dataclasses import dataclass, field

import numpy as np

from . import heightmap
from .chamfers import find_chamfers
from .heightmap import NO_PART, Grid

SIDES = {
    "Top": (0.0, 0.0, 1.0),
    "Bottom": (0.0, 0.0, -1.0),
    "Front": (0.0, -1.0, 0.0),
    "Back": (0.0, 1.0, 0.0),
    "Left": (-1.0, 0.0, 0.0),
    "Right": (1.0, 0.0, 0.0),
}
_FLAT = 1e-3            # height tolerance (mm)
_VERTICAL = 0.999       # |cos| of an axis this close to Z counts as vertical
_SLOPE = 0.02           # a normal with |z| between this and _VERTICAL is sloped


def rotation_to_up(direction):
    """The rotation turning unit vector `direction` to +Z."""
    d = np.asarray(direction, dtype=float)
    d = d / np.linalg.norm(d)
    z = np.array([0.0, 0.0, 1.0])
    c = float(np.dot(d, z))
    if c > 1 - 1e-12:
        return np.eye(3)
    if c < -1 + 1e-12:
        return np.diag([1.0, -1.0, -1.0])  # half a turn about X
    v = np.cross(d, z)
    s = np.linalg.norm(v)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k * ((1 - c) / (s * s))


def rotation_z(quarter_turns):
    q = quarter_turns % 4
    c, s = [(1, 0), (0, 1), (-1, 0), (0, -1)][q]
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=float)


@dataclass
class Part:
    """The mesh in the part frame. `rotation` maps the file's coordinates
    to it (before the shift that puts the corner at the origin)."""

    mesh: object
    rotation: np.ndarray
    size: np.ndarray

    @property
    def vertices(self):
        return self.mesh.vertices

    def heights_on(self, grid, offset):
        """The part's top heights on `grid`, its origin at `offset` (the
        planner's stock frame). A designed part answers this exactly from
        its features instead (design_geometry.DesignPart)."""
        return heightmap.top_heights(self.vertices + offset, self.mesh.triangles, grid)


def orient(mesh, up=(0.0, 0.0, 1.0), quarter_turns=0):
    from .step_reader import Face, Mesh  # noqa: PLC0415

    rotation = rotation_z(quarter_turns) @ rotation_to_up(up)
    vertices = mesh.vertices @ rotation.T
    shift = -vertices.min(axis=0)
    vertices = vertices + shift
    faces = []
    for f in mesh.faces:
        g = Face(f.index, f.kind, radius=f.radius, outward=f.outward, area=f.area)
        if f.normal is not None:
            g.normal = rotation @ f.normal
        if f.axis is not None:
            g.axis = rotation @ f.axis
            g.origin = rotation @ f.origin + shift
        faces.append(g)
    oriented = Mesh(vertices, mesh.triangles, mesh.triangle_face, faces, mesh.name, list(mesh.warnings))
    return Part(oriented, rotation, vertices.max(axis=0))


@dataclass
class Hole:
    x: float
    y: float
    diameter: float
    top: float
    bottom: float
    through: bool
    faces: list = field(default_factory=list)

    @property
    def depth(self):
        return self.top - self.bottom


@dataclass
class Region:
    """A pocket, an opening (through) or a step (open to the side)."""

    kind: str
    width: float
    length: float
    floor: float        # lowest floor (0 when through)
    through: bool
    cells: int = 0


@dataclass
class Features:
    grid: Grid
    heights: np.ndarray        # top heights (NO_PART: no part)
    filled: np.ndarray         # inside the outline (openings included)
    top: float
    holes: list
    regions: list
    floors: list               # distinct floor heights below the top
    sloped_faces: list         # face indices (left as steps)
    undercut_faces: list       # face indices (not reachable from above)
    # Sloped faces of one constant slope, cut by a V-bit (chamfers.py).
    chamfers: list = field(default_factory=list)

    def count(self, kind):
        return sum(1 for r in self.regions if r.kind == kind)


def planning_cell(size):
    """Grid cell (mm) for a part: fine enough for wall accuracy, bounded so
    the grid stays small on large parts."""
    return float(min(0.4, max(0.05, max(size[0], size[1]) / 1200.0)))


def _face_points(part, index):
    tris = part.mesh.triangles[part.mesh.triangle_face == index]
    return part.vertices[np.unique(tris)]


def _find_holes(part, heights, grid):
    groups = {}
    for f in part.mesh.faces:
        if f.kind != "cylinder" or f.outward or f.axis is None:
            continue
        if abs(f.axis[2]) < _VERTICAL:
            continue
        key = (round(float(f.origin[0]), 2), round(float(f.origin[1]), 2), round(f.radius, 3))
        groups.setdefault(key, []).append(f.index)
    holes = []
    for (x, y, radius), indices in groups.items():
        points = np.vstack([_face_points(part, i) for i in indices])
        angles = np.sort(np.arctan2(points[:, 1] - y, points[:, 0] - x))
        gaps = np.diff(np.concatenate([angles, angles[:1] + 2 * math.pi]))
        if gaps.max() > math.radians(30):
            continue  # part of a cylinder: a rounded corner or a slot's end
        top, bottom = float(points[:, 2].max()), float(points[:, 2].min())
        below = heightmap.nearest(heights, grid, [(x, y)])[0]
        through = bottom <= _FLAT or below == NO_PART
        holes.append(Hole(x, y, 2 * radius, top, 0.0 if through else bottom, through, indices))
    holes.sort(key=lambda h: (h.diameter, h.x, h.y))
    return holes


def hole_mask(holes, grid, heights):
    """`heights` with each hole filled up to its top: what's left to cut
    once the holes are done separately."""
    out = heights.copy()
    xs, ys = grid.xs()[None, :], grid.ys()[:, None]
    for h in holes:
        inside = (xs - h.x) ** 2 + (ys - h.y) ** 2 <= (h.diameter / 2 + grid.cell) ** 2
        out[inside] = np.maximum(np.where(np.isfinite(out[inside]), out[inside], h.top), h.top)
    return out


def outside_mask(heights):
    """Cells outside the part's outline (connected to the grid border)."""
    empty = heights == NO_PART
    labels, count = heightmap.components(empty)
    if count == 0:
        return empty
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    border = border[border > 0]
    return np.isin(labels, border)


def analyze(part, cell=None):
    size = part.size
    cell = cell or planning_cell(size)
    grid = Grid.covering(0.0, 0.0, size[0], size[1], cell, margin=4 * cell)
    heights = heightmap.top_heights(part.vertices, part.mesh.triangles, grid)
    top = float(size[2])

    floors = set()
    sloped, undercut = [], []
    for f in part.mesh.faces:
        if f.kind == "plane":
            nz = float(f.normal[2])
            if nz > _VERTICAL:
                z = float(_face_points(part, f.index)[:, 2].mean())
                if z < top - _FLAT:
                    floors.add(round(z, 4))
            elif _SLOPE < nz <= _VERTICAL:
                sloped.append(f.index)
            elif -_VERTICAL <= nz < -_SLOPE:
                undercut.append(f.index)
            elif nz < -_VERTICAL:
                z = float(_face_points(part, f.index)[:, 2].mean())
                if z > _FLAT:
                    undercut.append(f.index)
        elif f.kind == "cylinder" and f.axis is not None and abs(f.axis[2]) >= _VERTICAL:
            continue  # a vertical wall
        else:
            tris = part.mesh.triangles[part.mesh.triangle_face == f.index]
            v = part.vertices
            n = np.cross(v[tris[:, 1]] - v[tris[:, 0]], v[tris[:, 2]] - v[tris[:, 0]])
            nz = n[:, 2] / np.maximum(np.linalg.norm(n, axis=1), 1e-12)
            if (nz < -_SLOPE).any() and v[tris][:, :, 2].min() > _FLAT:
                undercut.append(f.index)
            elif (nz > _SLOPE).any():
                sloped.append(f.index)
    holes = _find_holes(part, heights, grid)
    return build_features(grid, heights, top, holes, sorted(floors), sloped, undercut,
                          find_chamfers(part, sloped))


def build_features(grid, heights, top, holes, floors, sloped=(), undercut=(), chamfers=()):
    """Features from a part's top heights, its holes and its floor heights:
    the outline, and the pockets, openings and steps. Shared by STEP parts
    (analyze) and designed parts (design_geometry.to_ncam)."""
    cell = grid.cell
    outside = outside_mask(heights)
    filled = ~outside
    masked = hole_mask(holes, grid, heights)
    # Only flat floors and openings: a chamfer or a fillet along an edge is
    # also lower than the top, but it is a sloped face, not a step.
    flat = masked == NO_PART
    for z in floors:
        flat |= np.abs(masked - z) <= 0.01
    lowered = filled & (masked < top - _FLAT) & flat
    labels, count = heightmap.components(lowered)
    near_outside = outside.copy()
    near_outside[1:] |= outside[:-1]
    near_outside[:-1] |= outside[1:]
    near_outside[:, 1:] |= outside[:, :-1]
    near_outside[:, :-1] |= outside[:, 1:]
    regions = []
    min_cells = max(4, int((1.0 / cell) ** 2))  # under 1 mm²: a meshing sliver
    for label in range(1, count + 1):
        cells = labels == label
        n = int(cells.sum())
        if n < min_cells:
            continue
        values = masked[cells]
        through = bool((values == NO_PART).any())
        floor = 0.0 if through else float(values[np.isfinite(values)].min())
        rows, cols = np.nonzero(cells)
        width = (cols.max() - cols.min() + 1) * cell
        length = (rows.max() - rows.min() + 1) * cell
        if (cells & near_outside).any():
            kind = "step"
        else:
            kind = "opening" if through else "pocket"
        regions.append(Region(kind, float(width), float(length), floor, through, n))

    return Features(grid, heights, filled, top, holes, regions, sorted(floors), list(sloped), list(undercut),
                    list(chamfers))


def describe(features):
    """Lines for the "Found in this part" list: (kind, text)."""
    lines = []
    for kind, word in (("pocket", "pocket"), ("opening", "opening"), ("step", "step")):
        found = [r for r in features.regions if r.kind == kind]
        if not found:
            continue
        n = len(found)
        if kind == "opening":
            detail = "through"
        else:
            depths = sorted({round(features.top - r.floor, 1) for r in found})
            detail = (f"{depths[0]:g} mm deep" if len(depths) == 1
                      else f"{depths[0]:g}–{depths[-1]:g} mm deep")
        lines.append(("pocket", f"{n} {word}{'s' if n != 1 else ''}, {detail}"))
    by_size = {}
    for h in features.holes:
        by_size.setdefault((round(h.diameter, 2), h.through, round(h.depth, 1)), []).append(h)
    for (d, through, depth), group in sorted(by_size.items()):
        n = len(group)
        lines.append(("hole", f"{n} hole{'s' if n != 1 else ''}, Ø{d:g} mm "
                              + ("through" if through else f"{depth:g} mm deep")))
    for c in features.chamfers:
        lines.append(("slope", f"Chamfer {c.size:g} mm × {90 - c.angle:.0f}°, "
                               f"{c.length:.0f} mm long (V-bit {c.tip_angle:.0f}°)"))
    lines.append(("outline", f"Outline, {features.top:g} mm cut-out"))
    return lines

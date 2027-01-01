# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Material removal on a height grid of the stock, and the program checks.

The stock is a grid of heights, lowered under the tool as it follows each
move. The planner uses it while planning (to know how high the material
still is before a rapid move down), the Preview step plays it back, and
the checks run on it once the whole program has been cut:

- rapid moves that would go through material
- the part cut deeper than the model (a gouge)
"""

import math
from dataclasses import dataclass

import numpy as np

from . import heightmap
from .heightmap import NO_PART, Grid

RAPID_CLEARANCE = 0.05      # mm a rapid may pass above the material
GOUGE_TOLERANCE = 0.05      # mm


# The simulation's grid: cells along the stock's longer side, and the
# smallest cell (mm). The checks always use these; the playback's picture
# takes the operator's choice (Settings > 3D View > ncCam Simulation
# Detail, viewport_config.SIM_DETAIL).
SIM_CELLS = 500
SIM_MIN_CELL = 0.2
SIM_MAX_CELL = 1.0
# A stamp is placed where the tool really is, to this fraction of a cell:
# on the nearest cell centre, the tool moved a cell at a time and a
# V-bit's or ball's sloped wall got ribs a cell apart.
PHASES = 4


def sim_cell(stock_size, cells=SIM_CELLS, min_cell=SIM_MIN_CELL):
    """Grid cell (mm) for the simulation: coarser than planning, so a
    whole program plays on the Raspberry Pi in a few seconds."""
    longest = max(stock_size[0], stock_size[1])
    return float(min(SIM_MAX_CELL, max(min_cell, longest / max(1, cells))))


@dataclass(frozen=True)
class _Stamp:
    half: int
    lift: np.ndarray    # (2*half+1)^2: tool surface above its tip, +inf off the tool


def _stamp(tool, cell, phase=(0.0, 0.0)):
    """The tool's lift above its tip on the cells round it. `phase`: where
    the tool's centre is from the middle cell's centre (cells, x and y)."""
    r = tool.radius
    half = int(math.ceil(r / cell)) + (1 if any(phase) else 0)
    d = np.arange(-half, half + 1) * cell
    dist2 = (d[None, :] - phase[0] * cell) ** 2 + (d[:, None] - phase[1] * cell) ** 2
    # A cell is cut when the tool covers its centre.
    lift = np.where(dist2 <= r * r, 0.0, np.inf)
    if tool.kind == "ball":
        lift = np.where(dist2 <= r * r, r - np.sqrt(np.maximum(0.0, r * r - dist2)), np.inf)
    elif tool.kind == "drill":
        # 118° point: the tip is lower than the full diameter.
        lift = np.where(dist2 <= r * r, np.sqrt(dist2) / math.tan(math.radians(59)), np.inf)
    elif tool.kind == "vbit":
        # A cone from its flat tip: a chamfer is only as deep as the cone
        # reaches, and a flat stamp would show a V-bit cutting a slot.
        half_angle = math.radians((getattr(tool, "tip_angle", None) or 90.0) / 2)
        flat = (getattr(tool, "tip_diameter", 0.0) or 0.0) / 2
        dist = np.sqrt(dist2)
        lift = np.where(dist2 <= r * r, np.maximum(0.0, dist - flat) / math.tan(half_angle), np.inf)
    return _Stamp(half, lift)


class Stock:
    """The stock block [0, width] x [0, depth] x [0, height], in a grid with
    a margin around it (so a stamp near the edge never leaves the grid)."""

    def __init__(self, size, cell=None, margin=30.0):
        self.size = tuple(float(v) for v in size)
        self.cell = cell or sim_cell(self.size)
        self.grid = Grid.covering(0.0, 0.0, self.size[0], self.size[1], self.cell, margin)
        xs, ys = self.grid.xs(), self.grid.ys()
        inside = ((xs[None, :] >= 0) & (xs[None, :] <= self.size[0])
                  & (ys[:, None] >= 0) & (ys[:, None] <= self.size[1]))
        self.heights = np.where(inside, self.size[2], NO_PART)
        self._stamps = {}

    def copy(self):
        other = Stock.__new__(Stock)
        other.size, other.cell, other.grid = self.size, self.cell, self.grid
        other.heights = self.heights.copy()
        other._stamps = self._stamps
        return other

    def stamp_for(self, tool, phase=(0, 0)):
        """The tool's stamp; `phase`: where the tool is from the cell's
        centre, in 1/PHASES of a cell (x, y)."""
        key = (tool.kind, round(tool.diameter, 4), getattr(tool, "tip_angle", None),
               getattr(tool, "tip_diameter", 0.0), tuple(phase))
        if key not in self._stamps:
            self._stamps[key] = _stamp(tool, self.cell, (phase[0] / PHASES, phase[1] / PHASES))
        return self._stamps[key]

    def _index(self, x, y):
        fx, fy = self.grid.to_index(x, y)
        return int(round(float(fy))), int(round(float(fx)))

    def top_under(self, x, y, radius):
        """Highest material under a disc (NO_PART when none)."""
        iy, ix = self._index(x, y)
        k = int(math.ceil(radius / self.cell)) + 1
        y0, y1 = max(0, iy - k), min(self.grid.ny, iy + k + 1)
        x0, x1 = max(0, ix - k), min(self.grid.nx, ix + k + 1)
        if y0 >= y1 or x0 >= x1:
            return NO_PART
        return float(self.heights[y0:y1, x0:x1].max())

    def _samples(self, points):
        """The polyline resampled every 3/4 cell (vectorized)."""
        points = np.asarray(points, dtype=float)
        if len(points) < 2:
            return points
        a, b = points[:-1], points[1:]
        n = np.maximum(1, np.ceil(np.linalg.norm(b[:, :2] - a[:, :2], axis=1) / (self.cell * 0.75)).astype(int))
        seg = np.repeat(np.arange(len(a)), n)
        start = np.repeat(np.cumsum(n) - n, n)
        t = ((np.arange(len(seg)) - start + 1) / np.repeat(n, n))[:, None]
        return np.vstack([points[:1], a[seg] + (b[seg] - a[seg]) * t])

    def _cells(self, points, half, below, phases=False):
        """(row, col, z) of the samples whose stamp fits the grid and whose
        z is under `below`, consecutive repeats dropped. `phases`: also
        where each sample is in its cell (px, py, in 1/PHASES)."""
        s = self._samples(points)
        fx, fy = self.grid.to_index(s[:, 0], s[:, 1])
        ix, iy, z = np.rint(fx).astype(int), np.rint(fy).astype(int), s[:, 2]
        px = np.rint((fx - ix) * PHASES).astype(int)
        py = np.rint((fy - iy) * PHASES).astype(int)
        ny, nx = self.grid.shape
        keep = (z < below) & (iy >= half) & (ix >= half) & (iy + half < ny) & (ix + half < nx)
        ix, iy, z, px, py = ix[keep], iy[keep], z[keep], px[keep], py[keep]
        if len(z) > 1:
            new = np.ones(len(z), dtype=bool)
            new[1:] = (ix[1:] != ix[:-1]) | (iy[1:] != iy[:-1]) | (np.abs(z[1:] - z[:-1]) > 1e-4)
            if phases:
                new[1:] |= (px[1:] != px[:-1]) | (py[1:] != py[:-1])
            ix, iy, z, px, py = ix[new], iy[new], z[new], px[new], py[new]
        if phases:
            return iy, ix, z, px, py
        return iy, ix, z

    def cut(self, points, tool):
        """Lower the stock under the tool along a polyline (N, 3). Each
        stamp is the one for where the tool really is in its cell (one of
        PHASES² cached), not snapped to the cell's centre."""
        # The widest stamp (any phase but the centre's has one more ring).
        h = self.stamp_for(tool, (1, 0)).half
        heights = self.heights
        for iy, ix, z, px, py in zip(*self._cells(points, h, heights.max(), phases=True)):
            stamp = self.stamp_for(tool, (int(px), int(py)))
            k = stamp.half
            window = heights[iy - k:iy + k + 1, ix - k:ix + k + 1]
            np.minimum(window, z + stamp.lift, out=window)

    def rapid_hits(self, points, tool):
        """First (x, y, z) where a rapid move along `points` would touch the
        material, or None. The tool where it really is in its cell, as cut()
        puts it: snapped to the cell's centre, a retract from a cut's end
        touched the wall that cut had just made."""
        h = self.stamp_for(tool, (1, 0)).half
        cells = self._cells(points, h, self.heights.max() + RAPID_CLEARANCE, phases=True)
        for iy, ix, z, px, py in zip(*cells):
            stamp = self.stamp_for(tool, (int(px), int(py)))
            k = stamp.half
            window = self.heights[iy - k:iy + k + 1, ix - k:ix + k + 1]
            if (window - stamp.lift > z + RAPID_CLEARANCE).any():
                x = self.grid.x0 + (ix + px / PHASES + 0.5) * self.cell
                y = self.grid.y0 + (iy + py / PHASES + 0.5) * self.cell
                return (float(x), float(y), float(z))
        return None

def part_on_grid(part_heights, part_grid, part_offset, grid):
    """The part's top heights (a grid in the part frame) sampled at the
    centres of `grid` (the stock frame): the nearest part cell, NO_PART
    off the part's grid. The part sits on the bed (part_offset Z is 0)."""
    xs = grid.xs() - part_offset[0]
    ys = grid.ys() - part_offset[1]
    px, py = np.meshgrid(xs, ys)
    pts = np.column_stack([px.ravel(), py.ravel()])
    model = heightmap.nearest(part_heights, part_grid, pts).reshape(grid.shape)
    fx, fy = part_grid.to_index(pts[:, 0], pts[:, 1])
    outside = ((fx < 0) | (fy < 0) | (fx > part_grid.nx - 1) | (fy > part_grid.ny - 1)).reshape(grid.shape)
    model[outside] = NO_PART
    return model


# What the simulated stock shows at each grid point. The Preview draws the
# real part (smooth, closed, with its holes) and the stock's grid only
# where material is left (SURFACE_STOCK): drawing the grid where it has
# reached the part put a stepped copy of the part over the real one, and
# the two flickered (z-fighting).
SURFACE_STOCK = 0       # material still to cut
SURFACE_PART = 1        # cut down to the part
SURFACE_THROUGH = 2     # cut through to the bed
# How close to the part a cut counts as reaching it: finishing passes stop
# on it, roughing within a stock-to-leave; a bigger allowance still reads
# as material.
FINISH_TOLERANCE = 0.1
_THROUGH_Z = 0.01


def part_reach(part_heights):
    """The highest part height in each cell's 3 × 3 neighbourhood. The
    part's grid and the stock's don't line up, so a cell on a wall's edge
    can sample "no part" while the stock there is cut exactly to the part
    beside it; compared with this, it counts as finished, not as a thin
    rim of material along every wall."""
    out = part_heights.copy()
    padded = np.pad(part_heights, 1, constant_values=NO_PART)
    ny, nx = part_heights.shape
    for dy in range(3):
        for dx in range(3):
            np.maximum(out, padded[dy:dy + ny, dx:dx + nx], out=out)
    return out


def surface_states(heights, part_reach_heights, tolerance=FINISH_TOLERANCE):
    """SURFACE_* for each cell of `heights` (the simulated stock), against
    the part on the same grid (part_reach of it; NO_PART off the part).
    Where the stock top is the part's top (no facing needed), the cell is
    already finished: SURFACE_PART."""
    states = np.full(heights.shape, SURFACE_STOCK, dtype=np.uint8)
    states[heights <= part_reach_heights + tolerance] = SURFACE_PART
    states[heights <= _THROUGH_Z] = SURFACE_THROUGH
    return states


def material_field(cut, reach, tolerance=FINISH_TOLERANCE):
    """How far the stock (`cut`) is above where it would be finished: the
    part plus `tolerance` (`reach`, part_reach), or the bed off the part.
    > 0 where material is left, <= 0 where finished or through. The view
    cuts the drawn stock along its zero line (NcCamView._smooth_poly)."""
    reach = np.asarray(reach, dtype=float)
    floor = np.where(np.isfinite(reach), reach + tolerance, _THROUGH_Z)
    return np.asarray(cut, dtype=float) - floor


def quad_states(z, states):
    """The state of each quad of a point grid (ny - 1, nx - 1): its highest
    corner's. So a wall belongs to what stands above it: a wall of
    material left is drawn down to the part or the bed, and a quad whose
    top is finished is left to the real part."""
    # Pairwise rather than stacking the four corners: runs every playback
    # frame on the Pi, and this copies a quarter as much.
    top = z[:-1, :-1].copy()
    out = states[:-1, :-1].copy()
    for zc, sc in ((z[:-1, 1:], states[:-1, 1:]), (z[1:, 1:], states[1:, 1:]),
                   (z[1:, :-1], states[1:, :-1])):
        higher = zc > top
        np.copyto(top, zc, where=higher)
        np.copyto(out, sc, where=higher)
    return out


def program_samples(program):
    """[(path index, segment index, rapid, (N, 3) points)] in run order."""
    out = []
    for p, path in enumerate(program.paths):
        for s, seg in enumerate(path.segments):
            out.append((p, s, seg.rapid, seg.points))
    return out


@dataclass
class CheckResult:
    rapid_hits: list            # [(path title, (x, y, z))]
    gouge_cells: int
    gouge_depth: float          # mm, deepest
    stock: Stock                # the stock once the program has run


def run_checks(program, part_heights, part_grid, part_offset):
    """Cut the whole program on a fresh stock and check it. `part_heights`
    is the part's top-height grid in the part frame; `part_offset` puts the
    part frame in the stock frame."""
    stock = Stock(program.stock_size)
    hits = []
    for path in program.paths:
        for seg in path.segments:
            if seg.rapid:
                hit = stock.rapid_hits(seg.points, path.tool)
                if hit is not None and len(hits) < 50:
                    hits.append((path.title, hit))
            else:
                stock.cut(seg.points, path.tool)
    # The model on the stock's grid; the lowest of each cell and its
    # neighbours, so a wall that falls between two cells isn't a gouge.
    model = part_on_grid(part_heights, part_grid, part_offset, stock.grid)
    low = model.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            low = np.minimum(low, np.roll(np.roll(model, dy, axis=0), dx, axis=1))
    valid = np.isfinite(low)
    gouge = valid & (stock.heights < low - GOUGE_TOLERANCE)
    depth = float((low[gouge] - stock.heights[gouge]).max()) if gouge.any() else 0.0
    return CheckResult(hits, int(gouge.sum()), depth, stock)

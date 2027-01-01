# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Operations to toolpaths.

Everything is planned in the stock frame: the stock block is
[0, W] x [0, D] x [0, H], its bottom on the machine bed (Z 0), the part
centred in X and Y with its bottom on the bed. The G-code writer moves it
to the chosen work zero.

The 2.5D strategy, on the part's height grid (heightmap.py):

- Flatten the top: zigzag passes over the whole stock, stepping down to
  the part's top.
- Pockets, openings and steps: layer by layer, the tool may go where the
  nearest material is at least its radius away. The distance field to
  that material gives the offsets: the contours at radius, radius +
  stepover, ... clear the area from the inside out, ramping in along the
  first contour, and linking each contour to the next one out. The tool
  keeps the walls on its right (climb milling with M3).
- Holes: a drill pecks a hole of its own diameter; an end mill of half the
  hole or more spirals down (helix), then finishes the wall.
- Cut-out: the contour of the outline at the tool's radius, down to the
  spoilboard, lifted over the tabs on the last layers.
- Sloped faces (off by default): parallel passes following the surface.
- Chamfers: a V-bit of the chamfer's angle along its lower edge, so the
  bit's cone lies on the chamfer (chamfers.py finds them).

Before each rapid move down, the planner asks its own running copy of
the stock how high the material still is (simulate.Stock), so a rapid
never ends in material, whatever operations are on or off.
"""

import math
from dataclasses import dataclass, field, replace

import numpy as np

from . import heightmap, materials
from .heightmap import NO_PART, Grid
from .model import hole_mask, outside_mask
from .simulate import Stock

CLEARANCE = 5.0         # mm above the stock for rapid moves
_APPROACH = 1.0         # mm above the material where a rapid down stops
_LINK_SLACK = 1.6       # a link at depth spans at most this many stepovers


@dataclass
class Setup:
    material: str = materials.DEFAULT_MATERIAL
    stock_size: tuple = (0.0, 0.0, 0.0)     # W, D, H (mm)
    zero_xy: tuple = (0, 0)                 # 0/1/2: left/centre/right, front/centre/back
    zero_z: str = "top"                     # "top" of the stock or "bed"
    tabs: bool = True
    tab_count: int = 4
    tab_width: float = 6.0
    tab_height: float = 3.0
    overcut: float = 0.3                    # into the spoilboard
    quality: str = materials.DEFAULT_QUALITY

    def part_offset(self, part_size):
        return np.array([(self.stock_size[0] - part_size[0]) / 2,
                         (self.stock_size[1] - part_size[1]) / 2, 0.0])

    def zero_point(self):
        w, d, h = self.stock_size
        return np.array([self.zero_xy[0] * w / 2, self.zero_xy[1] * d / 2,
                         h if self.zero_z == "top" else 0.0])


def fit_stock(part_size, side_margin=2.0, top_margin=1.0):
    return (round(part_size[0] + 2 * side_margin, 3), round(part_size[1] + 2 * side_margin, 3),
            round(part_size[2] + top_margin, 3))


@dataclass
class Operation:
    """A row on the Operations step."""

    key: str            # flatten, pockets, holes:<diameter>, outline, slopes, chamfers:<angle>
    title: str
    detail: str
    color: str          # pocket, hole, outline, flatten, slope
    tool: int = None    # tool number
    enabled: bool = True
    holes: list = field(default_factory=list)
    chamfers: list = field(default_factory=list)


@dataclass
class Segment:
    rapid: bool
    points: np.ndarray      # (N, 3) stock frame
    feed: float = 0.0


@dataclass
class ToolPath:
    key: str
    title: str
    color: str
    tool: object
    cutting: object
    segments: list = field(default_factory=list)

    def length(self, rapid=None):
        total = 0.0
        for s in self.segments:
            if rapid is None or s.rapid == rapid:
                total += float(np.linalg.norm(np.diff(s.points, axis=0), axis=1).sum())
        return total


@dataclass
class Program:
    name: str
    setup: Setup
    stock_size: tuple
    part_offset: np.ndarray
    paths: list
    notes: list = field(default_factory=list)       # (ok: bool, text)

    def tools(self):
        seen, out = set(), []
        for p in self.paths:
            if p.tool.number not in seen:
                seen.add(p.tool.number)
                out.append(p.tool)
        return out

    def tool_changes(self):
        changes, current = 0, None
        for p in self.paths:
            if p.tool.number != current:
                changes += 1
                current = p.tool.number
        return changes

    def run_time(self, limits):
        """Estimated seconds: feeds at their rate, rapids at the machine's,
        plus a tool change and spindle start for each tool."""
        seconds = 0.0
        for p in self.paths:
            for s in p.segments:
                length = float(np.linalg.norm(np.diff(s.points, axis=0), axis=1).sum())
                rate = limits.rapid if s.rapid else max(1.0, s.feed)
                seconds += 60.0 * length / rate
        return seconds + 30.0 * self.tool_changes()


class PlanCancelled(Exception):
    pass


# -- polylines --------------------------------------------------------------


def simplify(points, tolerance):
    """Douglas-Peucker on an open (N, D) polyline."""
    points = np.asarray(points, dtype=float)
    if len(points) < 3:
        return points
    keep = np.zeros(len(points), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = points[i], points[j]
        ab = b - a
        seg = points[i + 1:j] - a
        denom = float(np.dot(ab, ab))
        if denom < 1e-18:
            dist = np.linalg.norm(seg, axis=1)
        else:
            t = np.clip(seg @ ab / denom, 0.0, 1.0)
            dist = np.linalg.norm(seg - t[:, None] * ab, axis=1)
        k = int(np.argmax(dist))
        if dist[k] > tolerance:
            keep[i + 1 + k] = True
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return points[keep]


def simplify_ring(ring, tolerance):
    """Douglas-Peucker on a closed ring (no repeated point)."""
    if len(ring) < 4:
        return ring
    far = int(np.argmax(np.linalg.norm(ring - ring[0], axis=1)))
    a = simplify(ring[:far + 1], tolerance)
    b = simplify(np.vstack([ring[far:], ring[:1]]), tolerance)
    return np.vstack([a, b[1:-1]])


def _ring_length(ring):
    closed = np.vstack([ring, ring[:1]])
    return float(np.linalg.norm(np.diff(closed, axis=0), axis=1).sum())


def _rotate_to(ring, point):
    k = int(np.argmin(np.sum((ring - point[:2]) ** 2, axis=1)))
    return np.vstack([ring[k:], ring[:k]])


def _orient_left(ring, field_, grid, cell):
    """`ring` turned so that higher `field_` values are on its left."""
    nxt = np.roll(ring, -1, axis=0)
    d = nxt - ring
    length = np.linalg.norm(d, axis=1)
    ok = length > 1e-9
    if not ok.any():
        return ring
    mid = (ring + nxt)[ok] / 2
    left = np.column_stack([-d[ok, 1], d[ok, 0]]) / length[ok, None] * (0.3 * cell)
    score = (heightmap.sample(field_, grid, mid + left) - heightmap.sample(field_, grid, mid - left)).sum()
    return ring if score >= 0 else ring[::-1]


def _walk(ring, start_index, distance):
    """Points along a closed ring from `start_index` for `distance` mm
    (going round as often as needed): (points, arc lengths)."""
    n = len(ring)
    pts = [ring[start_index % n]]
    acc = [0.0]
    travelled = 0.0
    i = start_index
    while travelled < distance - 1e-9:
        a, b = ring[i % n], ring[(i + 1) % n]
        seg = float(np.linalg.norm(b - a))
        if seg < 1e-12:
            i += 1
            continue
        if travelled + seg >= distance:
            t = (distance - travelled) / seg
            pts.append(a + (b - a) * t)
            acc.append(distance)
            break
        travelled += seg
        pts.append(b)
        acc.append(travelled)
        i += 1
        if i - start_index > 100_000:
            break
    return np.array(pts), np.array(acc)


# -- the path writer ---------------------------------------------------------


class _Writer:
    def __init__(self, path, stock, clearance_z):
        self.path = path
        self.stock = stock
        self.clear = clearance_z
        self.pos = None

    def _add(self, rapid, points, feed=0.0):
        points = np.asarray(points, dtype=float).reshape(-1, 3)
        if self.pos is not None:
            points = np.vstack([self.pos, points])
        if len(points) >= 2:
            seg = self.path.segments[-1] if self.path.segments else None
            if seg is not None and seg.rapid == rapid and seg.feed == feed and \
                    np.allclose(seg.points[-1], points[0]):
                seg.points = np.vstack([seg.points, points[1:]])
            else:
                self.path.segments.append(Segment(rapid, points, feed))
            if not rapid:
                self.stock.cut(points, self.path.tool)
        self.pos = points[-1].copy()

    def rapid(self, *points):
        self._add(True, points)

    def feed(self, points, feed):
        self._add(False, points, feed)

    def retract(self):
        if self.pos is not None and self.pos[2] < self.clear - 1e-9:
            self.rapid((self.pos[0], self.pos[1], self.clear))

    def approach(self, x, y):
        """Retract, travel over (x, y), come down to just above the
        material there. Returns the height reached."""
        if self.pos is None:
            self.rapid((x, y, self.clear))
        elif abs(self.pos[0] - x) > 1e-9 or abs(self.pos[1] - y) > 1e-9:
            self.retract()
            self.rapid((x, y, self.clear))
        top = self.stock.top_under(x, y, self.path.tool.radius)
        z = min(self.clear, (top if top != NO_PART else 0.0) + _APPROACH)
        if z < self.pos[2]:
            self.rapid((x, y, z))
        return self.pos[2]

    def plunge_to(self, z, feed):
        if z < self.pos[2]:
            self.feed((self.pos[0], self.pos[1], z), feed)

    def ramp_ring(self, ring, z_from, z_to, angle_deg, cutting):
        """Ramp down along the ring (2D) from z_from to z_to, then one full
        lap at z_to; starts at ring[0], ends back there."""
        perimeter = _ring_length(ring)
        drop = z_from - z_to
        if perimeter < 4 * self.stock.cell or drop <= 0:
            self.plunge_to(z_to, cutting.plunge)
        else:
            run = drop / math.tan(math.radians(angle_deg))
            pts, acc = _walk(ring, 0, run)
            z = z_from - drop * acc / max(run, 1e-9)
            self.feed(np.column_stack([pts, z]), cutting.feed)
            # Back to the start along the rest of the ring, then the lap.
            if run % perimeter > 1e-6:
                rest = perimeter - run % perimeter
                k = len(pts) - 1
                tail, _ = _walk(ring, 0, run + rest)
                tail = tail[k:]
                self.feed(np.column_stack([tail, np.full(len(tail), z_to)]), cutting.feed)
        lap = np.vstack([ring, ring[:1]])
        self.feed(np.column_stack([lap, np.full(len(lap), z_to)]), cutting.feed)


# -- operations -------------------------------------------------------------


@dataclass
class _Context:
    part: object
    features: object
    setup: Setup
    limits: materials.MachineLimits
    offset: np.ndarray
    grid: Grid              # planning grid, stock frame
    heights: np.ndarray     # part top heights on it (NO_PART: none)
    filled: np.ndarray      # inside the outline
    stock: Stock
    clearance: float
    top: float              # the part's top
    flatten: bool           # the top gets flattened first
    cancel: object = None
    notes: list = field(default_factory=list)   # (ok, text) for the program

    def check(self):
        if self.cancel is not None and self.cancel():
            raise PlanCancelled()

    @property
    def material_top(self):
        """Top of the material when an operation starts (outline, pockets)."""
        return self.top if self.flatten else self.setup.stock_size[2]


def _layers(start, targets, stepdown):
    """Depths from `start` down to the lowest target, every target hit
    exactly and no step deeper than `stepdown`."""
    out = []
    current = start
    for target in sorted({t for t in targets if t < start - 1e-6}, reverse=True):
        n = max(1, int(math.ceil((current - target) / stepdown - 1e-9)))
        out += [current - (current - target) * (i + 1) / n for i in range(n)]
        current = target
    return out


def _flatten(ctx, path, cutting):
    w, d, h = ctx.setup.stock_size
    r = path.tool.radius
    stepover = min(path.tool.diameter * 0.6, max(cutting.stepover, path.tool.diameter * 0.5))
    writer = _Writer(path, ctx.stock, ctx.clearance)
    levels = _layers(h, [ctx.top], cutting.stepdown)
    ys = np.linspace(0.0, d, max(2, int(math.ceil(d / stepover)) + 1))
    x_out = (-r - 2.0, w + r + 2.0)
    for li, z in enumerate(levels):
        ctx.check()
        rows = ys if li % 2 == 0 else ys[::-1]
        start_x = x_out[0]
        if li == 0:
            writer.rapid((start_x, rows[0], ctx.clearance))
            writer.rapid((start_x, rows[0], z + _APPROACH))
        writer.plunge_to(z, cutting.plunge)
        x = start_x
        for i, y in enumerate(rows):
            if i:
                writer.feed((x, y, z), cutting.feed)       # step over, outside the stock
            x = x_out[1] if x == x_out[0] else x_out[0]
            writer.feed((x, y, z), cutting.feed)
    writer.retract()


def _pocket_rings(ctx, heights, depth, radius, allowance, stepover, far):
    """The offset rings at `depth` as (region label, level, ring), and the
    distance field they come from."""
    cell = ctx.grid.cell
    material = heights > depth + 1e-4
    blocked = material | far
    dist = heightmap.distance_to(blocked, cell)
    first = radius + allowance
    peak = float(dist.max())
    if peak < first:
        return [], dist
    levels = [first]
    if stepover is not None:
        while levels[-1] + stepover < peak - 0.25 * cell:
            levels.append(levels[-1] + stepover)
    rings = heightmap.contours(dist, ctx.grid, levels)
    allowed = dist >= first
    labels, _ = heightmap.components(allowed)
    out = []
    for level, ring in rings:
        ring = simplify_ring(_orient_left(ring, dist, ctx.grid, cell), 0.01)
        if len(ring) < 3:
            continue
        lab = heightmap.nearest(labels, ctx.grid, ring[:1])[0]
        if lab == 0:  # the point fell on an edge cell: any of the ring's
            lab = int(np.max(heightmap.nearest(labels, ctx.grid, ring)))
        out.append((int(lab), level, ring))
    return out, dist


def _clear_of(field_, grid, a, b, level):
    """True when the straight move a -> b (2D) stays where `field_` (the
    distance to the material) is at least `level`."""
    a, b = np.asarray(a, dtype=float)[:2], np.asarray(b, dtype=float)[:2]
    n = max(2, int(math.ceil(np.linalg.norm(b - a) / (grid.cell / 2))) + 1)
    pts = a + (b - a) * np.linspace(0.0, 1.0, n)[:, None]
    return bool((heightmap.sample(field_, grid, pts) >= level - 0.02).all())


def _clear_layer(writer, rings, depth, z_above, cutting, stepover, dist, grid, level_min):
    """Cut a layer's rings: per region, the innermost first, each next ring
    reached by a short link at depth when it's right next to the last (and
    the link stays clear of the walls)."""
    regions = {}
    for lab, level, ring in rings:
        regions.setdefault(lab, []).append((level, ring))
    order = list(regions)
    pos = writer.pos
    while order:
        if pos is not None:
            order.sort(key=lambda lab: min(float(np.min(np.sum((r - pos[:2]) ** 2, axis=1)))
                                           for _, r in regions[lab]))
        lab = order.pop(0)
        group = sorted(regions[lab], key=lambda item: -item[0])
        last_level = None
        for level, ring in group:
            ring = _rotate_to(ring, writer.pos if writer.pos is not None else ring[0])
            here = writer.pos
            linked = (
                last_level is not None and here is not None
                and abs(here[2] - depth) < 1e-6
                and level < last_level
                and np.linalg.norm(ring[0] - here[:2]) <= _LINK_SLACK * stepover + 1e-6
                and _clear_of(dist, grid, here, ring[0], level_min)
            )
            if linked:
                writer.feed((ring[0][0], ring[0][1], depth), cutting.feed)
                lap = np.vstack([ring, ring[:1]])
                writer.feed(np.column_stack([lap, np.full(len(lap), depth)]), cutting.feed)
            else:
                z = writer.approach(ring[0][0], ring[0][1])
                writer.ramp_ring(ring, min(z, z_above), depth, cutting.ramp_degrees, cutting)
            last_level = level
        pos = writer.pos


def _finish_rings(writer, rings, depth, cutting, allowance, dist, grid, level):
    """One lap per wall ring at `depth`, entered from the cleared side: a
    lead-in from a point the roughing cleared, or, where the area is too
    tight for one, straight down onto the ring (only the wall stock left)."""
    for _, _, ring in rings:
        ring = _rotate_to(ring, writer.pos if writer.pos is not None else ring[0])
        d = ring[1] - ring[0]
        n = np.linalg.norm(d)
        if n < 1e-9:
            continue
        lead = ring[0] + np.array([-d[1], d[0]]) / n * (allowance + 0.5)
        if not _clear_of(dist, grid, lead, ring[0], level):
            lead = ring[0]
        writer.approach(lead[0], lead[1])
        writer.plunge_to(depth, cutting.plunge)
        lap = np.vstack([ring, ring[:1]])
        writer.feed(np.column_stack([np.vstack([lead, lap, lead]),
                                     np.full(len(lap) + 2, depth)]), cutting.feed)


def _pockets(ctx, path, cutting, holes_done):
    heights = hole_mask(holes_done, ctx.grid, ctx.heights) if holes_done else ctx.heights
    r = path.tool.radius + ctx.grid.cell / 2
    footprint_dist = heightmap.distance_to(ctx.filled, ctx.grid.cell)
    far = footprint_dist >= 2 * r - ctx.grid.cell
    targets = [z for z in ctx.features.floors if z < ctx.top - 1e-6]
    inside = ctx.filled & (heights < ctx.top - 1e-6)
    if (inside & (heights == NO_PART)).any():
        targets.append(-ctx.setup.overcut)
    if not targets:
        return
    start = ctx.material_top
    depths = _layers(start, targets, cutting.stepdown)
    writer = _Writer(path, ctx.stock, ctx.clearance)
    a = cutting.allowance
    finish = []
    z_above = start
    for depth in depths:
        ctx.check()
        region_depth = min(depth, ctx.top - 1e-3)
        rings, dist = _pocket_rings(ctx, heights, region_depth, r, a, cutting.stepover, far)
        if rings:
            _clear_layer(writer, rings, depth, z_above, cutting, cutting.stepover,
                         dist, ctx.grid, r + a)
            if a > 0:
                finish.append(depth)
        z_above = depth
    writer.retract()
    for depth in finish:
        ctx.check()
        region_depth = min(depth, ctx.top - 1e-3)
        rings, dist = _pocket_rings(ctx, heights, region_depth, r, 0.0, None, far)
        _finish_rings(writer, rings, depth, cutting, a, dist, ctx.grid, r)
        writer.retract()


def _helix(writer, x, y, rho, z_from, z_to, pitch, feed):
    """Counterclockwise helix (climb on a hole wall) around (x, y)."""
    turns = max(1e-6, (z_from - z_to) / pitch)
    # Points every 0.01 mm of chord error: few on a near-plunge (tiny rho).
    step = 2 * math.acos(max(-1.0, 1 - 0.01 / max(rho, 0.01)))
    steps_per_turn = max(12, min(72, int(math.ceil(2 * math.pi / max(step, 1e-3)))))
    n = max(2, int(math.ceil(turns * steps_per_turn)))
    t = np.linspace(0.0, turns * 2 * math.pi, n + 1)
    z = z_from - (z_from - z_to) * t / t[-1]
    pts = np.column_stack([x + rho * np.cos(t), y + rho * np.sin(t), z])
    writer.feed(pts, feed)
    lap = np.linspace(0.0, 2 * math.pi, steps_per_turn + 1) + t[-1]
    writer.feed(np.column_stack([x + rho * np.cos(lap), y + rho * np.sin(lap),
                                 np.full(len(lap), z_to)]), feed)


def _holes(ctx, path, cutting, holes):
    writer = _Writer(path, ctx.stock, ctx.clearance)
    tool = path.tool
    remaining = list(holes)
    while remaining:
        ctx.check()
        here = writer.pos if writer.pos is not None else np.zeros(3)
        remaining.sort(key=lambda h: (h.x + ctx.offset[0] - here[0]) ** 2 + (h.y + ctx.offset[1] - here[1]) ** 2)
        hole = remaining.pop(0)
        x, y = hole.x + ctx.offset[0], hole.y + ctx.offset[1]
        bottom = -ctx.setup.overcut if hole.through else hole.bottom
        radius = hole.diameter / 2
        finish = cutting.allowance
        rho = radius - tool.radius - finish
        if rho < 0.05:  # no room to leave wall stock: one spiral to size
            finish = 0.0
            rho = radius - tool.radius
        if tool.kind == "drill" or rho < 0.05:
            if tool.kind == "drill" and hole.through:
                bottom -= tool.radius / math.tan(math.radians(59))  # the point too
            z0 = writer.approach(x, y)
            peck = max(0.5, cutting.stepdown)
            z = z0
            while z > bottom + 1e-6:
                z_next = max(bottom, z - peck)
                writer.feed((x, y, z_next), cutting.plunge)
                z = z_next
                if z > bottom + 1e-6:
                    writer.rapid((x, y, z0))           # clear the chips
                    writer.rapid((x, y, z + 0.5))
            writer.rapid((x, y, z0))
            continue
        top = writer.approach(x + rho, y)
        pitch = min(cutting.stepdown, max(0.3, 2 * math.pi * rho * math.tan(math.radians(cutting.ramp_degrees))))
        _helix(writer, x, y, rho, top, bottom, pitch, cutting.feed)
        if finish > 0:
            final = radius - tool.radius
            ring = np.linspace(0.0, 2 * math.pi, 73)
            pts = np.column_stack([x + final * np.cos(ring), y + final * np.sin(ring), np.full(73, bottom)])
            writer.feed(pts, cutting.feed)
        writer.feed((x, y, bottom), cutting.feed)
        writer.rapid((x, y, ctx.clearance))


def _apply_tabs(points, arc, tabs, tab_top):
    """Lift a (N, 3) lap over the tab intervals [(start, end)] of arc length
    (points first split at each interval's ends)."""
    if not tabs:
        return points
    cuts = sorted({b for t in tabs for b in t if 0 < b < arc[-1]})
    pts, acc = [points[0]], [arc[0]]
    for i in range(1, len(points)):
        a0, a1 = arc[i - 1], arc[i]
        for c in cuts:
            if a0 < c < a1:
                t = (c - a0) / (a1 - a0)
                pts.append(points[i - 1] + (points[i] - points[i - 1]) * t)
                acc.append(c)
        pts.append(points[i])
        acc.append(a1)
    out = []
    for p, s in zip(pts, acc):
        inside = any(lo < s < hi for lo, hi in tabs)
        on_edge = any(abs(s - lo) < 1e-9 or abs(s - hi) < 1e-9 for lo, hi in tabs)
        q = p.copy()
        if inside and q[2] < tab_top:
            q[2] = tab_top
        if on_edge and p[2] < tab_top:
            low, high = p.copy(), p.copy()
            high[2] = tab_top
            entering = any(abs(s - lo) < 1e-9 for lo, _ in tabs)
            out += [low, high] if entering else [high, low]
            continue
        out.append(q)
    return np.array(out)


def _outline(ctx, path, cutting):
    tool = path.tool
    cell = ctx.grid.cell
    r = tool.radius + cell / 2
    a = cutting.allowance
    dist = heightmap.distance_to(ctx.filled, cell)
    writer = _Writer(path, ctx.stock, ctx.clearance)
    start = ctx.material_top
    depths = _layers(start, [-ctx.setup.overcut], cutting.stepdown)
    tab_top = ctx.setup.tab_height if ctx.setup.tabs and ctx.setup.tab_count > 0 else None
    for allowance in ([a, 0.0] if a > 0 else [0.0]):
        finishing = a > 0 and allowance == 0.0
        for _, ring in heightmap.contours(dist, ctx.grid, [r + allowance]):
            ctx.check()
            # The outside (farther from the part) on the left: the part is
            # on the right, climb milling with M3.
            ring = simplify_ring(_orient_left(ring, dist, ctx.grid, cell), 0.01)
            if len(ring) < 3:
                continue
            perimeter = _ring_length(ring)
            tabs = []
            if tab_top is not None:
                span = ctx.setup.tab_width + tool.diameter
                n = ctx.setup.tab_count
                tabs = [(perimeter * (i + 0.5) / n - span / 2, perimeter * (i + 0.5) / n + span / 2)
                        for i in range(n)]
            lap_xy = np.vstack([ring, ring[:1]])
            arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(lap_xy, axis=0), axis=1))])

            def lap_at(depth):
                lap = np.column_stack([lap_xy, np.full(len(lap_xy), depth)])
                return _apply_tabs(lap, arc, tabs, tab_top) if tabs else lap

            if finishing:
                # One lap per layer, entered from the slot the roughing cut.
                d = ring[1] - ring[0]
                lead = ring[0] + np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-9) * (a + 0.5)
                for depth in depths:
                    writer.approach(lead[0], lead[1])
                    writer.plunge_to(depth, cutting.plunge)
                    writer.feed((ring[0][0], ring[0][1], depth), cutting.feed)
                    writer.feed(lap_at(depth), cutting.feed)
                    writer.feed((lead[0], lead[1], writer.pos[2]), cutting.feed)
                    writer.retract()
                continue
            z_prev = min(writer.approach(ring[0][0], ring[0][1]), start)
            for depth in depths:
                # Ramp down along the outline, finish going round, then a lap.
                run = (z_prev - depth) / math.tan(math.radians(cutting.ramp_degrees))
                pts, acc = _walk(ring, 0, run + (perimeter - run % perimeter))
                z = np.maximum(depth, z_prev - (z_prev - depth) * acc / max(run, 1e-9))
                ramp = np.column_stack([pts, z])
                if tabs:
                    ramp = _ramp_tabs(ramp, acc % perimeter, tabs, tab_top)
                writer.feed(ramp, cutting.feed)
                writer.feed(lap_at(depth), cutting.feed)
                z_prev = depth
            writer.retract()

def _ramp_tabs(points, arc, tabs, tab_top):
    """Lift ramp points that fall on a tab (no splitting: the ramp's own
    point spacing is fine enough, and its z already varies)."""
    out = points.copy()
    for i, s in enumerate(arc):
        if any(lo <= s <= hi for lo, hi in tabs) and out[i, 2] < tab_top:
            out[i, 2] = tab_top
    return out


def _slopes(ctx, path, cutting, skip=()):
    tool = path.tool
    faces = set(ctx.features.sloped_faces) - set(skip)
    if not faces:
        return
    mesh = ctx.part.mesh
    keep = np.isin(mesh.triangle_face, list(faces))
    verts = mesh.vertices + ctx.offset
    cell = max(ctx.grid.cell, tool.radius / 12)
    w, d, _ = ctx.setup.stock_size
    grid = Grid.covering(0.0, 0.0, w, d, cell, margin=tool.diameter + 2)
    sloped = heightmap.top_heights(verts, mesh.triangles[keep], grid) != NO_PART
    if not sloped.any():
        return
    model = heightmap.top_heights(verts, mesh.triangles, grid)
    model[model == NO_PART] = -ctx.setup.overcut
    if tool.kind == "ball":
        tip = heightmap.dilate_ball(model, tool.radius, cell)
    else:
        tip = heightmap.dilate_flat(model, tool.radius + cell / 2, cell)
    near = heightmap.distance_to(sloped, cell) <= tool.radius
    rows, _ = np.nonzero(near)
    step = materials.finishing_stepover(tool, ctx.setup.quality)
    ys = np.arange(rows.min() * cell + grid.y0, rows.max() * cell + grid.y0 + cell, step)
    xs = grid.xs()
    writer = _Writer(path, ctx.stock, ctx.clearance)
    forward = True
    for y in ys:
        ctx.check()
        iy = int(round((y - grid.y0) / cell - 0.5))
        iy = min(max(iy, 0), grid.ny - 1)
        mask = near[iy]
        if not mask.any():
            continue
        # Runs of consecutive cells on the line.
        edges = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(int), [0]])))
        runs = list(zip(edges[::2], edges[1::2]))
        if not forward:
            runs = runs[::-1]
        for i0, i1 in runs:
            idx = np.arange(i0, i1)
            if not forward:
                idx = idx[::-1]
            pts = np.column_stack([xs[idx], np.full(len(idx), y), tip[iy, idx]])
            pts = simplify(pts, 0.005)
            writer.approach(pts[0][0], pts[0][1])
            writer.plunge_to(pts[0][2], cutting.plunge)
            writer.feed(pts, cutting.feed)
            writer.retract()
        forward = not forward


# -- chamfers -----------------------------------------------------------------

CHAMFER_ANGLE_TOLERANCE = 1.0   # degrees between a chamfer and its V-bit's half angle
_CHAMFER_MAX_STEP = 2.0         # mm of chamfer height per pass, at most
_CHAMFER_GOUGE = 0.08           # mm: a mesh's facets on a round chamfer differ this much
_CHAMFER_CHECK_STEP = 0.5       # mm between the points the gouge check tries


def vbit_for(tools, chamfer):
    """The V-bit that cuts `chamfer` in one go: its half angle is the
    chamfer's angle and its cone is taller than the chamfer. The smallest
    such bit (it reaches into the tightest corners), or None."""
    fits = [t for t in tools if t.kind == "vbit" and t.half_angle is not None
            and abs(t.half_angle - chamfer.angle) <= CHAMFER_ANGLE_TOLERANCE
            and t.cone_height >= chamfer.height - 1e-6]
    return min(fits, key=lambda t: (t.diameter, t.number)) if fits else None


def _miter(points, air, closed):
    """How much farther than the offset each point's tip must go so the
    offset is right on both segments at a corner (1 on a straight)."""
    n = len(points)
    factor = np.ones(n)
    for i in range(n):
        if not closed and i in (0, n - 1):
            continue
        d = points[(i + 1) % n, :2] - points[i - 1, :2]
        a = points[i, :2] - points[i - 1, :2]
        b = points[(i + 1) % n, :2] - points[i, :2]
        normals = []
        for seg in (a, b):
            length = float(np.hypot(*seg))
            if length > 1e-9:
                nrm = np.array([seg[1], -seg[0]]) / length
                normals.append(nrm if nrm @ air[i] >= 0 else -nrm)
        if normals and float(np.hypot(*d)) > 1e-9:
            factor[i] = 1.0 / max(0.5, min(float(nrm @ air[i]) for nrm in normals))
    return factor


def _vbit_gouge(ctx, tool, xy, z):
    """Deepest the V-bit's cone would cut into the part (mm) with its tip at
    each (x, y) of `xy` (stock frame), at tip height z; 0 when it doesn't."""
    grid, heights = ctx.grid, ctx.heights
    r = tool.radius
    tan_a = math.tan(math.radians(tool.half_angle))
    flat = tool.tip_diameter / 2
    k = int(math.ceil(r / grid.cell)) + 1
    worst = 0.0
    for x, y in xy:
        fx, fy = grid.to_index(x, y)
        ix, iy = int(round(float(fx))), int(round(float(fy)))
        y0, y1 = max(0, iy - k), min(grid.ny, iy + k + 1)
        x0, x1 = max(0, ix - k), min(grid.nx, ix + k + 1)
        if y0 >= y1 or x0 >= x1:
            continue
        window = heights[y0:y1, x0:x1]
        cx = grid.x0 + (np.arange(x0, x1) + 0.5) * grid.cell - x
        cy = grid.y0 + (np.arange(y0, y1) + 0.5) * grid.cell - y
        dist = np.hypot(cx[None, :], cy[:, None])
        inside = (dist <= r) & (window != NO_PART)
        if not inside.any():
            continue
        cone = z + np.maximum(0.0, dist - flat) / tan_a
        worst = max(worst, float((window - cone)[inside].max()))
    return worst


def chamfer_cutting(material, tool, chamfers, quality=materials.DEFAULT_QUALITY,
                    limits=materials.MachineLimits()):
    """Cutting values for a V-bit on `chamfers`: for the width it really
    cuts at (its full diameter only passes over the stock above the
    chamfer), and at most _CHAMFER_MAX_STEP of chamfer height per pass."""
    if tool.kind != "vbit" or tool.half_angle is None:
        return materials.cutting(material, tool, quality, limits)
    tan_a = math.tan(math.radians(tool.half_angle))
    widest = max((c.height * tan_a for c in chamfers), default=0.0)
    width = min(tool.diameter, max(1.0, 2 * (tool.tip_diameter / 2 + widest)))
    cut = materials.cutting(material, replace(tool, diameter=width, kind="flat"), quality, limits)
    return replace(cut, stepdown=min(cut.stepdown, _CHAMFER_MAX_STEP))


def _chamfers(ctx, path, cutting, chamfers):
    tool = path.tool
    if tool.kind != "vbit" or tool.half_angle is None:
        ctx.notes.append((False, f"{path.title}: T{tool.number} is not a V-bit with a known angle, skipped."))
        return
    tan_a = math.tan(math.radians(tool.half_angle))
    flat = tool.tip_diameter / 2
    cutting = chamfer_cutting(ctx.setup.material, tool, chamfers, ctx.setup.quality, ctx.limits)
    path.cutting = cutting
    writer = _Writer(path, ctx.stock, ctx.clearance)
    offset = ctx.offset
    for c in chamfers:
        ctx.check()
        what = f"Chamfer {c.size:g} mm × {90 - c.angle:.0f}°"
        if abs(tool.half_angle - c.angle) > CHAMFER_ANGLE_TOLERANCE:
            ctx.notes.append((False, f"{what}: T{tool.number} is a {tool.tip_angle:g}° V-bit, "
                                     f"it needs {c.tip_angle:.0f}°. Skipped."))
            continue
        if tool.cone_height < c.height - 1e-6:
            ctx.notes.append((False, f"{what}: T{tool.number}'s cone is only {tool.cone_height:.2f} mm "
                                     f"tall, the chamfer {c.height:.2f} mm. Skipped."))
            continue
        passes = max(1, int(math.ceil(c.height / cutting.stepdown - 1e-9)))
        for cp in c.paths:
            pts, air = cp.points.copy(), cp.air.copy()
            # Climb milling with M3: the part on the right of the travel.
            seg = np.diff(np.vstack([pts, pts[:1]]) if cp.closed else pts, axis=0)[:, :2]
            right = np.column_stack([seg[:, 1], -seg[:, 0]])
            if float((right * -air[:len(right)]).sum()) < 0:
                pts, air = pts[::-1].copy(), air[::-1].copy()
            miter = _miter(pts, air, cp.closed)
            xy0 = pts[:, :2] + offset[:2]

            def tip_xy(z, xy0=xy0, air=air, miter=miter):
                return xy0 + air * (((z - c.bottom) * tan_a + flat) * miter)[:, None]

            # The deepest pass decides: the others are the same cone moved
            # up the chamfer, away from the part.
            step = max(1, int(_CHAMFER_CHECK_STEP / max(cp.length / max(len(pts), 1), 1e-6)))
            gouge = _vbit_gouge(ctx, tool, tip_xy(c.bottom)[::step], c.bottom)
            if gouge > _CHAMFER_GOUGE:
                ctx.notes.append((False, f"{what}: T{tool.number} would cut {gouge:.2f} mm into the part "
                                         "beside it (the bit is too wide there). Skipped."))
                continue
            for k in range(1, passes + 1):
                ctx.check()
                z = c.top - c.height * k / passes
                xy = tip_xy(z)
                ring = np.column_stack([xy, np.full(len(xy), z)])
                if cp.closed:
                    ring = np.vstack([ring, ring[:1]])
                if k == 1 or not cp.closed:
                    writer.approach(ring[0][0], ring[0][1])
                    writer.plunge_to(z, cutting.plunge)
                else:
                    # Down the chamfer to the next pass's start: the tip
                    # moves along the face, into material only by one pass.
                    writer.feed(ring[:1], cutting.plunge)
                writer.feed(ring, cutting.feed)
                if not cp.closed:
                    writer.retract()
            writer.retract()


# -- default operations ----------------------------------------------------


def _usable(tools, kind=None):
    return [t for t in tools if t.kind != "vbit" and (kind is None or t.kind == kind)]


def pick_flat(tools, max_diameter, depth=None):
    """The largest flat end mill no wider than `max_diameter` that cuts
    `depth` (when its cutting length is known)."""
    fits = [t for t in _usable(tools, "flat") if t.diameter <= max_diameter + 1e-9
            and (depth is None or t.cut_length is None or t.cut_length >= depth - 1e-6)]
    return max(fits, key=lambda t: (t.diameter, -t.number)) if fits else None


def hole_tool(tools, diameter):
    """(tool, how) for a hole: a drill of its size, else an end mill of at
    least half its size that spirals; (None, None) when nothing fits."""
    drills = [t for t in _usable(tools, "drill") if abs(t.diameter - diameter) <= 0.05]
    if drills:
        return drills[0], "drill"
    mills = [t for t in _usable(tools, "flat") if diameter / 2 <= t.diameter < diameter - 0.1]
    if mills:
        return max(mills, key=lambda t: t.diameter), "spiral"
    return None, None


def default_operations(features, part_size, setup, tools):
    ops = []
    top = float(part_size[2])
    stock_h = setup.stock_size[2]
    if stock_h > top + 0.01:
        flat = _usable(tools, "flat")
        tool = max(flat, key=lambda t: t.diameter) if flat else None
        ops.append(Operation("flatten", "Flatten the top", f"{stock_h - top:g} mm off the top",
                             "flatten", tool.number if tool else None, tool is not None))
    regions = features.regions
    hole_ops = []
    by_d = {}
    for h in features.holes:
        by_d.setdefault(round(h.diameter, 3), []).append(h)
    for d, holes in sorted(by_d.items()):
        tool, how = hole_tool(tools, d)
        through = all(h.through for h in holes)
        depth_text = "through" if through else f"{max(h.depth for h in holes):g} mm deep"
        n = len(holes)
        detail = f"Ø{d:g} mm {depth_text} · " + (how or "no tool fits")
        hole_ops.append(Operation(f"holes:{d:g}", f"Cut {n} hole{'s' if n != 1 else ''}", detail,
                                  "hole", tool.number if tool else None, tool is not None, holes))
    if regions:
        narrow = min(min(r.width, r.length) for r in regions)
        depth = max(top - r.floor for r in regions) + setup.overcut
        tool = pick_flat(tools, narrow / 2, depth) or pick_flat(tools, narrow * 0.9)
        counts = {}
        for r in regions:
            counts[r.kind] = counts.get(r.kind, 0) + 1
        words = [f"{n} {k}{'s' if n != 1 else ''}" for k, n in counts.items()]
        sizes = {(round(r.width, 1), round(r.length, 1)) for r in regions}
        if len(sizes) == 1:
            w, l = next(iter(sizes))
            detail = f"{w:g} × {l:g} mm"
        else:
            detail = f"{len(regions)} areas"
        floors = {round(top - r.floor, 1) for r in regions if not r.through}
        if all(r.through for r in regions):
            detail += " · through"
        elif floors:
            detail += f" · {min(floors):g}–{max(floors):g} mm deep" if len(floors) > 1 else f" · {min(floors):g} mm deep"
        ops.append(Operation("pockets", "Cut " + ", ".join(words), detail, "pocket",
                             tool.number if tool else None, tool is not None))
    ops += hole_ops
    # The pockets' tool saves a change when it's stout enough for a slot the
    # part's full height; otherwise the largest end mill up to 8 mm.
    by_number = {t.number: t for t in tools}
    pocket_tool = by_number.get(next((o.tool for o in ops if o.key == "pockets" and o.tool), None))
    if pocket_tool is not None and pocket_tool.diameter >= 6.0 - 1e-6:
        outline = pocket_tool
    else:
        outline = (pick_flat(tools, 8.0, top + setup.overcut) or pocket_tool
                   or pick_flat(tools, 1e9))
    outline_tool = outline.number if outline else None
    tabs = f" · {setup.tab_count} tabs" if setup.tabs and setup.tab_count else ""
    ops.append(Operation("outline", "Cut out the part", f"{top:g} mm{tabs}", "outline",
                         outline_tool, outline_tool is not None))
    chamfer_ops = chamfer_operations(features, tools)
    chamfered = {f for o in chamfer_ops if o.tool is not None for c in o.chamfers for f in c.faces}
    other_sloped = [f for f in features.sloped_faces if f not in chamfered]
    if other_sloped:
        balls = _usable(tools, "ball")
        tool = (max(balls, key=lambda t: t.diameter) if balls
                else pick_flat(tools, 1e9))
        ops.append(Operation("slopes", "Finish sloped faces (3D)",
                             f"{len(other_sloped)} faces · parallel passes", "slope",
                             tool.number if tool else None, False))
    return ops + chamfer_ops


def chamfer_operations(features, tools):
    """One "Cut chamfers" row per V-bit angle the part's chamfers need, on
    with the smallest V-bit that cuts them all; off with "no V-bit" when
    the tool table has none of that angle."""
    by_angle = {}
    for c in getattr(features, "chamfers", ()):
        by_angle.setdefault(round(c.tip_angle), []).append(c)
    ops = []
    for angle, chamfers in sorted(by_angle.items()):
        need = max(chamfers, key=lambda c: c.height)
        tool = vbit_for(tools, need)
        n = len(chamfers)
        widths = sorted({c.size for c in chamfers})
        size = f"{widths[0]:g} mm" if len(widths) == 1 else f"{widths[0]:g}–{widths[-1]:g} mm"
        detail = f"{size} × {90 - angle / 2:g}° · " + (
            f"V-bit {angle:g}°" if tool else f"no {angle:g}° V-bit in the tool table")
        ops.append(Operation(f"chamfers:{angle:g}", f"Cut {n} chamfer{'s' if n != 1 else ''}", detail,
                             "slope", tool.number if tool else None, tool is not None,
                             chamfers=chamfers))
    return ops


# -- planning --------------------------------------------------------------


def plan(part, features, setup, operations, tools, limits=materials.MachineLimits(), cancel=None):
    """The Program for the enabled operations, in cutting order."""
    tools_by_number = {t.number: t for t in tools}
    w, d, h = setup.stock_size
    size = part.size
    if w < size[0] - 1e-6 or d < size[1] - 1e-6 or h < size[2] - 1e-6:
        raise ValueError("The stock is smaller than the part.")
    offset = setup.part_offset(size)
    max_d = max([t.diameter for t in tools] + [6.0])
    cell = features.grid.cell
    grid = Grid.covering(0.0, 0.0, w, d, cell, margin=max_d + 3.0)
    # The part's heights on the stock grid (same cell size, shifted).
    heights = part.heights_on(grid, offset)
    filled = ~outside_mask(heights)
    stock = Stock(setup.stock_size)
    flatten_on = any(o.key == "flatten" and o.enabled for o in operations)
    ctx = _Context(part, features, setup, limits, offset, grid, heights, filled, stock,
                   h + CLEARANCE, float(size[2]), flatten_on or h <= size[2] + 0.01, cancel)
    # Holes cut by their own operation are left out of the pockets.
    holes_done = []
    for o in operations:
        if o.enabled and o.key.startswith("holes:") and o.tool in tools_by_number:
            holes_done += [_shift_hole(hh, offset) for hh in o.holes]
    paths = []
    notes = ctx.notes
    # Faces a chamfer operation cuts are left out of the 3D finishing.
    chamfered = {f for o in operations if o.enabled and o.key.startswith("chamfers:")
                 and o.tool in tools_by_number for c in o.chamfers for f in c.faces}
    for op in _cutting_order(operations):
        if not op.enabled:
            continue
        tool = tools_by_number.get(op.tool)
        if tool is None:
            notes.append((False, f"{op.title}: no tool chosen, skipped."))
            continue
        cut = materials.cutting(setup.material, tool, setup.quality, limits)
        path = ToolPath(op.key, op.title, op.color, tool, cut)
        kind = op.key.split(":")[0]
        if kind == "flatten":
            _flatten(ctx, path, cut)
        elif kind == "pockets":
            _pockets(ctx, path, cut, holes_done)
        elif kind == "holes":
            _holes(ctx, path, cut, op.holes)
        elif kind == "outline":
            _outline(ctx, path, cut)
        elif kind == "slopes":
            _slopes(ctx, path, cut, chamfered)
        elif kind == "chamfers":
            _chamfers(ctx, path, cut, op.chamfers)
        if path.segments:
            paths.append(path)
    if not flatten_on and h > size[2] + 0.01:
        notes.append((False, f"The top isn't flattened: the part stays {h - size[2]:g} mm taller."))
    if set(features.sloped_faces) - chamfered and not any(o.key == "slopes" and o.enabled for o in operations):
        notes.append((False, "Sloped or curved faces aren't cut in 3D, so they are left as steps."))
    if features.undercut_faces:
        notes.append((False, f"{len(features.undercut_faces)} faces look down: a cut from the top can't reach them."))
    return Program(part.mesh.name or "part", setup, tuple(setup.stock_size), offset, paths, notes)


def _cutting_order(operations):
    """Flatten first (the top must be flat before anything is measured from
    it); the sloped faces and the chamfers (while the part is still held
    all round), then the cut-out last (the part comes free);
    pockets and holes in between, grouped so the tool that follows them
    goes last and the fewest tool changes are made."""
    def kind(o):
        return o.key.split(":")[0]

    first = [o for o in operations if kind(o) == "flatten"]
    middle = [o for o in operations if kind(o) in ("pockets", "holes")]
    last = ([o for o in operations if kind(o) == "slopes"]
            + [o for o in operations if kind(o) == "chamfers"]
            + [o for o in operations if kind(o) == "outline"])
    before = first[-1].tool if first and first[-1].enabled else None
    after = next((o.tool for o in last if o.enabled), None)
    # Stable: pockets before holes when the tools don't decide it.
    middle.sort(key=lambda o: (o.tool != before, o.tool == after, o.tool if o.tool is not None else -1,
                               kind(o) != "pockets"))
    return first + middle + last


def _shift_hole(hole, offset):
    from dataclasses import replace  # noqa: PLC0415

    return replace(hole, x=hole.x + offset[0], y=hole.y + offset[1])

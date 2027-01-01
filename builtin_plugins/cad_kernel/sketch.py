# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A sketch on a flat face: entities drawn with the mouse (snapped) or typed,
then its closed profiles for Extrude. No Qt, so it can be tested on its
own.

Coordinates are the sketch plane's (u, v) in mm: u along the plane's X
direction, v along Y = normal x X. A sketch on the plate's top face has
u = X and v = Y.

Entities (dicts, the way they are saved in the 3D feature):
- line: p1, p2
- rect: p1, p2 (opposite corners, along u and v)
- circle: c, r
- arc: c, r, a0, a1 (degrees, counterclockwise from a0 to a1)
- spline: pts (2 to MAX_SPLINE_POINTS fit points), closed (optional): a
  smooth curve through the points (spline_beziers: cubic Bezier pieces,
  the same the kernel builds, so the drawing is the part)

Dimensions and geometric constraints (constraints.py: horizontal,
coincident, tangent, parallel, ...) drive the entities: each one stays
true when another is set or a value is typed, and joined ends stay
joined. A line drawn level or plumb gets a horizontal / vertical
constraint (as in CAD programs), which can be deleted to turn it; a
sketch saved before constraints existed gets those when it opens, so it
behaves as it did.

Profiles: a rectangle or a circle is closed on its own; lines and arcs
that meet end to end and close up make a profile too. A profile inside an
odd number of others is a hole (cut out of the one around it, as in any
CAD program). Open lines are left out (construction lines).
"""

import math

from . import constraints as cs

MAX_ENTITIES = 400
MAX_SPLINE_POINTS = 64
_SPLINE_SAMPLES = 16    # drawn / measured points per Bezier piece
TOLERANCE = 1e-4        # mm: two ends this close are joined
_ARC_SAMPLES = 24


# The origin planes: their normals, as New Sketch picks them (XZ seen from
# the front: v is Z). Here, not in the sketcher, so code without Qt has
# them too (design_nodes).
ORIGIN_PLANES = {"XY": (0.0, 0.0, 1.0), "XZ": (0.0, -1.0, 0.0), "YZ": (1.0, 0.0, 0.0)}


def plane_basis(origin, normal):
    """The sketch plane for a face: X along world X when it can be (a top or
    bottom face, a front or back side), else along the horizontal."""
    n = _unit(normal)
    if abs(n[0]) < 0.9:
        x = (1.0, 0.0, 0.0)
    else:
        x = (0.0, 1.0, 0.0)
    dot = sum(a * b for a, b in zip(x, n))
    x = _unit(tuple(a - dot * b for a, b in zip(x, n)))
    return {"origin": [float(c) for c in origin], "normal": list(n), "xdir": list(x)}


def ydir(plane):
    n, x = plane["normal"], plane["xdir"]
    return [n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0]]


def to_world(plane, p, offset=0.0):
    o, x, y, n = plane["origin"], plane["xdir"], ydir(plane), plane["normal"]
    return tuple(o[k] + p[0] * x[k] + p[1] * y[k] + offset * n[k] for k in range(3))


def to_plane(plane, point):
    o, x, y = plane["origin"], plane["xdir"], ydir(plane)
    d = [point[k] - o[k] for k in range(3)]
    return (sum(d[k] * x[k] for k in range(3)), sum(d[k] * y[k] for k in range(3)))


def _unit(v):
    length = math.sqrt(sum(c * c for c in v))
    if length < 1e-12:
        raise ValueError("no direction")
    return tuple(c / length for c in v)


def _polar(c, r, degrees):
    a = math.radians(degrees)
    return (c[0] + r * math.cos(a), c[1] + r * math.sin(a))


def arc_ends(e):
    return _polar(e["c"], e["r"], e["a0"]), _polar(e["c"], e["r"], e["a1"])


def _sweep(e):
    sweep = (e["a1"] - e["a0"]) % 360.0
    return sweep if sweep > 1e-9 else 360.0


class Sketch:
    def __init__(self, plane, entities=None, dims=None, cons=None):
        self.plane = plane
        self.entities = [dict(e) for e in (entities or [])]
        for e in self.entities:
            check_entity(e)
        self.dims = [cs.check_dimension(self.entities, d) for d in (dims or [])]
        if cons is None:
            # Saved before constraints: level and plumb lines stayed so on
            # their own then; now a constraint each does it.
            self.cons = [c for i in range(len(self.entities)) for c in level_constraints(self.entities, i)]
        else:
            if not isinstance(cons, (list, tuple)) or len(cons) > cs.MAX_CONSTRAINTS:
                raise ValueError("The sketch's constraints are not valid.")
            self.cons = [cs.check_constraint(self.entities, c) for c in cons]

    @property
    def origin(self):
        """The model's origin in this sketch's plane (u, v): (0, 0) on an
        origin plane; on a face, where the origin is seen from straight
        above the plane. Shown in the sketch; points snap and can be held
        coincident to it."""
        u, v = to_plane(self.plane, (0.0, 0.0, 0.0))
        return (u, v)

    # -- editing ------------------------------------------------------------

    def add(self, entity, auto=True):
        """Add a shape; its index. A level or plumb line gets a horizontal
        or vertical constraint (`auto`)."""
        if len(self.entities) >= MAX_ENTITIES:
            raise ValueError(f"A sketch has at most {MAX_ENTITIES} entities.")
        check_entity(entity)
        self.entities.append(dict(entity))
        index = len(self.entities) - 1
        if auto and len(self.cons) < cs.MAX_CONSTRAINTS:
            self.cons += level_constraints(self.entities, index)
        return index

    def replace(self, index, entity):
        """A typed change to an entity; the dimensions then hold again (the
        entity's first point stays). ValueError, and no change, when they
        can't."""
        check_entity(entity)
        entities = list(self.entities)
        entities[index] = dict(entity)
        first = cs.point_names(entity)[0]
        self._apply(entities, self.dims, anchor=[[index, first]])

    def move_point(self, ref, p):
        """Point `ref` dragged to `p`: the shape changes there and the
        dimensions and constraints hold again, with the dragged point kept
        as near the pointer as they allow. ValueError, no change, when
        they can't."""
        index, name = ref
        entities = list(self.entities)
        entities[index] = moved_point(entities[index], name, p)
        check_entity(entities[index])
        self._apply(entities, self.dims, anchor=[ref])

    def remove(self, index):
        """Delete entity `index`; its dimensions go, the others follow the
        entities after it down by one."""
        if not 0 <= index < len(self.entities):
            return
        self.dims = [_renumber(d, index) for d in self.dims if index not in _dim_entities(d)]
        self.cons = [cs.renumber_constraint(c, index) for c in self.cons if index not in cs.constraint_entities(c)]
        self.entities.pop(index)

    def remove_many(self, indices):
        """Delete several shapes (their dimensions and constraints go)."""
        for index in sorted(set(indices), reverse=True):
            self.remove(index)

    def set_construction(self, indices, on):
        """Make shapes construction geometry (guides) or normal lines; the
        dimensions and constraints don't change, nothing moves."""
        for index in indices:
            if 0 <= index < len(self.entities):
                e = dict(self.entities[index])
                if on:
                    e["construction"] = True
                else:
                    e.pop("construction", None)
                self.entities[index] = e

    def remove_last(self):
        if self.entities:
            last = len(self.entities) - 1
            self.dims = [d for d in self.dims if last not in _dim_entities(d)]
            self.cons = [c for c in self.cons if last not in cs.constraint_entities(c)]
            self.entities.pop()

    # -- dimensions -----------------------------------------------------------

    def add_dimension(self, dim):
        """Add a dimension (its value applied); its index. ValueError when
        it can't hold with the others (nothing changes then)."""
        if len(self.dims) >= cs.MAX_DIMENSIONS:
            raise ValueError(f"A sketch has at most {cs.MAX_DIMENSIONS} dimensions.")
        dim = cs.check_dimension(self.entities, dim)
        if any(_same(dim, d) for d in self.dims):
            raise ValueError("That is already dimensioned: tap its dimension to change it.")
        self._apply(self.entities, self.dims + [dim], anchor=cs.anchors(dim))
        return len(self.dims) - 1

    def set_dimension(self, index, value, axis=None):
        dim = dict(self.dims[index], value=value)
        if axis is not None and dim["kind"] == "distance":
            dim["axis"] = axis
        dim = cs.check_dimension(self.entities, dim)
        dims = list(self.dims)
        dims[index] = dim
        self._apply(self.entities, dims, anchor=cs.anchors(dim))

    def remove_dimension(self, index):
        del self.dims[index]

    def place_dimension(self, index, dim):
        """Dimension `index` drawn elsewhere (dragged: a new "offset" or
        "angle"); the shapes don't move, so the solver isn't asked."""
        placed = cs.check_dimension(self.entities, dim)
        if {k: v for k, v in placed.items() if k not in ("offset", "angle")} != \
                {k: v for k, v in self.dims[index].items() if k not in ("offset", "angle")}:
            raise ValueError("Only where a dimension is drawn changes here.")
        self.dims[index] = placed

    # -- geometric constraints -----------------------------------------------------

    def add_constraint(self, con):
        """Add a geometric constraint (the shapes move so it holds; what
        was picked first stays); its index. ValueError, no change, when it
        is there already or can't hold with the rest."""
        if len(self.cons) >= cs.MAX_CONSTRAINTS:
            raise ValueError(f"A sketch has at most {cs.MAX_CONSTRAINTS} constraints.")
        con = cs.check_constraint(self.entities, con)
        if any(cs.same_constraint(con, c) for c in self.cons):
            raise ValueError("That constraint is already there.")
        self._apply(self.entities, self.dims, anchor=cs.constraint_anchors(self.entities, con),
                    cons=self.cons + [con])
        return len(self.cons) - 1

    def remove_constraint(self, index):
        """Delete constraint `index`; the shapes stay as they are."""
        if 0 <= index < len(self.cons):
            del self.cons[index]

    def _apply(self, entities, dims, anchor=(), cons=None):
        cons = self.cons if cons is None else cons
        solved = cs.solve(entities, dims, anchor, cons)
        try:
            for e in solved:
                check_entity(e)
        except ValueError:
            # e.g. horizontal and vertical on one line: it holds only as a dot.
            raise cs.ConstraintError("That would squash a shape to nothing: change or delete a dimension "
                                     "or a constraint.") from None
        self.entities, self.dims, self.cons = solved, [dict(d) for d in dims], [dict(c) for c in cons]

    # -- what a tap is on -------------------------------------------------------

    def nearest_point(self, point, reach):
        """The ref ([entity, name]) of the entity point nearest `point`
        within `reach` mm, or None."""
        best, best_d = None, reach
        for i, e in enumerate(self.entities):
            for name in cs.point_names(e):
                d = math.dist(point, cs.point(self.entities, [i, name]))
                # Strictly nearer: of points that coincide (joined ends), the
                # first entity's.
                if d < best_d or (best is None and d <= reach):
                    best, best_d = [i, name], d
        return best

    def nearest_entity(self, point, reach):
        """(index, side) of the entity whose outline passes nearest
        `point` within `reach` mm, or None; side is "h" / "v" for the
        rectangle side tapped (else None)."""
        best, best_d = None, reach
        for i, e in enumerate(self.entities):
            d, side = _distance_to(e, point)
            if d <= best_d:
                best, best_d = (i, side), d
        return best

    def nearest_curve(self, point, reach):
        """The curve ref (constraints.CURVES: a line's or circle's "edge", a
        rectangle's side "s0".."s3") nearest `point` within `reach` mm, or
        None."""
        best, best_d = None, reach
        for i, e in enumerate(self.entities):
            for part in cs.CURVES[e["kind"]]:
                if e["kind"] == "rect":
                    a, b = curve_segment(e, part)
                    d = _segment_distance(point, a, b)
                else:
                    d = _distance_to(e, point)[0]
                if d <= best_d:
                    best, best_d = [i, part], d
        return best

    # -- snapping -------------------------------------------------------------

    def key_points(self):
        """Ends, corners, middles and centres: where a new point snaps to."""
        points = []
        for e in self.entities:
            if e["kind"] == "line":
                p, q = e["p1"], e["p2"]
                points += [tuple(p), tuple(q), ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)]
            elif e["kind"] == "rect":
                (u0, v0), (u1, v1) = e["p1"], e["p2"]
                points += [(u0, v0), (u1, v0), (u1, v1), (u0, v1), ((u0 + u1) / 2, (v0 + v1) / 2),
                           ((u0 + u1) / 2, v0), ((u0 + u1) / 2, v1), (u0, (v0 + v1) / 2), (u1, (v0 + v1) / 2)]
            elif e["kind"] == "circle":
                c, r = e["c"], e["r"]
                points += [tuple(c)] + [_polar(c, r, a) for a in (0, 90, 180, 270)]
            elif e["kind"] == "arc":
                points += [tuple(e["c"]), *arc_ends(e)]
            elif e["kind"] == "spline":
                points += [tuple(p) for p in e["pts"]]
        return points

    def snap(self, point, step, reach, extra=()):
        """The snapped point and what it snapped to ("point" or "grid"):
        the nearest key point within `reach` mm (also `extra`, e.g. the
        sketch origin), otherwise the grid of `step` mm."""
        best, best_d = None, reach
        for p in list(self.key_points()) + list(extra):
            dist = math.dist(point, p)
            if dist <= best_d:
                best, best_d = p, dist
        if best is not None:
            return (float(best[0]), float(best[1])), "point"
        if step > 0:
            return (round(point[0] / step) * step, round(point[1] / step) * step), "grid"
        return (float(point[0]), float(point[1])), "free"

    # -- profiles ------------------------------------------------------------------

    def profiles(self):
        """(loops, holes, open_count): each loop a list of segments
        ("L", p, q) / ("A", p, mid, q) / ("C", c, r) in (u, v); holes the
        indices of loops inside an odd number of others; open_count the
        lines and arcs that close no profile."""
        loops = []
        chain = []
        for e in self.entities:
            if e.get("construction"):
                continue  # construction geometry: a guide, never a profile
            if e["kind"] == "rect":
                (u0, v0), (u1, v1) = e["p1"], e["p2"]
                corners = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
                loops.append([("L", corners[i], corners[(i + 1) % 4]) for i in range(4)])
            elif e["kind"] == "circle":
                loops.append([("C", tuple(e["c"]), e["r"])])
            elif e["kind"] == "line":
                chain.append(("L", tuple(e["p1"]), tuple(e["p2"])))
            elif e["kind"] == "arc":
                if _sweep(e) >= 360.0 - 1e-9:
                    loops.append([("C", tuple(e["c"]), e["r"])])
                else:
                    p, q = arc_ends(e)
                    mid = _polar(e["c"], e["r"], e["a0"] + _sweep(e) / 2)
                    chain.append(("A", p, mid, q))
            elif e["kind"] == "spline":
                # Its Bezier pieces join end to end like lines: a closed
                # spline closes up on its own, an open one with other shapes.
                pieces = [("B",) + tuple(b) for b in spline_beziers(e["pts"], e.get("closed"))]
                if e.get("closed"):
                    loops.append(pieces)
                else:
                    chain += pieces
        closed, open_count = _chain_loops(chain)
        loops += closed
        rings = [_sample(loop) for loop in loops]
        holes = []
        for i, ring in enumerate(rings):
            # Wholly inside: a profile that only overlaps a bigger one is
            # joined to it, not cut out of it.
            inside = sum(1 for j, other in enumerate(rings)
                         if j != i and _area_of(other) > _area_of(ring) and all(_inside(p, other) for p in ring))
            if inside % 2:
                holes.append(i)
        return loops, holes, open_count

    def to_dict(self):
        return {"plane": dict(self.plane), "entities": [dict(e) for e in self.entities],
                "dims": [dict(d) for d in self.dims], "cons": [dict(c) for c in self.cons]}


def level_constraints(entities, index):
    """A horizontal or vertical constraint for line `index` when it is
    drawn level or plumb (else none)."""
    e = entities[index]
    if e["kind"] != "line":
        return []
    if abs(e["p1"][1] - e["p2"][1]) < TOLERANCE:
        return [{"kind": "horizontal", "line": [index, "edge"]}]
    if abs(e["p1"][0] - e["p2"][0]) < TOLERANCE:
        return [{"kind": "vertical", "line": [index, "edge"]}]
    return []


def origin_constraints(entities, index, origin):
    """A coincident-to-origin constraint for shape `index` when one of its
    points (or a rectangle's centre) was drawn on `origin`, else none: a
    shape snapped to the origin stays there as the sketch changes. One per
    shape: two of its points can't both be there."""
    e = entities[index]
    for name in cs.ref_names(e):
        if math.dist(cs.point(entities, [index, name]), origin) < TOLERANCE:
            return [{"kind": "coincident", "a": [index, name], "origin": [float(origin[0]), float(origin[1])]}]
    return []


def _dim_entities(dim):
    if dim["kind"] == "distance":
        return {dim["a"][0], dim["b"][0]}
    return {dim["entity"]}


def _renumber(dim, removed):
    """`dim` once entity `removed` is gone (it doesn't use it)."""
    def shift(i):
        return i - 1 if i > removed else i

    dim = dict(dim)
    if dim["kind"] == "distance":
        dim["a"] = [shift(dim["a"][0]), dim["a"][1]]
        dim["b"] = [shift(dim["b"][0]), dim["b"][1]]
    else:
        dim["entity"] = shift(dim["entity"])
    return dim


def moved_point(entity, name, p):
    """`entity` with its point `name` (constraints.POINTS) at `p` (u, v): a
    line's end, a rectangle's corner (its two neighbour sides follow), a
    circle's or arc's centre, an arc's end (its angle; the radius stays)."""
    e = dict(entity)
    u, v = float(p[0]), float(p[1])
    kind = e["kind"]
    if kind == "line":
        e[name] = [u, v]
    elif kind == "rect":
        (u0, v0), (u1, v1) = e["p1"], e["p2"]
        if name == "c0":
            u0, v0 = u, v
        elif name == "c1":
            u1, v0 = u, v
        elif name == "c2":
            u1, v1 = u, v
        else:
            u0, v1 = u, v
        e["p1"], e["p2"] = [u0, v0], [u1, v1]
    elif name == "c":
        e["c"] = [u, v]
    elif kind == "spline":
        pts = [list(p) for p in e["pts"]]
        pts[int(name[1:])] = [u, v]
        e["pts"] = pts
    else:  # an arc's end
        key = "a0" if name == "p1" else "a1"
        e[key] = math.degrees(math.atan2(v - e["c"][1], u - e["c"][0]))
    return e


def _same(a, b):
    if a["kind"] != b["kind"]:
        return False
    if a["kind"] == "distance":
        return {tuple(a["a"]), tuple(a["b"])} == {tuple(b["a"]), tuple(b["b"])} and a["axis"] == b["axis"]
    return a["entity"] == b["entity"]


def _segment_distance(p, a, b):
    ab = (b[0] - a[0], b[1] - a[1])
    length2 = ab[0] ** 2 + ab[1] ** 2
    t = 0.0 if length2 < 1e-18 else max(0.0, min(1.0, ((p[0] - a[0]) * ab[0] + (p[1] - a[1]) * ab[1]) / length2))
    return math.dist(p, (a[0] + t * ab[0], a[1] + t * ab[1]))


def _distance_to(e, p):
    """The distance from p to the entity's outline, and for a rectangle
    which way the nearest side runs ("h" or "v")."""
    kind = e["kind"]
    if kind == "line":
        return _segment_distance(p, e["p1"], e["p2"]), None
    if kind == "rect":
        (u0, v0), (u1, v1) = e["p1"], e["p2"]
        sides = [(_segment_distance(p, (u0, v0), (u1, v0)), "h"), (_segment_distance(p, (u0, v1), (u1, v1)), "h"),
                 (_segment_distance(p, (u0, v0), (u0, v1)), "v"), (_segment_distance(p, (u1, v0), (u1, v1)), "v")]
        return min(sides)
    if kind == "spline":
        line = spline_polyline(e)
        return min(_segment_distance(p, line[k], line[k + 1]) for k in range(len(line) - 1)), None
    d = abs(math.dist(p, e["c"]) - e["r"])
    if kind == "arc":
        angle = math.degrees(math.atan2(p[1] - e["c"][1], p[0] - e["c"][0]))
        if (angle - e["a0"]) % 360.0 > _sweep(e) + 1e-9:
            d = min(math.dist(p, q) for q in arc_ends(e))
    return d, None


def dimension_for(sketch, entity_index, side=None):
    """The dimension a tap on an entity asks for (its value as drawn):
    a line's length, a rectangle's width (a horizontal side) or height, a
    circle's diameter, an arc's radius."""
    e = sketch.entities[entity_index]
    if e["kind"] == "spline":
        raise ValueError("A spline has no size of its own: dimension between its points.")
    kind = {"line": "length", "rect": "height" if side == "v" else "width", "circle": "diameter",
            "arc": "radius"}[e["kind"]]
    dim = {"kind": kind, "entity": entity_index, "value": 0.0}
    dim["value"] = cs.measure(sketch.entities, dim)
    return dim


def distance_between(sketch, a, b):
    """A distance between two points: horizontal or vertical when they
    already line up that way, else aligned."""
    pa, pb = cs.point(sketch.entities, a), cs.point(sketch.entities, b)
    du, dv = abs(pb[0] - pa[0]), abs(pb[1] - pa[1])
    axis = "horizontal" if dv < TOLERANCE else "vertical" if du < TOLERANCE else "aligned"
    dim = {"kind": "distance", "a": list(a), "b": list(b), "axis": axis, "value": 0.0}
    dim["value"] = cs.measure(sketch.entities, dim)
    return dim


def format_mm(value):
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def dimension_text(dim):
    value = format_mm(dim["value"])
    return {"diameter": f"Ø{value}", "radius": f"R{value}"}.get(dim["kind"], value)


# A new dimension's line from the shape, in gaps (6 px): 48 px, clear of
# the shape's points and of the value box under its text.
DIM_OFFSET_GAPS = 8
# Extension lines start this far off the shape and run this far past the
# dimension line (in gaps), as drawings do: the shape's own edge stays
# clear.
_EXT_GAP = 0.5
_EXT_PAST = 0.5
# The value sits in a break in the dimension line: its half width, in
# gaps, per character and for the margin around it (at 15 px text; the
# text size, Settings > Design > Viewport, scales it: set_text_px).
_TEXT_CHAR_GAPS = 0.75
_TEXT_PAD_GAPS = 0.8
TEXT_PX_BASE = 15
_text_scale = 1.0


def set_text_px(px):
    """The dimension values' text size (px): their break in the dimension
    line and their distance from it grow with it. One size for every
    sketch (a setting of the view), so kept here, not per sketch."""
    global _text_scale
    try:
        px = float(px)
    except (TypeError, ValueError):
        return
    if px > 0 and px == px:
        _text_scale = min(3.0, max(0.5, px / TEXT_PX_BASE))

# Arrowheads, in multiples of the gap (6 px): 12 px long, 8 px wide.
_ARROW_LENGTH = 2.0
_ARROW_HALF_WIDTH = 0.65


def _dimension_frame(sketch, dim, gap):
    """Where a straight dimension sits: its two measured points a, b, how
    its line runs ("h", "v" or "aligned"), the unit normal the offset is
    along, the reference the offset counts from, and the default offset
    (a few pixels outside the drawing)."""
    entities = sketch.entities
    kind = dim["kind"]
    if kind == "length":
        a, b = entities[dim["entity"]]["p1"], entities[dim["entity"]]["p2"]
        axis = "aligned"
    elif kind in ("width", "height"):
        # A rectangle's side, measured on the side the dimension is on: the
        # offset counts from the rectangle's middle, so dragging it past the
        # middle moves its extension lines to the other side.
        (u0, v0), (u1, v1) = entities[dim["entity"]]["p1"], entities[dim["entity"]]["p2"]
        lo_u, hi_u, lo_v, hi_v = min(u0, u1), max(u0, u1), min(v0, v1), max(v0, v1)
        standoff = _standoff(dim, gap)
        if kind == "width":
            middle = (lo_v + hi_v) / 2
            # Below (flip: above), its standoff from that side.
            default = (hi_v + standoff if dim.get("flip") else lo_v - standoff) - middle
            v = hi_v if dim.get("offset", default) > 0 else lo_v
            return (lo_u, v), (hi_u, v), "h", (0.0, 1.0), middle, default
        middle = (lo_u + hi_u) / 2
        default = (lo_u - standoff if dim.get("flip") else hi_u + standoff) - middle   # right (flip: left)
        u = lo_u if dim.get("offset", default) < 0 else hi_u
        return (u, lo_v), (u, hi_v), "v", (1.0, 0.0), middle, default
    else:
        a, b = cs.point(entities, dim["a"]), cs.point(entities, dim["b"])
        axis = dim["axis"]
    a, b = tuple(a), tuple(b)
    if axis in ("horizontal", "below"):
        mean = (a[1] + b[1]) / 2
        level = (min(a[1], b[1]) - _standoff(dim, gap)) if axis == "below" else max(a[1], b[1]) + _standoff(dim, gap)
        return a, b, "h", (0.0, 1.0), mean, level - mean
    if axis in ("vertical", "right"):
        mean = (a[0] + b[0]) / 2
        return a, b, "v", (1.0, 0.0), mean, max(a[0], b[0]) + _standoff(dim, gap) - mean
    du, dv = b[0] - a[0], b[1] - a[1]
    length = math.hypot(du, dv) or 1.0
    n = (-dv / length, du / length)
    default = _standoff(dim, gap)
    # On the outside of the drawing (away from its middle), as CAD programs
    # place them, not across the shape.
    keys = sketch.key_points()
    if keys:
        centre = (sum(k[0] for k in keys) / len(keys), sum(k[1] for k in keys) / len(keys))
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if n[0] * (mid[0] - centre[0]) + n[1] * (mid[1] - centre[1]) < 0:
            default = -default
    return a, b, "aligned", n, 0.0, default


def _standoff(dim, gap):
    """How far outside the shape a dimension not dragged yet sits (mm):
    its own, fixed when it was added, else DIM_OFFSET_GAPS at this zoom."""
    return dim.get("standoff", gap * DIM_OFFSET_GAPS)


def fixed_placement(sketch, dim, gap):
    """`dim` as it is added: where it shows now is kept in mm, so zooming
    out later doesn't carry it away from the shape (a distance counted in
    pixels grows in mm as the view zooms out). A dragged one keeps its
    offset; an aligned one keeps its side (it would follow the sketch's
    middle as shapes are added); a circle's its angle."""
    dim = dict(dim)
    if dim["kind"] in ("diameter", "radius"):
        dim.setdefault("angle", _radial_angle(sketch, dim))
        return dim
    if "offset" in dim:
        return dim
    _a, _b, run, _n, _ref, default = _dimension_frame(sketch, dim, gap)
    if run == "aligned":
        dim["offset"] = default
    else:
        dim["standoff"] = gap * DIM_OFFSET_GAPS
    return dim


def _radial_angle(sketch, dim):
    e = sketch.entities[dim["entity"]]
    if "angle" in dim:
        return dim["angle"]
    return 45.0 if dim["kind"] == "diameter" else e["a0"] + _sweep(e) / 2


def _arrow(tip, toward, gap):
    """A filled arrowhead (three (u, v) points) at `tip`, pointing away
    from `toward` (its base is on the line towards it)."""
    du, dv = tip[0] - toward[0], tip[1] - toward[1]
    length = math.hypot(du, dv)
    if length < 1e-12:
        return None
    t = (du / length, dv / length)
    size, half = gap * _ARROW_LENGTH, gap * _ARROW_HALF_WIDTH
    base = (tip[0] - t[0] * size, tip[1] - t[1] * size)
    return (tuple(tip), (base[0] - t[1] * half, base[1] + t[0] * half),
            (base[0] + t[1] * half, base[1] - t[0] * half))


def _dimension_geometry(sketch, dim, gap):
    """(lines, text position, arrowheads) of a dimension, in (u, v)."""
    kind = dim["kind"]
    if kind in ("diameter", "radius"):
        e = sketch.entities[dim["entity"]]
        c, r = e["c"], e["r"]
        angle = _radial_angle(sketch, dim)
        out = _polar(c, r + gap * 2.5, angle)
        start = _polar(c, -r, angle) if kind == "diameter" else tuple(c)
        arrows = [_arrow(_polar(c, r, angle), c, gap)]
        if kind == "diameter":
            arrows.append(_arrow(_polar(c, -r, angle), c, gap))
        return [[start, out]], _polar(c, r + gap * 4.0, angle), [a for a in arrows if a]
    a, b, run, n, ref, default = _dimension_frame(sketch, dim, gap)
    offset = dim.get("offset", default)
    if run == "h":
        p, q = (a[0], ref + offset), (b[0], ref + offset)
    elif run == "v":
        p, q = (ref + offset, a[1]), (ref + offset, b[1])
    else:
        p, q = (a[0] + n[0] * offset, a[1] + n[1] * offset), (b[0] + n[0] * offset, b[1] + n[1] * offset)
    lines = [_extension(a, p, gap), _extension(b, q, gap)]
    arrows = []
    span = math.dist(p, q)
    mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
    side = 1.0 if offset >= 0 else -1.0
    text = (mid[0] + n[0] * side * gap * 1.6 * _text_scale, mid[1] + n[1] * side * gap * 1.6 * _text_scale)
    half = gap * _text_scale * (_TEXT_CHAR_GAPS * len(dimension_text(dim)) + _TEXT_PAD_GAPS)
    if span > 1e-9:
        t = ((q[0] - p[0]) / span, (q[1] - p[1]) / span)
        size = gap * _ARROW_LENGTH
        if span >= 2 * half + size * 2.5:
            # The value in the middle of the line, the line broken round
            # it, the arrows inside pointing out at the extension lines.
            text = mid
            lines += [[p, (mid[0] - t[0] * half, mid[1] - t[1] * half)],
                      [(mid[0] + t[0] * half, mid[1] + t[1] * half), q]]
            arrows = [_arrow(p, q, gap), _arrow(q, p, gap)]
        elif span >= size * 2.5:
            # No room for the value in the line: beside it.
            lines.append([p, q])
            arrows = [_arrow(p, q, gap), _arrow(q, p, gap)]
        else:
            # Too short for two arrows inside: outside, pointing in, with
            # the dimension line carried past them.
            p_out = (p[0] - t[0] * size * 1.6, p[1] - t[1] * size * 1.6)
            q_out = (q[0] + t[0] * size * 1.6, q[1] + t[1] * size * 1.6)
            lines += [[p, q], [p_out, p], [q, q_out]]
            arrows = [_arrow(p, p_out, gap), _arrow(q, q_out, gap)]
    return lines, text, [arrow for arrow in arrows if arrow]


def _extension(start, end, gap):
    """An extension line from the shape's point `start` to the dimension
    line at `end`: off the shape by a small gap, a little past the line."""
    length = math.dist(start, end)
    if length < gap * (_EXT_GAP + 0.1):
        return [tuple(start), tuple(end)]
    t = ((end[0] - start[0]) / length, (end[1] - start[1]) / length)
    return [(start[0] + t[0] * gap * _EXT_GAP, start[1] + t[1] * gap * _EXT_GAP),
            (end[0] + t[0] * gap * _EXT_PAST, end[1] + t[1] * gap * _EXT_PAST)]


def dimension_line(sketch, dim, gap):
    """The dimension line's two ends (u, v) on the extension lines (a
    straight dimension), for taps along it."""
    a, b, run, n, ref, default = _dimension_frame(sketch, dim, gap)
    offset = dim.get("offset", default)
    if run == "h":
        return (a[0], ref + offset), (b[0], ref + offset)
    if run == "v":
        return (ref + offset, a[1]), (ref + offset, b[1])
    return (a[0] + n[0] * offset, a[1] + n[1] * offset), (b[0] + n[0] * offset, b[1] + n[1] * offset)


def dimension_at_tap(sketch, dim, point, gap):
    """A new dimension of a tapped shape on the side tapped (the top side
    of a rectangle gets its width above it, the left side its height on
    the left), at the default distance; a circle's or arc's leader
    towards the tap."""
    if dim["kind"] in ("diameter", "radius"):
        return placed_dimension(sketch, dim, point, gap)
    _a, _b, run, _n, ref, default = _dimension_frame(sketch, dim, gap)
    if run == "h":
        where = point[1] - ref
    elif run == "v":
        where = point[0] - ref
    else:
        return dict(dim)        # a line's or distance's own side: outward
    if abs(where) > 1e-9 and (where > 0) != (default > 0):
        return dict(dim, flip=True)
    return dict(dim)


def dimension_graphics(sketch, dim, gap):
    """How a dimension is drawn, in (u, v): its lines (polylines) and where
    its text goes. `gap` (mm) is the space between the shape and the
    dimension line, a few pixels at the current zoom; a dragged dimension
    keeps its own "offset" / "angle" (mm / degrees) instead."""
    lines, text, _arrows = _dimension_geometry(sketch, dim, gap)
    return lines, text


def dimension_arrows(sketch, dim, gap):
    """The dimension's arrowheads: filled triangles of three (u, v) points,
    their tips on the extension lines (or the circle)."""
    return _dimension_geometry(sketch, dim, gap)[2]


def placed_dimension(sketch, dim, point, gap):
    """`dim` dragged so it passes through `point` (u, v): a copy with its
    new "offset" (the dimension line through the point) or "angle" (the
    leader towards it)."""
    dim = dict(dim)
    if dim["kind"] in ("diameter", "radius"):
        c = sketch.entities[dim["entity"]]["c"]
        if math.dist(point, c) < 1e-9:
            return dim
        dim["angle"] = math.degrees(math.atan2(point[1] - c[1], point[0] - c[0])) % 360.0
        return dim
    a, _b, run, n, ref, _default = _dimension_frame(sketch, dim, gap)
    if run == "h":
        dim["offset"] = point[1] - ref
    elif run == "v":
        dim["offset"] = point[0] - ref
    else:
        dim["offset"] = (point[0] - a[0]) * n[0] + (point[1] - a[1]) * n[1]
    return dim


def dimension_hit(sketch, dim, point, gap, reach, text_only=False):
    """How far `point` is from the dimension (its text, or else its
    dimension line), or None beyond `reach` (the text counts 1.5 times
    as far: it is the bigger target)."""
    lines, text, _arrows = _dimension_geometry(sketch, dim, gap)
    best = math.dist(point, text) / 1.5
    if not text_only:
        # The dimension line (whole, through the value's break) or the leader.
        line = lines[0] if dim["kind"] in ("diameter", "radius") else dimension_line(sketch, dim, gap)
        best = min(best, _segment_distance(point, line[0], line[1]))
    return best if best <= reach else None


def dimension_at(sketch, point, gap, reach, text_only=False):
    """The index of the dimension under `point` (the nearest within
    `reach` mm), or None."""
    best, best_d = None, None
    for i, dim in enumerate(sketch.dims):
        d = dimension_hit(sketch, dim, point, gap, reach, text_only)
        if d is not None and (best_d is None or d < best_d):
            best, best_d = i, d
    return best


def check_entity(e):
    """A drawn or typed entity, checked (ValueError with the reason)."""
    def pt(value):
        if not isinstance(value, (list, tuple)) or len(value) != 2 or \
                not all(isinstance(c, (int, float)) and math.isfinite(c) and abs(c) <= 1e5 for c in value):
            raise ValueError("A point is two numbers.")

    kind = e.get("kind")
    if "construction" in e and not isinstance(e["construction"], bool):
        raise ValueError("Construction is yes or no.")
    if kind in ("line", "rect"):
        pt(e["p1"])
        pt(e["p2"])
        if kind == "line" and math.dist(e["p1"], e["p2"]) < TOLERANCE:
            raise ValueError("A line needs two different ends.")
        if kind == "rect" and (abs(e["p1"][0] - e["p2"][0]) < TOLERANCE or abs(e["p1"][1] - e["p2"][1]) < TOLERANCE):
            raise ValueError("A rectangle needs a width and a height.")
    elif kind in ("circle", "arc"):
        pt(e["c"])
        if not isinstance(e["r"], (int, float)) or not 0.005 <= e["r"] <= 1e5:
            raise ValueError("The radius must be more than 0.005 mm.")
        if kind == "arc" and not all(isinstance(e[k], (int, float)) and math.isfinite(e[k]) for k in ("a0", "a1")):
            raise ValueError("An arc needs a start and an end angle.")
    elif kind == "spline":
        pts = e.get("pts")
        if not isinstance(pts, (list, tuple)) or not 2 <= len(pts) <= MAX_SPLINE_POINTS:
            raise ValueError(f"A spline has 2 to {MAX_SPLINE_POINTS} points.")
        for p in pts:
            pt(p)
        if "closed" in e and not isinstance(e["closed"], bool):
            raise ValueError("A spline is closed or not.")
        n = len(pts)
        pairs = range(n) if e.get("closed") else range(n - 1)
        if e.get("closed") and n < 3:
            raise ValueError("A closed spline needs 3 points or more.")
        if any(math.dist(pts[k], pts[(k + 1) % n]) < TOLERANCE for k in pairs):
            raise ValueError("A spline's points must be apart from each other.")
    else:
        raise ValueError(f"Unknown sketch entity {kind!r}.")


def _key(p):
    return (round(p[0] / TOLERANCE), round(p[1] / TOLERANCE))


def _ends(seg):
    return seg[1], seg[-1]


def _reversed(seg):
    return (seg[0],) + tuple(reversed(seg[1:]))


# -- splines --------------------------------------------------------------------------

def spline_beziers(pts, closed=False):
    """The spline through `pts` as cubic Bezier pieces (p0, c1, c2, p3),
    one between each two points (and back to the first, closed). Each
    point's direction is the chord across it ((next - previous) over the
    two chord lengths; an open end: along its chord), and each piece's
    control points sit a third of its chord along those directions (a
    chord-length Hermite curve): smooth through every point, no loops on
    uneven spacing. The kernel builds the same pieces."""
    p = [(float(q[0]), float(q[1])) for q in pts]
    n = len(p)
    count = n if closed else n - 1
    chord = [math.dist(p[k], p[(k + 1) % n]) for k in range(count)]

    def direction(k):
        if closed or 0 < k < n - 1:
            before, after = p[(k - 1) % n], p[(k + 1) % n]
            length = chord[(k - 1) % count] + chord[k % count]
            return ((after[0] - before[0]) / length, (after[1] - before[1]) / length)
        if k == 0:
            return ((p[1][0] - p[0][0]) / chord[0], (p[1][1] - p[0][1]) / chord[0])
        return ((p[-1][0] - p[-2][0]) / chord[-1], (p[-1][1] - p[-2][1]) / chord[-1])

    dirs = [direction(k) for k in range(n)]
    out = []
    for k in range(count):
        a, b = p[k], p[(k + 1) % n]
        da, db, third = dirs[k], dirs[(k + 1) % n], chord[k] / 3.0
        out.append((a, (a[0] + da[0] * third, a[1] + da[1] * third), (b[0] - db[0] * third, b[1] - db[1] * third), b))
    return out


def bezier_point(b, t):
    s = 1.0 - t
    return tuple(s ** 3 * b[0][k] + 3 * s * s * t * b[1][k] + 3 * s * t * t * b[2][k] + t ** 3 * b[3][k]
                 for k in (0, 1))


def spline_polyline(e, samples=_SPLINE_SAMPLES):
    """A spline as points to draw (the first point first, the last last;
    closed: back to the first)."""
    pieces = spline_beziers(e["pts"], e.get("closed"))
    out = [tuple(pieces[0][0])]
    for b in pieces:
        out += [bezier_point(b, i / samples) for i in range(1, samples + 1)]
    return out


def _chain_loops(segments):
    """Closed loops made of segments meeting end to end (each end shared by
    exactly two segments); the rest is open."""
    by_end = {}
    for i, seg in enumerate(segments):
        for end in _ends(seg):
            by_end.setdefault(_key(end), []).append(i)
    used = set()
    loops = []
    for start in range(len(segments)):
        if start in used:
            continue
        if any(len(by_end[_key(end)]) != 2 for end in _ends(segments[start])):
            continue
        loop, seen = [segments[start]], {start}
        current_end = _ends(segments[start])[1]
        closed = False
        while True:
            if _key(current_end) == _key(_ends(segments[start])[0]):
                closed = True
                break
            nxt = [j for j in by_end[_key(current_end)] if j not in seen]
            if len(nxt) != 1 or any(len(by_end[_key(e)]) != 2 for e in _ends(segments[nxt[0]])):
                break
            j = nxt[0]
            seg = segments[j]
            if _key(_ends(seg)[0]) != _key(current_end):
                seg = _reversed(seg)
            loop.append(seg)
            seen.add(j)
            current_end = _ends(seg)[1]
        if closed and len(loop) >= 2:
            loops.append(loop)
            used |= seen
    open_count = len(segments) - len(used)
    return loops, open_count


def _sample(loop):
    """A loop as a polygon (arcs and circles sampled)."""
    pts = []
    for seg in loop:
        if seg[0] == "L":
            pts.append(seg[1])
        elif seg[0] == "C":
            c, r = seg[1], seg[2]
            pts += [_polar(c, r, 360.0 * i / _ARC_SAMPLES) for i in range(_ARC_SAMPLES)]
        elif seg[0] == "B":
            pts += [bezier_point(seg[1:], i / 4) for i in range(4)]
        else:
            p, m, q = seg[1], seg[2], seg[3]
            pts += [p, m]
    return pts


def _arc_through(p, m, q, step_degrees=6.0):
    """Points from p to q along the circle through p, m, q."""
    ax, ay = p
    bx, by = m
    cx, cy = q
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return [p, q]
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    r = math.dist((ux, uy), p)
    a0 = math.degrees(math.atan2(ay - uy, ax - ux))
    am = math.degrees(math.atan2(by - uy, bx - ux))
    a1 = math.degrees(math.atan2(cy - uy, cx - ux))
    ccw = (am - a0) % 360.0 < (a1 - a0) % 360.0
    sweep = (a1 - a0) % 360.0 if ccw else -((a0 - a1) % 360.0)
    n = max(2, int(abs(sweep) / step_degrees) + 1)
    return [_polar((ux, uy), r, a0 + sweep * i / n) for i in range(n + 1)]


def fill_rings(sketch):
    """The closed profiles as fine polygons for the blue fill: a list of
    (points, is_hole), outer rings counterclockwise and holes clockwise
    (what a triangulator needs to leave the holes empty).

    Profiles whose outlines cross or touch (two overlapping rectangles)
    are filled as one: their union's outline, since crossing rings make a
    triangulator fill the wrong places. A profile (or such a group) wholly
    inside an odd number of others is a hole."""
    loops, _holes, _open = sketch.profiles()
    rings = []
    for loop in loops:
        pts = []
        for seg in loop:
            if seg[0] == "L":
                pts.append(tuple(seg[1]))
            elif seg[0] == "C":
                pts += [_polar(seg[1], seg[2], 360.0 * k / 72) for k in range(72)]
            elif seg[0] == "B":
                pts += [bezier_point(seg[1:], k / _SPLINE_SAMPLES) for k in range(_SPLINE_SAMPLES)]
            else:
                pts += _arc_through(seg[1], seg[2], seg[3])[:-1]
        if len(pts) >= 3:
            rings.append(pts if _signed_area(pts) > 0 else pts[::-1])
    # Group the rings whose outlines meet (union-find).
    parent = list(range(len(rings)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    boxes = [_box(r) for r in rings]
    splits = {}                      # ring -> {edge: [(t, point)]}
    for i in range(len(rings)):
        for j in range(i + 1, len(rings)):
            if not _boxes_meet(boxes[i], boxes[j]):
                continue
            meets = _ring_meets(rings[i], rings[j])
            if meets:
                parent[root(i)] = root(j)
                for ea, ta, eb, tb, point in meets:
                    splits.setdefault(i, {}).setdefault(ea, []).append((ta, point))
                    splits.setdefault(j, {}).setdefault(eb, []).append((tb, point))
    groups = {}
    for i in range(len(rings)):
        groups.setdefault(root(i), []).append(i)
    out = []
    for members in groups.values():
        outline = [rings[members[0]]] if len(members) == 1 else _union_outline(rings, members, splits, boxes)
        if not outline:
            continue
        probe = outline[0][0]
        depth = sum(1 for other in groups.values() if other is not members
                    and any(_inside(probe, rings[k]) for k in other))
        hole = depth % 2 == 1
        out += [(ring[::-1] if hole else ring, hole) for ring in outline]
    return out


def _signed_area(ring):
    return 0.5 * sum(ring[k][0] * ring[(k + 1) % len(ring)][1] - ring[(k + 1) % len(ring)][0] * ring[k][1]
                     for k in range(len(ring)))


def _box(ring):
    us = [p[0] for p in ring]
    vs = [p[1] for p in ring]
    return (min(us), min(vs), max(us), max(vs))


def _boxes_meet(a, b, pad=1e-9):
    return a[0] <= b[2] + pad and b[0] <= a[2] + pad and a[1] <= b[3] + pad and b[1] <= a[3] + pad


def _ring_meets(a, b):
    """Where two rings' edges meet: (edge of a, t on it, edge of b, t on
    it, point), crossings and touches, and the ends of edges that lie
    along each other (a shared side)."""
    out = []
    na, nb = len(a), len(b)
    eb_boxes = [_box([b[k], b[(k + 1) % nb]]) for k in range(nb)]
    for ia in range(na):
        p, q = a[ia], a[(ia + 1) % na]
        box_a = _box([p, q])
        r = (q[0] - p[0], q[1] - p[1])
        rr = r[0] ** 2 + r[1] ** 2
        if rr < 1e-24:
            continue
        for ib in range(nb):
            if not _boxes_meet(box_a, eb_boxes[ib], 1e-7):
                continue
            c, d = b[ib], b[(ib + 1) % nb]
            s_ = (d[0] - c[0], d[1] - c[1])
            ss = s_[0] ** 2 + s_[1] ** 2
            if ss < 1e-24:
                continue
            den = _cross2(r, s_)
            w = (c[0] - p[0], c[1] - p[1])
            if abs(den) > 1e-12 * math.sqrt(rr * ss):
                ta = _cross2(w, s_) / den
                tb = _cross2(w, r) / den
                if -1e-9 <= ta <= 1 + 1e-9 and -1e-9 <= tb <= 1 + 1e-9:
                    ta, tb = min(max(ta, 0.0), 1.0), min(max(tb, 0.0), 1.0)
                    out.append((ia, ta, ib, tb, (p[0] + ta * r[0], p[1] + ta * r[1])))
            elif abs(_cross2(w, r)) <= 1e-9 * math.sqrt(rr):
                # Along each other: each end of one on the other splits it.
                for point, tb in ((c, 0.0), (d, 1.0)):
                    ta = ((point[0] - p[0]) * r[0] + (point[1] - p[1]) * r[1]) / rr
                    if -1e-9 <= ta <= 1 + 1e-9:
                        out.append((ia, min(max(ta, 0.0), 1.0), ib, tb, tuple(point)))
                for point, ta in ((p, 0.0), (q, 1.0)):
                    tb = ((point[0] - c[0]) * s_[0] + (point[1] - c[1]) * s_[1]) / ss
                    if -1e-9 <= tb <= 1 + 1e-9:
                        out.append((ia, ta, ib, min(max(tb, 0.0), 1.0), tuple(point)))
    return out


def _union_outline(rings, members, splits, boxes):
    """The outline of the union of rings `members` (all counterclockwise,
    meeting at `splits`): their edges cut where they meet, keeping the
    pieces inside no other ring, then chained into loops (counterclockwise
    outside, clockwise round an empty middle)."""
    pieces = []
    for k in members:
        ring = rings[k]
        n = len(ring)
        for e in range(n):
            p, q = ring[e], ring[(e + 1) % n]
            cuts = sorted([(0.0, p)] + splits.get(k, {}).get(e, []) + [(1.0, q)], key=lambda c: c[0])
            for (_t0, a), (_t1, b) in zip(cuts, cuts[1:]):
                if math.dist(a, b) > 1e-9 and _keep_piece(rings, members, k, a, b, boxes):
                    pieces.append((a, b))

    def key(point):
        return (round(point[0], 6), round(point[1], 6))

    starts = {}
    for index, (a, _b) in enumerate(pieces):
        starts.setdefault(key(a), []).append(index)
    used = set()
    loops = []
    for first in range(len(pieces)):
        if first in used:
            continue
        loop, index, closed = [], first, False
        home = key(pieces[first][0])
        while True:
            used.add(index)
            a, b = pieces[index]
            loop.append(a)
            if key(b) == home:
                closed = True
                break
            index = next((j for j in starts.get(key(b), []) if j not in used), None)
            if index is None:
                break       # an outline that doesn't close: left unfilled
        if closed and len(loop) >= 3:
            loops.append(loop)
    return loops


def _keep_piece(rings, members, k, a, b, boxes):
    """Is the piece a -> b of ring k on the union's outline? Not when it
    runs inside another ring, nor along another ring's edge the other way
    (a side the two share inside the union); along it the same way, only
    the first ring's copy."""
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    d = (b[0] - a[0], b[1] - a[1])
    for m in members:
        box = boxes[m]
        if m == k or not (box[0] - 1e-7 <= mid[0] <= box[2] + 1e-7 and box[1] - 1e-7 <= mid[1] <= box[3] + 1e-7):
            continue          # not near ring m: neither inside it nor along it
        ring = rings[m]
        n = len(ring)
        along = None
        for e in range(n):
            p, q = ring[e], ring[(e + 1) % n]
            if _segment_distance(mid, p, q) <= 1e-7:
                along = (q[0] - p[0]) * d[0] + (q[1] - p[1]) * d[1]
                break
        if along is not None:
            if along < 0 or m < k:
                return False
        elif _inside(mid, ring):
            return False
    return True


def _area_of(ring):
    return abs(0.5 * sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1]
                         for i in range(len(ring))))


def _inside(point, ring):
    x, y = point
    inside = False
    n = len(ring)
    for i in range(n):
        (x1, y1), (x2, y2) = ring[i], ring[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


# Extrude (as in CAD programs): what it does to the bodies, which way, and
# how far. "new" makes a body of its own; join merges with the bodies it
# touches; cut removes from every body; intersect keeps what is inside it.
EXTRUDE_MODES = ("new", "join", "cut", "intersect")
EXTRUDE_DIRECTIONS = ("one", "two", "symmetric")
EXTRUDE_EXTENTS = ("distance", "to", "all")
MAX_NAME = 60
_MODE_NAMES = {"new": "New Body", "join": "Join", "cut": "Cut", "intersect": "Intersect"}


def clean_name(text, what="name"):
    """A feature's or a body's name: plain text up to MAX_NAME characters
    (ValueError otherwise), spaces trimmed."""
    if text is None:
        return ""
    if not isinstance(text, str) or len(text) > MAX_NAME or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValueError(f"The {what} is text of up to {MAX_NAME} characters.")
    return text.strip()


def extrude_options(feature):
    """An extrude feature's options, files from before them included (Join
    / Cut and Through all only)."""
    mode = feature.get("mode") if feature.get("mode") in EXTRUDE_MODES else "join"
    extent = feature.get("extent")
    if extent not in EXTRUDE_EXTENTS:
        extent = "all" if feature.get("through") and mode == "cut" else "distance"
    direction = feature.get("direction") if feature.get("direction") in EXTRUDE_DIRECTIONS else "one"
    return {"mode": mode, "direction": direction, "extent": extent,
            "distance": float(feature.get("distance") or 10.0),
            "distance2": float(feature.get("distance2") or feature.get("distance") or 10.0),
            "flip": bool(feature.get("flip")), "to": feature.get("to"),
            "name": str(feature.get("name") or ""), "body": str(feature.get("body") or "")}


def extrude_feature(sketch, distance, mode, through=False, flip=False, direction="one", extent=None,
                    distance2=None, to=None, name="", body=""):
    """The 3D feature (model3d) for extruding this sketch's closed profiles;
    ValueError when it has none or a value doesn't fit. `extent` None:
    Through all (a cut, `through`) or a distance, as before Extent Type."""
    loops, holes, _open = sketch.profiles()
    if not loops:
        raise ValueError("The sketch has no closed profile to extrude: close the lines, "
                         "or draw a rectangle or a circle.")
    if len(holes) == len(loops):
        raise ValueError("Every profile is inside another one.")
    if mode not in EXTRUDE_MODES:
        raise ValueError("New Body, Join, Cut or Intersect.")
    if direction not in EXTRUDE_DIRECTIONS:
        raise ValueError("One Side, Two Sides or Symmetric.")
    if extent is None:
        extent = "all" if through and mode == "cut" else "distance"
    if extent not in EXTRUDE_EXTENTS:
        raise ValueError("Distance, To Object or All.")
    if extent == "distance" and not 0.01 <= distance <= 5000:
        raise ValueError("The distance must be 0.01 to 5000 mm.")
    if extent == "distance" and direction == "two" and (distance2 is None or not 0.01 <= distance2 <= 5000):
        raise ValueError("Distance 2 must be 0.01 to 5000 mm.")
    if extent == "to":
        if direction != "one":
            raise ValueError("To Object extrudes on one side: set Direction to One Side.")
        if not isinstance(to, dict) or len(to.get("origin", ())) != 3 or len(to.get("normal", ())) != 3:
            raise ValueError("To Object: tap a flat face of the part to extrude up to.")
        to = {"origin": [float(c) for c in to["origin"]], "normal": [float(c) for c in to["normal"]]}

    def seg(s):
        if s[0] == "C":
            return ["C", [s[1][0], s[1][1]], s[2]]
        return [s[0]] + [[p[0], p[1]] for p in s[1:]]

    feature = {
        "type": "extrude", "mode": mode, "direction": direction, "extent": extent,
        "distance": float(distance) if extent == "distance" else float(distance or 10.0),
        # Read by older versions (Through all was a cut's only extent).
        "through": extent == "all",
        "flip": bool(flip), "plane": dict(sketch.plane), "loops": [[seg(s) for s in loop] for loop in loops],
        "holes": holes, "sketch": sketch.to_dict()["entities"], "dims": [dict(d) for d in sketch.dims],
        "cons": [dict(c) for c in sketch.cons],
    }
    if extent == "distance" and direction == "two":
        feature["distance2"] = float(distance2)
    if extent == "to":
        feature["to"] = to
    name = clean_name(name)
    if name:
        feature["name"] = name
    body = clean_name(body, "body name")
    if body and mode == "new":
        feature["body"] = body
    return feature


def describe(feature):
    """One line for the 3D features list."""
    if feature.get("type") == "extrude":
        o = extrude_options(feature)
        what = _MODE_NAMES[o["mode"]]
        if o["extent"] == "all":
            size = "all"
        elif o["extent"] == "to":
            size = "to object"
        elif o["direction"] == "two":
            size = f"{o['distance']:g} / {o['distance2']:g} mm"
        else:
            size = f"{o['distance']:g} mm"
        side = {"one": "", "two": " · two sides", "symmetric": " · symmetric"}[o["direction"]]
        n = len(feature.get("loops", []))
        return f"Extrude · {what} · {size}{side} · {n} profile{'s' if n != 1 else ''}"
    if feature.get("type") in ("fillet", "chamfer"):
        size = feature.get("size", 0)
        size = f"R{size:g} mm" if feature["type"] == "fillet" else f"{size:g} mm"
        rule = feature.get("rule")
        if isinstance(rule, dict):
            # A node's: its edges by rule (design_nodes), not picked.
            edges = rule.get("edges")
            if edges == "numbers":
                numbers = rule.get("numbers") or []
                what = f"edge{'s' if len(numbers) != 1 else ''} " + ", ".join(str(n) for n in numbers[:8])
                what += "…" if len(numbers) > 8 else ""
            else:
                what = f"{edges} edges"
            return f"{feature['type'].title()} · {size} · {what}"
        n = len(feature.get("edges", []))
        return f"{feature['type'].title()} · {size} · {n} edge{'s' if n != 1 else ''}"
    return str(feature.get("type", "feature")).title()


# -- geometric constraints: picking and drawing ----------------------------------------

CONSTRAINT_NAMES = {"coincident": "Coincident", "horizontal": "Horizontal", "vertical": "Vertical",
                    "parallel": "Parallel", "perpendicular": "Perpendicular", "tangent": "Tangent",
                    "equal": "Equal", "midpoint": "Midpoint", "concentric": "Concentric",
                    "collinear": "Collinear", "symmetric": "Symmetric", "fix": "Fix"}
# What each one asks for, said to the operator when the tool is picked.
CONSTRAINT_HINTS = {
    "coincident": "Coincident: tap a point, then another point, the origin, or a line / circle to put it on.",
    "horizontal": "Horizontal: tap a line (or two points to level them).",
    "vertical": "Vertical: tap a line (or two points to line them up).",
    "parallel": "Parallel: tap two lines.",
    "perpendicular": "Perpendicular: tap two lines.",
    "tangent": "Tangent: tap a circle or an arc, and a line or another circle / arc.",
    "equal": "Equal: tap two lines (same length) or two circles / arcs (same radius).",
    "midpoint": "Midpoint: tap a point, then the line it goes in the middle of.",
    "concentric": "Concentric: tap two circles or arcs.",
    "collinear": "Collinear: tap two lines.",
    "symmetric": "Symmetric: tap two points, then the line they mirror about.",
    "fix": "Fix: tap a point or a shape: it stays where it is.",
}
# The constraints that can take a point (a tap near a point picks it);
# the others take shapes only (a circle's centre picks the circle).
POINT_KINDS = ("coincident", "horizontal", "vertical", "midpoint", "symmetric", "fix")


def curve_segment(entity, part):
    """A straight curve's two ends: a line's, or a rectangle side's."""
    if entity["kind"] == "line":
        return tuple(entity["p1"]), tuple(entity["p2"])
    (u0, v0), (u1, v1) = entity["p1"], entity["p2"]
    corners = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    k = int(part[1])
    return corners[k], corners[(k + 1) % 4]


def curve_polyline(entity, part):
    """A curve as points to draw (a rectangle's side alone)."""
    if entity["kind"] in ("line", "rect"):
        return list(curve_segment(entity, part))
    if entity["kind"] == "circle":
        return [_polar(entity["c"], entity["r"], 360.0 * i / 72) for i in range(73)]
    sweep = _sweep(entity)
    n = max(4, int(sweep / 5))
    return [_polar(entity["c"], entity["r"], entity["a0"] + sweep * i / n) for i in range(n + 1)]


def constraint_pick(sketch, kind, point, reach):
    """What a tap picks for constraint `kind`: ("point", ref), ("curve",
    ref) or None. Kinds that take a point prefer one under the tap; the
    others take a shape (a tap on a circle's centre picks the circle)."""
    ref = sketch.nearest_point(point, reach)
    if kind == "coincident" and math.dist(point, sketch.origin) <= reach and (
            ref is None or math.dist(point, sketch.origin) < math.dist(point, cs.point(sketch.entities, ref))):
        return ("origin", None)
    if ref is not None and kind in POINT_KINDS:
        return ("point", ref)
    curve = sketch.nearest_curve(point, reach)
    if curve is not None:
        return ("curve", curve)
    if ref is not None and ref[1] == "c":
        return ("curve", [ref[0], "edge"])
    return None


def build_constraint(sketch, kind, picks):
    """The constraint the picks so far make: (constraint dict, "") when
    they are enough, (None, hint for the next tap) when not. ValueError
    (the last pick doesn't fit) with what to tap instead."""
    entities = sketch.entities
    points = [r for t, r in picks if t == "point"]
    curves = [r for t, r in picks if t == "curve"]
    straight = [c for c in curves if cs.is_straight(entities, c)]
    if kind in ("horizontal", "vertical"):
        if curves:
            if points or not straight:
                raise ValueError("Tap a line, or two points.")
            return {"kind": kind, "line": curves[0]}, ""
        if len(points) == 2:
            return {"kind": kind, "a": points[0], "b": points[1]}, ""
        return None, "Tap the second point."
    if kind == "coincident":
        origin = [t for t, _r in picks if t == "origin"]
        if origin:
            if len(origin) > 1 or curves or len(points) > 1:
                raise ValueError("Coincident with the origin: one point and the origin.")
            if points:
                return {"kind": kind, "a": points[0], "origin": list(sketch.origin)}, ""
            return None, "Tap the point to put on the origin."
        if len(curves) > 1 or (curves and len(picks) > 2):
            raise ValueError("Coincident needs a point first: tap a point.")
        if len(points) == 2:
            return {"kind": kind, "a": points[0], "b": points[1]}, ""
        if len(points) == 1 and len(curves) == 1:
            return {"kind": kind, "a": points[0], "on": curves[0]}, ""
        return None, "Tap the other point, or the line / circle to put it on." if points else "Tap a point."
    if kind == "midpoint":
        if len(points) > 1 or (curves and not straight) or len(curves) > 1:
            raise ValueError("Midpoint: one point and one line.")
        if points and curves:
            return {"kind": kind, "a": points[0], "on": curves[0]}, ""
        return None, "Tap the line." if points else "Tap the point."
    if kind == "symmetric":
        if len(points) > 2 or len(curves) > 1 or (curves and not straight):
            raise ValueError("Symmetric: two points and one line.")
        if len(points) == 2 and curves:
            return {"kind": kind, "a": points[0], "b": points[1], "line": curves[0]}, ""
        return None, "Tap the line to mirror about." if len(points) == 2 else \
            "Tap the second point." if points else "Tap the first point."
    if kind == "fix":
        if points:
            return {"kind": kind, "a": points[0], "at": list(cs.point(entities, points[0]))}, ""
        i = curves[0][0]
        return {"kind": kind, "entity": i, "at": cs.entity_params(entities[i])}, ""
    # Two shapes.
    if points:
        raise ValueError("Tap a shape's outline.")
    family = {"parallel": "straight", "perpendicular": "straight", "collinear": "straight",
              "concentric": "round"}.get(kind)
    last = curves[-1]
    if family == "straight" and not cs.is_straight(entities, last):
        raise ValueError(f"{CONSTRAINT_NAMES[kind]}: tap a line (or a rectangle's side).")
    if family == "round" and cs.is_straight(entities, last):
        raise ValueError(f"{CONSTRAINT_NAMES[kind]}: tap a circle or an arc.")
    if kind == "equal" and len(curves) == 2 and cs.is_straight(entities, curves[0]) != cs.is_straight(entities, last):
        raise ValueError("Equal: a line with a line, a circle / arc with a circle / arc.")
    if kind == "tangent" and len(curves) == 2 and len(straight) == 2:
        raise ValueError("Tangent: one of the two must be a circle or an arc.")
    if len(curves) == 2:
        if curves[0] == curves[1]:
            raise ValueError("Tap another shape.")
        return {"kind": kind, "a": curves[0], "b": curves[1]}, ""
    return None, "Tap the second shape."


def pick_polyline(sketch, pick):
    """A pick (as constraint_pick gives) as what to draw: a point, or a
    curve's points."""
    what, ref = pick
    if what == "origin":
        return [sketch.origin]
    if what == "point":
        return [cs.point(sketch.entities, ref)]
    return curve_polyline(sketch.entities[ref[0]], ref[1])


def _mark_place(sketch, key, ref, size, middle):
    """Where a constraint's badge goes beside `ref` (a point or a curve)
    and the way it is pushed when another badge is there already. A
    straight curve's badge goes on its side away from `middle` (the
    sketch's middle): outside a closed shape, clear of its fill."""
    e = sketch.entities[ref[0]]
    off = 2.6 * size
    if key == "point":
        p = cs.point(sketch.entities, ref)
        return (p[0] + off * 0.7, p[1] + off * 0.7), (1.0, 0.0)
    if e["kind"] in ("line", "rect"):
        a, b = curve_segment(e, ref[1])
        d = (b[0] - a[0], b[1] - a[1])
        length = max(math.hypot(*d), 1e-9)
        n = (-d[1] / length, d[0] / length)
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        centre = ((e["p1"][0] + e["p2"][0]) / 2, (e["p1"][1] + e["p2"][1]) / 2) if e["kind"] == "rect" else middle
        if (mid[0] - centre[0]) * n[0] + (mid[1] - centre[1]) * n[1] < 0:
            n = (-n[0], -n[1])
        # A little off the middle, so a dimension's text there stays clear.
        along = (d[0] / length, d[1] / length)
        shift = min(length * 0.25, 4 * size)
        return (mid[0] + n[0] * off + along[0] * shift, mid[1] + n[1] * off + along[1] * shift), along
    angle = 45.0 if e["kind"] == "circle" else e["a0"] + _sweep(e) / 2
    r = e["r"] + off
    return _polar(e["c"], r, angle), (math.cos(math.radians(angle + 90)), math.sin(math.radians(angle + 90)))


# A constraint's badges show while its shapes are at least this many badge
# half widths across on screen: zoomed out, small shapes' badges would
# bury them.
BADGE_MIN_SHAPE = 6


def shape_size(e):
    """An entity's size (mm): a line's length, a rectangle's longer side,
    a circle's or arc's diameter."""
    if e["kind"] == "line":
        return math.dist(e["p1"], e["p2"])
    if e["kind"] == "rect":
        return max(abs(e["p2"][0] - e["p1"][0]), abs(e["p2"][1] - e["p1"][1]))
    if e["kind"] == "spline":
        us, vs = [p[0] for p in e["pts"]], [p[1] for p in e["pts"]]
        return math.hypot(max(us) - min(us), max(vs) - min(vs))
    return 2.0 * e["r"]


def constraint_marks(sketch, size):
    """Each constraint's badges: [(constraint index, kind, centre (u, v))].
    A badge per shape (or point) it binds, `size` mm its half width;
    badges that would sit on each other are pushed apart. None for a
    constraint whose shapes are all smaller than BADGE_MIN_SHAPE half
    widths (zoomed out, or tiny)."""
    out = []
    taken = []
    smallest = BADGE_MIN_SHAPE * size
    keys = sketch.key_points()
    middle = (sum(k[0] for k in keys) / len(keys), sum(k[1] for k in keys) / len(keys)) if keys else (0.0, 0.0)
    for index, con in enumerate(sketch.cons):
        shapes = [sketch.entities[i] for i in cs.constraint_entities(con) if 0 <= i < len(sketch.entities)]
        if shapes and max(shape_size(e) for e in shapes) < smallest:
            continue
        places = []
        if "line" in con and "a" not in con:
            places.append(("curve", con["line"]))
        if con["kind"] == "symmetric":
            places = [("point", con["a"]), ("point", con["b"]), ("curve", con["line"])]
        elif "entity" in con:
            e = sketch.entities[con["entity"]]
            places.append(("point", [con["entity"], cs.point_names(e)[0]]))
        else:
            for key in ("a", "b", "on"):
                if key in con:
                    ref = con[key]
                    is_curve = ref[1] in cs.CURVES[sketch.entities[ref[0]]["kind"]]
                    places.append(("curve" if is_curve else "point", ref))
            if con["kind"] in ("coincident", "midpoint", "fix") and places:
                places = places[:1]     # one badge, by the point
        for key, ref in places:
            centre, push = _mark_place(sketch, key, ref, size, middle)
            for _round in range(12):
                if all(math.dist(centre, other) >= 2.2 * size for other in taken):
                    break
                centre = (centre[0] + push[0] * 2.3 * size, centre[1] + push[1] * 2.3 * size)
            taken.append(centre)
            out.append((index, con["kind"], centre))
    return out


def constraint_at(sketch, point, size):
    """The index of the constraint whose badge is under `point`, or None."""
    for index, _kind, (u, v) in constraint_marks(sketch, size):
        if abs(point[0] - u) <= size * 1.2 and abs(point[1] - v) <= size * 1.2:
            return index
    return None


def _circle_points(cx, cy, r, n=14):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]


# Each badge's symbol, in a square of half width 1 (v up): polylines.
_GLYPHS = {
    "horizontal": [[(-0.5, -0.6), (-0.5, 0.6)], [(0.5, -0.6), (0.5, 0.6)], [(-0.5, 0.0), (0.5, 0.0)]],
    "vertical": [[(-0.5, 0.6), (0.0, -0.6), (0.5, 0.6)]],
    "coincident": [_circle_points(0, 0, 0.4)],
    "parallel": [[(-0.55, -0.6), (-0.05, 0.6)], [(0.05, -0.6), (0.55, 0.6)]],
    "perpendicular": [[(0.0, -0.6), (0.0, 0.6)], [(-0.6, -0.6), (0.6, -0.6)]],
    "tangent": [_circle_points(0, 0.2, 0.4), [(-0.7, -0.2), (0.7, -0.2)]],
    "equal": [[(-0.55, 0.25), (0.55, 0.25)], [(-0.55, -0.25), (0.55, -0.25)]],
    "midpoint": [[(-0.6, -0.5), (0.6, -0.5), (0.0, 0.55), (-0.6, -0.5)]],
    "concentric": [_circle_points(0, 0, 0.25, 10), _circle_points(0, 0, 0.6)],
    "collinear": [[(-0.75, -0.3), (-0.15, -0.3)], [(0.15, -0.3), (0.75, -0.3)], [(-0.75, 0.3), (0.75, 0.3)]],
    "symmetric": [[(0.0, -0.7), (0.0, 0.7)], [(-0.7, -0.35), (-0.3, 0.0), (-0.7, 0.35)],
                  [(0.7, -0.35), (0.3, 0.0), (0.7, 0.35)]],
    "fix": [[(-0.5, -0.65), (0.5, -0.65), (0.5, 0.0), (-0.5, 0.0), (-0.5, -0.65)],
            [(-0.3, 0.0)] + [(0.3 * math.cos(math.pi - math.pi * i / 8), 0.3 * math.sin(math.pi - math.pi * i / 8))
                             for i in range(9)] + [(0.3, 0.0)]],
}
_FRAME = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0), (-1.0, -1.0)]


def constraint_glyph(kind, centre, size):
    """A badge as polylines in (u, v): its frame and its symbol."""
    cu, cv = centre
    return [[(cu + x * size, cv + y * size) for x, y in line] for line in [_FRAME] + _GLYPHS[kind]]


def constraint_shapes(sketch, index):
    """What constraint `index` binds, as polylines (lit up with its
    badge): the curves, and a short cross on each point."""
    con = sketch.cons[index]
    out = []
    for key in ("a", "b", "on", "line"):
        if key not in con:
            continue
        ref = con[key]
        e = sketch.entities[ref[0]]
        if ref[1] in cs.CURVES[e["kind"]]:
            out.append(curve_polyline(e, ref[1]))
    if "entity" in con:
        e = sketch.entities[con["entity"]]
        out += [curve_polyline(e, part) for part in cs.CURVES[e["kind"]]]
    return out


def constraint_points(sketch, index):
    """The points constraint `index` binds (lit up with its badge)."""
    con = sketch.cons[index]
    out = []
    for key in ("a", "b"):
        if key in con and con[key][1] in cs.ref_names(sketch.entities[con[key][0]]):
            out.append(cs.point(sketch.entities, con[key]))
    if "origin" in con:
        out.append(tuple(con["origin"]))
    return out


# -- box selection (Select tool: drag on empty space) ------------------------------------

def _segment_meets_box(a, b, lo, hi):
    """Whether segment a-b touches the box lo..hi (Liang-Barsky clip)."""
    t0, t1 = 0.0, 1.0
    d = (b[0] - a[0], b[1] - a[1])
    for k in (0, 1):
        if abs(d[k]) < 1e-15:
            if a[k] < lo[k] or a[k] > hi[k]:
                return False
            continue
        ta, tb = (lo[k] - a[k]) / d[k], (hi[k] - a[k]) / d[k]
        if ta > tb:
            ta, tb = tb, ta
        t0, t1 = max(t0, ta), min(t1, tb)
        if t0 > t1:
            return False
    return True


def entity_outline(e):
    """A shape's outline as points (a rectangle closed, curves sampled)."""
    if e["kind"] == "rect":
        (u0, v0), (u1, v1) = e["p1"], e["p2"]
        return [(u0, v0), (u1, v0), (u1, v1), (u0, v1), (u0, v0)]
    if e["kind"] == "spline":
        return spline_polyline(e)
    return curve_polyline(e, "edge")


def entities_in_box(sketch, start, end):
    """The shapes a box dragged from `start` to `end` selects, as CAD
    programs do: dragged left to right (a window), those wholly inside it;
    right to left (crossing), those it touches at all."""
    lo = (min(start[0], end[0]), min(start[1], end[1]))
    hi = (max(start[0], end[0]), max(start[1], end[1]))
    crossing = end[0] < start[0]

    def inside(p):
        return lo[0] <= p[0] <= hi[0] and lo[1] <= p[1] <= hi[1]

    out = []
    for i, e in enumerate(sketch.entities):
        outline = entity_outline(e)
        if e["kind"] == "circle":
            # The whole circle, not just its sampled points.
            c, r = e["c"], e["r"]
            whole = inside((c[0] - r, c[1] - r)) and inside((c[0] + r, c[1] + r))
        else:
            whole = all(inside(p) for p in outline)
        if whole or (crossing and any(_segment_meets_box(outline[k], outline[k + 1], lo, hi)
                                      for k in range(len(outline) - 1))):
            out.append(i)
    return out


# -- trim ---------------------------------------------------------------------------
#
# A shape is cut into pieces where the other shapes cross it (a rectangle
# side by side); Trim removes the piece under the tap. Each piece is a
# geometry tuple: ("seg", a, b), ("circle", c, r) or ("arc", c, r, a0, sweep),
# its points found by a parameter t (0..1 along a segment, degrees from 0 on
# a circle, degrees from a0 on an arc).

_JOIN = 10 * TOLERANCE     # mm: a cut this close to a piece's end is that end


def _pieces(e):
    """An entity's (part, geometry) pieces, part as constraints.CURVES."""
    kind = e["kind"]
    if kind == "line":
        return [("edge", ("seg", tuple(e["p1"]), tuple(e["p2"])))]
    if kind == "rect":
        return [(f"s{n}", ("seg",) + curve_segment(e, f"s{n}")) for n in range(4)]
    if kind == "circle":
        return [("edge", ("circle", tuple(e["c"]), float(e["r"])))]
    if kind == "spline":
        # Short straight pieces along it: other shapes are trimmed where
        # they cross it (a spline itself isn't cut, see trim_target).
        line = spline_polyline(e)
        return [("edge", ("seg", line[k], line[k + 1])) for k in range(len(line) - 1)]
    return [("edge", ("arc", tuple(e["c"]), float(e["r"]), float(e["a0"]), _sweep(e)))]


def _span(g):
    return 1.0 if g[0] == "seg" else 360.0 if g[0] == "circle" else g[4]


def _param(g, p):
    if g[0] == "seg":
        a, b = g[1], g[2]
        d = (b[0] - a[0], b[1] - a[1])
        return ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / (d[0] ** 2 + d[1] ** 2)
    angle = math.degrees(math.atan2(p[1] - g[1][1], p[0] - g[1][0]))
    return angle % 360.0 if g[0] == "circle" else (angle - g[3]) % 360.0


def _at(g, t):
    if g[0] == "seg":
        a, b = g[1], g[2]
        return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
    return _polar(g[1], g[2], t if g[0] == "circle" else g[3] + t)


def _eps(g):
    """The parameter step that is _JOIN mm along the piece."""
    if g[0] == "seg":
        return _JOIN / max(math.dist(g[1], g[2]), 1e-12)
    return math.degrees(_JOIN / g[2])


def _on(g, p):
    """Is p (a point of the piece's line or circle) within the piece?"""
    if g[0] == "circle":
        return True
    t, eps = _param(g, p), _eps(g)
    if g[0] == "seg":
        return -eps <= t <= 1.0 + eps
    return t <= g[4] + eps or t >= 360.0 - eps


def _cross2(u, v):
    return u[0] * v[1] - u[1] * v[0]


def _raw_meet(g, h):
    """Where the piece's line or circle meets the other's (no extent)."""
    if g[0] != "seg" and h[0] == "seg":
        g, h = h, g
    if g[0] == "seg" and h[0] == "seg":
        a, r = g[1], (g[2][0] - g[1][0], g[2][1] - g[1][1])
        c, s = h[1], (h[2][0] - h[1][0], h[2][1] - h[1][1])
        den = _cross2(r, s)
        if abs(den) <= 1e-12 * math.hypot(*r) * math.hypot(*s):
            return []      # parallel (or the same line): no single crossing
        t = _cross2((c[0] - a[0], c[1] - a[1]), s) / den
        return [(a[0] + t * r[0], a[1] + t * r[1])]
    if g[0] == "seg":
        a, b, c, radius = g[1], g[2], h[1], h[2]
        d = (b[0] - a[0], b[1] - a[1])
        f = (a[0] - c[0], a[1] - c[1])
        qa = d[0] ** 2 + d[1] ** 2
        qb = 2 * (f[0] * d[0] + f[1] * d[1])
        qc = f[0] ** 2 + f[1] ** 2 - radius ** 2
        disc = qb * qb - 4 * qa * qc
        if qa < 1e-18 or disc < -1e-9 * qa:
            return []
        root = math.sqrt(max(disc, 0.0))
        return [(a[0] + t * d[0], a[1] + t * d[1]) for t in ((-qb - root) / (2 * qa), (-qb + root) / (2 * qa))]
    (c1, r1), (c2, r2) = (g[1], g[2]), (h[1], h[2])
    d = math.dist(c1, c2)
    if d < 1e-12 or d > r1 + r2 + _JOIN or d < abs(r1 - r2) - _JOIN:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    hh = math.sqrt(max(r1 * r1 - a * a, 0.0))
    ux, uy = (c2[0] - c1[0]) / d, (c2[1] - c1[1]) / d
    base = (c1[0] + a * ux, c1[1] + a * uy)
    return [(base[0] - hh * uy, base[1] + hh * ux), (base[0] + hh * uy, base[1] - hh * ux)]


def _meet(g, h):
    return [p for p in _raw_meet(g, h) if _on(g, p) and _on(h, p)]


def _piece_distance(g, p):
    if g[0] == "seg":
        return _segment_distance(p, g[1], g[2])
    d = abs(math.dist(p, g[1]) - g[2])
    if g[0] == "arc" and _param(g, p) > g[4] + 1e-9:
        d = min(math.dist(p, _at(g, 0.0)), math.dist(p, _at(g, g[4])))
    return d


def trim_target(sketch, point, reach):
    """What a Trim tap at `point` removes: the piece of the shape nearest
    it (within `reach` mm) between the crossings with the other shapes
    either side of the tap, or None. A dict: index, part, geom, and lo / hi
    (each None, the piece's own end, or (t, cutter index, cutter part,
    point))."""
    best, best_d = None, reach
    for i, e in enumerate(sketch.entities):
        if e["kind"] == "spline":
            continue        # not cut into pieces: Select and Delete it
        for part, g in _pieces(e):
            d = _piece_distance(g, point)
            if d <= best_d:
                best, best_d = (i, part, g), d
    if best is None:
        return None
    i, part, g = best
    eps, span = _eps(g), _span(g)
    tap = _param(g, point)
    if g[0] == "seg":
        tap = min(max(tap, 0.0), 1.0)
    elif g[0] == "arc" and tap > span:
        tap = span if tap - span < 360.0 - tap else 0.0
    cuts = []
    for j, other in enumerate(sketch.entities):
        for part2, h in _pieces(other):
            if (j, part2) == (i, part):
                continue
            for p in _meet(g, h):
                t = _param(g, p)
                if g[0] == "circle" or eps < t < span - eps:
                    cuts.append((t, j, part2, p))
    lo = hi = None
    if g[0] == "circle":
        angles = {round(c[0] / eps) for c in cuts}
        if len(angles) >= 2:
            hi = min(cuts, key=lambda c: (c[0] - tap) % 360.0)
            lo = min(cuts, key=lambda c: (tap - c[0]) % 360.0)
    else:
        below = [c for c in cuts if c[0] < tap]
        above = [c for c in cuts if c[0] >= tap]
        lo = max(below, key=lambda c: c[0]) if below else None
        hi = min(above, key=lambda c: c[0]) if above else None
    return {"index": i, "part": part, "geom": g, "lo": lo, "hi": hi}


def trim_polyline(target):
    """The piece a trim removes, as points to draw."""
    g, lo, hi = target["geom"], target["lo"], target["hi"]
    if g[0] == "seg":
        return [_at(g, lo[0] if lo else 0.0), _at(g, hi[0] if hi else 1.0)]
    if g[0] == "circle" and lo is None:
        start, sweep = 0.0, 360.0
    elif g[0] == "circle":
        start, sweep = lo[0], (hi[0] - lo[0]) % 360.0
    else:
        start = lo[0] if lo else 0.0
        sweep = (hi[0] if hi else g[4]) - start
    n = max(4, int(sweep / 5))
    return [_at(g, start + sweep * k / n) for k in range(n + 1)]


def trim_key(target):
    """The same piece found twice (a drag crossing it twice) trims once."""
    def cut(c):
        return None if c is None else round(c[0], 6)

    return (target["index"], target["part"], cut(target["lo"]), cut(target["hi"]))


def _kept(g, lo, hi):
    """What stays of piece g once (lo .. hi) goes: (entity, [(its point
    name, cut)]) for each part left."""
    out = []
    if g[0] == "seg":
        a, b = g[1], g[2]
        if lo is not None:
            out.append(({"kind": "line", "p1": list(a), "p2": list(lo[3])}, [("p2", lo)]))
        if hi is not None:
            out.append(({"kind": "line", "p1": list(hi[3]), "p2": list(b)}, [("p1", hi)]))
    elif g[0] == "circle":
        if lo is not None:
            out.append(({"kind": "arc", "c": list(g[1]), "r": g[2], "a0": hi[0], "a1": lo[0]},
                        [("p1", hi), ("p2", lo)]))
    else:
        c, r, a0 = g[1], g[2], g[3]
        if lo is not None:
            out.append(({"kind": "arc", "c": list(c), "r": r, "a0": a0, "a1": a0 + lo[0]}, [("p2", lo)]))
        if hi is not None:
            out.append(({"kind": "arc", "c": list(c), "r": r, "a0": a0 + hi[0], "a1": a0 + g[4]}, [("p1", hi)]))
    # A sliver left between a cut and the end: nothing.
    return [(e, cuts) for e, cuts in out
            if (e["kind"] == "line" and math.dist(e["p1"], e["p2"]) > _JOIN)
            or (e["kind"] == "arc" and math.radians((e["a1"] - e["a0"]) % 360.0) * e["r"] > _JOIN)]


def _ends_of(e):
    if e["kind"] == "line":
        return [("p1", tuple(e["p1"])), ("p2", tuple(e["p2"]))]
    if e["kind"] == "arc":
        a, b = arc_ends(e)
        return [("p1", a), ("p2", b)]
    if e["kind"] == "spline" and not e.get("closed"):
        last = len(e["pts"]) - 1
        return [("f0", tuple(e["pts"][0])), (f"f{last}", tuple(e["pts"][last]))]
    return []


def trim(sketch, target):
    """Remove the piece `target` (trim_target) from the sketch. The shape
    is replaced by what stays of it (a rectangle by its four sides as
    lines first, a circle by an arc), at the end of the list; each new end
    is held where it was cut (coincident with the cutting shape), and the
    parts that still touch stay joined. The shape's dimensions and its
    own constraints go; nothing else moves. ValueError, no change, when
    the sketch would get too many shapes. The new shapes' indices."""
    i = target["index"]
    e = sketch.entities[i]
    if e["kind"] == "rect":
        new = []
        for part, g in _pieces(e):
            if part == target["part"]:
                new += _kept(g, target["lo"], target["hi"])
            else:
                new.append(({"kind": "line", "p1": list(g[1]), "p2": list(g[2])}, []))
    else:
        new = _kept(target["geom"], target["lo"], target["hi"])
    if len(sketch.entities) - 1 + len(new) > MAX_ENTITIES:
        raise ValueError(f"A sketch has at most {MAX_ENTITIES} entities.")
    for entity, _cuts in new:
        if e.get("construction"):
            entity["construction"] = True
        check_entity(entity)
    sketch.remove(i)

    def shift(j):
        return j - 1 if j > i else j

    added = [(sketch.add(entity), entity, cuts) for entity, cuts in new]
    wanted = []
    for index, _entity, cuts in added:
        for name, (_t, j, part2, p) in cuts:
            if j == i:
                continue
            j = shift(j)
            other = sketch.entities[j]
            ref = next(([j, n] for n in cs.point_names(other)
                        if math.dist(cs.point(sketch.entities, [j, n]), p) <= _JOIN), None)
            wanted.append({"kind": "coincident", "a": [index, name], "b": ref} if ref is not None
                          else {"kind": "coincident", "a": [index, name], "on": [j, part2]})
    ends = [(index, name, p) for index, entity, _cuts in added for name, p in _ends_of(entity)]
    for k, (ia, na, pa) in enumerate(ends):
        for ib, nb, pb in ends[k + 1:]:
            if ia != ib and math.dist(pa, pb) <= _JOIN:
                wanted.append({"kind": "coincident", "a": [ia, na], "b": [ib, nb]})
    for con in wanted:
        if len(sketch.cons) >= cs.MAX_CONSTRAINTS:
            break
        try:
            con = cs.check_constraint(sketch.entities, con)
        except ValueError:
            continue
        if not any(cs.same_constraint(con, c) for c in sketch.cons):
            sketch.cons.append(con)
    return [index for index, _e, _c in added]


def stroke_targets(sketch, stroke, seen=None):
    """The pieces a Trim drag (a polyline) crosses, each once, in the
    order it crosses them, as (crossing point, target). `seen` (trim_key
    set, updated) skips pieces found before: a drag growing a segment at a
    time asks only about its new one."""
    out = []
    seen = set() if seen is None else seen
    for k in range(len(stroke) - 1):
        g = ("seg", tuple(stroke[k]), tuple(stroke[k + 1]))
        if math.dist(g[1], g[2]) < 1e-9:
            continue
        hits = []
        for e in sketch.entities:
            for _part, h in _pieces(e):
                hits += _meet(g, h)
        for p in sorted(hits, key=lambda q: _param(g, q)):
            target = trim_target(sketch, p, _JOIN)
            if target is not None and trim_key(target) not in seen:
                seen.add(trim_key(target))
                out.append((p, target))
    return out


def open_ends(sketch):
    """The ends of lines and arcs that touch nothing (no other shape's
    point or outline there): where a profile is still open. Construction
    lines neither have nor close them."""
    shapes = [(i, e) for i, e in enumerate(sketch.entities) if not e.get("construction")]
    out = []
    for i, e in shapes:
        for _name, p in _ends_of(e):
            touched = any(j != i and any(_piece_distance(g, p) <= _JOIN for _part, g in _pieces(other))
                          for j, other in shapes)
            if not touched:
                out.append(p)
    return out

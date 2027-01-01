# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Sketch dimensions, and the solver that keeps them true (no Qt; numpy).

A dimension drives the sketch: set it, and the entities move so that it
holds, along with every other dimension and what the drawing already
implies (ends that meet stay joined, horizontal and vertical lines stay
so). The solver moves as little as it can (a weighted least-squares step,
Gauss-Newton), keeping the "anchor" points (the first point of what is
being dimensioned) where they are, so typing a line's length moves its
second end, not both.

Points of an entity (a "ref" is [entity index, name]):
- line: p1, p2;  rect: c0..c3 (corners (u0, v0), (u1, v0), (u1, v1), (u0, v1)),
  and m, its centre (a ref only, ref_names: not an end, so never joined
  or snapped as one; a centre rectangle drawn on the origin keeps it there);
- circle: c;  arc: c, p1 (start), p2 (end);  spline: f0, f1, ... (its fit
  points, point_names): a spline holds through point constraints (its
  points coincident, level, fixed...), not curve ones (no tangent to it).

Dimensions (dicts, saved with the sketch in the 3D feature):
- {"kind": "length", "entity": i, "value": mm}             a line
- {"kind": "width" | "height", "entity": i, "value": mm}   a rectangle
- {"kind": "diameter", "entity": i, "value": mm}           a circle
- {"kind": "radius", "entity": i, "value": mm}             an arc
- {"kind": "distance", "a": ref, "b": ref, "axis": "aligned" | "horizontal" | "vertical",
   "value": mm}                                            two points

Where a dimension is drawn (dragged in the 3D view; never read by the
solver): an optional "offset" (mm) on the straight ones, the dimension
line's distance from the points it measures, and an optional "angle"
(degrees) on a diameter or radius, its leader's direction. Without them
it sits a few pixels outside the drawing (sketch.dimension_graphics).

Geometric constraints (dicts in the sketch's "cons", saved with it) hold
a shape's direction or its relation to another, with no value. A "curve"
ref is [entity index, part]: "edge" for a line, circle or arc, "s0".."s3"
for a rectangle's sides (s0 from c0 to c1, then round). Lines and
rectangle sides are straight; circles and arcs are round.
- {"kind": "horizontal" | "vertical", "line": curve}          a straight curve
  {"kind": "horizontal" | "vertical", "a": ref, "b": ref}     two points level / plumb
- {"kind": "coincident", "a": ref, "b": ref}                  two points on each other
  {"kind": "coincident", "a": ref, "on": curve}               a point on a curve
  {"kind": "coincident", "a": ref, "origin": [u, v]}          a point on the origin (the
                                                   model's origin in the sketch plane)
- {"kind": "parallel" | "perpendicular" | "collinear", "a": curve, "b": curve}   straight
- {"kind": "equal", "a": curve, "b": curve}       same length (straight) or radius (round)
- {"kind": "tangent", "a": curve, "b": curve}     at least one round
- {"kind": "concentric", "a": curve, "b": curve}  round: same centre
- {"kind": "midpoint", "a": ref, "on": curve}     the point in a straight curve's middle
- {"kind": "symmetric", "a": ref, "b": ref, "line": curve}    mirrored about it
- {"kind": "fix", "a": ref, "at": [u, v]}                     a point stays there
  {"kind": "fix", "entity": i, "at": [...]}       a whole shape (line / rect: u1 v1 u2 v2;
                                                   circle: cu cv r; arc: cu cv r a0 a1 degrees)
A tangent's side (which side of a line the circle is, outside or inside
another circle) and the sign of a distance are kept as drawn: the solver
reads them from the shapes when it starts, so they don't flip.
"""

import math

import numpy as np

TOLERANCE = 1e-4            # sketch.TOLERANCE: ends this close are joined
MAX_DIMENSIONS = 200
MAX_ITERATIONS = 60
SOLVED = 1e-9               # mm: residual counted as met
_ANCHOR_WEIGHT = 1e8         # an anchor moves ~1e-4 as far as the rest (squared weight)
_RADIUS_WEIGHT = 100.0       # a radius moves ~1/10 as far as a centre
POINTS = {"line": ("p1", "p2"), "rect": ("c0", "c1", "c2", "c3"), "circle": ("c",), "arc": ("c", "p1", "p2"),
          "spline": ()}     # a spline's: point_names(entity)
ENTITY_KINDS = {"length": "line", "width": "rect", "height": "rect", "diameter": "circle", "radius": "arc"}
AXES = ("aligned", "horizontal", "vertical")
MAX_CONSTRAINTS = 400
CURVES = {"line": ("edge",), "rect": ("s0", "s1", "s2", "s3"), "circle": ("edge",), "arc": ("edge",),
          "spline": ()}
CONSTRAINT_KINDS = ("coincident", "horizontal", "vertical", "parallel", "perpendicular", "tangent",
                    "equal", "midpoint", "concentric", "collinear", "symmetric", "fix")
_STRAIGHT = ("line", "rect")
_ROUND = ("circle", "arc")
_PARAMS = {"line": 4, "rect": 4, "circle": 3, "arc": 5}


# Points a constraint or a dimension can name that are not the shape's own
# ends (point_names): worked out from them.
DERIVED_POINTS = {"rect": ("m",)}


def ref_names(entity):
    """The names a ref may use on `entity`: its points and derived ones."""
    return point_names(entity) + DERIVED_POINTS.get(entity["kind"], ())


def point_names(entity):
    """An entity's point names (POINTS, or a spline's f0, f1, ...)."""
    if entity["kind"] == "spline":
        return tuple(f"f{k}" for k in range(len(entity["pts"])))
    return POINTS[entity["kind"]]


def _param_count(entity):
    return 2 * len(entity["pts"]) if entity["kind"] == "spline" else _PARAMS[entity["kind"]]


_CONFLICT = "These dimensions and constraints can't all be true at once: change or delete one."


class ConstraintError(ValueError):
    """Dimensions that can't all hold; the message is for the operator."""


# -- parameters ----------------------------------------------------------------------

def _pack(entities):
    """The entities as one parameter vector, each entity's slice, and each
    parameter's weight (an arc's angles weigh r², so a radian of turn
    counts like the millimetres it moves the end). A radius weighs more
    than a position: a tangent or a point put on a circle moves the circle
    rather than resize it, as CAD programs do."""
    x, slices, weights = [], [], []
    for e in entities:
        start = len(x)
        kind = e["kind"]
        if kind in ("line", "rect"):
            x += [*e["p1"], *e["p2"]]
            weights += [1.0] * 4
        elif kind == "circle":
            x += [*e["c"], e["r"]]
            weights += [1.0, 1.0, _RADIUS_WEIGHT]
        elif kind == "arc":
            x += [*e["c"], e["r"], math.radians(e["a0"]), math.radians(e["a1"])]
            weights += [1.0, 1.0, _RADIUS_WEIGHT, max(e["r"], 1.0) ** 2, max(e["r"], 1.0) ** 2]
        elif kind == "spline":
            for p in e["pts"]:
                x += [*p]
            weights += [1.0] * (2 * len(e["pts"]))
        else:
            raise ValueError(f"Unknown sketch entity {kind!r}.")
        slices.append(slice(start, len(x)))
    return np.array(x, dtype=float), slices, np.array(weights)


def _unpack(x, entities, slices):
    out = []
    for e, s in zip(entities, slices):
        p = [float(v) for v in x[s]]
        kind = e["kind"]
        # A construction line stays one when the solver moves it.
        flags = {"construction": e["construction"]} if "construction" in e else {}
        if kind in ("line", "rect"):
            out.append({"kind": kind, "p1": p[0:2], "p2": p[2:4], **flags})
        elif kind == "circle":
            out.append({"kind": "circle", "c": p[0:2], "r": p[2], **flags})
        elif kind == "spline":
            closed = {"closed": True} if e.get("closed") else {}
            out.append({"kind": "spline", "pts": [p[k:k + 2] for k in range(0, len(p), 2)], **closed, **flags})
        else:
            out.append({"kind": "arc", "c": p[0:2], "r": p[2], "a0": math.degrees(p[3]), "a1": math.degrees(p[4]),
                        **flags})
    return out


def point(entities, ref, x=None, slices=None):
    """A point of an entity, (u, v): from the entities, or from the
    parameter vector `x` while solving."""
    i, name = int(ref[0]), ref[1]
    kind = entities[i]["kind"]
    if x is None:
        x, slices, _w = _pack([entities[i]])
        p = x
    else:
        p = x[slices[i]]
    if kind == "line":
        return (p[0], p[1]) if name == "p1" else (p[2], p[3])
    if kind == "spline":
        k = 2 * int(name[1:])
        return (p[k], p[k + 1])
    if kind == "rect" and name == "m":
        return ((p[0] + p[2]) / 2, (p[1] + p[3]) / 2)
    if kind == "rect":
        u = {"c0": p[0], "c1": p[2], "c2": p[2], "c3": p[0]}[name]
        v = {"c0": p[1], "c1": p[1], "c2": p[3], "c3": p[3]}[name]
        return (u, v)
    if name == "c":
        return (p[0], p[1])
    angle = p[3] if name == "p1" else p[4]
    return (p[0] + p[2] * math.cos(angle), p[1] + p[2] * math.sin(angle))


def check_ref(entities, ref):
    if (not isinstance(ref, (list, tuple)) or len(ref) != 2 or isinstance(ref[0], bool)
            or not isinstance(ref[0], int) or not 0 <= ref[0] < len(entities)
            or ref[1] not in ref_names(entities[ref[0]])):
        raise ValueError("A dimension points at a point that isn't there.")


def _placement(dim, kind):
    """The dimension's optional placement, checked: {"offset": mm} on a
    straight one, {"angle": degrees} on a diameter or radius, or {}."""
    key = "angle" if kind in ("diameter", "radius") else "offset"
    other = "offset" if key == "angle" else "angle"
    if other in dim:
        raise ValueError("A dimension's placement is not valid.")
    out = {}
    if key == "offset":
        # Not dragged yet: how far outside the shape (mm, kept as the zoom
        # changes) and on which side; see sketch.fixed_placement.
        standoff = dim.get("standoff")
        if standoff is not None:
            if isinstance(standoff, bool) or not isinstance(standoff, (int, float)) \
                    or not math.isfinite(standoff) or not 0 < standoff <= 1e5:
                raise ValueError("A dimension's placement is not valid.")
            out["standoff"] = float(standoff)
        if dim.get("flip") is not None:
            if not isinstance(dim["flip"], bool):
                raise ValueError("A dimension's placement is not valid.")
            if dim["flip"]:
                out["flip"] = True
    if key not in dim:
        return out
    value = dim[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or abs(value) > 1e5:
        raise ValueError("A dimension's placement is not valid.")
    out[key] = float(value) % 360.0 if key == "angle" else float(value)
    return out


def check_dimension(entities, dim):
    """A dimension dict, checked against the entities; a clean copy."""
    if not isinstance(dim, dict):
        raise ValueError("A dimension is not valid.")
    kind = dim.get("kind")
    value = dim.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("A dimension needs a number.")
    if kind in ENTITY_KINDS:
        i = dim.get("entity")
        if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(entities) \
                or entities[i]["kind"] != ENTITY_KINDS[kind]:
            raise ValueError("A dimension points at a shape that isn't there.")
        if not 0.01 <= value <= 1e5:
            raise ValueError("A size must be 0.01 to 100000 mm.")
        return {"kind": kind, "entity": i, "value": float(value), **_placement(dim, kind)}
    if kind == "distance":
        check_ref(entities, dim.get("a"))
        check_ref(entities, dim.get("b"))
        if list(dim["a"]) == list(dim["b"]):
            raise ValueError("A distance needs two different points.")
        axis = dim.get("axis", "aligned")
        if axis not in AXES:
            raise ValueError("A distance is aligned, horizontal or vertical.")
        if not (0.0 if axis != "aligned" else 0.01) <= value <= 1e5:
            raise ValueError("A distance must be 0 to 100000 mm (aligned: at least 0.01).")
        return {"kind": "distance", "a": [dim["a"][0], dim["a"][1]], "b": [dim["b"][0], dim["b"][1]],
                "axis": axis, "value": float(value), **_placement(dim, kind)}
    raise ValueError(f"Unknown dimension {kind!r}.")


# -- measuring -------------------------------------------------------------------------

def _signed(entities, dim):
    """The dimension's quantity as the solver sees it: lengths, diameters
    and radii; a width, height or axis distance signed as drawn (so a value
    moves the second side the way it already lies)."""
    kind = dim["kind"]
    if kind in ENTITY_KINDS:
        e = entities[dim["entity"]]
        if kind == "length":
            return math.dist(e["p1"], e["p2"])
        if kind == "width":
            return e["p2"][0] - e["p1"][0]
        if kind == "height":
            return e["p2"][1] - e["p1"][1]
        return 2 * e["r"] if kind == "diameter" else e["r"]
    a, b = point(entities, dim["a"]), point(entities, dim["b"])
    if dim["axis"] == "horizontal":
        return b[0] - a[0]
    if dim["axis"] == "vertical":
        return b[1] - a[1]
    return math.dist(a, b)


def measure(entities, dim):
    """The dimension's current size (mm, positive)."""
    return abs(_signed(entities, dim))


def anchors(dim):
    """The refs that should stay put when this dimension is set."""
    kind = dim["kind"]
    if kind == "distance":
        return [dim["a"]]
    if kind in ("length", "width", "height"):
        return [[dim["entity"], "p1" if kind == "length" else "c0"]]
    return [[dim["entity"], "c"]]



# -- geometric constraints: checking --------------------------------------------------

def check_curve(entities, ref, family=None):
    """A curve ref, checked; `family` "straight" or "round" narrows it."""
    if (not isinstance(ref, (list, tuple)) or len(ref) != 2 or isinstance(ref[0], bool)
            or not isinstance(ref[0], int) or not 0 <= ref[0] < len(entities)
            or ref[1] not in CURVES[entities[ref[0]]["kind"]]):
        raise ValueError("A constraint points at a shape that isn't there.")
    kind = entities[ref[0]]["kind"]
    if family == "straight" and kind not in _STRAIGHT:
        raise ValueError("Pick a line (or a rectangle's side) for this constraint.")
    if family == "round" and kind not in _ROUND:
        raise ValueError("Pick a circle or an arc for this constraint.")


def is_straight(entities, ref):
    return entities[ref[0]]["kind"] in _STRAIGHT


def _numbers(value, count):
    return (isinstance(value, (list, tuple)) and len(value) == count
            and all(not isinstance(c, bool) and isinstance(c, (int, float)) and math.isfinite(c) and abs(c) <= 1e6
                    for c in value))


def check_constraint(entities, con):
    """A geometric constraint dict, checked against the entities; a clean
    copy (only its own keys). ValueError with the reason."""
    if not isinstance(con, dict) or con.get("kind") not in CONSTRAINT_KINDS:
        raise ValueError("A constraint is not valid.")
    kind = con["kind"]

    def pref(key):
        check_ref(entities, con.get(key))
        return [con[key][0], con[key][1]]

    def curve(key, family=None):
        check_curve(entities, con.get(key), family)
        return [con[key][0], con[key][1]]

    def two_points():
        a, b = pref("a"), pref("b")
        if a == b:
            raise ValueError("Pick two different points.")
        return {"a": a, "b": b}

    if kind in ("horizontal", "vertical"):
        out = {"line": curve("line", "straight")} if "line" in con else two_points()
    elif kind == "coincident":
        if "origin" in con:
            if not _numbers(con.get("origin"), 2):
                raise ValueError("The origin's place is not valid.")
            out = {"a": pref("a"), "origin": [float(c) for c in con["origin"]]}
        elif "on" in con:
            out = {"a": pref("a"), "on": curve("on")}
            if out["a"][0] == out["on"][0]:
                raise ValueError("A point can't be put on its own shape.")
        else:
            out = two_points()
    elif kind in ("parallel", "perpendicular", "collinear", "equal", "tangent", "concentric"):
        family = {"equal": None, "tangent": None, "concentric": "round"}.get(kind, "straight")
        a, b = curve("a", family), curve("b", family)
        if a == b:
            raise ValueError("Pick two different shapes.")
        if kind == "equal" and is_straight(entities, a) != is_straight(entities, b):
            raise ValueError("Equal: two straight lines (length) or two circles / arcs (radius).")
        if kind == "tangent" and is_straight(entities, a) and is_straight(entities, b):
            raise ValueError("Tangent needs a circle or an arc.")
        if kind in ("tangent", "concentric") and a[0] == b[0]:
            raise ValueError("Pick two different shapes.")
        out = {"a": a, "b": b}
    elif kind == "midpoint":
        out = {"a": pref("a"), "on": curve("on", "straight")}
        if out["a"][0] == out["on"][0]:
            raise ValueError("A line's own end can't be its middle.")
    elif kind == "symmetric":
        out = two_points()
        out["line"] = curve("line", "straight")
        if out["line"][0] in (out["a"][0], out["b"][0]):
            raise ValueError("The symmetry line must be another shape than the two points'.")
    else:  # fix
        if "entity" in con:
            i = con["entity"]
            if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(entities):
                raise ValueError("A constraint points at a shape that isn't there.")
            if not _numbers(con.get("at"), _param_count(entities[i])):
                raise ValueError("A fixed shape's values are not valid.")
            out = {"entity": i, "at": [float(c) for c in con["at"]]}
        else:
            if not _numbers(con.get("at"), 2):
                raise ValueError("A fixed point's place is not valid.")
            out = {"a": pref("a"), "at": [float(c) for c in con["at"]]}
    return {"kind": kind, **out}


def constraint_entities(con):
    """The entity indices a constraint uses."""
    out = set()
    for key in ("a", "b", "on", "line"):
        if key in con:
            out.add(con[key][0])
    if "entity" in con:
        out.add(con["entity"])
    return out


def renumber_constraint(con, removed):
    """`con` once entity `removed` is gone (it doesn't use it)."""
    con = dict(con)
    for key in ("a", "b", "on", "line"):
        if key in con and con[key][0] > removed:
            con[key] = [con[key][0] - 1, con[key][1]]
    if "entity" in con and con["entity"] > removed:
        con["entity"] -= 1
    return con


def same_constraint(a, b):
    """The same constraint on the same things (either order)."""
    if a["kind"] != b["kind"]:
        return False

    def refs(c):
        return frozenset(tuple(c[k]) for k in ("a", "b") if k in c), \
            tuple(c["on"]) if "on" in c else None, tuple(c["line"]) if "line" in c else None, c.get("entity")
    return refs(a) == refs(b)


def entity_params(entity):
    """A shape's values as a fixed constraint keeps them (arc angles in
    degrees)."""
    x, _s, _w = _pack([entity])
    out = [float(v) for v in x]
    if entity["kind"] == "arc":
        out[3:5] = [math.degrees(out[3]), math.degrees(out[4])]
    return out


def constraint_anchors(entities, con):
    """What stays put when a constraint is added: what was picked first
    (the second pick moves to it), or the curve a point is put on."""
    if con["kind"] == "fix" or "origin" in con:
        return []           # the point goes to the place (it is fixed)
    if "on" in con:
        return curve_points(entities, con["on"])
    if "line" in con and "a" not in con:
        return curve_points(entities, con["line"])[:1]
    if con["kind"] == "symmetric":
        return [con["a"]] + curve_points(entities, con["line"])
    a = con["a"]
    return curve_points(entities, a) if a[1] in CURVES[entities[a[0]]["kind"]] else [a]


def curve_points(entities, ref):
    """The point refs of a curve: a straight one's two ends, a round one's
    centre."""
    i, part = ref
    kind = entities[i]["kind"]
    if kind == "rect":
        k = int(part[1])
        return [[i, f"c{k}"], [i, f"c{(k + 1) % 4}"]]
    if kind == "line":
        return [[i, "p1"], [i, "p2"]]
    return [[i, "c"]]


# -- geometric constraints: residuals ------------------------------------------------

def _segment(entities, ref, x, s):
    i, part = ref
    if entities[i]["kind"] == "line":
        return point(entities, [i, "p1"], x, s), point(entities, [i, "p2"], x, s)
    k = int(part[1])
    return point(entities, [i, f"c{k}"], x, s), point(entities, [i, f"c{(k + 1) % 4}"], x, s)


def _circle(ref, x, s):
    p = x[s[ref[0]]]
    return (p[0], p[1]), p[2]


def _side(p, q, c):
    """c's signed distance from the line through p and q (left positive)."""
    d = (q[0] - p[0], q[1] - p[1])
    length = max(math.hypot(*d), 1e-9)
    return (d[0] * (c[1] - p[1]) - d[1] * (c[0] - p[0])) / length


def _on_curve(entities, ref, a, x, s):
    """A point's distance from a curve (a straight one's whole line)."""
    if entities[ref[0]]["kind"] in _STRAIGHT:
        return _side(*_segment(entities, ref, x, s), a)
    c, r = _circle(ref, x, s)
    return math.dist(a, c) - r


def _constraint_residuals(entities, con, x0, s0):
    """Residual functions f(x, slices) for one constraint, each with the
    entities it reads; `x0` the shapes now (a tangent's side, a sign)."""
    kind = con["kind"]
    touched = tuple(constraint_entities(con))
    rows = []

    def pt(ref):
        return lambda x, s: point(entities, ref, x, s)

    if kind in ("horizontal", "vertical"):
        axis = 1 if kind == "horizontal" else 0
        if "line" in con:
            seg = con["line"]
            rows.append(lambda x, s: (lambda pq: pq[1][axis] - pq[0][axis])(_segment(entities, seg, x, s)))
        else:
            a, b = pt(con["a"]), pt(con["b"])
            rows.append(lambda x, s: b(x, s)[axis] - a(x, s)[axis])
    elif kind == "coincident" and "origin" in con:
        a, at = pt(con["a"]), con["origin"]
        rows += [lambda x, s, k=k: a(x, s)[k] - at[k] for k in (0, 1)]
    elif kind == "coincident" and "on" in con:
        a, on = pt(con["a"]), con["on"]
        rows.append(lambda x, s: _on_curve(entities, on, a(x, s), x, s))
    elif kind == "coincident":
        a, b = pt(con["a"]), pt(con["b"])
        rows += [lambda x, s, k=k: b(x, s)[k] - a(x, s)[k] for k in (0, 1)]
    elif kind in ("parallel", "perpendicular"):
        ra, rb = con["a"], con["b"]

        def angle(x, s):
            (p, q), (m, n) = _segment(entities, ra, x, s), _segment(entities, rb, x, s)
            d, e = (q[0] - p[0], q[1] - p[1]), (n[0] - m[0], n[1] - m[1])
            length = max(math.hypot(*d), 1e-9)
            if kind == "parallel":
                return (d[0] * e[1] - d[1] * e[0]) / length     # |e| sin: mm
            return (d[0] * e[0] + d[1] * e[1]) / length         # |e| cos
        rows.append(angle)
    elif kind == "collinear":
        ra, rb = con["a"], con["b"]
        for end in (0, 1):
            rows.append(lambda x, s, end=end: _side(*_segment(entities, ra, x, s), _segment(entities, rb, x, s)[end]))
    elif kind == "equal":
        ra, rb = con["a"], con["b"]
        if entities[ra[0]]["kind"] in _STRAIGHT:
            rows.append(lambda x, s: math.dist(*_segment(entities, rb, x, s)) - math.dist(*_segment(entities, ra, x, s)))
        else:
            rows.append(lambda x, s: _circle(rb, x, s)[1] - _circle(ra, x, s)[1])
    elif kind == "tangent":
        ra, rb = con["a"], con["b"]
        if entities[ra[0]]["kind"] in _STRAIGHT or entities[rb[0]]["kind"] in _STRAIGHT:
            line, rnd = (ra, rb) if entities[ra[0]]["kind"] in _STRAIGHT else (rb, ra)
            sign = 1.0 if _side(*_segment(entities, line, x0, s0), _circle(rnd, x0, s0)[0]) >= 0 else -1.0
            rows.append(lambda x, s: sign * _side(*_segment(entities, line, x, s), _circle(rnd, x, s)[0])
                        - _circle(rnd, x, s)[1])
        else:
            (c1, r1), (c2, r2) = _circle(ra, x0, s0), _circle(rb, x0, s0)
            inside = math.dist(c1, c2) < max(r1, r2)
            bigger = 1.0 if r1 >= r2 else -1.0

            def touch(x, s):
                (c1, r1), (c2, r2) = _circle(ra, x, s), _circle(rb, x, s)
                return math.dist(c1, c2) - (bigger * (r1 - r2) if inside else r1 + r2)
            rows.append(touch)
    elif kind == "concentric":
        ra, rb = con["a"], con["b"]
        rows += [lambda x, s, k=k: _circle(rb, x, s)[0][k] - _circle(ra, x, s)[0][k] for k in (0, 1)]
    elif kind == "midpoint":
        a, on = pt(con["a"]), con["on"]
        rows += [lambda x, s, k=k: a(x, s)[k] - sum(e[k] for e in _segment(entities, on, x, s)) / 2 for k in (0, 1)]
    elif kind == "symmetric":
        a, b, line = pt(con["a"]), pt(con["b"]), con["line"]

        def middle_on_line(x, s):
            pa, pb = a(x, s), b(x, s)
            return _side(*_segment(entities, line, x, s), ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2))

        def square_to_line(x, s):
            (p, q), pa, pb = _segment(entities, line, x, s), a(x, s), b(x, s)
            d = (q[0] - p[0], q[1] - p[1])
            return ((pb[0] - pa[0]) * d[0] + (pb[1] - pa[1]) * d[1]) / max(math.hypot(*d), 1e-9)
        rows += [middle_on_line, square_to_line]
    else:  # fix
        at = con["at"]
        if "entity" in con:
            i = con["entity"]
            arc = entities[i]["kind"] == "arc"
            r = max(entities[i].get("r", 1.0), 1.0)
            for k, value in enumerate(at):
                if arc and k >= 3:
                    # An angle: the nearest turn (saved angles can differ by 360).
                    rows.append(lambda x, s, k=k, v=math.radians(value):
                                r * math.remainder(x[s[i]][k] - v, 2 * math.pi))
                else:
                    rows.append(lambda x, s, k=k, v=value: x[s[i]][k] - v)
        else:
            a = pt(con["a"])
            rows += [lambda x, s, k=k: a(x, s)[k] - at[k] for k in (0, 1)]
    return [(touched, f) for f in rows]

# -- solving ---------------------------------------------------------------------------------

def _constraints(entities, dims, cons=()):
    """Residual functions f(x, slices) -> float, each with the entities it
    reads: the dimensions, the geometric constraints, and the ends that
    meet now (they stay joined). Horizontal and vertical are constraints
    of their own (a line drawn level gets one, sketch.Sketch.add), so they
    can be deleted to turn the line."""
    out = []

    def coord(ref, axis):
        return lambda x, s: point(entities, ref, x, s)[axis]

    # Ends that meet stay joined: every point on another's.
    groups = {}
    for i, e in enumerate(entities):
        for name in point_names(e):
            p = point(entities, [i, name])
            groups.setdefault((round(p[0] / TOLERANCE), round(p[1] / TOLERANCE)), []).append([i, name])
    for refs in groups.values():
        first = refs[0]
        for ref in refs[1:]:
            if ref[0] == first[0]:
                continue
            for axis in (0, 1):
                fa, fb = coord(first, axis), coord(ref, axis)
                out.append(((first[0], ref[0]), lambda x, s, fa=fa, fb=fb: fb(x, s) - fa(x, s)))
    x0, s0, _w = _pack(entities)
    for con in cons:
        out += _constraint_residuals(entities, con, x0, s0)
    for dim in dims:
        sign = 1.0 if _signed(entities, dim) >= 0 else -1.0
        out.append((_dim_entities(dim), _dim_residual(entities, dim, sign)))
    return out


def _dim_entities(dim):
    if dim["kind"] == "distance":
        return tuple({dim["a"][0], dim["b"][0]})
    return (dim["entity"],)


def _dim_residual(entities, dim, sign):
    kind, value = dim["kind"], dim["value"]
    if kind in ENTITY_KINDS:
        i = dim["entity"]
        if kind == "length":
            return lambda x, s: math.hypot(x[s[i]][2] - x[s[i]][0], x[s[i]][3] - x[s[i]][1]) - value
        if kind == "width":
            return lambda x, s: sign * (x[s[i]][2] - x[s[i]][0]) - value
        if kind == "height":
            return lambda x, s: sign * (x[s[i]][3] - x[s[i]][1]) - value
        if kind == "diameter":
            return lambda x, s: 2 * x[s[i]][2] - value
        return lambda x, s: x[s[i]][2] - value

    def residual(x, s):
        a, b = point(entities, dim["a"], x, s), point(entities, dim["b"], x, s)
        if dim["axis"] == "horizontal":
            return sign * (b[0] - a[0]) - value
        if dim["axis"] == "vertical":
            return sign * (b[1] - a[1]) - value
        return math.dist(a, b) - value
    return residual


def solve(entities, dims, anchor=(), cons=()):
    """New entities that meet every dimension and geometric constraint
    (and keep joined ends joined), moved as little as possible, `anchor`
    refs hardly at all. ConstraintError when they can't all hold."""
    entities = [dict(e) for e in entities]
    if not dims and not cons:
        return entities
    if len(dims) > MAX_DIMENSIONS:
        raise ConstraintError(f"A sketch has at most {MAX_DIMENSIONS} dimensions.")
    if len(cons) > MAX_CONSTRAINTS:
        raise ConstraintError(f"A sketch has at most {MAX_CONSTRAINTS} constraints.")
    x, slices, weights = _pack(entities)
    for ref in anchor:
        i, name = ref
        s = slices[i]
        kind = entities[i]["kind"]
        if kind == "spline":
            k = 2 * int(name[1:])
            for j in (k, k + 1):
                weights[s.start + j] *= _ANCHOR_WEIGHT
            continue
        idx = {"line": {"p1": (0, 1), "p2": (2, 3)},
               "rect": {"c0": (0, 1), "c1": (2, 1), "c2": (2, 3), "c3": (0, 3)},
               "circle": {"c": (0, 1)},
               "arc": {"c": (0, 1), "p1": (0, 1), "p2": (0, 1)}}[kind][name]
        for k in idx:
            weights[s.start + k] *= _ANCHOR_WEIGHT
    constraints = _constraints(entities, dims, cons)
    columns = {}
    for row, (touched, _f) in enumerate(constraints):
        for i in touched:
            columns.setdefault(i, []).append(row)
    scale = 1.0 / np.sqrt(weights)
    for _iteration in range(MAX_ITERATIONS):
        residuals = np.array([f(x, slices) for _t, f in constraints])
        if np.max(np.abs(residuals)) < SOLVED:
            break
        jacobian = np.zeros((len(constraints), len(x)))
        for i, rows in columns.items():
            for k in range(slices[i].start, slices[i].stop):
                h = 1e-6 * max(1.0, abs(x[k]))
                x[k] += h
                plus = [constraints[r][1](x, slices) for r in rows]
                x[k] -= 2 * h
                minus = [constraints[r][1](x, slices) for r in rows]
                x[k] += h
                jacobian[rows, k] = (np.array(plus) - np.array(minus)) / (2 * h)
        # The smallest weighted step that meets the linearised constraints.
        step = np.linalg.lstsq(jacobian * scale, -residuals, rcond=None)[0] * scale
        x += step
    else:
        residuals = np.array([f(x, slices) for _t, f in constraints])
        if np.max(np.abs(residuals)) >= 1e-5:
            raise ConstraintError(_CONFLICT)
    if not np.all(np.isfinite(x)):
        raise ConstraintError(_CONFLICT)
    return _unpack(x, entities, slices)


def freedom(entities, dims=(), cons=()):
    """(free, total): the sketch's degrees of freedom left and its
    parameters (a line's two ends are 4, a circle 3...). Free 0: fully
    defined, nothing can move without breaking a dimension or a
    constraint. Each dimension, constraint and pair of joined ends takes
    the freedoms it really removes: the rank of their Jacobian at the
    sketch as it is, so a constraint repeating another counts once."""
    entities = list(entities)
    if not entities:
        return 0, 0
    x, slices, _w = _pack(entities)
    total = len(x)
    rows = _constraints(entities, list(dims), list(cons))
    if not rows:
        return total, total
    jacobian = np.zeros((len(rows), total))
    columns = {}
    for row, (touched, _f) in enumerate(rows):
        for i in touched:
            columns.setdefault(i, []).append(row)
    for i, members in columns.items():
        for k in range(slices[i].start, slices[i].stop):
            h = 1e-6 * max(1.0, abs(x[k]))
            x[k] += h
            plus = [rows[r][1](x, slices) for r in members]
            x[k] -= 2 * h
            minus = [rows[r][1](x, slices) for r in members]
            x[k] += h
            jacobian[members, k] = (np.array(plus) - np.array(minus)) / (2 * h)
    if not np.all(np.isfinite(jacobian)):
        return total, total
    values = np.linalg.svd(jacobian, compute_uv=False)
    rank = int(np.sum(values > 1e-6 * max(1.0, values[0] if len(values) else 0.0)))
    return max(0, total - rank), total


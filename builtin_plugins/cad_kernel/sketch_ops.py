# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Sketch Modify and Pattern tools (no Qt, so they can be tested): Mirror,
Circular and Rectangular patterns, Offset, and the sketch Fillet.

Each works on sketch entities (sketch.py) in the sketch's (u, v) mm:

- `mirrored`, `circular`, `rectangular`: new entities, copies of the picked
  ones moved by a mirror, turns about a centre, or steps along u and v. A
  rectangle that ends up turned becomes four lines (a "rect" is always
  axis-aligned).
- `offset`: new entities a distance from the picked ones: a circle or arc
  bigger or smaller, a rectangle grown or shrunk, and chains of lines and
  arcs (joined end to end) moved sideways, line corners re-met.
  Positive: outward for a closed chain, a rectangle or a circle; left of
  an open chain's direction.
- `fillet`: two lines that meet at a point rounded off with an arc of a
  radius, tangent to both (the lines shortened); it changes the sketch.
- `chamfer`: the same corner cut by a straight line a distance along
  each line (an equal chamfer).
- `project`: a curve of the part (an edge) or of another sketch, seen
  straight onto the sketch plane, added as a line, circle or arc when it
  is one (else a spline along it) and fixed there.

Values are checked (counts, distances); ValueError with the reason, and
nothing changes, when a result can't be made.
"""

import math

from . import constraints as cs
from . import sketch as sk

MAX_COUNT = 100              # copies in one direction of a pattern
MAX_SPAN = 1e4               # mm: a spacing, an offset, a radius
_JOIN = 10 * sk.TOLERANCE


# -- moving entities ------------------------------------------------------------------

def _angle(c, p):
    return math.degrees(math.atan2(p[1] - c[1], p[0] - c[0]))


def moved(entity, f, flips=False):
    """`entity` with every point through f ((u, v) -> (u, v), a rigid
    move); `flips`: f mirrors (an arc then runs the other way). A list:
    one entity, or a rectangle's four lines when it ends up turned."""
    e = dict(entity)
    kind = e["kind"]
    if kind == "line":
        e["p1"], e["p2"] = list(f(e["p1"])), list(f(e["p2"]))
        return [e]
    if kind == "circle":
        e["c"] = list(f(e["c"]))
        return [e]
    if kind == "spline":
        e["pts"] = [list(f(p)) for p in e["pts"]]
        return [e]
    if kind == "arc":
        a, b = sk.arc_ends(entity)
        c = f(e["c"])
        e["c"] = list(c)
        fa, fb = f(a), f(b)
        e["a0"], e["a1"] = (_angle(c, fb), _angle(c, fa)) if flips else (_angle(c, fa), _angle(c, fb))
        return [e]
    (u0, v0), (u1, v1) = e["p1"], e["p2"]
    corners = [f(p) for p in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
    level = abs(corners[0][1] - corners[1][1]) < sk.TOLERANCE and abs(corners[1][0] - corners[2][0]) < sk.TOLERANCE
    plumb = abs(corners[0][0] - corners[1][0]) < sk.TOLERANCE and abs(corners[1][1] - corners[2][1]) < sk.TOLERANCE
    if level or plumb:
        us, vs = [p[0] for p in corners], [p[1] for p in corners]
        e["p1"], e["p2"] = [min(us), min(vs)], [max(us), max(vs)]
        return [e]
    out = []
    for k in range(4):
        line = {"kind": "line", "p1": list(corners[k]), "p2": list(corners[(k + 1) % 4])}
        if e.get("construction"):
            line["construction"] = True
        out.append(line)
    return out


def _picked(entities, indices):
    picked = sorted({int(i) for i in indices if 0 <= int(i) < len(entities)})
    if not picked:
        raise ValueError("Pick the shapes first.")
    return picked


def _checked(out):
    if len(out) > sk.MAX_ENTITIES:
        raise ValueError(f"That makes more than {sk.MAX_ENTITIES} shapes.")
    for e in out:
        sk.check_entity(e)
    return out


def mirrored(entities, indices, a, b):
    """Copies of the picked entities mirrored about the line through a, b."""
    picked = _picked(entities, indices)
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if length2 < sk.TOLERANCE ** 2:
        raise ValueError("The mirror line needs two different points.")

    def f(p):
        t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2
        foot = (a[0] + t * dx, a[1] + t * dy)
        return (2 * foot[0] - p[0], 2 * foot[1] - p[1])

    return _checked([m for i in picked for m in moved(entities[i], f, flips=True)])


def circular(entities, indices, centre, count, angle=360.0):
    """`count` instances (the picked ones the first) turned about `centre`,
    spread over `angle` degrees (360: all the way round, evenly)."""
    picked = _picked(entities, indices)
    count = int(count)
    if not 2 <= count <= MAX_COUNT:
        raise ValueError(f"A circular pattern has 2 to {MAX_COUNT} instances.")
    if not 0.0 < abs(angle) <= 360.0:
        raise ValueError("The angle must be more than 0 and at most 360 degrees.")
    step = angle / count if abs(abs(angle) - 360.0) < 1e-9 else angle / (count - 1)
    out = []
    for k in range(1, count):
        turn = math.radians(step * k)
        cos_t, sin_t = math.cos(turn), math.sin(turn)

        def f(p, cos_t=cos_t, sin_t=sin_t):
            x, y = p[0] - centre[0], p[1] - centre[1]
            return (centre[0] + x * cos_t - y * sin_t, centre[1] + x * sin_t + y * cos_t)

        out += [m for i in picked for m in moved(entities[i], f)]
    return _checked(out)


def rectangular(entities, indices, nx, dx, ny=1, dy=0.0):
    """A grid of `nx` x `ny` instances (the picked ones at the first), `dx`
    and `dy` mm apart along u and v (negative: the other way)."""
    picked = _picked(entities, indices)
    nx, ny = int(nx), int(ny)
    if not (1 <= nx <= MAX_COUNT and 1 <= ny <= MAX_COUNT) or nx * ny < 2:
        raise ValueError(f"A rectangular pattern has 1 to {MAX_COUNT} instances each way, 2 or more in all.")
    for spacing, n in ((dx, nx), (dy, ny)):
        if n > 1 and not sk.TOLERANCE <= abs(spacing) <= MAX_SPAN:
            raise ValueError("The spacing must be more than 0 and at most 10000 mm.")
    out = []
    for j in range(ny):
        for i in range(nx):
            if i == j == 0:
                continue

            def f(p, i=i, j=j):
                return (p[0] + i * dx, p[1] + j * dy)

            out += [m for k in picked for m in moved(entities[k], f)]
    return _checked(out)


# -- offset -----------------------------------------------------------------------------

def _key(p):
    return (round(p[0] / _JOIN), round(p[1] / _JOIN))


def _segments(entities, picked):
    """The picked lines and arcs as oriented pieces: (index, start, end)."""
    out = []
    for i in picked:
        e = entities[i]
        if e["kind"] == "line":
            out.append((i, tuple(e["p1"]), tuple(e["p2"])))
        elif e["kind"] == "arc":
            a, b = sk.arc_ends(e)
            out.append((i, a, b))
    return out


def _chains(segments):
    """The pieces joined end to end, as chains of (index, forward) in
    order, and whether each is closed. A piece meeting more than one other
    at an end starts a chain of its own there."""
    by_end = {}
    for n, (_i, a, b) in enumerate(segments):
        by_end.setdefault(_key(a), []).append(n)
        by_end.setdefault(_key(b), []).append(n)
    used, chains = set(), []

    def walk(n, forward):
        chain = [(n, forward)]
        used.add(n)
        while True:
            _i, a, b = segments[chain[-1][0]]
            end = b if chain[-1][1] else a
            nxt = [m for m in by_end[_key(end)] if m not in used]
            if len(by_end[_key(end)]) != 2 or not nxt:
                return chain
            m = nxt[0]
            used.add(m)
            chain.append((m, _key(segments[m][1]) == _key(end)))

    # Open chains from their free ends first, then the closed loops.
    for n, (_i, a, b) in enumerate(segments):
        if n not in used and len(by_end[_key(a)]) != 2:
            chains.append((walk(n, True), False))
        elif n not in used and len(by_end[_key(b)]) != 2:
            chains.append((walk(n, False), False))
    for n in range(len(segments)):
        if n not in used:
            chain = walk(n, True)
            first = segments[chain[0][0]]
            last = segments[chain[-1][0]]
            end = last[2] if chain[-1][1] else last[1]
            chains.append((chain, _key(end) == _key(first[1])))
    return chains


def _signed_area(points):
    return 0.5 * sum(points[k][0] * points[(k + 1) % len(points)][1] - points[(k + 1) % len(points)][0] * points[k][1]
                     for k in range(len(points)))


def _meet(p, q, r, s):
    """Where line p-q meets line r-s, or None (parallel)."""
    d1 = (q[0] - p[0], q[1] - p[1])
    d2 = (s[0] - r[0], s[1] - r[1])
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-12:
        return None
    t = ((r[0] - p[0]) * d2[1] - (r[1] - p[1]) * d2[0]) / den
    return (p[0] + t * d1[0], p[1] + t * d1[1])


def offset(entities, indices, distance):
    """New entities `distance` mm from the picked ones (see the module
    note for which side is positive)."""
    picked = _picked(entities, indices)
    d = float(distance)
    if not sk.TOLERANCE <= abs(d) <= MAX_SPAN:
        raise ValueError("The offset must be more than 0 and at most 10000 mm.")
    if any(entities[i]["kind"] == "spline" for i in picked):
        raise ValueError("Offset doesn't take a spline yet: drop it from the picks.")
    out = []
    for i in picked:
        e = entities[i]
        if e["kind"] == "circle":
            out.append(dict(e, r=e["r"] + d))
        elif e["kind"] == "rect":
            (u0, v0), (u1, v1) = e["p1"], e["p2"]
            lo, hi = (min(u0, u1), min(v0, v1)), (max(u0, u1), max(v0, v1))
            out.append(dict(e, p1=[lo[0] - d, lo[1] - d], p2=[hi[0] + d, hi[1] + d]))
    segments = _segments(entities, picked)
    for chain, closed in _chains(segments):
        pieces = []
        for n, forward in chain:
            i, a, b = segments[n]
            pieces.append((entities[i], a if forward else b, b if forward else a, forward))
        side = d
        if closed:
            # Outward: a counterclockwise loop has its inside on the left.
            points = [p for _e, p, _q, _f in pieces]
            side = -d if _signed_area(points) > 0 else d
        new = []
        for e, a, b, forward in pieces:
            if e["kind"] == "line":
                length = math.dist(a, b)
                n = (-(b[1] - a[1]) / length, (b[0] - a[0]) / length)
                new.append(["L", (a[0] + n[0] * side, a[1] + n[1] * side), (b[0] + n[0] * side, b[1] + n[1] * side),
                            dict(e)])
            else:
                # Run counterclockwise (forward), the centre is on the left.
                r = e["r"] - side if forward else e["r"] + side
                new.append(["A", None, None, dict(e, r=r)])
        # Line corners meet again (an arc's tangent ends meet by themselves).
        pairs = list(zip(range(len(new)), range(1, len(new))))
        if closed and len(new) > 1:
            pairs.append((len(new) - 1, 0))
        for k, m in pairs:
            if new[k][0] == "L" and new[m][0] == "L":
                corner = _meet(new[k][1], new[k][2], new[m][1], new[m][2])
                if corner is not None:
                    new[k][2], new[m][1] = corner, corner
        for (kind, a, b, e), (_e0, a0, b0, forward) in zip(new, pieces):
            if kind == "L":
                if (b[0] - a[0]) * (b0[0] - a0[0]) + (b[1] - a[1]) * (b0[1] - a0[1]) <= 0:
                    raise ValueError("The offset is bigger than a line it moves: a smaller distance.")
                e["p1"], e["p2"] = (list(a), list(b)) if forward else (list(b), list(a))
            out.append(e)
    if not out:
        raise ValueError("Offset works on lines, arcs, circles and rectangles.")
    for e in out:
        if e["kind"] in ("circle", "arc") and e["r"] < 0.005:
            raise ValueError("The offset is bigger than a circle's radius: a smaller distance, or Flip.")
        if e["kind"] == "rect" and (e["p2"][0] - e["p1"][0] < sk.TOLERANCE or e["p2"][1] - e["p1"][1] < sk.TOLERANCE):
            raise ValueError("The offset is bigger than the rectangle: a smaller distance, or Flip.")
    return _checked(out)


# -- fillet ------------------------------------------------------------------------------

def _explode_rect(sketch, index):
    """A rectangle replaced by its four sides as lines, joined at the
    corners; their indices (at the end of the list)."""
    e = sketch.entities[index]
    (u0, v0), (u1, v1) = e["p1"], e["p2"]
    corners = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    lines = []
    for k in range(4):
        line = {"kind": "line", "p1": list(corners[k]), "p2": list(corners[(k + 1) % 4])}
        if e.get("construction"):
            line["construction"] = True
        lines.append(line)
    sketch.remove(index)
    added = [sketch.add(line) for line in lines]
    for k in range(4):
        _add_constraint(sketch, {"kind": "coincident", "a": [added[k], "p2"], "b": [added[(k + 1) % 4], "p1"]})
    return added


def _add_constraint(sketch, con):
    """A constraint already met (nothing moves), when the sketch has room."""
    if len(sketch.cons) >= cs.MAX_CONSTRAINTS:
        return
    try:
        con = cs.check_constraint(sketch.entities, con)
    except ValueError:
        return
    if not any(cs.same_constraint(con, c) for c in sketch.cons):
        sketch.cons.append(con)


def _corner_ends(sketch, point, reach):
    """The two line ends that meet nearest `point` (within `reach`), as
    [index, name] refs, or None."""
    ends = []
    for i, e in enumerate(sketch.entities):
        if e["kind"] == "line":
            for name in ("p1", "p2"):
                d = math.dist(point, e[name])
                if d <= reach:
                    ends.append((d, [i, name], tuple(e[name])))
    ends.sort(key=lambda x: x[0])
    for d, ref, p in ends:
        partner = [r for _d, r, q in ends if r[0] != ref[0] and math.dist(p, q) <= _JOIN]
        if partner:
            return ref, partner[0]
    return None


def fillet(sketch, point, radius, reach):
    """Round the corner nearest `point` (two lines meeting there, or a
    rectangle's corner) with an arc of `radius`; the new arc's index.
    The two lines are shortened to the arc and its tangent points held
    (coincident, tangent); their lengths and what held the corner go."""
    radius = float(radius)
    if not 0.01 <= radius <= MAX_SPAN:
        raise ValueError("The radius must be 0.01 to 10000 mm.")
    corner = _corner_ends(sketch, point, reach)
    if corner is None:
        for i, e in enumerate(sketch.entities):
            if e["kind"] == "rect":
                (u0, v0), (u1, v1) = e["p1"], e["p2"]
                if any(math.dist(point, c) <= reach for c in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                    _explode_rect(sketch, i)
                    corner = _corner_ends(sketch, point, reach)
                    break
    if corner is None:
        raise ValueError("Tap a corner where two lines meet.")
    (i1, n1), (i2, n2) = corner
    e1, e2 = sketch.entities[i1], sketch.entities[i2]
    p = tuple(e1[n1])
    far1 = tuple(e1["p2" if n1 == "p1" else "p1"])
    far2 = tuple(e2["p2" if n2 == "p1" else "p1"])
    len1, len2 = math.dist(p, far1), math.dist(p, far2)
    u1 = ((far1[0] - p[0]) / len1, (far1[1] - p[1]) / len1)
    u2 = ((far2[0] - p[0]) / len2, (far2[1] - p[1]) / len2)
    cos_full = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
    half = math.acos(cos_full) / 2
    if half < 1e-6 or half > math.pi / 2 - 1e-6:
        raise ValueError("The two lines are in line: there is no corner to round.")
    t = radius / math.tan(half)
    if t > len1 - sk.TOLERANCE or t > len2 - sk.TOLERANCE:
        raise ValueError("The radius is too big for these lines.")
    t1 = (p[0] + u1[0] * t, p[1] + u1[1] * t)
    t2 = (p[0] + u2[0] * t, p[1] + u2[1] * t)
    bis = (u1[0] + u2[0], u1[1] + u2[1])
    blen = math.hypot(*bis)
    dist_c = radius / math.sin(half)
    c = (p[0] + bis[0] / blen * dist_c, p[1] + bis[1] / blen * dist_c)
    a1, a2 = _angle(c, t1), _angle(c, t2)
    # The short way round: counterclockwise from t1 to t2, or from t2 to t1.
    first_t1 = (a2 - a1) % 360.0 < 180.0
    arc = {"kind": "arc", "c": list(c), "r": radius, "a0": a1 if first_t1 else a2, "a1": a2 if first_t1 else a1}
    if e1.get("construction") and e2.get("construction"):
        arc["construction"] = True
    new1, new2 = dict(e1, **{n1: list(t1)}), dict(e2, **{n2: list(t2)})
    sk.check_entity(new1)
    sk.check_entity(new2)
    sk.check_entity(arc)
    # Their lengths and what held the corner (it is gone) no longer hold.
    corner_refs = ([i1, n1], [i2, n2])
    sketch.dims = [dm for dm in sketch.dims if not ({i1, i2} & sk._dim_entities(dm))]
    sketch.cons = [con for con in sketch.cons
                   if not any(isinstance(v, list) and len(v) == 2 and v in corner_refs for v in con.values())]
    sketch.entities[i1], sketch.entities[i2] = new1, new2
    index = sketch.add(arc)
    end1, end2 = ("p1", "p2") if first_t1 else ("p2", "p1")
    for con in ({"kind": "coincident", "a": [i1, n1], "b": [index, end1]},
                {"kind": "coincident", "a": [i2, n2], "b": [index, end2]},
                {"kind": "tangent", "a": [i1, "edge"], "b": [index, "edge"]},
                {"kind": "tangent", "a": [i2, "edge"], "b": [index, "edge"]}):
        _add_constraint(sketch, con)
    return index


def chamfer(sketch, point, distance, reach):
    """Cut the corner nearest `point` (two lines meeting there, or a
    rectangle's corner) with a straight line `distance` mm along each of
    them from the corner (an equal chamfer); the new line's index. The two
    lines are shortened to it and their ends held on it (coincident);
    their lengths and what held the corner go, as with the fillet."""
    distance = float(distance)
    if not 0.01 <= distance <= MAX_SPAN:
        raise ValueError("The chamfer distance must be 0.01 to 10000 mm.")
    corner = _corner_ends(sketch, point, reach)
    if corner is None:
        for i, e in enumerate(sketch.entities):
            if e["kind"] == "rect":
                (u0, v0), (u1, v1) = e["p1"], e["p2"]
                if any(math.dist(point, c) <= reach for c in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                    _explode_rect(sketch, i)
                    corner = _corner_ends(sketch, point, reach)
                    break
    if corner is None:
        raise ValueError("Tap a corner where two lines meet.")
    (i1, n1), (i2, n2) = corner
    e1, e2 = sketch.entities[i1], sketch.entities[i2]
    p = tuple(e1[n1])
    far1 = tuple(e1["p2" if n1 == "p1" else "p1"])
    far2 = tuple(e2["p2" if n2 == "p1" else "p1"])
    len1, len2 = math.dist(p, far1), math.dist(p, far2)
    u1 = ((far1[0] - p[0]) / len1, (far1[1] - p[1]) / len1)
    u2 = ((far2[0] - p[0]) / len2, (far2[1] - p[1]) / len2)
    if abs(u1[0] * u2[1] - u1[1] * u2[0]) < 1e-9:
        raise ValueError("The two lines are in line: there is no corner to cut.")
    if distance > len1 - sk.TOLERANCE or distance > len2 - sk.TOLERANCE:
        raise ValueError("The chamfer is too big for these lines.")
    c1 = (p[0] + u1[0] * distance, p[1] + u1[1] * distance)
    c2 = (p[0] + u2[0] * distance, p[1] + u2[1] * distance)
    line = {"kind": "line", "p1": list(c1), "p2": list(c2)}
    if e1.get("construction") and e2.get("construction"):
        line["construction"] = True
    new1, new2 = dict(e1, **{n1: list(c1)}), dict(e2, **{n2: list(c2)})
    sk.check_entity(new1)
    sk.check_entity(new2)
    sk.check_entity(line)
    corner_refs = ([i1, n1], [i2, n2])
    sketch.dims = [dm for dm in sketch.dims if not ({i1, i2} & sk._dim_entities(dm))]
    sketch.cons = [con for con in sketch.cons
                   if not any(isinstance(v, list) and len(v) == 2 and v in corner_refs for v in con.values())]
    sketch.entities[i1], sketch.entities[i2] = new1, new2
    index = sketch.add(line, auto=False)
    for con in ({"kind": "coincident", "a": [i1, n1], "b": [index, "p1"]},
                {"kind": "coincident", "a": [i2, n2], "b": [index, "p2"]}):
        _add_constraint(sketch, con)
    return index


# -- corners (Fillet / Chamfer picks) ----------------------------------------------------

MAX_CORNERS = 100       # corners one Fillet / Chamfer rounds at once


def corners(sketch):
    """Every corner a sketch Fillet / Chamfer can take: where exactly two
    line ends meet at an angle, and each rectangle's four corners. A list
    of (point, shape): `shape` is the same for the corners of one chain of
    lines (joined end to end) or one rectangle, for the Shape mode."""
    ends = []           # (point, line index)
    for i, e in enumerate(sketch.entities):
        if e["kind"] == "line" and not e.get("construction"):
            ends += [(tuple(e["p1"]), i), (tuple(e["p2"]), i)]
    parent = {}

    def root(k):
        parent.setdefault(k, k)
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    found = []
    used = [False] * len(ends)
    for a, (p, i) in enumerate(ends):
        root(i)
        if used[a]:
            continue
        here = [b for b in range(len(ends)) if math.dist(p, ends[b][0]) <= _JOIN]
        for b in here:
            used[b] = True
            parent[root(ends[b][1])] = root(i)
        lines = {ends[b][1] for b in here}
        if len(here) != 2 or len(lines) != 2:
            continue
        j = ends[here[1]][1]
        e1, e2 = sketch.entities[i], sketch.entities[j]
        d1 = (e1["p2"][0] - e1["p1"][0], e1["p2"][1] - e1["p1"][1])
        d2 = (e2["p2"][0] - e2["p1"][0], e2["p2"][1] - e2["p1"][1])
        if abs(d1[0] * d2[1] - d1[1] * d2[0]) <= 1e-9 * math.hypot(*d1) * math.hypot(*d2):
            continue            # in line: no corner
        found.append((p, i))
    result = [(p, ("lines", root(i))) for p, i in found]
    for i, e in enumerate(sketch.entities):
        if e["kind"] == "rect" and not e.get("construction"):
            (u0, v0), (u1, v1) = e["p1"], e["p2"]
            result += [((u, v), ("rect", i)) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
    return result


def _entity_shape(sketch, found, index):
    """The corner shape (corners()' second item) shape `index` belongs to,
    or None (a circle, a lone line)."""
    e = sketch.entities[index]
    if e["kind"] == "rect":
        return ("rect", index)
    if e["kind"] != "line":
        return None
    # A line: its shape is that of a corner at one of its ends.
    return next((sh for p, sh in found
                 if min(math.dist(p, e["p1"]), math.dist(p, e["p2"])) <= _JOIN), None)


def corner_group(sketch, point, reach, mode="auto"):
    """The corners (points) one tap at `point` takes: "corner" the
    nearest within `reach`; "shape" all of the tapped corner's or line's
    shape; "all" every corner of the sketch; "auto" (what the pointer is
    on decides) the corner when one is near, else the whole shape of the
    line under the pointer."""
    found = corners(sketch)
    if mode == "all":
        return [p for p, _shape in found]
    if mode not in ("corner", "shape", "auto"):
        raise ValueError(f"unknown corner mode {mode!r}")
    near = sorted((math.dist(point, p), k) for k, (p, _shape) in enumerate(found) if math.dist(point, p) <= reach)
    if mode == "corner" or (mode == "auto" and near):
        return [found[near[0][1]][0]] if near else []
    if near:
        shape = found[near[0][1]][1]
    else:
        hit = sketch.nearest_entity(point, reach)
        shape = None if hit is None else _entity_shape(sketch, found, hit[0])
        if shape is None:
            return []
    return [p for p, sh in found if sh == shape]


def corners_in_box(sketch, start, end):
    """The corners a box dragged from `start` to `end` takes, as a
    selection box does: left to right (a window) the corners inside it;
    right to left (crossing) those too, and every corner of each shape it
    touches."""
    lo = (min(start[0], end[0]), min(start[1], end[1]))
    hi = (max(start[0], end[0]), max(start[1], end[1]))
    found = corners(sketch)
    out = [p for p, _sh in found if lo[0] <= p[0] <= hi[0] and lo[1] <= p[1] <= hi[1]]
    if end[0] < start[0]:
        shapes = {_entity_shape(sketch, found, i) for i in sk.entities_in_box(sketch, start, end)}
        out += [p for p, sh in found if sh in shapes and p not in out]
    return out


def round_corners(sketch, points, size, kind):
    """Fillet (kind "fillet", size = radius) or chamfer ("chamfer", size
    = distance) every corner at `points`, all or none: a copy of the
    sketch is changed, and returned; ValueError naming the corner that
    can't be done."""
    if kind not in ("fillet", "chamfer"):
        raise ValueError(f"unknown corner tool {kind!r}")
    if not points:
        raise ValueError("Tap at least one corner.")
    if len(points) > MAX_CORNERS:
        raise ValueError(f"At most {MAX_CORNERS} corners at a time.")
    data = sketch.to_dict()
    out = sk.Sketch(data["plane"], data["entities"], data["dims"], data["cons"])
    # The corners are exact points: a reach just over the join tolerance
    # finds each one and never its neighbour.
    reach = 2 * _JOIN
    for n, point in enumerate(points, 1):
        try:
            if kind == "fillet":
                fillet(out, point, size, reach)
            else:
                chamfer(out, point, size, reach)
        except ValueError as exc:
            text = str(exc).rstrip(".")
            if text.startswith("Tap a corner"):
                text = "it is no longer a corner"
            raise ValueError(f"Corner {n}: {text[0].lower() + text[1:]}.") from exc
    return out


# -- project ------------------------------------------------------------------------------

_PROJECT_TOL = 1e-3          # mm: a projected curve this close to a line / circle is one
_PROJECT_SPLINE_POINTS = 24  # fit points of a projected curve that is neither


def project_curves(plane, polylines):
    """World polylines (the part's edges, other sketches' shapes) seen
    straight onto the sketch plane: (u, v) polylines. One that projects to
    a point (an edge along the normal) is left out."""
    out = []
    for line in polylines:
        pts = [sk.to_plane(plane, p) for p in line]
        if len(pts) >= 2 and max(math.dist(pts[0], p) for p in pts) > sk.TOLERANCE * 10:
            # Cut at corners: a rectangle's sides can be taken one by one;
            # a tap inside takes them all (projected_loops joins them).
            out += [run for run in split_corners(pts) if len(run) >= 2]
    return out


def nearest_projected(curves, point, reach):
    """The index of the projected curve nearest `point` within `reach`, or
    None."""
    best, best_d = None, reach
    for i, pts in enumerate(curves):
        d = min(sk._segment_distance(point, pts[k], pts[k + 1]) for k in range(len(pts) - 1))
        if d <= best_d:
            best, best_d = i, d
    return best


def curve_entity(pts):
    """A projected curve as a sketch entity: a line when it is straight, a
    circle or an arc when it is round (an edge seen square on), else a
    spline through points along it (a circle seen at a slant, an
    ellipse)."""
    pts = [(float(p[0]), float(p[1])) for p in pts]
    a, b = pts[0], pts[-1]
    closed = math.dist(a, b) <= sk.TOLERANCE * 10
    if not closed and max(sk._segment_distance(p, a, b) for p in pts) <= _PROJECT_TOL:
        return {"kind": "line", "p1": list(a), "p2": list(b)}
    m = pts[len(pts) // 2]
    third = pts[len(pts) // 3]
    centre = _circumcentre(a if not closed else pts[0], third, m)
    if centre is not None:
        r = math.dist(centre, pts[0])
        if 0.005 <= r <= 1e5 and all(abs(math.dist(centre, p) - r) <= _PROJECT_TOL for p in pts):
            if closed:
                return {"kind": "circle", "c": list(centre), "r": r}
            a0, a1, am = _angle(centre, a), _angle(centre, b), _angle(centre, m)
            if (am - a0) % 360.0 > (a1 - a0) % 360.0:
                a0, a1 = a1, a0          # it runs clockwise: kept the other way round
            return {"kind": "arc", "c": list(centre), "r": r, "a0": a0, "a1": a1}
    ring = pts[:-1] if closed else pts
    count = min(_PROJECT_SPLINE_POINTS, len(ring))
    step = (len(ring) - (0 if closed else 1)) / max(count - (0 if closed else 1), 1)
    fit = [ring[min(int(round(k * step)), len(ring) - 1)] for k in range(count)]
    if not closed:
        fit[-1] = ring[-1]
    kept = [fit[0]]
    for p in fit[1:]:
        if math.dist(p, kept[-1]) > sk.TOLERANCE * 10:
            kept.append(p)
    if closed and len(kept) >= 3 and math.dist(kept[0], kept[-1]) <= sk.TOLERANCE * 10:
        kept.pop()
    entity = {"kind": "spline", "pts": [list(p) for p in kept]}
    if closed and len(kept) >= 3:
        entity["closed"] = True
    sk.check_entity(entity)
    return entity


def _circumcentre(a, b, m):
    d = 2 * (a[0] * (b[1] - m[1]) + b[0] * (m[1] - a[1]) + m[0] * (a[1] - b[1]))
    if abs(d) < 1e-12:
        return None
    sa, sb, sm = a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, m[0] ** 2 + m[1] ** 2
    return ((sa * (b[1] - m[1]) + sb * (m[1] - a[1]) + sm * (a[1] - b[1])) / d,
            (sa * (m[0] - b[0]) + sb * (a[0] - m[0]) + sm * (b[0] - a[0])) / d)


_CORNER_DEGREES = 35.0       # a turn this sharp between two pieces is a corner


def split_corners(pts):
    """A projected polyline cut at its corners (a rectangle's outline into
    its four sides): runs of points; one run when it has none. The
    kernel's edges never turn this sharply between two samples."""
    pts = [(float(p[0]), float(p[1])) for p in pts]
    closed = len(pts) > 3 and math.dist(pts[0], pts[-1]) <= sk.TOLERANCE * 10
    corners = []
    for k in range(1, len(pts) - 1):
        a, b, c = pts[k - 1], pts[k], pts[k + 1]
        u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        nu, nv = math.hypot(*u), math.hypot(*v)
        if nu < 1e-12 or nv < 1e-12:
            continue
        cos = max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (nu * nv)))
        if math.degrees(math.acos(cos)) > _CORNER_DEGREES:
            corners.append(k)
    if closed and len(pts) > 3:
        a, b, c = pts[-2], pts[0], pts[1]
        u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        nu, nv = math.hypot(*u), math.hypot(*v)
        if nu > 1e-12 and nv > 1e-12 and math.degrees(
                math.acos(max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (nu * nv))))) > _CORNER_DEGREES:
            corners.insert(0, 0)
    if not corners:
        return [pts]
    if closed and corners[0] == 0:
        # Start at a corner, so the first run doesn't wrap round.
        return [pts[a:b + 1] for a, b in zip(corners, corners[1:] + [len(pts) - 1])]
    cuts = [0] + corners + [len(pts) - 1]
    return [pts[a:b + 1] for a, b in zip(cuts, cuts[1:]) if b > a]


def projected_loops(curves):
    """The projected curves that close up end to end (a face's outline, a
    sketch's rectangle, a circle on its own): lists of curve indices."""
    def key(p):
        return (round(p[0] / (sk.TOLERANCE * 10)), round(p[1] / (sk.TOLERANCE * 10)))

    loops = []
    by_end = {}
    for i, pts in enumerate(curves):
        if key(pts[0]) == key(pts[-1]):
            loops.append([i])            # closed on its own
            continue
        for end in (pts[0], pts[-1]):
            by_end.setdefault(key(end), []).append(i)
    used = set()
    for start, pts in enumerate(curves):
        if start in used or key(pts[0]) == key(pts[-1]):
            continue
        loop, seen, here = [start], {start}, key(pts[-1])
        while here != key(pts[0]):
            nxt = [j for j in by_end.get(here, []) if j not in seen]
            if len(nxt) != 1:
                break
            j = nxt[0]
            loop.append(j)
            seen.add(j)
            ends = (key(curves[j][0]), key(curves[j][-1]))
            here = ends[1] if ends[0] == here else ends[0]
        if here == key(pts[0]) and len(loop) >= 2:
            loops.append(loop)
            used |= seen
    return loops


def _loop_ring(curves, loop):
    """A loop's curves as one polygon (each curve turned to follow on)."""
    ring = list(curves[loop[0]])
    for j in loop[1:]:
        pts = list(curves[j])
        if math.dist(pts[-1], ring[-1]) < math.dist(pts[0], ring[-1]):
            pts.reverse()
        ring += pts[1:]
    return ring


def pick_projected(curves, point, reach, loops=None):
    """What a Project tap takes: the curve nearest it (within `reach`),
    else the smallest closed loop around it (a whole rectangle, a face's
    outline): a list of curve indices, or []."""
    index = nearest_projected(curves, point, reach)
    if index is not None:
        return [index]
    best, best_area = [], None
    for loop in projected_loops(curves) if loops is None else loops:
        ring = _loop_ring(curves, loop)
        if len(ring) >= 3 and sk._inside(point, ring):
            area = sk._area_of(ring)
            if best_area is None or area < best_area:
                best, best_area = loop, area
    return list(best)


def project(sketch, pts):
    """Add the projected curve `pts` to the sketch (cut at its corners: a
    rectangle's outline as its four sides), each piece held where it is
    (a Fix constraint, as projected geometry is in CAD programs); the
    first new index."""
    first = None
    for run in split_corners(pts):
        if len(run) < 2 or max(math.dist(run[0], q) for q in run) <= sk.TOLERANCE * 10:
            continue
        index = sketch.add(curve_entity(run), auto=False)
        _add_constraint(sketch, {"kind": "fix", "entity": index, "at": cs.entity_params(sketch.entities[index])})
        first = index if first is None else first
    if first is None:
        raise ValueError("Nothing to project there.")
    return first

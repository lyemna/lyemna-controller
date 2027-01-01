# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A machine profile as simple 3D parts (no Qt, no VTK): boxes and
cylinders at the machine's size, each moved by the axes it rides on, so
the wizard (and later the main 3D view) draws the machine described and
moves it like the real one.

Parts are placed in machine coordinates with every axis at 0, and a part
moves by `value x vector` for each axis it follows: a moving gantry
follows +Y, a table under a fixed gantry follows -Y (the table moves,
the tool stays). The frame is sized from the travel, so a 2500 mm router
looks long and a bench mill small. Roles say what a part is (frame,
moving, table, tool, motor, switch); the widget colours them from the
theme."""

from dataclasses import dataclass, field

from . import profile as prof


@dataclass
class Part:
    name: str
    kind: str                     # "box", "cylinder" or "outline" (the travel box, edges only)
    size: tuple                   # box / outline: (sx, sy, sz); cylinder: (radius, height)
    center: tuple                 # at every axis 0
    role: str                     # frame | moving | table | tool | motor | switch | travel | stock
    follows: dict = field(default_factory=dict)    # axis letter -> (dx, dy, dz) per unit
    axis: str = "z"               # a cylinder's axis: "x", "y" or "z"
    joint: int = -1               # the joint a motor or switch belongs to
    letter: str = ""              # the axis a motor / switch / travel edge is about


def _travel(profile, letter, default=(0.0, 100.0)):
    axis = prof.axis(profile, letter)
    return (axis["min"], axis["max"]) if axis else default


def _mid(lo, hi):
    return (lo + hi) / 2.0


def parts(profile):
    """[Part] of the machine in `profile`."""
    k = 1.0 if profile["units"] == "mm" else 1 / 25.4     # sizes below in mm
    builder = {
        "router_moving_gantry": _moving_gantry,
        "plasma": _moving_gantry,
        "router_fixed_gantry": _fixed_gantry,
        "mill": _mill,
        "lathe": _lathe,
    }[profile["type"]]
    out = builder(profile, k)
    travel = next((p for p in out if p.role == "travel"), None)
    out += _switches(profile, k, travel.follows if travel else {})
    return out


def _motors_and_switches_xyz(profile, k, places):
    """Motor boxes at `places[letter][motor index]` (a centre), with the
    follows of the part they sit on."""
    out = []
    for joint, axis, m in prof.joints(profile):
        spot = places.get(axis["letter"])
        if not spot or m >= len(spot):
            continue
        center, follows = spot[m]
        out.append(Part(f"motor {prof.joint_name(axis, m)}", "box", (70 * k, 70 * k, 70 * k), center,
                        "motor", follows, joint=joint, letter=axis["letter"]))
    return out


def _travel_box(profile, follows=None, offset=(0.0, 0.0, 0.0)):
    x, y, z = (_travel(profile, c) for c in "XYZ")
    return Part("travel", "outline", (x[1] - x[0], y[1] - y[0], z[1] - z[0]),
                (_mid(*x) + offset[0], _mid(*y) + offset[1], _mid(*z) + offset[2]), "travel", follows or {})


def _spindle(profile, k, follows, x=0.0, y=0.0, torch=False):
    """The spindle (or torch) with its tool, the tool tip at Z 0."""
    radius = (22 if torch else 40) * k
    body_h = (160 if torch else 200) * k
    tool_h = 40 * k
    return [
        Part("spindle", "cylinder", (radius, body_h), (x, y, tool_h + body_h / 2), "moving", follows),
        Part("tool", "cylinder", ((2.5 if torch else 3.0) * k, tool_h), (x, y, tool_h / 2), "tool", follows),
    ]


def _moving_gantry(profile, k):
    x, y, z = (_travel(profile, c) for c in "XYZ")
    plasma = profile["type"] == "plasma"
    lx, ly = x[1] - x[0], y[1] - y[0]
    table_top = z[0] - 10 * k
    side = 90 * k                                      # rails just outside the X travel
    rail_x = (x[0] - side, x[1] + side)
    beam_z = z[1] + 320 * k
    fy = {"Y": (0.0, 1.0, 0.0)}
    fxy = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0)}
    fxyz = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
    out = [
        Part("bed", "box", (lx + 2 * side + 120 * k, ly + 300 * k, 60 * k),
             (_mid(*x), _mid(*y), table_top - 50 * k), "frame"),
        Part("table", "box", (lx + 60 * k, ly + 120 * k, 20 * k), (_mid(*x), _mid(*y), table_top - 10 * k),
             "table"),
    ]
    if plasma:
        for n in range(int(min(60, ly // (100 * k))) + 1):
            out.append(Part(f"slat {n}", "box", (lx + 40 * k, 4 * k, 50 * k),
                            (_mid(*x), y[0] + n * 100 * k, table_top + 25 * k), "stock"))
    for n, rx in enumerate(rail_x):
        out.append(Part(f"rail {n + 1}", "box", (40 * k, ly + 260 * k, 40 * k),
                        (rx, _mid(*y), table_top + 20 * k), "frame"))
        out.append(Part(f"leg {n + 1}", "box", (60 * k, 140 * k, beam_z - table_top),
                        (rx, 0.0, _mid(table_top, beam_z)), "moving", fy))
    out.append(Part("beam", "box", (lx + 2 * side + 60 * k, 110 * k, 140 * k), (_mid(*x), 0.0, beam_z),
                    "moving", fy))
    out.append(Part("carriage", "box", (160 * k, 70 * k, 260 * k), (0.0, -110 * k, beam_z - 40 * k),
                    "moving", fxy))
    out += _spindle(profile, k, fxyz, y=-110 * k, torch=plasma)
    gantry_motors = [((rx, 0.0, table_top + 90 * k), fy) for rx in rail_x]
    out += _motors_and_switches_xyz(profile, k, {
        "Y": gantry_motors,
        "X": [((rail_x[1] + 70 * k, 0.0, beam_z), fy)],
        "Z": [((0.0, -110 * k, beam_z + 130 * k), fxy)],
    })
    out.append(_travel_box(profile))
    return out


def _fixed_gantry(profile, k):
    x, y, z = (_travel(profile, c) for c in "XYZ")
    lx, ly = x[1] - x[0], y[1] - y[0]
    table_top = z[0] - 10 * k
    side = 90 * k
    beam_z = z[1] + 320 * k
    ty = {"Y": (0.0, -1.0, 0.0)}             # the table moves under the tool
    fx = {"X": (1.0, 0.0, 0.0)}
    fxz = {"X": (1.0, 0.0, 0.0), "Z": (0.0, 0.0, 1.0)}
    out = [
        Part("base", "box", (lx + 2 * side + 120 * k, 2 * ly + 200 * k, 80 * k),
             (_mid(*x), 0.0, table_top - 100 * k), "frame"),
        Part("table", "box", (lx + 60 * k, ly + 120 * k, 40 * k), (_mid(*x), _mid(*y), table_top - 20 * k),
             "table", ty),
    ]
    for n, gx in enumerate((x[0] - side, x[1] + side)):
        out.append(Part(f"upright {n + 1}", "box", (70 * k, 160 * k, beam_z - table_top + 100 * k),
                        (gx, 140 * k, _mid(table_top - 100 * k, beam_z)), "frame"))
    out.append(Part("beam", "box", (lx + 2 * side + 70 * k, 110 * k, 140 * k), (_mid(*x), 140 * k, beam_z),
                    "frame"))
    out.append(Part("carriage", "box", (160 * k, 70 * k, 260 * k), (0.0, 50 * k, beam_z - 40 * k), "moving", fx))
    out += _spindle(profile, k, fxz)
    out += _motors_and_switches_xyz(profile, k, {
        "Y": [((_mid(*x), y[0] - 100 * k, table_top - 60 * k), {})],
        "X": [((x[1] + side + 70 * k, 140 * k, beam_z), {})],
        "Z": [((0.0, 50 * k, beam_z + 130 * k), fx)],
    })
    out.append(_travel_box(profile, ty))
    return out


def _mill(profile, k):
    x, y, z = (_travel(profile, c) for c in "XYZ")
    lx, ly = x[1] - x[0], y[1] - y[0]
    table_top = z[0] - 10 * k
    txy = {"X": (-1.0, 0.0, 0.0), "Y": (0.0, -1.0, 0.0)}
    sy = {"Y": (0.0, -1.0, 0.0)}
    fz = {"Z": (0.0, 0.0, 1.0)}
    column_y = ly / 2 + 260 * k
    out = [
        Part("base", "box", (lx + 300 * k, ly + 700 * k, 120 * k), (0.0, 120 * k, table_top - 260 * k), "frame"),
        Part("saddle", "box", (360 * k, ly + 160 * k, 90 * k), (0.0, 0.0, table_top - 150 * k),
             "moving", sy),
        Part("table", "box", (lx + 200 * k, max(ly * 0.6, 150 * k), 50 * k),
             (_mid(*x), _mid(*y), table_top - 25 * k), "table", txy),
        Part("column", "box", (320 * k, 260 * k, z[1] - table_top + 700 * k),
             (0.0, column_y, _mid(table_top - 200 * k, z[1] + 500 * k)), "frame"),
        Part("head", "box", (220 * k, column_y - 60 * k, 300 * k), (0.0, column_y / 2 - 30 * k, 400 * k),
             "moving", fz),
    ]
    out += _spindle(profile, k, fz)
    out += _motors_and_switches_xyz(profile, k, {
        "X": [((x[1] + lx / 2 + 140 * k, _mid(*y), table_top - 25 * k), txy)],
        "Y": [((0.0, -(ly / 2 + 140 * k), table_top - 150 * k), sy)],
        "Z": [((0.0, column_y, z[1] + 560 * k), {})],
    })
    out.append(_travel_box(profile, txy))
    return out


def _lathe(profile, k):
    """Lathe: the spindle axis is Z (world x here, the chuck at Z max),
    X across it (world y, toward the operator negative)."""
    x, z = _travel(profile, "X"), _travel(profile, "Z")
    lz = z[1] - z[0]
    fz = {"Z": (1.0, 0.0, 0.0)}
    fxz = {"Z": (1.0, 0.0, 0.0), "X": (0.0, 1.0, 0.0)}
    radius = max(15 * k, min(max(abs(x[0]), abs(x[1])), 200 * k) * 0.3)
    bed_lo, bed_hi = z[0] - 260 * k, z[1] + 440 * k
    out = [
        Part("bed", "box", (bed_hi - bed_lo, 300 * k, 120 * k), (_mid(bed_lo, bed_hi), 60 * k, -260 * k), "frame"),
        Part("headstock", "box", (260 * k, 300 * k, 380 * k), (z[1] + 300 * k, 60 * k, -10 * k), "frame"),
        Part("chuck", "cylinder", (radius + 60 * k, 90 * k), (z[1] + 125 * k, 0.0, 0.0), "moving", axis="x"),
        Part("part", "cylinder", (radius, lz * 0.6), (z[1] + 80 * k - lz * 0.3, 0.0, 0.0), "stock", axis="x"),
        Part("tailstock", "box", (160 * k, 200 * k, 260 * k), (bed_lo + 90 * k, 60 * k, -70 * k), "frame"),
        Part("carriage", "box", (220 * k, 320 * k, 60 * k), (0.0, 60 * k, -170 * k), "moving", fz),
        Part("cross slide", "box", (160 * k, 180 * k, 60 * k), (0.0, -radius - 120 * k, -110 * k),
             "moving", fxz),
        Part("turret", "box", (110 * k, 110 * k, 110 * k), (0.0, -radius - 120 * k, -30 * k), "moving", fxz),
        Part("tool", "box", (16 * k, 90 * k, 16 * k), (0.0, -radius - 20 * k, 0.0), "tool", fxz),
    ]
    out += _motors_and_switches_xyz(profile, k, {
        "Z": [((z[0] - 120 * k, 160 * k, -260 * k), {})],
        "X": [((0.0, -radius - 260 * k, -110 * k), fz)],
    })
    out.append(Part("travel", "outline", (lz, x[1] - x[0], 1 * k), (_mid(*z), _mid(*x), 0.0), "travel"))
    return out


def _switches(profile, k, follows):
    """A small marker where each home switch is, on an edge of the travel
    box (which it moves with: a table's switches ride with the table)."""
    out = []
    lathe = prof.is_lathe(profile)
    x, y, z = (_travel(profile, c) for c in "XYZ")
    for joint, axis, m in prof.joints(profile):
        motor = axis["motors"][m]
        if motor["limit"] == "none" and not motor["home_input"]["pin"]:
            continue
        letter = axis["letter"]
        if letter not in "XYZ":
            continue
        at = axis["home"]["switch_position"]
        if lathe:
            center = (at, x[0], 0.0) if letter == "Z" else (z[1], at, 0.0)
        else:
            side = x[0] if m == 0 else x[1]          # a gantry's two Y switches, one each side
            center = {"X": (at, y[0], z[0]), "Y": (side, at, z[0]), "Z": (x[0], y[0], at)}[letter]
        out.append(Part(f"switch {prof.joint_name(axis, m)}", "box", (28 * k, 28 * k, 28 * k), center, "switch",
                        dict(follows), joint=joint, letter=letter))
    return out


def tool_position(profile, values):
    """The tool tip in world coordinates at axis `values` ({letter: v}),
    for a marker or the camera."""
    if prof.is_lathe(profile):
        return (values.get("Z", 0.0), values.get("X", 0.0), 0.0)
    if profile["type"] == "router_fixed_gantry":
        return (values.get("X", 0.0), 0.0, values.get("Z", 0.0))
    if profile["type"] == "mill":
        return (0.0, 0.0, values.get("Z", 0.0))
    return (values.get("X", 0.0), values.get("Y", 0.0), values.get("Z", 0.0))


def offset(part, values):
    """How far `part` is moved at axis `values` ({letter: value})."""
    dx = dy = dz = 0.0
    for letter, (vx, vy, vz) in part.follows.items():
        v = values.get(letter, 0.0)
        dx += v * vx
        dy += v * vy
        dz += v * vz
    return dx, dy, dz


def bounds(part_list, values=None):
    """(xmin, xmax, ymin, ymax, zmin, zmax) of the parts, for the camera."""
    lo, hi = [float("inf")] * 3, [float("-inf")] * 3
    for p in part_list:
        if p.kind == "cylinder":
            r, h = p.size
            half = {"x": (h / 2, r, r), "y": (r, h / 2, r), "z": (r, r, h / 2)}[p.axis]
        else:
            half = tuple(s / 2 for s in p.size)
        off = offset(p, values or {})
        for i in range(3):
            lo[i] = min(lo[i], p.center[i] + off[i] - half[i])
            hi[i] = max(hi[i], p.center[i] + off[i] + half[i])
    return lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]

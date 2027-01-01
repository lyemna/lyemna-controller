# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A Program as LinuxCNC G-code.

Only plain words: G0, G1, G4, G17, G21, G40, G43, G49, G64, G80, G90, G94,
M3, M5, M6, M30, T, S, F. Coordinates are relative to the work zero chosen
on the Stock & Zero step: the operator sets it (G54) on the machine
before running, as with any program.

Tool changes go through the machine's M6 (the ATC routine, or a manual
change), then G43 picks up the new tool's length.

Comments carry only the part name and settings, cleaned to letters,
digits and a few marks: a name from a file can't close a comment or
inject a word.
"""

import re
from datetime import datetime

import numpy as np

_SAFE_COMMENT = re.compile(r"[^A-Za-z0-9 _.,:+\-/=×]")
_SPIN_UP_SECONDS = 3
_ZERO_X = ("left", "centre", "right")
_ZERO_Y = ("front", "centre", "back")


def comment(text):
    clean = _SAFE_COMMENT.sub(" ", str(text)).replace("×", "x")
    return "(" + " ".join(clean.split())[:200] + ")"


def _fmt(value):
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def zero_label(setup):
    x, y = setup.zero_xy
    if (x, y) == (1, 1):
        where = "centre"
    elif x == 1:
        where = f"{_ZERO_Y[y]} edge centre"
    elif y == 1:
        where = f"{_ZERO_X[x]} edge centre"
    else:
        where = f"{_ZERO_Y[y]} {_ZERO_X[x]} corner"
    z = "top of the stock" if setup.zero_z == "top" else "machine bed"
    return f"XY {where} of the stock, Z {z}"


def write(program, material_name=""):
    """The G-code text (ASCII, newline-terminated)."""
    setup = program.setup
    zero = setup.zero_point()
    w, d, h = program.stock_size
    out = [
        comment(f"ncCam: {program.name}"),
        comment(f"Made {datetime.now():%Y-%m-%d %H:%M}"),
        comment(f"Stock {_fmt(w)} x {_fmt(d)} x {_fmt(h)} mm {material_name}"),
        comment(f"Zero: {zero_label(setup)}"),
    ]
    for tool in program.tools():
        out.append(comment(f"T{tool.number} {tool.name} D{_fmt(tool.diameter)}"))
    out.append("G21 G90 G94 G17 G40 G49 G80")
    out.append("G64 P0.02")

    state = {"x": None, "y": None, "z": None, "f": None, "g": None}

    def move(rapid, p, feed=None):
        x, y, z = (float(v) for v in (p - zero))
        words = []
        g = "G0" if rapid else "G1"
        for axis, value in (("x", x), ("y", y), ("z", z)):
            text = _fmt(value)
            if state[axis] != text:
                words.append(f"{axis.upper()}{text}")
                state[axis] = text
        if not words:
            return
        if g != state["g"]:
            words.insert(0, g)
            state["g"] = g
        if not rapid and feed is not None:
            f = _fmt(round(feed))
            if f != state["f"]:
                words.append(f"F{f}")
                state["f"] = f
        out.append(" ".join(words))

    current_tool = None
    clearance = None
    for path in program.paths:
        tool, cut = path.tool, path.cutting
        out.append(comment(f"{path.title} - T{tool.number} {tool.name}"))
        first = path.segments[0].points[0]
        clearance = float(first[2])
        if tool.number != current_tool:
            out.append("M5")
            out.append(f"T{tool.number} M6")
            out.append(f"G43 H{tool.number}")
            current_tool = tool.number
            state.update(x=None, y=None, z=None, g=None, f=None)
        out.append(f"S{cut.rpm} M3")
        out.append(f"G4 P{_SPIN_UP_SECONDS}")
        # Up first, then across: the path starts at the clearance height.
        out.append(f"G0 Z{_fmt(clearance - zero[2])}")
        state.update(z=_fmt(clearance - zero[2]), g="G0")
        move(True, first)
        for seg in path.segments:
            # Each segment starts where the last one ended.
            for p in seg.points[1:]:
                move(seg.rapid, p, seg.feed)
    if clearance is not None:
        out.append(f"G0 Z{_fmt(clearance - zero[2])}")
    out += ["M5", "M30", ""]
    return "\n".join(out)

def extents(program):
    """((xmin, xmax), (ymin, ymax), (zmin, zmax)) of every move, in work
    coordinates."""
    zero = program.setup.zero_point()
    pts = np.vstack([s.points for p in program.paths for s in p.segments]) - zero
    return tuple((float(pts[:, i].min()), float(pts[:, i].max())) for i in range(3))

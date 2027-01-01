# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Simulate any G-code program on a block of stock (ncCam's "Simulate a
G-code program"), before it runs on the machine.

The program is read by the same interpreter as the machine's 3D view
(widgets/gcode_interp.parse_gcode_points: points in program coordinates,
with their line, move type and feed). This module adds what the
interpreter leaves out, which tool cuts each move (the preview parse blanks
the T words), and turns the moves into an ncCam planner.Program in the
stock frame, so the Preview step plays it, cuts the simulated stock and
checks it like a program ncCam made.

The stock is placed by the same Setup as ncCam's own programs: its size,
and where the program's zero is on it (9 points on the top or the bed).
fit_setup() guesses both from the toolpath.

No Qt here, so it can be tested.
"""

import math
import re
from dataclasses import dataclass, field

import numpy as np

from . import materials, simulate
from .gcode import zero_label
from .planner import Program, Segment, Setup, ToolPath

# A tool ncCam knows nothing about (not in the tool table, or no
# diameter): drawn as this flat end mill, and said so.
FALLBACK_DIAMETER = 3.0
# Feed when the program has no F word before a move (mm/min): only for
# the run time and the playback speed.
FALLBACK_FEED = 1000.0
# Feature colours (theme.NCCAM_FEATURE_COLORS keys), one per tool in turn.
_COLORS = ("pocket", "outline", "hole", "slope", "flatten", "through", "island")
MAX_MOVES = 5_000_000           # points; more is refused, not slowly eaten
_FIT_STEP = 0.5                 # mm the fitted stock size is rounded up to
_TOLERANCE = 0.01               # mm

# Comments: (...) and ; to the end of the line. Tool words with a plain
# number only: a T#<param> can't be known without running the program.
_COMMENT = re.compile(r"\([^)]*\)?|;.*")
_T_WORD = re.compile(r"(?<![A-Z])T\s*(\d+)(?![.\d])", re.I)
_M6 = re.compile(r"(?<![A-Z])M\s*0*6(?![.\d])", re.I)
_M61 = re.compile(r"(?<![A-Z])M\s*0*61(?![.\d])[^Q]*Q\s*(\d+)", re.I)


def active_tools(text, initial=None):
    """{line number (1-based): tool in the spindle while that line runs},
    for every line. `initial`: the tool in the spindle before the program
    (None when unknown). T selects a tool, M6 puts it in the spindle (a
    move on the M6 line runs after the change), M61 Q sets it directly."""
    out = {}
    selected, active = None, initial
    for number, raw in enumerate(text.splitlines(), start=1):
        code = _COMMENT.sub(" ", raw)
        match = _T_WORD.search(code)
        if match:
            selected = int(match.group(1))
        if _M6.search(code) and selected is not None:
            active = selected
        match = _M61.search(code)
        if match:
            active = int(match.group(1))
        out[number] = active
    return out


@dataclass
class Moves:
    """A parsed program, in program coordinates (mm)."""
    points: np.ndarray          # (N, 3)
    rapid: np.ndarray           # (N,) bool: G0
    feeds: np.ndarray           # (N,) mm/min
    tools: list                 # (N,) tool number in the spindle, or None
    lines: np.ndarray           # (N,) source line

    def __len__(self):
        return len(self.points)


def moves_from_parse(parsed, text, initial_tool=None):
    """Moves from gcode_interp.parse_gcode_points' result and the file's
    text (for the tools). Raises ValueError for a program with no move or
    too many."""
    points, line_numbers, move_types, _workspaces, feed_rates = parsed
    if not points:
        raise ValueError("No moves in this program.")
    if len(points) > MAX_MOVES:
        raise ValueError(f"This program has {len(points):,} moves; ncCam simulates up to {MAX_MOVES:,}.")
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    if not np.isfinite(pts).all():
        raise ValueError("The program has a move to an invalid position.")
    tool_at = active_tools(text, initial_tool)
    lines = np.asarray(line_numbers, dtype=int)
    return Moves(
        points=pts,
        rapid=np.array([t == "rapid" for t in move_types], dtype=bool),
        feeds=np.asarray(feed_rates, dtype=float),
        tools=[tool_at.get(int(n), initial_tool) for n in lines],
        lines=lines,
    )


def resolve_tools(moves, cam_tools):
    """({number: CamTool} for every tool the program uses, notes). A tool
    missing from `cam_tools` (the tool table, as CamTools) is drawn as a
    FALLBACK_DIAMETER flat end mill."""
    by_number = {t.number: t for t in cam_tools}
    used, notes, missing = {}, [], []
    for number in dict.fromkeys(moves.tools):
        key = 0 if number is None else number
        if key in by_number:
            used[key] = by_number[key]
            continue
        used[key] = materials.CamTool(key, "unknown", FALLBACK_DIAMETER)
        missing.append(key)
    if 0 in missing:
        notes.append((False, "Moves before the first tool change are drawn with a "
                             f"{FALLBACK_DIAMETER:g} mm end mill (no tool in the spindle)."))
    others = [n for n in missing if n != 0]
    if others:
        names = ", ".join(f"T{n}" for n in others)
        notes.append((False, f"{names}: not in the tool table or no diameter; drawn as a "
                             f"{FALLBACK_DIAMETER:g} mm end mill."))
    return used, notes


def _cut_reach(moves, tools):
    """Cut points (program frame) and each one's tool radius."""
    cut = ~moves.rapid
    radius = np.array([tools[0 if n is None else n].radius for n in moves.tools])
    return moves.points[cut], radius[cut]


def _fit_axis(lo, hi, radius):
    """(zero choice 0/1/2, size) for one axis: the smallest stock that holds
    the tool centres [lo, hi] (and the tool's `radius` beyond them) with
    the zero on its low edge, centre or high edge.

    A centre up to one radius past the zero still counts as starting at
    the stock's edge: a cut along the edge (a cut-out, an engraving from
    the corner) has its centre there, and the stock doesn't start a
    radius before the zero the operator touched off."""
    slack = radius + _TOLERANCE
    sizes = (
        hi + radius if lo >= -slack else math.inf,              # zero on the low edge
        2 * max(-lo, hi) + 2 * radius,                          # zero in the centre
        -lo + radius if hi <= slack else math.inf,              # zero on the high edge
    )
    choice = min(range(3), key=lambda i: (sizes[i] - 1e-9 * (i == 0), i))
    return choice, max(1.0, math.ceil(sizes[choice] / _FIT_STEP - 1e-9) * _FIT_STEP)


def fit_setup(moves, tools, setup=None):
    """A Setup whose stock holds every cut of the program (with the tool's
    radius), and whose zero is where the program's zero falls on it: Z0 on
    top when the program cuts below zero, else on the bed."""
    setup = Setup(**vars(setup)) if setup is not None else Setup()
    pts, radius = _cut_reach(moves, tools)
    if not len(pts):
        pts, radius = moves.points, np.zeros(len(moves))
    r = float(radius.max()) if len(radius) else 0.0
    ix, width = _fit_axis(float(pts[:, 0].min()), float(pts[:, 0].max()), r)
    iy, depth = _fit_axis(float(pts[:, 1].min()), float(pts[:, 1].max()), r)
    zmin, zmax = float(pts[:, 2].min()), float(pts[:, 2].max())
    if zmin < -_TOLERANCE:
        setup.zero_z, height = "top", -zmin
    else:
        setup.zero_z, height = "bed", zmax
    height = max(1.0, math.ceil(height / _FIT_STEP - 1e-9) * _FIT_STEP)
    setup.zero_xy = (ix, iy)
    setup.stock_size = (width, depth, height)
    return setup


def build(moves, tools, setup, name):
    """The planner.Program of `moves` in the stock frame `setup` gives: one
    ToolPath per run of the same tool, its segments the runs of rapid or
    cutting moves (each starting where the last one ended)."""
    pts = moves.points + setup.zero_point()
    keys = [0 if n is None else n for n in moves.tools]
    feeds = np.where(moves.feeds > 0, moves.feeds, FALLBACK_FEED)
    paths = []
    colors = {}
    # Where the tool or the move kind changes.
    change = np.ones(len(pts), dtype=bool)
    change[1:] = (np.asarray(keys[1:]) != np.asarray(keys[:-1])) | (moves.rapid[1:] != moves.rapid[:-1])
    starts = np.flatnonzero(change)
    ends = np.append(starts[1:], len(pts))
    path = None
    for start, end in zip(starts, ends):
        key = keys[start]
        if path is None or path.tool.number != key:
            colors.setdefault(key, _COLORS[len(colors) % len(_COLORS)])
            tool = tools[key]
            path = ToolPath(f"T{key}", f"T{key} {tool.name}", colors[key], tool, None)
            paths.append(path)
        first = max(0, start - 1)   # from where the previous move ended
        seg = pts[first:end]
        if len(seg) < 2:
            continue
        path.segments.append(Segment(bool(moves.rapid[start]), seg, float(feeds[start:end].mean())))
    paths = [p for p in paths if p.segments]
    return Program(name, setup, tuple(setup.stock_size), np.zeros(3), paths)


@dataclass
class Checks:
    rapid_hits: list            # [(path title, (x, y, z))] in the stock frame
    below_bed: float            # mm the deepest cut goes under the stock
    outside: int                # cutting moves that pass outside the stock
    stock: simulate.Stock       # the stock once the program has run
    notes: list = field(default_factory=list)


def check(program):
    """Cut the whole program on a fresh stock: fast moves through the
    material, cuts under the stock (into the spoilboard), cuts outside it."""
    w, d, _h = program.stock_size
    stock = simulate.Stock(program.stock_size)
    hits, below, outside = [], 0.0, 0
    for path in program.paths:
        for seg in path.segments:
            if seg.rapid:
                hit = stock.rapid_hits(seg.points, path.tool)
                if hit is not None and len(hits) < 50:
                    hits.append((path.title, hit))
                continue
            stock.cut(seg.points, path.tool)
            p = seg.points[1:]
            below = max(below, float(-p[:, 2].min()))
            # A cutting move whose centre leaves the stock below its top:
            # often a stock too small or a zero in the wrong place.
            out = ((p[:, 0] < -_TOLERANCE) | (p[:, 0] > w + _TOLERANCE)
                   | (p[:, 1] < -_TOLERANCE) | (p[:, 1] > d + _TOLERANCE)) \
                & (p[:, 2] < program.stock_size[2] - _TOLERANCE)
            outside += int(out.sum())
    return Checks(hits, below, outside, stock)


def check_lines(program, checks, limits, interpreter=True):
    """[(level, text)] for the Preview step: level ok, info or warn."""
    setup = program.setup
    lines = []
    if checks.rapid_hits:
        title, _point = checks.rapid_hits[0]
        lines.append(("warn", f"{len(checks.rapid_hits)} fast moves go through the material "
                              f"(first with {title.split(' ')[0]})."))
    else:
        lines.append(("ok", "No fast moves through the material."))
    if checks.below_bed > 0.5:
        lines.append(("warn", f"The tool goes {checks.below_bed:.2f} mm under the stock, into the "
                              "spoilboard: check the stock thickness and Z zero."))
    elif checks.below_bed > _TOLERANCE:
        lines.append(("ok", f"The cut goes {checks.below_bed:.2f} mm into the spoilboard."))
    if checks.outside:
        lines.append(("info", "Some cuts go outside the stock: check its size and where the zero is."))
    travel = limits.travel
    if travel:
        span = [hi - lo for lo, hi in travel]
        pts = np.vstack([s.points for p in program.paths for s in p.segments])
        reach = pts.max(axis=0) - pts.min(axis=0)
        fits = all(reach[i] <= span[i] + _TOLERANCE for i in range(3))
        lines.append(("ok", "The program fits inside the machine's travel.") if fits else
                     ("warn", "The program moves further than the machine's travel."))
    unknown = []
    for tool in program.tools():
        cuts = [s.points[1:, 2] for p in program.paths if p.tool is tool for s in p.segments if not s.rapid]
        if not cuts:
            continue
        depth = setup.stock_size[2] - float(np.concatenate(cuts).min())
        if tool.cut_length is None:
            unknown.append(tool)
        elif depth > tool.cut_length + 1e-6:
            lines.append(("warn", f"T{tool.number} cuts {depth:.1f} mm deep, more than its "
                                  f"{tool.cut_length:g} mm cutting length."))
    if unknown:
        lines.append(("info", "Some tools have no cutting length (set their bit on the Tools page), "
                              "so their depth isn't checked."))
    for ok, text in checks.notes:
        lines.append(("ok" if ok else "info", text))
    lines.append(("info", f"Zero: {zero_label(setup)}. It must match the zero set on the machine."))
    if not interpreter:
        lines.append(("info", "No LinuxCNC interpreter on this computer: arcs (G2/G3) are drawn as "
                              "straight lines, and canned cycles and subroutines are not run."))
    return lines

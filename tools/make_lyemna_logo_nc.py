# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Make nc_files/lyemna_logo.nc: the Lyemna logo (the head, from
cnc_ui/icons/logo_01.png) and the "Lyemna" text (the paths of
nc_files/lyemna.nc), cut with two tools:

- T1 cuts the text, 2 mm deep (as lyemna.nc does);
- T2 engraves the logo's lines, 0.5 mm deep (a V-bit, single line).

The logo is a raster drawing, so its lines are traced: the dark strokes
are thinned to one-pixel centre lines (Zhang-Suen), walked into
polylines, smoothed (moving average: no pixel steps) and simplified
(Douglas-Peucker). Each stroke is engraved once, along its middle.

Run from the repo root:  python tools/make_lyemna_logo_nc.py [--out PATH]
Needs numpy and Pillow (already used by the app's tools)."""

import argparse
import re
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
LOGO_PNG = ROOT / "cnc_ui" / "icons" / "logo_01.png"
TEXT_NC = ROOT / "nc_files" / "lyemna.nc"
OUT = ROOT / "nc_files" / "lyemna_logo.nc"

HEIGHT = 30.0          # mm, the text's height
LOGO_HEIGHT = 60.0     # mm; the logo stands over the text, centred on it
GAP = 6.0              # mm between the text's top and the logo
SAFE_Z = 10.0
CLEAR_Z = 1.0          # rapid down to here, then feed
TEXT_DEPTH = -2.0
LOGO_DEPTH = -0.5
FEED = 300.0
PLUNGE_FEED = 100.0
SPINDLE_RPM = 18000
SPINDLE_WAIT = 5       # s; the drive has no at-speed signal
# Grey level below which a pixel is part of a stroke. The thin lines are
# 1-2 px of grey 70-130 with lighter anti-aliased steps, hence this high.
DARK = 175
MIN_PATH_PX = 12       # shorter traced paths are noise or thinning spurs
# A traced line follows the pixel grid in steps; it is smoothed with a
# moving average (window in pixels, applied SMOOTH_PASSES times, ends and
# closed loops kept), then simplified with a tolerance well under a pixel.
SMOOTH_WINDOW = 9
SMOOTH_PASSES = 2
SIMPLIFY_PX = 0.25     # Douglas-Peucker tolerance


# -- logo tracing -------------------------------------------------------------

def _thin(image):
    """Zhang-Suen thinning of a boolean image (numpy, vectorised)."""
    img = np.pad(image.astype(np.uint8), 1)
    while True:
        changed = False
        for step in (0, 1):
            p = img
            p2, p3, p4 = p[:-2, 1:-1], p[:-2, 2:], p[1:-1, 2:]
            p5, p6, p7 = p[2:, 2:], p[2:, 1:-1], p[2:, :-2]
            p8, p9 = p[1:-1, :-2], p[:-2, :-2]
            ring = (p2, p3, p4, p5, p6, p7, p8, p9, p2)
            neighbours = sum(n.astype(int) for n in ring[:8])
            transitions = sum(((ring[k] == 0) & (ring[k + 1] == 1)).astype(int) for k in range(8))
            if step == 0:
                c1, c2 = p2 * p4 * p6 == 0, p4 * p6 * p8 == 0
            else:
                c1, c2 = p2 * p4 * p8 == 0, p2 * p6 * p8 == 0
            centre = p[1:-1, 1:-1]
            remove = (centre == 1) & (neighbours >= 2) & (neighbours <= 6) & (transitions == 1) & c1 & c2
            if remove.any():
                centre[remove] = 0
                changed = True
        if not changed:
            return img[1:-1, 1:-1].astype(bool)


_OFFSETS = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))


def _degree(mask):
    p = np.pad(mask.astype(np.uint8), 1)
    h, w = mask.shape
    return sum(p[1 + dr:1 + dr + h, 1 + dc:1 + dc + w] for dr, dc in _OFFSETS) * mask


def _dilate(mask):
    """Grow the strokes by one pixel: closes the gaps a thin diagonal line
    has between its anti-aliased steps; thinning takes the width back."""
    p = np.pad(mask, 1)
    h, w = mask.shape
    out = mask.copy()
    for dr, dc in _OFFSETS:
        out |= p[1 + dr:1 + dr + h, 1 + dc:1 + dc + w]
    return out


def _trace(skeleton):
    """Walk the skeleton into pixel polylines (row, col), endpoints first;
    a junction ends a path. Closed loops come back to their start."""
    remaining = skeleton.copy()
    h, w = remaining.shape
    paths = []
    while remaining.any():
        degree = _degree(remaining)
        ends = np.argwhere(degree == 1)
        start = tuple(ends[0]) if len(ends) else tuple(np.argwhere(remaining)[0])
        path = [start]
        remaining[start] = False
        current = start
        while True:
            r, c = current
            step = next(
                ((r + dr, c + dc) for dr, dc in _OFFSETS
                 if 0 <= r + dr < h and 0 <= c + dc < w and remaining[r + dr, c + dc]),
                None,
            )
            if step is None:
                break
            remaining[step] = False
            path.append(step)
            current = step
        if len(path) > 3 and max(abs(path[-1][0] - start[0]), abs(path[-1][1] - start[1])) <= 1:
            path.append(start)  # a closed loop (the earring)
        if len(path) >= MIN_PATH_PX:
            paths.append(path)
    return paths


def _smooth(points):
    """Moving average along the path: takes out the pixel staircase. A
    closed loop wraps round; an open path keeps its two ends where they
    are (they meet other lines at junctions)."""
    points = np.asarray(points, dtype=float)
    closed = len(points) > 3 and np.array_equal(points[0], points[-1])
    if closed:
        points = points[:-1]
    half = SMOOTH_WINDOW // 2
    if len(points) <= 2 * half + 1:
        return np.vstack([points, points[:1]]) if closed else points
    kernel = np.ones(SMOOTH_WINDOW) / SMOOTH_WINDOW
    for _ in range(SMOOTH_PASSES):
        mode = "wrap" if closed else "edge"
        padded = np.pad(points, ((half, half), (0, 0)), mode=mode)
        smoothed = np.column_stack(
            [np.convolve(padded[:, k], kernel, mode="valid") for k in range(2)]
        )
        if not closed:
            smoothed[0], smoothed[-1] = points[0], points[-1]
        points = smoothed
    return np.vstack([points, points[:1]]) if closed else points


def _simplify(points, tolerance):
    """Douglas-Peucker, iterative."""
    points = np.asarray(points, dtype=float)
    if len(points) < 3:
        return points
    keep = np.zeros(len(points), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        seg = points[b] - points[a]
        length = np.hypot(*seg)
        rel = points[a + 1:b] - points[a]
        if length == 0:
            dist = np.hypot(rel[:, 0], rel[:, 1])
        else:
            dist = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / length
        k = int(np.argmax(dist))
        if dist[k] > tolerance:
            keep[a + 1 + k] = True
            stack += [(a, a + 1 + k), (a + 1 + k, b)]
    return points[keep]


def logo_paths():
    """The logo's centre lines as mm polylines, lower left at (0, 0),
    LOGO_HEIGHT tall."""
    image = Image.open(LOGO_PNG).convert("RGBA")
    rgba = np.asarray(image, dtype=float)
    grey = rgba[..., :3].mean(axis=2) * (rgba[..., 3] / 255.0) + 255.0 * (1 - rgba[..., 3] / 255.0)
    strokes = _dilate(grey < DARK)
    paths = [_simplify(_smooth(p), SIMPLIFY_PX) for p in _trace(_thin(strokes))]
    every = np.vstack(paths)
    row_min, col_min = every.min(axis=0)
    row_max, _col_max = every.max(axis=0)
    scale = LOGO_HEIGHT / (row_max - row_min)
    # Image rows grow downwards; Y grows up.
    return [np.column_stack(((p[:, 1] - col_min) * scale, (row_max - p[:, 0]) * scale))
            for p in paths]


# -- text ---------------------------------------------------------------------

_MOVE = re.compile(r"G0?([01])\s+X(-?[\d.]+)\s+Y(-?[\d.]+)", re.I)
_Z = re.compile(r"G0?0\s+Z(-?[\d.]+)", re.I)


def text_paths():
    """lyemna.nc's cutting strokes as mm polylines (each from its plunge
    to its retract)."""
    strokes, current, xy = [], None, (0.0, 0.0)
    for line in TEXT_NC.read_text(encoding="ascii").splitlines():
        z = _Z.search(line)
        if z:
            if float(z.group(1)) < 0:
                current = [xy]
            elif current is not None:
                if len(current) > 1:
                    strokes.append(np.array(current))
                current = None
            continue
        move = _MOVE.search(line)
        if move:
            xy = (float(move.group(2)), float(move.group(3)))
            if current is not None and move.group(1) == "1":
                current.append(xy)
    return strokes


# -- program ------------------------------------------------------------------

def _order(paths):
    """Nearest-neighbour order, each path run from its nearer end, to keep
    the rapids short."""
    left = list(paths)
    ordered, at = [], np.zeros(2)
    while left:
        best = min(
            ((i, rev, np.hypot(*((p[-1] if rev else p[0]) - at)))
             for i, p in enumerate(left) for rev in (False, True)),
            key=lambda t: t[2],
        )
        path = left.pop(best[0])
        path = path[::-1] if best[1] else path
        ordered.append(path)
        at = path[-1]
    return ordered


def _f(value):
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _cut(paths, depth, dx=0.0, dy=0.0):
    lines = []
    for path in _order(paths):
        x0, y0 = path[0]
        lines += [f"G0 X{_f(x0 + dx)} Y{_f(y0 + dy)}", f"G0 Z{_f(CLEAR_Z)}",
                  f"G1 Z{_f(depth)} F{_f(PLUNGE_FEED)}", f"F{_f(FEED)}"]
        lines += [f"G1 X{_f(x + dx)} Y{_f(y + dy)}" for x, y in path[1:]]
        lines.append(f"G0 Z{_f(SAFE_Z)}")
    return lines


def _tool(number, comment):
    # lyemna_m6.ngc stops the spindle and ends with G49: turn the tool
    # length on and start the spindle again after each change.
    return [f"({comment})", f"T{number} M6", f"G43 H{number}",
            f"S{SPINDLE_RPM} M3", f"G4 P{SPINDLE_WAIT}"]


def program():
    # The text at the work zero; the logo above it, centred over it.
    text = text_paths()
    text_left = min(p[:, 0].min() for p in text)
    text_right = max(p[:, 0].max() for p in text)
    text_top = max(p[:, 1].max() for p in text)
    logo = logo_paths()
    logo_width = max(p[:, 0].max() for p in logo)
    logo_dx = (text_left + text_right - logo_width) / 2
    logo_dy = text_top + GAP
    width = max(text_right, logo_dx + logo_width) - min(text_left, logo_dx, 0.0)
    height = logo_dy + LOGO_HEIGHT
    lines = [
        "%",
        "(Lyemna logo over the text - two tools)",
        f"(Size {_f(width)} x {_f(height)} mm, work zero at the text's lower left, Z0 on the stock top)",
        "(T1: text, 1 mm flat end mill, 2 mm deep)",
        "(T2: logo lines, V-bit, 0.5 mm deep)",
        "(Made by tools/make_lyemna_logo_nc.py)",
        "G21 G90 G17 G94 G54",
        f"G0 Z{_f(SAFE_Z)}",
    ]
    lines += _tool(1, "Text")
    lines += _cut(text, TEXT_DEPTH)
    lines += _tool(2, "Logo")
    lines += _cut(logo, LOGO_DEPTH, dx=logo_dx, dy=logo_dy)
    lines += ["M5", "G0 X0 Y0", "M30", "%"]
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    text = "\n".join(program()) + "\n"
    # Write next to the target, then replace: never a half-written program.
    tmp = args.out.with_suffix(args.out.suffix + ".tmp")
    tmp.write_text(text, encoding="ascii")
    tmp.replace(args.out)
    print(f"{args.out} ({text.count(chr(10))} lines)")


if __name__ == "__main__":
    main()

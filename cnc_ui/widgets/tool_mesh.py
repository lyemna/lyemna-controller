# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""3D mesh of a tool from the tool library, for the machine's 3D view and
ncCam's: each outline (tool_library.tool_outlines) is revolved around Z,
tip at the origin, and coloured by part (flutes, shank, holder) with cell
colours, so the whole tool stays one actor that moves as one."""

import numpy as np
import vtk
from PySide6.QtGui import QColor
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray

from .. import tool_library as tl
from .tool_graphics import PART_COLORS

_RESOLUTION = 36


def _revolved(outline):
    """The outline swept round Z as triangles. Built here rather than with
    VTK's rotational extrusion filter, whose name changed between the VTK
    of Debian (the Pi) and of pip (Windows)."""
    profile = np.asarray(outline, dtype=np.float64)
    angles = np.linspace(0.0, 2 * np.pi, _RESOLUTION, endpoint=False)
    n, m = len(profile), _RESOLUTION
    r = profile[:, 0][:, None]
    points = np.empty((n, m, 3))
    points[:, :, 0] = r * np.cos(angles)[None, :]
    points[:, :, 1] = r * np.sin(angles)[None, :]
    points[:, :, 2] = profile[:, 1][:, None]
    i = np.arange(n - 1)[:, None]
    j = np.arange(m)[None, :]
    a = i * m + j
    b = i * m + (j + 1) % m
    c = (i + 1) * m + (j + 1) % m
    d = (i + 1) * m + j
    tris = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3),
                           np.stack([a, c, d], -1).reshape(-1, 3)])
    # A point on the axis repeats round it: drop the triangles that
    # collapse there (zero area makes bad normals).
    flat = points.reshape(-1, 3)
    p0, p1, p2 = flat[tris[:, 0]], flat[tris[:, 1]], flat[tris[:, 2]]
    area = np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    tris = tris[area > 1e-12]
    poly = vtk.vtkPolyData()
    vtk_points = vtk.vtkPoints()
    vtk_points.SetData(numpy_to_vtk(flat, deep=True))
    poly.SetPoints(vtk_points)
    # Offsets + connectivity (SetData): SetCells is deprecated from VTK 9.6
    # and SetData is in every VTK 9 (the Pi's Debian package too).
    polys = vtk.vtkCellArray()
    offsets = np.arange(0, 3 * len(tris) + 1, 3, dtype=np.int64)
    polys.SetData(numpy_to_vtkIdTypeArray(offsets, deep=True),
                  numpy_to_vtkIdTypeArray(tris.astype(np.int64).ravel(), deep=True))
    poly.SetPolys(polys)
    return poly


_EPS = 1e-6


def _clip_below(outline, z_max):
    """`outline` (axis to axis, bottom to top) cut at `z_max` and closed
    there with a lid; None when it starts at or above z_max."""
    if outline[0][1] >= z_max - _EPS:
        return None
    out = [outline[0]]
    for (r0, z0), (r1, z1) in zip(outline, outline[1:]):
        if z1 <= z_max + _EPS:
            out.append((r1, z1))
            continue
        t = (z_max - z0) / (z1 - z0) if z1 != z0 else 0.0
        out.append((r0 + t * (r1 - r0), z_max))
        break
    if out[-1][0] > _EPS:
        out.append((0.0, out[-1][1]))
    return out


def _visible_surfaces(parts):
    """The parts' outlines without the faces hidden inside the tool.

    tool_outlines gives each part as a closed solid: the flute's top lid
    and the shank's bottom lid lie on the same plane inside the bit, and
    the shank runs on up through the holder (past its top on the built-in
    library). Hidden by depth test alone, those faces showed through as a
    jagged ring and stripes when zoomed in, where the Pi's depth buffer is
    coarse - it looked like two tools drawn over each other. So the bit is
    cut where the holder starts, and where two parts meet only the ring
    the wider one sticks out by is kept."""
    holder_z = min((o[0][1] for p, o in parts if p == "holder" and o), default=None)
    solids = []
    for part, outline in parts:
        if len(outline) < 2:
            continue
        if holder_z is not None and part != "holder":
            outline = _clip_below(outline, holder_z)
            if outline is None:
                continue
        solids.append([part, list(outline)])
    solids.sort(key=lambda s: s[1][0][1])
    for lower, upper in zip(solids, solids[1:]):
        lo, up = lower[1], upper[1]
        if len(lo) < 3 or len(up) < 3:
            continue
        # Lid of the lower part: ... (r_l, z) -> (0, z); bottom of the upper
        # part: (0, z) -> (r_u, z) -> ...
        if abs(lo[-1][1] - up[0][1]) > _EPS or lo[-1][0] > _EPS or up[0][0] > _EPS:
            continue
        r_l, r_u = lo[-2][0], up[1][0]
        if abs(lo[-2][1] - lo[-1][1]) > _EPS or abs(up[1][1] - up[0][1]) > _EPS:
            continue
        # The narrower side's lid is hidden; the wider one keeps a ring.
        lo[-1] = (min(r_l, r_u), lo[-1][1])
        up[0] = (min(r_l, r_u), up[0][1])
        if r_l <= r_u + _EPS:
            lo.pop()
        if r_u <= r_l + _EPS:
            up.pop(0)
    return [(part, outline) for part, outline in solids if len(outline) >= 2]


def tool_polydata(parts):
    """One vtkPolyData of `parts` ([(part, outline)]) with an RGB cell
    array "Colors"."""
    append = vtk.vtkAppendPolyData()
    for part, outline in _visible_surfaces(parts):
        if len(outline) < 2:
            continue
        poly = _revolved(outline)
        color = QColor(PART_COLORS.get(part, PART_COLORS["shank"]))
        rgb = np.tile(np.array([color.red(), color.green(), color.blue()], dtype=np.uint8),
                      (poly.GetNumberOfCells(), 1))
        colors = numpy_to_vtk(rgb, deep=True)
        colors.SetName("Colors")
        poly.GetCellData().SetScalars(colors)
        append.AddInputData(poly)
    if append.GetNumberOfInputConnections(0) == 0:
        return vtk.vtkPolyData()
    # Split at sharp edges: a crisp line where a shank steps down or a
    # holder's taper starts, smooth shading round the tool.
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputConnection(append.GetOutputPort())
    normals.SetFeatureAngle(40.0)
    normals.SplittingOn()
    normals.ConsistencyOn()
    normals.Update()
    return normals.GetOutput()


def tool_actor(parts):
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(tool_polydata(parts))
    use_cell_colors(mapper)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetSpecular(0.5)
    actor.GetProperty().SetSpecularPower(40)
    # The surfaces face outwards (outline bottom to top, swept
    # anticlockwise): skipping back faces keeps the far wall from
    # bleeding through the near one with a coarse depth buffer.
    actor.GetProperty().BackfaceCullingOn()
    return actor


def use_cell_colors(mapper):
    mapper.SetScalarModeToUseCellData()
    mapper.SetColorModeToDirectScalars()
    mapper.ScalarVisibilityOn()


def set_tool_shape(actor, parts):
    """Swap `actor`'s mesh for `parts`, keeping its position and visibility."""
    mapper = actor.GetMapper()
    mapper.SetInputData(tool_polydata(parts))
    use_cell_colors(mapper)


def resolved_parts(library, number, diameter, show_holder=True):
    """The parts to draw tool `number` (diameter from the tool table);
    without its holder when `show_holder` is off (Settings > 3D View > Tools)."""
    cutter, holder, stickout = library.resolve(number, diameter)
    return tl.tool_outlines(cutter, holder if show_holder else None, stickout)


# Samples per pixel for Smooth lines (Settings > 3D View). The Pi 5's V3D
# gives at most 4 (8 falls back to 4), and 2 costs the same there.
SMOOTH_LINES_SAMPLES = 4


def set_smooth_lines(render_window, on):
    """Anti-alias the view's lines and edges (MSAA) or not. Takes effect
    at the next Render, no new window needed. Works with depth peeling:
    on the Pi translucent blending stays right with it (checked: opacity
    0.9 / 0.25 give 229 / 64 of 255 with 0 and 4 samples). FXAA was
    tried too: it blurs thin lines and doubles them, so MSAA."""
    render_window.SetMultiSamples(SMOOTH_LINES_SAMPLES if on else 0)


def use_depth_peeling(renderer, render_window, smooth_lines=None):
    """Draw translucent actors (the tool, zone fills, stock) by depth
    peeling instead of VTK 9's default order-independent pass.

    On the Pi (Mesa V3D) that default pass mixed the colours backwards:
    opacity 0.9 came out as 90 % background, so a higher Tool transparency
    showed a more solid tool. Depth peeling blends right on both the Pi
    and the Windows PC. A few peels are enough for a tool in front of a
    path; the peeling stops early once few pixels change.

    `smooth_lines`: anti-aliasing (set_smooth_lines); None reads Settings
    > 3D View > Smooth lines."""
    render_window.SetAlphaBitPlanes(1)
    if smooth_lines is None:
        from .. import viewport_config  # noqa: PLC0415 - QSettings, only when asked

        smooth_lines = viewport_config.load_globals()["smooth_lines"]
    set_smooth_lines(render_window, smooth_lines)
    renderer.UseDepthPeelingOn()
    renderer.SetMaximumNumberOfPeels(4)
    renderer.SetOcclusionRatio(0.1)

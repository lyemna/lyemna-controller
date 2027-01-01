# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The part as a grid of heights, and the grid operations the planner and
the simulation build on.

A cell holds the highest surface of the part above its centre (-inf where
there is no part: outside it, and through openings). A 3-axis machine only
ever reaches the part from above, so this is all of the part it can cut.

Distances and contours come from VTK (already the 3D view's library):
an exact Euclidean distance transform, and marching squares, which
interpolate between cells so a contour is placed finer than the grid.
"""

import math
from dataclasses import dataclass

import numpy as np

NO_PART = -np.inf


@dataclass(frozen=True)
class Grid:
    """Cell (iy, ix) is centred on (x0 + (ix + 0.5) * cell, y0 + (iy + 0.5) * cell)."""

    x0: float
    y0: float
    cell: float
    nx: int
    ny: int

    @classmethod
    def covering(cls, xmin, ymin, xmax, ymax, cell, margin=0.0, max_cells=4_000_000):
        """A grid over the rectangle plus `margin`, its cell grown if needed
        to stay under `max_cells` (memory on the Raspberry Pi)."""
        width = xmax - xmin + 2 * margin
        height = ymax - ymin + 2 * margin
        cell = max(cell, math.sqrt(width * height / max_cells))
        nx = int(math.ceil(width / cell)) + 1
        ny = int(math.ceil(height / cell)) + 1
        return cls(xmin - margin, ymin - margin, cell, nx, ny)

    @property
    def shape(self):
        return self.ny, self.nx

    def xs(self):
        return self.x0 + (np.arange(self.nx) + 0.5) * self.cell

    def ys(self):
        return self.y0 + (np.arange(self.ny) + 0.5) * self.cell

    def to_index(self, x, y):
        """Fractional (column, row) of a point, in cell-centre units."""
        return (np.asarray(x) - self.x0) / self.cell - 0.5, (np.asarray(y) - self.y0) / self.cell - 0.5


def top_heights(vertices, triangles, grid):
    """The highest surface over each cell centre, NO_PART where none."""
    heights = np.full(grid.shape, NO_PART)
    xs, ys = grid.xs(), grid.ys()
    tri = vertices[triangles]
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    # Walls project to a line: they hold no cell centre.
    keep = np.abs(det) > 1e-12
    eps = 1e-9
    for (pa, pb, pc), d in zip(tri[keep], det[keep]):
        lo = np.minimum(np.minimum(pa, pb), pc)
        hi = np.maximum(np.maximum(pa, pb), pc)
        i0 = max(0, int(math.floor((lo[0] - grid.x0) / grid.cell - 0.5)))
        i1 = min(grid.nx - 1, int(math.ceil((hi[0] - grid.x0) / grid.cell - 0.5)))
        j0 = max(0, int(math.floor((lo[1] - grid.y0) / grid.cell - 0.5)))
        j1 = min(grid.ny - 1, int(math.ceil((hi[1] - grid.y0) / grid.cell - 0.5)))
        if i1 < i0 or j1 < j0:
            continue
        px = xs[i0:i1 + 1][None, :]
        py = ys[j0:j1 + 1][:, None]
        w1 = ((pb[1] - pc[1]) * (px - pc[0]) + (pc[0] - pb[0]) * (py - pc[1])) / d
        w2 = ((pc[1] - pa[1]) * (px - pc[0]) + (pa[0] - pc[0]) * (py - pc[1])) / d
        w3 = 1.0 - w1 - w2
        inside = (w1 >= -eps) & (w2 >= -eps) & (w3 >= -eps)
        if not inside.any():
            continue
        z = w1 * pa[2] + w2 * pb[2] + w3 * pc[2]
        block = heights[j0:j1 + 1, i0:i1 + 1]
        np.maximum(block, np.where(inside, z, NO_PART), out=block)
    return heights


def _window_max(values, half):
    """Max over [i - half, i + half] along axis 1 (sparse table: a few
    whole-array maxima instead of one per offset)."""
    if half <= 0:
        return values.copy()
    pad = np.full((values.shape[0], half), NO_PART)
    padded = np.hstack([pad, values, pad])
    length = 2 * half + 1
    table = padded
    span = 1
    while span * 2 <= length:
        shifted = np.full_like(table, NO_PART)
        shifted[:, :-span] = table[:, span:]
        table = np.maximum(table, shifted)
        span *= 2
    n = values.shape[1]
    return np.maximum(table[:, 0:n], table[:, length - span:length - span + n])


def disc_rows(radius_cells):
    """[(row offset, half width)] of a disc of `radius_cells`."""
    k = int(math.floor(radius_cells))
    return [(dy, int(math.floor(math.sqrt(max(0.0, radius_cells ** 2 - dy * dy)))))
            for dy in range(-k, k + 1)]


def dilate_flat(heights, radius, cell):
    """Lowest height a flat end mill's tip can reach over each cell: the
    max of the heights under its disc."""
    out = np.full_like(heights, NO_PART)
    cache = {}
    ny = heights.shape[0]
    for dy, half in disc_rows(radius / cell):
        if half not in cache:
            cache[half] = _window_max(heights, half)
        rows = cache[half]
        if dy >= 0:
            np.maximum(out[:ny - dy], rows[dy:], out=out[:ny - dy])
        else:
            np.maximum(out[-dy:], rows[:ny + dy], out=out[-dy:])
    return out


def dilate_ball(heights, radius, cell):
    """Lowest tip height of a ball end mill over each cell: each height
    under the ball, raised by how far the ball's surface is above its tip
    there."""
    out = np.full_like(heights, NO_PART)
    ny, nx = heights.shape
    k = int(math.floor(radius / cell))
    for dy in range(-k, k + 1):
        for dx in range(-k, k + 1):
            d2 = (dx * dx + dy * dy) * cell * cell
            if d2 > radius * radius:
                continue
            lift = radius - math.sqrt(radius * radius - d2)
            src = heights[max(0, dy):ny + min(0, dy), max(0, dx):nx + min(0, dx)]
            dst = out[max(0, -dy):ny + min(0, -dy), max(0, -dx):nx + min(0, -dx)]
            np.maximum(dst, src - lift, out=dst)
    return out


def distance_to(mask, cell):
    """Distance (mm) from each cell centre to the nearest cell centre in
    `mask` (0 on the mask; large everywhere when the mask is empty)."""
    import vtk  # noqa: PLC0415
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy  # noqa: PLC0415

    ny, nx = mask.shape
    if not mask.any():
        return np.full(mask.shape, 1e9)
    image = vtk.vtkImageData()
    image.SetDimensions(nx, ny, 1)
    # Non-zero cells get their distance to the nearest zero cell.
    image.GetPointData().SetScalars(numpy_to_vtk((~mask).astype(np.float32).ravel(), deep=True))
    edt = vtk.vtkImageEuclideanDistance()
    edt.SetInputData(image)
    edt.SetDimensionality(2)
    edt.InitializeOn()
    edt.ConsiderAnisotropyOff()
    edt.SetAlgorithmToSaito()
    edt.Update()
    squared = vtk_to_numpy(edt.GetOutput().GetPointData().GetScalars()).reshape(ny, nx)
    return np.sqrt(squared.astype(np.float64)) * cell


def contours(field, grid, levels):
    """Closed iso-lines of `field` as [(level, (N, 2) points in mm)], each
    ring without its repeated first point. The field must be below every
    level along the grid's border, so every line closes."""
    import vtk  # noqa: PLC0415
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy  # noqa: PLC0415

    levels = [float(v) for v in levels]
    if not levels:
        return []
    image = vtk.vtkImageData()
    image.SetDimensions(grid.nx, grid.ny, 1)
    image.SetSpacing(grid.cell, grid.cell, 1.0)
    image.SetOrigin(grid.x0 + grid.cell / 2, grid.y0 + grid.cell / 2, 0.0)
    image.GetPointData().SetScalars(numpy_to_vtk(field.astype(np.float64).ravel(), deep=True))
    edges = vtk.vtkFlyingEdges2D()
    edges.SetInputData(image)
    edges.SetNumberOfContours(len(levels))
    for i, v in enumerate(levels):
        edges.SetValue(i, v)
    edges.ComputeScalarsOn()
    strip = vtk.vtkStripper()
    strip.SetInputConnection(edges.GetOutputPort())
    strip.JoinContiguousSegmentsOn()
    strip.SetMaximumLength(10_000_000)
    strip.Update()
    out = strip.GetOutput()
    if out.GetNumberOfPoints() == 0:
        return []
    points = vtk_to_numpy(out.GetPoints().GetData())[:, :2].astype(np.float64)
    scalars = out.GetPointData().GetScalars()
    values = vtk_to_numpy(scalars) if scalars is not None else np.zeros(len(points))
    lines = out.GetLines()
    lines.InitTraversal()
    ids = vtk.vtkIdList()
    rings = []
    while lines.GetNextCell(ids):
        idx = [ids.GetId(i) for i in range(ids.GetNumberOfIds())]
        if len(idx) < 4:
            continue
        ring = points[idx]
        if np.linalg.norm(ring[0] - ring[-1]) < grid.cell * 1e-3:
            ring = ring[:-1]
        elif np.linalg.norm(ring[0] - ring[-1]) > grid.cell * 1.5:
            continue  # open: touches the border (shouldn't happen)
        level = min(levels, key=lambda v: abs(v - float(values[idx[0]])))
        rings.append((level, ring))
    return rings


def components(mask):
    """(labels, count): 4-connected regions of `mask` numbered 1..count,
    0 elsewhere."""
    import vtk  # noqa: PLC0415
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy  # noqa: PLC0415

    ny, nx = mask.shape
    if not mask.any():
        return np.zeros(mask.shape, dtype=np.int32), 0
    image = vtk.vtkImageData()
    image.SetDimensions(nx, ny, 1)
    image.GetPointData().SetScalars(numpy_to_vtk(mask.astype(np.uint8).ravel(), deep=True))
    conn = vtk.vtkImageConnectivityFilter()
    conn.SetInputData(image)
    conn.SetScalarRange(1, 1)
    conn.SetExtractionModeToAllRegions()
    conn.SetLabelModeToSizeRank()
    conn.SetLabelScalarTypeToInt()
    conn.Update()
    labels = vtk_to_numpy(conn.GetOutput().GetPointData().GetScalars()).reshape(ny, nx)
    return labels.astype(np.int32), int(conn.GetNumberOfExtractedRegions())


def sample(field, grid, points):
    """Bilinear value of `field` at (N, 2) points (edge cells clamp)."""
    points = np.asarray(points, dtype=float)
    fx, fy = grid.to_index(points[:, 0], points[:, 1])
    fx = np.clip(fx, 0, grid.nx - 1)
    fy = np.clip(fy, 0, grid.ny - 1)
    x0 = np.minimum(np.floor(fx).astype(int), grid.nx - 2) if grid.nx > 1 else np.zeros_like(fx, int)
    y0 = np.minimum(np.floor(fy).astype(int), grid.ny - 2) if grid.ny > 1 else np.zeros_like(fy, int)
    tx, ty = fx - x0, fy - y0
    x1 = np.minimum(x0 + 1, grid.nx - 1)
    y1 = np.minimum(y0 + 1, grid.ny - 1)
    f00, f01 = field[y0, x0], field[y0, x1]
    f10, f11 = field[y1, x0], field[y1, x1]
    return (f00 * (1 - tx) * (1 - ty) + f01 * tx * (1 - ty)
            + f10 * (1 - tx) * ty + f11 * tx * ty)


def nearest(field, grid, points):
    """Value of the cell under each (N, 2) point."""
    points = np.asarray(points, dtype=float)
    fx, fy = grid.to_index(points[:, 0], points[:, 1])
    ix = np.clip(np.rint(fx).astype(int), 0, grid.nx - 1)
    iy = np.clip(np.rint(fy).astype(int), 0, grid.ny - 1)
    return field[iy, ix]

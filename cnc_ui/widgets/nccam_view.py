# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""ncCam's 3D view: the part, the stock and its zero points, the toolpaths
and the simulated stock. It takes the left column's place while the ncCam
page is open (main_window.py).

The VTK widget is made the first time the view is shown, so building the
page (and the tests) needs no OpenGL. Everything is drawn in the stock
frame (planner.py): the stock from (0, 0, 0) to its size, Z up.

A tap (press and release without dragging) picks: a face of the part on
the Model step (to put it on top), a zero point on the Stock & Zero step.
"""

import numpy as np
import vtk
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray

from .. import interface_config
from ..nccam import simulate
from ..nccam.heightmap import NO_PART
from ..theme import (
    APP_BG,
    AXIS_X_COLOR,
    AXIS_Y_COLOR,
    AXIS_Z_COLOR,
    DISABLED_TEXT,
    NCCAM_BG_CENTER,
    NCCAM_FEATURE_COLORS,
    NCCAM_PART_COLOR,
    NCCAM_ZERO_COLOR,
    TOOLPATH_RAPID_COLOR,
)
from .. import tool_library, viewport_config
from . import tool_mesh

_TAP_PIXELS = 6


def _rgb(color):
    c = QColor(color)
    return c.redF(), c.greenF(), c.blueF()


def _polydata(points, triangles):
    poly = vtk.vtkPolyData()
    pts = vtk.vtkPoints()
    pts.SetData(numpy_to_vtk(np.ascontiguousarray(points, dtype=np.float64), deep=True))
    poly.SetPoints(pts)
    cells = np.hstack([np.full((len(triangles), 1), 3), triangles]).astype(np.int64).ravel()
    polys = vtk.vtkCellArray()
    polys.SetCells(len(triangles), numpy_to_vtkIdTypeArray(cells, deep=True))
    poly.SetPolys(polys)
    return poly


def _polylines(lines):
    """One vtkPolyData of several (N, 3) polylines."""
    poly = vtk.vtkPolyData()
    if not lines:
        return poly
    pts = np.vstack(lines)
    cells = []
    offset = 0
    for line in lines:
        cells.append(len(line))
        cells.extend(range(offset, offset + len(line)))
        offset += len(line)
    vpts = vtk.vtkPoints()
    vpts.SetData(numpy_to_vtk(np.ascontiguousarray(pts, dtype=np.float64), deep=True))
    poly.SetPoints(vpts)
    arr = vtk.vtkCellArray()
    arr.SetCells(len(lines), numpy_to_vtkIdTypeArray(np.array(cells, dtype=np.int64), deep=True))
    poly.SetLines(arr)
    return poly


def _set_gradient_background(renderer):
    """Lighter in the centre, so the part stands out, and the usual
    background in the corners, where cut-through areas (drawn in APP_BG)
    still read as holes. Radial gradients came with VTK 9.3; an older VTK
    keeps a plain background rather than failing."""
    renderer.SetBackground(*_rgb(NCCAM_BG_CENTER))
    renderer.SetBackground2(*_rgb(APP_BG))
    modes = getattr(vtk.vtkViewport, "GradientModes", None)
    radial = getattr(modes, "VTK_GRADIENT_RADIAL_VIEWPORT_FARTHEST_CORNER", None)
    if radial is None:
        renderer.SetBackground(*_rgb(APP_BG))
        return
    renderer.SetGradientMode(radial)
    # Dithering hides the banding of a slow gradient on 8-bit colour.
    if hasattr(renderer, "SetDitherGradient"):
        renderer.SetDitherGradient(True)
    renderer.GradientBackgroundOn()


def _actor(poly, color, opacity=1.0, line_width=None):
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_rgb(color))
    actor.GetProperty().SetOpacity(opacity)
    if line_width:
        actor.GetProperty().SetLineWidth(line_width)
    return actor


class NcCamView(QWidget):
    facePicked = Signal(int, object)        # face index, its normal (part frame)
    zeroPicked = Signal(int, int)           # zero point (0..2, 0..2)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {APP_BG};")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._hint = QLabel("Open a STEP file on the ncCam page.")
        self._hint.setAlignment(Qt.AlignCenter)
        self._hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 15px;")
        self._layout.addWidget(self._hint)
        self._vtk = None
        self._renderer = None
        self._actors = {}
        self._tool_library = None   # ToolLibraryStore (set_tool_library)
        self._tool_opacity = viewport_config.tool_opacity()
        self._show_tool_holder = viewport_config.load_globals()["show_tool_holder"]
        self._press = None
        self._pick_mode = None              # "face", "zero" or None
        self._zero_points = []
        self._part_offset = np.zeros(3)
        self._part_rotation = np.eye(3)
        self._sim = None                    # see show_simulation
        self._layers = {}                   # see set_layers
        self._camera_set = False
        self._shut_down = False
        self._style = None
        self._mouse_buttons = None          # a preset set before the VTK widget exists

    # -- VTK setup ------------------------------------------------------

    def initialize(self):
        if self._vtk is not None or self._shut_down:
            return
        from .vtk_gl_widget import make_vtk_widget  # noqa: PLC0415

        self._vtk = make_vtk_widget(self)
        self._hint.hide()
        self._layout.addWidget(self._vtk)
        self._renderer = vtk.vtkRenderer()
        _set_gradient_background(self._renderer)
        self._vtk.GetRenderWindow().AddRenderer(self._renderer)
        tool_mesh.use_depth_peeling(self._renderer, self._vtk.GetRenderWindow())
        self._interactor = self._vtk.GetRenderWindow().GetInteractor()
        # The machine view's style: the same mouse buttons (Settings >
        # Interface) and a level orbit around Z.
        from .viewport3d import ModalInteractorStyle  # noqa: PLC0415

        self._style = ModalInteractorStyle(self._mouse_buttons or interface_config.mouse_buttons())
        self._interactor.SetInteractorStyle(self._style)
        # A finger drag orbits (there are no Orbit/Pan/Zoom buttons here).
        self._vtk.installEventFilter(self)
        self._interactor.AddObserver("LeftButtonPressEvent", self._on_press, 1.0)
        self._interactor.AddObserver("LeftButtonReleaseEvent", self._on_release, 1.0)
        self._picker = vtk.vtkCellPicker()
        self._picker.SetTolerance(0.002)
        self._interactor.Initialize()
        for actor in self._actors.values():
            self._renderer.AddActor(actor)
        self.fit()

    def eventFilter(self, watched, event):
        if watched is self._vtk and self._style is not None:
            from .viewport3d import press_is_touch  # noqa: PLC0415

            if event.type() == QEvent.MouseButtonPress:
                self._style.touch = press_is_touch(event)
        return super().eventFilter(watched, event)

    def set_mouse_buttons(self, buttons):
        """A new mouse preset (Settings > Interface)."""
        self._mouse_buttons = dict(buttons)
        if self._style is not None:
            self._style.set_buttons(buttons)

    def showEvent(self, event):
        super().showEvent(event)
        self.initialize()
        self._render()

    def _render(self):
        # Not while hidden (the machine viewport has the column): rendering
        # into a hidden native window fails on Windows (wglMakeCurrent).
        if self._vtk is not None and self._vtk.isVisible() and not self._shut_down:
            self._vtk.Render()      # a repaint: the widget renders in its paint

    def shutdown(self):
        """Release the OpenGL window before the widget is deleted (the UI is
        rebuilt for a new interface theme), as Viewport3DWidget.shutdown."""
        self._shut_down = True
        if self._vtk is not None:
            self._style.shutdown()
            self._vtk.setUpdatesEnabled(False)
            self._vtk.Finalize()

    def _set_actor(self, key, actor):
        old = self._actors.pop(key, None)
        if old is not None and self._renderer is not None:
            self._renderer.RemoveActor(old)
        if actor is not None:
            self._actors[key] = actor
            if self._renderer is not None:
                self._renderer.AddActor(actor)

    def _show_actor(self, key, visible):
        actor = self._actors.get(key)
        if actor is not None:
            actor.SetVisibility(bool(visible))

    def fit(self):
        if self._renderer is None:
            return
        self._renderer.ResetCamera()
        camera = self._renderer.GetActiveCamera()
        if not self._camera_set:
            # Looking from the front, a little above: X right, Y away, Z up.
            focal = np.array(camera.GetFocalPoint())
            dist = camera.GetDistance()
            camera.SetPosition(*(focal + dist * np.array([0.35, -0.75, 0.75])))
            camera.SetViewUp(0, 0, 1)
            self._renderer.ResetCamera()
            self._camera_set = True
            if self._style is not None:
                # The orbit's elevation limit counts from here.
                direction = np.array(camera.GetDirectionOfProjection())
                self._style._elevation = float(np.degrees(np.arcsin(-direction[2])))
        self._render()

    # -- picking ----------------------------------------------------------

    def set_pick_mode(self, mode):
        self._pick_mode = mode

    def _on_press(self, obj, _event):
        self._press = obj.GetEventPosition()

    def _on_release(self, obj, _event):
        if self._press is None or self._pick_mode is None:
            return
        x, y = obj.GetEventPosition()
        if abs(x - self._press[0]) > _TAP_PIXELS or abs(y - self._press[1]) > _TAP_PIXELS:
            return
        self._press = None
        if self._pick_mode == "face" and "part" in self._actors:
            self._picker.InitializePickList()
            self._picker.AddPickList(self._actors["part"])
            self._picker.PickFromListOn()
            if self._picker.Pick(x, y, 0, self._renderer):
                cell = self._picker.GetCellId()
                faces = self._triangle_face
                if 0 <= cell < len(faces):
                    normal = np.array(self._picker.GetPickNormal())
                    # Back to the part frame the face indices live in.
                    self.facePicked.emit(int(faces[cell]), self._part_rotation.T @ normal)
        elif self._pick_mode == "zero" and self._zero_points:
            # The zero point nearest the tap, on screen.
            best, best_d = None, None
            for (ix, iy), p in self._zero_points:
                coord = vtk.vtkCoordinate()
                coord.SetCoordinateSystemToWorld()
                coord.SetValue(*p)
                sx, sy = coord.GetComputedDisplayValue(self._renderer)
                d = (sx - x) ** 2 + (sy - y) ** 2
                if best_d is None or d < best_d:
                    best, best_d = (ix, iy), d
            if best is not None and best_d < 60 ** 2:
                self.zeroPicked.emit(*best)

    # -- content ---------------------------------------------------------

    def show_part(self, mesh, offset, face_colors=None, outline=None):
        """The part (a step_reader.Mesh in the part frame) at `offset` in the
        stock; `face_colors` {face index: colour} for its features;
        `outline` (N, 3) rings drawn over it."""
        self._part_offset = np.asarray(offset, dtype=float)
        self._triangle_face = mesh.triangle_face
        poly = _polydata(mesh.vertices + self._part_offset, mesh.triangles)
        colors = np.tile(np.array([int(255 * c) for c in _rgb(NCCAM_PART_COLOR)], dtype=np.uint8),
                         (len(mesh.triangles), 1))
        for face, color in (face_colors or {}).items():
            colors[mesh.triangle_face == face] = [int(255 * c) for c in _rgb(color)]
        arr = numpy_to_vtk(colors, deep=True)
        arr.SetName("colors")
        poly.GetCellData().SetScalars(arr)
        normals = vtk.vtkPolyDataNormals()
        normals.SetInputData(poly)
        normals.SetFeatureAngle(35)
        normals.ComputeCellNormalsOff()
        normals.Update()
        actor = _actor(normals.GetOutput(), NCCAM_PART_COLOR)
        actor.GetMapper().SetScalarModeToUseCellData()
        actor.GetMapper().ScalarVisibilityOn()
        # As the simulated stock: a wall seen edge-on from the camera's
        # light stays in its colour instead of going black.
        actor.GetProperty().SetAmbient(0.25)
        actor.GetProperty().SetDiffuse(0.8)
        self._set_actor("part", actor)
        rings = [r + self._part_offset for r in (outline or [])]
        self._set_actor("outline", _actor(_polylines(rings), NCCAM_FEATURE_COLORS["outline"], 1.0, 2.5)
                        if rings else None)

    def set_part_rotation(self, rotation):
        self._part_rotation = np.asarray(rotation, dtype=float)

    def show_stock(self, size, zero=None, zero_z_top=True):
        """The stock box (wireframe), its 9 zero points on the top (or
        bed), the chosen one larger with X/Y/Z arrows."""
        w, d, h = size
        box = vtk.vtkCubeSource()
        box.SetBounds(0, w, 0, d, 0, h)
        edges = vtk.vtkOutlineFilter()
        edges.SetInputConnection(box.GetOutputPort())
        edges.Update()
        self._set_actor("stock", _actor(edges.GetOutput(), NCCAM_FEATURE_COLORS["flatten"], 0.9, 1.5))
        z = h if zero_z_top else 0.0
        self._zero_points = [((ix, iy), (ix * w / 2, iy * d / 2, z)) for iy in range(3) for ix in range(3)]
        append = vtk.vtkAppendPolyData()
        big = None
        for (ix, iy), p in self._zero_points:
            sphere = vtk.vtkSphereSource()
            sphere.SetCenter(*p)
            chosen = zero is not None and (ix, iy) == tuple(zero)
            sphere.SetRadius(max(w, d) * (0.018 if chosen else 0.01))
            sphere.SetThetaResolution(16)
            sphere.SetPhiResolution(12)
            sphere.Update()
            append.AddInputData(sphere.GetOutput())
            if chosen:
                big = p
        append.Update()
        self._set_actor("zeros", _actor(append.GetOutput(), NCCAM_ZERO_COLOR))
        if big is not None:
            length = max(w, d) * 0.18
            lines = {}
            for key, direction, color in (("ax", (1, 0, 0), AXIS_X_COLOR), ("ay", (0, 1, 0), AXIS_Y_COLOR),
                                          ("az", (0, 0, 1), AXIS_Z_COLOR)):
                end = np.array(big) + length * np.array(direction)
                lines[key] = _actor(_polylines([np.array([big, end])]), color, 1.0, 4)
            for key, actor in lines.items():
                self._set_actor(key, actor)
        else:
            for key in ("ax", "ay", "az"):
                self._set_actor(key, None)

    def show_toolpaths(self, program):
        """Each operation's feed moves in its colour, rapids thin orange."""
        for key in [k for k in self._actors if k.startswith("path:")]:
            self._set_actor(key, None)
        if program is None:
            self._render()
            return
        rapids = []
        for i, path in enumerate(program.paths):
            feeds = [s.points for s in path.segments if not s.rapid]
            rapids += [s.points for s in path.segments if s.rapid]
            color = NCCAM_FEATURE_COLORS.get(path.color, NCCAM_PART_COLOR)
            self._set_actor(f"path:{i}", _actor(_polylines(feeds), color, 1.0, 1.5))
        actor = _actor(_polylines(rapids), TOOLPATH_RAPID_COLOR, 0.7, 1.0)
        self._set_actor("path:rapid", actor)
        self._render()

    def show_simulation(self, stock, color, part_heights=None):
        """The material left of the simulated stock (a simulate.Stock), in
        `color`, over the real part.

        The stock is a height grid. Only its cells with material still
        above the part are drawn (simulate.surface_states against
        `part_heights`, the part on the stock's grid): where the cut has
        reached the part or gone through, the real part shows - smooth,
        closed, with its holes. Drawing the grid there put a stepped,
        bottomless copy of the part over the real one, and the two
        flickered. A bottom at Z 0 closes the material outside the part's
        footprint (tabs, the margin); inside it, the part's own bottom does.

        The triangles are made once; update_simulation moves the points' Z
        and hands VTK only the visible triangles, so playback stays smooth
        on the Raspberry Pi."""
        grid = stock.grid
        xs, ys = grid.xs(), grid.ys()
        cols = np.flatnonzero((xs >= 0) & (xs <= stock.size[0]))
        rows = np.flatnonzero((ys >= 0) & (ys <= stock.size[1]))
        if len(cols) < 2 or len(rows) < 2:
            return
        crop = (rows[0], rows[-1] + 1, cols[0], cols[-1] + 1)
        # One more cell all round, at the bed: the surface folds down into
        # the stock's sides.
        nx, ny = len(cols) + 2, len(rows) + 2
        n = ny * nx
        gx = xs[cols[0]] + (np.arange(nx) - 1) * grid.cell
        gy = ys[rows[0]] + (np.arange(ny) - 1) * grid.cell
        # The top grid, then the same grid at Z 0 for the bottom.
        points = np.zeros((2 * n, 3), dtype=np.float32)
        points[:n, 0] = points[n:, 0] = np.tile(gx, ny)
        points[:n, 1] = points[n:, 1] = np.repeat(gy, nx)
        i = (np.arange(ny - 1)[:, None] * nx + np.arange(nx - 1)[None, :]).ravel()
        top_tris = np.column_stack([i, i + 1, i + nx + 1, i, i + nx + 1, i + nx]).reshape(-1, 3)
        # Wound the other way: the bottom faces down.
        triangles = np.vstack([top_tris, top_tris[:, ::-1] + n]).astype(np.int64)
        poly = _polydata(points, triangles[:0])
        # The points' own array, so updates write straight into it.
        vtk_points = vtk.vtkPoints()
        vtk_points.SetData(numpy_to_vtk(points, deep=False))
        poly.SetPoints(vtk_points)
        actor = _actor(poly, color)
        actor.GetProperty().SetInterpolationToFlat()
        # The light comes from the camera: a wall seen edge-on gets none and
        # went black. Some ambient keeps every wall in its colour.
        actor.GetProperty().SetAmbient(0.3)
        actor.GetProperty().SetDiffuse(0.75)
        if part_heights is not None:
            part = np.asarray(part_heights)[crop[0]:crop[1], crop[2]:crop[3]]
        else:
            part = np.full((len(rows), len(cols)), NO_PART)
        part = np.pad(part, 1, constant_values=NO_PART)
        reach = simulate.part_reach(part)
        # The bottom shows outside the part's footprint only (any corner on
        # the part: its own bottom closes that quad).
        on = part != NO_PART
        footprint = on[:-1, :-1] | on[:-1, 1:] | on[1:, 1:] | on[1:, :-1]
        visible = np.zeros((ny - 1, nx - 1), dtype=bool)
        # The Z drawn last, to redo only what a playback frame changed.
        drawn = np.full((ny, nx), np.nan)
        self._sim = {
            "points": points, "vtk_points": vtk_points, "poly": poly, "crop": crop,
            "reach": reach, "triangles": triangles, "bottom_ok": ~footprint,
            "visible": visible, "drawn": drawn, "cell": grid.cell,
            # The smooth surface (see _smooth_poly): built when playback
            # stops, for the stock as it is then (`version`).
            "version": 0, "smooth": None, "smooth_version": -1, "showing_smooth": False,
        }
        self._set_actor("sim", actor)
        self._apply_layers()
        self.update_simulation(stock)

    def update_simulation(self, stock, smooth=False):
        """Show `stock` as it is now. `smooth`: the smooth surface
        (_smooth_poly) instead of the grid's quads - for a stopped playback
        and the finished program; building it every frame would be too
        slow for the Pi."""
        sim = self._sim
        if sim is None:
            return
        r0, r1, c0, c1 = sim["crop"]
        h = stock.heights[r0:r1, c0:c1]
        cut = np.pad(np.where(h == NO_PART, 0.0, h), 1)
        sim["cut"] = cut
        # Drawn no lower than the part (or the part beside it): material
        # left is the layer between the part and the stock's top. Drawn
        # down to the bed instead, a thin layer left on an edge (a fillet)
        # made a full-height wall right beside the part's own, and the two
        # interleaved in stripes.
        z = np.maximum(cut, sim["reach"])
        drawn = sim["drawn"]
        changed = z != drawn
        if changed.any():
            n = z.size
            sim["points"][:n, 2] = z.ravel()
            # Only the rectangle a frame cut, one point wider all round (a
            # quad goes by its corners): the whole grid every frame was too
            # slow for the Pi.
            rows = np.flatnonzero(changed.any(axis=1))
            cols = np.flatnonzero(changed.any(axis=0))
            ny, nx = z.shape
            y0, y1 = max(0, rows[0] - 1), min(ny, rows[-1] + 2)
            x0, x1 = max(0, cols[0] - 1), min(nx, cols[-1] + 2)
            zw = z[y0:y1, x0:x1]
            states = simulate.surface_states(cut[y0:y1, x0:x1], sim["reach"][y0:y1, x0:x1])
            # The pad round the stock is its sides' foot: a quad there goes
            # by the stock's edge above it.
            if y0 == 0:
                states[0, :] = simulate.SURFACE_THROUGH
            if y1 == ny:
                states[-1, :] = simulate.SURFACE_THROUGH
            if x0 == 0:
                states[:, 0] = simulate.SURFACE_THROUGH
            if x1 == nx:
                states[:, -1] = simulate.SURFACE_THROUGH
            window = simulate.quad_states(zw, states) == simulate.SURFACE_STOCK
            visible = sim["visible"]
            redo = not np.array_equal(visible[y0:y1 - 1, x0:x1 - 1], window)
            visible[y0:y1 - 1, x0:x1 - 1] = window
            drawn[:] = z
            sim["version"] += 1
            sim["vtk_points"].Modified()
            if redo:
                self._set_sim_triangles()
        self._show_smooth(smooth)
        self._render()

    def _show_smooth(self, smooth):
        sim = self._sim
        actor = self._actors.get("sim")
        if actor is None:
            return
        if smooth and sim["smooth_version"] != sim["version"]:
            sim["smooth"] = self._smooth_poly()
            sim["smooth_version"] = sim["version"]
        smooth = smooth and sim["smooth"] is not None
        if smooth == sim["showing_smooth"] and not smooth:
            return
        actor.GetMapper().SetInputData(sim["smooth"] if smooth else sim["poly"])
        prop = actor.GetProperty()
        if smooth:
            prop.SetInterpolationToGouraud()
        else:
            prop.SetInterpolationToFlat()
        sim["showing_smooth"] = smooth

    def _smooth_poly(self):
        """The material left, smooth, for a stopped playback.

        The playback draws whole quads, each by its highest corner, so the
        edge of what's left follows the grid's staircase: saw teeth along a
        chamfer's band. Here the quads with material at a corner are cut
        instead along the zero line of simulate.material_field (how far the
        stock is above the part, or above the bed off it), interpolated
        along each edge. Across a band on a sloped face that height changes
        smoothly, so the edge comes out round. Down a wall it goes from the
        wall's height to about zero, so the cut lands at the wall's foot,
        where the quads end anyway: walls still reach the part or the bed.

        Point normals (Gouraud) then hide the facets of round walls, which
        showed as stripes with flat shading. Creases sharper than 50° (the
        stock's edges, the tabs) stay sharp."""
        sim = self._sim
        if "cut" not in sim:
            return None
        # Not blurred: a blurred height spreads past the walls (skirts round
        # the part, plates at the tabs' feet; tried).
        field = simulate.material_field(sim["cut"], sim["reach"])
        # The pad round the stock is its sides' foot: the sides go down to it.
        field[0, :] = field[-1, :] = field[:, 0] = field[:, -1] = -1e-3
        quads = ((field[:-1, :-1] > 0) | (field[:-1, 1:] > 0) | (field[1:, 1:] > 0)
                 | (field[1:, :-1] > 0)).ravel()
        if not quads.any():
            return None
        top = np.repeat(quads, 2)
        bottom = np.repeat(quads & sim["bottom_ok"].ravel(), 2)
        poly = _polydata(sim["points"], sim["triangles"][np.concatenate([top, bottom])])
        values = np.concatenate([field.ravel(), field.ravel()]).astype(np.float64)
        poly.GetPointData().SetScalars(numpy_to_vtk(values, deep=True))
        clip = vtk.vtkClipPolyData()
        clip.SetInputData(poly)
        clip.SetValue(0.0)
        normals = vtk.vtkPolyDataNormals()
        normals.SetInputConnection(clip.GetOutputPort())
        normals.SetFeatureAngle(50.0)
        normals.SplittingOn()
        normals.ConsistencyOff()
        normals.AutoOrientNormalsOff()
        normals.Update()
        out = vtk.vtkPolyData()
        out.ShallowCopy(normals.GetOutput())
        # The colour is the actor's, not the field's.
        out.GetPointData().SetScalars(None)
        return out

    def _set_sim_triangles(self):
        """Give VTK the triangles of the visible quads (two each, top and,
        outside the part's footprint, bottom). Only when that set changed:
        the cut-out frames mostly move points."""
        sim = self._sim
        top = sim["visible"].ravel()
        bottom = top & sim["bottom_ok"].ravel()
        keep = np.concatenate([np.repeat(top, 2), np.repeat(bottom, 2)])
        connectivity = sim["triangles"][keep].ravel()
        offsets = np.arange(0, connectivity.size + 1, 3, dtype=np.int64)
        polys = vtk.vtkCellArray()
        polys.SetData(numpy_to_vtkIdTypeArray(offsets, deep=True),
                      numpy_to_vtkIdTypeArray(connectivity, deep=True))
        sim["poly"].SetPolys(polys)
        sim["poly"].Modified()
    def set_tool_library(self, store):
        """Draw the playback tool with its bit and holder from `store`."""
        self._tool_library = store

    def set_show_tool_holder(self, shown):
        """Draw the playback tool's holder, or its bit alone."""
        self._show_tool_holder = bool(shown)
        # Redraw now (playback may be paused); the key includes the flag.
        last = getattr(self, "_last_tool", None)
        if last is not None and "tool" in self._actors:
            self.show_tool(*last)

    def set_smooth_lines(self, on):
        """Anti-aliased lines or not (Settings > 3D View > Smooth lines);
        a view not made yet reads the setting when it is."""
        if self._vtk is not None:
            tool_mesh.set_smooth_lines(self._vtk.GetRenderWindow(), on)
            self._render()

    def set_tool_transparency(self, percent):
        """How see-through the playback tool is (Settings > 3D View > Tools)."""
        self._tool_opacity = viewport_config.tool_opacity(percent)
        if "tool" in self._actors:
            self._actors["tool"].GetProperty().SetOpacity(self._tool_opacity)
            self._render()

    def show_tool(self, position, tool):
        if position is None or tool is None:
            self._set_actor("tool", None)
            self._render()
            return
        self._last_tool = (position, tool)
        library = self._tool_library.library if self._tool_library is not None else None
        key = (tool.number, tool.diameter, tool.kind, id(library), self._show_tool_holder)
        if "tool" not in self._actors or getattr(self, "_tool_key", None) != key:
            # The bit and holder from the tool library, as on the machine's
            # 3D view, as see-through as set in Settings > 3D View > Tools.
            if library is None:
                library = tool_library.default_library()
            parts = tool_mesh.resolved_parts(library, tool.number, tool.diameter,
                                             self._show_tool_holder)
            actor = tool_mesh.tool_actor(parts)
            actor.GetProperty().SetOpacity(self._tool_opacity)
            self._set_actor("tool", actor)
            self._tool_key = key
        self._actors["tool"].SetPosition(*position)
        self._render()

    def set_layers(self, part=True, stock=True, zeros=False, outline=True, paths=False, sim=False,
                   tool=False):
        """Which layers each step shows."""
        self._layers = dict(part=part, stock=stock, zeros=zeros, outline=outline, paths=paths,
                            sim=sim, tool=tool)
        self._apply_layers()
        self._render()

    def _apply_layers(self):
        """Show the layers set_layers asked for; also for an actor made
        after it (the simulated stock is rebuilt at each Play)."""
        layers = self._layers
        if not layers:
            return
        self._show_actor("part", layers["part"])
        self._show_actor("outline", layers["outline"])
        self._show_actor("stock", layers["stock"])
        for key in ("zeros", "ax", "ay", "az"):
            self._show_actor(key, layers["zeros"])
        for key in [k for k in self._actors if k.startswith("path:")]:
            self._show_actor(key, layers["paths"])
        self._show_actor("sim", layers["sim"])
        self._show_actor("tool", layers["tool"])

    def clear(self):
        for key in list(self._actors):
            self._set_actor(key, None)
        self._sim = None
        self._camera_set = False
        self._render()

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The setup wizard's 3D view of the machine being described
(machine_setup/shapes.py): built again at every change, with the parts
of the current step in the highlight colour (the motors on Motors, the
switches on Switches...), and moving: the axes sweep their travel, or
home one after the other in their homing order. Motors wear their axis'
colour (the axis gizmo's red X, green Y, blue Z) and the travel's lengths
are drawn as dimension lines beside the machine. Nothing is see-through,
and a drag orbits or zooms only: no pan, so the machine stays centred.

The VTK widget is made at the first show (as the ncCam view), so the
wizard can be built and tested without OpenGL; `animate=False` keeps
the machine still (tests, a slow machine)."""

import dataclasses
import math
import time

import vtk
from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .. import interface_config
from ..machine_setup import profile as prof
from ..machine_setup import shapes
from ..theme import (APP_BG, AXIS_X_COLOR, AXIS_Y_COLOR, AXIS_Z_COLOR, CAD_SKETCH_DIMENSION_COLOR,
                     MACHINE_BOUNDS_COLOR, MACHINE_PART_COLORS, NCCAM_BG_CENTER,
                     PANEL_BG, TEXT_COLOR, TEXT_MUTED, TEXT_STRONG)
from .icons import tinted_icon

_FRAME_MS = 40                  # 25 frames a second: smooth enough, light on the Pi
_SWEEP_S = 4.0                  # one axis' travel there and back
_HOME_S = 1.6                   # one homing step
_AXIS_COLORS = {"X": AXIS_X_COLOR, "Y": AXIS_Y_COLOR, "Z": AXIS_Z_COLOR}
# The dimensions drawn as the Design view's sketch dimensions (CAD Kernel
# plugin, sketch.py / view.py): thin line, filled arrowheads (length and
# half width as its _ARROW_LENGTH / _ARROW_HALF_WIDTH), the value on a
# chip in the middle of the line at a fixed size on screen.
_DIM_FONT_PX = 15
_NAME_FONT_PX = 13              # a motor's / switch's name, under the values
_HOME_ICON_PX = 18
_ARROW_HALF_WIDTH = 0.325       # of the arrowhead's length


def _rgb(color):
    # QColor reads a theme's names ("white") as well as "#rrggbb".
    c = QColor(color)
    return c.redF(), c.greenF(), c.blueF()


def _lines_actor(segments, colour):
    """One actor of straight `segments` [((x, y, z), (x, y, z))]."""
    points = vtk.vtkPoints()
    cells = vtk.vtkCellArray()
    for a, b in segments:
        cells.InsertNextCell(2)
        cells.InsertCellPoint(points.InsertNextPoint(*a))
        cells.InsertCellPoint(points.InsertNextPoint(*b))
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(cells)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_rgb(colour))
    actor.GetProperty().SetLineWidth(2.0)
    actor.GetProperty().LightingOff()
    actor.PickableOff()
    return actor


def dimensions(profile, part_list):
    """The travel's dimension lines: [(letter, length, segments, text_at,
    gap, arrowheads, ends)], the text in the middle of the line, each
    arrowhead three points with its tip on an extension line, `ends` the
    axis' directions [("-X", point), ("+X", point)] past the line's ends; placed with every axis at 0 (they move with the travel box: a
    fixed gantry's table carries it). Each line stands outside the whole
    machine, so no part hides it, with extension lines back to the travel
    box: X in front, Y on the right, Z at the back left corner."""
    travel = next((p for p in part_list if p.role == "travel"), None)
    if travel is None:
        return []
    lo = [travel.center[i] - travel.size[i] / 2 for i in range(3)]
    hi = [travel.center[i] + travel.size[i] / 2 for i in range(3)]
    b = shapes.bounds(part_list)
    # (letter, the world direction it is drawn along): a lathe's Z runs
    # along the world X, its X along the world Y (shapes._lathe).
    along = [("Z", 0), ("X", 1)] if prof.is_lathe(profile) else [("X", 0), ("Y", 1), ("Z", 2)]
    # Sized from the whole machine, as the camera frames it: a mill's
    # short travel gave lines and texts too small to read.
    gap = text_height(part_list) / 0.7
    out = []
    for letter, i in along:
        axis = prof.axis(profile, letter)
        if axis is None or travel.size[i] <= 0 or gap <= 0:
            continue
        tick = gap * 0.4                # extension lines run a little past the line
        if i == 0:      # in front of the machine, at the travel's floor
            y, z = b[2] - gap, lo[2]
            segs = [((lo[0], y, z), (hi[0], y, z)),
                    ((lo[0], lo[1], z), (lo[0], y - tick, z)), ((hi[0], lo[1], z), (hi[0], y - tick, z))]
            side = (0.0, 1.0, 0.0)          # the arrowheads lie in the extension lines' plane
        elif i == 1:    # right of the machine
            x, z = b[1] + gap, lo[2]
            segs = [((x, lo[1], z), (x, hi[1], z)),
                    ((hi[0], lo[1], z), (x + tick, lo[1], z)), ((hi[0], hi[1], z), (x + tick, hi[1], z))]
            side = (1.0, 0.0, 0.0)
        else:           # back left: the front corners hold the home switches and Y's line
            x, y = b[0] - gap, hi[1]
            segs = [((x, y, lo[2]), (x, y, hi[2])),
                    ((lo[0], y, lo[2]), (x - tick, y, lo[2])), ((lo[0], y, hi[2]), (x - tick, y, hi[2]))]
            side = (1.0, 0.0, 0.0)
        a, b2 = segs[0]
        text = tuple((a[k] + b2[k]) / 2 for k in range(3))
        size = gap * 0.45
        arrows = [_arrowhead(a, b2, size, side), _arrowhead(b2, a, size, side)]
        # The line runs from the axis' lowest position to its highest
        # (world + is the axis' + for every type, shapes.py).
        t = [(b2[k] - a[k]) / travel.size[i] for k in range(3)]
        ends = [(f"-{letter}", tuple(a[k] - t[k] * gap * 0.9 for k in range(3))),
                (f"+{letter}", tuple(b2[k] + t[k] * gap * 0.9 for k in range(3)))]
        out.append((letter, axis["max"] - axis["min"], segs, text, gap, arrows, ends))
    return out


def _arrowhead(tip, toward, size, side):
    """A filled arrowhead at `tip`, pointing away from `toward`, `size`
    long, its width along `side` (a unit vector across the line)."""
    length = math.dist(tip, toward)
    if length < 1e-12:
        return None
    t = [(tip[k] - toward[k]) / length for k in range(3)]
    size = min(size, length / 3)            # a short travel keeps a line between its heads
    base = [tip[k] - t[k] * size for k in range(3)]
    half = size * _ARROW_HALF_WIDTH
    return (tuple(tip), tuple(base[k] + side[k] * half for k in range(3)),
            tuple(base[k] - side[k] * half for k in range(3)))


def _triangles_actor(triangles, colour):
    points = vtk.vtkPoints()
    cells = vtk.vtkCellArray()
    for triangle in triangles:
        if triangle is not None:
            cells.InsertNextCell(3, [points.InsertNextPoint(*p) for p in triangle])
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetPolys(cells)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_rgb(colour))
    actor.GetProperty().LightingOff()
    actor.PickableOff()
    return actor


def _chip_text(text, size=None, colour=None):
    """A dimension's value as the Design view draws it, and the motors' /
    switches' names: bold, a fixed size on screen (3D text grew huge when
    zoomed in), centred on a solid panel-colour chip that breaks the line.
    In the text layer, so no part cuts into it or leaves ghost letters."""
    actor = vtk.vtkBillboardTextActor3D()
    actor.SetInput(text)
    prop = actor.GetTextProperty()
    prop.SetFontSize(size or _DIM_FONT_PX)
    prop.SetBold(True)
    prop.SetColor(*_rgb(colour or TEXT_STRONG))
    prop.SetBackgroundColor(*_rgb(PANEL_BG))
    prop.SetBackgroundOpacity(1.0)
    prop.SetFrame(False)
    prop.SetJustificationToCentered()
    prop.SetVerticalJustificationToCentered()
    actor.PickableOff()
    return actor


def home_point(profile, part_list):
    """Where the tool is once homed (each axis at its final position), in
    the travel box's frame with every axis at 0, or None."""
    travel = next((p for p in part_list if p.role == "travel"), None)
    if travel is None:
        return None
    along = [("Z", 0), ("X", 1)] if prof.is_lathe(profile) else [("X", 0), ("Y", 1), ("Z", 2)]
    point = list(travel.center)
    for letter, i in along:
        axis = prof.axis(profile, letter)
        if axis is None:
            continue
        home = min(max(axis["home"]["final_position"], axis["min"]), axis["max"])
        point[i] = travel.center[i] + home - (axis["min"] + axis["max"]) / 2
    return tuple(point)


def view_buttons(buttons):
    """The mouse buttons' drags in this view: orbit and zoom only. A pan
    takes the machine out of the middle of this small view, which has no
    Fit button to bring it back; the pan button orbits instead."""
    return {button: ("orbit" if action == "pan" else action) for button, action in buttons.items()}


def text_height(part_list):
    """The names' and lengths' height: the same size on screen for any
    machine (the view frames the whole machine)."""
    b = shapes.bounds(part_list)
    return max(b[1] - b[0], b[3] - b[2], b[5] - b[4], 0.0) * 0.035


def length_text(letter, length, units):
    """ "X 1300 mm": a dimension line's text."""
    if units == "mm":
        return f"{letter} {length:.0f} mm"
    return f"{letter} {f'{length:.2f}'.rstrip('0').rstrip('.')} in"


def _source(part):
    if part.kind == "cylinder":
        radius, height = part.size
        src = vtk.vtkCylinderSource()
        src.SetRadius(radius)
        src.SetHeight(height)
        src.SetResolution(32)
        src.SetCenter(0, 0, 0)
        tf = vtk.vtkTransform()
        tf.Translate(*part.center)
        # vtkCylinderSource is along Y.
        if part.axis == "z":
            tf.RotateX(90)
        elif part.axis == "x":
            tf.RotateZ(90)
        out = vtk.vtkTransformPolyDataFilter()
        out.SetInputConnection(src.GetOutputPort())
        out.SetTransform(tf)
        return out
    if part.kind == "outline":
        # The box's 12 edges. (Feature edges of a vtkCubeSource found
        # none: its faces share no points, so the travel box was never
        # drawn.)
        src = vtk.vtkOutlineSource()
        src.SetBounds(*(v for i in range(3) for v in (part.center[i] - part.size[i] / 2,
                                                         part.center[i] + part.size[i] / 2)))
        return src
    src = vtk.vtkCubeSource()
    src.SetXLength(max(part.size[0], 1e-3))
    src.SetYLength(max(part.size[1], 1e-3))
    src.SetZLength(max(part.size[2], 1e-3))
    src.SetCenter(*part.center)
    return src


class MachinePreview(QWidget):
    """set_profile(), set_focus(role), set_motion("sweep" / "home" / "still")."""

    def __init__(self, parent=None, animate=True):
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._hint = QLabel("3D view")
        self._hint.setStyleSheet(f"color: {TEXT_MUTED};")
        self._layout.addWidget(self._hint)
        self._vtk = None
        self._initializing = False
        self._renderer = None
        self._texts = None
        self._style = None
        self._shut_down = False
        self._profile = None
        self._parts = []
        self._actors = []            # (part, actor)
        self._labels = []            # (part, chip text) over the motors / switches
        self._label_height = 1.0     # their spacing from the part (world units)
        self._rings = []             # (motor part, outline actor) shown round the step's motors
        self._dims = []              # (travel part, actor, (x, y, z)): the dimensions
        self._dim_reach = 0.0        # how far they stand out of the parts, for fit()
        self._focus = ""
        self._focus_joint = -1
        self._motion = "still"
        self._camera_set = False
        self._animate = animate
        self._t0 = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(_FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self._caption = QLabel("", self)
        self._caption.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent; font-size: 13px;")
        self._caption.move(12, 10)
        # Home (each axis at its final position): the app's home icon, a
        # Qt label over the view moved to that point after every render,
        # since VTK has no picture of a fixed size on screen.
        self._home = QLabel(self)
        self._home.setPixmap(tinted_icon("home.svg", MACHINE_PART_COLORS["highlight"], _HOME_ICON_PX)
                             .pixmap(_HOME_ICON_PX, _HOME_ICON_PX))
        self._home.setFixedSize(_HOME_ICON_PX + 8, _HOME_ICON_PX + 8)
        self._home.setAlignment(Qt.AlignCenter)
        self._home.setStyleSheet(f"background: {PANEL_BG}; border: 1px solid {MACHINE_PART_COLORS['highlight']};"
                                 f" border-radius: {(_HOME_ICON_PX + 8) // 2}px;")
        self._home.setToolTip("Home: where the machine is once homed")
        self._home.hide()
        self._home_travel = None
        self._home_base = None        # the home point with every axis at 0
        self._home_at = None          # and where it is now
        self._home_pending = False

    # -- the VTK side --------------------------------------------------------

    def initialize(self):
        # Making the GL widget sends this widget a show event again (it
        # calls initialize): a second VTK view built inside the first
        # crashes VTK, so the inner call does nothing.
        if self._vtk is not None or self._shut_down or self._initializing:
            return
        self._initializing = True
        try:
            self._initialize()
        finally:
            self._initializing = False

    def _initialize(self):
        from .vtk_gl_widget import make_vtk_widget  # noqa: PLC0415
        from .viewport3d import ModalInteractorStyle  # noqa: PLC0415

        self._vtk = make_vtk_widget(self)
        self._hint.hide()
        self._layout.addWidget(self._vtk)
        self._renderer = vtk.vtkRenderer()
        self._renderer.SetBackground(*_rgb(NCCAM_BG_CENTER))
        self._renderer.SetBackground2(*_rgb(APP_BG))
        self._renderer.GradientBackgroundOn()
        # Names and lengths in a layer over the machine, with the same
        # camera: a frame rail or a gantry leg never hides them.
        self._texts = vtk.vtkRenderer()
        self._texts.SetLayer(1)
        self._texts.InteractiveOff()        # drags turn the machine's renderer
        self._texts.SetActiveCamera(self._renderer.GetActiveCamera())
        self._vtk.GetRenderWindow().SetNumberOfLayers(2)
        self._vtk.GetRenderWindow().AddRenderer(self._renderer)
        self._vtk.GetRenderWindow().AddRenderer(self._texts)
        interactor = self._vtk.GetRenderWindow().GetInteractor()
        self._style = ModalInteractorStyle(view_buttons(interface_config.mouse_buttons()))
        interactor.SetInteractorStyle(self._style)
        self._vtk.installEventFilter(self)
        interactor.Initialize()
        # After every frame (a drag, a zoom, the motion), not during it.
        self._renderer.AddObserver("EndEvent", self._home_soon)
        self._caption.raise_()
        self._home.raise_()
        self._rebuild()

    def eventFilter(self, watched, event):
        if watched is self._vtk and self._style is not None and event.type() == QEvent.MouseButtonPress:
            from .viewport3d import press_is_touch  # noqa: PLC0415

            self._style.touch = press_is_touch(event)
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        super().showEvent(event)
        self.initialize()
        if self._animate and self._motion != "still":
            self._timer.start()
        self._render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._vtk is not None:
            self._home_soon()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def shutdown(self):
        """Release the OpenGL window before the dialog goes."""
        self._timer.stop()
        self._shut_down = True
        if self._vtk is not None:
            self._style.shutdown()
            self._vtk.setUpdatesEnabled(False)
            self._vtk.Finalize()

    def _render(self):
        if self._vtk is not None and self._vtk.isVisible() and not self._shut_down:
            self._vtk.Render()

    # -- what is shown -----------------------------------------------------------

    def set_profile(self, profile):
        """Draw `profile` (a raw wizard dict: drawn only while it holds
        together; the last good machine stays otherwise)."""
        try:
            clean = prof.clean(profile)
            new_parts = shapes.parts(clean)
        except (prof.ProfileError, ValueError, KeyError):
            return
        refit = self._profile is None or (clean["type"], [(a["letter"], a["min"], a["max"]) for a in clean["axes"]]) \
            != (self._profile["type"], [(a["letter"], a["min"], a["max"]) for a in self._profile["axes"]])
        self._profile = clean
        self._parts = new_parts
        self._rebuild(refit)

    def set_focus(self, role, joint=-1, caption=""):
        """Parts of `role` in the highlight colour ("" none); with `joint`
        only that joint's motor / switch."""
        self._focus, self._focus_joint = role, joint
        self._caption.setText(caption)
        self._caption.adjustSize()
        self._colour()
        self._render()

    def set_motion(self, motion):
        self._motion = motion
        self._t0 = time.monotonic()
        if self._animate and motion != "still" and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()
            self._move(self._rest_values())

    def parts(self):
        return list(self._parts)

    def _rebuild(self, refit=False):
        if self._renderer is None:
            return
        for _part, actor in self._actors + self._rings:
            self._renderer.RemoveActor(actor)
        for _part, actor in self._labels:
            self._texts.RemoveActor(actor)
        for _part, actor, _at in self._dims:
            self._renderer.RemoveActor(actor)
            self._texts.RemoveActor(actor)
        self._actors, self._labels, self._rings, self._dims = [], [], [], []
        travel = next((p for p in self._parts if p.role == "travel"), None)
        self._label_height = text_height(self._parts) if self._parts else 1.0
        for part in self._parts:
            mapper = vtk.vtkPolyDataMapper()
            # The source held in a name until it is connected: freed in
            # the middle of `_source(part).GetOutputPort()`, its port
            # pointed at nothing and VTK crashed.
            source = _source(part)
            mapper.SetInputConnection(source.GetOutputPort())
            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            if part.kind == "outline":
                actor.GetProperty().SetLineWidth(1.5)
                actor.GetProperty().LightingOff()
            self._renderer.AddActor(actor)
            self._actors.append((part, actor))
            if part.role == "motor":
                # The step's motors are ringed by an outline a little
                # larger than them: they keep their axis colour, and a
                # cube's own edges would show its triangles.
                ring_source = _source(dataclasses.replace(part, kind="outline", size=tuple(v * 1.25 for v in part.size)))
                ring_mapper = vtk.vtkPolyDataMapper()
                ring_mapper.SetInputConnection(ring_source.GetOutputPort())
                ring = vtk.vtkActor()
                ring.SetMapper(ring_mapper)
                ring.GetProperty().SetColor(*_rgb(MACHINE_PART_COLORS["highlight"]))
                ring.GetProperty().SetLineWidth(3.0)
                ring.GetProperty().LightingOff()
                ring.PickableOff()
                self._renderer.AddActor(ring)
                self._rings.append((part, ring))
            if part.role in ("motor", "switch"):
                label = _chip_text(part.name.split(" ", 1)[1], _NAME_FONT_PX)
                self._texts.AddActor(label)
                self._labels.append((part, label))
        self._dim_reach = 0.0
        self._home_travel = travel
        self._home_base = home_point(self._profile, self._parts) if self._profile is not None else None
        if self._profile is not None:
            for letter, length, segs, at, gap, arrows, ends in dimensions(self._profile, self._parts):
                text = _chip_text(length_text(letter, length, self._profile["units"]))
                lines = _lines_actor(segs, CAD_SKETCH_DIMENSION_COLOR)
                lines.GetProperty().SetLineWidth(1.5)
                heads = _triangles_actor(arrows, CAD_SKETCH_DIMENSION_COLOR)
                for actor in (lines, heads):
                    self._renderer.AddActor(actor)
                self._texts.AddActor(text)
                self._dims += [(travel, lines, (0.0, 0.0, 0.0)), (travel, heads, (0.0, 0.0, 0.0)), (travel, text, at)]
                # Which way is + and which - : in the axis' colour, as the
                # axis gizmo and the position readout.
                for sign_text, point in ends:
                    sign = _chip_text(sign_text, _DIM_FONT_PX, _AXIS_COLORS.get(letter))
                    self._texts.AddActor(sign)
                    self._dims.append((travel, sign, point))
                self._dim_reach = max(self._dim_reach, gap * 1.5)
        self._colour()
        self._move(self._rest_values())
        if refit or not self._camera_set:
            self.fit()
        self._render()

    def _colour(self):
        # Solid colours only: see-through parts were hard to read. The
        # step's parts get the highlight colour (switches) or a highlight
        # outline (motors, which keep their axis colour).
        for part, actor in self._actors:
            hit = bool(self._focus) and part.role == self._focus \
                and (self._focus_joint < 0 or part.joint == self._focus_joint)
            prop = actor.GetProperty()
            if part.role == "motor":
                colour = _AXIS_COLORS.get(part.letter, MACHINE_PART_COLORS["motor"])
            elif part.role == "travel":
                # The main 3D view's machine-bounds blue, whatever the
                # step; bolder on Travel.
                colour = MACHINE_BOUNDS_COLOR
                prop.SetLineWidth(2.5 if hit else 1.5)
            elif hit:
                colour = MACHINE_PART_COLORS["highlight"]
            else:
                colour = MACHINE_PART_COLORS.get(part.role, MACHINE_PART_COLORS["frame"])
            prop.SetColor(*_rgb(colour))
        for part, ring in self._rings:
            ring.SetVisibility(self._focus == "motor" and (self._focus_joint < 0 or part.joint == self._focus_joint))
        for part, label in self._labels:
            label.SetVisibility(self._focus in ("motor", "switch") and part.role == self._focus)

    def _label_offset(self, part, height):
        """Where a part's name sits from its centre: over a motor; out of
        the travel box for a switch, each axis its own way, since the
        home switches often meet at one corner (X1, Y1 and Z)."""
        up = part.size[2] * 0.6 + height * 0.7
        if part.role != "switch" or prof.is_lathe(self._profile or {"type": ""}):
            return 0.0, 0.0, up
        travel = next((p for p in self._parts if p.role == "travel"), None)
        out = height * 1.4
        if part.letter == "X":
            return 0.0, -out, 0.0
        if part.letter == "Y":
            side = -1.0 if travel is None or part.center[0] <= travel.center[0] else 1.0
            return side * out * 1.3, 0.0, 0.0
        return 0.0, 0.0, up

    def fit(self):
        if self._renderer is None or not self._parts:
            return
        lo_x, hi_x, lo_y, hi_y, lo_z, hi_z = shapes.bounds(self._parts, self._rest_values())
        # Room for the dimension lines, which stand out of the machine.
        lo_x, hi_x, lo_y = lo_x - self._dim_reach, hi_x + self._dim_reach, lo_y - self._dim_reach
        self._renderer.ResetCamera(lo_x, hi_x, lo_y, hi_y, lo_z, hi_z)
        camera = self._renderer.GetActiveCamera()
        focal = camera.GetFocalPoint()
        dist = camera.GetDistance()
        # From the front-right, a little above: X right, Y away, Z up.
        camera.SetPosition(focal[0] + dist * 0.55, focal[1] - dist * 0.7, focal[2] + dist * 0.55)
        camera.SetViewUp(0, 0, 1)
        self._renderer.ResetCamera(lo_x, hi_x, lo_y, hi_y, lo_z, hi_z)
        camera.Dolly(1.15)
        self._renderer.ResetCameraClippingRange()
        self._camera_set = True

    # -- motion ----------------------------------------------------------------------

    def _rest_values(self):
        """Every axis in the middle of its travel (Z at the top)."""
        if self._profile is None:
            return {}
        values = {}
        for axis in self._profile["axes"]:
            values[axis["letter"]] = axis["max"] if axis["letter"] == "Z" and not prof.is_lathe(self._profile) \
                else (axis["min"] + axis["max"]) / 2
        return values

    def axis_values(self, t):
        """{letter: value} at `t` seconds into the current motion."""
        values = self._rest_values()
        if self._profile is None or self._motion == "still":
            return values
        axes = self._profile["axes"]
        if self._motion == "sweep":
            n = int(t // _SWEEP_S) % len(axes)
            axis = axes[n]
            phase = (t % _SWEEP_S) / _SWEEP_S
            s = (1 - math.cos(phase * 2 * math.pi)) / 2           # 0 -> 1 -> 0
            mid = values[axis["letter"]]
            target = axis["min"] if abs(mid - axis["min"]) > abs(mid - axis["max"]) else axis["max"]
            values[axis["letter"]] = mid + (target - mid) * s
            return values
        # Homing: each sequence in order goes to its switch, then to its
        # final position; Z first by its own order, like LinuxCNC.
        order = sorted({abs(a["home"]["sequence"]) for a in axes})
        steps = len(order) * 2 + 1
        k = int(t // _HOME_S) % steps
        frac = min(1.0, (t % _HOME_S) / (_HOME_S * 0.8))
        for axis in axes:
            letter, home = axis["letter"], axis["home"]
            seq = order.index(abs(home["sequence"]))
            start = values[letter]
            switch = min(max(home["switch_position"], axis["min"]), axis["max"])
            final = home["final_position"]
            if k < seq * 2:
                v = start
            elif k == seq * 2:
                v = start + (switch - start) * frac
            elif k == seq * 2 + 1:
                v = switch + (final - switch) * frac
            else:
                v = final
            values[letter] = v
        return values

    def _tick(self):
        if self._shut_down or not self.isVisible():
            self._timer.stop()
            return
        self._move(self.axis_values(time.monotonic() - self._t0))
        self._render()

    def _move(self, values):
        for part, actor in self._actors:
            actor.SetPosition(*shapes.offset(part, values))
        for part, ring in self._rings:
            ring.SetPosition(*shapes.offset(part, values))
        for part, label in self._labels:
            dx, dy, dz = shapes.offset(part, values)
            ox, oy, oz = self._label_offset(part, self._label_height)
            c = part.center
            label.SetPosition(c[0] + dx + ox, c[1] + dy + oy, c[2] + dz + oz)
        for travel, actor, base in self._dims:
            dx, dy, dz = shapes.offset(travel, values)
            actor.SetPosition(base[0] + dx, base[1] + dy, base[2] + dz)
        if self._home_base is not None and self._home_travel is not None:
            off = shapes.offset(self._home_travel, values)
            self._home_at = tuple(self._home_base[k] + off[k] for k in range(3))
        else:
            self._home_at = None

    def _home_soon(self, _obj=None, _event=None):
        if not self._home_pending:
            self._home_pending = True
            QTimer.singleShot(0, self._place_home)

    def _place_home(self):
        """The home icon over its point (VTK's display pixels: device
        pixels from the bottom left)."""
        self._home_pending = False
        if self._shut_down or self._vtk is None or self._home_at is None or self._renderer is None:
            self._home.hide()
            return
        self._renderer.SetWorldPoint(*self._home_at, 1.0)
        self._renderer.WorldToDisplay()
        dx, dy, depth = self._renderer.GetDisplayPoint()
        ratio = self._vtk.devicePixelRatioF() or 1.0
        height = self._vtk.GetRenderWindow().GetSize()[1]
        at = self._vtk.mapTo(self, QPoint(int(round(dx / ratio)), int(round((height - dy) / ratio))))
        inside = 0.0 <= depth <= 1.0 and self._vtk.geometry().contains(at)
        self._home.move(at.x() - self._home.width() // 2, at.y() - self._home.height() // 2)
        self._home.setVisible(inside)

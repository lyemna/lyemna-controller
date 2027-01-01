# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The CAD kernel plugin's 3D view of the kernel's exact model.

It moves like the machine's 3D view (viewport3d.py): the same interactor
style (mouse presets from Settings > Interface) and overlays - Top /
Front / Side / Perspective at the top, Orbit / Pan / Zoom / Fit / Reset on
the left. A CAD look otherwise: a plain background, a simple grid (10 mm
lines, every 5th brighter, no numbers) over the plate with 0 at its
front-left corner, and an orientation gizmo in the bottom-left corner
that turns with the camera.

An empty part (set_scene(empty=True)): the grid is centred on the origin
and the three origin planes (XY, XZ, YZ) show as translucent squares, as in
a CAD program; they also show while picking where to sketch.

Sketching (sketcher.py drives it):
- set_input_mode("face"): what is under the mouse lights up (an origin
  plane or a face of the part); a tap (no drag) emits planeChosen("XY" /
  "XZ" / "YZ") or facePicked(face index, the kernel's face table);
  dragging still orbits.
- begin_sketch(plane): the camera looks straight at the plane
  (orthographic), a 10 mm grid is drawn on it, and the left button draws:
  presses and moves become planePressed / planeMoved in the plane's (u, v)
  mm. The wheel and the middle / right buttons still zoom and pan.
- set_sketch_drawing(...): the sketch's entities, the rubber band and the
  snap marker, given as world polylines; construction lines in their own
  colour, and the shapes' points as dots.

Outside any tool (input mode None) the view selects: the point (an edge's
end), edge, face or origin plane under the pointer lights up, a tap
selects it (selectionChanged), a tap on nothing clears it. A floating
panel (add_overlay, sketch_panel.py) sits in the top-right corner.

The VTK widget is made the first time the view is shown, so building the
page (and the tests) needs no OpenGL.
"""

import math

import numpy as np
import vtk
from PySide6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QRegion
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from cnc_ui import design_view_config, interface_config
from cnc_ui.theme import (
    ACCENT,
    TEXT_COLOR,
    APP_BG,
    BORDER,
    GRID_MINOR_COLOR,
    MACHINE_BOUNDS_COLOR,
    START_LINE_ORANGE,
    AXIS_X_COLOR,
    AXIS_Y_COLOR,
    AXIS_Z_COLOR,
    CAD_CONSTRUCTION_COLOR,
    CAD_CUT_PREVIEW_COLOR,
    CAD_CUT_PREVIEW_OPACITY,
    CAD_DIMENSION_CHIP_OPACITY,
    CAD_EDGE_COLOR,
    CAD_PLANE_COLOR,
    CAD_PLANE_HOVER_COLOR,
    CAD_SKETCH_COLORS,
    CAD_SKETCH_CONSTRAINT_COLOR,
    CAD_SKETCH_DIMENSION_COLOR,
    CAD_SKETCH_FILL_COLOR,
    CAD_SKETCH_FILL_OPACITY,
    CAD_SIDE_OPACITY,
    CAD_SKETCH_SELECTED_COLOR,
    cad_sketch_halo,
    DISABLED_TEXT,
    NCCAM_PART_COLOR,
    PANEL_BG,
    PANEL_STYLE,
    STATUS_HIGH,
    TEXT_MUTED,
    TEXT_STRONG,
    TOGGLE_STYLE,
)
from cnc_ui.widgets.nccam_view import _polydata, _polylines

from .look import apply_look, look_colors

_BUTTON = 60                 # the machine view's BTN_SQUARE_SIZE
# Text over the 3D view: an opaque chip. A see-through label on the OpenGL
# view kept its old text under the new one (a smear of coordinates while
# drawing), as nothing repaints the GL picture behind a child widget.
_OVERLAY_TEXT = (f"color: {TEXT_MUTED}; background-color: {PANEL_BG}; border: 1px solid {BORDER}; "
                 "border-radius: 4px; padding: 1px 5px; font-size: 12px;")
_VIEWS = ("Top", "Front", "Side", "Perspective")
_NAV = ("Orbit", "Pan", "Zoom")
_TIPS = {
    "Top": "Top view", "Front": "Front view", "Side": "Side view",
    "Perspective": "Perspective 3D view", "Orbit": "Orbit the camera around the part",
    "Pan": "Pan the camera", "Zoom": "Zoom the camera",
}
_ICON_FILES = {
    "Top": "view_top.svg", "Front": "view_front.svg", "Side": "view_side.svg",
    "Perspective": "view_perspective.svg", "Orbit": "orbit.svg", "Pan": "pan.svg",
    "Zoom": "zoom.svg", "Fit": "fit.svg", "Reset": "reset.svg", "Numbers": "numbers.svg",
}
# Touch layouts: the view bar's and the navigation column's icon buttons
# (at least 34 px tall, as every touch button).
_TOUCH_VIEW_BUTTON = (56, 40)
_TOUCH_NAV_BUTTON = (_BUTTON, _BUTTON - 14)
_TOUCH_ICON_PX = 24


def _view_icons(touch_size):
    """(icon loader, button size, icon px): the view buttons as icons, as
    the machine view's. Desktop (mouse): its icon buttons' size; a touch
    layout: `touch_size`, big enough for a finger. None on a controller
    without the icons (text buttons, as before)."""
    try:
        from cnc_ui.widgets.icons import icon
        from cnc_ui.widgets.viewport3d import ICON_BUTTON_SIZE, ICON_PX
    except ImportError:
        return None
    is_desktop = getattr(interface_config, "is_desktop", None)
    if is_desktop is not None and is_desktop():
        return icon, ICON_BUTTON_SIZE, ICON_PX
    return icon, touch_size, _TOUCH_ICON_PX


def _as_icon(button, name, icons):
    """`button` as its icon, its name and tip in the tooltip."""
    icon, size, px = icons
    themed = icon(_ICON_FILES[name])
    if themed is None:
        return
    button.setText("")
    button.setIcon(themed)
    button.setIconSize(QSize(px, px))
    button.setFixedSize(*size)
    tip = button.toolTip() or _TIPS.get(name, "")
    button.setToolTip(f"{name}: {tip}" if tip else name)
# The actors in the sketch colour (Settings > Design > Viewport > Sketch
# Colour); each of lines has a wider "<key>_halo" under it.
# {actor: px added to the setting's thickness}
_SKETCH_LINES = {"sketch": 0.0, "finished_sketch": 0.0, "node_sketch": 0.0, "browser_sketches": -0.5}
_HALO_PX = 2.0               # px wider than its line

# The grid fills the view at any zoom: about _GRID_CELLS minor cells across
# it (1, 2 or 5 x 10^n mm, a major line every 5), out to _GRID_REACH view
# widths around the point looked at, built again when the zoom changes
# its cell or the view moves out of it.
_GRID_CELLS = 24
_GRID_REACH = 3.0
_GRID_MAJOR = 5
_GRID_Z = -0.05              # mm: just under the XY plane (sketches on it stay on top)


def _rgb(color):
    c = QColor(color)
    return c.redF(), c.greenF(), c.blueF()


def _middle(line):
    """The point halfway along a polyline (N, 3)."""
    line = np.asarray(line, dtype=float)
    steps = np.linalg.norm(np.diff(line, axis=0), axis=1)
    total = float(steps.sum())
    if total <= 0.0:
        return tuple(float(c) for c in line[0])
    run = np.concatenate(([0.0], np.cumsum(steps)))
    k = min(int(np.searchsorted(run, total / 2) - 1), len(steps) - 1)
    k = max(k, 0)
    share = (total / 2 - run[k]) / steps[k] if steps[k] > 0 else 0.0
    return tuple(float(c) for c in line[k] + share * (line[k + 1] - line[k]))


def _segment_style(index, count, vertical):
    """The machine view's segmented buttons: rounded only at the ends."""
    if count == 1:
        return TOGGLE_STYLE
    if index not in (0, count - 1):
        return TOGGLE_STYLE + "QPushButton, QPushButton:checked, QPushButton:hover { border-radius: 0px; }"
    if vertical:
        corner = "top" if index == 0 else "bottom"
        return TOGGLE_STYLE + (f"QPushButton {{ border-radius: 1px; border-{corner}-left-radius: 4px; "
                               f"border-{corner}-right-radius: 4px; }}")
    side = "left" if index == 0 else "right"
    return TOGGLE_STYLE + (f"QPushButton {{ border-radius: 1px; border-top-{side}-radius: 4px; "
                           f"border-bottom-{side}-radius: 4px; }}")


_TAP_PIXELS = 6
# How near (screen px, before device scaling) a tap must be to an edge to
# pick it: a fingertip's width on the touch screen, more than a mouse needs.
_EDGE_PICK_PIXELS = 12
_PLANE_SIZE = 15.0          # mm: the origin planes' squares, from the origin
# An empty part's view at start: this many mm across, centred on the
# planes, so they show small with the grid round them (framing the planes
# themselves filled the view with them).
_START_VIEW = 60.0
_START_VIEW_BOX = tuple(v for _ in range(3)
                        for v in (_PLANE_SIZE / 2 - _START_VIEW / 2, _PLANE_SIZE / 2 + _START_VIEW / 2))
_PLANE_OPACITY = 0.35        # their fill; the border is opaque
_PLANE_BORDER_WIDTH = 2.5    # px
# The drag arrow (Extrude's distance, Offset Plane's): its shaft and head
# as parts of its length, the length as a part of the part's size, and how
# near (px) a press must be to take it.
_ARROW_HEAD = 0.18
_ARROW_CONE_RADIUS = 0.06   # x its length
_ARROW_WIDTH = 2.0         # px: the shaft
# The planes in the corner gizmo: squares this long (the axes are 1).
_GIZMO_PLANE = 0.7
# The orientation gizmo's square, in px: the same size whatever the view's
# (VTK sizes it as a fraction of the view, so it shrank with the view,
# under the Nodes graph or in a narrow window).
_GIZMO_PX = 160
# The axes at the origin: line width (px), cone length (x the axis) and
# cone radius (VTK's scale of the cone).
_ORIGIN_AXIS_WIDTH = 1.5
_ORIGIN_TIP = 0.1
_ORIGIN_CONE_RADIUS = 0.3
# An origin plane hovered (fill opacity) or selected (fill opacity) in the
# view: a square centred on the origin; the border is opaque.
_PICKED_PLANE_OPACITY = 0.3
_PICKED_PLANE_BORDER = 2.5   # px
_ARROW_GRAB_PIXELS = 22
# The origin planes: name -> the square's corners, from the origin out
# along the plane's two positive axes (as CAD programs show them): XY to
# (1, 1, 0), XZ to (1, 0, 1), YZ to (0, 1, 1), times _PLANE_SIZE.
_PLANES = {
    "XY": ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)),
    "XZ": ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)),
    "YZ": ((0, 0, 0), (0, 1, 0), (0, 1, 1), (0, 0, 1)),
}


def grid_near(camera, aspect, z):
    """How far along the view the nearest ground (the plane at height z)
    the view shows is: where the rays through the view's corners and the
    middle of its bottom edge meet the plane, the nearest; None when none
    of them do (looking up, or level)."""
    position = np.array(camera.GetPosition(), dtype=float)
    ahead = np.array(camera.GetFocalPoint(), dtype=float) - position
    length = np.linalg.norm(ahead)
    if length < 1e-12:
        return None
    ahead /= length
    up = np.array(camera.GetViewUp(), dtype=float)
    up -= ahead * up.dot(ahead)
    up /= np.linalg.norm(up) or 1.0
    right = np.cross(ahead, up)
    corners = ((-1, -1), (1, -1), (0, -1), (-1, 1), (1, 1))
    depths = []
    for sx, sy in corners:
        if camera.GetParallelProjection():
            scale = camera.GetParallelScale()
            start, ray = position + right * sx * scale * aspect + up * sy * scale, ahead
        else:
            t = np.tan(np.radians(camera.GetViewAngle() / 2.0))
            start, ray = position, ahead + up * sy * t + right * sx * t * aspect
        if abs(ray[2]) < 1e-12:
            continue
        s = (z - start[2]) / ray[2]
        if s > 0:
            depths.append(s * ray.dot(ahead))
    positive = [d for d in depths if d > 0]
    return min(positive) if positive else None


def grid_cell(raw):
    """The grid's cell for a wanted size (mm): 1, 2 or 5 x 10^n, at least
    `raw`, from 0.1 mm to 10 m."""
    raw = min(max(float(raw), 0.1), 10000.0)
    base = 10.0 ** np.floor(np.log10(raw))
    for step in (1.0, 2.0, 5.0, 10.0):
        if base * step >= raw - 1e-9:
            return float(base * step)
    return float(base * 10.0)


def _clip_to_buttons(bar):
    # A see-through widget doesn't blend over VTK's native window (the
    # Desktop layout): the column showed the view's own background between
    # its buttons (the gap before 123). Cut to its buttons, as the machine
    # 3D view's bars are, the scene shows there in both 3D widgets.
    region = QRegion()
    for button in bar.findChildren(QAbstractButton):
        if button.isVisibleTo(bar):
            region = region.united(QRegion(button.geometry()))
    if not region.isEmpty():
        bar.setMask(region)


class CadView(QWidget):
    facePicked = Signal(int)                # face index (kernel face table)
    edgePicked = Signal(int)                # edge index (show_model's lines)
    # Fillet / Chamfer in Face or Body mode: a tap on a face, off any edge.
    edgeFacePicked = Signal(int)            # face index (kernel face table)
    planeChosen = Signal(str)               # an origin plane: "XY", "XZ" or "YZ"
    # A double click (or double tap) on an origin plane / a face of the part
    # outside any tool: sketch on it at once.
    planeDoubleClicked = Signal(str)
    faceDoubleClicked = Signal(int)
    planePressed = Signal(float, float)     # sketch plane (u, v), mm
    # The sketch view's zoom changed (mm per pixel): what is sized in
    # pixels (dimension spacing, snap marks) is drawn again.
    sketchZoomChanged = Signal()
    planeMoved = Signal(float, float)
    planeReleased = Signal(float, float)   # the left button up, while sketching
    # A double click (double tap) while sketching, on the plane (u, v):
    # on a dimension, it opens its value.
    sketchDoubleClicked = Signal(float, float)
    # Backspace / Delete while sketching (the view has the focus): delete
    # the selection; Enter: apply the dimension's value.
    sketchDeletePressed = Signal()
    sketchEnterPressed = Signal()
    # A right click (no drag) while sketching: the same as Enter (the
    # value box's value applied). A right drag still zooms / pans.
    sketchRightClicked = Signal()
    # A digit, point, comma or minus typed with the 3D view focused while
    # sketching: for the value box (the view took the focus back from it).
    sketchValueTyped = Signal(str)
    # The sketch view moved (pan, zoom, resize), once it pauses: what sits
    # on a point of the sketch (the dimension's value box) follows it.
    sketchCameraMoved = Signal()
    # Select mode: ("point", (x, y, z)), ("edge", index), ("face", index),
    # ("plane", name), or None.
    selectionChanged = Signal(object)
    # A drag arrow (set_drag_arrow) pulled to a new value: its key
    # ("extrude", "extrude2", "plane") and the value (mm along its
    # direction).
    arrowMoved = Signal(str, float)
    # That arrow let go (its key): what follows it is built then.
    arrowReleased = Signal(str)
    # X while sketching: construction mode on / off.
    constructionKeyPressed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {APP_BG};")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._hint = QLabel("The 3D model shows here.")
        self._hint.setAlignment(Qt.AlignCenter)
        self._hint.setWordWrap(True)
        self._hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 15px;")
        self._layout.addWidget(self._hint)
        self._vtk = None
        self._renderer = None
        self._style = None
        self._mouse_buttons = None
        self._actors = {}
        self._render_timer = None
        # What each sketch actor was built from (set_sketch_drawing builds
        # only what changed), and the dimension texts shown.
        self._drawn_inputs = {}
        self._drawn_labels = None
        # Settings > Design > Viewport (set_design_look): the dimensions'
        # colour and text size.
        self._dim_color = CAD_SKETCH_DIMENSION_COLOR
        values = design_view_config.load()
        self._sketch_color = CAD_SKETCH_COLORS[values["sketch_color"]]
        self._sketch_px = values["sketch_line_px"]
        self._dim_px = 15
        self._grid_actors = []
        self._grid_key = None        # (cell, centre u, centre v, half size) the grid was built for
        self._grid_half = 0.0
        self._plate = (200.0, 100.0, 10.0)
        self._bounds = None          # the model's (xmin, xmax, ymin, ymax, zmin, zmax)
        self._view = "Perspective"
        self._shut_down = False
        self._input_mode = None
        self._press_pos = None
        self._right_press = None        # where a right press started (sketch mode)
        self._sketch_plane = None
        self._face_ids = None
        # The model's edges for picking ("edge" mode): all their points,
        # each point's edge, and which points start a segment.
        self._edge_lines = []
        self._edge_points = None
        self._edge_of_point = None
        self._segment_starts = None
        self._selected_edges = ()
        self._hover_edge = None
        # Fillet / Chamfer's selection mode: what a tap takes ("edge",
        # "face" or "both": an edge, else the face under it) and the edges
        # it stands for (grouper(kind, index) -> edge indices), lit on hover.
        self._edge_targets = "edge"
        self._edge_grouper = None
        # Select mode: what is under the pointer and what is selected.
        self._sel_hover = None
        self._selection = None
        self._vertices = None        # the edges' ends (N, 3), for picking points
        self._mesh = None            # (points, triangles) of the part, for a face's highlight
        # Which body each face / edge of the saved part is on, the bodies
        # hidden in the Browser (indices), and for the drawn triangles
        # their index in the whole mesh (picking maps back through it).
        self._face_bodies = None
        self._edge_bodies = None
        self._hidden_bodies = frozenset()
        self._shown_cells = None
        self._overlay = None         # the floating panel (add_overlay)
        # The Browser's show boxes: the origin planes and the body.
        self._origin_visible = True
        self._body_visible = True
        self._sketch_extent = 100.0
        self._empty = False
        # Numbers (the nav column's 123 button): the part's edges numbered
        # per body, or, for the node selected in the Nodes view, the edges
        # going into its Fillet / Chamfer (set_node_numbers) and the
        # corners of its sketch: what a Fillet / Chamfer node's numbers mean.
        self._numbers_on = False
        self._node_edge_numbers = None
        self._corner_numbers = []
        self._number_actors = []
        self._number_points = []      # each number's edge point (_place_numbers)
        self._plane_actors = {}
        self._plane_borders = {}
        # The origin planes' size (x _PLANE_SIZE): as big as the axes at
        # the origin, so they can be tapped beside them on any part.
        self._plane_scale = 1.0
        # A tool wants the origin planes to pick (Offset Plane's reference).
        self._planes_wanted = False
        # XY / XZ / YZ in the corner gizmo, always there to tap: name ->
        # (fill, border) actors, and the gizmo's renderer to pick them.
        self._gizmo_planes = {}
        self._gizmo_renderer = None
        # Construction planes (Offset Plane): name "C<index>" -> world
        # corners, and their fill / border actors.
        self._cplanes = {}
        self._cplane_actors = {}
        # The drag arrows: key -> {"key", "base", "dir", "value", "length",
        # "color"} (Extrude has one per side), and the drag in progress:
        # (key, the grab's offset along that arrow) or None.
        self._arrows = {}
        self._arrow_drag = None
        # A renderer over the main one (same camera, its own depth): the
        # drag arrows, drawn on top so one inside the part (Two Sides'
        # side 2 going into a body) still shows; None before initialize.
        self._arrow_layer = None
        self._side_keys = []         # set_side_previews' actors
        self._dim_labels = []        # the sketch's dimension texts (billboards)
        self._sketch_scale = None
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setSingleShot(True)
        self._zoom_timer.setInterval(60)   # once a zoom gesture pauses, not per wheel step
        self._zoom_timer.timeout.connect(self._check_sketch_zoom)
        self._hover = None
        # The cursor's sketch coordinates, next to it while sketching.
        self._cursor = QLabel("", self)
        self._cursor.setStyleSheet(_OVERLAY_TEXT)
        self._cursor.setAutoFillBackground(True)
        self._cursor.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._cursor.hide()
        self._mouse_pos = None

        self._view_bar = self._build_view_bar()
        self._nav_bar = self._build_nav_bar()
        self._status = QLabel("", self)
        self._status.setStyleSheet(_OVERLAY_TEXT)
        self._status.setAutoFillBackground(True)
        self._status.setAttribute(Qt.WA_TransparentForMouseEvents)
        for overlay in (self._view_bar, self._nav_bar, self._status):
            overlay.hide()
        # Settings > Design > Viewport > Panel Colour: the bars and labels
        # over the view (the floating panel restyles itself at each refill).
        self._look = look_colors(design_view_config.load()["panel_look"])
        self._apply_look()
        design_view_config.add_listener(self._on_design_view)

    def _on_design_view(self, values):
        values = design_view_config.clean(values)
        self._look = look_colors(values["panel_look"])
        self._apply_look()
        color = CAD_SKETCH_COLORS[values["sketch_color"]]
        if (color, values["sketch_line_px"]) != (self._sketch_color, self._sketch_px):
            # The sketches shown now, changed as they are.
            self._sketch_color, self._sketch_px = color, values["sketch_line_px"]
            for key in (*_SKETCH_LINES, "sketch_points"):
                for name, shown, more in ((key, color, 0.0), (key + "_halo", cad_sketch_halo(color), _HALO_PX)):
                    if name not in self._actors:
                        continue
                    prop = self._actors[name].GetProperty()
                    prop.SetColor(*_rgb(shown))
                    if key == "sketch_points":
                        prop.SetPointSize(self._sketch_dot_px() + more)
                    else:
                        prop.SetLineWidth(self._sketch_width(key) + more)
            self._render_soon()

    def _sketch_width(self, key):
        """The px of sketch lines `key` (Settings' Sketch Line Thickness)."""
        return max(1.0, self._sketch_px + _SKETCH_LINES[key])

    def _sketch_dot_px(self):
        """A sketch point's size, which follows the lines'."""
        return 3.0 + 2.0 * self._sketch_px

    def _apply_look(self):
        # Everything over the view takes the Panel Colour, the Orbit / Pan
        # / Zoom column too.
        apply_look(self, self._look)
        self._tint_view_icons(self._view_buttons, getattr(self, "_view_icon_spec", None))
        self._tint_view_icons(self._nav_icon_buttons, getattr(self, "_nav_icon_spec", None))

    def _tint_view_icons(self, buttons, icons):
        """The view bar's and the column's icons in the look's text colour
        (the theme's are light: white on the White look's buttons); a
        checked one keeps the theme's, on the accent."""
        if not icons:
            return
        try:
            from cnc_ui.widgets.icons import tinted_icon
        except ImportError:
            return
        _icon, _size, px = icons
        text = self._look.get(TEXT_COLOR.lower()) if self._look else None
        for name, button in buttons.items():
            themed = _icon(_ICON_FILES[name])
            if themed is None:
                continue
            if not text:
                button.setIcon(themed)
                continue
            both = QIcon()
            for mode in (QIcon.Normal, QIcon.Active):
                both.addPixmap(tinted_icon(_ICON_FILES[name], text, px * 2).pixmap(px * 2), mode, QIcon.Off)
                both.addPixmap(themed.pixmap(px * 2), mode, QIcon.On)
            button.setIcon(both)

    # -- overlays (as the machine view) ------------------------------------

    def _build_view_bar(self):
        bar = QFrame(self)
        bar.setStyleSheet(PANEL_STYLE)
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        group = QButtonGroup(bar)
        self._view_buttons = {}
        icons = _view_icons(_TOUCH_VIEW_BUTTON)
        self._view_icon_spec = icons
        for i, name in enumerate(_VIEWS):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setFixedSize(84, 32)
            button.setStyleSheet(_segment_style(i, len(_VIEWS), False) + " QPushButton { font-size: 12px; }")
            button.setChecked(name == "Perspective")
            if icons:
                _as_icon(button, name, icons)
            if name == "Perspective":
                button.installEventFilter(self)      # double tap: fit_all
                button.setToolTip("Perspective; double tap: the whole part with the origin")
            button.clicked.connect(self._on_view_clicked)
            group.addButton(button)
            row.addWidget(button)
            self._view_buttons[name] = button
        return bar

    def _build_nav_bar(self):
        bar = QFrame(self)
        # No panel behind the column: only its buttons over the view.
        bar.setObjectName("navBar")
        bar.setStyleSheet("QFrame#navBar { background: transparent; border: none; }")
        column = QVBoxLayout(bar)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        group = QButtonGroup(bar)
        self._nav_buttons = {}
        icons = _view_icons(_TOUCH_NAV_BUTTON)
        self._nav_icon_spec = icons
        self._nav_icon_buttons = {}         # name -> button, for the look's tint
        for i, name in enumerate(_NAV):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setFixedSize(_BUTTON, _BUTTON - 10)
            button.setStyleSheet(_segment_style(i, len(_NAV), True) + " QPushButton { font-size: 12px; }")
            if icons:
                _as_icon(button, name, icons)
            button.clicked.connect(self._on_nav_clicked)
            group.addButton(button)
            column.addWidget(button)
            self._nav_buttons[name] = button
            self._nav_icon_buttons[name] = button
        self._nav_buttons["Orbit"].setChecked(True)
        # No Fit / Reset buttons (as the machine view): a view button frames
        # the part, and a double tap on Perspective the part with the
        # origin (fit_all).
        column.addSpacing(8)
        self._numbers_button = QPushButton("123")
        self._numbers_button.setCheckable(True)
        self._numbers_button.setFixedSize(_BUTTON, _BUTTON - 10)
        self._numbers_button.setStyleSheet(TOGGLE_STYLE + " QPushButton { font-size: 12px; }")
        self._numbers_button.setToolTip("Numbers: the edges' and the sketch corners' numbers, for a "
                                        "Fillet / Chamfer node's numbers")
        self._numbers_button.setAccessibleName("Show numbers")
        self._numbers_button.toggled.connect(self.set_numbers_visible)
        if icons:
            _as_icon(self._numbers_button, "Numbers", icons)
        self._nav_icon_buttons["Numbers"] = self._numbers_button
        column.addWidget(self._numbers_button)
        return bar

    # -- Numbers --------------------------------------------------------------

    _MAX_NUMBERS = 400          # labels at once: more is unreadable and slow

    def numbers_visible(self):
        return self._numbers_on

    def set_numbers_visible(self, on):
        self._numbers_on = bool(on)
        if self._numbers_button.isChecked() != self._numbers_on:
            self._numbers_button.setChecked(self._numbers_on)
        self._draw_numbers()
        self._render()

    def set_node_numbers(self, edges, corners):
        """What the Numbers show for the node selected in the Nodes view:
        `edges` [(point, text)] the edges going into its Fillet / Chamfer
        (None: the part's own edges), `corners` [(point, text)] its
        sketch's corners."""
        self._node_edge_numbers = None if edges is None else list(edges)
        self._corner_numbers = list(corners or ())
        if self._numbers_on:
            self._draw_numbers()
            self._render()

    def _part_edge_numbers(self):
        """The part's edges, numbered from 1 in each body (the order the
        kernel numbers them for a Fillet / Chamfer node), at each edge's
        middle; a hidden body's left out."""
        bodies = self._edge_bodies if self._edge_bodies is not None and \
            len(self._edge_bodies) == len(self._edge_lines) else None
        counts, out = {}, []
        for i, line in enumerate(self._edge_lines):
            body = int(bodies[i]) if bodies is not None else 0
            counts[body] = counts.get(body, 0) + 1
            if body in self._hidden_bodies or len(line) < 2:
                continue
            out.append((_middle(line), str(counts[body])))
        return out

    def _draw_numbers(self):
        for actor in self._number_actors:
            if self._renderer is not None:
                self._renderer.RemoveActor(actor)
        self._number_actors = []
        self._number_points = []
        if not self._numbers_on:
            return
        edges = self._part_edge_numbers() if self._node_edge_numbers is None else self._node_edge_numbers
        labels = [(p, text, TEXT_STRONG) for p, text in edges[:self._MAX_NUMBERS]]
        labels += [(p, text, ACCENT) for p, text in self._corner_numbers[:self._MAX_NUMBERS]]
        for position, text, color in labels:
            actor = vtk.vtkBillboardTextActor3D()
            actor.SetInput(text)
            actor.SetPosition(*position)
            prop = actor.GetTextProperty()
            prop.SetFontSize(12)
            prop.SetBold(True)
            prop.SetColor(*_rgb(color))
            # On a chip, as the dimensions: readable over the part.
            prop.SetBackgroundColor(*_rgb(PANEL_BG))
            prop.SetBackgroundOpacity(CAD_DIMENSION_CHIP_OPACITY)
            prop.SetFrame(False)
            prop.SetJustificationToCentered()
            prop.SetVerticalJustificationToCentered()
            actor.PickableOff()
            self._number_actors.append(actor)
            self._number_points.append(tuple(float(c) for c in position))
            if self._renderer is not None:
                self._renderer.AddActor(actor)
        self._place_numbers()

    # How far a number's chip is drawn toward the eye, as a part of its
    # distance: an edge lies on the faces it bounds, which cut through a
    # chip drawn on it. Moved along the line of sight it stays where it
    # was on the screen, clear of those faces, and still behind the part
    # when its edge is on the far side.
    _NUMBER_LIFT = 0.04

    def _place_numbers(self):
        if self._renderer is None or not self._number_actors:
            return
        camera = self._renderer.GetActiveCamera()
        eye = camera.GetPosition()
        lift = self._NUMBER_LIFT
        if camera.GetParallelProjection():
            # Top / Front / Side: the line of sight is the view direction.
            toward = [-c for c in camera.GetDirectionOfProjection()]
            for actor, point in zip(self._number_actors, self._number_points):
                reach = math.dist(eye, point) * lift
                actor.SetPosition(*(p + t * reach for p, t in zip(point, toward)))
        else:
            for actor, point in zip(self._number_actors, self._number_points):
                actor.SetPosition(*(p + (e - p) * lift for p, e in zip(point, eye)))

    def _on_view_clicked(self):
        for name, button in self._view_buttons.items():
            if button is self.sender():
                self.set_camera_view(name)

    def _on_nav_clicked(self):
        for name, button in self._nav_buttons.items():
            if button is self.sender():
                self.set_nav_mode(name)

    def set_nav_mode(self, name):
        if self._style is not None:
            self._style.set_mode(name.lower())
        self._nav_buttons[name].setChecked(True)

    def value_box_open(self):
        """A sketch value box is open (set by the floating panel), so typed
        digits go to it; none: False."""
        hook = getattr(self, "value_box_hook", None)
        return bool(hook()) if callable(hook) else False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_overlays()
        self._size_gizmo()
        if self._sketch_plane is not None:
            self._zoom_timer.start()   # a new size is a new mm per pixel

    def _size_gizmo(self):
        """The gizmo _GIZMO_PX square in the bottom-left corner, as a
        fraction of the view's size now (at most the whole view)."""
        gizmo = getattr(self, "_gizmo", None)
        if gizmo is None or self.width() < 1 or self.height() < 1:
            return
        gizmo.SetViewport(0.0, 0.0, min(1.0, _GIZMO_PX / self.width()), min(1.0, _GIZMO_PX / self.height()))

    def _place_overlays(self):
        for bar in (self._view_bar, self._nav_bar, self._status):
            bar.adjustSize()
        self._view_bar.move(max(1, (self.width() - self._view_bar.width()) // 2), 2)
        self._nav_bar.move(1, max(1, (self.height() - self._nav_bar.height()) // 2))
        _clip_to_buttons(self._nav_bar)
        # Bottom right: the bottom-left corner is the orientation gizmo's.
        self._status.move(self.width() - self._status.width() - 10, self.height() - self._status.height() - 8)
        if self._overlay is not None:
            # The right edge, centred: the top-right corner is Export STEP's.
            # Below that corner and above the status line: taller, it scrolls.
            if hasattr(self._overlay, "set_max_height"):
                self._overlay.set_max_height(self.height() - 48 - 40)
            self._overlay.adjustSize()
            top = max(48, (self.height() - self._overlay.height()) // 2)
            self._overlay.move(self.width() - self._overlay.width() - 8, top)

    def set_finished_sketch(self, lines, guides, fills):
        """The finished sketch waiting for Extrude: its lines (the sketch
        colour), its construction lines (muted) and its closed profiles filled blue, as
        while drawing it; empty lists clear it."""
        self._set_sketch_lines("finished_sketch", lines)
        self._set_actor("finished_guides", self._line_actor(guides, TEXT_MUTED, 1.5) if guides else None)
        self._set_actor("finished_fill", self._fill_actor(fills) if fills else None)
        self._show_finished_fill()
        self._render()

    def _show_finished_fill(self):
        """The finished sketch's blue fill, hidden under a cut's red block
        (blue through red reads purple)."""
        fill = self._actors.get("finished_fill")
        if fill is not None:
            fill.SetVisibility(self._actors.get("cut_preview") is None)

    def set_cut_preview(self, rings, normal, length, start=0.0):
        """What an Extrude Cut removes: the profiles (world rings, as
        fill_rings: holes clockwise) moved `start` mm along `normal`, then
        swept `length` mm along it (negative: the other way), a see-through
        red block; no rings: none."""
        actor = None
        if rings and normal is not None and abs(length) > 1e-9:
            if start:
                shift = np.array([float(c) * start for c in normal])
                rings = [([tuple(np.asarray(p, dtype=float) + shift) for p in ring], hole) for ring, hole in rings]
            extrude = vtk.vtkLinearExtrusionFilter()
            extrude.SetInputData(self._fill_poly(rings))
            extrude.SetExtrusionTypeToVectorExtrusion()
            extrude.SetVector(*(float(c) * length for c in normal))
            extrude.SetScaleFactor(1.0)
            extrude.CappingOn()
            extrude.Update()
            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputData(extrude.GetOutput())
            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            prop = actor.GetProperty()
            prop.SetColor(*_rgb(CAD_CUT_PREVIEW_COLOR))
            prop.SetOpacity(CAD_CUT_PREVIEW_OPACITY)
            actor.PickableOff()
        self._set_actor("cut_preview", actor)
        self._show_finished_fill()
        self._render_soon()

    def set_side_previews(self, blocks):
        """An extrude's sides: [(world rings, normal, length, start,
        colour[, opacity[, edges]])], each swept as set_cut_preview does.
        Opacity 1 (the new extrude's own material, solid in its side's
        colour over the white part; a drag's solid grey): lit as the part,
        with its outline in the edge colour unless edges is False; less
        (default CAD_SIDE_OPACITY: a drag's change, a cut's sides):
        see-through. All drawn just in front of the part's own faces
        (polygon offset), which they lie on, each later block in front of
        the ones before it (they share faces). [] : none."""
        for key in self._side_keys:
            self._set_actor(key, None)
        self._side_keys = []
        for i, block in enumerate(blocks):
            rings, normal, length, start, color = block[:5]
            opacity = float(block[5]) if len(block) > 5 else CAD_SIDE_OPACITY
            outlined = bool(block[6]) if len(block) > 6 else True
            if not rings or normal is None or abs(length) < 1e-9:
                continue
            if start:
                shift = np.array([float(c) * start for c in normal])
                rings = [([tuple(np.asarray(p, dtype=float) + shift) for p in ring], hole) for ring, hole in rings]
            extrude = vtk.vtkLinearExtrusionFilter()
            extrude.SetInputData(self._fill_poly(rings))
            extrude.SetExtrusionTypeToVectorExtrusion()
            extrude.SetVector(*(float(c) * length for c in normal))
            extrude.SetScaleFactor(1.0)
            extrude.CappingOn()
            extrude.Update()
            solid = opacity >= 1.0
            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputData(extrude.GetOutput())
            mapper.SetResolveCoincidentTopologyToPolygonOffset()
            # Each block in front of the ones before it (a drag shorter: the
            # grey over the side's colour), all in front of the part.
            mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-2.0 - i, -4.0 - 2.0 * i)
            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            prop = actor.GetProperty()
            prop.SetColor(*_rgb(color))
            if solid:
                prop.SetAmbient(0.25)
                prop.SetDiffuse(0.75)
                prop.SetSpecular(0.15)
            else:
                prop.SetOpacity(opacity)
            actor.PickableOff()
            key = f"side_block:{i}"
            self._set_actor(key, actor)
            self._side_keys.append(key)
            if solid and outlined:
                # Its edges: the part's own are under the block's faces.
                edges = vtk.vtkFeatureEdges()
                edges.SetInputConnection(extrude.GetOutputPort())
                edges.BoundaryEdgesOff()
                edges.FeatureEdgesOn()
                edges.SetFeatureAngle(30.0)
                edges.NonManifoldEdgesOff()
                edges.ManifoldEdgesOff()
                edges.Update()
                edge_mapper = vtk.vtkPolyDataMapper()
                edge_mapper.SetInputData(edges.GetOutput())
                edge_mapper.ScalarVisibilityOff()
                edge_mapper.SetResolveCoincidentTopologyToPolygonOffset()
                edge_mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-8.0, -16.0)
                outline = vtk.vtkActor()
                outline.SetMapper(edge_mapper)
                outline.GetProperty().SetColor(*_rgb(CAD_EDGE_COLOR))
                outline.GetProperty().SetLineWidth(1.5)
                outline.PickableOff()
                key = f"side_edges:{i}"
                self._set_actor(key, outline)
                self._side_keys.append(key)
        self._render_soon()

    def set_node_sketch(self, lines, fills, guides=(), dots=()):
        """The sketch of the node selected in the Nodes view (Sketch, a
        shape, Extrude): its lines and closed profiles filled
        blue, as a sketch being drawn, its construction guides (already
        cut into dots) and their points in CAD_CONSTRUCTION_COLOR; empty
        lists clear it."""
        self._set_sketch_lines("node_sketch", lines)
        self._set_actor("node_sketch_fill", self._fill_actor(fills) if fills else None)
        self._set_actor("node_guides", self._line_actor(guides, CAD_CONSTRUCTION_COLOR, 2.0) if guides else None)
        self._set_actor("node_guide_dots", self._point_actor(dots, CAD_CONSTRUCTION_COLOR, 9.0) if dots else None)
        self._render()

    def set_shown_sketches(self, lines):
        """The sketches the Browser shows (world polylines), thin, over the
        part; none: hidden."""
        self._set_sketch_lines("browser_sketches", lines)
        self._render()

    def set_origin_visible(self, shown):
        """The Browser's Origin box: the origin planes and their axes."""
        self._origin_visible = bool(shown)
        self._show_planes()

    def set_body_visible(self, shown):
        """The Browser's Body box: the part and its edges."""
        self._body_visible = bool(shown)
        self._apply_body_visible()
        self._render()

    def _apply_body_visible(self):
        for key in ("part", "edges"):
            actor = self._actors.get(key)
            if actor is not None:
                actor.SetVisibility(self._body_visible)

    def add_overlay(self, widget):
        """The floating panel, in the top-right corner (over the 3D view)."""
        self._overlay = widget
        widget.setParent(self)
        widget.raise_()
        self._place_overlays()

    def place_overlay(self):
        """Its size changed (a section opened or closed)."""
        self._place_overlays()
        if self._overlay is not None:
            self._overlay.raise_()

    # -- VTK ----------------------------------------------------------------

    def initialize(self):
        if self._vtk is not None or self._shut_down:
            return
        from cnc_ui.widgets.viewport3d import ModalInteractorStyle  # noqa: PLC0415

        try:
            # The app's VTK view, drawn in Qt's own picture (no native
            # window: the panels over it stay clean when the window changes).
            from cnc_ui.widgets.vtk_gl_widget import make_vtk_widget  # noqa: PLC0415
        except ImportError:     # an older controller
            from vtkmodules.qt.QVTKRenderWindowInteractor import (  # noqa: PLC0415
                QVTKRenderWindowInteractor as make_vtk_widget,
            )

        self._vtk = make_vtk_widget(self)
        self._hint.hide()
        self._layout.addWidget(self._vtk)
        self._renderer = vtk.vtkRenderer()
        self._renderer.SetBackground(*_rgb(APP_BG))
        self._drawn_labels = None   # texts made before there was a renderer: add them
        self._vtk.GetRenderWindow().AddRenderer(self._renderer)
        # Translucent planes and sketch fills: depth peeling, as the app's
        # 3D views (on the Pi's Mesa driver VTK's default pass blends them
        # the wrong way round: 25 % looked like 75 %).
        from cnc_ui.widgets import tool_mesh  # noqa: PLC0415

        tool_mesh.use_depth_peeling(self._renderer, self._vtk.GetRenderWindow())
        self._arrow_layer = self._make_arrow_layer(self._vtk.GetRenderWindow(), self._renderer)
        interactor = self._vtk.GetRenderWindow().GetInteractor()
        self._style = ModalInteractorStyle(self._mouse_buttons or interface_config.mouse_buttons())
        interactor.SetInteractorStyle(self._style)
        self._vtk.installEventFilter(self)
        interactor.Initialize()
        self._gizmo = self._build_orientation_gizmo(interactor, self._gizmo_planes)
        self._size_gizmo()
        # The corner gizmo's own renderer, to pick its planes; without it
        # the planes at the origin are picked instead.
        self._gizmo_renderer = self._marker_renderer(self._gizmo, self._vtk.GetRenderWindow(), self._renderer)
        if self._gizmo_renderer is None:
            for fill, border in self._gizmo_planes.values():
                fill.SetVisibility(False)
                border.SetVisibility(False)
        # The grid follows the camera; the near and far planes come from
        # the part (the grid isn't counted, see _build_grid) and the far one
        # then reaches the grid.
        self._renderer.GetActiveCamera().AddObserver("ModifiedEvent", self._on_camera_moved)
        self._renderer.AddObserver(vtk.vtkCommand.ResetCameraClippingRangeEvent, self._reach_grid)
        self._build_planes()
        self._build_grid()
        for actor in self._actors.values():
            self._renderer.AddActor(actor)
        for overlay in (self._view_bar, self._nav_bar, self._status):
            overlay.show()
            overlay.raise_()
        self._status.setVisible(bool(self._status.text()))   # no empty chip
        self._place_overlays()
        self.reset_view()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseButtonDblClick and watched is self._view_buttons.get("Perspective"):
            # Taken here: let through, its release would click Perspective
            # again and frame the part alone over this.
            self.fit_all()
            return True
        if watched is self._vtk and self._style is not None:
            kind = event.type()
            if kind == QEvent.MouseButtonPress:
                from cnc_ui.widgets.viewport3d import press_is_touch  # noqa: PLC0415

                self._style.touch = press_is_touch(event)
            mode = getattr(self, "_input_mode", None)
            if mode is None and self._arrow is not None and kind in (
                    QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.MouseButtonRelease) \
                    and self._arrow_event(kind, event):
                return True
            if kind == QEvent.KeyPress and mode == "sketch" and event.key() == Qt.Key_X \
                    and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
                self.constructionKeyPressed.emit()
                return True
            if kind == QEvent.KeyPress and mode == "sketch" and event.key() in (Qt.Key_Backspace, Qt.Key_Delete):
                self.sketchDeletePressed.emit()
                return True
            # Enter also applies Fillet / Chamfer (mode "edge").
            if kind == QEvent.KeyPress and mode in ("sketch", "edge") and event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.sketchEnterPressed.emit()
                return True
            if kind == QEvent.KeyPress and mode == "sketch" and self.value_box_open() \
                    and event.text() and event.text() in "0123456789.,-" \
                    and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
                self.sketchValueTyped.emit(event.text())
                return True
            if mode == "sketch" and kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease) \
                    and event.button() == Qt.RightButton:
                # Not taken: VTK still gets the right button (a drag zooms
                # or pans); only a click without moving confirms.
                pos = event.position()
                if kind == QEvent.MouseButtonPress:
                    self._right_press = (pos.x(), pos.y())
                else:
                    start, self._right_press = self._right_press, None
                    if start is not None and abs(pos.x() - start[0]) <= _TAP_PIXELS \
                            and abs(pos.y() - start[1]) <= _TAP_PIXELS:
                        self.sketchRightClicked.emit()
            if mode == "sketch" and kind in (QEvent.MouseButtonPress, QEvent.MouseMove,
                                             QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick):
                left = event.button() == Qt.LeftButton if kind != QEvent.MouseMove else \
                    not (event.buttons() & (Qt.MiddleButton | Qt.RightButton))
                if left:
                    # The left button draws (VTK never sees it, so no orbit);
                    # middle / right still pan and zoom.
                    point = self._plane_point(event.position())
                    self._mouse_pos = event.position()
                    if point is not None:
                        if kind == QEvent.MouseButtonPress:
                            self.planePressed.emit(*point)
                        elif kind == QEvent.MouseMove:
                            self.planeMoved.emit(*point)
                        elif kind == QEvent.MouseButtonRelease:
                            self.planeReleased.emit(*point)
                        else:
                            self.sketchDoubleClicked.emit(*point)
                    return True
            elif mode == "face" and kind == QEvent.MouseMove and not event.buttons():
                self._set_hover(self._pick(event.position()))
            elif mode is None and kind == QEvent.MouseMove and not event.buttons():
                # Select mode: the point, edge, face or plane under the
                # pointer lights up.
                self._set_select_hover(self.pick_any(event.position()))
            elif mode is None and kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease) \
                    and event.button() == Qt.LeftButton:
                # A tap (not a drag, which orbits) selects; on nothing, clears.
                pos = event.position()
                if kind == QEvent.MouseButtonPress:
                    self._press_pos = (pos.x(), pos.y())
                elif self._press_pos is not None and abs(pos.x() - self._press_pos[0]) <= _TAP_PIXELS \
                        and abs(pos.y() - self._press_pos[1]) <= _TAP_PIXELS:
                    self._press_pos = None
                    self.set_selection(self.pick_any(pos))
            elif mode is None and kind == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton:
                picked = self._pick(event.position())
                if picked is not None:
                    if picked[0] == "plane":
                        self.planeDoubleClicked.emit(picked[1])
                    else:
                        self.faceDoubleClicked.emit(picked[1])
                    return True
            elif mode == "edge" and kind == QEvent.MouseMove and not event.buttons():
                self._set_hover_edges(self._edge_hover_lines(self.pick_edge_target(event.position())))
            elif mode == "edge" and kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease) \
                    and event.button() == Qt.LeftButton:
                # A tap (not a drag, which orbits) picks the edge under it.
                pos = event.position()
                if kind == QEvent.MouseButtonPress:
                    self._press_pos = (pos.x(), pos.y())
                elif self._press_pos is not None and abs(pos.x() - self._press_pos[0]) <= _TAP_PIXELS \
                        and abs(pos.y() - self._press_pos[1]) <= _TAP_PIXELS:
                    target = self.pick_edge_target(pos)
                    if target is not None and target[0] == "edge":
                        self.edgePicked.emit(target[1])
                    elif target is not None:
                        self.edgeFacePicked.emit(target[1])
            elif mode == "face" and kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease) \
                    and event.button() == Qt.LeftButton:
                pos = event.position()
                if kind == QEvent.MouseButtonPress:
                    self._press_pos = (pos.x(), pos.y())
                elif self._press_pos is not None and abs(pos.x() - self._press_pos[0]) <= _TAP_PIXELS \
                        and abs(pos.y() - self._press_pos[1]) <= _TAP_PIXELS:
                    picked = self._pick(pos)
                    if picked is not None and picked[0] == "plane":
                        self.planeChosen.emit(picked[1])
                    elif picked is not None:
                        self.facePicked.emit(picked[1])
        return super().eventFilter(watched, event)

    # -- picking and sketching ------------------------------------------------

    def set_input_mode(self, mode):
        """None (view only), "face" (a tap picks a plane or a face),
        "edge" (a tap picks an edge) or "sketch"."""
        self._input_mode = mode
        self._press_pos = None
        self._set_hover(None)
        self._set_hover_edge(None)
        self._set_select_hover(None)
        # The plane hovered while picking where to sketch (face mode).
        self._show_pick("hover", None, CAD_PLANE_HOVER_COLOR)
        if mode is not None:
            self.set_selection(None)
        if mode != "sketch":
            self._cursor.hide()
        self._show_planes()

    def _show_planes(self):
        """The origin planes: while picking where to sketch, and for an empty
        part with no body yet (then they'd only cover the part)."""
        # The planes are in the corner gizmo (always there, picked there):
        # none at the origin. Only when the gizmo can't be picked (an older
        # VTK) the big ones show, to pick where to sketch (New Sketch,
        # Offset Plane), and on a new part, as before.
        if self._gizmo_renderer is not None:
            visible = False
        else:
            start = self._origin_visible and self._empty and self._bounds is None and self._input_mode != "sketch"
            picking = self._input_mode == "face" or (self._planes_wanted and self._input_mode is None)
            visible = start or picking
        for actor in (*self._plane_actors.values(), *self._plane_borders.values()):
            actor.SetVisibility(visible)
        if not visible and self._hover is not None and self._hover[0] == "plane":
            self._set_hover(None)
        self._render()

    def _pick_gizmo(self, pos):
        """("plane", name) for a tap on a plane of the corner gizmo, or None."""
        renderer = self._gizmo_renderer
        if renderer is None or not self._gizmo_planes:
            return None
        x, y = self._display(pos)
        if not renderer.IsInViewport(int(x), int(y)):
            return None
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.005)
        picker.InitializePickList()
        names = {}
        for name, (fill, _border) in self._gizmo_planes.items():
            picker.AddPickList(fill)
            names[id(fill)] = name
        picker.PickFromListOn()
        if not picker.Pick(x, y, 0, renderer):
            return None
        name = names.get(id(picker.GetActor()))
        return ("plane", name) if name is not None else None

    def set_planes_wanted(self, on):
        """Show the origin planes to pick one (Offset Plane), at the axes."""
        self._planes_wanted = bool(on)
        self._show_planes()

    # -- construction planes, the plane preview, the drag arrow -----------------

    @staticmethod
    def _square(origin, normal, size):
        """The corners of a square `size` mm wide on the plane, centred on
        `origin` (its sides along the sketch plane's X and Y)."""
        from . import sketch as sk  # noqa: PLC0415

        plane = sk.plane_basis(origin, normal)
        half = size / 2.0
        return [np.array(sk.to_world(plane, (u, v))) for u, v in ((-half, -half), (half, -half), (half, half),
                                                                     (-half, half))]

    def set_construction_planes(self, planes):
        """The construction planes to draw (Browser › Construction, shown
        ones): [(name "C<index>", origin, normal, size)]. Picked as
        ("plane", name), as the origin planes are."""
        for fill, border in self._cplane_actors.values():
            if self._renderer is not None:
                self._renderer.RemoveActor(fill)
                self._renderer.RemoveActor(border)
        self._cplanes, self._cplane_actors = {}, {}
        for name, origin, normal, size in planes:
            corners = self._square(origin, normal, size)
            self._cplanes[name] = corners
            fill = self._quad_actor(corners, CAD_PLANE_COLOR, _PLANE_OPACITY)
            fill.PickableOn()
            border = self._line_actor([np.array(corners + corners[:1])], CAD_PLANE_COLOR, _PLANE_BORDER_WIDTH)
            border.PickableOff()
            self._cplane_actors[name] = (fill, border)
            if self._renderer is not None:
                self._renderer.AddActor(fill)
                self._renderer.AddActor(border)
        self._render()

    def set_plane_preview(self, origin, normal, size):
        """The plane being set (Offset Plane), stronger than the saved
        ones; None: none."""
        actors = None
        if origin is not None:
            corners = self._square(origin, normal, size)
            fill = self._quad_actor(corners, START_LINE_ORANGE, 0.3)
            border = self._line_actor([np.array(corners + corners[:1])], START_LINE_ORANGE, 2.5)
            actors = (fill, border)
        self._set_actor("plane_preview", actors[0] if actors else None)
        self._set_actor("plane_preview_border", actors[1] if actors else None)
        self._render()

    @property
    def _arrow(self):
        """The first drag arrow, or None (any arrow shown)."""
        return next(iter(self._arrows.values()), None)

    def set_drag_arrow(self, key, base=None, direction=None, value=0.0, length=10.0, color=None):
        """An arrow to drag a value along `direction` from `base` (Extrude's
        distances, Offset Plane's): its tail at base + value x direction,
        `length` mm long, in `color` (default the machine's bounding-box
        blue). A drag on it sends arrowMoved(key, value). Several keys can
        be shown at once; base None removes that key's arrow, key None
        every arrow."""
        if key is None:
            for old in list(self._arrows):
                self._remove_arrow(old)
            self._arrow_drag = None
            self._render_soon()
            return
        key = str(key)
        if base is None or direction is None:
            self._remove_arrow(key)
            self._render_soon()
            return
        d = np.array(direction, dtype=float)
        d /= max(np.linalg.norm(d), 1e-12)
        self._arrows[key] = {"key": key, "base": np.array(base, dtype=float), "dir": d, "value": float(value),
                             "length": float(length), "color": color or MACHINE_BOUNDS_COLOR}
        dragged = self._arrow_drag is not None and self._arrow_drag[0] == key
        self._draw_arrow(key, hot=dragged)

    @staticmethod
    def _make_arrow_layer(window, main):
        """A renderer on the layer above `main`, sharing its camera, not
        interactive; its depth is cleared, so what it draws is never
        hidden by the part."""
        overlay = vtk.vtkRenderer()
        overlay.SetLayer(1)
        overlay.InteractiveOff()
        overlay.SetActiveCamera(main.GetActiveCamera())
        window.SetNumberOfLayers(max(2, window.GetNumberOfLayers()))
        window.AddRenderer(overlay)
        return overlay

    def _set_arrow_actor(self, key, actor):
        """A drag arrow's actor, in the overlay (on top of the part)."""
        self._set_actor(key, actor, self._arrow_layer)

    def _remove_arrow(self, key):
        self._arrows.pop(key, None)
        if self._arrow_drag is not None and self._arrow_drag[0] == key:
            self._arrow_drag = None
        self._set_arrow_actor(f"drag_arrow:{key}", None)
        self._set_arrow_actor(f"drag_arrow_head:{key}", None)

    @staticmethod
    def _arrow_ends(a):
        tail = a["base"] + a["dir"] * a["value"]
        return tail, tail + a["dir"] * a["length"]

    def _draw_arrow(self, key, hot=False):
        a = self._arrows.get(key)
        if a is None:
            return
        tail, tip = self._arrow_ends(a)
        # Its colour (the side's: blue, or side two's amber), brighter
        # while dragged; apart from the orange plane preview and the part.
        if hot:
            color = CAD_SKETCH_SELECTED_COLOR if a["color"] == MACHINE_BOUNDS_COLOR \
                else QColor(a["color"]).lighter(125).name()
        else:
            color = a["color"]
        shaft_end = tail + (tip - tail) * (1.0 - _ARROW_HEAD)
        shaft = self._line_actor([np.array([tail, shaft_end])], color, _ARROW_WIDTH)
        shaft.PickableOff()
        cone = vtk.vtkConeSource()
        cone.SetResolution(24)
        cone.SetHeight(float(np.linalg.norm(tip - shaft_end)))
        cone.SetRadius(float(np.linalg.norm(tip - tail)) * _ARROW_CONE_RADIUS)
        cone.SetCenter(*((tip + shaft_end) / 2))
        cone.SetDirection(*a["dir"])
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(cone.GetOutputPort())
        head = vtk.vtkActor()
        head.SetMapper(mapper)
        head.GetProperty().SetColor(*_rgb(color))
        head.GetProperty().LightingOff()
        head.PickableOff()
        self._set_arrow_actor(f"drag_arrow:{key}", shaft)
        self._set_arrow_actor(f"drag_arrow_head:{key}", head)
        self._render_soon()

    def _to_display(self, point):
        self._renderer.SetWorldPoint(*point, 1.0)
        self._renderer.WorldToDisplay()
        return np.array(self._renderer.GetDisplayPoint()[:2])

    def _arrow_hit(self, pos):
        """The key of the arrow under a press (its shaft or head; the
        nearest when two are close), or None."""
        if not self._arrows or self._renderer is None:
            return None
        x, y = self._display(pos)
        p = np.array([x, y])
        ratio = self._vtk.devicePixelRatioF() if self._vtk is not None else 1.0
        best, best_d = None, _ARROW_GRAB_PIXELS * ratio
        for key, a in self._arrows.items():
            tail, tip = (self._to_display(q) for q in self._arrow_ends(a))
            d = tip - tail
            t = float(np.clip((p - tail) @ d / max(d @ d, 1e-12), 0.0, 1.0))
            dist = float(np.linalg.norm(p - (tail + t * d)))
            if dist <= best_d:
                best, best_d = key, dist
        return best

    def _arrow_param(self, pos, a):
        """Where the mouse is along arrow `a`'s line (mm from its base):
        the point of the line nearest the ray under the mouse."""
        x, y = self._display(pos)
        ends = []
        for depth in (0.0, 1.0):
            self._renderer.SetDisplayPoint(x, y, depth)
            self._renderer.DisplayToWorld()
            w = self._renderer.GetWorldPoint()
            ends.append(np.array(w[:3]) / (w[3] or 1.0))
        p0, u = ends[0], ends[1] - ends[0]
        q0, v = a["base"], a["dir"]
        w0 = q0 - p0
        uu, uv, vv = u @ u, u @ v, v @ v
        denom = uu * vv - uv * uv
        if abs(denom) < 1e-12 * uu * vv:
            return None             # looking along the arrow: no way to tell
        return float((uv * (u @ w0) - uu * (v @ w0)) / denom)

    def _arrow_event(self, kind, event):
        """A press, drag or release on a drag arrow; True when it took the
        event (VTK must not orbit then)."""
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            key = self._arrow_hit(event.position())
            if key is None:
                return False
            a = self._arrows[key]
            t = self._arrow_param(event.position(), a)
            if t is None:
                return False
            self._arrow_drag = (key, t - a["value"])
            self._draw_arrow(key, hot=True)
            return True
        if self._arrow_drag is None:
            return False
        key, offset = self._arrow_drag
        a = self._arrows.get(key)
        if a is None:
            self._arrow_drag = None
            return False
        if kind == QEvent.MouseMove:
            t = self._arrow_param(event.position(), a)
            if t is not None:
                # To 0.1 mm, as typed values are.
                value = round((t - offset) * 10.0) / 10.0
                if value != a["value"]:
                    a["value"] = value
                    self._draw_arrow(key, hot=True)
                    self.arrowMoved.emit(key, value)
            return True
        if kind == QEvent.MouseButtonRelease:
            self._arrow_drag = None
            self._draw_arrow(key)
            self.arrowReleased.emit(key)
            return True
        return False

    def _set_plane_scale(self, scale):
        """The origin planes as big as the axes drawn at the origin."""
        self._plane_scale = float(scale)
        for actor in (*self._plane_actors.values(), *self._plane_borders.values()):
            actor.SetScale(self._plane_scale)

    def _build_planes(self):
        if self._renderer is None or self._plane_actors:
            return
        for name, corners in _PLANES.items():
            points = vtk.vtkPoints()
            for c in corners:
                points.InsertNextPoint(*(v * _PLANE_SIZE for v in c))
            quad = vtk.vtkCellArray()
            quad.InsertNextCell(4, (0, 1, 2, 3))
            poly = vtk.vtkPolyData()
            poly.SetPoints(points)
            poly.SetPolys(quad)
            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputData(poly)
            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            prop = actor.GetProperty()
            prop.SetColor(*_rgb(CAD_PLANE_COLOR))
            prop.SetOpacity(_PLANE_OPACITY)
            prop.LightingOff()
            self._plane_actors[name] = actor
            self._renderer.AddActor(actor)
            # The border: its own opaque actor, so the square's edge reads
            # clearly over the see-through fill (and isn't picked).
            outline = vtk.vtkCellArray()
            outline.InsertNextCell(5, (0, 1, 2, 3, 0))
            border_poly = vtk.vtkPolyData()
            border_poly.SetPoints(points)
            border_poly.SetLines(outline)
            border_mapper = vtk.vtkPolyDataMapper()
            border_mapper.SetInputData(border_poly)
            border = vtk.vtkActor()
            border.SetMapper(border_mapper)
            border.GetProperty().SetColor(*_rgb(CAD_PLANE_COLOR))
            border.GetProperty().SetLineWidth(_PLANE_BORDER_WIDTH)
            border.GetProperty().LightingOff()
            border.PickableOff()
            self._plane_borders[name] = border
            self._renderer.AddActor(border)
        self._set_plane_scale(self._plane_scale)
        self._show_planes()

    def _set_hover(self, picked):
        if picked == self._hover:
            return
        self._hover = picked
        if self._input_mode == "face":
            # Picking where to sketch: the hovered plane shows at the
            # origin too, as in Select mode (_set_select_hover).
            self._show_pick("hover", picked if picked is not None and picked[0] == "plane" else None,
                            CAD_PLANE_HOVER_COLOR)
        self._colour_planes()
        part = self._actors.get("part")
        if part is not None:
            # A face under the mouse lights the part (the face itself once
            # faces are separate actors).
            on_face = picked is not None and picked[0] == "face"
            part.GetProperty().SetColor(*_rgb(CAD_PLANE_HOVER_COLOR if on_face else NCCAM_PART_COLOR))
        self._render()

    def _colour_planes(self):
        """The planes (origin, construction, corner gizmo): the hovered one
        in the hover colour, the selected one orange, the rest plain."""
        planes = [(name, actor, self._plane_borders[name]) for name, actor in self._plane_actors.items()]
        planes += [(name, fill, border) for name, (fill, border) in self._cplane_actors.items()]
        planes += [(name, fill, border) for name, (fill, border) in self._gizmo_planes.items()]
        for name, actor, border in planes:
            if self._hover == ("plane", name):
                color, opacity = CAD_PLANE_HOVER_COLOR, 0.6
            elif self._selection == ("plane", name):
                color, opacity = START_LINE_ORANGE, 0.6
            else:
                color, opacity = CAD_PLANE_COLOR, _PLANE_OPACITY
            actor.GetProperty().SetColor(*_rgb(color))
            actor.GetProperty().SetOpacity(opacity)
            border.GetProperty().SetColor(*_rgb(color))

    def _pick(self, pos):
        """("plane", name), ("face", index) or None under the mouse: the
        nearest of the origin planes and the part."""
        if self._renderer is None:
            return None
        gizmo = self._pick_gizmo(pos)
        if gizmo is not None:
            return gizmo
        x, y = self._display(pos)
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.001)
        picker.InitializePickList()
        candidates = {}
        # The planes at the origin are only drawn (a new part's start): an
        # origin plane is picked in the corner gizmo. Without a gizmo to
        # pick (an older VTK) they are what is picked.
        for name, actor in self._plane_actors.items() if self._gizmo_renderer is None else ():
            if actor.GetVisibility():
                picker.AddPickList(actor)
                candidates[id(actor)] = ("plane", name)
        for name, (fill, _border) in self._cplane_actors.items():
            picker.AddPickList(fill)
            candidates[id(fill)] = ("plane", name)
        part = self._actors.get("part")
        if part is not None and self._face_ids is not None:
            picker.AddPickList(part)
        picker.PickFromListOn()
        if not picker.Pick(x, y, 0, self._renderer):
            return None
        actor = picker.GetActor()
        if actor is part:
            face = self._face_of_cell(picker.GetCellId())
            return ("face", face) if face is not None else None
        return candidates.get(id(actor))

    # -- edges (fillet / chamfer) ----------------------------------------------

    def pick_edge(self, pos):
        """The edge (index in show_model's lines) under the mouse, within
        _EDGE_PICK_PIXELS on screen, or None: the nearest one on screen
        that the part doesn't hide there (an edge behind the part can't be
        picked through it)."""
        if self._renderer is None or self._edge_points is None or not len(self._segment_starts):
            return None
        width, height = self._renderer.GetSize()
        if width <= 0 or height <= 0:
            return None
        camera = self._renderer.GetActiveCamera()
        matrix = camera.GetCompositeProjectionTransformMatrix(self._renderer.GetTiledAspectRatio(), -1, 1)
        m = np.array([[matrix.GetElement(r, c) for c in range(4)] for r in range(4)])
        clip = np.c_[self._edge_points, np.ones(len(self._edge_points))] @ m.T
        w = clip[:, 3].copy()
        w[np.abs(w) < 1e-12] = 1e-12
        ndc = clip[:, :3] / w[:, None]
        screen = np.c_[(ndc[:, 0] + 1) * width / 2, (ndc[:, 1] + 1) * height / 2]
        x, y = self._display(pos)
        a, b = screen[self._segment_starts], screen[self._segment_starts + 1]
        ab = b - a
        length2 = np.maximum((ab * ab).sum(axis=1), 1e-12)
        t = np.clip(((np.array([x, y]) - a) * ab).sum(axis=1) / length2, 0.0, 1.0)
        closest = a + ab * t[:, None]
        distance = np.hypot(closest[:, 0] - x, closest[:, 1] - y)
        ratio = self._vtk.devicePixelRatioF() if self._vtk is not None else 1.0
        near = np.nonzero(distance <= _EDGE_PICK_PIXELS * ratio)[0]
        if not len(near):
            return None
        tried = set()
        for k in near[np.argsort(distance[near])]:
            edge = int(self._edge_of_point[self._segment_starts[k]])
            if edge in tried:
                continue
            tried.add(edge)
            start = self._segment_starts[k]
            # t runs along the segment on screen; with perspective the same
            # point is at s along it in 3D (perspective-correct, by the
            # clip w of its ends).
            w0, w1 = w[start], w[start + 1]
            s = (t[k] / w1) / ((1 - t[k]) / w0 + t[k] / w1)
            world = self._edge_points[start] * (1 - s) + self._edge_points[start + 1] * s
            if not self._hidden(world, closest[k]):
                return edge
        return None

    def _hidden(self, world, display):
        """Whether the part hides `world` (a point on an edge) at that screen
        point: the part's surface there is nearer the camera than the point
        by more than a little (the edge's own faces touch it)."""
        part = self._actors.get("part")
        if part is None:
            return False
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.0)
        picker.InitializePickList()
        picker.AddPickList(part)
        picker.PickFromListOn()
        if not picker.Pick(float(display[0]), float(display[1]), 0, self._renderer):
            return False
        eye = np.array(self._renderer.GetActiveCamera().GetPosition())
        hit = np.array(picker.GetPickPosition())
        size = max(1.0, max(self._bounds[1] - self._bounds[0], self._bounds[3] - self._bounds[2],
                            self._bounds[5] - self._bounds[4])) if self._bounds else 100.0
        return np.linalg.norm(hit - eye) < np.linalg.norm(world - eye) - max(0.5, size * 0.005)

    def set_selected_edges(self, indices):
        """Draw these edges (show_model's lines) as picked."""
        self._selected_edges = tuple(i for i in indices if 0 <= i < len(self._edge_lines))
        lines = [self._edge_lines[i] for i in self._selected_edges]
        self._set_actor("selected_edges", self._edge_actor(lines, ACCENT, 4.0) if lines else None)
        self._render()

    def _set_hover_edge(self, index):
        self._set_hover_edges((index,) if index is not None else ())

    def _set_hover_edges(self, indices):
        indices = tuple(i for i in indices if 0 <= i < len(self._edge_lines)) or None
        if self._hover_edge == indices:
            return
        self._hover_edge = indices
        lines = [self._edge_lines[i] for i in indices or ()]
        self._set_actor("hover_edge", self._edge_actor(lines, CAD_PLANE_HOVER_COLOR, 4.0) if lines else None)
        self._render()

    def set_edge_targets(self, targets, grouper=None):
        """Fillet / Chamfer's selection mode: "edge" (taps take edges),
        "face" (faces) or "both" (an edge, else the face); grouper(kind,
        index) gives the edges a tap would take, for the hover."""
        if targets not in ("edge", "face", "both"):
            raise ValueError(f"unknown edge targets {targets!r}")
        self._edge_targets = targets
        self._edge_grouper = grouper
        self._hover_edge = None
        self._set_actor("hover_edge", None)
        self._render()

    def pick_edge_target(self, pos):
        """("edge", index) or ("face", index) under the mouse, as the
        selection mode takes them, or None."""
        if self._edge_targets in ("edge", "both"):
            edge = self.pick_edge(pos)
            if edge is not None:
                return ("edge", edge)
        if self._edge_targets in ("face", "both"):
            face = self._pick_face(pos)
            if face is not None:
                return ("face", face)
        return None

    def _edge_hover_lines(self, target):
        if target is None:
            return ()
        if self._edge_grouper is None:
            return (target[1],) if target[0] == "edge" else ()
        return tuple(self._edge_grouper(*target))

    @staticmethod
    def _edge_actor(lines, color, width):
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(_polylines(lines))
        # Drawn over the part's faces and its dark edges.
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -66000)
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(*_rgb(color))
        actor.GetProperty().SetLineWidth(width)
        actor.GetProperty().LightingOff()
        return actor

    def _set_edges(self, lines):
        """Keep the model's edges for pick_edge (all points at once, so a
        mouse move is one numpy pass, not a loop over the edges)."""
        self._edge_lines = [np.asarray(line, dtype=float) for line in lines]
        self._hover_edge = None
        self._set_actor("hover_edge", None)
        self._selected_edges = ()
        self._set_actor("selected_edges", None)
        hidden = self._hidden_bodies
        bodies = self._edge_bodies if self._edge_bodies is not None and len(self._edge_bodies) == len(lines) else None
        # A hidden body's edges can't be picked (nor snapped to).
        kept = [(i, line) for i, line in enumerate(self._edge_lines) if len(line) >= 2
                and (bodies is None or int(bodies[i]) not in hidden)]
        ends = [line[k] for _i, line in kept for k in (0, -1)]
        self._vertices = np.unique(np.round(np.array(ends), 6), axis=0) if ends else None
        if not kept:
            self._edge_points = self._edge_of_point = self._segment_starts = None
            return
        self._edge_points = np.concatenate([line for _i, line in kept])
        self._edge_of_point = np.concatenate([np.full(len(line), i) for i, line in kept])
        ends = np.cumsum([len(line) for _i, line in kept])
        last = np.zeros(len(self._edge_points), dtype=bool)
        last[ends - 1] = True
        self._segment_starts = np.nonzero(~last)[0]

    # -- select mode (points, edges, faces, planes) -----------------------------

    def _screen(self, world):
        """Screen (display) coordinates of world points (N, 3), and each
        one's clip w (> 0 in front of the camera)."""
        width, height = self._renderer.GetSize()
        camera = self._renderer.GetActiveCamera()
        matrix = camera.GetCompositeProjectionTransformMatrix(self._renderer.GetTiledAspectRatio(), -1, 1)
        m = np.array([[matrix.GetElement(r, c) for c in range(4)] for r in range(4)])
        clip = np.c_[world, np.ones(len(world))] @ m.T
        w = clip[:, 3].copy()
        w[np.abs(w) < 1e-12] = 1e-12
        ndc = clip[:, :3] / w[:, None]
        return np.c_[(ndc[:, 0] + 1) * width / 2, (ndc[:, 1] + 1) * height / 2], w

    def pick_point(self, pos):
        """The model's point (an edge's end) under the pointer, within
        _EDGE_PICK_PIXELS and not hidden by the part, as (x, y, z), or None."""
        if self._renderer is None or self._vertices is None or not len(self._vertices):
            return None
        width, height = self._renderer.GetSize()
        if width <= 0 or height <= 0:
            return None
        screen, w = self._screen(self._vertices)
        x, y = self._display(pos)
        distance = np.hypot(screen[:, 0] - x, screen[:, 1] - y)
        ratio = self._vtk.devicePixelRatioF() if self._vtk is not None else 1.0
        for k in np.argsort(distance):
            if distance[k] > _EDGE_PICK_PIXELS * ratio:
                break
            if w[k] > 0 and not self._hidden(self._vertices[k], screen[k]):
                return tuple(float(c) for c in self._vertices[k])
        return None

    def pick_any(self, pos):
        """What a tap selects there: a point first (small, the hardest to
        hit), then an edge, then a face or an origin plane; or None."""
        if self._renderer is None:
            return None
        point = self.pick_point(pos)
        if point is not None:
            return ("point", point)
        edge = self.pick_edge(pos)
        if edge is not None:
            return ("edge", edge)
        return self._pick(pos)

    def selection(self):
        return self._selection

    def clear_selection(self):
        self.set_selection(None)

    def set_selection(self, picked):
        if picked == self._selection:
            return
        self._selection = picked
        # A selected plane in orange (in the view and in the corner gizmo),
        # the rest in the accent colour.
        plane = picked is not None and picked[0] == "plane"
        self._show_pick("sel", picked, START_LINE_ORANGE if plane else ACCENT)
        self._colour_planes()
        self.selectionChanged.emit(picked)

    def _set_select_hover(self, picked):
        if picked == self._sel_hover:
            return
        self._sel_hover = picked
        # The plane's own hover colouring; the rest as an overlay actor.
        self._set_hover(picked if picked is not None and picked[0] == "plane" else None)
        self._show_pick("hover", picked if picked != self._selection else None, CAD_PLANE_HOVER_COLOR)

    def _show_pick(self, prefix, picked, color):
        """Draw `picked` ("point" / "edge" / "face" / "plane") in `color`, as
        the actors "<prefix>_point" / "_edge" / "_face" / "_plane"."""
        kind = picked[0] if picked is not None else None
        point = edge = face = plane = None
        if kind == "point":
            point = self._point_actor([picked[1]], color, 13.0)
        elif kind == "edge" and 0 <= picked[1] < len(self._edge_lines):
            edge = self._edge_actor([self._edge_lines[picked[1]]], color, 4.0)
        elif kind == "face":
            face = self._face_actor(picked[1], color)
        corners = None
        if kind == "plane" and picked[1] in _PLANES:
            corners = self._origin_plane(picked[1])
        elif kind == "plane" and picked[1] in self._cplanes:
            corners = self._cplanes[picked[1]]
        plane_fill = None
        if corners is not None:
            # Filled with a border, as the corner gizmo's plane: the plane
            # itself shows, not only its outline.
            plane_fill = self._quad_actor(corners, color, _PICKED_PLANE_OPACITY)
            plane = self._line_actor([np.array(corners + corners[:1])], color, _PICKED_PLANE_BORDER)
        self._set_actor(f"{prefix}_point", point)
        self._set_actor(f"{prefix}_edge", edge)
        self._set_actor(f"{prefix}_face", face)
        self._set_actor(f"{prefix}_plane_fill", plane_fill)
        self._set_actor(f"{prefix}_plane", plane)
        self._render()

    def _origin_plane(self, name):
        """The corners of origin plane `name` ("XY" / "XZ" / "YZ") as the
        view shows it hovered or selected: a square centred on the origin
        (the corner gizmo draws it between its axes)."""
        corners = np.array(_PLANES[name], dtype=float)
        # Half a side back along the plane's two axes (the third stays 0).
        shift = np.where(corners.max(axis=0) > 0, 0.5, 0.0)
        return [c for c in (corners - shift) * _PLANE_SIZE * self._plane_scale]

    def _face_actor(self, face, color):
        """One face of the part (its triangles), see-through over it."""
        if self._mesh is None or self._face_ids is None:
            return None
        points, triangles = self._mesh
        tris = triangles[np.asarray(self._face_ids) == face] if len(self._face_ids) == len(triangles) else []
        if not len(tris):
            return None
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(_polydata(points, tris))
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-2, -2)
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(*_rgb(color))
        actor.GetProperty().SetOpacity(0.55)
        actor.GetProperty().LightingOff()
        actor.PickableOff()
        return actor

    def edge_length(self, index):
        if not 0 <= index < len(self._edge_lines):
            return 0.0
        line = self._edge_lines[index]
        return float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum()) if len(line) > 1 else 0.0

    @staticmethod
    def _point_actor(points, color, size, offset=-66000):
        """Dots (screen-sized), drawn over the part (`offset`: how much
        nearer than it, lower is over the others)."""
        vtk_points = vtk.vtkPoints()
        verts = vtk.vtkCellArray()
        for p in points:
            verts.InsertNextCell(1, [vtk_points.InsertNextPoint(*p)])
        poly = vtk.vtkPolyData()
        poly.SetPoints(vtk_points)
        poly.SetVerts(verts)
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(poly)
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyPointOffsetParameter(offset)
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.SetColor(*_rgb(color))
        prop.SetPointSize(size)
        prop.SetRenderPointsAsSpheres(True)
        prop.LightingOff()
        actor.PickableOff()
        return actor

    def set_tool_cursor(self, tool):
        """Trim's scissors over the view while it is the tool; else the
        usual arrow."""
        if self._vtk is None:
            return
        if tool == "trim":
            from pathlib import Path  # noqa: PLC0415

            from PySide6.QtGui import QCursor, QIcon  # noqa: PLC0415

            icon = QIcon(str(Path(__file__).resolve().parent / "icons" / "scissors.svg"))
            # The click point is where the blades cross.
            self._vtk.setCursor(QCursor(icon.pixmap(24, 24), 12, 9))
        else:
            self._vtk.unsetCursor()

    def set_cursor_text(self, text):
        """The cursor's coordinates, just right of it (sketch mode)."""
        if not text or self._mouse_pos is None:
            self._cursor.hide()
            return
        self._cursor.setText(text)
        self._cursor.adjustSize()
        self._cursor.move(int(self._mouse_pos.x()) + 18, int(self._mouse_pos.y()) + 6)
        self._cursor.show()
        self._cursor.raise_()

    def set_face_ids(self, face_ids):
        """Each triangle's face index (same order as show_model's triangles)."""
        self._face_ids = face_ids

    def _display(self, pos):
        ratio = self._vtk.devicePixelRatioF() if self._vtk is not None else 1.0
        return pos.x() * ratio, (self._vtk.height() - pos.y()) * ratio - 1

    def _pick_face(self, pos):
        part = self._actors.get("part")
        face_ids = getattr(self, "_face_ids", None)
        if part is None or face_ids is None or self._renderer is None:
            return None
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.001)
        picker.InitializePickList()
        picker.AddPickList(part)
        picker.PickFromListOn()
        x, y = self._display(pos)
        if not picker.Pick(x, y, 0, self._renderer):
            return None
        return self._face_of_cell(picker.GetCellId())

    def _plane_point(self, pos):
        """The mouse on the sketch plane, in its (u, v), or None."""
        plane = getattr(self, "_sketch_plane", None)
        if plane is None or self._renderer is None:
            return None
        from . import sketch as sk  # noqa: PLC0415

        x, y = self._display(pos)
        ends = []
        for depth in (0.0, 1.0):
            self._renderer.SetDisplayPoint(x, y, depth)
            self._renderer.DisplayToWorld()
            w = self._renderer.GetWorldPoint()
            ends.append(np.array(w[:3]) / (w[3] or 1.0))
        direction = ends[1] - ends[0]
        normal = np.array(plane["normal"])
        denom = float(direction @ normal)
        if abs(denom) < 1e-12:
            return None
        t = float((np.array(plane["origin"]) - ends[0]) @ normal) / denom
        return sk.to_plane(plane, ends[0] + t * direction)

    def mm_per_pixel(self):
        """The sketch view's scale (orthographic), for snapping by pixels."""
        if self._renderer is None or self._vtk is None:
            return 0.1
        camera = self._renderer.GetActiveCamera()
        height = max(1, self._vtk.height())
        return camera.GetParallelScale() * 2.0 / height

    def begin_sketch(self, plane, extent):
        """Look straight at `plane` and draw on it; `extent` (mm) sizes the
        grid and the view."""
        from . import sketch as sk  # noqa: PLC0415

        self._sketch_plane = plane
        self._plain_blending(True)
        self.set_input_mode("sketch")
        if self._renderer is not None and not getattr(self, "_camera_observed", False):
            self._renderer.GetActiveCamera().AddObserver("ModifiedEvent", self._on_camera_modified)
            self._camera_observed = True
        grid = []
        half = max(20.0, float(np.ceil(extent / 10.0) * 10.0))
        steps = np.arange(-half, half + 1e-9, 10.0)
        for t in steps:
            grid.append(np.array([sk.to_world(plane, (t, -half), 0.02), sk.to_world(plane, (t, half), 0.02)]))
            grid.append(np.array([sk.to_world(plane, (-half, t), 0.02), sk.to_world(plane, (half, t), 0.02)]))
        actor = self._line_actor(grid, GRID_MINOR_COLOR, 1.0)
        actor.GetProperty().SetOpacity(0.6)
        self._set_actor("sketch_grid", actor)
        self._sketch_extent = extent
        self.look_at_sketch(render=False)
        self._render()

    def look_at_sketch(self, render=True):
        """Look straight at the sketch plane again (Look At)."""
        from . import sketch as sk  # noqa: PLC0415

        plane, extent = self._sketch_plane, self._sketch_extent
        if plane is None:
            return
        if self._renderer is not None:
            camera = self._renderer.GetActiveCamera()
            origin = np.array(plane["origin"])
            camera.SetParallelProjection(True)
            camera.SetFocalPoint(*origin)
            camera.SetPosition(*(origin + np.array(plane["normal"]) * extent * 4))
            camera.SetViewUp(*sk.ydir(plane))
            camera.SetParallelScale(extent * 0.6)
            self._renderer.ResetCameraClippingRange()
        if render:
            self._render()

    def end_sketch(self):
        self._sketch_plane = None
        self._plain_blending(False)
        self._cursor.hide()
        self.set_input_mode(None)
        for key in ("sketch_grid", "sketch", "sketch_halo", "sketch_preview", "sketch_snap", "sketch_fill",
                    "sketch_dims", "sketch_dims_hot", "sketch_dims_selected", "sketch_construction",
                    "sketch_points", "sketch_points_halo", "sketch_selected", "sketch_selected_points", "sketch_arrows",
                    "sketch_arrows_hot", "sketch_arrows_selected", "sketch_dims_hover", "sketch_arrows_hover",
                    "sketch_hover", "sketch_hover_points", "sketch_badges", "sketch_badges_selected",
                    "sketch_badges_hover", "sketch_box", "sketch_box_fill"):
            self._set_actor(key, None)
        self._set_dim_labels([])
        self._drawn_inputs.clear()
        self._drawn_labels = None
        self.reset_view()

    def _on_camera_modified(self, _camera, _event):
        if self._sketch_plane is not None:
            self._zoom_timer.start()

    def _check_sketch_zoom(self):
        if self._sketch_plane is None or self._renderer is None:
            return
        scale = self.mm_per_pixel()
        if self._sketch_scale is None or abs(scale - self._sketch_scale) > self._sketch_scale * 0.02:
            self._sketch_scale = scale
            self.sketchZoomChanged.emit()
        self.sketchCameraMoved.emit()

    def widget_pos(self, world):
        """Where a world point is drawn, in this widget's coordinates (a
        QPoint), or None (no 3D yet, or behind the camera)."""
        if self._renderer is None or self._vtk is None:
            return None
        width, height = self._renderer.GetSize()
        if width <= 0 or height <= 0:
            return None
        screen, w = self._screen(np.array([world], dtype=float))
        if w[0] <= 0:
            return None
        ratio = self._vtk.devicePixelRatioF()
        x = screen[0, 0] / ratio
        y = self._vtk.height() - (screen[0, 1] + 1) / ratio
        return self._vtk.mapTo(self, QPoint(int(round(x)), int(round(y))))

    def set_sketch_drawing(self, entities, preview, snap, fills=(), dims=(), construction=(), points=(),
                           selected=(), selected_points=(), hover=(), hover_points=(), badges=(), box=None,
                           trim=(), stroke=(), open_ends=(), origin=()):
        """World polylines: the sketch's entities, the rubber band, and the
        snap marks; `fills`: the closed profiles as (ring, is_hole), outer
        rings counterclockwise and holes clockwise; `dims`: each dimension
        as (lines, text position, text, state, arrowheads), the state ""
        (drawn plain), "edit" (its value is being typed: orange) or
        "selected", each arrowhead three world points; `construction`: the
        construction lines; `points`: the shapes' points (world), as dots;
        `selected` / `selected_points`: the selected shape's lines and the
        selected points (CAD_SKETCH_SELECTED_COLOR, thicker); `hover` /
        `hover_points`: the shape or point under the pointer
        (CAD_PLANE_HOVER_COLOR, as the picking hover); a dimension under it
        has the state "hover"; `badges`: the constraints' badges as
        (polylines, state), state "", "selected" or "hover"
        (CAD_SKETCH_CONSTRAINT_COLOR when plain); `box`: Select's box
        being dragged, (outline polylines, its four corners, crossing):
        CAD_SKETCH_CONSTRAINT_COLOR, solid for a window (left to right),
        dashed for a crossing box, over a faint fill of that colour;
        `trim`: the pieces Trim would remove (STATUS_HIGH, thick);
        `stroke`: Trim's drag (CAD_SKETCH_CONSTRAINT_COLOR); `open_ends`:
        rings round the ends that touch nothing (START_LINE_ORANGE); `origin`:
        the model's origin in the sketch plane, one point (CAD_PLANE_COLOR)."""
        # Only what changed is built again: a pointer move with a drawing
        # tool changes the rubber band and the snap cross, not the rest.
        drawn = self._drawn

        def over(lines, color, width):
            # Marks on the shapes: nearer than their lines and halo.
            return self._nearer(self._line_actor(lines, color, width), -12000.0)
        # The halo first, and the line a little nearer (_sketch_line_actor).
        drawn("sketch_halo", entities, lambda: self._halo_actor(entities, self._sketch_width("sketch")))
        drawn("sketch", entities, lambda: self._sketch_line_actor(entities, self._sketch_width("sketch")))
        drawn("sketch_construction", construction, lambda: self._line_actor(construction, TEXT_MUTED, 1.5))
        drawn("sketch_points_halo", points,
              lambda: self._point_actor(points, cad_sketch_halo(self._sketch_color),
                                        self._sketch_dot_px() + _HALO_PX, -58000))
        drawn("sketch_points", points, lambda: self._point_actor(points, self._sketch_color, self._sketch_dot_px(),
                                                                         -60000))
        # The origin (`origin`: one world point): a point to snap and hold
        # shapes to, drawn bigger and in the plane colour, always.
        drawn("sketch_origin", origin, lambda: self._point_actor(origin, CAD_PLANE_COLOR, 10.0))
        drawn("sketch_selected", selected, lambda: over(selected, CAD_SKETCH_SELECTED_COLOR, self._sketch_px + 1.5))
        drawn("sketch_selected_points", selected_points,
              lambda: self._point_actor(selected_points, CAD_SKETCH_SELECTED_COLOR, self._sketch_dot_px() + 4.0))
        drawn("sketch_hover", hover, lambda: over(hover, CAD_PLANE_HOVER_COLOR, self._sketch_px + 1.0))
        drawn("sketch_hover_points", hover_points, lambda: self._point_actor(hover_points, CAD_PLANE_HOVER_COLOR, self._sketch_dot_px() + 3.0))
        drawn("sketch_preview", preview, lambda: over(preview, START_LINE_ORANGE, 2.0))
        drawn("sketch_snap", snap, lambda: over(snap, START_LINE_ORANGE, 2.0))
        drawn("sketch_fill", fills, lambda: self._fill_actor(fills))
        # Green either way (solid: window, dashed: crossing), apart from
        # the blue of what it selects.
        box_color = CAD_SKETCH_CONSTRAINT_COLOR
        drawn("sketch_box", box[0] if box else (), lambda: over(box[0], box_color, 1.5))
        drawn("sketch_box_fill", box[1] if box else (), lambda: self._quad_actor(box[1], box_color, 0.12))
        drawn("sketch_trim", trim, lambda: over(trim, STATUS_HIGH, 4.0))
        drawn("sketch_stroke", stroke, lambda: over(stroke, CAD_SKETCH_CONSTRAINT_COLOR, 2.0))
        drawn("sketch_open_ends", open_ends, lambda: over(open_ends, START_LINE_ORANGE, 2.0))
        # Thinner than the shapes, as on a drawing: a dimension annotates.
        for suffix, state, color, width in (("", "", self._dim_color, 1.0),
                                            ("_hot", "edit", START_LINE_ORANGE, 1.0),
                                            ("_selected", "selected", CAD_SKETCH_SELECTED_COLOR, 1.5),
                                            ("_hover", "hover", CAD_PLANE_HOVER_COLOR, 1.3)):
            lines = [line for d in dims if d[3] == state for line in d[0]]
            arrows = [arrow for d in dims if d[3] == state for arrow in d[4]]
            drawn("sketch_dims" + suffix, lines, lambda lines=lines, c=color, w=width: over(lines, c, w))
            drawn("sketch_arrows" + suffix, arrows, lambda arrows=arrows, c=color: self._triangle_actor(arrows, c))
        labels = [(position, text, state) for _lines, position, text, state, _arrows in dims]
        if labels != self._drawn_labels:
            self._drawn_labels = labels
            self._set_dim_labels(labels)
        # Thin, so a sketch with many constraints stays readable.
        for suffix, state, color, width in (("", "", CAD_SKETCH_CONSTRAINT_COLOR, 1.0),
                                            ("_selected", "selected", CAD_SKETCH_SELECTED_COLOR, 1.6),
                                            ("_hover", "hover", CAD_PLANE_HOVER_COLOR, 1.4)):
            lines = [line for badge, s in badges if s == state for line in badge]
            drawn("sketch_badges" + suffix, lines, lambda lines=lines, c=color, w=width: over(lines, c, w))
        self._render_soon()

    @staticmethod
    def _triangle_actor(triangles, color):
        """Filled triangles (the dimension arrowheads), each three world
        points, over the sketch."""
        points = vtk.vtkPoints()
        cells = vtk.vtkCellArray()
        for triangle in triangles:
            cells.InsertNextCell(3, [points.InsertNextPoint(*p) for p in triangle])
        poly = vtk.vtkPolyData()
        poly.SetPoints(points)
        poly.SetPolys(cells)
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(poly)
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.SetColor(*_rgb(color))
        prop.LightingOff()
        actor.PickableOff()
        return actor

    @staticmethod
    def _quad_actor(corners, color, opacity):
        """A flat see-through quad (four world corners)."""
        points = vtk.vtkPoints()
        cells = vtk.vtkCellArray()
        cells.InsertNextCell(4, [points.InsertNextPoint(*p) for p in corners])
        poly = vtk.vtkPolyData()
        poly.SetPoints(points)
        poly.SetPolys(cells)
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(poly)
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.SetColor(*_rgb(color))
        prop.SetOpacity(opacity)
        prop.LightingOff()
        actor.PickableOff()
        return actor

    @staticmethod
    def _fill_actor(rings):
        """The closed profiles filled see-through blue; holes stay open (the
        triangulator leaves a clockwise ring inside a counterclockwise one
        empty)."""
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(CadView._fill_poly(rings))
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.SetColor(*_rgb(CAD_SKETCH_FILL_COLOR))
        prop.SetOpacity(CAD_SKETCH_FILL_OPACITY)
        prop.LightingOff()
        actor.PickableOff()
        return actor

    @staticmethod
    def _fill_poly(rings):
        """The rings triangulated (holes left open)."""
        points = vtk.vtkPoints()
        cells = vtk.vtkCellArray()
        for ring, _hole in rings:
            ids = []
            for p in ring:
                ids.append(points.InsertNextPoint(*p))
            ids.append(ids[0])
            cells.InsertNextCell(len(ids), ids)
        poly = vtk.vtkPolyData()
        poly.SetPoints(points)
        poly.SetLines(cells)
        triangulator = vtk.vtkContourTriangulator()
        triangulator.SetInputData(poly)
        triangulator.Update()
        return triangulator.GetOutput()

    def set_design_look(self, color, text_px):
        """The dimensions' colour and text size (px) (Settings > Design >
        Viewport): built again at the next sketch drawing."""
        look = (color, int(text_px))
        if look == (self._dim_color, self._dim_px):
            return
        self._dim_color, self._dim_px = look
        # The plain dimensions' lines and arrows and every text: their
        # inputs are the same, their colour isn't.
        for key in ("sketch_dims", "sketch_arrows"):
            self._drawn_inputs.pop(key, None)
        self._drawn_labels = None

    def _set_dim_labels(self, labels):
        """The dimension texts: billboards, so they face the screen and keep
        their size at any zoom."""
        for actor in self._dim_labels:
            if self._renderer is not None:
                self._renderer.RemoveActor(actor)
        self._dim_labels = []
        colors = {"edit": START_LINE_ORANGE, "selected": CAD_SKETCH_SELECTED_COLOR, "hover": CAD_PLANE_HOVER_COLOR}
        for position, text, state in labels:
            actor = vtk.vtkBillboardTextActor3D()
            actor.SetInput(text)
            actor.SetPosition(*position)
            prop = actor.GetTextProperty()
            prop.SetFontSize(self._dim_px)
            # Plain, in the colour of its own lines and arrows: the value
            # reads as part of the dimension, not as a label over it.
            prop.SetBold(False)
            prop.SetColor(*_rgb(colors.get(state, self._dim_color)))
            # On a chip (white text vanished over the light grey part), in
            # the dimension line's break; no frame round it. Always the
            # theme's dark chip, whatever the panels' look: a light chip
            # washed the coloured values out.
            prop.SetBackgroundColor(*_rgb(PANEL_BG))
            prop.SetBackgroundOpacity(CAD_DIMENSION_CHIP_OPACITY)
            prop.SetFrame(False)
            prop.SetJustificationToCentered()
            prop.SetVerticalJustificationToCentered()
            actor.PickableOff()
            self._dim_labels.append(actor)
            if self._renderer is not None:
                self._renderer.AddActor(actor)

    @staticmethod
    def _line_actor(lines, color, width):
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(_polylines([np.asarray(line, dtype=float) for line in lines]))
        # Over the part's faces it lies on.
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(*_rgb(color))
        actor.GetProperty().SetLineWidth(width)
        actor.GetProperty().LightingOff()
        return actor

    def _halo_actor(self, lines, width):
        """The edge round sketch lines drawn `width` px wide."""
        return self._nearer(self._line_actor(lines, cad_sketch_halo(self._sketch_color), width + _HALO_PX), -4000.0)

    def _sketch_line_actor(self, lines, width):
        """Sketch lines, a little nearer than their halo, which has the
        same depth."""
        return self._nearer(self._line_actor(lines, self._sketch_color, width), -8000.0)

    @staticmethod
    def _nearer(actor, units):
        """Line `actor` drawn a little nearer: seen at an angle, half the
        width of a line lying on a face went under it."""
        actor.GetMapper().SetRelativeCoincidentTopologyLineOffsetParameters(-1.0, units)
        return actor

    def _set_sketch_lines(self, key, lines):
        """Sketch lines in the sketch colour with their halo under them
        (added first); none: removed."""
        width = self._sketch_width(key)
        self._set_actor(key + "_halo", self._halo_actor(lines, width) if lines else None)
        self._set_actor(key, self._sketch_line_actor(lines, width) if lines else None)

    def set_mouse_buttons(self, buttons):
        """A new mouse preset (Settings > Interface)."""
        self._mouse_buttons = dict(buttons)
        if self._style is not None:
            self._style.set_buttons(buttons)

    def showEvent(self, event):
        super().showEvent(event)
        self.initialize()
        self._render()

    def _plain_blending(self, on):
        """While sketching: see-through things (grid, fill, dimension
        text) blended in one plain pass instead of depth peeling. Peeling
        costs about 20 ms a frame on the Pi (several full-screen passes),
        half of every redraw while the pointer moves; a sketch is flat, so
        plain blending looks the same (checked pixel for pixel). The 3D
        model's crossing origin planes still need peeling, so it comes
        back when the sketch ends."""
        if self._renderer is None:
            return
        if on:
            self._renderer.UseDepthPeelingOff()
            self._renderer.SetPass(vtk.vtkRenderStepsPass())
        else:
            self._renderer.SetPass(None)
            self._renderer.UseDepthPeelingOn()

    def _render_soon(self):
        """One render once the queued events are handled: pointer moves
        that come faster than frames redraw the sketch, but only the last
        one is rendered, so the drawing keeps up with the pointer."""
        if self._render_timer is None:
            self._render_timer = QTimer(self)
            self._render_timer.setSingleShot(True)
            self._render_timer.setInterval(0)
            self._render_timer.timeout.connect(self._render)
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _render(self):
        # Not while hidden: nothing to paint (and with a native window,
        # rendering into a hidden one fails on Windows: wglMakeCurrent).
        # Render() asks for a repaint: both widgets render in their paint.
        if self._vtk is not None and self._vtk.isVisible() and not self._shut_down:
            self._vtk.Render()

    def snapshot_png(self, max_side=1600):
        """The 3D view as PNG bytes, or None before the view has a
        renderer. For the Claude Code link (design_link.py)."""
        if self._vtk is None:
            return None
        if hasattr(self._vtk, "grabFramebuffer"):
            # A QOpenGLWidget (vtk_gl_widget): VTK can only read its
            # pixels inside Qt's paint, which grabFramebuffer runs.
            image = self._vtk.grabFramebuffer()
        else:
            # VTK's native widget (Desktop layout): read the window back.
            window = self._vtk.GetRenderWindow()
            window.Render()
            grab = vtk.vtkWindowToImageFilter()
            grab.SetInput(window)
            grab.ReadFrontBufferOff()
            grab.Update()
            writer = vtk.vtkPNGWriter()
            writer.WriteToMemoryOn()
            writer.SetInputConnection(grab.GetOutputPort())
            writer.Write()
            data = writer.GetResult()
            image = QImage.fromData(bytes(memoryview(data)), "PNG") if data is not None else QImage()
        if image.isNull():
            return None
        if image.hasAlphaChannel():
            # The GL picture's background is see-through: on the view's
            # own background, as the operator sees it.
            flat = QImage(image.size(), QImage.Format_RGB888)
            flat.fill(QColor(APP_BG))
            painter = QPainter(flat)
            painter.drawImage(0, 0, image)
            painter.end()
            image = flat
        if max(image.width(), image.height()) > max_side:
            image = image.scaled(max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        return bytes(data.data())

    def shutdown(self):
        """Release the OpenGL window before the widget is deleted."""
        self._shut_down = True
        if getattr(self, "_gizmo", None) is not None:
            self._gizmo.SetEnabled(0)
        if self._vtk is not None:
            self._vtk.setUpdatesEnabled(False)
            self._vtk.Finalize()

    # -- grid ----------------------------------------------------------------

    def _grid_layout(self):
        """(cell, centre u, centre v, half size) for the camera now: the
        cell from the view's width, the centre the point looked at (on the
        XY plane) snapped to a major line."""
        camera = self._renderer.GetActiveCamera()
        if camera.GetParallelProjection():
            width = 2.0 * camera.GetParallelScale()
        else:
            width = 2.0 * camera.GetDistance() * np.tan(np.radians(camera.GetViewAngle() / 2.0))
        cell = grid_cell(width / _GRID_CELLS)
        major = cell * _GRID_MAJOR
        half = float(np.ceil(width * _GRID_REACH / major) * major)
        fx, fy, _fz = camera.GetFocalPoint()
        return (cell, float(np.round(fx / major) * major), float(np.round(fy / major) * major), half)

    def _on_camera_moved(self, _camera=None, _event=None):
        """A zoom or a pan: the grid again when its cell or its place
        changed (an orbit keeps it). The numbers follow the eye."""
        if self._renderer is not None and not self._shut_down and self._grid_layout() != self._grid_key:
            self._build_grid()
        if self._number_actors:
            self._place_numbers()

    def _reach_grid(self, renderer=None, _event=None):
        """After the near and far planes were set from the part: the far one
        out to the grid's far side. The near one stays (the grid isn't
        counted): a near plane close to the eye would cost the depth
        precision that hides the part's back edges (they showed through
        its faces when zoomed out)."""
        renderer = renderer or self._renderer
        camera = renderer.GetActiveCamera()
        near, far = camera.GetClippingRange()
        far = max(far, camera.GetDistance() + 2.0 * self._grid_half)
        # In front of the part, the ground nearest the eye that the view
        # shows (its bottom edge): not cut off by the near plane.
        ground = grid_near(camera, renderer.GetTiledAspectRatio(), _GRID_Z)
        if ground is not None:
            near = min(near, 0.9 * ground)
        camera.SetClippingRange(max(near, far * 1e-5), far)

    def _build_grid(self):
        """The ground grid (as the machine view's: lines only, no numbers)
        round the point looked at, its cell following the zoom, and the
        origin axes."""
        from cnc_ui.widgets.viewport3d import _build_grid_actor  # noqa: PLC0415

        if self._renderer is None:
            return
        for actor in self._grid_actors:
            self._renderer.RemoveActor(actor)
        width, depth, _thickness = self._plate
        key = self._grid_layout()
        cell, cu, cv, half = key
        self._grid_key, self._grid_half = key, half
        grid, _x_labels, _y_labels, _colors, origin = _build_grid_actor(
            (cu - half, cu + half), (cv - half, cv + half), minor_spacing=cell, major_every=_GRID_MAJOR, z=_GRID_Z)
        # Not counted for the near and far planes (_reach_grid).
        grid.UseBoundsOff()
        origin.UseBoundsOff()
        size = _PLANE_SIZE * 1.4 if self._empty else max(10.0, min(width, depth) * 0.15)
        axes = self._origin_axes(size)
        self._set_plane_scale(max(1.0, size / _PLANE_SIZE))
        self._grid_actors = [grid, origin, axes]
        for actor in self._grid_actors:
            self._renderer.AddActor(actor)

    @staticmethod
    def _origin_axes(size):
        """The X / Y / Z axes at the origin, `size` mm long: thin lines with
        a small cone at the end, in the corner gizmo's colours, so the two
        read as the same axes."""
        axes = vtk.vtkAxesActor()
        axes.SetTotalLength(size, size, size)
        axes.SetShaftTypeToLine()
        axes.SetTipTypeToCone()
        axes.SetNormalizedShaftLength(1.0 - _ORIGIN_TIP, 1.0 - _ORIGIN_TIP, 1.0 - _ORIGIN_TIP)
        axes.SetNormalizedTipLength(_ORIGIN_TIP, _ORIGIN_TIP, _ORIGIN_TIP)
        axes.SetConeRadius(_ORIGIN_CONE_RADIUS)
        axes.SetConeResolution(24)
        axes.AxisLabelsOff()
        for shaft, tip, color in ((axes.GetXAxisShaftProperty(), axes.GetXAxisTipProperty(), AXIS_X_COLOR),
                                  (axes.GetYAxisShaftProperty(), axes.GetYAxisTipProperty(), AXIS_Y_COLOR),
                                  (axes.GetZAxisShaftProperty(), axes.GetZAxisTipProperty(), AXIS_Z_COLOR)):
            shaft.SetColor(*_rgb(color))
            shaft.SetLineWidth(_ORIGIN_AXIS_WIDTH)
            tip.SetColor(*_rgb(color))
        axes.PickableOff()
        return axes

    @staticmethod
    def _marker_renderer(widget, window, main):
        """The renderer an enabled vtkOrientationMarkerWidget draws its
        marker in. Some VTK builds have GetRenderer() for it; Debian's VTK
        9.3 (the Pi) doesn't, which hid the gizmo's planes there. The
        widget adds that renderer to the render window when enabled, so
        find it there: the one holding the marker."""
        get = getattr(widget, "GetRenderer", None)
        renderer = get() if callable(get) else None
        if renderer is not None:
            return renderer
        marker = widget.GetOrientationMarker()
        renderers = window.GetRenderers()
        renderers.InitTraversal()
        for _ in range(renderers.GetNumberOfItems()):
            renderer = renderers.GetNextItem()
            if renderer is not None and renderer is not main and renderer.GetViewProps().IsItemPresent(marker):
                return renderer
        return None

    @staticmethod
    def _build_orientation_gizmo(interactor, planes=None):
        """X / Y / Z arrows in the bottom-left corner, turning with the
        camera (as in a CAD program), with the XY / XZ / YZ planes as small
        squares between them (`planes` gets their actors: name -> (fill,
        border)): a tap on one picks that plane (CadView._pick_gizmo); a drag
        there still orbits the part."""
        axes = vtk.vtkAxesActor()
        axes.SetShaftTypeToCylinder()
        axes.SetCylinderRadius(0.04)
        axes.SetConeRadius(0.3)
        axes.SetTotalLength(1.0, 1.0, 1.0)
        for caption, color, prop in (
            (axes.GetXAxisCaptionActor2D(), AXIS_X_COLOR, axes.GetXAxisShaftProperty()),
            (axes.GetYAxisCaptionActor2D(), AXIS_Y_COLOR, axes.GetYAxisShaftProperty()),
            (axes.GetZAxisCaptionActor2D(), AXIS_Z_COLOR, axes.GetZAxisShaftProperty()),
        ):
            prop.SetColor(*_rgb(color))
            text = caption.GetCaptionTextProperty()
            text.SetColor(*_rgb(color))
            text.SetFontSize(14)
            text.BoldOn()
            text.ItalicOff()
            text.ShadowOff()
        for prop, color in ((axes.GetXAxisTipProperty(), AXIS_X_COLOR), (axes.GetYAxisTipProperty(), AXIS_Y_COLOR),
                            (axes.GetZAxisTipProperty(), AXIS_Z_COLOR)):
            prop.SetColor(*_rgb(color))
        marker = axes
        if planes is not None:
            marker = vtk.vtkPropAssembly()
            marker.AddPart(axes)
            for name, corners in _PLANES.items():
                square = [tuple(c * _GIZMO_PLANE for c in corner) for corner in corners]
                fill = CadView._quad_actor(square, CAD_PLANE_COLOR, 0.6)
                fill.PickableOn()
                border = CadView._line_actor([np.array(square + square[:1], dtype=float)], CAD_PLANE_COLOR, 1.5)
                border.PickableOff()
                marker.AddPart(fill)
                marker.AddPart(border)
                planes[name] = (fill, border)
        widget = vtk.vtkOrientationMarkerWidget()
        widget.SetOrientationMarker(marker)
        widget.SetInteractor(interactor)
        widget.SetViewport(0.0, 0.0, 0.16, 0.24)        # until the first resize (_size_gizmo)
        widget.SetEnabled(1)
        widget.InteractiveOff()
        return widget

    # -- content ----------------------------------------------------------------

    def set_plate(self, width, depth, thickness):
        """The grid follows the plate's size."""
        plate = (float(width), float(depth), float(thickness))
        if plate != self._plate:
            self._plate = plate
            self._build_grid()
            self._render()

    def set_scene(self, empty):
        """An empty part (origin planes, grid centred on the origin) or one
        from the 2D design (grid over the plate)."""
        empty = bool(empty)
        if empty != self._empty:
            self._empty = empty
            self._build_grid()
            self._show_planes()
            self.reset_view()

    def set_hint(self, text, warning=False):
        """A message instead of the model (kernel missing, building...).
        The hint label is hidden once the 3D view is up (initialize), so
        then it goes to the status line too: a missing kernel left the
        planes on screen, Extrude still accepted, and no word why no solid
        appeared. `warning`: in the warning colour."""
        self._hint.setText(text)
        if self._vtk is not None:
            self.set_status(text, warning)

    def set_status(self, text, warning=False):
        self._status.setText(text)
        self._status.setStyleSheet(
            _OVERLAY_TEXT + (f" color: {START_LINE_ORANGE}; font-size: 14px; font-weight: 600;"
                             if warning else ""))
        apply_look(self._status, getattr(self, "_look", {}))
        # Shown with the other overlays once the view is up; no empty chip.
        self._status.setVisible(bool(text) and self._view_bar.isVisible())
        self._place_overlays()

    def set_bodies(self, face_bodies, edge_bodies):
        """Which body each face and each edge of the next show_model is on
        (numpy int arrays, or None: one body)."""
        self._face_bodies = face_bodies
        self._edge_bodies = edge_bodies

    def model_edges(self):
        """The saved part's edges (world polylines), for the sketch's
        Project."""
        return [np.asarray(line, dtype=float) for line in getattr(self, "_model_lines", [])]

    def set_hidden_bodies(self, hidden):
        """The Browser's body eyes: the bodies (indices) not drawn; their
        faces and edges can't be picked either."""
        hidden = frozenset(int(i) for i in hidden)
        if hidden == self._hidden_bodies:
            return
        self._hidden_bodies = hidden
        if self._mesh is not None:
            lines = getattr(self, "_model_lines", [])
            self._set_edges(lines)
            self._draw_numbers()
            self._draw_part(self._mesh[0], self._mesh[1], lines, saved=True)
            self._render()

    def _visible_part(self, triangles, lines):
        """The saved part's triangles and lines with the hidden bodies'
        left out, and the kept triangles' indices (None: all kept)."""
        face_ids, bodies = self._face_ids, self._face_bodies
        if not self._hidden_bodies or face_ids is None or bodies is None or len(face_ids) != len(triangles) \
                or (len(face_ids) and int(np.max(face_ids)) >= len(bodies)):
            return triangles, lines, None
        hidden = np.array(sorted(self._hidden_bodies))
        keep = ~np.isin(np.asarray(bodies)[np.asarray(face_ids)], hidden)
        cells = np.nonzero(keep)[0]
        if self._edge_bodies is not None and len(self._edge_bodies) == len(lines):
            lines = [line for line, body in zip(lines, self._edge_bodies) if int(body) not in self._hidden_bodies]
        return np.asarray(triangles)[keep], lines, cells

    def _face_of_cell(self, cell):
        """The face index of a picked cell of the drawn part, or None."""
        if self._shown_cells is not None:
            if not 0 <= cell < len(self._shown_cells):
                return None
            cell = int(self._shown_cells[cell])
        return int(self._face_ids[cell]) if 0 <= cell < len(self._face_ids) else None

    def _draw_part(self, points, triangles, lines, saved=False):
        """The part's faces and edges (the saved part, with the bodies
        hidden in the Browser left out, or a preview)."""
        self._shown_cells = None
        if saved:
            triangles, lines, self._shown_cells = self._visible_part(triangles, lines)
        poly = _polydata(points, triangles)
        # Flat faces stay flat, cylinders smooth: split normals at 30 deg.
        normals = vtk.vtkPolyDataNormals()
        normals.SetInputData(poly)
        normals.SetFeatureAngle(30.0)
        normals.SplittingOn()
        normals.ConsistencyOn()
        normals.Update()
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(normals.GetOutput())
        # The edges are drawn on top of the faces they bound, not half
        # hidden in them.
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        part = vtk.vtkActor()
        part.SetMapper(mapper)
        prop = part.GetProperty()
        prop.SetColor(*_rgb(NCCAM_PART_COLOR))
        prop.SetAmbient(0.25)
        prop.SetDiffuse(0.75)
        prop.SetSpecular(0.15)
        self._set_actor("part", part)
        edge_mapper = vtk.vtkPolyDataMapper()
        edge_mapper.SetInputData(_polylines([np.asarray(line) for line in lines]))
        edge_actor = vtk.vtkActor()
        edge_actor.SetMapper(edge_mapper)
        edge_actor.GetProperty().SetColor(*_rgb(CAD_EDGE_COLOR))
        edge_actor.GetProperty().SetLineWidth(1.5)
        self._set_actor("edges", edge_actor)
        self._apply_body_visible()

    def show_draft(self, points, triangles, lines):
        """A preview (a feature's values before OK): its faces and edges
        are drawn, but picking keeps the saved part's edges and faces
        (`_edges`, `_mesh`, the face ids), so edges picked for a fillet
        stay the same ones while its preview changes the part."""
        if points is None or not len(triangles):
            self._set_actor("part", None)
            self._set_actor("edges", None)
            self._render()
            return
        self._draw_part(points, triangles, lines)
        self._render()

    def show_model(self, points, triangles, lines):
        """The kernel's mesh (N, 3) / (M, 3) and edges (list of (K, 3)); no
        triangles: an empty part (nothing joined yet)."""
        self.set_selection(None)
        self._set_select_hover(None)
        if points is None or not len(triangles):
            self._mesh = None
            self._set_actor("part", None)
            self._set_actor("edges", None)
            self._set_edges([])
            self._draw_numbers()
            had = self._bounds is not None
            self._bounds = None
            if had:
                self._build_grid()
            self._show_planes()
            self._render()
            return
        self._mesh = (np.asarray(points, dtype=float), np.asarray(triangles))
        self._model_lines = list(lines)
        self._set_edges(lines)
        self._draw_numbers()
        self._draw_part(points, triangles, lines, saved=True)

        first = self._bounds is None
        if len(points):
            self._bounds = (points[:, 0].min(), points[:, 0].max(), points[:, 1].min(),
                            points[:, 1].max(), points[:, 2].min(), points[:, 2].max())
        if self._empty:
            self._build_grid()  # the grid grows with the part
        self._show_planes()
        if first and self._input_mode != "sketch":
            self.reset_view()
        else:
            self._render()

    def clear(self):
        for key in list(self._actors):
            self._set_actor(key, None)
        self._bounds = None
        self._render()

    def _drawn(self, key, data, build):
        """Actor `key` for `data` (built by `build`, none when `data` is
        empty), unless it shows that data already."""
        if not data:
            self._drawn_inputs.pop(key, None)
            self._set_actor(key, None)
            return
        if key in self._actors and self._drawn_inputs.get(key) == data:
            return
        self._drawn_inputs[key] = data
        self._set_actor(key, build())

    def _set_actor(self, key, actor, renderer=None):
        """Actor `key` (None: removed), in `renderer` (default the main
        one; a key always goes to the same one)."""
        renderer = renderer or self._renderer
        old = self._actors.pop(key, None)
        if old is not None and renderer is not None:
            renderer.RemoveActor(old)
        if actor is not None:
            self._actors[key] = actor
            if renderer is not None:
                renderer.AddActor(actor)

    # -- camera (as viewport3d.set_camera_view) ----------------------------------

    def _scene(self):
        width, depth, thickness = self._plate
        empty_box = _START_VIEW_BOX
        b = self._bounds or (empty_box if self._empty else (0.0, width, 0.0, depth, 0.0, thickness))
        focal = ((b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2)
        size = max(b[1] - b[0], b[3] - b[2], b[5] - b[4], 1.0)
        return focal, size

    def set_camera_view(self, name):
        if name not in _VIEWS:
            return
        self._view = name
        self._view_buttons[name].setChecked(True)
        if self._renderer is None:
            return
        camera = self._renderer.GetActiveCamera()
        focal, size = self._scene()
        dist = size * 2.0
        camera.SetFocalPoint(*focal)
        directions = {"Top": ((0, 0, 1), (0, 1, 0)), "Front": ((0, -1, 0), (0, 0, 1)),
                      "Side": ((1, 0, 0), (0, 0, 1)), "Perspective": ((-0.6, -0.6, 0.6), (0, 0, 1))}
        direction, up = directions[name]
        if name == "Perspective" and self._empty and self._bounds is None:
            # Only the origin planes (squares from the origin out along +X,
            # +Y, +Z): look into their corner from the + side, so XY lies in
            # front of XZ and YZ and all three can be tapped. From the usual
            # front-left the two upright ones would hide XY.
            direction = (0.6, 0.6, 0.6)
        camera.SetParallelProjection(name != "Perspective")
        camera.SetPosition(*(np.array(focal) + dist * np.array(direction)))
        camera.SetViewUp(*up)
        self.fit()
        if self._style is not None:
            # The orbit's elevation limit counts from this view (not from
            # Top's pole, where orbiting would flip).
            limit = self._style._ELEVATION_LIMIT
            elevation = float(np.degrees(np.arcsin(np.clip(direction[2] / np.linalg.norm(direction), -1, 1))))
            self._style._elevation = max(-limit, min(limit, elevation))

    def _scene_box(self):
        width, depth, thickness = self._plate
        return self._bounds or (_START_VIEW_BOX if self._empty else (0.0, width, 0.0, depth, 0.0, thickness))

    def fit_all(self):
        """Perspective, framing the whole part together with the origin and
        its planes (the grid fills any view, so it doesn't count): a double
        tap on Perspective."""
        self.set_camera_view("Perspective")
        box = self._scene_box()
        # The origin planes: squares from the origin out along +X, +Y, +Z.
        origin = (0.0, _PLANE_SIZE) * 3
        both = tuple(min(a, b) if i % 2 == 0 else max(a, b) for i, (a, b) in enumerate(zip(box, origin)))
        self.fit(both)

    def fit(self, box=None):
        """Fit the part (or the plate; `box` when given) in view, keeping
        the direction."""
        if self._renderer is None:
            return
        camera = self._renderer.GetActiveCamera()
        b = box or self._scene_box()
        focal = ((b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2)
        size = max(b[1] - b[0], b[3] - b[2], b[5] - b[4], 1.0)
        direction = np.array(camera.GetPosition()) - np.array(camera.GetFocalPoint())
        norm = np.linalg.norm(direction) or 1.0
        camera.SetFocalPoint(*focal)
        self._renderer.ResetCamera(*b)
        camera.SetPosition(*(np.array(focal) + direction / norm * camera.GetDistance()))
        self._renderer.ResetCamera(*b)
        if camera.GetParallelProjection():
            camera.SetParallelScale(size * 0.6)
        self._renderer.ResetCameraClippingRange()
        self._render()

    def reset_view(self):
        self.set_camera_view("Perspective")

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
import collections
import logging
import math
import time

import numpy as np
import vtk
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from pathlib import Path
from .vtk_gl_widget import make_vtk_widget

from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QFrame,
    QLabel,
    QProgressBar,
    QPushButton,
    QToolButton,
    QButtonGroup,
    QComboBox,
    QMenu,
    QWidget,
)
from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QCursor, QFont, QFontInfo, QFontMetrics, QIcon, QImage, QPainter, QPen, QPixmap,
    QRegion,
)

from .. import camera_config, interface_config
from ..qt_util import connect_while
from ..theme import (
    PANEL_STYLE,
    APP_BG,
    ACCENT,
    TOGGLE_STYLE,
    TEXT_COLOR,
    BORDER,
    MENU_STYLE,
    COMBO_STYLE,
    PLAY_BUTTON_STYLE,
    START_LINE_PLAY_STYLE,
    START_LINE_TEXT,
    PAUSE_BUTTON_STYLE,
    STOP_BUTTON_STYLE,
    STOP_RED,
    STOP_RED_HOVER,
    CLOSE_BUTTON_STYLE,
    TOOLPATH_FEED_COLOR,
    TOOLPATH_RAPID_COLOR,
    TOOLPATH_TLS_COLOR,
    TOOLPATH_TOOL_CHANGE_COLOR,
    TOOLPATH_PLUNGE_COLOR,
    TOOLPATH_FINISHED_COLOR,
    TOOLPATH_OUT_OF_BOUNDS_COLOR,
    TOOLPATH_SELECTED_LINE_COLOR,
    TOOLPATH_JOG_COLOR,
    SLOT_COLORS,
    WORKSPACE_COLORS,
    AXIS_X_COLOR,
    AXIS_Y_COLOR,
    AXIS_Z_COLOR,
    MACHINE_BOUNDS_COLOR,
    MACHINE_BOUNDS_CORNER_COLOR,
    GRID_MAJOR_COLOR,
    GRID_MINOR_COLOR,
    GRID_TEXT_COLOR,
    HOME_MARKER_COLOR,
    DISABLED_TEXT,
    ZONE_COLORS,
    ZONE_FILL_OPACITY,
    ZONE_LABEL_COLOR,
    ZONE_MODEL_COLOR,
    ZONE_PARALLEL_COLOR,
    ZONE_STOCK_COLOR,
    ZONE_VISE_BODY_COLOR,
)
from .. import resume, tool_library, zones
from . import panel_look
from . import tool_mesh
from .resume_dialog import ResumeDialog
from .dro import build_axis_value_row
from .gcode_interp import GcodeParseError, motion_groups, parse_gcode_points
from .file_browser_dialog import FileBrowserDialog
from .icons import icon as _themed_icon
from .message_dialog import show_info as show_info_dialog, show_warning as show_warning_dialog
from .radial_menu import ACTIONS, RadialMenu
from .tool_rack import DEFAULT_SLOTS_PER_PAGE, ToolRack
from .hal_hint_filter import tag as hal_tag
from ..tool_actions import probe_tool_number
from ..viewport_config import load_visibility as load_viewport_visibility
from ..viewport_config import load_globals as load_viewport_globals
from ..viewport_config import stock_opacity, tool_opacity
from ..linuxcnc_bridge import WORKSPACES

log = logging.getLogger(__name__)

# Fine (1-unit) grid: covered area around the work zero, and the minimum
# on-screen gap between its lines - zoomed out past that it's hidden,
# since it would only show as moire.
_FINE_GRID_HALF_SPAN = 150.0
_FINE_GRID_MIN_PIXELS = 4.0

# The 3D view's background (APP_BG), as 0..1 floats.
_VIEWPORT_BG = tuple(int(APP_BG[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def _blend_over_bg(rgb, alpha):
    """`rgb` at `alpha` over the plain background, as an opaque color.
    The grid sits on the empty background, so drawing it opaque in the
    pre-blended color looks the same as real translucency but skips
    VTK's translucent render pass - a measurable cost per frame on the
    Pi's GPU."""
    return tuple(c * alpha + b * (1.0 - alpha) for c, b in zip(rgb, _VIEWPORT_BG))


# Opacity the bright origin lines are drawn at (pre-blended, see above).
_ORIGIN_LINE_ALPHA = 0.70


def _origin_line_rgb(rgb255):
    """0-255 origin-line color pre-blended to _ORIGIN_LINE_ALPHA."""
    blended = _blend_over_bg([c / 255.0 for c in rgb255], _ORIGIN_LINE_ALPHA)
    return tuple(int(round(c * 255)) for c in blended)

def _icon(name):
    return _themed_icon(name) or QIcon()


def _tinted_icon(name, color, size):
    pixmap = QPixmap(size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    _icon(name).paint(painter, pixmap.rect())
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QColor(color))
    painter.end()
    return QIcon(pixmap)


def _hex_to_rgb(hex_color):
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))


def style_orientation_axes(axes):
    """The corner X / Y / Z gizmo in the Design view's style (CAD Kernel
    plugin): thin shafts, small cones, bold labels, each axis in its
    theme colour (AXIS_X/Y/Z_COLOR) instead of VTK's thick default."""
    axes.SetShaftTypeToCylinder()
    axes.SetCylinderRadius(0.04)
    axes.SetConeRadius(0.3)
    axes.SetTotalLength(1.0, 1.0, 1.0)
    for color, shaft, tip, caption in (
        (AXIS_X_COLOR, axes.GetXAxisShaftProperty(), axes.GetXAxisTipProperty(), axes.GetXAxisCaptionActor2D()),
        (AXIS_Y_COLOR, axes.GetYAxisShaftProperty(), axes.GetYAxisTipProperty(), axes.GetYAxisCaptionActor2D()),
        (AXIS_Z_COLOR, axes.GetZAxisShaftProperty(), axes.GetZAxisTipProperty(), axes.GetZAxisCaptionActor2D()),
    ):
        rgb = _hex_to_rgb_float(color)
        shaft.SetColor(*rgb)
        tip.SetColor(*rgb)
        text = caption.GetCaptionTextProperty()
        text.SetColor(*rgb)
        text.SetFontSize(14)
        text.BoldOn()
        text.ItalicOff()
        text.ShadowOff()


def _hex_to_rgb_float(hex_color):
    return tuple(c / 255.0 for c in _hex_to_rgb(hex_color))


_RAPID_RGB = _hex_to_rgb(TOOLPATH_RAPID_COLOR)
_FEED_RGB = _hex_to_rgb(TOOLPATH_FEED_COLOR)
_PLUNGE_RGB = _hex_to_rgb(TOOLPATH_PLUNGE_COLOR)
# Arcs (G2/G3) are cutting moves like G1, so they're drawn in the feed
# color - the legend only lists Plunge/Rapid/Feed.
_MOVE_TYPE_RGB = {"rapid": _RAPID_RGB, "feed": _FEED_RGB, "arc": _FEED_RGB}
_FINISHED_RGB = _hex_to_rgb(TOOLPATH_FINISHED_COLOR)
_OUT_OF_BOUNDS_RGB = _hex_to_rgb(TOOLPATH_OUT_OF_BOUNDS_COLOR)

_AXIS_X_RGB_FLOAT = _hex_to_rgb_float(AXIS_X_COLOR)
_AXIS_Y_RGB_FLOAT = _hex_to_rgb_float(AXIS_Y_COLOR)
_AXIS_Z_RGB_FLOAT = _hex_to_rgb_float(AXIS_Z_COLOR)


class ToolpathActor:
    """Wraps the toolpath's vtkActor plus the per-segment move-type
    colors, so playback progress can recolor the traversed portion
    without rebuilding geometry every frame.

    Each segment i connects toolpath[i] to toolpath[i+1] and is its own
    line cell (not one big polyline) specifically so VTK's per-cell
    coloring can color each segment independently.
    """

    def __init__(self, toolpath, move_types, _workspaces=None):
        # _workspaces is accepted (not used) purely so callers that pass
        # self.workspaces positionally don't need updating - path color
        # no longer depends on it, see the comment below.
        self._segment_count = max(0, len(toolpath) - 1)

        # Colored purely by move type (rapid/plunge/feed/arc - see
        # _segment_color), the same fixed palette the legend shows,
        # regardless of which work coordinate system(s) a program visits
        # - the active workspace is shown elsewhere (the Workspace combo/
        # legend row), not by recoloring the path itself. Every move type
        # (including rapid) renders as a plain solid line - a dashed
        # rapid was tried and dropped again (see git history) since VTK's
        # OpenGL2 backend has no real line-stipple support, and the
        # synthesized dash geometry read as a dotted line rather than
        # clean dashes once zoomed out to see the whole path.
        self._base_colors = [
            self._segment_color(toolpath, move_types, i)
            for i in range(self._segment_count)
        ]
        self._progress = 0
        self._out_of_bounds = set()
        self._hidden = set()
        # Plain feed / arc moves (not rapids, not plunges): the ones a
        # per-tool colour (set_tool_colors) recolours.
        self._move_colors = list(self._base_colors)
        self._is_cut = [
            (move_types[i + 1] if i + 1 < len(move_types) else "feed") != "rapid"
            and not self._is_plunge(toolpath, i)
            for i in range(self._segment_count)
        ]

        self._is_rapid = [
            i + 1 < len(move_types) and move_types[i + 1] == "rapid"
            for i in range(self._segment_count)
        ]
        # A rapid going straight up or down over a plunge at the same X/Y
        # (the retract after a closed contour runs back up its own plunge)
        # is drawn only where the plunge isn't, so the two colours don't
        # z-fight on one line: the rapid stops where the plunge starts.
        # _pieces[i] is None (whole segment) or the (t0, t1) parts of it to
        # draw; their end points follow the path's own points in _points.
        self._pieces = self._rapid_pieces(toolpath)
        self._extra = [
            (i, t) for i, parts in enumerate(self._pieces) if parts
            for piece in parts for t in piece
        ]

        points = vtk.vtkPoints()
        for p in toolpath:
            points.InsertNextPoint(*p)
        for i, t in self._extra:
            points.InsertNextPoint(*self._lerp(toolpath, i, t))
        self._points = points

        # Rapids and cutting moves are two actors sharing the same points,
        # since line width is per actor: rapids are drawn thinner. Each
        # segment remembers which color array/cell it landed in so
        # set_progress can still recolor it by its path index.
        self.actor = vtk.vtkAssembly()
        self._layers = {}
        self._polys = []
        for is_rapid, width in ((False, self._CUT_LINE_WIDTH), (True, self._RAPID_LINE_WIDTH)):
            cells = vtk.vtkCellArray()
            colors = vtk.vtkUnsignedCharArray()
            colors.SetNumberOfComponents(3)
            colors.SetName("segment_colors")
            self._layers[is_rapid] = (cells, colors)

            poly = vtk.vtkPolyData()
            poly.SetPoints(points)
            poly.SetLines(cells)
            poly.GetCellData().SetScalars(colors)
            self._polys.append(poly)
            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputData(poly)
            mapper.SetScalarModeToUseCellData()
            part = vtk.vtkActor()
            part.SetMapper(mapper)
            part.GetProperty().SetLineWidth(width)
            self.actor.AddPart(part)

        self._color_arrays = [colors for _cells, colors in self._layers.values()]
        self._build_cells()

    # X/Y grid (path units) a plunge and a rapid must share to overlap.
    _OVERLAP_XY_DECIMALS = 4
    # Pieces of a clipped rapid shorter than this fraction aren't drawn.
    _MIN_PIECE = 1e-6

    def _rapid_pieces(self, toolpath):
        """Per segment: None to draw it whole, else the (t0, t1) fractions
        of a vertical rapid left once the plunges at its X/Y are cut out
        (an empty list draws nothing)."""
        def key(p):
            return (round(p[0], self._OVERLAP_XY_DECIMALS),
                    round(p[1], self._OVERLAP_XY_DECIMALS))

        plunges = {}
        for i in range(self._segment_count):
            if self._is_rapid[i] or not self._is_plunge(toolpath, i):
                continue
            z0, z1 = toolpath[i][2], toolpath[i + 1][2]
            plunges.setdefault(key(toolpath[i]), []).append((min(z0, z1), max(z0, z1)))

        pieces = [None] * self._segment_count
        if not plunges:
            return pieces
        for i in range(self._segment_count):
            if not self._is_rapid[i] or not self._is_plunge(toolpath, i):
                continue
            ranges = plunges.get(key(toolpath[i]))
            z0, z1 = toolpath[i][2], toolpath[i + 1][2]
            if not ranges or z0 == z1:
                continue
            # Remaining parts in t (0 at z0, 1 at z1) after removing each
            # plunge's Z range.
            parts = [(0.0, 1.0)]
            for lo, hi in ranges:
                ta, tb = sorted(((lo - z0) / (z1 - z0), (hi - z0) / (z1 - z0)))
                kept = []
                for a, b in parts:
                    if tb <= a or ta >= b:
                        kept.append((a, b))
                        continue
                    if ta > a:
                        kept.append((a, ta))
                    if tb < b:
                        kept.append((tb, b))
                parts = kept
            if parts != [(0.0, 1.0)]:
                pieces[i] = [(a, b) for a, b in parts if b - a > self._MIN_PIECE]
        return pieces

    @staticmethod
    def _lerp(toolpath, i, t):
        a, b = toolpath[i], toolpath[i + 1]
        return tuple(a[k] + (b[k] - a[k]) * t for k in range(3))

    def _build_cells(self):
        """(Re)fill the two layers' line cells and colours, leaving out the
        hidden segments: VTK 9.7 ignores per-cell ghost flags, so a hidden
        segment has to be left out of the cell array itself. A hidden
        segment's slot is None (nothing to repaint); a clipped rapid has a
        slot per drawn piece."""
        for cells, colors in self._layers.values():
            cells.Reset()
            colors.Reset()
        self._segment_slots = []
        extra = self._segment_count + 1  # id of the next clipped-piece point
        for i in range(self._segment_count):
            parts = self._pieces[i]
            if parts is None:
                ids = [(i, i + 1)]
            else:
                ids = [(extra + 2 * k, extra + 2 * k + 1) for k in range(len(parts))]
                extra += 2 * len(parts)
            if i in self._hidden:
                self._segment_slots.append(None)
                continue
            cells, colors = self._layers[self._is_rapid[i]]
            rgb = self._display_color(i)
            slots = []
            for pair in ids:
                cells.InsertNextCell(2, pair)
                colors.InsertNextTuple3(*rgb)
                slots.append((colors, colors.GetNumberOfTuples() - 1))
            self._segment_slots.append(slots)
        for cells, colors in self._layers.values():
            cells.Modified()
            colors.Modified()
        for poly in self._polys:
            poly.Modified()

    def set_hidden(self, segments):
        """Leave the given segment indices out of the drawing (a tool's
        path hidden from the tool rack); the others are drawn again."""
        hidden = set(segments)
        if hidden == self._hidden:
            return
        self._hidden = hidden
        self._build_cells()

    def set_tool_colors(self, colors):
        """Per-segment colour (0-255 RGB) for the plain feed / arc moves, or
        None to keep the feed colour: each tool's cutting moves in its own
        colour. Rapids and plunges keep theirs."""
        changed = []
        for i in range(self._segment_count):
            rgb = colors[i] if colors is not None and i < len(colors) else None
            base = rgb if (rgb is not None and self._is_cut[i]) else self._move_colors[i]
            if base != self._base_colors[i]:
                self._base_colors[i] = base
                changed.append(i)
        self._repaint(changed)

    _CUT_LINE_WIDTH = 1.5
    _RAPID_LINE_WIDTH = 1.0

    # A feed move counts as a "plunge" (matching AXIS's own backplot
    # legend) only when X and Y don't change at all between its two
    # endpoints - a pure vertical move, not merely Z-dominant - so a
    # ramped/angled entry into the material still reads as a normal feed
    # move rather than a plunge. Compared with a small tolerance (not
    # exact equality) since toolpath points come from float arithmetic
    # (unit conversion, arc tessellation, ...) that can leave a
    # practically-zero X/Y delta a hair off from literal 0.0.
    _PLUNGE_XY_TOLERANCE = 1e-6

    @classmethod
    def _is_plunge(cls, toolpath, i):
        x0, y0, _z0 = toolpath[i]
        x1, y1, _z1 = toolpath[i + 1]
        return (
            abs(x1 - x0) < cls._PLUNGE_XY_TOLERANCE
            and abs(y1 - y0) < cls._PLUNGE_XY_TOLERANCE
        )

    @classmethod
    def _segment_color(cls, toolpath, move_types, i):
        move_type = move_types[i + 1] if i + 1 < len(move_types) else "feed"
        if move_type == "feed" and cls._is_plunge(toolpath, i):
            return _PLUNGE_RGB
        return _MOVE_TYPE_RGB.get(move_type, _FEED_RGB)

    def set_progress(self, segment_index):
        """Color segments [0, segment_index) gray (already followed by the
        tool); the rest keep their move-type color. Only the segments
        whose state changed since the last call are touched, so a long
        program doesn't rewrite every color on each position update."""
        segment_index = max(0, min(segment_index, self._segment_count))
        previous = getattr(self, "_progress", 0)
        if segment_index == previous:
            return
        changed = range(min(previous, segment_index), max(previous, segment_index))
        self._progress = segment_index
        self._repaint(changed)

    def set_out_of_bounds(self, segments):
        """Draw the given segment indices red (outside the machine's travel);
        every other segment goes back to its move-type color."""
        out = set(segments)
        if out == self._out_of_bounds:
            return
        changed = out ^ self._out_of_bounds
        self._out_of_bounds = out
        self._repaint(changed)

    def _display_color(self, i):
        if i < self._progress:
            return _FINISHED_RGB
        if i in self._out_of_bounds:
            return _OUT_OF_BOUNDS_RGB
        return self._base_colors[i]

    def _repaint(self, segments):
        for i in segments:
            slots = self._segment_slots[i]
            if slots is None:
                continue  # hidden
            rgb = self._display_color(i)
            for colors, local in slots:
                colors.SetTuple3(local, *rgb)
        for colors in self._color_arrays:
            colors.Modified()

    def set_visibility(self, visible):
        self.actor.SetVisibility(visible)

    def set_points(self, toolpath):
        """Move the path's points in place (same count and order) - used
        to re-place the path on new work offsets without rebuilding it.
        Segment colors stay valid: a plunge is detected from X/Y deltas,
        which an offset doesn't change, and so are clipped rapids' pieces
        (an offset moves a plunge and its rapid together)."""
        for i, p in enumerate(toolpath):
            self._points.SetPoint(i, *p)
        base = len(toolpath)
        for k, (i, t) in enumerate(self._extra):
            self._points.SetPoint(base + k, *self._lerp(toolpath, i, t))
        self._points.Modified()


def _estimate_point_times(toolpath, move_types, feed_rates, max_velocity, feed_override=1.0):
    """Seconds from the program start until the tool reaches each point of
    `toolpath` - result[i] for point i, result[-1] being the whole job.

    Segment i (point i -> i+1) is timed by its end point's move type and
    feed rate: feed/arc moves at F (units/min) times the feed override,
    rapids at the machine's max velocity (units/s), both capped by that
    max velocity, which LinuxCNC applies to every move. A rapid with no
    known max velocity, or a feed move with no F (or G93 inverse time),
    counts as zero. Acceleration, dwells and tool changes aren't modeled,
    so a real run on short, jerky moves takes somewhat longer."""
    n = len(toolpath)
    if n < 2:
        return np.zeros(n)
    pts = np.asarray(toolpath, dtype=float)
    lengths = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    is_rapid = np.asarray(move_types[1:n], dtype=object) == "rapid"
    feed_speed = np.asarray(feed_rates[1:n], dtype=float) * max(feed_override, 0.0) / 60.0
    max_velocity = max(max_velocity or 0.0, 0.0)
    speed = np.where(is_rapid, max_velocity, feed_speed)
    if max_velocity > 0:
        speed = np.minimum(speed, max_velocity)
    durations = np.divide(lengths, speed, out=np.zeros_like(lengths), where=speed > 0)
    return np.concatenate(([0.0], np.cumsum(durations)))


def _count_lines(file_path, line_numbers=()):
    """The program file's line count, as the G-code view numbers it; the
    last line with a move if the file can't be read again."""
    try:
        with open(file_path, "rb") as handle:
            text = handle.read()
    except OSError:
        return max(line_numbers, default=0)
    count = text.count(b"\n")
    if text and not text.endswith(b"\n"):
        count += 1
    return max(count, max(line_numbers, default=0))


def _format_duration(seconds):
    seconds = max(0, int(round(seconds)))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _read_program_lines(path):
    """The program's lines for the Start from line scan. latin-1 maps
    every byte to a character, so any file reads; the size is checked
    first so a huge file isn't read into memory."""
    path = Path(path)
    if path.stat().st_size > _MAX_PROGRAM_BYTES:
        raise resume.ResumeError("The program file is too big to start from a line.")
    return path.read_bytes().decode("latin-1").splitlines()


_MAX_PROGRAM_BYTES = 200 * 1024 * 1024


def _build_toolpath_actor(toolpath, move_types=None, workspaces=None):
    if move_types is None:
        move_types = ["feed"] * len(toolpath)
    return ToolpathActor(toolpath, move_types, workspaces)


def _build_progress_edge_actor():
    """One gray line over the part of the current segment the tool has
    already passed (segment start -> the tool's position projected onto
    the segment). The path is colored per segment, so on its own a long
    G1 move would only turn gray once it's complete; with this line the
    gray follows the tool exactly, like AXIS's live plot."""
    points = vtk.vtkPoints()
    points.InsertNextPoint(0.0, 0.0, 0.0)
    points.InsertNextPoint(0.0, 0.0, 0.0)
    cells = vtk.vtkCellArray()
    cells.InsertNextCell(2, (0, 1))

    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(cells)

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    # It lies exactly on top of the (still white/orange) path segment, so
    # without an offset the two lines z-fight and flicker. Pull this one
    # slightly toward the camera so it always wins.
    mapper.SetResolveCoincidentTopologyToPolygonOffset()
    mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0.0, -8.0)

    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_hex_to_rgb_float(TOOLPATH_FINISHED_COLOR))
    actor.GetProperty().SetLineWidth(1.5)
    actor.SetVisibility(False)
    return actor, points


_SELECTED_LINE_WIDTH = 3.0


def _build_selected_line_actor():
    """The moves of the program line selected on the Program page, as a
    thick TOOLPATH_SELECTED_LINE_COLOR polyline over the path: where Start
    from line begins."""
    poly = vtk.vtkPolyData()
    poly.SetPoints(vtk.vtkPoints())
    poly.SetLines(vtk.vtkCellArray())
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    # On top of the path segment it covers, like the progress edge.
    mapper.SetResolveCoincidentTopologyToPolygonOffset()
    mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0.0, -10.0)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_hex_to_rgb_float(TOOLPATH_SELECTED_LINE_COLOR))
    actor.GetProperty().SetLineWidth(_SELECTED_LINE_WIDTH)
    actor.SetVisibility(False)
    return actor, poly


def _build_trace_actor(color_hex):
    """An open-ended polyline that grows one point at a time as the
    machine jogs, so manual moves leave a visible trail in the viewport."""
    points = vtk.vtkPoints()
    cells = vtk.vtkCellArray()

    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(cells)

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)

    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_hex_to_rgb_float(color_hex))
    actor.GetProperty().SetLineWidth(1.5)
    actor.SetVisibility(False)
    return actor, poly, points


def _build_spindle_holder_actor(tool_radius):
    """The tool in the spindle, tip at the actor's origin. Until the tool
    library is set (set_tool_library), the built-in default bit and holder
    at `tool_radius`."""
    library = tool_library.default_library()
    return tool_mesh.tool_actor(tool_mesh.resolved_parts(library, 0, 2.0 * tool_radius))


def _build_grid_actor(
    x_range, y_range, minor_spacing=10.0, major_every=5, z=0.0, number_scale=1.0,
    line1_color=(173, 184, 204), line2_color=(173, 184, 204), origin=(0.0, 0.0),
):
    # x_range/y_range: (min, max) the grid spans in its own local x/y - the
    # machine's real travel, which needn't be centered on 0.
    # line1_color/line2_color: the origin actor's two cells - cell 0 is
    # the line at local-x=0 (running along local-y), cell 1 is the line
    # at local-y=0 (running along local-x). Which world axis "local-x"/
    # "local-y" actually are depends on the caller (e.g. the ZX/ZY grids
    # are rotated after construction), so callers pass whichever colors
    # match their own world-axis semantics rather than this function
    # assuming X/Y.
    #
    # origin: where local (0, 0) of the *labels* sits - the active work
    # offset for the XY grid. The grid always covers the same fixed
    # extent (the machine's travel), but its lines are aligned to origin
    # and its numbers read relative to it, so "0" sits on the work zero
    # and every number matches the DRO's work coordinates there - the
    # lines, numbers and origin lines all move together on a workspace
    # change or touch-off.
    x_min, x_max = x_range
    y_min, y_max = y_range
    ox, oy = origin
    major_every = max(1, major_every)

    def _aligned(v_min, v_max, o):
        # (position, step index) for every line at o + k*minor_spacing
        # that falls inside [v_min, v_max]; k is the line's work
        # coordinate in steps (0 = the origin line itself).
        start = int(np.ceil((v_min - o) / minor_spacing - 1e-9))
        end = int(np.floor((v_max - o) / minor_spacing + 1e-9))
        return [(o + k * minor_spacing, k) for k in range(start, end + 1)]

    x_lines = _aligned(x_min, x_max, ox)
    y_lines = _aligned(y_min, y_max, oy)

    x_dark_vals = [x for x, k in x_lines if k % major_every]
    y_dark_vals = [y for y, k in y_lines if k % major_every]
    x_major = [(x, k * minor_spacing) for x, k in x_lines if not k % major_every]
    y_major = [(y, k * minor_spacing) for y, k in y_lines if not k % major_every]
    x_major_vals = [x for x, _ in x_major]
    y_major_vals = [y for y, _ in y_major]

    def _make_layer(x_vals, y_vals):
        points = vtk.vtkPoints()
        lines = vtk.vtkCellArray()
        point_id = 0

        for x in x_vals:
            points.InsertNextPoint(x, y_min, z)
            points.InsertNextPoint(x, y_max, z)
            lines.InsertNextCell(2, (point_id, point_id + 1))
            point_id += 2

        for y in y_vals:
            points.InsertNextPoint(x_min, y, z)
            points.InsertNextPoint(x_max, y, z)
            lines.InsertNextCell(2, (point_id, point_id + 1))
            point_id += 2

        poly = vtk.vtkPolyData()
        poly.SetPoints(points)
        poly.SetLines(lines)

        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(poly)

        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        return actor

    minor_actor = _make_layer(x_dark_vals, y_dark_vals)
    minor_actor.GetProperty().SetColor(*_blend_over_bg(_hex_to_rgb_float(GRID_MINOR_COLOR), 0.45))
    minor_actor.GetProperty().SetLineWidth(1)

    major_actor = _make_layer(x_major_vals, y_major_vals)
    major_actor.GetProperty().SetColor(*_blend_over_bg(_hex_to_rgb_float(GRID_MAJOR_COLOR), 0.64))
    major_actor.GetProperty().SetLineWidth(1.2)

    # Dedicated bright origin axes (X=0 and Y=0) - one actor, two cells
    # (X-line, Y-line) with per-cell colors, so this single actor can be
    # recolored between its neutral default and a red/green crosshair
    # (see Viewport3DWidget.set_gizmo_style). Each line spans only the
    # grid's own extent; one whose origin falls outside the grid is
    # collapsed to zero length rather than drawn beside it.
    origin_points = vtk.vtkPoints()
    if x_min <= ox <= x_max:
        origin_points.InsertNextPoint(ox, y_min, z)
        origin_points.InsertNextPoint(ox, y_max, z)
    else:
        origin_points.InsertNextPoint(x_min, y_min, z)
        origin_points.InsertNextPoint(x_min, y_min, z)
    if y_min <= oy <= y_max:
        origin_points.InsertNextPoint(x_min, oy, z)
        origin_points.InsertNextPoint(x_max, oy, z)
    else:
        origin_points.InsertNextPoint(x_min, y_min, z)
        origin_points.InsertNextPoint(x_min, y_min, z)

    origin_lines = vtk.vtkCellArray()
    origin_lines.InsertNextCell(2, (0, 1))
    origin_lines.InsertNextCell(2, (2, 3))

    origin_colors = vtk.vtkUnsignedCharArray()
    origin_colors.SetNumberOfComponents(3)
    origin_colors.SetName("origin_axis_colors")
    origin_colors.InsertNextTuple3(*_origin_line_rgb(line1_color))
    origin_colors.InsertNextTuple3(*_origin_line_rgb(line2_color))

    origin_poly = vtk.vtkPolyData()
    origin_poly.SetPoints(origin_points)
    origin_poly.SetLines(origin_lines)
    origin_poly.GetCellData().SetScalars(origin_colors)

    origin_mapper = vtk.vtkPolyDataMapper()
    origin_mapper.SetInputData(origin_poly)
    origin_mapper.SetScalarModeToUseCellData()

    origin_actor = vtk.vtkActor()
    origin_actor.SetMapper(origin_mapper)
    origin_actor.GetProperty().SetLineWidth(1.8)

    # origin_actor is returned separately (not bundled into the grid
    # vtkAssembly) so the XY grid's caller can keep it out of the
    # assembly, while the Front/Side grids add it back in as a part.
    grid = vtk.vtkAssembly()
    grid.AddPart(minor_actor)
    grid.AddPart(major_actor)

    # Axis labels on major/light lines only. Laid flat in the XY plane (not
    # billboarded to face the camera) with a fixed world-space text height,
    # so they read as part of the ground grid and stay a constant size
    # regardless of zoom, instead of auto-scaling like billboard text does.
    # Each row of numbers runs along its origin line (clamped to the grid
    # edge when that line is off the grid), so the numbers follow the
    # work zero with the lines.
    x_labels = []
    y_labels = []
    label_z = z + 0.03
    text_color = _hex_to_rgb_float(GRID_TEXT_COLOR)
    text_height = minor_spacing * 0.4 * number_scale

    x_label_offset = -minor_spacing * 0.32
    y_label_offset = -minor_spacing * 0.32 - 2.0
    x_label_nudge = 3.0
    y_label_nudge = -3.0

    label_x0 = min(max(ox, x_min), x_max)
    label_y0 = min(max(oy, y_min), y_max)

    for x, value in x_major:
        x_labels.append(
            _build_flat_xy_label(
                f"{int(round(value))}",
                x + x_label_nudge,
                label_y0 + x_label_offset,
                label_z,
                text_height,
                text_color,
            )
        )

    for y, value in y_major:
        if abs(value) < 1e-6:
            continue
        y_labels.append(
            _build_flat_xy_label(
                f"{int(round(value))}",
                label_x0 + y_label_offset,
                y + y_label_nudge,
                label_z,
                text_height,
                text_color,
            )
        )

    return grid, x_labels, y_labels, origin_colors, origin_actor


# vtkVectorText glyph height in its own units (digits span ~-0.09..1.03).
_VECTOR_TEXT_GLYPH_HEIGHT = 1.12


def _build_fine_grid_actor(bounds, spacing=1.0, skip_every=10, z=0.0, origin=(0.0, 0.0)):
    """Optional fine XY grid: a line every `spacing` units inside `bounds`
    (x_min, x_max, y_min, y_max), aligned to the same origin as the main
    grid (the work zero). Every `skip_every`-th line is left out because
    the main grid's own 10-unit lines already sit there. Built as one
    actor with numpy rather than a Python loop per line."""
    x_min, x_max, y_min, y_max = bounds
    ox, oy = origin

    def _positions(v_min, v_max, o):
        start = int(np.ceil((v_min - o) / spacing - 1e-9))
        end = int(np.floor((v_max - o) / spacing + 1e-9))
        k = np.arange(start, end + 1)
        k = k[k % skip_every != 0]
        return o + k * spacing

    if x_min >= x_max or y_min >= y_max:
        xs = ys = np.empty(0)
    else:
        xs = _positions(x_min, x_max, ox)
        ys = _positions(y_min, y_max, oy)

    # Two endpoints per line: x-lines run along Y, y-lines along X.
    x_ends = np.empty((len(xs) * 2, 3))
    x_ends[0::2] = np.column_stack([xs, np.full_like(xs, y_min), np.full_like(xs, z)])
    x_ends[1::2] = np.column_stack([xs, np.full_like(xs, y_max), np.full_like(xs, z)])
    y_ends = np.empty((len(ys) * 2, 3))
    y_ends[0::2] = np.column_stack([np.full_like(ys, x_min), ys, np.full_like(ys, z)])
    y_ends[1::2] = np.column_stack([np.full_like(ys, x_max), ys, np.full_like(ys, z)])
    coords = np.vstack([x_ends, y_ends])

    points = vtk.vtkPoints()
    points.SetData(numpy_to_vtk(coords, deep=True))

    n_lines = len(coords) // 2
    connectivity = np.empty((n_lines, 3), dtype=np.int64)
    connectivity[:, 0] = 2
    connectivity[:, 1] = np.arange(0, 2 * n_lines, 2)
    connectivity[:, 2] = connectivity[:, 1] + 1
    lines = vtk.vtkCellArray()
    lines.SetCells(n_lines, numpy_to_vtkIdTypeArray(connectivity.ravel(), deep=True))

    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(lines)

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)

    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    # Fainter than the 10-unit lines so it reads as a subdivision.
    actor.GetProperty().SetColor(*_blend_over_bg(_hex_to_rgb_float(GRID_MINOR_COLOR), 0.22))
    actor.GetProperty().SetLineWidth(1)
    return actor


def _build_flat_xy_label(text, x, y, z, text_height, color):
    # vtkVectorText builds the digits as real polygons, laid flat in the
    # XY plane at a fixed physical size, so they stay sharp at any zoom
    # or viewing angle. (vtkTextActor3D, used before, rasterizes the text
    # into a small texture that turns blurry/hollow once scaled down and
    # viewed at an angle.) Unlit so the color is exactly `color`, like
    # the grid lines around it. Centered on (x, y) by its own bounds,
    # since vtkVectorText has no justification setting.
    source = vtk.vtkVectorText()
    source.SetText(text)
    source.Update()
    x0, x1, y0, y1, _z0, _z1 = source.GetOutput().GetBounds()

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(source.GetOutputPort())

    label = vtk.vtkActor()
    label.SetMapper(mapper)
    prop = label.GetProperty()
    prop.SetColor(*color)
    prop.LightingOff()

    scale = text_height * 0.7 / _VECTOR_TEXT_GLYPH_HEIGHT
    label.SetScale(scale, scale, scale)
    label.SetPosition(
        x - (x0 + x1) / 2.0 * scale,
        y - (y0 + y1) / 2.0 * scale,
        z,
    )
    return label


def _build_z_axis_labels(z_range, anchor_axis="front", minor_spacing=10.0, major_every=5, color=_AXIS_Z_RGB_FLOAT):
    z_min, z_max = z_range
    major_step = minor_spacing * max(1, major_every)

    start = int(np.ceil(z_min / major_step))
    end = int(np.floor(z_max / major_step))
    z_values = [k * major_step for k in range(start, end + 1)]

    labels = []
    axis_offset = -minor_spacing * 0.32

    for z_val in z_values:
        if abs(z_val) < 1e-6:
            continue
        label = vtk.vtkBillboardTextActor3D()
        label.SetInput(f"{int(round(z_val))}")

        if anchor_axis == "front":
            label.SetPosition(axis_offset, 0.0, z_val)
        else:
            label.SetPosition(0.0, axis_offset, z_val)

        prop = label.GetTextProperty()
        prop.SetColor(*color)
        prop.SetFontSize(11)
        labels.append(label)

    return labels


def _build_front_x_axis_labels(x_range, minor_spacing=10.0, major_every=5, color=_AXIS_X_RGB_FLOAT):
    x_min, x_max = x_range
    major_step = minor_spacing * max(1, major_every)

    start = int(np.ceil(x_min / major_step))
    end = int(np.floor(x_max / major_step))
    x_values = [k * major_step for k in range(start, end + 1)]

    labels = []
    z_offset = -minor_spacing * 0.32

    for x_val in x_values:
        label = vtk.vtkBillboardTextActor3D()
        label.SetInput(f"{int(round(x_val))}")
        label.SetPosition(x_val, 0.0, z_offset)
        prop = label.GetTextProperty()
        prop.SetColor(*color)
        prop.SetFontSize(11)
        labels.append(label)

    return labels


def _build_side_y_axis_labels(y_range, minor_spacing=10.0, major_every=5, color=_AXIS_Y_RGB_FLOAT):
    y_min, y_max = y_range
    major_step = minor_spacing * max(1, major_every)

    start = int(np.ceil(y_min / major_step))
    end = int(np.floor(y_max / major_step))
    y_values = [k * major_step for k in range(start, end + 1)]

    labels = []
    z_offset = -minor_spacing * 0.32

    for y_val in y_values:
        label = vtk.vtkBillboardTextActor3D()
        label.SetInput(f"{int(round(y_val))}")
        label.SetPosition(0.0, y_val, z_offset)
        prop = label.GetTextProperty()
        prop.SetColor(*color)
        prop.SetFontSize(11)
        labels.append(label)

    return labels


def _box_source(x0, x1, y0, y1, z0, z1):
    cube = vtk.vtkCubeSource()
    cube.SetBounds(min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1), min(z0, z1), max(z0, z1))
    cube.Update()
    return cube.GetOutput()


def _cylinder_source(center, radius, length, axis="Z"):
    """A cylinder centred on `center`, along `axis`."""
    cyl = vtk.vtkCylinderSource()
    cyl.SetRadius(max(radius, 0.5))
    cyl.SetHeight(max(length, 0.5))
    cyl.SetResolution(32)
    xf = vtk.vtkTransform()
    xf.Translate(*center)
    if axis == "Z":
        xf.RotateX(90)       # vtkCylinderSource is built along Y
    elif axis == "X":
        xf.RotateZ(90)
    tf = vtk.vtkTransformPolyDataFilter()
    tf.SetInputConnection(cyl.GetOutputPort())
    tf.SetTransform(xf)
    tf.Update()
    return tf.GetOutput()


def _vise_parts(zone, z0, h):
    """(light parts, body parts) of a machine vise in the zone, after a
    6" Haas-style vise: base plate with flanges, blue body, light rails,
    the movable jaw block (handle end) and the fixed jaw block, each with
    its jaw plate, and the handle shaft with its collar. It lies along the
    zone's longer side, the handle at the low end."""
    x0, x1, y0, y1 = zone.x_min, zone.x_max, zone.y_min, zone.y_max
    along_x = (x1 - x0) >= (y1 - y0)
    if along_x:
        a0, a1, b0, b1 = x0, x1, y0, y1
    else:
        a0, a1, b0, b1 = y0, y1, x0, x1
    length, width = a1 - a0, b1 - b0

    def box(u0, u1, v0, v1, h0, h1):
        """A box in vise coordinates: u along (0 handle end .. 1), v across
        (0..1), heights as fractions of h."""
        pa0, pa1 = a0 + u0 * length, a0 + u1 * length
        pb0, pb1 = b0 + v0 * width, b0 + v1 * width
        if along_x:
            return _box_source(pa0, pa1, pb0, pb1, z0 + h0 * h, z0 + h1 * h)
        return _box_source(pb0, pb1, pa0, pa1, z0 + h0 * h, z0 + h1 * h)

    def shaft(u0, u1, radius, height):
        centre_a = a0 + (u0 + u1) / 2.0 * length
        centre = ((centre_a, (b0 + b1) / 2.0) if along_x else ((b0 + b1) / 2.0, centre_a))
        return _cylinder_source((*centre, z0 + height * h), radius, (u1 - u0) * length,
                                "X" if along_x else "Y")

    body = [
        box(0.08, 1.00, 0.00, 1.00, 0.00, 0.10),       # base plate with its flanges
        box(0.08, 1.00, 0.12, 0.88, 0.10, 0.45),       # body
        box(0.40, 0.76, 0.42, 0.58, 0.45, 0.66),       # centre channel between the rails
    ]
    light = [
        shaft(0.00, 0.08, 0.05 * width, 0.32),         # handle shaft
        box(0.08, 0.40, 0.10, 0.90, 0.45, 0.66),       # rails, handle side
        box(0.76, 1.00, 0.10, 0.90, 0.45, 0.66),       # rails, fixed-jaw side
        box(0.40, 0.76, 0.10, 0.42, 0.45, 0.62),
        box(0.40, 0.76, 0.58, 0.90, 0.45, 0.62),
        box(0.08, 0.32, 0.10, 0.90, 0.66, 0.86),       # movable jaw block
        box(0.32, 0.35, 0.12, 0.88, 0.66, 0.92),       # its jaw plate
        box(0.86, 1.00, 0.10, 0.90, 0.66, 1.00),       # fixed jaw block
        box(0.80, 0.86, 0.12, 0.88, 0.66, 0.97),       # its jaw plate
        shaft(0.065, 0.085, 0.10 * width, 0.32),       # collar
    ]
    return light, body


def _vise_parts_to_scale(layout, z_lo):
    """(light parts, body parts) of a vise from its real sizes
    (zones.vise_layout): the jaws' top at the zone's top Z, the movable jaw
    placed by the opening, the jaws and base as wide as the zone (the zone
    starts at the jaws' sides), the body down to the vise's height (not
    below the lowest Z the tool reaches). Always its real size: a vise
    that floats has a Top Z higher than the table + its height (Zones ›
    On the table puts it there)."""
    a0, length = layout.a0, layout.length
    b0, width = layout.b0, layout.b1 - layout.b0
    top, floor = layout.top, layout.floor
    bottom = min(max(layout.bottom, z_lo), floor - 1.0)
    body_h = floor - bottom
    own_h = body_h

    def box(a_start, a_end, v0, v1, z_start, z_end):
        """Along in mm (machine), across as fractions of the width."""
        x0, x1, y0, y1 = layout.xy(a_start, a_end, b0 + v0 * width, b0 + v1 * width)
        return _box_source(x0, x1, y0, y1, z_start, z_end)

    def shaft(a_start, a_end, radius):
        centre_a = (a_start + a_end) / 2.0
        mid_b = (layout.b0 + layout.b1) / 2.0
        centre = (centre_a, mid_b) if layout.along_x else (mid_b, centre_a)
        return _cylinder_source((*centre, floor - 0.4 * own_h), radius, a_end - a_start,
                                "X" if layout.along_x else "Y")

    start, end = layout.body_start, layout.a1
    moving_back = layout.moving_inner - zones.VISE_MOVING_JAW * length
    plate = 0.03 * length
    rails = floor - 0.25 * own_h
    body = [
        box(start, end, 0.00, 1.00, bottom, bottom + 0.2 * body_h),       # base
        box(start, end, 0.06, 0.94, bottom, rails),                        # body
        box(start, end, 0.42, 0.58, rails, floor - 0.5),                   # channel under the jaws
    ]
    light = [
        shaft(a0, start, 0.05 * width),                                    # handle shaft
        box(start, end, 0.02, 0.42, rails, floor),                         # rails (the jaw floor)
        box(start, end, 0.58, 0.98, rails, floor),
        box(moving_back, layout.moving_inner - plate, 0.00, 1.00, floor, top),   # movable jaw block
        box(layout.moving_inner - plate, layout.moving_inner, 0.00, 1.00, floor, top),  # its jaw plate
        box(layout.fixed_inner + plate, end, 0.00, 1.00, floor, top),            # fixed jaw block
        box(layout.fixed_inner, layout.fixed_inner + plate, 0.00, 1.00, floor, top),  # its jaw plate
        shaft(a0 + 0.065 * length, a0 + 0.085 * length, 0.10 * width),          # collar
    ]
    return light, body


def _builtin_fixture(zone, z0, height):
    """Stand-in geometry for a zone's fixture, filling its footprint and
    `height`: enough to see where the vise jaws or the sensor are. Returns
    [(polydata, colour)] - the vise has a darker body, like a real one."""
    x0, x1, y0, y1 = zone.x_min, zone.x_max, zone.y_min, zone.y_max
    w, d, h = x1 - x0, y1 - y0, height
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    parts = []
    if zone.kind == "vise":
        layout = zones.vise_layout(zone)
        light, body = _vise_parts_to_scale(layout, z0) if layout is not None else _vise_parts(zone, z0, h)
        return [(_append_polys(light), ZONE_MODEL_COLOR), (_append_polys(body), ZONE_VISE_BODY_COLOR)]
    elif zone.kind == "tls":
        r = 0.4 * min(w, d)
        parts.append(_cylinder_source((cx, cy, z0 + 0.4 * h), r, 0.8 * h, "Z"))
        parts.append(_cylinder_source((cx, cy, z0 + 0.9 * h), 0.6 * r, 0.2 * h, "Z"))  # touch pad
    elif zone.kind == "clamp":
        along_x = w >= d
        if along_x:
            parts.append(_box_source(x0, x1, cy - 0.3 * d, cy + 0.3 * d, z0 + 0.7 * h, z0 + h))
            parts.append(_box_source(x1 - 0.2 * w, x1, y0, y1, z0, z0 + 0.7 * h))
        else:
            parts.append(_box_source(cx - 0.3 * w, cx + 0.3 * w, y0, y1, z0 + 0.7 * h, z0 + h))
            parts.append(_box_source(x0, x1, y1 - 0.2 * d, y1, z0, z0 + 0.7 * h))
        parts.append(_cylinder_source((cx, cy, z0 + 0.6 * h), 0.12 * min(w, d), 1.2 * h, "Z"))  # bolt
    elif zone.kind == "rotary":
        r = 0.35 * min(d, h)
        parts.append(_box_source(x0, x0 + 0.22 * w, y0 + 0.1 * d, y1 - 0.1 * d, z0, z0 + h))  # headstock
        parts.append(_cylinder_source((x0 + 0.3 * w, cy, z0 + 0.55 * h), r, 0.16 * w, "X"))  # chuck
        parts.append(_box_source(x1 - 0.1 * w, x1, cy - 0.2 * d, cy + 0.2 * d, z0, z0 + 0.7 * h))  # tailstock
    elif zone.kind == "atc":
        along_x = w >= d
        length = w if along_x else d
        forks = max(1, int(round(length / 40.0)))
        if along_x:
            parts.append(_box_source(x0, x1, y0, y0 + 0.3 * d, z0 + 0.6 * h, z0 + 0.75 * h))  # rail
            parts += [_box_source(x0, x0 + 0.04 * w, y0, y0 + 0.3 * d, z0, z0 + 0.6 * h),
                      _box_source(x1 - 0.04 * w, x1, y0, y0 + 0.3 * d, z0, z0 + 0.6 * h)]
            step = w / forks
            for i in range(forks):
                fx = x0 + (i + 0.5) * step
                parts.append(_box_source(fx - 0.3 * step, fx + 0.3 * step, y0 + 0.3 * d, y1,
                                         z0 + 0.68 * h, z0 + 0.75 * h))
        else:
            parts.append(_box_source(x0, x0 + 0.3 * w, y0, y1, z0 + 0.6 * h, z0 + 0.75 * h))
            parts += [_box_source(x0, x0 + 0.3 * w, y0, y0 + 0.04 * d, z0, z0 + 0.6 * h),
                      _box_source(x0, x0 + 0.3 * w, y1 - 0.04 * d, y1, z0, z0 + 0.6 * h)]
            step = d / forks
            for i in range(forks):
                fy = y0 + (i + 0.5) * step
                parts.append(_box_source(x0 + 0.3 * w, x1, fy - 0.3 * step, fy + 0.3 * step,
                                         z0 + 0.68 * h, z0 + 0.75 * h))
    if not parts:
        return []
    return [(_append_polys(parts), ZONE_MODEL_COLOR)]


def _append_polys(parts):
    append = vtk.vtkAppendPolyData()
    for poly in parts:
        append.AddInputData(poly)
    append.Update()
    return append.GetOutput()


def _stl_fixture(path, zone, z0):
    """The STL at `path` (mm), centred on the zone and standing on z0, or
    None when it can't be read."""
    reader = vtk.vtkSTLReader()
    reader.SetFileName(str(path))
    reader.Update()
    poly = reader.GetOutput()
    if poly is None or poly.GetNumberOfPoints() == 0:
        return None
    bx0, bx1, by0, by1, bz0, _bz1 = poly.GetBounds()
    xf = vtk.vtkTransform()
    xf.Translate((zone.x_min + zone.x_max) / 2.0 - (bx0 + bx1) / 2.0,
                 (zone.y_min + zone.y_max) / 2.0 - (by0 + by1) / 2.0,
                 z0 - bz0)
    tf = vtk.vtkTransformPolyDataFilter()
    tf.SetInputData(poly)
    tf.SetTransform(xf)
    tf.Update()
    return tf.GetOutput()


def _zone_hatch_actor(zone, z, rgb):
    """Diagonal lines across the zone's rectangle at height z, like the
    hatch on the Zones map."""
    x0, x1, y0, y1 = zone.x_min, zone.x_max, zone.y_min, zone.y_max
    # The same spacing on every zone, as the map's hatch pattern: a small
    # zone gets fewer lines, not denser ones.
    spacing = _ZONE_HATCH_SPACING
    points = vtk.vtkPoints()
    lines = vtk.vtkCellArray()
    # Lines y = x + c, clipped to the rectangle.
    c = (y0 - x1) + spacing / 2.0
    while c < y1 - x0:
        ends = []
        for x in (x0, x1):
            if y0 <= x + c <= y1:
                ends.append((x, x + c))
        for y in (y0, y1):
            if x0 <= y - c <= x1:
                ends.append((y - c, y))
        ends = sorted(set(ends))
        if len(ends) >= 2:
            a = points.InsertNextPoint(ends[0][0], ends[0][1], z)
            b = points.InsertNextPoint(ends[-1][0], ends[-1][1], z)
            lines.InsertNextCell(2, (a, b))
        c += spacing
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(lines)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*rgb)
    actor.GetProperty().SetLineWidth(1.0)
    actor.GetProperty().LightingOff()
    actor.PickableOff()
    return actor


# Zone hatch and text in the 3D view, in mm: the same on every zone.
_ZONE_HATCH_SPACING = 15.0
_ZONE_TEXT_HEIGHT = 12.0


def _zone_text_actor(text, cx, cy, z, height, max_width, turned=False):
    """`text` as flat vector text centred on (cx, cy) at height z: `height`
    mm tall, narrowed to `max_width` mm when it would be longer; `turned`
    reads it along +Y (bottom to top seen from above), as the Zones map
    turns the name of a tall narrow zone."""
    source = vtk.vtkVectorText()
    source.SetText(text)
    source.Update()
    x0, x1, y0, y1, _z0, _z1 = source.GetOutput().GetBounds()
    # The font's glyph height, not this text's bounds: a descender (the g
    # in "height") would shrink one line against the other.
    scale = height / _VECTOR_TEXT_GLYPH_HEIGHT
    if (x1 - x0) * scale > max_width:
        scale = max_width / max(x1 - x0, 1e-6)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(source.GetOutputPort())
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_hex_to_rgb_float(ZONE_LABEL_COLOR))
    actor.GetProperty().LightingOff()
    actor.PickableOff()
    actor.SetScale(scale, scale, scale)
    # The actor scales, turns about its origin, then moves: place it so the
    # text's own centre lands on (cx, cy).
    mx, my = (x0 + x1) / 2.0 * scale, (y0 + y1) / 2.0 * scale
    if turned:
        actor.SetOrientation(0.0, 0.0, 90.0)
        mx, my = -my, mx
    actor.SetPosition(cx - mx, cy - my, z)
    return actor


def _zone_label_actors(zone, z):
    """The zone's name and top Z lying flat on the zone at height z, sized
    to the zone in mm: like the grid numbers, they zoom with the scene.
    Turned along a tall narrow zone, like its name on the Zones map."""
    w, d = zone.x_max - zone.x_min, zone.y_max - zone.y_min
    turned = d > w * 1.5
    along = d if turned else w
    # One size for every zone; only narrowed when it wouldn't fit along it.
    height = _ZONE_TEXT_HEIGHT
    cx, cy = (zone.x_min + zone.x_max) / 2.0, (zone.y_min + zone.y_max) / 2.0
    top = "Full height" if zone.z_top is None else f"Top Z {zone.z_top:.1f}"
    lift = z + 0.1   # above the hatch lines
    # The second line sits under the name, in the text's own direction:
    # -Y when flat, +X when turned.
    dx, dy = (height * 0.65, 0.0) if turned else (0.0, -height * 0.65)
    return [
        _zone_text_actor(zone.name, cx - dx, cy - dy, lift, height, along * 0.85, turned),
        _zone_text_actor(top, cx + dx, cy + dy, lift, height * 0.75, along * 0.85, turned),
    ]


def _zone_footprint_actors(zone, z, rgb):
    """The zone's rectangle lying at height z: tinted fill and outline."""
    plane = vtk.vtkPlaneSource()
    plane.SetOrigin(zone.x_min, zone.y_min, z)
    plane.SetPoint1(zone.x_max, zone.y_min, z)
    plane.SetPoint2(zone.x_min, zone.y_max, z)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(plane.GetOutputPort())
    fill = vtk.vtkActor()
    fill.SetMapper(mapper)
    fill.GetProperty().SetColor(*_blend_over_bg(rgb, ZONE_FILL_OPACITY))
    fill.GetProperty().LightingOff()
    fill.PickableOff()
    edges = vtk.vtkFeatureEdges()
    edges.SetInputConnection(plane.GetOutputPort())
    edges.BoundaryEdgesOn()
    edges.FeatureEdgesOff()
    edges.ManifoldEdgesOff()
    edges.NonManifoldEdgesOff()
    edges.ColoringOff()
    edge_mapper = vtk.vtkPolyDataMapper()
    edge_mapper.SetInputConnection(edges.GetOutputPort())
    outline = vtk.vtkActor()
    outline.SetMapper(edge_mapper)
    outline.GetProperty().SetColor(*rgb)
    outline.GetProperty().SetLineWidth(2.0)
    outline.GetProperty().LightingOff()
    outline.PickableOff()
    return [fill, outline]


def _build_zone_actors(zone, z_lo, z_hi, models_dir, grid_z=0.0, stock_opacity=1.0):
    """The zone's outline box, tinted floor and hatch (when enabled), its
    fixture model, and its name / top Z lying flat on it. The box runs from the lowest Z the tool reaches to the
    zone's top (the travel's top for a full-height zone)."""
    actors = []
    rgb = _hex_to_rgb_float(ZONE_COLORS[zone.kind] if zone.enabled else DISABLED_TEXT)
    if zone.footprint_only:
        # Projected on the grid (just above its lines): no box, no model.
        z = grid_z + 0.05
        actors = _zone_footprint_actors(zone, z, rgb) + [_zone_hatch_actor(zone, z + 0.02, rgb)]
        return actors + _zone_label_actors(zone, z + 0.02)
    top = z_hi if zone.z_top is None else min(max(zone.z_top, z_lo + 1.0), z_hi)
    # The hatch and label lie on the obstacle's top; a full-height zone has
    # none, so they lie on the grid, where the table reads.
    hatch_z = top if zone.z_top is not None else min(max(grid_z + 0.07, z_lo), z_hi)
    if zone.enabled:
        box = _box_source(zone.x_min, zone.x_max, zone.y_min, zone.y_max, z_lo, top)
        # The floor in the zone colour pre-blended over the background, so
        # it is drawn opaque: VTK's translucent pass costs frame rate on the
        # Pi's GPU, and its default blending draws low opacities nearly
        # solid there (the same reason the grid is pre-blended).
        floor = vtk.vtkPlaneSource()
        floor.SetOrigin(zone.x_min, zone.y_min, z_lo)
        floor.SetPoint1(zone.x_max, zone.y_min, z_lo)
        floor.SetPoint2(zone.x_min, zone.y_max, z_lo)
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(floor.GetOutputPort())
        fill = vtk.vtkActor()
        fill.SetMapper(mapper)
        fill.GetProperty().SetColor(*_blend_over_bg(rgb, ZONE_FILL_OPACITY))
        fill.GetProperty().LightingOff()
        fill.PickableOff()
        outline = vtk.vtkOutlineFilter()
        outline.SetInputData(box)
        outline_mapper = vtk.vtkPolyDataMapper()
        outline_mapper.SetInputConnection(outline.GetOutputPort())
        edges = vtk.vtkActor()
        edges.SetMapper(outline_mapper)
        edges.GetProperty().SetColor(*rgb)
        edges.GetProperty().SetLineWidth(2.0)
        edges.PickableOff()
        actors += [fill, edges, _zone_hatch_actor(zone, hatch_z, rgb)]

    # The fixture is there whether its zone is on or not.
    models = []    # [(polydata, colour)]
    if zone.model == zones.MODEL_BUILTIN:
        default_height = zones.KINDS[zone.kind][2]
        height = (zone.z_top - z_lo) if zone.z_top is not None else default_height
        if height > 1.0:
            models = _builtin_fixture(zone, z_lo, min(height, z_hi - z_lo))
    elif zone.model != zones.MODEL_NONE and models_dir is not None:
        path = models_dir / zone.model
        if path.is_file():
            poly = _stl_fixture(path, zone, z_lo)
            models = [(poly, ZONE_MODEL_COLOR)] if poly is not None else []
    # The parallels and the stock held in a vise: shown whatever the model
    # (a loaded STL vise too), as the tool keeps out of them.
    parallels = zones.parallel_rects(zone)
    if parallels:
        models.append((_append_polys([_box_source(*r) for r in parallels]), ZONE_PARALLEL_COLOR))
    for poly, color in models:
        actors.append(_model_actor(poly, color))
    # The stock last and see-through: one box, so the translucent pass it
    # needs stays cheap on the Pi.
    stock = zones.stock_rect(zone)
    if stock is not None:
        actor = _model_actor(_append_polys([_box_source(*stock)]), ZONE_STOCK_COLOR)
        actor.GetProperty().SetOpacity(stock_opacity)
        actors.append(actor)
    return actors + _zone_label_actors(zone, hatch_z)


def _model_actor(poly, color):
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_hex_to_rgb_float(color))
    actor.PickableOff()
    return actor


_HOME_MARKER_COLOR = HOME_MARKER_COLOR


def _home_icon_image(px):
    """home.svg tinted _HOME_MARKER_COLOR, as an RGBA vtkImageData px pixels square."""
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    _icon("home.svg").paint(painter, pixmap.rect())
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QColor(_HOME_MARKER_COLOR))
    painter.end()
    return _pixmap_to_vtk_image(pixmap)


def _tag_image(text, color, font_px):
    """`text` in the viewport's background color on a rounded box of
    `color`, as an RGBA vtkImageData - returns (image, width)."""
    font = QFont()
    font.setPixelSize(font_px)
    font.setBold(True)
    metrics = QFontMetrics(font)
    pad_x, pad_y = round(font_px * 0.45), round(font_px * 0.2)
    w = metrics.horizontalAdvance(text) + 2 * pad_x
    h = metrics.height() + 2 * pad_y
    pixmap = QPixmap(w, h)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    radius = h * 0.3
    painter.drawRoundedRect(pixmap.rect(), radius, radius)
    painter.setFont(font)
    painter.setPen(QColor.fromRgbF(*_VIEWPORT_BG))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, text)
    painter.end()
    return _pixmap_to_vtk_image(pixmap)


def _pixmap_to_vtk_image(pixmap):
    """A QPixmap as an RGBA vtkImageData - returns (image, width)."""
    image = pixmap.toImage().convertToFormat(QImage.Format_RGBA8888)
    w, h = image.width(), image.height()
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(h, image.bytesPerLine())
    rgba = np.flipud(rows[:, : w * 4].reshape(h, w, 4))  # VTK images are bottom-up

    data = vtk.vtkImageData()
    data.SetDimensions(w, h, 1)
    data.GetPointData().SetScalars(
        numpy_to_vtk(rgba.reshape(-1, 4).copy(), deep=True, array_type=vtk.VTK_UNSIGNED_CHAR)
    )
    return data, w


_PIN_FILL_OPACITY = 0.3


def _build_pin_actors(x, y, scene_size, color, z=0.0):
    """A see-through filled circle on the grid at (x, y, z), its outline and
    a vertical stem - returns (actors, stem_top) for a label to sit on."""
    stem_height = scene_size * 0.04
    radius = scene_size * 0.003
    rgb = _hex_to_rgb_float(color)

    disc = vtk.vtkRegularPolygonSource()
    disc.SetCenter(x, y, z)
    disc.SetRadius(radius)
    disc.SetNumberOfSides(48)
    disc.GeneratePolygonOn()
    disc.GeneratePolylineOff()
    disc_mapper = vtk.vtkPolyDataMapper()
    disc_mapper.SetInputConnection(disc.GetOutputPort())
    disc_actor = vtk.vtkActor()
    disc_actor.SetMapper(disc_mapper)
    disc_actor.GetProperty().SetColor(*rgb)
    disc_actor.GetProperty().SetOpacity(_PIN_FILL_OPACITY)
    disc_actor.GetProperty().LightingOff()

    ring = vtk.vtkRegularPolygonSource()
    ring.SetCenter(x, y, z)
    ring.SetRadius(radius)
    ring.SetNumberOfSides(48)
    ring.GeneratePolygonOff()
    ring.GeneratePolylineOn()
    stem = vtk.vtkLineSource()
    stem.SetPoint1(x, y, z)
    stem.SetPoint2(x, y, z + stem_height)
    outline = vtk.vtkAppendPolyData()
    outline.AddInputConnection(ring.GetOutputPort())
    outline.AddInputConnection(stem.GetOutputPort())
    outline_mapper = vtk.vtkPolyDataMapper()
    outline_mapper.SetInputConnection(outline.GetOutputPort())
    outline_actor = vtk.vtkActor()
    outline_actor.SetMapper(outline_mapper)
    outline_actor.GetProperty().SetColor(*rgb)
    outline_actor.GetProperty().SetLineWidth(2.0)

    return [disc_actor, outline_actor], (x, y, z + stem_height)


_SMALL_TEXT_PX = 13  # same as the sidebar buttons (sidebar.py _TEXT_PX)


# Desktop (mouse) layout: the 3D views' icon buttons (this view and the
# CAD Kernel plugin's Design view use the same size). The icon a little
# larger than the touch buttons' text, so each reads at a glance; the
# operator found 32 x 28 with 16 px icons too small.
ICON_BUTTON_SIZE = (40, 36)
ICON_PX = 22


def _icon_only(btn, icon_name, tooltip):
    """Desktop (mouse) layout: a 3D view button as its icon, the name in
    its tooltip (a mouse can hover; touch can't, so touch keeps the text)."""
    btn.setText("")
    btn.setIcon(_icon(icon_name))
    btn.setIconSize(QSize(ICON_PX, ICON_PX))
    btn.setProperty(panel_look.ICON_PROPERTY, icon_name)     # tinted for the Panel Colour
    btn.setToolTip(tooltip)
    btn.setFixedSize(*ICON_BUTTON_SIZE)


def _buttons_only(bar):
    """`bar` with no colour of its own: only its buttons over the 3D view
    (call _clip_to_buttons once it is laid out)."""
    bar.setStyleSheet(f"QFrame#{bar.objectName()} {{ background: transparent; border: none; }}")


def _clip_to_buttons(bar):
    # A see-through widget doesn't blend over VTK's native window (the
    # Desktop layout), so the bar is cut to its buttons as well, as the
    # tool rack is: the scene shows between them in both 3D widgets.
    region = QRegion()
    for button in bar.findChildren(QAbstractButton):
        if button.isVisibleTo(bar):
            region = region.united(QRegion(button.geometry()))
    if not region.isEmpty():
        bar.setMask(region)


def _use_small_text(buttons):
    # Appended after each button's own (segment-shaped) style.
    for btn in buttons:
        btn.setStyleSheet(btn.styleSheet() + f" QPushButton {{ font-size: {_SMALL_TEXT_PX}px; }}")


def _anchor_2d_actor(actor, world_point, dx, dy):
    # Pinned to a world point, then offset in screen pixels, so the
    # label keeps its on-screen size and spot at any zoom.
    anchor = vtk.vtkCoordinate()
    anchor.SetCoordinateSystemToWorld()
    anchor.SetValue(*world_point)
    position = actor.GetPositionCoordinate()
    position.SetCoordinateSystemToDisplay()
    position.SetReferenceCoordinate(anchor)
    position.SetValue(dx, dy)


def _build_home_marker_actors(hx, hy, scene_size, icon_px):
    actors, stem_top = _build_pin_actors(hx, hy, scene_size, _HOME_MARKER_COLOR)

    image, width = _home_icon_image(icon_px)
    image_mapper = vtk.vtkImageMapper()
    image_mapper.SetInputData(image)
    image_mapper.SetColorWindow(255)
    image_mapper.SetColorLevel(127.5)
    icon_actor = vtk.vtkActor2D()
    icon_actor.SetMapper(image_mapper)
    _anchor_2d_actor(icon_actor, stem_top, -width / 2.0, 2.0)

    return actors + [icon_actor]


def _build_workspace_marker_actors(name, x, y, z, scene_size, color, font_px):
    actors, stem_top = _build_pin_actors(x, y, scene_size, color, z)

    # A tag: the name in the viewport's background color on a rounded box
    # of the workspace color - readable over the tool and the path. Drawn
    # as an image: VTK text backgrounds have square corners.
    image, width = _tag_image(name, color, font_px)
    image_mapper = vtk.vtkImageMapper()
    image_mapper.SetInputData(image)
    image_mapper.SetColorWindow(255)
    image_mapper.SetColorLevel(127.5)
    label = vtk.vtkActor2D()
    label.SetMapper(image_mapper)
    _anchor_2d_actor(label, stem_top, -width / 2.0, 2.0)

    return actors + [label]


def _build_path_dimension_actors(points, color, background, font_px):
    """Drafting-style dimensions of the path's extents: X along the front,
    Y along the right side, Z height on the left - each with extension
    lines, an arrowhead at both ends and its length centred on the line."""
    pts = np.asarray(points, dtype=float)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    extent = max(float((hi - lo).max()), 1.0)
    offset = extent * 0.08
    overshoot = extent * 0.02

    x0, y0, z0 = lo
    x1, y1, z1 = hi
    dimensions = (
        ((x0, y0, z0), (x1, y0, z0), (0.0, -1.0, 0.0)),
        ((x1, y0, z0), (x1, y1, z0), (1.0, 0.0, 0.0)),
        ((x0, y0, z0), (x0, y0, z1), (-1.0, 0.0, 0.0)),
    )

    vtk_points = vtk.vtkPoints()
    lines = vtk.vtkCellArray()

    def segment(a, b):
        ia = vtk_points.InsertNextPoint(*a)
        ib = vtk_points.InsertNextPoint(*b)
        lines.InsertNextCell(2, (ia, ib))

    labels = []
    rgb = _hex_to_rgb_float(color)
    for start, end, outward in dimensions:
        start, end, outward = np.array(start), np.array(end), np.array(outward)
        length = float(np.linalg.norm(end - start))
        if length < 1e-6:
            continue
        along = (end - start) / length
        a = start + outward * offset
        b = end + outward * offset
        segment(start, a + outward * overshoot)
        segment(end, b + outward * overshoot)
        segment(a, b)

        head = min(extent * 0.025, length * 0.25)
        for tip, direction in ((a, along), (b, -along)):
            segment(tip, tip + direction * head + outward * head * 0.4)
            segment(tip, tip + direction * head - outward * head * 0.4)

        label = vtk.vtkBillboardTextActor3D()
        label.SetInput(f"{length:.2f}")
        label.SetPosition(*((a + b) / 2.0))
        prop = label.GetTextProperty()
        prop.SetColor(*rgb)
        prop.SetFontSize(font_px)
        prop.SetBold(True)
        prop.SetJustificationToCentered()
        prop.SetVerticalJustificationToCentered()
        # Opaque scene-coloured box behind the number reads as a gap in
        # the dimension line, like a drafting dimension.
        prop.SetBackgroundColor(*background)
        prop.SetBackgroundOpacity(1.0)
        labels.append(label)

    poly = vtk.vtkPolyData()
    poly.SetPoints(vtk_points)
    poly.SetLines(lines)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    line_actor = vtk.vtkActor()
    line_actor.SetMapper(mapper)
    line_actor.GetProperty().SetColor(*rgb)
    line_actor.GetProperty().SetLineWidth(1.0)
    line_actor.GetProperty().LightingOff()

    return [line_actor] + labels


def _build_machine_bounds_actor(x_limits, y_limits, z_limits, color):
    """A wireframe box spanning the machine's real travel envelope (ini's
    [AXIS_X]/[AXIS_Y]/[AXIS_Z] MIN_LIMIT/MAX_LIMIT) - vtkOutlineSource
    builds exactly the 12 edges of a box from its bounds, no manual
    line-by-line construction needed."""
    src = vtk.vtkOutlineSource()
    src.SetBounds(
        x_limits[0], x_limits[1],
        y_limits[0], y_limits[1],
        z_limits[0], z_limits[1],
    )

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(src.GetOutputPort())

    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_hex_to_rgb_float(color))
    actor.GetProperty().SetLineWidth(1.5)
    return actor


def _build_corner_tick_actor(x_limits, y_limits, z_limits, color, tick_length=20.0):
    """Short tick marks at each of the 8 corners of the machine-bounds
    box, one per edge direction meeting at that corner (3 per corner, 24
    total) - each runs inward from the corner along the box's own edge
    (toward the box's center), so it reads as a highlighted stretch of
    that edge near the corner rather than a line sticking out past it."""
    points = vtk.vtkPoints()
    lines = vtk.vtkCellArray()

    for x in x_limits:
        x_dir = -1.0 if x == x_limits[1] else 1.0
        for y in y_limits:
            y_dir = -1.0 if y == y_limits[1] else 1.0
            for z in z_limits:
                z_dir = -1.0 if z == z_limits[1] else 1.0
                corner = (x, y, z)
                for tip in (
                    (x + x_dir * tick_length, y, z),
                    (x, y + y_dir * tick_length, z),
                    (x, y, z + z_dir * tick_length),
                ):
                    i0 = points.InsertNextPoint(*corner)
                    i1 = points.InsertNextPoint(*tip)
                    line = vtk.vtkLine()
                    line.GetPointIds().SetId(0, i0)
                    line.GetPointIds().SetId(1, i1)
                    lines.InsertNextCell(line)

    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(lines)

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)

    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(*_hex_to_rgb_float(color))
    actor.GetProperty().SetLineWidth(2.0)
    return actor


def _build_origin_gizmo(size=12.0):
    axes = vtk.vtkAxesActor()
    axes.SetTotalLength(size, size, size)
    axes.SetShaftTypeToLine()
    axes.SetNormalizedTipLength(0.0, 0.0, 0.0)
    axes.SetConeRadius(0.0)
    axes.AxisLabelsOff()

    for shaft_prop in (
        axes.GetXAxisShaftProperty(),
        axes.GetYAxisShaftProperty(),
        axes.GetZAxisShaftProperty(),
    ):
        shaft_prop.SetLineWidth(2.4)

    axes.SetPosition(0.0, 0.0, 0.0)
    return axes


class ModalInteractorStyle(vtk.vtkInteractorStyleTrackballCamera):
    """Trackball-style pan/zoom, but orbit is constrained to azimuth/elevation
    around a fixed world-Z up vector so the camera never tilts or rolls -
    the horizon always stays level, unlike the base class's free rotation.

    The camera's feel comes from Settings > 3D View > Camera
    (camera_config): orbit, pan and zoom speed, and smooth motion - an
    orbit or pan glides on after the release, slowing down, and a wheel
    zoom eases in instead of jumping. Both are timed by the clock, not by
    frames, so they feel the same on the Pi (fewer frames) as on a PC.
    Pan and zoom are this class's own (VTK's have no speed setting). One
    style per 3D view; each listens for a new setting (camera_config).
    """

    _ELEVATION_LIMIT = 85.0
    # The view is still this long after its last move: smooth lines again.
    _STILL_MS = 200

    def __init__(self, buttons=None):
        super().__init__()
        # What each mouse button drags: orbit, pan or zoom (Settings >
        # Interface, interface_config.MOUSE_PRESETS).
        self.buttons = dict(buttons or {"left": "orbit", "middle": "pan", "right": "zoom"})
        # A finger drag (Qt sends it as a left button) does what the
        # on-screen Orbit/Pan/Zoom buttons say instead (set_mode); `touch`
        # is set per press by the view (see press_is_touch).
        self.mode = "orbit"
        self.touch = False
        self._drag = None           # (button, action) while one is held
        self._last_mouse_pos = None
        self._elevation = 0.0
        self._renderer = None       # the drag's / glide's renderer
        self._samples = collections.deque(maxlen=12)    # (time, dx, dy) of the drag
        # The glide after a release: (action, vx, vy) in pixels a second.
        self._glide = None
        self._wheel_pending = 0.0   # log of the zoom still to ease in
        self._last_tick = None
        self._camera_mark = None    # the camera as the last glide frame left it
        self.camera = camera_config.load()
        camera_config.add_listener(self.set_camera)
        self._ticker = QTimer()
        self._ticker.setInterval(camera_config.FRAME_MS)
        self._ticker.timeout.connect(self._tick)
        # Smooth lines are off while the view moves (_render): the samples
        # to give back once it is still.
        self._still_samples = 0
        self._still = QTimer()
        self._still.setSingleShot(True)
        self._still.setInterval(self._STILL_MS)
        self._still.timeout.connect(self._smooth_again)
        for button in ("Left", "Middle", "Right"):
            key = button.lower()
            self.AddObserver(f"{button}ButtonPressEvent", lambda _o, _e, b=key: self._press(b))
            self.AddObserver(f"{button}ButtonReleaseEvent", lambda _o, _e, b=key: self._release(b))
        self.AddObserver("MouseMoveEvent", self._on_mouse_move)
        # Our own wheel zoom (an observer replaces VTK's handler).
        self.AddObserver("MouseWheelForwardEvent", lambda _o, _e: self._wheel(1))
        self.AddObserver("MouseWheelBackwardEvent", lambda _o, _e: self._wheel(-1))

    def set_mode(self, mode):
        """A finger drag's action (the on-screen Orbit/Pan/Zoom buttons)."""
        self.mode = mode

    def set_buttons(self, buttons):
        """The mouse buttons' drags (a mouse preset)."""
        self.buttons = dict(buttons)

    def set_camera(self, values):
        """New camera settings (camera_config, at Settings' Save)."""
        self.camera = camera_config.clean(values)
        if not self.camera["smooth"]:
            self.stop_motion()

    def stop_motion(self):
        """End a glide or an eased zoom now (the rest of the wheel zoom is
        applied at once, so the zoom asked for still happens)."""
        self._glide = None
        if self._wheel_pending and self._renderer is not None:
            self._dolly(math.exp(self._wheel_pending))
            self._render()
        self._wheel_pending = 0.0
        self._ticker.stop()
        self._last_tick = None

    # -- buttons -------------------------------------------------------------

    def _press(self, button):
        self.stop_motion()      # a press catches the gliding view
        if self._drag is not None:
            return  # one drag at a time; a second button is ignored
        # StartPan/StartDolly call FindPokedRenderer() internally, which is
        # what makes GetCurrentRenderer() return anything at all; orbit has
        # no built-in Start* call, so without this it stays None until some
        # other mode's interaction happens to set it first.
        x, y = self.GetInteractor().GetEventPosition()
        self.FindPokedRenderer(x, y)
        self._renderer = self.GetCurrentRenderer() or self.GetDefaultRenderer()
        # The mouse preset (Settings > Interface) is for Orbit mode. Once the
        # operator picks Pan or Zoom on screen, a left drag does that,
        # with a mouse as with a finger: otherwise a preset such as
        # "middle orbit" left the left button panning in Zoom mode.
        if button == "left" and (self.touch or self.mode != "orbit"):
            action = self.mode
        else:
            action = self.buttons.get(button, "orbit")
        self._drag = (button, action)
        self._last_mouse_pos = (x, y)
        self._samples.clear()

    def _release(self, button):
        if self._drag is None or self._drag[0] != button:
            return
        action = self._drag[1]
        self._drag = None
        self._last_mouse_pos = None
        if action in ("orbit", "pan") and self.camera["smooth"] and self.camera["glide"] > 0:
            velocity = camera_config.release_velocity(list(self._samples), time.monotonic())
            if velocity is not None and self._renderer is not None:
                self._glide = (action, velocity[0], velocity[1])
                self._start_ticker()

    def cancel_drag(self):
        """End the drag as if its button were released. A popup that opens
        on a press (the double tap's Start from line review) gets the
        release instead, and the view would keep orbiting with the mouse."""
        if self._drag is not None:
            self._release(self._drag[0])
        self.stop_motion()

    # -- moves ---------------------------------------------------------------

    def _on_mouse_move(self, obj, event):
        if self._drag is None or self._last_mouse_pos is None:
            self.OnMouseMove()
            return
        x, y = self.GetInteractor().GetEventPosition()
        last_x, last_y = self._last_mouse_pos
        self._last_mouse_pos = (x, y)
        dx, dy = x - last_x, y - last_y
        if not (dx or dy):
            return
        self._samples.append((time.monotonic(), dx, dy))
        if self._renderer is None:
            return
        action = self._drag[1]
        if action == "orbit":
            self._orbit(dx, dy)
        elif action == "pan":
            self._pan(dx, dy)
        elif action == "zoom":
            center_y = self._renderer.GetCenter()[1]
            self._dolly(camera_config.drag_zoom(dy, center_y, self.camera["zoom_speed"]))
        self._render()

    def _orbit(self, dx, dy):
        renderer = self._renderer
        size = renderer.GetRenderWindow().GetSize()
        speed = camera_config.orbit_degrees_per_pixel(size[0], self.camera["orbit_speed"])
        camera = renderer.GetActiveCamera()
        new_elevation = max(
            -self._ELEVATION_LIMIT,
            min(self._ELEVATION_LIMIT, self._elevation - dy * speed),
        )
        delta_elevation = new_elevation - self._elevation
        self._elevation = new_elevation
        camera.Azimuth(-dx * speed)
        if delta_elevation:
            camera.Elevation(delta_elevation)
        camera.SetViewUp(0.0, 0.0, 1.0)
        camera.OrthogonalizeViewUp()
        renderer.ResetCameraClippingRange()
        return bool(dx) or bool(delta_elevation)

    def _pan(self, dx, dy):
        """Move the camera so the scene follows the pointer (as VTK's pan),
        times the pan speed."""
        renderer = self._renderer
        camera = renderer.GetActiveCamera()
        focal = camera.GetFocalPoint()
        position = camera.GetPosition()
        renderer.SetWorldPoint(*focal, 1.0)
        renderer.WorldToDisplay()
        cx, cy, depth = renderer.GetDisplayPoint()

        def to_world(px, py):
            renderer.SetDisplayPoint(px, py, depth)
            renderer.DisplayToWorld()
            wx, wy, wz, ww = renderer.GetWorldPoint()
            return (wx / ww, wy / ww, wz / ww) if ww else (wx, wy, wz)

        start = to_world(cx, cy)
        end = to_world(cx + dx, cy + dy)
        k = camera_config.factor(self.camera["pan_speed"])
        motion = [(start[i] - end[i]) * k for i in range(3)]
        camera.SetFocalPoint(*(focal[i] + motion[i] for i in range(3)))
        camera.SetPosition(*(position[i] + motion[i] for i in range(3)))
        self._follow_lights()
        renderer.ResetCameraClippingRange()

    def _dolly(self, zoom):
        """Zoom by `zoom` (> 1 in), as VTK's trackball dolly."""
        renderer = self._renderer
        if renderer is None or zoom <= 0:
            return
        camera = renderer.GetActiveCamera()
        if camera.GetParallelProjection():
            camera.SetParallelScale(camera.GetParallelScale() / zoom)
        else:
            camera.Dolly(zoom)
            if self.GetAutoAdjustCameraClippingRange():
                renderer.ResetCameraClippingRange()
        self._follow_lights()

    def _follow_lights(self):
        interactor = self.GetInteractor()
        if interactor is not None and interactor.GetLightFollowCamera():
            self._renderer.UpdateLightsGeometryToFollowCamera()

    def _render(self):
        """Draw a moved camera, without anti-aliasing: on the Pi 5 it takes
        over a third of the frame (64 ms with it, 41 without), and jagged
        edges don't show in motion. _smooth_again puts it back."""
        interactor = self.GetInteractor()
        if interactor is None:
            return
        window = interactor.GetRenderWindow()
        if window is not None:
            samples = window.GetMultiSamples()
            if samples > 1:
                self._still_samples = samples
                window.SetMultiSamples(0)
            if self._still_samples:
                self._still.start()
        interactor.Render()

    def _smooth_again(self):
        samples, self._still_samples = self._still_samples, 0
        interactor = self.GetInteractor()
        window = interactor.GetRenderWindow() if interactor is not None else None
        if samples and window is not None:
            window.SetMultiSamples(samples)
            interactor.Render()

    def shutdown(self):
        """The view's window is about to go: no timer may draw in it."""
        self._ticker.stop()
        self._still.stop()
        self._glide = None
        self._wheel_pending = 0.0
        self._still_samples = 0

    # -- wheel ---------------------------------------------------------------

    def _wheel(self, notches):
        interactor = self.GetInteractor()
        if interactor is None:
            return
        self._glide = None
        x, y = interactor.GetEventPosition()
        self.FindPokedRenderer(x, y)
        self._renderer = self.GetCurrentRenderer() or self.GetDefaultRenderer()
        if self._renderer is None:
            return
        step = camera_config.wheel_zoom_log(notches, self.camera["zoom_speed"])
        if self.camera["smooth"]:
            self._wheel_pending += step
            self._start_ticker()
        else:
            self._dolly(math.exp(step))
            self._render()

    # -- glide and eased zoom (a timer, timed by the clock) -------------------

    def _camera_state(self):
        camera = self._renderer.GetActiveCamera()
        return camera.GetPosition() + camera.GetFocalPoint() + (camera.GetParallelScale(),)

    def _start_ticker(self):
        if not self._ticker.isActive():
            self._last_tick = time.monotonic()
            self._camera_mark = self._camera_state()
            self._ticker.start()

    def _tick(self):
        if self._renderer is None or self.GetInteractor() is None:
            self.stop_motion()
            return
        # Something else moved the camera (Top, Fit, a double tap...):
        # it wins, the glide stops.
        if self._camera_state() != self._camera_mark:
            self._glide = None
            self._wheel_pending = 0.0
        now = time.monotonic()
        seconds = min(now - (self._last_tick or now), 0.1)   # a stall doesn't jump
        self._last_tick = now
        moved = False
        if self._wheel_pending:
            part = self._wheel_pending * camera_config.ease_part(seconds)
            if abs(self._wheel_pending - part) < 1e-3:
                part = self._wheel_pending
            self._wheel_pending -= part
            self._dolly(math.exp(part))
            moved = True
        if self._glide is not None:
            action, vx, vy = self._glide
            dx, dy = vx * seconds, vy * seconds
            if action == "orbit":
                moved = self._orbit(dx, dy) or moved
            else:
                self._pan(dx, dy)
                moved = True
            glide = self.camera["glide"]
            vx, vy = camera_config.decay(vx, seconds, glide), camera_config.decay(vy, seconds, glide)
            self._glide = (action, vx, vy) if math.hypot(vx, vy) >= camera_config.STOP_SPEED else None
        if moved:
            self._render()
        self._camera_mark = self._camera_state()
        if self._glide is None and not self._wheel_pending:
            self._ticker.stop()
            self._last_tick = None


def press_is_touch(event):
    """True for a mouse press Qt made from a touch (the touchscreen), False
    for a real mouse. The VTK widget's event filter tells the interactor
    style before VTK sees the press."""
    return (
        event.type() == QEvent.MouseButtonPress
        and event.source() != Qt.MouseEventSource.MouseEventNotSynthesized
    )


class _SceneOverlayText:
    """Text/legend drawn *inside* the 3D scene as VTK 2D actors, so it has
    no background box: a Qt widget floating over the native OpenGL
    render window can't be see-through (a transparent one shows black,
    not the scene behind it). Positions are given in the viewport
    widget's own logical (Qt) pixels, top-left origin, and converted to
    VTK's device-pixel, bottom-left-origin display coordinates here."""

    SWATCH_W = 14
    _DASH, _GAP = 4, 3

    def __init__(self, widget, renderer):
        self._widget = widget
        self._renderer = renderer
        font_px = QFontInfo(widget.font()).pixelSize()
        self._font_px = font_px if font_px > 0 else 13
        self.row_height = self._font_px + 9

    def _ratio(self):
        return self._widget.devicePixelRatioF()

    def _to_display(self, x, y):
        r = self._ratio()
        return x * r, (self._widget.height() - y) * r

    def make_text(self, text, color, bold=False, right_align=False):
        actor = vtk.vtkTextActor()
        actor.SetInput(text)
        prop = actor.GetTextProperty()
        prop.SetColor(*color)
        prop.SetFontSize(int(round(self._font_px * self._ratio())))
        prop.SetBold(bold)
        prop.SetVerticalJustificationToCentered()
        if right_align:
            prop.SetJustificationToRight()
        self._renderer.AddActor(actor)
        return actor

    def place_text(self, actor, x, y_center):
        actor.SetDisplayPosition(*(int(round(v)) for v in self._to_display(x, y_center)))

    def make_swatch(self, color, dashed):
        """A short horizontal line (dashed for rapids) - returned as
        (actor, points, segments); place_swatch moves it."""
        segments = []
        if dashed:
            x = 0
            while x < self.SWATCH_W:
                segments.append((x, min(x + self._DASH, self.SWATCH_W)))
                x += self._DASH + self._GAP
        else:
            segments.append((0, self.SWATCH_W))
        points = vtk.vtkPoints()
        lines = vtk.vtkCellArray()
        for i, (a, b) in enumerate(segments):
            points.InsertNextPoint(a, 0, 0)
            points.InsertNextPoint(b, 0, 0)
            lines.InsertNextCell(2, (2 * i, 2 * i + 1))
        poly = vtk.vtkPolyData()
        poly.SetPoints(points)
        poly.SetLines(lines)

        mapper = vtk.vtkPolyDataMapper2D()
        mapper.SetInputData(poly)
        actor = vtk.vtkActor2D()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(*color)
        actor.GetProperty().SetLineWidth(2 * self._ratio())
        self._renderer.AddActor(actor)
        return actor, points, segments

    def place_swatch(self, swatch, x, y_center):
        _actor, points, segments = swatch
        r = self._ratio()
        dx, dy = self._to_display(x, y_center)
        for i, (a, b) in enumerate(segments):
            points.SetPoint(2 * i, dx + a * r, dy, 0)
            points.SetPoint(2 * i + 1, dx + b * r, dy, 0)
        points.Modified()


class _UpwardComboBox(QComboBox):
    """A QComboBox whose popup always opens above the combo box instead of
    below it - Qt has no direction property for this. Moving the popup
    inside/after showPopup() is too late: by the time that call returns,
    the popup has already been shown (and can already have been painted
    by the window manager) at Qt's default downward position, so any move
    made afterward is visible as a one-frame flash there first. Instead,
    an event filter on the popup catches its Move event - which Qt fires
    to set the popup's initial position before it is actually shown/
    painted - and corrects the position synchronously right there, so the
    popup only ever becomes visible at the final, correct spot."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.view().window().installEventFilter(self)
        # Qt's native combo-box popup fade/slide-in effect briefly shows
        # the popup mid-animation at intermediate positions/opacities
        # before it settles - visible here as the popup seeming to open
        # at the bottom and animate up. This UI effect is an
        # application-wide setting (Qt has no per-widget override), so
        # it's turned off once here; nothing else in this app depends on
        # popup animations, so disabling it globally has no other effect.
        QApplication.setEffectEnabled(Qt.UIEffect.UI_AnimateCombo, False)

    def eventFilter(self, watched, event):
        if watched is self.view().window() and event.type() == QEvent.Type.Move:
            target_y = self.mapToGlobal(QPoint(0, 0)).y() - watched.height()
            if watched.y() != target_y:
                watched.move(watched.x(), target_y)
                return True
        return super().eventFilter(watched, event)


class Viewport3DWidget(QWidget):
    gcodeLoadRequested = Signal(str)
    gcodeCloseRequested = Signal()
    fullscreenToggled = Signal(bool)
    currentLineChanged = Signal(int)
    # The loaded program, placed on the current work offsets, goes past the
    # machine's travel limits - a one-line description (see
    # _check_path_limits). Emitted once per distinct problem.
    pathLimitProblem = Signal(str)
    # An ini setting the viewport reads is invalid (message for the user).
    configProblem = Signal(str)
    # A run started from the armed line - the arm is one-shot.
    startFromLineConsumed = Signal()
    # A tap on the path picked this program line (Program page selects it).
    lineSelected = Signal(int)
    # A double tap on the path: arm Start from line at this line.
    startFromLineRequested = Signal(int)
    # The Start from line review was cancelled: disarm, clear the selection.
    startFromLineCancelled = Signal()
    # The loaded program in machine coordinates (points, empty without one)
    # and the segments that enter a zone, each time they are checked: the
    # Zones map draws them.
    zonePathChanged = Signal(object, object)

    BTN_SQUARE_SIZE = 60
    # The orientation gizmo's square, in px: the CAD Kernel Design view's
    # size (its view.py _GIZMO_PX).
    GIZMO_PX = 160
    # Desktop (mouse) layout: the Play bar's buttons, icon beside the label.
    _DESKTOP_PLAY_HEIGHT = 40
    _DESKTOP_PLAY_BUTTON_WIDTH = 84
    _DESKTOP_PLAY_BAR_WIDTH = 520

    def __init__(self, parent=None):
        super().__init__(parent)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Drawn in Qt's own window picture (vtk_gl_widget.py): the panels
        # over the 3D view are ordinary widgets, not native windows.
        self.vtk_widget = make_vtk_widget(self)
        root.addWidget(self.vtk_widget)

        self.radial_menu = RadialMenu(self)
        self.radial_menu.actionTriggered.connect(self._on_radial_action)
        self.vtk_widget.setFocusPolicy(Qt.StrongFocus)
        self.vtk_widget.installEventFilter(self)

        self.top_center_panel = self._build_top_center_panel()
        self.top_right_panel = self._build_top_right_panel()
        self.left_center_panel = self._build_left_center_panel()
        self.bottom_center_panel = self._build_bottom_center_panel()
        self.top_left_panel = self._build_dro_panel()
        self.bottom_right_panel = self._build_workspace_panel()
        self.warning_banner = self._build_warning_banner()
        self.job_progress_panel = self._build_job_progress_panel()
        self.tool_rack = ToolRack(self)
        self.tool_rack.resized.connect(self._place_tool_rack)
        self.tool_rack.pathToggleRequested.connect(self.toggle_tool_path)
        # Loading goes through the ATC page (its confirmation and rack /
        # by-hand rules) - main_window connects these.
        self.toolLoadRequested = self.tool_rack.loadRequested
        self.toolUnloadRequested = self.tool_rack.unloadRequested
        self.tool_rack.hide()
        # Settings > 3D View > Global > Panel Colour (main_window calls
        # set_panel_look again at a Save).
        self.set_panel_look(load_viewport_globals()["panel_look"])

        for panel in (
            self.top_center_panel,
            self.top_right_panel,
            self.left_center_panel,
            self.bottom_center_panel,
            self.top_left_panel,
            self.bottom_right_panel,
            self.warning_banner,
            self.job_progress_panel,
        ):
            panel.raise_()

        # Placeholder sizes, replaced once bridge.axisLimitsChanged fires
        # with the machine's real ini travel limits (see
        # _on_axis_limits_changed/_build_scene_grids) - the grid is meant
        # to exactly span the machine's real X/Y/Z bounding box, not a
        # fixed demo size, but something sane has to exist before bind()
        # runs.
        # (min, max) per axis - grids span exactly these; the sizes below
        # are their lengths.
        self._x_range = (-70.0, 70.0)
        self._y_range = (-55.0, 55.0)
        self._z_range = (-55.0, 55.0)
        self.scene_width = 140.0
        self.scene_depth = 110.0
        self.stock_thickness = 20.0
        self.z_grid_span = 110.0
        # Nothing until a program loads (no demo path: it flashed at start
        # before the default program replaced it). One point, as after
        # Close (close_gcode): code indexes toolpath[0].
        self.toolpath = [(0.0, 0.0, 0.0)]
        self.line_numbers = [0] * len(self.toolpath)
        self.move_types = ["feed"] * len(self.toolpath)
        self.workspaces = ["G54"] * len(self.toolpath)
        self.feed_rates = [0.0] * len(self.toolpath)
        # Job time estimate inputs - live max velocity (units/s, caps every
        # move, rapids' speed) and feed override fraction, both from the
        # bridge - and its output, see _rebuild_time_estimate.
        self._max_velocity = 0.0
        self._feed_override = 1.0
        self._point_times = np.zeros(len(self.toolpath))
        # The parsed program in program coordinates (no work offset) -
        # self.toolpath is these placed on the live offsets, see
        # _apply_work_offsets.
        self._program_points = list(self.toolpath)
        # Active workspace as last reported by the bridge, and the one
        # the loaded program was parsed with (decides which workspace its
        # moves before any G54..G59.3 word belong to).
        self._active_workspace = WORKSPACES[0]
        self._parsed_workspace = WORKSPACES[0]
        self._workspace_offset_table = {}
        self._applied_offsets_key = None
        self.tool_radius = 1.5
        # The tool in the spindle (number, table diameter), drawn from the
        # tool library once it is set (set_tool_library).
        self._spindle_tool = (0, 2.0 * self.tool_radius)
        self._tool_library = None
        self._show_tool_holder = load_viewport_globals()["show_tool_holder"]
        self.segment = 0
        self.segments_per_tick = 2
        self.bridge = None
        self._applying_workspace = False
        self._real_run_started = False
        self._real_run_paused = False
        self._homed = False
        self._motion_id_baseline = None
        self._segment_upper_bound = 0
        self._run_start_segment = 0
        self._start_from_line = 0
        # Start line whose resume sequence is running (MDI), 0 otherwise.
        self._resume_pending = 0
        # Loaded program's tool per segment, colour per tool, hidden tools.
        self._segment_tools = []
        self._tool_colors = {}
        self._hidden_tools = set()
        # The program line selected on the Program page, drawn purple.
        self._selected_line = 0
        self._preview_paused = False
        # Offsets from the bridge's coordinatesChanged, needed to convert
        # positionChanged's work-relative (x, y, z) back to the absolute
        # machine coordinates self.toolpath is stored in - see
        # _on_bridge_position.
        self._last_g5x = (0.0, 0.0, 0.0)
        self._last_g92 = (0.0, 0.0, 0.0)
        self._last_tool_offset = (0.0, 0.0, 0.0)
        self._has_loaded_program = False
        # Zones (zones.py): drawn in the scene, and checked against the
        # loaded program (_check_zones); Play is refused while it hits one.
        self._zone_store = None
        self._zone_actors = []
        self._stock_opacity = stock_opacity()
        self._zone_hits = []
        self._zone_segments = set()
        self._travel_segments = set()
        self._zone_tool_radius = 0.0
        self.loaded_file_name = None
        self.loaded_file_path = None
        self._show_tool = True
        self._gizmo_visible = True
        self._gizmo_style = "axes"
        self._grid_number_scale = load_viewport_globals().get("grid_number_scale", 1.0)
        # World-space (machine coordinate) position the XY grid/origin
        # gizmo is currently centered on - starts at machine origin
        # (G54's typical offset) and is re-centered to the active
        # workspace's own origin on every workspace switch, so the grid's
        # 0,0 always lines up with whichever work coordinate system is
        # selected instead of always showing machine coordinates.
        self._grid_xy_offset = (0.0, 0.0, 0.0)
        self._build_scene_grids()

        self.active_view_name = "Perspective"
        self.path_actor = _build_toolpath_actor(self.toolpath, self.move_types, self.workspaces)
        # Segment numbers belong to the old path.
        self._travel_segments = set()
        self._zone_segments = set()
        self.spindle_actor = _build_spindle_holder_actor(self.tool_radius)
        self.spindle_actor.GetProperty().SetOpacity(tool_opacity())
        self.origin_gizmo_actor = _build_origin_gizmo(size=60.0)
        self.jog_trace_actor, self._jog_trace_poly, self._jog_trace_points = _build_trace_actor(
            TOOLPATH_JOG_COLOR
        )
        # The tool's trail, one polyline per kind of move: "jog" (jogs and
        # MDI, when no program runs), "atc" (the M6 routine) and "tls" (the
        # length sensor routine) - the last two also while a program runs.
        # The routines report their start and end (bridge.atcEvent/tlsEvent).
        self._traces = {
            "jog": (self.jog_trace_actor, self._jog_trace_poly, self._jog_trace_points),
            "atc": _build_trace_actor(TOOLPATH_TOOL_CHANGE_COLOR),
            "tls": _build_trace_actor(TOOLPATH_TLS_COLOR),
        }
        self._routines = []         # running routines, innermost last (TLS inside M6)
        self._trace_open = None     # the trace the last point went to
        self._trace_last = None     # that point
        self.progress_edge_actor, self._progress_edge_points = _build_progress_edge_actor()
        self.selected_line_actor, self._selected_line_poly = _build_selected_line_actor()

        # Real limits arrive later from bridge.axisLimitsChanged (see
        # bind()/_on_axis_limits_changed) - this placeholder box is never
        # actually shown (stays hidden until real data replaces it), it
        # just gives the actor a valid, non-degenerate shape to exist
        # with from construction until bind() runs.
        self.machine_bounds_actor = _build_machine_bounds_actor(
            (-100.0, 100.0), (-100.0, 100.0), (-100.0, 100.0), MACHINE_BOUNDS_COLOR
        )
        self.machine_bounds_corner_actor = _build_corner_tick_actor(
            (-100.0, 100.0), (-100.0, 100.0), (-100.0, 100.0), MACHINE_BOUNDS_CORNER_COLOR,
        )
        self.machine_bounds_actor.SetVisibility(False)
        self.machine_bounds_corner_actor.SetVisibility(False)
        self._has_real_axis_limits = False
        self._home_position = None
        self._home_marker_actors = []
        self._workspace_marker_actors = []
        self._workspace_marker_key = None
        self._path_dimension_actors = []

        self.renderer = vtk.vtkRenderer()
        self.renderer.SetBackground(*_VIEWPORT_BG)
        self.renderer.AddObserver("StartEvent", self._update_fine_grid_lod)
        self.renderer.AddObserver("StartEvent", self._scale_dimension_labels)
        for actor in self._grid_actors():
            self.renderer.AddActor(actor)
        self.renderer.AddActor(self.origin_gizmo_actor)
        self.renderer.AddActor(self.path_actor.actor)
        self.renderer.AddActor(self.spindle_actor)
        for actor, _poly, _points in self._traces.values():
            self.renderer.AddActor(actor)
        self.renderer.AddActor(self.progress_edge_actor)
        self.renderer.AddActor(self.selected_line_actor)
        self._build_scene_overlays()
        self.renderer.AddActor(self.machine_bounds_actor)
        self.renderer.AddActor(self.machine_bounds_corner_actor)

        self.grid_zx_actor.SetVisibility(False)
        self.grid_zy_actor.SetVisibility(False)
        for label_actor in self.grid_front_z_label_actors:
            label_actor.SetVisibility(False)
        for label_actor in self.grid_front_x_label_actors:
            label_actor.SetVisibility(False)
        for label_actor in self.grid_side_z_label_actors:
            label_actor.SetVisibility(False)
        for label_actor in self.grid_side_y_label_actors:
            label_actor.SetVisibility(False)

        start = self.toolpath[0]
        self.spindle_actor.SetPosition(start[0], start[1], start[2])

        render_window = self.vtk_widget.GetRenderWindow()
        render_window.AddRenderer(self.renderer)
        tool_mesh.use_depth_peeling(self.renderer, render_window)
        # Layer drawn after the scene with its own depth buffer, so labels
        # placed here are never hidden by - or crossed by - scene geometry.
        self.annotation_renderer = vtk.vtkRenderer()
        self.annotation_renderer.SetLayer(1)
        self.annotation_renderer.InteractiveOff()
        self.annotation_renderer.SetActiveCamera(self.renderer.GetActiveCamera())
        render_window.SetNumberOfLayers(max(2, render_window.GetNumberOfLayers()))
        render_window.AddRenderer(self.annotation_renderer)
        self.interactor = render_window.GetInteractor()
        self.style = ModalInteractorStyle(interface_config.mouse_buttons())
        self.interactor.SetInteractorStyle(self.style)

        axes = vtk.vtkAxesActor()
        style_orientation_axes(axes)
        self.orientation_widget = vtk.vtkOrientationMarkerWidget()
        self.orientation_widget.SetOrientationMarker(axes)
        # Bottom-left corner, GIZMO_PX square whatever the window's size
        # (_size_gizmo, on every resize), as the CAD Kernel's Design view.
        # It was a fraction of the view (0.17 x 0.22) and grew with a
        # large or maximized window.
        self._size_gizmo()

        self.timer = QTimer(self)
        self.timer.setInterval(45)
        self.timer.timeout.connect(self._advance_one_step)
        self._update_playback_controls()

        self._apply_initial_view_defaults()

    def _apply_initial_view_defaults(self):
        # The View menu actions' checked state was already set from saved
        # defaults when they were built (before the scene existed, so
        # their toggled handlers weren't connected yet at that point) -
        # now that every actor is real, actually apply that state.
        self.toggle_grid_numbers(self.view_grid_numbers_action.isChecked())
        self.toggle_grid(self.view_grid_action.isChecked())
        self.set_gizmo_style(
            "crosshair" if self.view_gizmo_crosshair_action.isChecked() else "axes"
        )
        self.toggle_gizmo(self.view_gizmo_action.isChecked())
        self.toggle_tool(self.view_tool_action.isChecked())
        self.toggle_toolpath(self.view_toolpath_action.isChecked())
        self.toggle_view_panel(self.view_view_panel_action.isChecked())
        self.toggle_navigation_panel(self.view_navigation_panel_action.isChecked())
        self.toggle_coordinates(self.view_coordinates_action.isChecked())
        self.toggle_legend(self.view_legend_action.isChecked())
        self.toggle_machine_bounds(self.view_machine_bounds_action.isChecked())
        self.toggle_tool_slots(self.view_tool_slots_action.isChecked())
        self.toggle_path_dimensions(self.view_path_dimensions_action.isChecked())

    # Coordinate table rows below the main (editable) position row - each
    # is read-only, work-relative data the bridge computes per poll (see
    # LinuxCNCBridge.coordinatesChanged / _coordinate_rows()). The "G54"
    # label here is just the initial/default text for the g5x row - it's
    # kept in sync with whichever workspace is actually active by
    # _on_bridge_workspace (bridge.workspaceChanged), not hardcoded.
    _COORD_ROWS = (
        ("DTG", "dtg"),
        ("G54", "g5x"),
        ("G92", "g92"),
        ("TLO", "tool"),
    )

    _DRO_FONT_FAMILY = "'Consolas', 'DejaVu Sans Mono', monospace"

    def _grid_actors(self):
        """Every actor _build_scene_grids owns, flattened into one list -
        shared by the renderer add (construction) and remove+rebuild
        (once real axis limits replace the placeholder size) paths so
        the two can't drift out of sync with each other."""
        return [
            self.grid_xy_actor,
            self.grid_xy_fine_actor,
            self.grid_xy_origin_actor,
            self.grid_zx_actor,
            self.grid_zy_actor,
            *self.grid_xy_x_label_actors,
            *self.grid_xy_y_label_actors,
            *self.grid_front_z_label_actors,
            *self.grid_front_x_label_actors,
            *self.grid_side_z_label_actors,
            *self.grid_side_y_label_actors,
        ]

    def _build_scene_grids(self):
        """(Re)builds the XY/Front/Side grid actors (plus their axis-
        number labels) from self.scene_width/scene_depth/z_grid_span -
        called once at construction with placeholder sizes, and again
        from _on_axis_limits_changed once the bridge reports the
        machine's real ini travel limits, so the grid always spans
        exactly the real machine bounding box rather than a fixed demo
        size. A rebuild removes the previous actors from self.renderer
        first (if one exists yet - construction-time call has none to
        remove) and re-adds the new ones with the same visibility state
        _apply_grid_for_view/_apply_initial_view_defaults already set up,
        so switching Top/Front/Side/Perspective and Show Grid/Show Grid
        Numbers keep working exactly as before the rebuild.
        """
        renderer = getattr(self, "renderer", None)
        if renderer is not None:
            for actor in self._grid_actors():
                renderer.RemoveActor(actor)

        # The XY grid lies on the work Z zero (just under it, so the path's
        # Z0 moves stay on top), like the origin gizmo: after a Z touch-off
        # the grid follows the new zero instead of staying at machine Z 0.
        grid_z = self._grid_xy_offset[2] - 0.05
        (
            self.grid_xy_actor,
            self.grid_xy_x_label_actors,
            self.grid_xy_y_label_actors,
            self._grid_xy_origin_colors,
            self.grid_xy_origin_actor,
        ) = _build_grid_actor(
            self._x_range,
            self._y_range,
            minor_spacing=10.0,
            major_every=5,
            z=grid_z,
            number_scale=self._grid_number_scale,
            origin=self._grid_xy_offset[:2],
        )
        # The fine grid only covers _FINE_GRID_HALF_SPAN around the work
        # zero (clipped to the main grid): thousands of 1-unit lines
        # across the whole bed cost most of the frame rate on the Pi's
        # GPU, and that far out they'd only blur into a gray wash anyway.
        ox, oy = self._grid_xy_offset[:2]
        (x_min, x_max), (y_min, y_max) = self._x_range, self._y_range
        fine_bounds = (
            max(x_min, ox - _FINE_GRID_HALF_SPAN),
            min(x_max, ox + _FINE_GRID_HALF_SPAN),
            max(y_min, oy - _FINE_GRID_HALF_SPAN),
            min(y_max, oy + _FINE_GRID_HALF_SPAN),
        )
        self.grid_xy_fine_actor = _build_fine_grid_actor(
            fine_bounds,
            spacing=1.0,
            skip_every=10,
            z=grid_z,
            origin=self._grid_xy_offset[:2],
        )
        # Built flat, then RotateX(90) stands it up: local y becomes world Z.
        self.grid_zx_actor, _, _, _, grid_zx_origin_actor = _build_grid_actor(
            self._x_range,
            self._z_range,
            minor_spacing=10.0,
            major_every=5,
            z=0.0,
            line1_color=_hex_to_rgb(AXIS_Z_COLOR),
            line2_color=_hex_to_rgb(AXIS_X_COLOR),
        )
        # Front/Side grids' own origin crosshair isn't tied to the active
        # workspace like the XY grid's is - stays a normal fixed part of
        # the assembly, same as before this was split out.
        self.grid_zx_actor.AddPart(grid_zx_origin_actor)
        zx_transform = vtk.vtkTransform()
        zx_transform.RotateX(90)
        self.grid_zx_actor.SetUserTransform(zx_transform)
        self.grid_front_z_label_actors = _build_z_axis_labels(
            self._z_range,
            anchor_axis="front",
            minor_spacing=10.0,
            major_every=5,
        )
        self.grid_front_x_label_actors = _build_front_x_axis_labels(
            self._x_range,
            minor_spacing=10.0,
            major_every=5,
        )

        # RotateY(90) maps local x to world -Z and local y to world Y, so
        # the local x range is Z's range negated.
        z_min, z_max = self._z_range
        self.grid_zy_actor, _, _, _, grid_zy_origin_actor = _build_grid_actor(
            (-z_max, -z_min),
            self._y_range,
            minor_spacing=10.0,
            major_every=5,
            z=0.0,
            line1_color=_hex_to_rgb(AXIS_Y_COLOR),
            line2_color=_hex_to_rgb(AXIS_Z_COLOR),
        )
        self.grid_zy_actor.AddPart(grid_zy_origin_actor)
        zy_transform = vtk.vtkTransform()
        zy_transform.RotateY(90)
        self.grid_zy_actor.SetUserTransform(zy_transform)
        self.grid_side_z_label_actors = _build_z_axis_labels(
            self._z_range,
            anchor_axis="side",
            minor_spacing=10.0,
            major_every=5,
        )
        self.grid_side_y_label_actors = _build_side_y_axis_labels(
            self._y_range,
            minor_spacing=10.0,
            major_every=5,
        )

        if renderer is not None:
            for actor in self._grid_actors():
                renderer.AddActor(actor)
            # Re-apply whichever view/grid-numbers/gizmo state was already
            # active - a rebuild must not silently reset Front/Side grids
            # back to visible, Show Grid Numbers back to on, or the
            # crosshair's red/green back to neutral gray.
            self._apply_grid_for_view(self.active_view_name)
            self._apply_grid_origin_colors()
            self._apply_grid_number_colors()
            self._request_render()

    def _build_dro_panel(self):
        bar = QFrame(self)
        # APP_BG, not PANEL_STYLE's lighter PANEL_BG - matches the 3D
        # viewport's own renderer background (self.renderer.SetBackground,
        # = APP_BG) so the DRO panel blends
        # into the scene instead of standing out as a lighter box on it.
        bar.setStyleSheet(f"background-color: {APP_BG}; border-radius: 4px;")
        bar.setObjectName("droViewportPanel")

        layout = QGridLayout(bar)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setHorizontalSpacing(3)
        layout.setVerticalSpacing(1)

        axis_colors = {"X": AXIS_X_COLOR, "Y": AXIS_Y_COLOR, "Z": AXIS_Z_COLOR}

        # Row 0: the main machine position readout, one (letter, value)
        # pair per axis - built by _build_dro_axis_row, shared with rows
        # 1-4 below (see its docstring for why each pair is its own tight
        # QHBoxLayout rather than two plain grid columns).
        self._dro_widgets = self._build_dro_axis_row(layout, 0, axis_colors)

        # Rows 1-4: read-only coordinate-system rows (DTG/G54/G92/TLO),
        # each with its own X/Y/Z label+value pair, updated from
        # coordinatesChanged - see _on_bridge_coordinates.
        self._coord_row_widgets = {}
        for row_index, (row_label, row_key) in enumerate(self._COORD_ROWS, start=1):
            name_label = QLabel(f"{row_label}:")
            name_label.setStyleSheet(
                f"color: {TEXT_COLOR}; font-weight: 600; font-family: {self._DRO_FONT_FAMILY};"
            )
            layout.addWidget(name_label, row_index, 0)
            if row_key == "g5x":
                # This row's own name (shown as "G54:" etc.) needs to
                # track whichever workspace is actually active - see
                # _on_bridge_workspace - rather than staying hardcoded to
                # the G54 default forever.
                self._g5x_row_label = name_label

            self._coord_row_widgets[row_key] = self._build_dro_axis_row(
                layout, row_index, axis_colors
            )

        return bar

    def _build_dro_axis_row(self, layout, row_index, axis_colors):
        """Builds one (letter, value) pair per axis and adds them to
        `layout` at `row_index`, columns 1-3 - shared by the DRO panel's
        main position row and its DTG/G54/G92/TLO rows, which otherwise
        differ only in row index and row-name label. Each pair is its own
        tight QHBoxLayout (zero spacing) placed in a single grid column,
        rather than putting the letter and value in two grid columns
        directly, so the grid's own setHorizontalSpacing (meant to
        separate axis groups X/Y/Z) doesn't also sit between a letter and
        its own value. Returns {"X": EditableAxisValue, "Y": ..., "Z": ...}.
        """
        axis_values = build_axis_value_row(
            axis_colors, TEXT_COLOR, font_size=14, align_left=True, reserve_digits=2,
        )
        col = 1
        for axis in ("X", "Y", "Z"):
            letter = QLabel(axis)
            letter.setStyleSheet(
                f"color: {axis_colors[axis]}; font-size: 14px; font-weight: 700; "
                f"font-family: {self._DRO_FONT_FAMILY};"
            )
            value = axis_values[axis]

            pair = QWidget()
            pair_layout = QHBoxLayout(pair)
            pair_layout.setContentsMargins(0, 0, 0, 0)
            pair_layout.setSpacing(0)
            pair_layout.addWidget(letter, 0)
            pair_layout.addWidget(value, 0)
            # Any extra width the grid column gets from a wider sibling
            # row (e.g. G56's "120.000" widening the whole column
            # DTG/G92/TLO's shorter "0.000" also sit in) goes here instead
            # of being distributed between letter and value - otherwise
            # Qt can stretch the value widget itself and its AlignLeft
            # text ends up sitting away from "X:" instead of flush
            # against it.
            pair_layout.addStretch(1)
            layout.addWidget(pair, row_index, col)
            col += 1

        return axis_values

    def _on_bridge_coordinates(self, dtg, g5x, g92, tool):
        first_offsets = not getattr(self, "_have_bridge_offsets", False)
        self._have_bridge_offsets = True
        self._last_g5x = g5x
        self._last_g92 = g92
        self._last_tool_offset = tool

        for row_key, values in (("dtg", dtg), ("g5x", g5x), ("g92", g92), ("tool", tool)):
            axis_values = self._coord_row_widgets.get(row_key)
            if not axis_values:
                continue
            for axis, value in zip(("X", "Y", "Z"), values):
                axis_values[axis].set_value(value)

        # g5x is the active work offset's own (x, y, z) in machine
        # coordinates - exactly what the grid should be centered on so it
        # tracks the real machine's active workspace, not just the combo
        # box's own idea of which one is selected (e.g. when the bridge
        # is a real LinuxCNC session and someone switches workspaces via
        # MDI directly instead of this UI's dropdown).
        self._set_grid_xy_offset(*g5x)
        self._apply_work_offsets()
        if first_offsets:
            # The limit check was held until now (see _check_path_limits);
            # _apply_work_offsets only re-checks when the offsets moved
            # the path, so run it here for offsets that stayed at zero.
            self._check_path_limits()
        # Offsets are known now; if they didn't move the path it's already
        # framed, so no later touch-off should trigger the startup refit.
        self._refit_after_offsets = False
        self._rebuild_workspace_marker()

    @staticmethod
    def _workspace_color(workspace):
        if workspace not in WORKSPACES:
            return WORKSPACE_COLORS[0]
        return WORKSPACE_COLORS[WORKSPACES.index(workspace) % len(WORKSPACE_COLORS)]

    @staticmethod
    def _workspace_color_icon(color, size=10):
        # A small solid-color square used as each workspace combo item's
        # icon - shows both in the closed combo (next to the current
        # selection) and in the dropdown list (next to every other
        # workspace), so each one's color is visible in both places
        # rather than only in the legend.
        pixmap = QPixmap(size, size)
        pixmap.fill(QColor(color))
        return QIcon(pixmap)

    def _build_workspace_panel(self):
        bar = QFrame(self)
        bar.setObjectName("workspaceViewportPanel")

        # Just the combo - no padding around it, so no background box shows
        # beyond the control itself. Its "Workspace" caption is drawn in
        # the 3D scene instead (see _build_scene_overlays).
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.workspace_combo = _UpwardComboBox()
        self.workspace_combo.setStyleSheet(COMBO_STYLE)
        self.workspace_combo.setIconSize(QSize(12, 12))
        for name in WORKSPACES:
            self.workspace_combo.addItem(
                self._workspace_color_icon(self._workspace_color(name)), name, name,
            )
        self.workspace_combo.currentIndexChanged.connect(self._on_workspace_combo_changed)
        layout.addWidget(self.workspace_combo)

        return bar

    # "tool overload" and "stock" aren't shown since there's no live
    # spindle-load data or stock model yet to color by. Linear/arc feed
    # moves aren't their own legend rows - a non-plunge feed/arc move
    # reads by its own active workspace color instead (see
    # ToolpathActor._segment_color), which the "Workspace" row below
    # shows. Plunge and Rapid are the two move types that keep a fixed
    # color regardless of workspace, matching AXIS's own backplot legend.
    _LEGEND_ITEMS = (
        ("Plunge", TOOLPATH_PLUNGE_COLOR, False),
        ("Rapid", TOOLPATH_RAPID_COLOR, True),
        ("Feed", TOOLPATH_FEED_COLOR, False),
        # The tool's live trace during the M6 and TLS routines. "Change"
        # (the tool change) keeps the legend as narrow as its other rows.
        ("Change", TOOLPATH_TOOL_CHANGE_COLOR, False),
        ("TLS", TOOLPATH_TLS_COLOR, False),
    )

    def _build_scene_overlays(self):
        """The move-type legend and the "Workspace" caption, drawn in the
        3D scene with no background (see _SceneOverlayText). Positioned
        by _place_scene_overlays from _layout_overlay_controls."""
        self._overlay = _SceneOverlayText(self, self.renderer)
        text_rgb = _hex_to_rgb_float(TEXT_COLOR)
        self._legend_rows = []
        for label_text, color, dashed in self._LEGEND_ITEMS:
            swatch = self._overlay.make_swatch(_hex_to_rgb_float(color), dashed)
            label = self._overlay.make_text(label_text, text_rgb)
            self._legend_rows.append((swatch, label))
        self._workspace_caption = self._overlay.make_text(
            "Workspace", text_rgb, bold=True, right_align=True,
        )

    def _place_scene_overlays(self):
        overlay = getattr(self, "_overlay", None)
        if overlay is None:
            return
        # Directly under the navigation panel (Orbit/Pan/Zoom/Fit/Reset),
        # left-aligned with it - reads as following on from Reset.
        left = self.left_center_panel.x() + 8
        top = self.left_center_panel.y() + self.left_center_panel.height() + 6
        for i, (swatch, label) in enumerate(self._legend_rows):
            y = top + overlay.row_height * (i + 0.5)
            overlay.place_swatch(swatch, left, y)
            overlay.place_text(label, left + _SceneOverlayText.SWATCH_W + 6, y)

        # Right-aligned just left of the workspace combo, same row.
        combo = self.bottom_right_panel
        overlay.place_text(
            self._workspace_caption,
            combo.x() - 8,
            combo.y() + combo.height() / 2.0,
        )

    def _set_legend_visible(self, visible):
        for (swatch_actor, _points, _segments), label in self._legend_rows:
            swatch_actor.SetVisibility(visible)
            label.SetVisibility(visible)

    def _on_workspace_combo_changed(self, index):
        if self._applying_workspace:
            return
        workspace = self.workspace_combo.itemData(index)
        if not workspace:
            return

        # The grid and toolpath follow once the bridge reports the new
        # workspace's real offset (coordinatesChanged/workspaceChanged).
        if self.bridge is not None:
            self.bridge.set_workspace(workspace)

    def _on_bridge_workspace(self, workspace):
        index = self.workspace_combo.findData(workspace)
        if index < 0:
            return
        if workspace != self._active_workspace:
            self._active_workspace = workspace
            self._apply_work_offsets()
            if self._has_loaded_program and workspace != self._parsed_workspace:
                # Deferred so the bridge's poll (and the combo update
                # below) finish before the parse briefly blocks the UI.
                QTimer.singleShot(0, self._reparse_for_workspace)
        self._applying_workspace = True
        self.workspace_combo.setCurrentIndex(index)
        self._applying_workspace = False
        self._g5x_row_label.setText(f"{workspace}:")
        self._rebuild_workspace_marker()

    def _set_grid_xy_offset(self, x, y, z):
        """Re-align the XY grid and the origin gizmo on (x, y, z) in
        machine/world coordinates - called whenever the active work
        offset changes. The grid keeps covering the machine's travel, but
        its lines, numbers and bright origin lines are rebuilt around the
        work zero (see _build_grid_actor's origin), so "0" always sits on
        the active workspace's origin and the numbers read work
        coordinates, the way AXIS's grid follows the G5x origin."""
        if (x, y, z) == self._grid_xy_offset:
            return
        self._grid_xy_offset = (x, y, z)

        transform = vtk.vtkTransform()
        transform.Translate(x, y, z)
        self.origin_gizmo_actor.SetUserTransform(transform)
        self._build_scene_grids()
        # Grid zones, and the hatch of full-height zones, lie on the grid,
        # which just moved.
        store = getattr(self, "_zone_store", None)
        if store is not None and any(z.footprint_only or z.z_top is None for z in store.settings.zones):
            self._rebuild_zone_actors()
        self._request_render()

    def _build_top_center_panel(self):
        bar = QFrame(self)
        bar.setObjectName("topCenterViewportPanel")
        _buttons_only(bar)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)
        self._view_buttons = {}
        view_buttons = []
        view_tooltips = {
            "Top": "Top-down orthographic view",
            "Front": "Front orthographic view",
            "Side": "Side orthographic view",
            "Perspective": "Perspective 3D view",
        }
        desktop = interface_config.is_desktop()
        for name in ["Top", "Front", "Side", "Perspective"]:
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setFixedWidth(84)
            btn.setToolTip(view_tooltips[name])
            if desktop:
                _icon_only(btn, f"view_{name.lower()}.svg", f"{name}: {view_tooltips[name]}")
            if name == "Perspective":
                btn.setStyleSheet(TOGGLE_STYLE + "QPushButton { border-radius: 1px; border-top-right-radius: 4px; border-bottom-right-radius: 4px; }")
            elif name == "Top":
                btn.setStyleSheet(TOGGLE_STYLE + "QPushButton { border-radius: 1px; border-top-left-radius: 4px; border-bottom-left-radius: 4px; }")
            btn.clicked.connect(lambda checked, n=name: self.set_camera_view(n))
            self.view_group.addButton(btn)
            layout.addWidget(btn)
            view_buttons.append(btn)
            self._view_buttons[name] = btn
            if name == "Perspective":
                btn.setChecked(True)
                # A double tap frames the whole machine (eventFilter).
                btn.installEventFilter(self)
                btn.setToolTip(view_tooltips[name] + "; double tap: the whole machine")

        self._apply_segmented_row_style(view_buttons)
        _use_small_text(view_buttons)

        return bar

    def _apply_segmented_row_style(self, buttons):
        for i, btn in enumerate(buttons):
            if i == 0 or i == len(buttons) - 1:
                continue
            btn.setStyleSheet(
                TOGGLE_STYLE
                + "QPushButton { border-radius: 0px; }"
                + "QPushButton:checked { border-radius: 0px; }"
                + "QPushButton:hover { border-radius: 0px; }"
            )

    def _apply_segmented_column_style(self, buttons):
        for i, btn in enumerate(buttons):
            if i == 0 or i == len(buttons) - 1:
                continue
            btn.setStyleSheet(
                TOGGLE_STYLE
                + "QPushButton { border-radius: 0px; }"
                + "QPushButton:checked { border-radius: 0px; }"
                + "QPushButton:hover { border-radius: 0px; }"
            )

    def _build_top_right_panel(self):
        bar = QFrame(self)
        bar.setObjectName("topRightViewportPanel")
        _buttons_only(bar)

        # No vertical padding and 32px-high buttons - the same height as
        # the Top/Front/Side/Perspective bar, so the two panels line up.
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.clear_jog_trace_btn = QToolButton()
        self.clear_jog_trace_btn.setStyleSheet(TOGGLE_STYLE.replace("QPushButton", "QToolButton"))
        self.clear_jog_trace_btn.setText(" Clear")
        self.clear_jog_trace_btn.setIcon(_icon("clear_trace.svg"))
        self.clear_jog_trace_btn.setIconSize(QSize(16, 16))
        self.clear_jog_trace_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        # As wide as the text needs (after the style's padding).
        self.clear_jog_trace_btn.setFixedHeight(32)
        self.clear_jog_trace_btn.setFixedWidth(max(60, self.clear_jog_trace_btn.sizeHint().width()))
        self.clear_jog_trace_btn.setToolTip("Clear the tool's trace (jogs, tool changes, TLS)")
        self.clear_jog_trace_btn.clicked.connect(self.clear_jog_trace)
        layout.addWidget(self.clear_jog_trace_btn)

        self.view_menu_btn = QPushButton("View ▾")
        self.view_menu_btn.setStyleSheet(TOGGLE_STYLE)
        self.view_menu_btn.setFixedSize(72, 32)
        self.view_menu_btn.setToolTip("Toggle scene element visibility")

        menu = QMenu(self.view_menu_btn)
        menu.setStyleSheet(MENU_STYLE)

        # Loaded here but only connected to their handlers - not applied to
        # the checkbox state yet. The scene actors these toggles control
        # (grid, gizmo, spindle, ...) don't exist until later in __init__,
        # so setChecked() here must NOT fire the toggled handlers; the
        # saved defaults are applied for real afterward, once the scene is
        # built - see _apply_initial_view_defaults().
        self._view_defaults = {**load_viewport_visibility(), **load_viewport_globals()}

        self.view_grid_action = menu.addAction("Show Grid")
        self.view_grid_action.setCheckable(True)
        self.view_grid_action.setChecked(self._view_defaults["grid"])
        self.view_grid_action.toggled.connect(self.toggle_grid)

        # 1-unit subdivision of the XY grid (see _build_fine_grid_actor).
        self.view_fine_grid_action = menu.addAction("Show Fine Grid (1)")
        self.view_fine_grid_action.setCheckable(True)
        self.view_fine_grid_action.setChecked(self._view_defaults["fine_grid"])
        self.view_fine_grid_action.toggled.connect(self.toggle_grid)

        self.view_grid_numbers_action = menu.addAction("Show Grid Numbers")
        self.view_grid_numbers_action.setCheckable(True)
        self.view_grid_numbers_action.setChecked(self._view_defaults["grid_numbers"])
        self.view_grid_numbers_action.toggled.connect(self.toggle_grid_numbers)

        self.view_gizmo_action = menu.addAction("Show Gizmo")
        self.view_gizmo_action.setCheckable(True)
        self.view_gizmo_action.setChecked(self._view_defaults["gizmo"])
        self.view_gizmo_action.toggled.connect(self.toggle_gizmo)

        self.view_gizmo_crosshair_action = menu.addAction("Crosshair Gizmo")
        self.view_gizmo_crosshair_action.setCheckable(True)
        self.view_gizmo_crosshair_action.setChecked(self._view_defaults["gizmo_crosshair"])
        self.view_gizmo_crosshair_action.toggled.connect(
            lambda checked: self.set_gizmo_style("crosshair" if checked else "axes")
        )

        self.view_tool_action = menu.addAction("Show Tool")
        self.view_tool_action.setCheckable(True)
        self.view_tool_action.setChecked(self._view_defaults["tool"])
        self.view_tool_action.toggled.connect(self.toggle_tool)

        self.view_toolpath_action = menu.addAction("Show Toolpath")
        self.view_toolpath_action.setCheckable(True)
        self.view_toolpath_action.setChecked(self._view_defaults["toolpath"])
        self.view_toolpath_action.toggled.connect(self.toggle_toolpath)

        menu.addSeparator()

        self.view_view_panel_action = menu.addAction("Show View Panel")
        self.view_view_panel_action.setCheckable(True)
        self.view_view_panel_action.setChecked(self._view_defaults["view_panel"])
        self.view_view_panel_action.toggled.connect(self.toggle_view_panel)

        self.view_navigation_panel_action = menu.addAction("Show Navigation Panel")
        self.view_navigation_panel_action.setCheckable(True)
        self.view_navigation_panel_action.setChecked(self._view_defaults["navigation_panel"])
        self.view_navigation_panel_action.toggled.connect(self.toggle_navigation_panel)

        self.view_coordinates_action = menu.addAction("Show Coordinates")
        self.view_coordinates_action.setCheckable(True)
        self.view_coordinates_action.setChecked(self._view_defaults["coordinates"])
        self.view_coordinates_action.toggled.connect(self.toggle_coordinates)

        self.view_legend_action = menu.addAction("Show Legend")
        self.view_legend_action.setCheckable(True)
        self.view_legend_action.setChecked(self._view_defaults["legend"])
        self.view_legend_action.toggled.connect(self.toggle_legend)

        self.view_machine_bounds_action = menu.addAction("Show Machine Bounds")
        self.view_machine_bounds_action.setCheckable(True)
        self.view_machine_bounds_action.setChecked(self._view_defaults["machine_bounds"])
        self.view_machine_bounds_action.toggled.connect(self.toggle_machine_bounds)

        self.view_zones_action = menu.addAction("Show Zones")
        self.view_zones_action.setCheckable(True)
        self.view_zones_action.setChecked(self._view_defaults["zones"])
        self.view_zones_action.toggled.connect(self.toggle_zones)

        self.view_tool_slots_action = menu.addAction("Show Tool Slots")
        self.view_tool_slots_action.setCheckable(True)
        self.view_tool_slots_action.setChecked(self._view_defaults["tool_slots"])
        self.view_tool_slots_action.toggled.connect(self.toggle_tool_slots)

        self.view_path_dimensions_action = menu.addAction("Show Path Dimensions")
        self.view_path_dimensions_action.setCheckable(True)
        self.view_path_dimensions_action.setChecked(self._view_defaults["path_dimensions"])
        self.view_path_dimensions_action.toggled.connect(self.toggle_path_dimensions)

        self.view_menu = menu
        # Not setMenu(): Qt's default popup position for a button-owned
        # menu grows to the right of the button, which overflows off the
        # window edge here since this button sits in the viewport's
        # top-right corner. Popping it up manually lets the menu be
        # positioned flush with the button's right edge instead, growing
        # left into the window.
        self.view_menu_btn.clicked.connect(self._show_view_menu)
        layout.addWidget(self.view_menu_btn)

        self.fullscreen_btn = QToolButton()
        self.fullscreen_btn.setCheckable(True)
        self.fullscreen_btn.setFixedSize(32, 32)
        self.fullscreen_btn.setStyleSheet(TOGGLE_STYLE.replace("QPushButton", "QToolButton"))
        self.fullscreen_btn.setIcon(_icon("fullscreen.svg"))
        self.fullscreen_btn.setIconSize(QSize(16, 16))
        self.fullscreen_btn.setToolTip("Fullscreen the viewport")
        self.fullscreen_btn.clicked.connect(self._toggle_fullscreen)
        layout.addWidget(self.fullscreen_btn)
        return bar

    def _show_view_menu(self):
        # Anchor the menu's top-right corner to the button's bottom-right
        # corner, so it grows leftward into the window instead of Qt's
        # default rightward growth (which overflows past the window edge
        # for a button already at the top-right corner).
        button_rect = self.view_menu_btn.rect()
        bottom_right = self.view_menu_btn.mapToGlobal(button_rect.bottomRight())
        menu_width = self.view_menu.sizeHint().width()
        self.view_menu.exec(bottom_right - QPoint(menu_width, 0))

    def _build_left_center_panel(self):
        bar = QFrame(self)
        bar.setObjectName("leftCenterViewportPanel")
        _buttons_only(bar)

        layout = QVBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self._nav_buttons = {}
        nav_buttons = []
        nav_tooltips = {
            "Orbit": "Orbit the camera around the scene",
            "Pan": "Pan the camera",
            "Zoom": "Zoom the camera",
        }
        desktop = interface_config.is_desktop()
        for name in ["Orbit", "Pan", "Zoom"]:
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setFixedWidth(self.BTN_SQUARE_SIZE)
            btn.setFixedHeight(self.BTN_SQUARE_SIZE - 10)
            btn.setToolTip(nav_tooltips[name])
            if desktop:
                _icon_only(btn, f"{name.lower()}.svg", f"{name}: {nav_tooltips[name]}")
            if name == "Orbit":
                btn.setStyleSheet(TOGGLE_STYLE + "QPushButton { border-radius: 1px; border-top-right-radius: 4px; border-top-left-radius: 4px; }")
            elif name == "Zoom":
                btn.setStyleSheet(TOGGLE_STYLE + "QPushButton { border-radius: 1px; border-bottom-right-radius: 4px; border-bottom-left-radius: 4px; }")
            btn.clicked.connect(lambda checked, n=name: self.set_nav_mode(n))
            self.nav_group.addButton(btn)
            layout.addWidget(btn)
            nav_buttons.append(btn)
            self._nav_buttons[name] = btn
            if name == "Orbit":
                btn.setChecked(True)

        self._apply_segmented_column_style(nav_buttons)

        # No Fit / Reset buttons: a view button (Top... Perspective) frames
        # the program, and a double tap on Perspective the whole machine
        # (fit_machine). The radial menu keeps its Fit (fit_view).
        _use_small_text(nav_buttons)
        return bar

    def _build_bottom_center_panel(self):
        bar = QFrame(self)
        bar.setObjectName("bottomCenterViewportPanel")
        bar.setStyleSheet(
            "QFrame#bottomCenterViewportPanel {"
            f"{PANEL_STYLE} border: 1px solid {BORDER}; border-radius: 10px;"
            "}"
        )
        bar.setFixedWidth(435)

        btn_w = self.BTN_SQUARE_SIZE
        btn_h = self.BTN_SQUARE_SIZE
        small_btn_size = int(btn_h * 0.6)
        icon_size = QSize(int(btn_h * 0.4), int(btn_h * 0.4))
        small_icon_size = QSize(int(small_btn_size * 0.5), int(small_btn_size * 0.5))

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)

        # Desktop: Play / Pause / Stop with the label beside the icon, in a
        # lower bar (a mouse needs no 60 px target).
        beside = interface_config.is_desktop()
        if beside:
            btn_h = self._DESKTOP_PLAY_HEIGHT
            small_btn_size = int(btn_h * 0.75)
            icon_size = QSize(20, 20)
            small_icon_size = QSize(int(small_btn_size * 0.5), int(small_btn_size * 0.5))
            bar.setFixedWidth(self._DESKTOP_PLAY_BAR_WIDTH)

        def _tool_button(text, icon_name, style, tooltip, width=btn_w, height=btn_h, icon_px=icon_size):
            btn = QToolButton()
            btn.setText(text)
            if not text:
                btn.setToolButtonStyle(Qt.ToolButtonIconOnly)
            elif beside:
                btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                width = self._DESKTOP_PLAY_BUTTON_WIDTH
            else:
                btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            btn.setFixedWidth(width)
            btn.setFixedHeight(height)
            btn.setStyleSheet(style.replace("QPushButton", "QToolButton"))
            btn.setIcon(_icon(icon_name))
            btn.setIconSize(icon_px)
            btn.setToolTip(tooltip)
            return btn

        play_btn = _tool_button("Play", "play.svg", PLAY_BUTTON_STYLE, "Play the toolpath simulation")
        play_btn.clicked.connect(self.play)
        layout.addWidget(play_btn)
        self.play_btn = hal_tag(play_btn, "play")

        pause_btn = _tool_button("Pause", "pause.svg", PAUSE_BUTTON_STYLE, "Pause the toolpath simulation")
        pause_btn.clicked.connect(self.pause)
        pause_btn.setEnabled(False)
        layout.addWidget(pause_btn)
        self.pause_btn = hal_tag(pause_btn, "pause")

        stop_btn = _tool_button("Stop", "stop.svg", STOP_BUTTON_STYLE, "Stop and reset the simulation")
        stop_btn.clicked.connect(self.stop)
        layout.addWidget(stop_btn)
        self.stop_btn = hal_tag(stop_btn, "stop")

        self.line_counter_label = QLabel("No file loaded")
        self.line_counter_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 500; padding: 0px 3px;"
        )
        self.line_counter_label.setToolTip("No file loaded")
        layout.addWidget(self.line_counter_label)

        load_btn = _tool_button(
            "", "folder.svg", TOGGLE_STYLE, "Load a G-Code file",
            width=btn_h if beside else btn_w, height=btn_h, icon_px=icon_size,
        )
        load_btn.clicked.connect(self._pick_and_load_gcode)
        layout.addWidget(load_btn)

        layout.addSpacing(12)

        close_btn = _tool_button(
            "", "close.svg", CLOSE_BUTTON_STYLE, "Close G-Code and clear the 3D view",
            width=small_btn_size, height=small_btn_size, icon_px=small_icon_size,
        )
        close_btn.clicked.connect(self._close_gcode)
        layout.addWidget(close_btn)

        return bar

    # Auto-hides after this long - long enough to read a short sentence,
    # short enough not to linger over the viewport once acknowledged.
    _WARNING_DURATION_MS = 5000

    def _build_warning_banner(self):
        # Sits directly above the Play/Pause/Stop bar (see
        # _layout_overlay_controls) and starts hidden - only shown on
        # demand via show_warning().
        bar = QFrame(self)
        bar.setObjectName("warningViewportBanner")
        # WA_TranslucentBackground is unreliable over this widget's
        # sibling QVTKRenderWindowInteractor (a native OpenGL child, not a
        # normal Qt-painted one) - it made the whole banner disappear
        # instead of blending, so true alpha compositing is skipped in
        # favor of just a visibly muted (not fully saturated) solid red.
        rapid_rgb = _hex_to_rgb(STOP_RED)
        bar.setStyleSheet(
            "QFrame#warningViewportBanner {"
            f"background-color: rgba({rapid_rgb[0]}, {rapid_rgb[1]}, {rapid_rgb[2]}, 230); "
            f"border: 2px solid {STOP_RED_HOVER}; border-radius: 10px;"
            "}"
        )
        bar.setVisible(False)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 12, 20, 12)

        self._warning_label = QLabel("")
        self._warning_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 600; font-size: 14px; background: transparent;"
        )
        layout.addWidget(self._warning_label)

        self._warning_timer = QTimer(self)
        self._warning_timer.setSingleShot(True)
        self._warning_timer.timeout.connect(lambda: bar.setVisible(False))

        return bar

    def show_warning(self, message, duration_ms=_WARNING_DURATION_MS):
        """Flashes `message` in a red banner above the Play/Pause/Stop bar
        for `duration_ms`, then auto-hides - e.g. "Reset blocked" when
        fixedside.py's Reset button is clicked without E-Stop engaged."""
        self._warning_label.setText(message)
        self.warning_banner.setVisible(True)
        self.warning_banner.adjustSize()
        self._layout_overlay_controls()
        self.warning_banner.raise_()
        self._warning_timer.start(duration_ms)

    def _build_job_progress_panel(self):
        # Sits directly above the Play/Pause/Stop bar (same spot
        # warning_banner uses - see _layout_overlay_controls), hidden
        # until a program is actually loaded/running (see
        # _update_job_progress, called from _update_playback_controls).
        bar = QFrame(self)
        bar.setObjectName("jobProgressViewportPanel")
        bar.setStyleSheet(
            f"QFrame#jobProgressViewportPanel {{ {PANEL_STYLE} border: 1px solid {BORDER}; }}"
        )
        bar.setVisible(False)
        # Width follows the Play / Pause bar (_layout_overlay_controls).
        bar.setFixedWidth(435)

        layout = QVBoxLayout(bar)
        layout.setContentsMargins(10, 6, 10, 0)
        layout.setSpacing(6)

        # Title and progress bar share one row, the bar taking the rest
        # of the width.
        header_row = QHBoxLayout()
        header_row.setSpacing(10)

        title = QLabel("Job Progress")
        title.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 700; font-size: 13px; background: transparent;"
        )
        header_row.addWidget(title)

        self._job_progress_bar = QProgressBar()
        self._job_progress_bar.setRange(0, 100)
        self._job_progress_bar.setTextVisible(False)
        self._job_progress_bar.setFixedHeight(4)
        self._job_progress_bar.setStyleSheet(
            "QProgressBar {"
            f"background-color: {BORDER}; border: none; border-radius: 3px;"
            "}"
            "QProgressBar::chunk {"
            f"background-color: {ACCENT}; border-radius: 3px;"
            "}"
        )
        header_row.addWidget(self._job_progress_bar, 1, Qt.AlignVCenter)

        layout.addLayout(header_row)

        footer_row = QHBoxLayout()

        # Three columns: percent left, time centered, lines right - the
        # outer two share the slack equally so the time stays centered.
        # Labels are transparent so the panel shows through behind them.
        caption_style = (
            f"color: {TEXT_COLOR}; font-weight: 700; font-size: 12px; background: transparent;"
        )
        value_style = (
            f"color: {TEXT_COLOR}; font-weight: 500; font-size: 14px; background: transparent;"
        )

        self._job_percent_label = QLabel("0%")
        self._job_percent_label.setStyleSheet(value_style)
        self._job_percent_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        footer_row.addWidget(self._job_percent_label, 1)

        # Estimated time left / whole job, at the current overrides - see
        # _estimate_point_times.
        time_col = QHBoxLayout()
        time_col.setContentsMargins(0, 0, 0, 0)
        time_col.setSpacing(6)
        time_caption = QLabel("Time left")
        time_caption.setStyleSheet(caption_style)
        time_caption.setAlignment(Qt.AlignVCenter)
        time_col.addWidget(time_caption)
        self._job_time_label = QLabel("--:-- / --:--")
        self._job_time_label.setStyleSheet(value_style)
        self._job_time_label.setAlignment(Qt.AlignVCenter)
        self._job_time_label.setToolTip(
            "Estimated remaining / total job time from the program's feed rates "
            "and the machine's max velocity, at the current overrides. "
            "Acceleration, dwells and tool changes are not included."
        )
        time_col.addWidget(self._job_time_label)
        footer_row.addLayout(time_col)

        lines_col = QHBoxLayout()
        lines_col.setContentsMargins(0, 0, 0, 0)
        lines_col.setSpacing(6)
        lines_col.addStretch(1)
        lines_caption = QLabel("Lines")
        lines_caption.setStyleSheet(caption_style)
        lines_caption.setAlignment(Qt.AlignVCenter)
        lines_col.addWidget(lines_caption)
        self._job_lines_label = QLabel("0 / 0")
        self._job_lines_label.setStyleSheet(value_style)
        self._job_lines_label.setAlignment(Qt.AlignVCenter)
        lines_col.addWidget(self._job_lines_label)
        footer_row.addLayout(lines_col, 1)

        layout.addLayout(footer_row)

        return bar

    def _update_job_progress(self):
        """Keeps the Job Progress card in sync with current playback
        state - called from _update_playback_controls() alongside the
        existing line_counter_label update, so the two never disagree."""
        has_toolpath = len(self.toolpath) > 1
        real_active = self._real_run_started and not self._real_run_paused
        running = self.timer.isActive() or real_active
        paused = self._real_run_paused or (not running and self.segment > 0 and has_toolpath)

        # No job loaded, or a stopped/reset one (segment back at 0) - the
        # card has nothing meaningful to show, so it stays hidden rather
        # than showing a permanent "0% / Stopped" card over the viewport.
        show = has_toolpath and (running or paused)
        self.job_progress_panel.setVisible(show)
        if not show:
            return

        total = len(self.toolpath)
        current = min(self.segment + 1, total)
        percent = round(100 * current / total) if total else 0

        self._job_progress_bar.setValue(percent)
        self._job_percent_label.setText(f"{percent}%")
        # Program lines, as the G-code view numbers them (the line it
        # highlights / the file's length) - not path points, which count
        # every piece of an arc (drill1.ngc: 1682 lines, 54508 points).
        line = self.line_numbers[min(self.segment, len(self.line_numbers) - 1)] if self.line_numbers else 0
        line_total = getattr(self, "_source_line_count", 0) or max(self.line_numbers, default=0)
        self._job_lines_label.setText(f"{line} / {line_total}")

        times = self._point_times
        if len(times) == total and times[-1] > 0:
            remaining = times[-1] - times[min(self.segment, total - 1)]
            self._job_time_label.setText(
                f"~{_format_duration(remaining)} / {_format_duration(times[-1])}"
            )
        else:
            self._job_time_label.setText("--:-- / --:--")

        self.job_progress_panel.adjustSize()
        self._layout_overlay_controls()

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.MouseButtonDblClick
                and watched is getattr(self, "_view_buttons", {}).get("Perspective")):
            # Taken here: let through, its release would click Perspective
            # again and frame the program over the machine.
            self.fit_machine()
            return True
        # QVTKRenderWindowInteractor routes key events into VTK's own
        # interactor loop, so a plain keyPressEvent override on this widget
        # never sees "M" while the mouse is over the render area - catching
        # it here, before VTK gets it, is what makes the shortcut work.
        if watched is self.vtk_widget and event.type() == QEvent.MouseButtonPress:
            self.style.touch = press_is_touch(event)
            if event.button() == Qt.LeftButton:
                self._tap_start = (event.position(), event.timestamp())
        if (
            watched is self.vtk_widget
            and event.type() == QEvent.MouseButtonRelease
            and event.button() == Qt.LeftButton
        ):
            self._on_tap_release(event)
        if (
            watched is self.vtk_widget
            and event.type() == QEvent.MouseButtonDblClick
            and event.button() == Qt.LeftButton
        ):
            self._on_double_tap(event)
        if (
            watched is self.vtk_widget
            and event.type() == QEvent.KeyPress
            and event.key() == Qt.Key_M
            and not event.isAutoRepeat()
        ):
            self.radial_menu.reload_config()
            self.radial_menu.popup_at(QCursor.pos())
            return True
        return super().eventFilter(watched, event)

    # A tap, not an orbit: released close to where it was pressed, quickly.
    _TAP_MAX_MOVE = 8         # logical px
    _TAP_MAX_MS = 600
    # How close to a path segment a tap must land to pick its line.
    _PICK_RADIUS = 14         # logical px

    def _on_tap_release(self, event):
        start = getattr(self, "_tap_start", None)
        self._tap_start = None
        if start is None:
            return
        pos, pressed_at = start
        moved = (event.position() - pos).manhattanLength()
        if moved > self._TAP_MAX_MOVE or event.timestamp() - pressed_at > self._TAP_MAX_MS:
            return
        line = self.line_at(event.position().x(), event.position().y())
        if line:
            self.lineSelected.emit(line)

    def _on_double_tap(self, event):
        """Double tap on a move: Start from line at its line. The line is
        selected and armed (startFromLineRequested: the Program page checks
        its button), then the review opens as if Play were pressed. After
        the event: the dialog's own event loop must not run inside VTK's
        mouse handling."""
        line = self.line_at(event.position().x(), event.position().y())
        if not line:
            return
        self._tap_start = None
        self.lineSelected.emit(line)
        self.startFromLineRequested.emit(line)
        QTimer.singleShot(0, self._review_armed_line)

    def _review_armed_line(self):
        # The double tap's second press started a drag whose release will
        # go to the popup: end it now, or the view keeps orbiting after.
        self.style.cancel_drag()
        if self._start_from_line and not self._is_program_running():
            self.play()

    def line_at(self, x, y):
        """The program line whose move passes nearest the widget point
        (x, y) (logical px, top-left origin), within _PICK_RADIUS; 0 if
        none. Not while a program runs: the Program page follows it."""
        if not self._has_loaded_program or self._is_program_running() or len(self.toolpath) < 2:
            return 0
        width, height = self.renderer.GetSize()
        if width <= 0 or height <= 0:
            return 0
        ratio = self.vtk_widget.devicePixelRatioF()
        origin_x, origin_y = self.renderer.GetOrigin()
        window_height = self.renderer.GetRenderWindow().GetSize()[1]
        # Display coordinates of the tap (device px, bottom-left origin)
        # inside this renderer.
        px = x * ratio - origin_x
        py = (window_height - y * ratio) - origin_y

        camera = self.renderer.GetActiveCamera()
        matrix = camera.GetCompositeProjectionTransformMatrix(width / height, -1.0, 1.0)
        m = np.array([[matrix.GetElement(r, c) for c in range(4)] for r in range(4)])
        pts = np.asarray(self.toolpath, dtype=float)
        clip = np.c_[pts, np.ones(len(pts))] @ m.T
        w = clip[:, 3]
        visible = w > 1e-9
        safe_w = np.where(visible, w, 1.0)
        sx = (clip[:, 0] / safe_w + 1.0) * 0.5 * width
        sy = (clip[:, 1] / safe_w + 1.0) * 0.5 * height

        # Distance from the tap to every segment (point i -> i+1).
        ax, ay, bx, by = sx[:-1], sy[:-1], sx[1:], sy[1:]
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        t = np.clip(((px - ax) * dx + (py - ay) * dy) / np.where(length2 > 0, length2, 1.0), 0.0, 1.0)
        dist = np.hypot(ax + t * dx - px, ay + t * dy - py)
        dist[~(visible[:-1] & visible[1:])] = np.inf
        if self._hidden_tools:  # a hidden tool's moves can't be picked
            for i, tool in enumerate(self._segment_tools):
                if tool in self._hidden_tools:
                    dist[i] = np.inf
        segment = int(np.argmin(dist))
        if not np.isfinite(dist[segment]) or dist[segment] > self._PICK_RADIUS * ratio:
            return 0
        return int(self.line_numbers[segment + 1])

    def _on_radial_action(self, action_id):
        _label, _icon, handler = ACTIONS.get(action_id, ACTIONS["none"])
        if handler is None:
            return
        if isinstance(handler, str):
            method = getattr(self, handler, None)
            if callable(method):
                method()
        elif callable(handler):
            handler(self)

    def _pick_and_load_gcode(self):
        path = FileBrowserDialog.get_open_path(self)
        if path is not None:
            self.gcodeLoadRequested.emit(str(path))

    def _close_gcode(self):
        self.close_gcode()
        self.gcodeCloseRequested.emit()

    def close_gcode(self):
        self.timer.stop()
        self._preview_paused = False
        self.renderer.RemoveActor(self.path_actor.actor)

        # A single-point toolpath keeps self.toolpath non-empty (code
        # elsewhere indexes toolpath[0] and takes min/max over it) while
        # drawing nothing, so the 3D view reads as cleared.
        self.loaded_file_name = None
        self.loaded_file_path = None
        self.toolpath = [(0.0, 0.0, 0.0)]
        self._program_points = list(self.toolpath)
        self.line_numbers = [0]
        self.move_types = ["feed"]
        self.workspaces = ["G54"]
        self.feed_rates = [0.0]
        self._motion_ends, self._point_motion = [0], [0]
        self._source_line_count = 0
        self._rebuild_time_estimate()
        self.path_actor = _build_toolpath_actor(self.toolpath, self.move_types, self.workspaces)
        # Segment numbers belong to the old path.
        self._travel_segments = set()
        self._zone_segments = set()
        self.renderer.AddActor(self.path_actor.actor)
        self._has_loaded_program = False
        self._check_zones()
        self._rebuild_path_dimensions()
        self.spindle_actor.SetVisibility(False)
        self.clear_jog_trace()
        self.progress_edge_actor.SetVisibility(False)
        self._selected_line = 0
        self._update_selected_line_actor()
        self._hidden_tools = set()
        self._update_program_tools()

        self.segment = 0
        self._motion_id_baseline = None
        self._segment_upper_bound = 0
        self._request_render()
        self._update_playback_controls()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_overlay_controls()
        self._size_gizmo()

    def _size_gizmo(self):
        """The orientation gizmo GIZMO_PX square in the bottom-left
        corner, as a fraction of the 3D view's size now (VTK places it
        in fractions; at most the whole view)."""
        gizmo = getattr(self, "orientation_widget", None)
        view = getattr(self, "vtk_widget", None)
        if gizmo is None or view is None or view.width() < 1 or view.height() < 1:
            return
        gizmo.SetViewport(0.0, 0.0, min(1.0, self.GIZMO_PX / view.width()),
                          min(1.0, self.GIZMO_PX / view.height()))

    def _layout_overlay_controls(self):
        margin = 1
        center_gap_top = 1
        center_gap_bottom = 1
        panel_gap = 12

        self.top_center_panel.adjustSize()
        self.top_right_panel.adjustSize()
        self.left_center_panel.adjustSize()
        self.bottom_center_panel.adjustSize()
        self.top_left_panel.adjustSize()
        self.bottom_right_panel.adjustSize()
        self.warning_banner.adjustSize()
        self.job_progress_panel.adjustSize()

        self.top_left_panel.move(margin, margin + center_gap_top)

        # Center top_center_panel when there's room, but never let it
        # start closer to top_left_panel (the coordinate table) than
        # panel_gap - the table grew a lot wider once it gained the
        # DTG/G54/G92/TLO rows, so plain centering could otherwise butt
        # the two panels together with no visible gap between them.
        top_center_w = self.top_center_panel.width()
        top_center_h = self.top_center_panel.height()
        min_left = self.top_left_panel.x() + self.top_left_panel.width() + panel_gap
        centered_left = (self.width() - top_center_w) // 2
        self.top_center_panel.move(max(margin, min_left, centered_left), margin + center_gap_top)

        for bar in (self.top_center_panel, self.top_right_panel, self.left_center_panel):
            bar.layout().activate()
            _clip_to_buttons(bar)
        top_right_w = self.top_right_panel.width()
        self.top_right_panel.move(self.width() - top_right_w - margin, margin + center_gap_top)

        left_center_h = self.left_center_panel.height()
        self.left_center_panel.move(margin, max(margin, (self.height() - left_center_h) // 2))

        bottom_center_w = self.bottom_center_panel.width()
        bottom_center_h = self.bottom_center_panel.height()
        self.bottom_center_panel.move(
            max(margin, (self.width() - bottom_center_w) // 2),
            self.height() - bottom_center_h - margin - center_gap_bottom,
        )

        # Directly above the Play/Pause/Stop bar, horizontally centered on
        # it - only actually visible while a job is running/paused (see
        # _update_job_progress), but kept positioned here regardless so
        # it's ready the instant it's shown.
        # As wide as that bar, so the two read as one block (never
        # narrower than its own three columns need).
        job_progress_w = max(bottom_center_w, self.job_progress_panel.minimumSizeHint().width())
        if self.job_progress_panel.width() != job_progress_w:
            self.job_progress_panel.setFixedWidth(job_progress_w)
        job_progress_h = self.job_progress_panel.height()
        self.job_progress_panel.move(
            max(margin, self.bottom_center_panel.x() + (bottom_center_w - job_progress_w) // 2),
            self.bottom_center_panel.y() - job_progress_h - 2,
        )

        # The warning banner stacks one slot further up whenever the Job
        # Progress card is also showing, so a Reset-blocked/Problems
        # warning during an active run doesn't just overlap it.
        warning_w = self.warning_banner.width()
        warning_h = self.warning_banner.height()
        above_y = (
            self.job_progress_panel.y() - warning_h - 6
            if self.job_progress_panel.isVisible()
            else self.bottom_center_panel.y() - warning_h - 6
        )
        self.warning_banner.move(
            max(margin, self.bottom_center_panel.x() + (bottom_center_w - warning_w) // 2),
            above_y,
        )

        bottom_right_w = self.bottom_right_panel.width()
        bottom_right_h = self.bottom_right_panel.height()
        self.bottom_right_panel.move(
            self.width() - bottom_right_w - margin,
            self.height() - bottom_right_h - margin - center_gap_bottom,
        )
        self._place_scene_overlays()
        self._place_tool_rack()

        for panel in (
            self.top_center_panel,
            self.top_right_panel,
            self.left_center_panel,
            self.bottom_center_panel,
            self.top_left_panel,
            self.bottom_right_panel,
            self.warning_banner,
            self.job_progress_panel,
            self.tool_rack,
        ):
            panel.raise_()

    def _place_tool_rack(self):
        # Right edge, vertically centered between the top-right buttons and
        # the workspace selector, showing as many slots as fit there.
        top = self.top_right_panel.y() + self.top_right_panel.height() + 8
        bottom = self.bottom_right_panel.y() - 8
        self.tool_rack.set_max_height(bottom - top)
        rack_h = self.tool_rack.sizeHint().height()
        self.tool_rack.resize(self.tool_rack.sizeHint())
        self.tool_rack.move(
            self.width() - self.tool_rack.width() - 1,
            top + max(0, (bottom - top - rack_h) // 2),
        )

    def set_tool_table(self, table):
        """Show `table` in the right-side tool rack (needs bind() first for
        the probe tool number and loading)."""
        self._tool_table = table
        self.tool_rack.set_slots_per_page(self._read_slots_per_page())
        table.changed.connect(self._refresh_tool_rack)
        self._refresh_tool_rack()

    def _read_slots_per_page(self):
        """[DISPLAY] TOOL_SLOTS_PER_PAGE: most tool slots a rack page shows."""
        raw = self.bridge.read_ini_value("DISPLAY", "TOOL_SLOTS_PER_PAGE")
        if raw is None:
            return DEFAULT_SLOTS_PER_PAGE
        try:
            count = int(raw)
            if count < 1:
                raise ValueError
            return count
        except ValueError:
            self.configProblem.emit(
                f"[DISPLAY] TOOL_SLOTS_PER_PAGE = {raw!r} must be a whole number of 1 or "
                f"more; using {DEFAULT_SLOTS_PER_PAGE}."
            )
            return DEFAULT_SLOTS_PER_PAGE

    def set_atc_settings(self, store):
        """Lay the rack out as the ATC rack's pockets (`store`: the shared
        AtcSettingsStore)."""
        self._atc_store = store
        connect_while(store.changed, self, lambda _settings: self._refresh_tool_rack())
        self._refresh_tool_rack()

    def _rack_pockets(self):
        store = getattr(self, "_atc_store", None)
        return store.settings.pockets if store is not None else 0

    def _refresh_tool_rack(self):
        if getattr(self, "_tool_table", None) is None:
            return
        tools = self._tool_table.tools()
        self.tool_rack.set_tools(tools, probe_tool_number(self.bridge), self._rack_pockets())
        # A tool moved to another pocket takes that slot's colour.
        self._update_program_tools()
        self._update_tool_rack_visibility()
        self._place_tool_rack()

    def toggle_tool_slots(self, checked):
        _ = checked
        self._update_tool_rack_visibility()

    def _update_tool_rack_visibility(self):
        table = getattr(self, "_tool_table", None)
        has_tools = table is not None and (bool(table.tools()) or self._rack_pockets() > 0)
        self.tool_rack.setVisible(has_tools and self.view_tool_slots_action.isChecked())

    def initialize(self):
        self.interactor.Initialize()
        self.orientation_widget.SetInteractor(self.interactor)
        self.orientation_widget.EnabledOn()
        self.orientation_widget.InteractiveOff()
        self._size_gizmo()  # laid out by now
        self.set_camera_view("Perspective")

    def bind(self, bridge):
        """Wire the on-canvas DRO overlay to a LinuxCNCBridge, and drive
        the tool marker from real machine position instead of only the
        loaded toolpath's preview/playback position."""
        self.bridge = bridge
        bridge.positionChanged.connect(self._on_bridge_position)
        bridge.coordinatesChanged.connect(self._on_bridge_coordinates)
        bridge.workspaceChanged.connect(self._on_bridge_workspace)
        bridge.homedChanged.connect(self._on_homed_changed)
        bridge.motionIdChanged.connect(self._on_motion_id_changed)
        bridge.axisLimitsChanged.connect(self._on_axis_limits_changed)
        bridge.toolChanged.connect(self._on_spindle_tool)
        bridge.homePositionChanged.connect(self._on_home_position_changed)
        bridge.maxVelocityChanged.connect(self._on_max_velocity_changed)
        bridge.feedChanged.connect(self._on_feed_changed)
        bridge.atcEvent.connect(self._on_atc_event)
        bridge.tlsEvent.connect(self._on_tls_event)
        bridge.interpIdleChanged.connect(self._on_interp_idle)
        bridge.resumeStarted.connect(self._on_resume_started)
        bridge.resumeCancelled.connect(self._on_resume_cancelled)

    def set_tool_library(self, store):
        """Draw the tool in the spindle with its bit and holder from `store`
        (the shared ToolLibraryStore)."""
        self._tool_library = store
        store.changed.connect(self._on_tool_library_changed)
        self._redraw_spindle_tool()

    def set_smooth_lines(self, on):
        """Anti-aliased lines or not (Settings > 3D View > Smooth lines)."""
        tool_mesh.set_smooth_lines(self.vtk_widget.GetRenderWindow(), on)
        self._request_render()

    def set_tool_transparency(self, percent):
        """How see-through the tool is (Settings > 3D View > Tools), 0 = solid."""
        self.spindle_actor.GetProperty().SetOpacity(tool_opacity(percent))
        self._request_render()

    def set_stock_transparency(self, percent):
        """How see-through a vise zone's stock is (Settings > 3D View), 0 = solid."""
        self._stock_opacity = stock_opacity(percent)
        self._rebuild_zone_actors()

    def set_show_tool_holder(self, shown):
        """Draw the holder above the bit, or the bit alone (Settings > 3D View > Tools)."""
        self._show_tool_holder = bool(shown)
        self._redraw_spindle_tool()

    def _on_spindle_tool(self, number, diameter, _zoffset):
        self.tool_rack.set_loaded(number)
        tool = (int(number), float(diameter))
        if tool != self._spindle_tool:
            self._spindle_tool = tool
            self._redraw_spindle_tool()

    def _on_tool_library_changed(self, _library):
        self._redraw_spindle_tool()

    def _redraw_spindle_tool(self):
        if self._tool_library is None:
            return
        number, diameter = self._spindle_tool
        # No tool (T0): the default bit, so the spindle never looks empty
        # of a reference point; LinuxCNC reports diameter 0 then.
        parts = tool_mesh.resolved_parts(self._tool_library.library, number,
                                         diameter if diameter > 0 else 2.0 * self.tool_radius,
                                         self._show_tool_holder)
        tool_mesh.set_tool_shape(self.spindle_actor, parts)
        self._request_render()

    def _on_max_velocity_changed(self, velocity, _limit):
        if velocity != self._max_velocity:
            self._max_velocity = velocity
            self._rebuild_time_estimate()

    def _on_feed_changed(self, _feed, override):
        if override != self._feed_override:
            self._feed_override = override
            self._rebuild_time_estimate()

    def _rebuild_time_estimate(self):
        """Re-time the loaded program - on load, and whenever max velocity
        or feed override changes (both emitted every bridge poll, so only
        on an actual change), so the remaining time follows the knobs."""
        self._point_times = _estimate_point_times(
            self.toolpath, self.move_types, self.feed_rates,
            self._max_velocity, self._feed_override,
        )
        if hasattr(self, "job_progress_panel"):
            self._update_job_progress()

    def _on_homed_changed(self, homed_x, homed_y, homed_z):
        self._homed = homed_x and homed_y and homed_z

    def _on_axis_limits_changed(self, limits):
        """Rebuilds the machine-bounds wireframe box AND resizes the XY/
        Front/Side grids to exactly span the same real envelope, once
        the bridge has read the ini's real [AXIS_X]/[AXIS_Y]/[AXIS_Z]
        MIN_LIMIT/MAX_LIMIT - everything built in __init__ before this
        ever fires (the inert placeholder box, the placeholder-sized
        grid) is never meant to be seen as final, so there's nothing to
        recolor/reuse, just replace outright. Missing an axis (malformed/
        absent ini section) leaves both showing whatever they last had
        for that axis rather than guessing.
        """
        if not all(axis in limits for axis in ("X", "Y", "Z")):
            return
        self._machine_limits = {axis: tuple(limits[axis]) for axis in ("X", "Y", "Z")}
        self._check_path_limits()
        self._rebuild_zone_actors()

        self.renderer.RemoveActor(self.machine_bounds_actor)
        self.renderer.RemoveActor(self.machine_bounds_corner_actor)
        self.machine_bounds_actor = _build_machine_bounds_actor(
            limits["X"], limits["Y"], limits["Z"], MACHINE_BOUNDS_COLOR
        )
        self.machine_bounds_corner_actor = _build_corner_tick_actor(
            limits["X"], limits["Y"], limits["Z"], MACHINE_BOUNDS_CORNER_COLOR,
        )
        self._has_real_axis_limits = True
        bounds_visible = self.view_machine_bounds_action.isChecked()
        self.machine_bounds_actor.SetVisibility(bounds_visible)
        self.machine_bounds_corner_actor.SetVisibility(bounds_visible)
        self.renderer.AddActor(self.machine_bounds_actor)
        self.renderer.AddActor(self.machine_bounds_corner_actor)

        # Grids span exactly the real travel, e.g. X 0..480 with home at a
        # corner - not a box centered on machine 0.
        self._x_range, self._y_range, self._z_range = (
            tuple(sorted(limits[axis])) for axis in ("X", "Y", "Z")
        )
        self.scene_width = self._x_range[1] - self._x_range[0]
        self.scene_depth = self._y_range[1] - self._y_range[0]
        self.z_grid_span = self._z_range[1] - self._z_range[0]
        self._build_scene_grids()
        self._rebuild_home_marker()
        self._rebuild_workspace_marker()

        self._request_render()

    def _on_home_position_changed(self, home):
        if not home:
            return
        self._home_position = (home.get("X", 0.0), home.get("Y", 0.0))
        self._rebuild_home_marker()
        self._request_render()

    def _rebuild_home_marker(self):
        # Sized from the machine envelope, so rebuilt when either the home
        # position or the axis limits arrive.
        for actor in self._home_marker_actors:
            self.renderer.RemoveActor(actor)
        self._home_marker_actors = []
        if self._home_position is None:
            return
        icon_px = round(22 * self.devicePixelRatioF())
        self._home_marker_actors = _build_home_marker_actors(
            *self._home_position, max(self.scene_width, self.scene_depth), icon_px
        )
        for actor in self._home_marker_actors:
            self.renderer.AddActor(actor)

    def _rebuild_workspace_marker(self):
        """Pin at the active workspace's origin (X, Y and Z, on the grid),
        in that workspace's color."""
        scene_size = max(self.scene_width, self.scene_depth)
        x, y, z = self._grid_xy_offset
        key = (self._active_workspace, x, y, z, scene_size)
        if key == self._workspace_marker_key:
            return
        self._workspace_marker_key = key

        for actor in self._workspace_marker_actors:
            self.renderer.RemoveActor(actor)
        font_px = round(13 * self.devicePixelRatioF())
        self._workspace_marker_actors = _build_workspace_marker_actors(
            self._active_workspace, x, y, z, scene_size,
            self._workspace_color(self._active_workspace), font_px,
        )
        for actor in self._workspace_marker_actors:
            self.renderer.AddActor(actor)
        self._request_render()

    def _append_jog_trace_point(self, x, y, z):
        self._trace_to(self._routines[-1] if self._routines else "jog", x, y, z)

    def _trace_to(self, key, x, y, z):
        """Add a point to trace `key`. A new piece of a trace starts where
        the last point (of any trace) was, so the trail stays continuous as
        its colour changes."""
        actor, poly, points = self._traces[key]
        if key != self._trace_open:
            start = self._trace_last if self._trace_last is not None else (x, y, z)
            points.InsertNextPoint(*start)  # no line to that trace's last piece
            points.Modified()
            self._trace_open = key
        self._append_trace_point(actor, poly, points, x, y, z)
        self._trace_last = (x, y, z)

    # The M6 / TLS routine starts or ends: the trace takes its colour.
    def _on_atc_event(self, event):
        self._routine_event("atc", event.op)

    def _on_tls_event(self, event):
        self._routine_event("tls", event.op)

    def _routine_event(self, kind, op):
        if op == "start":
            self._routines.append(kind)
        elif op == "end" and kind in self._routines:
            # The innermost of that kind (TLS ends inside M6).
            del self._routines[len(self._routines) - 1 - self._routines[::-1].index(kind)]

    def _on_interp_idle(self, idle):
        # A routine stopped by an abort or an error never sends its end.
        if idle:
            self._routines.clear()

    @staticmethod
    def _append_trace_point(actor, poly, trace_points, x, y, z):
        # Skip no-op updates (bridge re-emits the same position on things
        # like DRO refreshes) so the trace doesn't accumulate degenerate
        # zero-length segments between identical consecutive points.
        n = trace_points.GetNumberOfPoints()
        if n > 0:
            lx, ly, lz = trace_points.GetPoint(n - 1)
            if lx == x and ly == y and lz == z:
                return

        trace_points.InsertNextPoint(x, y, z)
        trace_points.Modified()
        n = trace_points.GetNumberOfPoints()
        if n >= 2:
            line = vtk.vtkLine()
            line.GetPointIds().SetId(0, n - 2)
            line.GetPointIds().SetId(1, n - 1)
            poly.GetLines().InsertNextCell(line)
            poly.GetLines().Modified()
            poly.Modified()
            # vtkOpenGLPolyDataMapper can keep rendering a stale cached
            # VBO after the input vtkPoints/vtkCellArray are mutated in
            # place (Modified() on the data doesn't always reach the
            # mapper's render-time cache) - re-handing it the same
            # polydata via SetInputData forces that cache to rebuild, so
            # each newly appended segment actually shows up instead of
            # only ever the first one.
            mapper = actor.GetMapper()
            mapper.SetInputData(poly)
            mapper.Modified()
            actor.SetVisibility(True)

    @staticmethod
    def _reset_trace(actor, poly, trace_points):
        trace_points.Reset()
        trace_points.Modified()
        poly.GetLines().Reset()
        poly.GetLines().Modified()
        poly.Modified()
        actor.SetVisibility(False)

    def clear_jog_trace(self):
        """Clear the tool's whole trail (jog, tool change and TLS)."""
        for actor, poly, points in self._traces.values():
            self._reset_trace(actor, poly, points)
        self._trace_open = None
        self._trace_last = None
        self._request_render()

    def _on_bridge_position(self, x, y, z):
        for axis, value in zip(("X", "Y", "Z"), (x, y, z)):
            self._dro_widgets[axis].set_value(value)

        # The scene is in tool-tip machine coordinates: the path is the
        # program placed with G5x + G92 (_placed_toolpath), the grid lies
        # on the G5x zero, and zones / the program check use the tip
        # (machine position minus the tool length offset). positionChanged
        # is work-relative (the bridge subtracted G5x, G92 and the tool
        # offset for the DRO), so only G5x and G92 are added back. Adding
        # the tool offset too put the marker one tool length above the
        # path and the grid whenever G43 was on (the real machine after M6
        # / TLS; the sim never has a tool length), so after Zero Z the grid
        # sat ~70 mm under the tool instead of at its tip.
        g5x, g92 = self._last_g5x, self._last_g92
        abs_x = x + g5x[0] + g92[0]
        abs_y = y + g5x[1] + g92[1]
        abs_z = z + g5x[2] + g92[2]

        if self._real_run_started:
            self._track_run_progress(abs_x, abs_y, abs_z)
            self.spindle_actor.SetPosition(abs_x, abs_y, abs_z)
            # A tool change or TLS inside the program leaves the path: its
            # moves get their own trace.
            if self._routines:
                self._trace_to(self._routines[-1], abs_x, abs_y, abs_z)
            self._request_render()
        elif not self.timer.isActive() and not self._preview_paused:
            # A paused preview keeps the tool where it stopped on the path.
            # The bridge reports position every poll even when nothing
            # moves - skip the render then, so an idle machine doesn't
            # redraw the scene 10x a second underneath the user's
            # orbit/pan/zoom.
            if (
                self.spindle_actor.GetPosition() == (abs_x, abs_y, abs_z)
                and not self.progress_edge_actor.GetVisibility()
            ):
                return
            self.progress_edge_actor.SetVisibility(False)
            self.spindle_actor.SetPosition(abs_x, abs_y, abs_z)
            self._append_jog_trace_point(abs_x, abs_y, abs_z)
            self._request_render()

    def _update_progress_edge(self, projected):
        """Gray partial line from the current segment's start to where the
        tool is on it (`projected`, a point on the segment)."""
        if self.segment >= len(self.toolpath) - 1:
            self.progress_edge_actor.SetVisibility(False)
            return
        self._progress_edge_points.SetPoint(0, *self.toolpath[self.segment])
        self._progress_edge_points.SetPoint(1, *projected)
        self._progress_edge_points.Modified()
        self.progress_edge_actor.SetVisibility(True)

    def _on_motion_id_changed(self, motion_id):
        if not self._real_run_started or motion_id <= 0:
            return
        # motion_id is a unique sequential id LinuxCNC assigns to each
        # individually queued motion (one per G0/G1, one per tessellated
        # arc sub-segment) - exactly the same resolution as our own
        # toolpath points, since each point came from exactly one such
        # motion during parsing.
        #
        # It is *not* used directly as the progress index, though -
        # measured directly against a real run, motion_id consistently
        # leads a few points ahead of where the tool actually physically
        # is (it reflects the task/interpreter's queuing progress, which
        # reads ahead of what motion is really executing). It's used
        # instead as a safety upper bound for _track_run_progress
        # below: real position can be matched against, but never past,
        # whatever's actually been queued so far.
        #
        # motion_id keeps counting from earlier in the session (jogging,
        # homing, a previous run) rather than restarting at 0/1 for this
        # particular program, so the first id observed after a *fresh*
        # start (not a resume) is captured as this run's baseline and
        # subtracted off to get a 0-based index into self.toolpath.
        if self._motion_id_baseline is None:
            self._motion_id_baseline = motion_id
        # Counted in motions, not points: an arc is one motion but many
        # points, so a point index fell behind at every G2 / G3 and the
        # progress (current line, remaining time) stuck on the first arc.
        # A run started from a later line begins at that line's motion.
        ends = getattr(self, "_motion_ends", None)
        point_motion = getattr(self, "_point_motion", None)
        if not ends or not point_motion or len(point_motion) != len(self.toolpath):
            index = motion_id - self._motion_id_baseline + self._run_start_segment
        else:
            start = point_motion[min(self._run_start_segment, len(point_motion) - 1)]
            motion = motion_id - self._motion_id_baseline + start
            index = ends[max(0, min(motion, len(ends) - 1))]
        self._segment_upper_bound = max(0, min(index, len(self.toolpath) - 1))

    def _track_run_progress(self, x, y, z):
        """Find where the tool is *along* the path and gray out exactly the
        part it has passed - the color changes right under the tool, the
        way AXIS's live plot does.

        The tool's position is projected onto each candidate segment
        (point i -> i+1) and the segment it lies on wins. Matching to the
        nearest path *point* instead (what this used to do) flips a
        segment to finished as soon as the tool is past its halfway mark,
        i.e. ahead of the tool.

        Candidates run from the current segment up to what motion_id says
        has been queued (_segment_upper_bound, a few points ahead), which
        keeps a path that revisits the same spot (engraving, retracts)
        from matching a later, not-yet-run segment. Progress only ever
        moves forward. Among segments the tool is equally close to - e.g.
        exactly on a corner, or a retract running back up its own plunge
        - the latest one wins, since the tool has finished the earlier."""
        last_segment = len(self.toolpath) - 2
        if last_segment < 0:
            return
        upper = min(getattr(self, "_segment_upper_bound", self.segment), last_segment)
        first = min(self.segment, last_segment)
        upper = max(upper, first)

        pts = np.asarray(self.toolpath[first:upper + 2], dtype=float)
        starts, ends = pts[:-1], pts[1:]
        tool = np.array((x, y, z), dtype=float)
        d = ends - starts
        length_sq = np.einsum("ij,ij->i", d, d)
        t = np.where(
            length_sq > 0.0,
            np.einsum("ij,ij->i", tool - starts, d) / np.where(length_sq > 0.0, length_sq, 1.0),
            0.0,
        )
        t = np.clip(t, 0.0, 1.0)
        projected = starts + d * t[:, None]
        dist = np.linalg.norm(projected - tool, axis=1)

        # Latest segment within a hair of the best match.
        best = dist.min()
        k = int(np.nonzero(dist <= best + 1e-3)[0][-1])
        segment = first + k

        if segment != self.segment:
            self.segment = segment
            self.path_actor.set_progress(self.segment)
            self._update_playback_controls()
        self._update_progress_edge(tuple(projected[k]))

    def set_camera_view(self, name, padding=None):
        self.active_view_name = name
        button = getattr(self, "_view_buttons", {}).get(name)
        if button is not None and not button.isChecked():
            button.setChecked(True)
        cam = self.renderer.GetActiveCamera()
        x_vals = [p[0] for p in self.toolpath]
        y_vals = [p[1] for p in self.toolpath]
        z_vals = [p[2] for p in self.toolpath]

        x_center = (min(x_vals) + max(x_vals)) / 2.0
        y_center = (min(y_vals) + max(y_vals)) / 2.0
        z_center = (min(z_vals) + max(z_vals)) / 2.0

        w = max(max(x_vals) - min(x_vals), self.scene_width * 0.35)
        d = max(max(y_vals) - min(y_vals), self.scene_depth * 0.35)
        h = max(max(z_vals) - min(z_vals), self.stock_thickness * 0.35)
        focal = (x_center, y_center, z_center)
        dist = max(w, d) * 1.4
        cam.SetFocalPoint(*focal)
        ortho_scale = max(w, d, h) * 0.65

        if name == "Top":
            cam.ParallelProjectionOn()
            cam.SetParallelScale(ortho_scale)
            cam.SetPosition(focal[0], focal[1], focal[2] + dist)
            cam.SetViewUp(0, 1, 0)
        elif name == "Front":
            cam.ParallelProjectionOn()
            cam.SetParallelScale(ortho_scale)
            cam.SetPosition(focal[0], focal[1] - dist, focal[2])
            cam.SetViewUp(0, 0, 1)
        elif name == "Side":
            cam.ParallelProjectionOn()
            cam.SetParallelScale(ortho_scale)
            cam.SetPosition(focal[0] + dist, focal[1], focal[2])
            cam.SetViewUp(0, 0, 1)
        else:
            cam.ParallelProjectionOff()
            cam.SetPosition(focal[0] - dist * 0.6, focal[1] - dist * 0.6, focal[2] + dist * 0.6)
            cam.SetViewUp(0, 0, 1)

        self._sync_style_elevation(cam, focal, reposition=name != "Top")
        if self._has_loaded_program:
            self._frame_points(self.toolpath, padding or self._FIT_PADDING)
        self._apply_grid_for_view(name)
        self.renderer.ResetCameraClippingRange()
        self._request_render()

    _FIT_PADDING = 1.12
    # Looser than Fit so a freshly loaded program shows some context around it.
    _LOAD_FIT_PADDING = 2

    def _frame_points(self, points, padding=_FIT_PADDING):
        """Keep the camera's viewing direction, but move/zoom it so every
        point just fits the viewport's real width and height - a tight
        fit on the projected points, not VTK's bounding-sphere ResetCamera."""
        cam = self.renderer.GetActiveCamera()
        cam.OrthogonalizeViewUp()
        dop = np.array(cam.GetDirectionOfProjection())
        up = np.array(cam.GetViewUp())
        right = np.cross(dop, up)

        pts = np.asarray(points, dtype=float)
        center = (pts.min(axis=0) + pts.max(axis=0)) / 2.0
        rel = pts - center
        r, u, s = rel @ right, rel @ up, rel @ -dop

        # Centre the projected extent on screen, not just the 3D box centre.
        r_mid = (r.max() + r.min()) / 2.0
        u_mid = (u.max() + u.min()) / 2.0
        focal = center + r_mid * right + u_mid * up
        r -= r_mid
        u -= u_mid

        width, height = self.renderer.GetSize()
        aspect = width / height if width > 0 and height > 0 else 1.0
        half_w = max(np.abs(r).max(), 1.0) * padding
        half_h = max(np.abs(u).max(), 1.0) * padding

        if cam.GetParallelProjection():
            cam.SetParallelScale(max(half_h, half_w / aspect))
            distance = max(s.max() - s.min(), half_w, half_h) * 2.0 + s.max()
        else:
            tan_half = np.tan(np.radians(cam.GetViewAngle()) / 2.0)

            def fit_distance():
                # Each point needs (distance - its depth toward the
                # camera) large enough to land inside the view frustum.
                return max(
                    (np.abs(u) * padding / tan_half + s).max(),
                    (np.abs(r) * padding / (tan_half * aspect) + s).max(),
                )

            distance = fit_distance()
            # Near points project larger than far ones, so the 3D midpoint
            # isn't the on-screen centre - re-centre on the projected
            # angles a few times (converges in a handful of steps).
            for _ in range(8):
                depth = distance - s
                ang_r, ang_u = r / depth, u / depth
                shift_r = (ang_r.max() + ang_r.min()) / 2.0 * distance
                shift_u = (ang_u.max() + ang_u.min()) / 2.0 * distance
                focal = focal + shift_r * right + shift_u * up
                r -= shift_r
                u -= shift_u
                distance = fit_distance()

        cam.SetFocalPoint(*focal)
        cam.SetPosition(*(focal - dop * distance))
        self.renderer.ResetCameraClippingRange()

    def _sync_style_elevation(self, cam, focal, reposition=True):
        # Keep the orbit style's tracked elevation in sync with whatever
        # camera position a preset view (Top/Front/Side/Perspective) just
        # set directly, so the next orbit drag starts from the real angle
        # instead of one left over from a previous view. Top sits exactly
        # on the +Z axis (elevation +/-90), which is the same singular
        # position that makes SetViewUp(0,0,1) degenerate later during
        # orbit - so when clamping the tracked angle, also pull the real
        # camera back to the clamped angle rather than leaving it on the
        # pole with a mismatched tracked value.
        #
        # reposition=False (used for "Top") skips actually moving the
        # camera/view-up: Top is a real orthographic preset that must
        # render with the exact ViewUp set_camera_view() just gave it
        # (world Y up) - only the tracked elevation is clamped here, so a
        # later orbit drag still starts from a safe angle instead of the
        # literal pole, without this function silently overwriting Top's
        # view-up back to (0,0,1) on every call.
        if not hasattr(self, "style"):
            return
        pos = cam.GetPosition()
        dx = pos[0] - focal[0]
        dy = pos[1] - focal[1]
        dz = pos[2] - focal[2]
        horizontal = (dx ** 2 + dy ** 2) ** 0.5
        elevation = np.degrees(np.arctan2(dz, horizontal))
        limit = self.style._ELEVATION_LIMIT
        clamped = max(-limit, min(limit, elevation))
        self.style._elevation = clamped

        if not reposition:
            return

        if abs(elevation) > limit:
            distance = (dx ** 2 + dy ** 2 + dz ** 2) ** 0.5
            azimuth = np.arctan2(dy, dx)
            elev_rad = np.radians(clamped)
            new_horizontal = distance * np.cos(elev_rad)
            cam.SetPosition(
                focal[0] + new_horizontal * np.cos(azimuth),
                focal[1] + new_horizontal * np.sin(azimuth),
                focal[2] + distance * np.sin(elev_rad),
            )
            cam.SetViewUp(0.0, 0.0, 1.0)
            cam.OrthogonalizeViewUp()

    def _toggle_fullscreen(self):
        # The main window handles what "fullscreen" means (hiding its other
        # panels so the viewport fills the app) - this widget only tracks
        # its own button state and icon.
        is_fullscreen = self.fullscreen_btn.isChecked()
        self.fullscreen_btn.setIcon(
            _icon("fullscreen_exit.svg" if is_fullscreen else "fullscreen.svg")
        )
        self.fullscreen_btn.setToolTip(
            "Exit fullscreen" if is_fullscreen else "Fullscreen the viewport"
        )
        self.fullscreenToggled.emit(is_fullscreen)

    def toggle_grid(self, checked):
        _ = checked
        self._apply_grid_for_view(self.active_view_name)
        self._request_render()

    def _update_fine_grid_lod(self, *_args):
        """Show the fine grid only when it's both switched on and zoomed in
        enough for its 1-unit lines to sit at least _FINE_GRID_MIN_PIXELS
        apart on screen (measured at the work zero). Also runs before
        every render (renderer StartEvent), so zooming in/out shows/hides
        it live."""
        actor = self.grid_xy_fine_actor
        if not getattr(self, "_fine_grid_wanted", False):
            actor.SetVisibility(False)
            return
        renderer = getattr(self, "renderer", None)
        if renderer is None or renderer.GetRenderWindow() is None:
            actor.SetVisibility(True)
            return

        ox, oy, oz = self._grid_xy_offset

        def _to_display(x, y):
            renderer.SetWorldPoint(x, y, oz - 0.05, 1.0)
            renderer.WorldToDisplay()
            return renderer.GetDisplayPoint()[:2]

        cx, cy = _to_display(ox, oy)
        gap = 0.0
        for dx, dy in ((1.0, 0.0), (0.0, 1.0)):
            px, py = _to_display(ox + dx, oy + dy)
            gap = max(gap, ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5)
        actor.SetVisibility(gap >= _FINE_GRID_MIN_PIXELS)

    def toggle_grid_numbers(self, checked):
        _ = checked
        self._apply_grid_for_view(self.active_view_name)
        self._request_render()

    def toggle_gizmo(self, checked):
        # The origin gizmo (a marker at world 0,0,0 in the scene) is what
        # "Show Gizmo" controls - the corner orientation widget is a
        # separate always-on screen overlay, not part of this toggle.
        # Which actor that marker actually is (3D axes vs. flat
        # red/green crosshair) is set separately - see set_gizmo_style().
        self._gizmo_visible = checked
        self._apply_grid_origin_colors()
        self._apply_grid_number_colors()
        self._refresh_gizmo_visibility()

    def set_gizmo_style(self, style):
        """style: "axes" (3D XYZ-axes marker at the origin) or
        "crosshair" (the grid's own existing X=0/Y=0 origin lines
        recolored red/green, instead of drawing a second line on top of
        them). The grid's X/Y numbers switch to match (red/green) when
        the crosshair is active, reverting to gray for the axes style."""
        self._gizmo_style = style
        self._apply_grid_origin_colors()
        self._apply_grid_number_colors()
        self._refresh_gizmo_visibility()

    def _apply_grid_origin_colors(self):
        if self._gizmo_visible and self._gizmo_style == "crosshair":
            x_rgb, y_rgb = (64, 191, 89), (217, 51, 64)
        else:
            x_rgb = y_rgb = (173, 184, 204)

        colors = self._grid_xy_origin_colors
        colors.SetTuple3(0, *_origin_line_rgb(x_rgb))
        colors.SetTuple3(1, *_origin_line_rgb(y_rgb))
        colors.Modified()

    def _apply_grid_number_colors(self):
        if self._gizmo_visible and self._gizmo_style == "crosshair":
            x_color = (0.85, 0.2, 0.25)
            y_color = (0.25, 0.75, 0.35)
        else:
            x_color = y_color = _hex_to_rgb_float(GRID_TEXT_COLOR)

        for label_actor in self.grid_xy_x_label_actors:
            label_actor.GetProperty().SetColor(*x_color)
        for label_actor in self.grid_xy_y_label_actors:
            label_actor.GetProperty().SetColor(*y_color)

    def _refresh_gizmo_visibility(self):
        # Only the 3D-axes marker is a separate always-added-then-hidden
        # actor; the crosshair "style" is really just the grid's own
        # origin lines recolored (see _apply_grid_origin_colors), so
        # there's nothing extra to show/hide for it here.
        show_axes = self._gizmo_visible and self._gizmo_style == "axes"
        self.origin_gizmo_actor.SetVisibility(show_axes)
        self._request_render()

    def toggle_tool(self, checked):
        self._show_tool = checked
        # The spindle should only actually be visible when both the user
        # wants it shown AND a real program is loaded (close_gcode() hides
        # it when the view is cleared) - honor whichever is more
        # restrictive instead of overriding close_gcode()'s hide.
        self.spindle_actor.SetVisibility(checked and self._has_loaded_program)
        self._request_render()

    def set_panel_look(self, look):
        """The Panel Colour (a key of design_view_config.PANEL_LOOKS) of the
        view bar (Top / Front / Side / Perspective) and the navigation
        column. "theme" (or an unknown key) is the theme's own look. The
        Clear / View / fullscreen bar and the tool slots keep the theme's
        colours (decided: only the camera's own controls stand out)."""
        colors = panel_look.look_colors(look)
        self._panel_look_colors = colors
        for panel in (self.top_center_panel, self.left_center_panel):
            panel_look.apply_look(panel, colors)

    def toggle_view_panel(self, checked):
        # The top-center overlay: Top/Front/Side/Perspective buttons.
        self.top_center_panel.setVisible(checked)

    def toggle_navigation_panel(self, checked):
        # The left-center overlay: Orbit/Pan/Zoom/Fit/Reset buttons.
        self.left_center_panel.setVisible(checked)

    def toggle_coordinates(self, checked):
        # The top-left overlay: the position/DTG/G54/G92/TLO DRO table.
        self.top_left_panel.setVisible(checked)

    def toggle_legend(self, checked):
        # The move-type color key under the navigation panel.
        self._set_legend_visible(checked)
        self._request_render()

    def toggle_machine_bounds(self, checked):
        # Only actually shows the box (and its corner ticks) once real
        # ini limits have replaced the inert placeholder built in
        # __init__ (see _on_axis_limits_changed) - toggling this on
        # before bind() has run just records the intent, applied for
        # real once real limits arrive.
        visible = checked and self._has_real_axis_limits
        self.machine_bounds_actor.SetVisibility(visible)
        self.machine_bounds_corner_actor.SetVisibility(visible)
        self._request_render()

    def _apply_grid_for_view(self, view_name):
        show_grid = self.view_grid_action.isChecked() if hasattr(self, "view_grid_action") else True
        show_numbers = (
            self.view_grid_numbers_action.isChecked()
            if hasattr(self, "view_grid_numbers_action") else True
        )

        show_fine = (
            self.view_fine_grid_action.isChecked()
            if hasattr(self, "view_fine_grid_action") else False
        )

        show_xy = show_grid and view_name in ("Top", "Perspective")
        show_zx = show_grid and view_name == "Front"
        show_zy = show_grid and view_name == "Side"

        self.grid_xy_actor.SetVisibility(show_xy)
        self._fine_grid_wanted = show_xy and show_fine
        self._update_fine_grid_lod()
        self.grid_xy_origin_actor.SetVisibility(show_xy)
        self.grid_zx_actor.SetVisibility(show_zx)
        self.grid_zy_actor.SetVisibility(show_zy)

        # Grid Numbers is its own toggle, but numbers for a plane that
        # isn't even shown (grid off entirely, or a plane not relevant to
        # this view) still have no business being visible.
        for label_actor in self.grid_xy_x_label_actors:
            label_actor.SetVisibility(show_xy and show_numbers)
        for label_actor in self.grid_xy_y_label_actors:
            label_actor.SetVisibility(show_xy and show_numbers)
        for label_actor in self.grid_front_z_label_actors:
            label_actor.SetVisibility(show_zx and show_numbers)
        for label_actor in self.grid_front_x_label_actors:
            label_actor.SetVisibility(show_zx and show_numbers)
        for label_actor in self.grid_side_z_label_actors:
            label_actor.SetVisibility(show_zy and show_numbers)
        for label_actor in self.grid_side_y_label_actors:
            label_actor.SetVisibility(show_zy and show_numbers)

    def toggle_toolpath(self, checked):
        self.path_actor.set_visibility(checked)
        self._request_render()

    def _nav_mode_cursor(self, name):
        # Orbit uses the default arrow (no dedicated "orbit" cursor exists
        # in Qt); Pan gets the standard open-hand cursor real DCC apps use
        # for panning; Zoom gets a custom cursor built from the same
        # magnifying-glass icon used on the Zoom toolbar button, so the
        # active mode is visible without checking which button is
        # checked. Built lazily (not a class-level dict) since QCursor/
        # QPixmap need a live QApplication, which doesn't exist yet at
        # class-definition time.
        if name == "Pan":
            return Qt.OpenHandCursor
        if name == "Zoom":
            zoom_icon = _icon("zoom.svg")
            if zoom_icon is not None:
                return QCursor(zoom_icon.pixmap(QSize(24, 24)))
        return Qt.ArrowCursor

    def set_mouse_buttons(self, buttons):
        """A new mouse preset (Settings > Interface). The on-screen
        Orbit/Pan/Zoom buttons (touch) keep their own choice."""
        self.style.set_buttons(buttons)

    def set_nav_mode(self, name):
        self.style.set_mode(name.lower())
        button = getattr(self, "_nav_buttons", {}).get(name)
        if button is not None and not button.isChecked():
            button.setChecked(True)
        self.vtk_widget.setCursor(self._nav_mode_cursor(name))

    def _request_render(self):
        """Schedule one render for the next event-loop pass instead of
        rendering right away. Bridge polls, DRO updates and UI toggles
        often ask for several renders in the same pass; on the Pi each
        full render is tens of ms, so collapsing them into one keeps
        orbit/pan/zoom dragging responsive. Interactive camera moves
        still render directly through the interactor."""
        if getattr(self, "_render_pending", False):
            return
        self._render_pending = True
        QTimer.singleShot(0, self._flush_render)

    def _flush_render(self):
        self._render_pending = False
        if getattr(self, "_shut_down", False):
            return
        # Hidden (ncCam's view has the left column): no paint needed, and
        # with the native widget rendering into a hidden window fails on
        # Windows (wglMakeCurrent). showEvent renders the current scene.
        if not self.vtk_widget.isVisible():
            return
        # A repaint request: the widget renders in its paint (VTK's own
        # widget does the same with Render()).
        self.vtk_widget.Render()

    def showEvent(self, event):
        super().showEvent(event)
        self._request_render()

    def shutdown(self):
        """Stop rendering and release the OpenGL window, before the widget
        is deleted (the UI is rebuilt for a new interface theme). Until Qt
        deletes it, bridge updates still arrive here; a render on the
        released window would crash in the GL driver."""
        self._shut_down = True
        self.timer.stop()
        self._warning_timer.stop()
        self.style.shutdown()
        self.vtk_widget.setUpdatesEnabled(False)
        self.vtk_widget.Finalize()

    def fit_view(self, padding=_FIT_PADDING):
        # Frames only the loaded toolpath, not the grid/gizmo/machine
        # bounds, so a small part on a large machine still fills the view.
        if self._has_loaded_program:
            self._frame_points(self.toolpath, padding)
        else:
            self.renderer.ResetCamera()
        self.renderer.ResetCameraClippingRange()
        self._request_render()

    def fit_machine(self):
        """Perspective, framing the whole machine (its travel box, shown or
        not) instead of the program: a double tap on Perspective."""
        self.set_camera_view("Perspective")
        x0, x1, y0, y1, z0, z1 = self.machine_bounds_actor.GetBounds()
        if x1 >= x0 and y1 >= y0 and z1 >= z0:
            corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
            self._frame_points(corners, self._FIT_PADDING)
        else:                                  # no box yet: everything shown
            self.renderer.ResetCamera()
        self.renderer.ResetCameraClippingRange()
        self._request_render()

    def _bridge_drives_real_motion(self):
        # A bridge running the in-process simulation (see
        # LinuxCNCBridge.is_simulated) never actually moves anything in
        # response to run_program()/resume_program() - self._cmd is None
        # there, so those calls are silent no-ops - so Play/Pause/Stop
        # must fall back to the local preview-timer animation in that
        # case too, exactly as if there were no bridge at all, or the
        # tool marker would just sit still forever.
        return self.bridge is not None and not self.bridge.is_simulated

    def play(self):
        # Connected to real hardware: Play is cycle start, full stop.
        # Marker position and path-progress coloring are then driven
        # entirely from real position (_on_bridge_position) - the local
        # timer-based animation below is only ever used as a preview when
        # there's no bridge (or the bridge is only simulating), so the two
        # never run at once at different speeds fighting over the same
        # marker/coloring.
        # Armed start-from-line applies to a fresh run, not to resuming a
        # paused one.
        if self._zones_refuse_play():
            return
        if self._resume_pending:
            return
        if self._start_from_line and not self._real_run_started:
            if self.review_start_from_line(self._start_from_line):
                self.set_start_from_line(0)
                self.startFromLineConsumed.emit()
            return

        if self._bridge_drives_real_motion():
            if not self._homed:
                show_warning_dialog(
                    self, "Home Required", "Home all axes before running a program."
                )
                return
            if self._real_run_started:
                self.bridge.resume_program()
            else:
                self.clear_jog_trace()
                self._run_start_segment = 0
                self.bridge.run_program()
                self._real_run_started = True
            self._real_run_paused = False
            self._update_playback_controls()
            return

        if self.segment >= len(self.toolpath) - 1:
            self.stop()
        self.clear_jog_trace()
        self._preview_paused = False
        self.timer.start()
        self._update_playback_controls()

    def set_start_from_line(self, line):
        """Arm (line > 0) or disarm (0) start-from-line: while armed, Play
        is orange and runs from `line`."""
        self._start_from_line = line
        if not hasattr(self, "play_btn"):
            return
        style = START_LINE_PLAY_STYLE if line else PLAY_BUTTON_STYLE
        self.play_btn.setStyleSheet(style.replace("QPushButton", "QToolButton"))
        # The light play icon disappears on the light orange - draw it dark
        # like the label while armed.
        self.play_btn.setIcon(
            _tinted_icon("play.svg", START_LINE_TEXT, self.play_btn.iconSize())
            if line else _icon("play.svg")
        )
        self.play_btn.setToolTip(
            f"Play from line {line}" if line else "Play the toolpath simulation"
        )

    def _start_segment_for(self, line):
        """Segment of the first move at or after `line`, or None. Point j
        is reached by a move from line_numbers[j], so that move is segment
        j-1 (point j-1 -> j)."""
        first_point = next(
            (j for j in range(1, len(self.toolpath)) if self.line_numbers[j] >= line), None
        )
        return None if first_point is None else first_point - 1

    def review_start_from_line(self, line):
        """Start from line, reviewed: the line moves back to the start of
        an arc it is in the middle of, then ResumeDialog shows the state
        the program has reached there and the resume sequence; Start sends
        it and runs from the line (LinuxCNCBridge.run_from_line). Without
        a bridge it is only the preview. Returns whether it started."""
        if not self._has_loaded_program or self._zones_refuse_play():
            return False
        if self._is_program_running():
            show_warning_dialog(
                self, "Start From Line", "Stop the running program before starting from a line."
            )
            return False
        if self.bridge is None or not self.loaded_file_path:
            return self.play_from_line(line)
        line, note = resume.arc_start_line(self.line_numbers, self.move_types, line)
        try:
            program = _read_program_lines(self.loaded_file_path)
            state = resume.scan(program, line)
            # LinuxCNC runs remapped codes (M6) and subroutines for real
            # while it skips to the line: it gets a copy without them.
            safe_program, changed, problems = resume.skip_safe_lines(
                program, line, self.bridge.remapped_codes()
            )
        except (OSError, resume.ResumeError) as exc:
            show_warning_dialog(self, "Start From Line", str(exc))
            return False
        state.errors.extend(problems)
        start = resume.start_point(self._program_points, self.line_numbers, self.workspaces, line)
        dialog = ResumeDialog(self, state, self.bridge.machine_snapshot(), start, note)
        if dialog.exec() != ResumeDialog.Accepted:
            # Cancel drops the whole choice: disarmed, nothing selected.
            self.set_start_from_line(0)
            self.set_selected_line(0)
            self.startFromLineCancelled.emit()
            return False
        if not self._bridge_drives_real_motion():
            return self.play_from_line(line)
        if self._start_segment_for(line) is None:
            return False
        try:
            started = self.bridge.run_from_line(
                resume.mdi_lines(dialog.lines), line,
                program=safe_program if changed else None,
            )
        except OSError as exc:
            show_warning_dialog(
                self, "Start From Line", f"The program copy to run can't be written: {exc}"
            )
            return False
        if not started:
            return False
        self._resume_pending = line
        self.set_selected_line(0)
        self._update_playback_controls()
        return True

    def _on_resume_started(self, line):
        """The resume sequence is done and the program runs from `line`."""
        if not self._resume_pending:
            return
        self._resume_pending = 0
        start_segment = self._start_segment_for(line)
        self.clear_jog_trace()
        self._show_start_segment(start_segment or 0)
        self._run_start_segment = start_segment or 0
        self._motion_id_baseline = None
        self._real_run_started = True
        self._real_run_paused = False
        self._update_playback_controls()

    def _on_resume_cancelled(self, reason):
        if not self._resume_pending:
            return
        self._resume_pending = 0
        self.show_warning(f"Start from line dropped: {reason}", duration_ms=10000)
        self._update_playback_controls()

    def play_from_line(self, line):
        """Run the loaded program starting at `line` (1-based, as in the
        file): LinuxCNC skips everything before it. Earlier segments are
        shown as already done. Returns whether the run started. On the
        machine, review_start_from_line is the way in: this one sends no
        resume sequence."""
        if not self._has_loaded_program or self._zones_refuse_play():
            return False
        if self._is_program_running():
            show_warning_dialog(
                self, "Start From Line", "Stop the running program before starting from a line."
            )
            return False
        start_segment = self._start_segment_for(line)
        if start_segment is None:
            show_info_dialog(
                self, "Start From Line", f"No moves at or after line {line}."
            )
            return False

        if self._bridge_drives_real_motion():
            if not self._homed:
                show_warning_dialog(
                    self, "Home Required", "Home all axes before running a program."
                )
                return False
            self.clear_jog_trace()
            self._show_start_segment(start_segment)
            self._run_start_segment = start_segment
            self._motion_id_baseline = None
            self.bridge.run_program(line)
            self._real_run_started = True
            self._real_run_paused = False
            self._update_playback_controls()
            return True

        self.clear_jog_trace()
        self._show_start_segment(start_segment)
        self._preview_paused = False
        self.timer.start()
        self._update_playback_controls()
        return True

    def set_selected_line(self, line):
        """Draw the moves of program line `line` (1-based; 0 clears) in
        purple: the first line at or after it that moves, since that is
        where Start from line takes the tool. Hidden while a program runs:
        the Program page's cursor then follows the running line."""
        self._selected_line = line if isinstance(line, int) and line > 0 else 0
        self._update_selected_line_actor()

    def _update_selected_line_actor(self):
        actor = getattr(self, "selected_line_actor", None)
        if actor is None:
            return
        segment = (
            self._start_segment_for(self._selected_line)
            if self._selected_line and self._has_loaded_program
            and not self._is_program_running() else None
        )
        if segment is None:
            if actor.GetVisibility():
                actor.SetVisibility(False)
                self._request_render()
            return
        move_line = self.line_numbers[segment + 1]
        last = segment + 1
        while last + 1 < len(self.toolpath) and self.line_numbers[last + 1] == move_line:
            last += 1
        points = vtk.vtkPoints()
        for p in self.toolpath[segment:last + 1]:
            points.InsertNextPoint(*p)
        cells = vtk.vtkCellArray()
        cells.InsertNextCell(points.GetNumberOfPoints())
        for i in range(points.GetNumberOfPoints()):
            cells.InsertCellPoint(i)
        self._selected_line_poly.SetPoints(points)
        self._selected_line_poly.SetLines(cells)
        self._selected_line_poly.Modified()
        actor.SetVisibility(True)
        self._request_render()

    def _show_start_segment(self, segment):
        self.segment = segment
        start = self.toolpath[segment]
        self.spindle_actor.SetPosition(*start)
        self.progress_edge_actor.SetVisibility(False)
        self.path_actor.set_progress(segment)
        self._request_render()

    def pause(self):
        if self._bridge_drives_real_motion() and self._real_run_started:
            self.bridge.pause_program()
            self._real_run_paused = True
            self._update_playback_controls()
            return
        self.timer.stop()
        self._preview_paused = True
        self._update_playback_controls()

    def stop(self):
        if self._resume_pending and self.bridge is not None:
            # Stops the resume moves; the bridge drops the start.
            self.bridge.abort_program()
        if self._bridge_drives_real_motion() and self._real_run_started:
            self.bridge.abort_program()
            self._real_run_started = False
            self._real_run_paused = False

        self.timer.stop()
        self._preview_paused = False
        self.segment = 0
        self._motion_id_baseline = None
        self._segment_upper_bound = 0
        self._run_start_segment = 0
        start = self.toolpath[0]
        self.spindle_actor.SetPosition(start[0], start[1], start[2])
        self.progress_edge_actor.SetVisibility(False)
        self.path_actor.set_progress(0)
        self._request_render()
        self._update_playback_controls()

    def _update_playback_controls(self):
        # A real cycle that's paused still has _real_run_started=True (so
        # Play can resume it) but must count as *not* running here, or
        # Play stays disabled and Pause stays enabled after a pause -
        # i.e. Play looks like it does nothing when clicked again.
        real_active = self._real_run_started and not self._real_run_paused
        running = self.timer.isActive() or real_active
        has_toolpath = len(self.toolpath) > 1
        # The resume sequence (start from line) is MDI: Play waits for it,
        # Stop aborts it, Pause has no program to pause yet.
        resuming = bool(self._resume_pending)
        # The purple selected line hides while a program runs and comes
        # back after; only rebuilt when that changes (this runs per tick).
        actor = getattr(self, "selected_line_actor", None)
        if actor is not None and actor.GetVisibility() == self._is_program_running():
            if self._selected_line or actor.GetVisibility():
                self._update_selected_line_actor()
        if hasattr(self, "play_btn"):
            self.play_btn.setEnabled(not running and not resuming and has_toolpath)
        if hasattr(self, "pause_btn"):
            self.pause_btn.setEnabled(running and not resuming)
        if hasattr(self, "line_counter_label"):
            if self.loaded_file_name:
                self.line_counter_label.setText(self.loaded_file_name)
                self.line_counter_label.setToolTip(self.loaded_file_name)
            else:
                self.line_counter_label.setText("No file loaded")
                self.line_counter_label.setToolTip("No file loaded")

        if self.line_numbers and 0 <= self.segment < len(self.line_numbers):
            self.currentLineChanged.emit(self.line_numbers[self.segment])
        else:
            self.currentLineChanged.emit(0)

        if hasattr(self, "job_progress_panel"):
            self._update_job_progress()

    def _advance_one_step(self):
        if self.segment >= len(self.toolpath) - 1:
            self.timer.stop()
            self._update_playback_controls()
            return

        end_segment = min(self.segment + self.segments_per_tick, len(self.toolpath) - 1)

        while self.segment < end_segment:
            p1 = self.toolpath[self.segment + 1]
            self.spindle_actor.SetPosition(p1[0], p1[1], p1[2])
            self.segment += 1

        self.path_actor.set_progress(self.segment)
        self._update_playback_controls()
        self._request_render()

    def load_gcode_file(self, file_path, refit=True):
        workspace = self._active_workspace
        points, line_numbers, move_types, workspaces, feed_rates = parse_gcode_points(
            file_path, workspace=workspace
        )
        if len(points) < 2:
            return 0

        self.timer.stop()
        self._preview_paused = False
        self.renderer.RemoveActor(self.path_actor.actor)

        self.loaded_file_name = Path(file_path).name
        self.loaded_file_path = str(file_path)
        self._program_points = points
        self._parsed_workspace = workspace
        self.line_numbers = line_numbers
        self.move_types = move_types
        self.workspaces = workspaces
        self.feed_rates = feed_rates
        self._motion_ends, self._point_motion = motion_groups(line_numbers, move_types)
        self._source_line_count = _count_lines(file_path, line_numbers)
        self.toolpath = self._placed_toolpath()
        self._rebuild_time_estimate()
        self.path_actor = _build_toolpath_actor(self.toolpath, self.move_types, self.workspaces)
        # Segment numbers belong to the old path.
        self._travel_segments = set()
        self._zone_segments = set()
        self.renderer.AddActor(self.path_actor.actor)

        self.segment = 0
        self._motion_id_baseline = None
        self._segment_upper_bound = 0
        start = self.toolpath[0]
        self.spindle_actor.SetPosition(start[0], start[1], start[2])
        self.progress_edge_actor.SetVisibility(False)
        self._has_loaded_program = True
        self._rebuild_path_dimensions()
        self.spindle_actor.SetVisibility(self._show_tool)
        if refit:
            self.fit_view(self._LOAD_FIT_PADDING)
            # Loaded before the bridge has reported the real work offsets
            # (e.g. the startup file): the path is about to move onto them,
            # so fit again once it has - see _apply_work_offsets.
            self._refit_after_offsets = not getattr(self, "_have_bridge_offsets", False)
        self._request_render()
        self._update_playback_controls()
        self._limit_problem_key = None  # a newly loaded file reports afresh
        self._check_path_limits()
        self._update_selected_line_actor()
        self._hidden_tools = set()
        self._update_program_tools()
        return len(points)

    # -- program tools: per-tool colours, show / hide from the tool rack -----

    def _update_program_tools(self):
        """Which tool makes each segment (from the program text: T + M6),
        and each used tool's colour: its rack slot's (slot 1 = colour 1,
        Settings > 3D View > Colors). A tool outside the rack takes the
        first slot colour the program doesn't already use. Each tool's
        cutting moves are drawn in its colour; a program without tool
        changes keeps the feed colour."""
        self._segment_tools = []
        self._tool_colors = {}
        if self._has_loaded_program and self.loaded_file_path:
            try:
                per_line = resume.tool_per_line(_read_program_lines(self.loaded_file_path))
            except (OSError, resume.ResumeError):
                per_line = []
            self._segment_tools = [
                per_line[line - 1] if 1 <= line <= len(per_line) else None
                for line in self.line_numbers[1:]
            ]
        used = list(dict.fromkeys(t for t in self._segment_tools if t is not None and t > 0))
        table = getattr(self, "_tool_table", None)
        pockets = self._rack_pockets()
        slot_of = {
            t.number: t.pocket for t in (table.tools() if table is not None else ())
            if 1 <= t.pocket <= pockets
        }
        count = len(SLOT_COLORS)
        taken = {(slot_of[t] - 1) % count for t in used if t in slot_of}
        for tool in used:
            if tool in slot_of:
                index = (slot_of[tool] - 1) % count
            else:
                # Outside the rack: the first colour no other tool here has
                # (all taken: they start over).
                free = [i for i in range(count) if i not in taken] or list(range(count))
                index = free[0]
                taken.add(index)
            self._tool_colors[tool] = SLOT_COLORS[index]
        rgb = {tool: _hex_to_rgb(color) for tool, color in self._tool_colors.items()}
        self.path_actor.set_tool_colors([rgb.get(t) for t in self._segment_tools])
        self._hidden_tools &= set(self._tool_colors)
        self._apply_hidden_tools()

    def toggle_tool_path(self, tool):
        """Hide the moves made with `tool`, or show them again (a tap on
        its slot number in the tool rack)."""
        if tool not in self._tool_colors:
            return
        self._hidden_tools ^= {tool}
        self._apply_hidden_tools()

    def _apply_hidden_tools(self):
        hidden = self._hidden_tools
        self.path_actor.set_hidden(
            [i for i, t in enumerate(self._segment_tools) if t in hidden] if hidden else ()
        )
        rack = getattr(self, "tool_rack", None)
        if rack is not None:
            rack.set_program_tools(self._tool_colors, hidden)
        self._request_render()

    # Tolerance for a point sitting exactly on a limit (float placement).
    _LIMIT_EPSILON = 1e-6

    def _check_path_limits(self):
        """Warn as soon as the loaded program, at the current work offsets,
        would leave the machine's travel - the same check LinuxCNC makes
        when Run is pressed ("Linear move on line N would exceed Y's
        positive limit"), but shown on load and after any touch-off, so
        the offset can be fixed before trying to run.

        Reports the first source line that goes out of range, and the
        furthest the path gets past each violated limit."""
        self._check_zones()
        limits = getattr(self, "_machine_limits", None)
        if not limits or not self._has_loaded_program or len(self.toolpath) < 2:
            return
        # At startup the ini limits arrive before the bridge's first
        # offsets, and the path is still placed at zero offsets - checking
        # it then reports travel problems the real G54.. doesn't have.
        # _on_bridge_coordinates runs the check once offsets are known.
        if self.bridge is not None and not getattr(self, "_have_bridge_offsets", False):
            return
        pts = np.asarray(self.toolpath, dtype=float)
        problems = []
        first_index = None
        outside = np.zeros(len(pts), dtype=bool)
        for col, axis in enumerate(("X", "Y", "Z")):
            lo, hi = limits[axis]
            values = pts[:, col]
            for side, bad, worst, bound in (
                ("min", values < lo - self._LIMIT_EPSILON, values.min(), lo),
                ("max", values > hi + self._LIMIT_EPSILON, values.max(), hi),
            ):
                outside |= bad
                if bad.any():
                    problems.append(f"{axis} reaches {worst:.3f} ({side} {bound:.3f})")
                    idx = int(np.argmax(bad))
                    first_index = idx if first_index is None else min(first_index, idx)

        # A segment is out of bounds when either end is outside the travel.
        self._travel_segments = set(np.nonzero(outside[:-1] | outside[1:])[0].tolist())
        self._paint_bad_segments()

        key = tuple(problems)
        if key == getattr(self, "_limit_problem_key", None):
            return
        self._limit_problem_key = key
        if not problems:
            return
        line = self.line_numbers[first_index] if first_index < len(self.line_numbers) else 0
        message = (
            f"Program exceeds machine travel from line {line}: " + "; ".join(problems)
            + " - move the work zero (G54...) or the stock."
        )
        self.show_warning(message, duration_ms=10000)
        self.pathLimitProblem.emit(message)

    def _is_program_running(self):
        return self._real_run_started or self.timer.isActive() or bool(self._resume_pending)

    # -- zones ------------------------------------------------------------

    def set_zone_store(self, store):
        """Draw `store`'s zones (zone_settings_store) and check the loaded
        program against them; needs bind() first for the tool radius."""
        self._zone_store = store
        store.changed.connect(self._on_zones_changed)
        if self.bridge is not None:
            self.bridge.toolChanged.connect(self._on_zone_tool)
        self._on_zones_changed(store.settings)

    def _on_zone_tool(self, _number, diameter, _zoffset):
        radius = max(0.0, float(diameter) / 2.0)
        if radius != self._zone_tool_radius:
            self._zone_tool_radius = radius
            self._check_zones()

    def _on_zones_changed(self, _settings):
        self._rebuild_zone_actors()
        self._check_zones()

    def _rebuild_zone_actors(self):
        for actor in self._zone_actors:
            self.renderer.RemoveActor(actor)
        self._zone_actors = []
        limits = getattr(self, "_machine_limits", None)
        shown = self.view_zones_action.isChecked() if hasattr(self, "view_zones_action") else True
        if self._zone_store is None or not limits or not shown:
            self._request_render()
            return
        z_lo, z_hi = limits["Z"]
        for zone in self._zone_store.settings.zones:
            if not zone.visible:
                continue
            try:
                actors = _build_zone_actors(
                    zone, z_lo, z_hi, self._zone_store.models_dir, grid_z=self._grid_xy_offset[2],
                    stock_opacity=self._stock_opacity,
                )
            except Exception as exc:  # a broken STL must not take the view down
                self.configProblem.emit(f"Zone {zone.name}: its 3D model could not be shown ({exc}).")
                continue
            for actor in actors:
                self.renderer.AddActor(actor)
            self._zone_actors += actors
        self._request_render()

    def toggle_zones(self, checked):
        """View > Show Zones: every zone's outline, model and label (the
        zones keep protecting either way)."""
        self._rebuild_zone_actors()

    def _check_zones(self):
        """Every enabled zone the loaded program enters, at the current
        work offsets: those moves turn red, and an alarm says where. Play is
        refused while there is any (play / play_from_line)."""
        hits, segments = [], set()
        offsets_known = self.bridge is None or getattr(self, "_have_bridge_offsets", False)
        if (self._zone_store is not None and self._has_loaded_program
                and len(self.toolpath) >= 2 and offsets_known):
            hits, segments = zones.path_hits(
                self.toolpath, self._zone_store.settings, self._zone_tool_radius
            )
        self._zone_segments = segments
        self._paint_bad_segments()
        shown = self._has_loaded_program and len(self.toolpath) >= 2 and offsets_known
        self.zonePathChanged.emit(list(self.toolpath) if shown else [], set(segments))
        key =tuple((h.zone, h.segment) for h in hits)
        if key == tuple((h.zone, h.segment) for h in self._zone_hits):
            return
        self._zone_hits = hits
        if hits:
            message = self._zone_alarm_text()
            self.show_warning(message, duration_ms=12000)
            self.pathLimitProblem.emit(message)

    def _zone_alarm_text(self):
        first = self._zone_hits[0]
        line = self.line_numbers[first.segment + 1] if first.segment + 1 < len(self.line_numbers) else 0
        x, y, z = first.point
        names = ", ".join(dict.fromkeys(h.zone for h in self._zone_hits))
        return (
            f"Zone alarm: the program enters the {first.zone} zone at line {line} "
            f"(X {x:.3f} Y {y:.3f} Z {z:.3f}). Zones hit: {names}. Play is refused - move "
            "the work zero, fix the program, or turn the zone off."
        )

    def _zones_refuse_play(self):
        """Show why and return True while the program enters a zone."""
        if not self._zone_hits:
            return False
        show_warning_dialog(self, "Zone Alarm", self._zone_alarm_text())
        return True

    def _paint_bad_segments(self):
        self.path_actor.set_out_of_bounds(sorted(self._travel_segments | self._zone_segments))
        self._request_render()

    def _reparse_for_workspace(self):
        """Re-parse the loaded program after the active workspace changed:
        its moves before any G54..G59.3 word run in whichever workspace is
        active, so they belong to the new one now - same as AXIS
        reloading its preview. Not while a program is running: a G5x word
        in the running program itself is what changed it, and the preview
        already accounts for that."""
        if (
            not self._has_loaded_program
            or not self.loaded_file_path
            or self._active_workspace == self._parsed_workspace
            or self._is_program_running()
        ):
            return
        try:
            self.load_gcode_file(self.loaded_file_path, refit=False)
        except (GcodeParseError, OSError) as exc:
            log.warning("could not re-parse %s for %s: %s",
                        self.loaded_file_path, self._active_workspace, exc)

    def _workspace_offsets_now(self):
        # Live offset for the active workspace (the one stat reports and
        # a touch-off just changed); the parameter file's stored values
        # for the others.
        offsets = dict(self._workspace_offset_table)
        offsets[self._active_workspace] = tuple(self._last_g5x)
        return offsets

    def _placed_toolpath(self):
        """self._program_points placed in machine coordinates: each point
        shifted by the offset of the workspace it runs in, plus G92 -
        what the machine will actually do with the program as offsets
        stand right now."""
        if self.bridge is not None:
            self._workspace_offset_table = self.bridge.workspace_offsets()
        offsets = self._workspace_offsets_now()
        g92 = self._last_g92
        zero = (0.0, 0.0, 0.0)
        placed = []
        for (x, y, z), workspace in zip(self._program_points, self.workspaces):
            o = offsets.get(workspace, zero)
            placed.append((x + o[0] + g92[0], y + o[1] + g92[1], z + o[2] + g92[2]))
        self._applied_offsets_key = self._offsets_key()
        return placed

    def _offsets_key(self):
        return (self._active_workspace, tuple(self._last_g5x), tuple(self._last_g92))

    def _apply_work_offsets(self):
        """Re-place the loaded path when the active workspace, its offset
        (touch-off) or G92 changed - cheap, no re-parse: the points just
        move. Called on every bridge poll, so a no-op when nothing
        changed."""
        if self._offsets_key() == self._applied_offsets_key:
            return
        placed = self._placed_toolpath()
        if len(placed) != len(self.toolpath):
            return
        self.toolpath = placed
        self.path_actor.set_points(placed)
        self._update_selected_line_actor()
        self._rebuild_path_dimensions()
        self._check_path_limits()
        if getattr(self, "_refit_after_offsets", False) and getattr(self, "_have_bridge_offsets", False):
            self._refit_after_offsets = False
            self.fit_view(self._LOAD_FIT_PADDING)
        self._request_render()

    def _rebuild_path_dimensions(self):
        if self._path_dimension_actors:
            self.renderer.RemoveActor(self._path_dimension_actors[0])
            for label in self._path_dimension_actors[1:]:
                self.annotation_renderer.RemoveActor(label)
        self._path_dimension_actors = []
        if not self._has_loaded_program:
            return
        # The part's size is what the cutting moves cover; rapids (e.g. from
        # wherever the tool starts) would inflate it.
        cut_points = [
            p for p, move in zip(self.toolpath, self.move_types) if move != "rapid"
        ] or self.toolpath
        self._path_dimension_actors = _build_path_dimension_actors(
            cut_points, TEXT_COLOR, self.renderer.GetBackground(),
            round(14 * self.devicePixelRatioF()),
        )
        pts = np.asarray(cut_points, dtype=float)
        extent = max(float((pts.max(axis=0) - pts.min(axis=0)).max()), 1.0)
        self._dimension_text_height = extent * self._DIMENSION_TEXT_RATIO
        visible = self.view_path_dimensions_action.isChecked()
        for actor in self._path_dimension_actors:
            actor.SetVisibility(visible)
        line_actor, *labels = self._path_dimension_actors
        self.renderer.AddActor(line_actor)
        for label in labels:
            self.annotation_renderer.AddActor(label)

    def toggle_path_dimensions(self, checked):
        for actor in self._path_dimension_actors:
            actor.SetVisibility(checked)
        self._request_render()

    # Dimension numbers are sized against the part (this fraction of its
    # largest extent), like the grid numbers, capped at a readable maximum
    # and hidden once too small to read.
    _DIMENSION_TEXT_RATIO = 0.05
    _DIMENSION_FONT_MAX = 14
    _DIMENSION_FONT_MIN = 7

    def _scale_dimension_labels(self, *_args):
        labels = self._path_dimension_actors[1:]
        if not labels or not self.view_path_dimensions_action.isChecked():
            return
        ratio = self.devicePixelRatioF()
        up = np.array(self.renderer.GetActiveCamera().GetViewUp())
        coord = vtk.vtkCoordinate()
        coord.SetCoordinateSystemToWorld()

        def to_display(point):
            coord.SetValue(*point)
            return np.array(coord.GetComputedDoubleDisplayValue(self.renderer))

        for label in labels:
            anchor = np.array(label.GetPosition())
            on_screen = np.linalg.norm(
                to_display(anchor + up * self._dimension_text_height) - to_display(anchor)
            )
            font_px = int(min(self._DIMENSION_FONT_MAX * ratio, on_screen))
            readable = font_px >= self._DIMENSION_FONT_MIN * ratio
            label.SetVisibility(readable)
            prop = label.GetTextProperty()
            if readable and prop.GetFontSize() != font_px:
                prop.SetFontSize(font_px)

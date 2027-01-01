# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Zones map (left column while the Zones section is open): the
machine's travel seen from the top, every zone hatched in its type's
colour, the selected one with corner handles, and the spindle.

Touch-first: a tap selects the zone under it; dragging the selected zone
moves it, dragging one of its corners resizes it; in draw mode a drag
draws a new zone. A drag on empty space pans (the middle or right mouse
button pans anywhere); the wheel, a two-finger pinch or the + / − buttons
zoom, Fit shows the whole travel again. Points snap to 1 mm and to nearby edges (the travel's
and other zones'); hold Shift for no snapping. Changes are sent when the
finger lifts (zoneEdited / zoneDrawn) and saved by the Zones page.

The loaded program's path (from the 3D view, machine coordinates) is drawn
from the top too, its moves that enter a zone in the out-of-bounds red, as
in the 3D view; the Path button shows or hides it.
"""

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QWidget

from ..theme import (
    ACCENT,
    APP_BG,
    BUTTON_STYLE,
    BORDER,
    DISABLED_TEXT,
    GRID_MAJOR_COLOR,
    GRID_MINOR_COLOR,
    PANEL_BG,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
    TOOLPATH_FEED_COLOR,
    TOOLPATH_OUT_OF_BOUNDS_COLOR,
    ZONE_COLORS,
    ZONE_FILL_OPACITY,
    ZONE_SPINDLE_COLOR,
    ZONE_PARALLEL_COLOR,
    ZONE_STOCK_COLOR,
)
from .. import zones

_MARGIN = 44          # px around the travel, for the axis labels
_LEGEND_H = 28        # px under the map for the legend
_HANDLE = 7           # corner handle half-size, px
_GRAB = 22            # how close a finger must be to grab a corner, px
_SNAP_PIXELS = 10     # edge snapping distance, px
_GRID_STEP = 1.0      # snapping step, mm
_MIN_SIZE = 1.0       # smallest zone side, mm (zones.Zone.validated)
_ZOOM_MIN, _ZOOM_MAX = 0.5, 40.0   # times the whole-travel fit
_PAN_START = 6        # px a finger must move on empty space before it pans
_MAX_PATH_POINTS = 500_000   # a bigger program isn't drawn on the map (memory)


class ZoneMap(QWidget):
    zoneSelected = Signal(int)                          # -1: none
    zoneEdited = Signal(int, float, float, float, float)  # index, x_min, x_max, y_min, y_max
    zoneDrawn = Signal(float, float, float, float)      # x_min, x_max, y_min, y_max

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(False)
        self._settings = zones.ZoneSettings()
        self._limits = {"X": (0.0, 500.0), "Y": (0.0, 500.0)}
        self._selected = -1
        self._spindle = None
        self._draw_mode = False
        self._drag = None      # ("move"|"corner"|"draw", data...)
        self._preview = None   # (x_min, x_max, y_min, y_max) while dragging
        self._scale = 1.0
        self._origin = QPointF()
        # View on top of the whole-travel fit: zoom factor and pan in px.
        self._zoom = 1.0
        self._pan = QPointF()
        self._pan_from = None   # (press position, pan then, started) while panning
        # The program's path in mm (built once per change, drawn through a
        # transform) and its moves that enter a zone.
        self._path = QPainterPath()
        self._hit_path = QPainterPath()
        self._show_path = True
        self.setAttribute(Qt.WA_AcceptTouchEvents)
        self.grabGesture(Qt.PinchGesture)

        bar = QWidget(self)
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for text, slot in (("Fit", self.fit), ("+", lambda: self.zoom_by(1.25)),
                           ("−", lambda: self.zoom_by(0.8))):
            button = QPushButton(text)
            button.setStyleSheet(BUTTON_STYLE + " QPushButton { font-weight: 700; }")
            button.setFixedSize(56 if text == "Fit" else 44, 36)
            button.clicked.connect(slot)
            row.addWidget(button)
        path_button = QPushButton("Path")
        path_button.setCheckable(True)
        path_button.setChecked(True)
        path_button.setToolTip("Show or hide the loaded program's path (red where it enters a zone)")
        path_button.setStyleSheet(BUTTON_STYLE + " QPushButton { font-weight: 700; }")
        path_button.setFixedSize(64, 36)
        path_button.toggled.connect(self.set_path_shown)
        row.insertWidget(0, path_button)
        self._path_button = path_button
        bar.adjustSize()
        self._bar = bar

    # -- inputs ---------------------------------------------------------

    def set_settings(self, settings):
        self._settings = settings
        if self._selected >= len(settings.zones):
            self._selected = -1
        self.update()

    def set_limits(self, limits):
        if limits and "X" in limits and "Y" in limits:
            self._limits = {"X": tuple(limits["X"]), "Y": tuple(limits["Y"])}
            self.update()

    def set_selected(self, index):
        self._selected = index
        self.update()

    def set_spindle(self, x, y):
        self._spindle = (x, y)
        self.update()

    def set_toolpath(self, points, hit_segments=()):
        """The loaded program's tool tip points (machine coordinates; empty
        without a program) and the indices of its segments (points i to
        i + 1) that enter a zone."""
        path, hits = QPainterPath(), QPainterPath()
        try:
            count = len(points)
        except TypeError:
            count = 0
        if 2 <= count <= _MAX_PATH_POINTS:
            last = None
            for x, y, *_z in points:
                x, y = float(x), float(y)
                if (x, y) == last:
                    continue        # a plunge or a Z-only move is a dot seen from the top
                if last is None:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
                last = (x, y)
            for i in sorted(int(i) for i in hit_segments if 0 <= int(i) < count - 1):
                (x0, y0, *_a), (x1, y1, *_b) = points[i], points[i + 1]
                hits.moveTo(float(x0), float(y0))
                # A vertical move into a zone still shows: a short tick.
                if (float(x0), float(y0)) == (float(x1), float(y1)):
                    hits.addEllipse(QPointF(float(x0), float(y0)), 0.8, 0.8)
                else:
                    hits.lineTo(float(x1), float(y1))
        self._path, self._hit_path = path, hits
        self.update()

    def set_path_shown(self, on):
        self._show_path = bool(on)
        if self._path_button.isChecked() != self._show_path:
            self._path_button.setChecked(self._show_path)
        self.update()

    def path_shown(self):
        return self._show_path

    def set_draw_mode(self, on):
        self._draw_mode = bool(on)
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        self.update()

    def draw_mode(self):
        return self._draw_mode

    # -- geometry -------------------------------------------------------

    def _extent(self):
        """The area shown: the travel, grown to every zone."""
        (x0, x1), (y0, y1) = self._limits["X"], self._limits["Y"]
        for z in self._settings.zones:
            x0, x1 = min(x0, z.x_min), max(x1, z.x_max)
            y0, y1 = min(y0, z.y_min), max(y1, z.y_max)
        return x0, x1, y0, y1

    def _layout(self):
        x0, x1, y0, y1 = self._extent()
        w = max(1.0, self.width() - 2 * _MARGIN)
        h = max(1.0, self.height() - 2 * _MARGIN - _LEGEND_H)
        self._scale = min(w / max(x1 - x0, 1.0), h / max(y1 - y0, 1.0))
        # Centred; Y up, as on the machine.
        cx = _MARGIN + (w - (x1 - x0) * self._scale) / 2.0
        cy = _MARGIN + (h + (y1 - y0) * self._scale) / 2.0
        origin = QPointF(cx - x0 * self._scale, cy + y0 * self._scale)
        # Zoom about the map's centre, then pan.
        centre = QPointF(_MARGIN + w / 2.0, _MARGIN + h / 2.0)
        self._scale *= self._zoom
        self._origin = centre + (origin - centre) * self._zoom + self._pan

    # -- zoom / pan -----------------------------------------------------

    def fit(self):
        """Show the whole travel (and every zone) again."""
        self._zoom = 1.0
        self._pan = QPointF()
        self.update()

    def zoom_by(self, factor, around=None):
        """Zoom by `factor`, keeping the point under `around` (px; the
        middle of the map when None) where it is."""
        self._layout()
        if around is None:
            around = QPointF(self.width() / 2.0, (self.height() - _LEGEND_H) / 2.0)
        anchor = self._to_mm(around)
        self._zoom = min(_ZOOM_MAX, max(_ZOOM_MIN, self._zoom * factor))
        self._layout()
        self._pan += around - self._to_px(*anchor)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._bar.move(self.width() - self._bar.width() - 8, 8)

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120.0
        if steps:
            self.zoom_by(1.15 ** steps, event.position())

    def event(self, event):
        if event.type() == QEvent.Gesture:
            pinch = event.gesture(Qt.PinchGesture)
            if pinch is not None:
                # A pinch is not a drag: drop what the first finger started.
                self._drag = self._preview = self._pan_from = None
                factor = pinch.scaleFactor()
                if factor > 0:
                    self.zoom_by(factor, self.mapFromGlobal(pinch.centerPoint().toPoint()).toPointF())
                event.accept()
                return True
        return super().event(event)

    def _to_px(self, x, y):
        return QPointF(self._origin.x() + x * self._scale, self._origin.y() - y * self._scale)

    def _to_mm(self, pos):
        return ((pos.x() - self._origin.x()) / self._scale,
                (self._origin.y() - pos.y()) / self._scale)

    def _rect_px(self, x_min, x_max, y_min, y_max):
        return QRectF(self._to_px(x_min, y_max), self._to_px(x_max, y_min)).normalized()

    def _snap(self, x, y, free, skip=-1):
        """(x, y) snapped to nearby edges, else to the 1 mm grid."""
        if free:
            return x, y
        tolerance = _SNAP_PIXELS / max(self._scale, 1e-6)
        xs = list(self._limits["X"])
        ys = list(self._limits["Y"])
        for i, z in enumerate(self._settings.zones):
            if i != skip:
                xs += [z.x_min, z.x_max]
                ys += [z.y_min, z.y_max]
        sx = min(xs, key=lambda v: abs(v - x))
        sy = min(ys, key=lambda v: abs(v - y))
        x = sx if abs(sx - x) <= tolerance else round(x / _GRID_STEP) * _GRID_STEP
        y = sy if abs(sy - y) <= tolerance else round(y / _GRID_STEP) * _GRID_STEP
        return x, y

    def _zone_at(self, pos):
        # Last drawn is on top: search backwards.
        for i in range(len(self._settings.zones) - 1, -1, -1):
            z = self._settings.zones[i]
            if self._rect_px(z.x_min, z.x_max, z.y_min, z.y_max).adjusted(-4, -4, 4, 4).contains(pos):
                return i
        return -1

    def _corner_at(self, pos):
        if not 0 <= self._selected < len(self._settings.zones):
            return None
        z = self._settings.zones[self._selected]
        for cx, cy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            p = self._to_px(z.x_max if cx else z.x_min, z.y_max if cy else z.y_min)
            if abs(p.x() - pos.x()) <= _GRAB and abs(p.y() - pos.y()) <= _GRAB:
                return cx, cy
        return None

    # -- mouse / touch --------------------------------------------------

    def mousePressEvent(self, event):
        self._layout()
        pos = event.position()
        if event.button() in (Qt.MiddleButton, Qt.RightButton):
            self._pan_from = (pos, QPointF(self._pan), True)
            return
        if event.button() != Qt.LeftButton:
            return
        free = bool(event.modifiers() & Qt.ShiftModifier)
        x, y = self._snap(*self._to_mm(pos), free)
        if self._draw_mode:
            self._drag = ("draw", x, y)
            self._preview = (x, x, y, y)
            return
        corner = self._corner_at(pos)
        if corner is not None:
            self._drag = ("corner", corner)
            z = self._settings.zones[self._selected]
            self._preview = (z.x_min, z.x_max, z.y_min, z.y_max)
            return
        index = self._zone_at(pos)
        if index != self._selected:
            self._selected = index
            self.zoneSelected.emit(index)
        if index >= 0:
            z = self._settings.zones[index]
            mx, my = self._to_mm(pos)
            self._drag = ("move", mx - z.x_min, my - z.y_min)
            self._preview = (z.x_min, z.x_max, z.y_min, z.y_max)
        else:
            # Empty space: a tap deselects (above), a drag pans.
            self._pan_from = (pos, QPointF(self._pan), False)
        self.update()

    def mouseMoveEvent(self, event):
        if self._pan_from is not None:
            start, pan, started = self._pan_from
            delta = event.position() - start
            if started or abs(delta.x()) + abs(delta.y()) >= _PAN_START:
                self._pan_from = (start, pan, True)
                self._pan = pan + delta
                self.update()
            return
        if self._drag is None:
            return
        free = bool(event.modifiers() & Qt.ShiftModifier)
        mx, my = self._to_mm(event.position())
        kind = self._drag[0]
        if kind == "draw":
            x, y = self._snap(mx, my, free)
            x0, y0 = self._drag[1], self._drag[2]
            self._preview = (min(x0, x), max(x0, x), min(y0, y), max(y0, y))
        elif kind == "corner":
            cx, cy = self._drag[1]
            x, y = self._snap(mx, my, free, skip=self._selected)
            x_min, x_max, y_min, y_max = self._preview
            if cx:
                x_max = max(x, x_min + _MIN_SIZE)
            else:
                x_min = min(x, x_max - _MIN_SIZE)
            if cy:
                y_max = max(y, y_min + _MIN_SIZE)
            else:
                y_min = min(y, y_max - _MIN_SIZE)
            self._preview = (x_min, x_max, y_min, y_max)
        elif kind == "move":
            z = self._settings.zones[self._selected]
            # Snap the zone's lower-left corner, keep its size.
            x, y = self._snap(mx - self._drag[1], my - self._drag[2], free, skip=self._selected)
            self._preview = (x, x + z.width, y, y + z.depth)
        self.update()

    def mouseReleaseEvent(self, event):
        self._pan_from = None
        if self._drag is None:
            return
        kind, preview = self._drag[0], self._preview
        self._drag = self._preview = None
        if preview is not None:
            x_min, x_max, y_min, y_max = (round(v, 3) for v in preview)
            if kind == "draw":
                if x_max - x_min >= _MIN_SIZE and y_max - y_min >= _MIN_SIZE:
                    self.zoneDrawn.emit(x_min, x_max, y_min, y_max)
            else:
                z = self._settings.zones[self._selected]
                if (x_min, x_max, y_min, y_max) != (z.x_min, z.x_max, z.y_min, z.y_max):
                    self.zoneEdited.emit(self._selected, x_min, x_max, y_min, y_max)
        self.update()

    # -- painting -------------------------------------------------------

    def paintEvent(self, _event):
        self._layout()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(APP_BG))

        (x0, x1), (y0, y1) = self._limits["X"], self._limits["Y"]
        travel = self._rect_px(x0, x1, y0, y1)
        painter.fillRect(travel, QColor(PANEL_BG))
        self._draw_grid(painter, x0, x1, y0, y1)
        painter.setPen(QPen(QColor(BORDER), 1.5))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(travel)

        small = QFont(self.font())
        small.setPointSizeF(9)
        painter.setFont(small)
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(QRectF(travel.left(), travel.bottom() + 4, 120, 18),
                         Qt.AlignLeft | Qt.AlignTop, f"X {x0:.1f}")
        painter.drawText(QRectF(travel.right() - 120, travel.bottom() + 4, 120, 18),
                         Qt.AlignRight | Qt.AlignTop, f"X {x1:.1f}")
        painter.drawText(QRectF(travel.left() - _MARGIN, travel.bottom() - 18, _MARGIN - 4, 18),
                         Qt.AlignRight | Qt.AlignVCenter, f"Y {y0:.0f}")
        painter.drawText(QRectF(travel.left() - _MARGIN, travel.top(), _MARGIN - 4, 18),
                         Qt.AlignRight | Qt.AlignVCenter, f"Y {y1:.0f}")


        for i, z in enumerate(self._settings.zones):
            rect = (self._preview if i == self._selected and self._preview is not None
                    and self._drag and self._drag[0] != "draw"
                    else (z.x_min, z.x_max, z.y_min, z.y_max))
            self._draw_zone(painter, z, rect, i == self._selected)

        if self._show_path and not self._path.isEmpty():
            self._draw_path(painter)

        if self._drag and self._drag[0] == "draw" and self._preview is not None:
            painter.setPen(QPen(QColor(ACCENT), 2, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self._rect_px(*self._preview))

        if self._spindle is not None:
            p = self._to_px(*self._spindle)
            painter.setPen(QPen(QColor(ZONE_SPINDLE_COLOR), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(p, 9, 9)
            painter.drawLine(QPointF(p.x() - 5, p.y()), QPointF(p.x() + 5, p.y()))
            painter.drawLine(QPointF(p.x(), p.y() - 5), QPointF(p.x(), p.y() + 5))

        # Title and legend strips last, on their own background, pinned to
        # the widget: zoomed in, the map runs under them.
        top_band = 44 if self._draw_mode else 26
        painter.fillRect(QRectF(0, 0, self.width(), top_band), QColor(APP_BG))
        painter.fillRect(QRectF(0, self.height() - _LEGEND_H, self.width(), _LEGEND_H), QColor(APP_BG))
        painter.setFont(small)
        painter.setPen(QColor(TEXT_MUTED))
        title = f"Machine travel {x1 - x0:.1f} × {y1 - y0:.1f} mm"
        if abs(self._zoom - 1.0) > 1e-6:
            title += f"   ×{self._zoom:.1f}"
        painter.drawText(QRectF(12, 4, self.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, title)
        if self._draw_mode:
            painter.setPen(QColor(ACCENT))
            painter.drawText(QRectF(12, 24, self.width() - 24, 18),
                             Qt.AlignLeft | Qt.AlignVCenter, "Drag to draw a zone")
        self._draw_legend(painter)
        painter.end()

    def _draw_path(self, painter):
        """The program's path over the zones, its zone hits in red on top;
        mm to px by a transform, with cosmetic pens (always 1.5 / 3 px)."""
        painter.save()
        painter.setTransform(QTransform(self._scale, 0, 0, -self._scale,
                                        self._origin.x(), self._origin.y()))
        painter.setBrush(Qt.NoBrush)
        pen = QPen(QColor(TOOLPATH_FEED_COLOR), 1.5)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawPath(self._path)
        if not self._hit_path.isEmpty():
            pen = QPen(QColor(TOOLPATH_OUT_OF_BOUNDS_COLOR), 3)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawPath(self._hit_path)
        painter.restore()

    def _draw_grid(self, painter, x0, x1, y0, y1):
        # A minor line every 10 mm (or more when they'd be too dense),
        # a major one every 5 minor.
        minor = 10.0
        while minor * self._scale < 8:
            minor *= 5
        major = minor * 5
        for step, color in ((minor, GRID_MINOR_COLOR), (major, GRID_MAJOR_COLOR)):
            pen = QPen(QColor(color), 1)
            pen.setCosmetic(True)
            painter.setPen(pen)
            x = (x0 // step + 1) * step
            while x < x1:
                painter.drawLine(self._to_px(x, y0), self._to_px(x, y1))
                x += step
            y = (y0 // step + 1) * step
            while y < y1:
                painter.drawLine(self._to_px(x0, y), self._to_px(x1, y))
                y += step

    def _draw_zone(self, painter, zone, rect, selected):
        r = self._rect_px(*rect)
        color = QColor(ZONE_COLORS[zone.kind])
        if zone.enabled:
            fill = QColor(color)
            fill.setAlphaF(ZONE_FILL_OPACITY)
            painter.fillRect(r, fill)
            hatch = QBrush(color, Qt.BDiagPattern)
            painter.fillRect(r, hatch)
            painter.setPen(QPen(color, 2))
        else:
            painter.setPen(QPen(QColor(DISABLED_TEXT), 1.5, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(r)
        self._draw_vise_opening(painter, zone, color)

        # The name, turned along a tall narrow zone.
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(10 if min(r.width(), r.height()) > 40 else 8)
        painter.setFont(font)
        painter.setPen(QColor(TEXT_STRONG if zone.enabled else DISABLED_TEXT))
        painter.save()
        painter.translate(r.center())
        if r.height() > r.width() * 1.5:
            painter.rotate(-90)
            box = QRectF(-r.height() / 2, -r.width() / 2, r.height(), r.width())
        else:
            box = QRectF(-r.width() / 2, -r.height() / 2, r.width(), r.height())
        painter.drawText(box, Qt.AlignCenter, zone.name)
        painter.restore()

        if selected:
            painter.setPen(QPen(QColor(ACCENT), 2))
            painter.drawRect(r.adjusted(-2, -2, 2, 2))
            painter.setBrush(QColor(ACCENT))
            for corner in (r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()):
                painter.drawEllipse(corner, _HANDLE / 1.3, _HANDLE / 1.3)

    def _draw_vise_opening(self, painter, zone, color):
        """A vise's opening as a gap in the zone (the tool may go down
        there, to the jaw floor), its parallels and the stock it holds."""
        layout = zones.vise_layout(zone)
        if layout is None or zone.vise_opening <= 0:
            return
        gap = self._rect_px(*layout.opening_rect())
        painter.fillRect(gap, QColor(PANEL_BG))
        painter.setPen(QPen(color if zone.enabled else QColor(DISABLED_TEXT), 1.5, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(gap)
        parallel_color = QColor(ZONE_PARALLEL_COLOR)
        for rect in zones.parallel_rects(zone):
            painter.fillRect(self._rect_px(*rect[:4]), parallel_color)
        stock = zones.stock_rect(zone)
        if stock is not None:
            stock_color = QColor(ZONE_STOCK_COLOR)
            painter.setPen(QPen(stock_color, 1.5))
            stock_color.setAlphaF(0.45)
            painter.setBrush(stock_color)
            painter.drawRect(self._rect_px(*stock[:4]))
            painter.setBrush(Qt.NoBrush)

    def _draw_legend(self, painter):
        font = QFont(self.font())
        font.setPointSizeF(9)
        painter.setFont(font)
        x = _MARGIN
        y = self.height() - _LEGEND_H + 6
        items = [(zones.KINDS[k][0], ZONE_COLORS[k], "fill") for k in zones.KINDS]
        items += [("Off", DISABLED_TEXT, "dash"), ("Spindle", ZONE_SPINDLE_COLOR, "dot")]
        if self._show_path and not self._path.isEmpty():
            items.append(("Path", TOOLPATH_FEED_COLOR, "line"))
            if not self._hit_path.isEmpty():
                items.append(("Enters a zone", TOOLPATH_OUT_OF_BOUNDS_COLOR, "line"))
        for label, color, style in items:
            swatch = QRectF(x, y, 14, 14)
            if style == "fill":
                fill = QColor(color)
                fill.setAlphaF(ZONE_FILL_OPACITY)
                painter.fillRect(swatch, fill)
                painter.fillRect(swatch, QBrush(QColor(color), Qt.BDiagPattern))
                painter.setPen(QPen(QColor(color), 1.5))
                painter.drawRect(swatch)
            elif style == "dash":
                painter.setPen(QPen(QColor(color), 1.5, Qt.DashLine))
                painter.setBrush(Qt.NoBrush)
                painter.drawRect(swatch)
            elif style == "line":
                painter.setPen(QPen(QColor(color), 3))
                painter.drawLine(QPointF(x, y + 7), QPointF(x + 14, y + 7))
            else:
                painter.setPen(QPen(QColor(color), 2))
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(swatch.center(), 6, 6)
            painter.setPen(QColor(TEXT_COLOR))
            width = painter.fontMetrics().horizontalAdvance(label)
            painter.drawText(QRectF(x + 19, y - 2, width + 4, 18), Qt.AlignLeft | Qt.AlignVCenter, label)
            x += 19 + width + 16

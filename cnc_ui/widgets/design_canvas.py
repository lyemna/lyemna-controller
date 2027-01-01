# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The part designer's 2D drawing (left column while designing): the plate
seen from the top, every feature's outline in its colour, the selected one
highlighted with its size.

Touch-first: a tap selects the feature under it, or, in place mode, places
a point snapped to the grid or to a key point (plate corners, edge middles
and centre; features' centres and corners). A drag pans; the wheel, or
the + / - buttons, zoom; Fit shows the whole plate.
"""

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QWidget

from ..nccam import design_geometry
from ..theme import (
    ACCENT,
    APP_BG,
    BUTTON_STYLE,
    COMBO_STYLE,
    GRID_MAJOR_COLOR,
    GRID_MINOR_COLOR,
    NCCAM_FEATURE_COLORS,
    NCCAM_PART_COLOR,
    TEXT_COLOR,
    TEXT_MUTED,
    UI_ORANGE,
)

_TAP_PIXELS = 8
_SNAP_PIXELS = 14
SNAP_STEPS = (0.0, 0.5, 1.0, 5.0, 10.0)


def _inside(point, ring):
    """Even-odd point-in-polygon."""
    x, y = point
    a, b = ring, np.roll(ring, -1, axis=0)
    crossing = ((a[:, 1] <= y) & (b[:, 1] > y)) | ((b[:, 1] <= y) & (a[:, 1] > y))
    if not crossing.any():
        return False
    xs = a[crossing, 0] + (y - a[crossing, 1]) * (b[crossing, 0] - a[crossing, 0]) / (b[crossing, 1] - a[crossing, 1])
    return bool(np.count_nonzero(xs > x) % 2)


def key_points(shape):
    """Where other shapes can snap to: centre, corners, end centres."""
    k = shape.params
    if shape.kind == "slot":
        return [(k["x1"], k["y1"]), (k["x2"], k["y2"]), design_geometry.shape_center(shape)]
    if shape.kind == "polyline":
        return [tuple(p[:2]) for p in k["points"]]
    points = [design_geometry.shape_center(shape)]
    if shape.kind in ("rect", "polygon"):
        ring = design_geometry.shape_ring(shape) if shape.kind == "polygon" else None
        if shape.kind == "rect":
            cx, cy, w, d = k["cx"], k["cy"], k["width"], k["depth"]
            a = math.radians(k.get("angle", 0.0))
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                x, y = sx * w / 2, sy * d / 2
                points.append((cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)))
        else:
            points += [tuple(p) for p in ring]
    return points


class DesignCanvas(QWidget):
    featurePicked = Signal(int)         # index, -1 for none
    pointPicked = Signal(float, float)  # a placed point (mm), snapped

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 200)
        self.setMouseTracking(True)
        self._design = None
        self._selected = -1
        self._place = False
        self._snap = 1.0
        self._scale = 2.0               # px per mm
        self._origin = QPointF(40, 40)  # where (0, 0) is drawn, px from bottom-left
        self._press = None
        self._pan_from = None
        self._marker = None             # snapped point under the finger (mm)
        self._fitted = False

        bar = QWidget(self)
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for text, slot in (("Fit", self.fit), ("+", lambda: self._zoom(1.25)), ("−", lambda: self._zoom(0.8))):
            button = QPushButton(text)
            button.setStyleSheet(BUTTON_STYLE + " QPushButton { font-weight: 700; }")
            button.setFixedSize(44 if text != "Fit" else 56, 36)
            button.clicked.connect(slot)
            row.addWidget(button)
        self._snap_combo = QComboBox()
        self._snap_combo.setStyleSheet(COMBO_STYLE)
        self._snap_combo.setFixedHeight(36)
        for step in SNAP_STEPS:
            self._snap_combo.addItem("Snap off" if step == 0 else f"Snap {step:g} mm", step)
        self._snap_combo.setCurrentIndex(SNAP_STEPS.index(1.0))
        self._snap_combo.currentIndexChanged.connect(
            lambda _i: setattr(self, "_snap", self._snap_combo.currentData()))
        row.addWidget(self._snap_combo)
        bar.adjustSize()
        self._bar = bar

    # -- content ---------------------------------------------------------

    def set_design(self, design, selected=-1):
        self._design = design
        self._selected = selected
        if not self._fitted and self.width() > 0:
            self.fit()
        self.update()

    def set_place_mode(self, on):
        """Next taps place points (pointPicked) instead of selecting."""
        self._place = bool(on)
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        self._marker = None
        self.update()

    # -- view transform -------------------------------------------------

    def _to_screen(self, x, y):
        return QPointF(self._origin.x() + x * self._scale, self.height() - (self._origin.y() + y * self._scale))

    def _to_mm(self, pos):
        return ((pos.x() - self._origin.x()) / self._scale,
                (self.height() - pos.y() - self._origin.y()) / self._scale)

    def fit(self):
        if self._design is None or self.width() <= 0:
            return
        p = self._design.plate
        margin = 50
        self._scale = max(0.05, min((self.width() - 2 * margin) / p.width,
                                    (self.height() - 2 * margin - 40) / p.depth))
        self._origin = QPointF((self.width() - p.width * self._scale) / 2,
                               (self.height() - 40 - p.depth * self._scale) / 2)
        self._fitted = True
        self.update()

    def _zoom(self, factor, around=None):
        around = around or QPointF(self.width() / 2, self.height() / 2)
        x, y = self._to_mm(around)
        self._scale = max(0.05, min(200.0, self._scale * factor))
        self._origin = QPointF(around.x() - x * self._scale, self.height() - around.y() - y * self._scale)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._bar.move(8, 8)
        if not self._fitted:
            self.fit()

    # -- snapping --------------------------------------------------------

    def snap(self, x, y):
        """(x, y) moved to the nearest key point within reach, else to the
        grid step (no snap when off)."""
        reach = _SNAP_PIXELS / self._scale
        best, best_d = None, reach
        for px, py in self._key_points():
            dist = math.hypot(px - x, py - y)
            if dist <= best_d:
                best, best_d = (px, py), dist
        if best is not None:
            return best
        if self._snap > 0:
            return (round(x / self._snap) * self._snap, round(y / self._snap) * self._snap)
        return (round(x, 3), round(y, 3))

    def _key_points(self):
        if self._design is None:
            return []
        p = self._design.plate
        w, d = p.width, p.depth
        points = [(0, 0), (w, 0), (w, d), (0, d), (w / 2, 0), (w, d / 2), (w / 2, d), (0, d / 2), (w / 2, d / 2)]
        for i, f in enumerate(self._design.features):
            if not f.hidden:
                points += key_points(f.shape)
        return points

    # -- input -----------------------------------------------------------

    def mousePressEvent(self, event):
        self._press = event.position()
        self._pan_from = (event.position(), QPointF(self._origin))
        if self._place:
            self._marker = self.snap(*self._to_mm(event.position()))
            self.update()

    def mouseMoveEvent(self, event):
        if self._press is None:
            return
        moved = (event.position() - self._press).manhattanLength()
        if self._place:
            self._marker = self.snap(*self._to_mm(event.position()))
            self.update()
        elif moved > _TAP_PIXELS:
            start, origin = self._pan_from
            delta = event.position() - start
            self._origin = QPointF(origin.x() + delta.x(), origin.y() - delta.y())
            self.update()

    def mouseReleaseEvent(self, event):
        if self._press is None:
            return
        moved = (event.position() - self._press).manhattanLength()
        self._press = None
        if self._place:
            x, y = self.snap(*self._to_mm(event.position()))
            self._marker = None
            self.update()
            self.pointPicked.emit(float(x), float(y))
        elif moved <= _TAP_PIXELS:
            self.featurePicked.emit(self._pick(self._to_mm(event.position())))

    def wheelEvent(self, event):
        self._zoom(1.15 if event.angleDelta().y() > 0 else 1 / 1.15, event.position())

    def _pick(self, point):
        """The topmost (last) feature whose outline holds the point; close
        to an outline counts too (thin slots, small holes)."""
        if self._design is None:
            return -1
        reach = _SNAP_PIXELS / self._scale
        for i in range(len(self._design.features) - 1, -1, -1):
            f = self._design.features[i]
            for ring in design_geometry.feature_rings(f, self._design.plate):
                if _inside(point, ring):
                    return i
                if np.min(np.hypot(ring[:, 0] - point[0], ring[:, 1] - point[1])) <= reach:
                    return i
        return -1

    # -- drawing ---------------------------------------------------------

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(APP_BG))
        if self._design is None:
            painter.setPen(QColor(TEXT_MUTED))
            painter.drawText(self.rect(), Qt.AlignCenter, "New design")
            return
        self._draw_grid(painter)
        plate = self._design.plate
        corner = self._to_screen(0, plate.depth)
        size = (plate.width * self._scale, plate.depth * self._scale)
        plate_fill = QColor(NCCAM_PART_COLOR)
        plate_fill.setAlphaF(0.14)
        painter.setPen(QPen(QColor(TEXT_MUTED), 1.5))
        painter.setBrush(plate_fill)
        painter.drawRect(QRectF(corner.x(), corner.y(), *size))
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(QRectF(corner.x(), corner.y() - 22, size[0], 20), Qt.AlignCenter,
                         f"{plate.width:g} × {plate.depth:g} × {plate.thickness:g} mm")
        for i, f in enumerate(self._design.features):
            self._draw_feature(painter, f, i == self._selected)
        if self._marker is not None:
            p = self._to_screen(*self._marker)
            painter.setPen(QPen(QColor(UI_ORANGE), 2))
            painter.drawLine(QPointF(p.x() - 10, p.y()), QPointF(p.x() + 10, p.y()))
            painter.drawLine(QPointF(p.x(), p.y() - 10), QPointF(p.x(), p.y() + 10))
            painter.drawText(QPointF(p.x() + 12, p.y() - 8), f"{self._marker[0]:g}, {self._marker[1]:g}")
        painter.end()

    def _draw_grid(self, painter):
        step = 10.0
        while step * self._scale < 12:
            step *= 5
        x0, y0 = self._to_mm(QPointF(0, self.height()))
        x1, y1 = self._to_mm(QPointF(self.width(), 0))
        for major in (False, True):
            s = step * (10 if major else 1)
            painter.setPen(QPen(QColor(GRID_MAJOR_COLOR if major else GRID_MINOR_COLOR), 1))
            x = math.floor(x0 / s) * s
            while x <= x1:
                p = self._to_screen(x, 0)
                painter.drawLine(QPointF(p.x(), 0), QPointF(p.x(), self.height()))
                x += s
            y = math.floor(y0 / s) * s
            while y <= y1:
                p = self._to_screen(0, y)
                painter.drawLine(QPointF(0, p.y()), QPointF(self.width(), p.y()))
                y += s

    def _draw_feature(self, painter, feature, selected):
        color = QColor(NCCAM_FEATURE_COLORS.get(feature.kind, TEXT_COLOR))
        fill = QColor(color)
        fill.setAlphaF(0.08 if feature.hidden else 0.28)
        width = 3.0 if selected else 1.6
        pen = QPen(QColor(ACCENT) if selected else color, width, Qt.DashLine if feature.hidden else Qt.SolidLine)
        for ring in design_geometry.feature_rings(feature, self._design.plate):
            polygon = QPolygonF([self._to_screen(x, y) for x, y in ring])
            path = QPainterPath()
            path.addPolygon(polygon)
            path.closeSubpath()
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush if feature.kind == "outline" else fill)
            painter.drawPath(path)
        if selected:
            lo = np.min([r.min(axis=0) for r in design_geometry.feature_rings(feature, self._design.plate)], axis=0)
            hi = np.max([r.max(axis=0) for r in design_geometry.feature_rings(feature, self._design.plate)], axis=0)
            top_left = self._to_screen(lo[0], hi[1])
            painter.setPen(QColor(TEXT_COLOR))
            painter.drawText(QPointF(top_left.x(), top_left.y() - 6),
                             f"{hi[0] - lo[0]:.2f} × {hi[1] - lo[1]:.2f} mm")

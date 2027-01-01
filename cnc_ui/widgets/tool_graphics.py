# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Flat drawings of tools from the tool library: list and picker icons, and
the side view in the bit and holder editors.

Both are drawn from the same outlines the 3D views revolve
(tool_library.tool_outlines), so an icon always shows the bit's real
shape - a ball nose, a V angle, a holder's taper - and a new bit type
needs no new artwork."""

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from .. import tool_library as tl
from ..theme import (
    APP_BG,
    BORDER,
    GRID_MAJOR_COLOR,
    GRID_MINOR_COLOR,
    TEXT_MUTED,
    TOOL_FLUTE_COLOR,
    TOOL_HOLDER_COLOR,
    TOOL_SHANK_COLOR,
)

PART_COLORS = {"flute": TOOL_FLUTE_COLOR, "shank": TOOL_SHANK_COLOR, "holder": TOOL_HOLDER_COLOR}


def _bounds(parts):
    radius = max((r for _p, outline in parts for r, _z in outline), default=1.0)
    top = max((z for _p, outline in parts for _r, z in outline), default=1.0)
    return max(radius, 1e-3), max(top, 1e-3)


def paint_parts(painter, rect, parts, max_height=None):
    """Draw `parts` ([(part, outline)]) as a side view in `rect`: tip at the
    bottom, centred, as large as fits. `max_height` (mm) crops a tall
    holder so the bit stays readable in a small icon. Returns mm -> px."""
    if not parts:
        return 1.0
    radius, top = _bounds(parts)
    if max_height is not None and max_height < top:
        top = max_height
        # Only what shows sets the width: a wide holder above the crop
        # must not shrink the bit.
        radius = max((r for _p, outline in parts for r, z in outline if z <= top), default=radius)
        radius = max(radius, 1e-3)
    scale = min(rect.width() / (2 * radius), rect.height() / top)
    cx = rect.center().x()
    bottom = rect.bottom()
    painter.save()
    painter.setClipRect(rect)
    painter.setRenderHint(QPainter.Antialiasing)
    # The holder last: the shank goes up inside it, as on the machine.
    order = {"shank": 0, "flute": 1, "holder": 2}
    for part, outline in sorted(parts, key=lambda p: order.get(p[0], 3)):
        right = [QPointF(cx + r * scale, bottom - z * scale) for r, z in outline]
        left = [QPointF(cx - r * scale, bottom - z * scale) for r, z in reversed(outline)]
        polygon = QPolygonF(right + left)
        color = QColor(PART_COLORS.get(part, TOOL_SHANK_COLOR))
        span = max(1.0, max(r for r, _z in outline) * scale)
        # Light from the left, like a turned part: reads as round.
        shade = QLinearGradient(cx - span, 0, cx + span, 0)
        shade.setColorAt(0.0, color.lighter(135))
        shade.setColorAt(0.45, color)
        shade.setColorAt(1.0, color.darker(160))
        painter.setBrush(shade)
        painter.setPen(QPen(color.darker(190), 1.0))
        painter.drawPolygon(polygon)
    painter.restore()
    return scale


def cutter_parts(cutter):
    return tl.cutter_outlines(cutter)


def holder_parts(holder):
    return [("holder", tl.holder_outline(holder))]


def _pixmap(parts, size, max_height=None):
    return _cached_pixmap(tuple((p, tuple(o)) for p, o in parts), size, max_height)


# Bits and holders are frozen (hashable), and a big imported library shows
# the same icons in the list, the combos and the tool table.
@lru_cache(maxsize=4096)
def _cached_pixmap(parts, size, max_height):
    pixmap = QPixmap(QSize(size, size))
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    margin = max(1.0, size * 0.06)
    paint_parts(painter, QRectF(margin, margin, size - 2 * margin, size - 2 * margin),
                parts, max_height)
    painter.end()
    return pixmap


def _icon_height(cutter):
    """How much of a bit an icon shows: the cutting end, where the types
    differ (a whole 6 x 60 mm bit is a thin line at 32 px). Probes and
    torches are short and wide enough to show whole."""
    if cutter.type in ("probe", "plasma", "laser"):
        return None
    return min(cutter.overall_length, max(3.0 * cutter.diameter, 1.0))


def cutter_icon(cutter, size=40):
    return QIcon(_pixmap(cutter_parts(cutter), size, _icon_height(cutter)))


def holder_icon(holder, size=40):
    return QIcon(_pixmap(holder_parts(holder), size))


def type_icon(type_key, size=40):
    """A typical bit of the type, for the New bit picker."""
    return cutter_icon(tl.new_cutter(type_key), size)


def tool_icon(cutter, holder, stickout, size=40):
    """Bit in its holder; tall holders are cropped to keep the bit large."""
    parts = tl.tool_outlines(cutter, holder, stickout)
    if holder is None:
        return cutter_icon(cutter, size)
    return QIcon(_pixmap(parts, size, max_height=stickout + 20.0))


class ToolPreview(QWidget):
    """Side view on a millimetre grid, tip on the bottom line, like a
    drawing: the bit, its holder, or both. A scale note says what one big
    square is."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._parts = []
        self._opacity = 1.0
        self.setMinimumSize(180, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_parts(self, parts):
        self._parts = list(parts or [])
        self.update()

    def set_opacity(self, opacity):
        """The tool as see-through as in the 3D views (grid shows through)."""
        self._opacity = min(1.0, max(0.0, float(opacity)))
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(APP_BG))
        painter.setPen(QPen(QColor(BORDER), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        area = QRectF(self.rect()).adjusted(16, 16, -16, -28)
        if not self._parts:
            return
        radius, top = _bounds(self._parts)
        scale = min(area.width() / (2 * radius), area.height() / top)
        step = _grid_step(scale)
        cx = area.center().x()
        bottom = area.bottom()
        # Grid from the tool's axis and tip, so lines fall on real sizes.
        for minor, color in ((True, GRID_MINOR_COLOR), (False, GRID_MAJOR_COLOR)):
            spacing = step * (1 if minor else 5) * scale
            if spacing < 4:
                continue
            painter.setPen(QPen(QColor(color), 1))
            x = cx % spacing
            while x < self.width():
                painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))
                x += spacing
            y = bottom % spacing
            while y < self.height():
                painter.drawLine(QPointF(0, y), QPointF(self.width(), y))
                y += spacing
        painter.setPen(QPen(QColor(TEXT_MUTED), 1))
        painter.drawLine(QPointF(cx, 0), QPointF(cx, self.height()))
        painter.drawLine(QPointF(0, bottom), QPointF(self.width(), bottom))
        painter.setOpacity(self._opacity)
        paint_parts(painter, area, self._parts)
        painter.setOpacity(1.0)
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(QRectF(8, self.height() - 22, self.width() - 16, 18),
                         Qt.AlignRight | Qt.AlignVCenter, f"□ = {step * 5:g} mm")


def _grid_step(scale):
    """A minor grid step (mm) of at least about 6 px."""
    for step in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50):
        if step * scale >= 6:
            return step
    return 100

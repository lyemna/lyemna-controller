# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
import math

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from ..radial_menu_config import load_pages
from ..theme import (
    ACCENT,
    BORDER,
    PANEL_BG,
    TEXT_COLOR,
    ACCENT_TEXT,
    RADIAL_PAGE_COLORS,
    TEXT_STRONG,
)
from .icons import icon as _icon


# Action id -> (label, icon file, handler attribute name on Viewport3DWidget).
# The handler is looked up and called with no arguments when a segment is
# picked, except "load" which opens the file picker (also no arguments).
ACTIONS = {
    "none": ("-", None, None),
    "play": ("Play", "play.svg", "play"),
    "pause": ("Pause", "pause.svg", "pause"),
    "stop": ("Stop", "stop.svg", "stop"),
    "load": ("Load", "folder.svg", "_pick_and_load_gcode"),
    "view_top": ("Top", None, lambda vp: vp.set_camera_view("Top")),
    "view_front": ("Front", None, lambda vp: vp.set_camera_view("Front")),
    "view_side": ("Side", None, lambda vp: vp.set_camera_view("Side")),
    "view_perspective": ("Perspective", None, lambda vp: vp.set_camera_view("Perspective")),
    "nav_orbit": ("Orbit", "orbit.svg", lambda vp: vp.set_nav_mode("Orbit")),
    "nav_pan": ("Pan", "pan.svg", lambda vp: vp.set_nav_mode("Pan")),
    "nav_zoom": ("Zoom", "zoom.svg", lambda vp: vp.set_nav_mode("Zoom")),
    "nav_fit": ("Fit", "fit.svg", lambda vp: vp.fit_view()),
}

_DIRECTIONS = ("top", "right", "bottom", "left")
_DIRECTION_ANGLES = {  # degrees, 0 = up, clockwise, matches on-screen layout
    "top": 270,
    "right": 0,
    "bottom": 90,
    "left": 180,
}

# One tint per page, cycled by index, so the hub's fill makes the active
# page identifiable at a glance without reading its label.
_PAGE_COLORS = RADIAL_PAGE_COLORS


def _page_color(index):
    return _PAGE_COLORS[index % len(_PAGE_COLORS)]


class RadialMenu(QWidget):
    """A 4-segment pie menu (top/right/bottom/left) with a center hub that
    cycles between configurable pages, opened centered on the cursor when
    the viewport is pressed with the "M" shortcut - modeled after
    Plasticity's radial menu.
    """

    actionTriggered = Signal(str)

    RADIUS = 120
    HUB_RADIUS = 34

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self._pages = load_pages()
        self._page_index = 0
        self._hover = None  # one of _DIRECTIONS, "hub", or None
        size = self.RADIUS * 2 + 8
        self.setFixedSize(size, size)

    def reload_config(self):
        self._pages = load_pages()
        self._page_index = 0

    def popup_at(self, global_pos):
        self._page_index = 0
        self._hover = None
        half = self.width() // 2
        self.move(global_pos - QPoint(half, half))
        self.show()
        self.raise_()
        self.activateWindow()

    def _current_page(self):
        if not self._pages:
            return {}
        return self._pages[self._page_index % len(self._pages)]

    def _segment_at(self, pos):
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        delta = QPointF(pos) - center
        dist = math.hypot(delta.x(), delta.y())
        if dist <= self.HUB_RADIUS:
            return "hub"
        if dist > self.RADIUS:
            return None

        angle = math.degrees(math.atan2(delta.y(), delta.x()))
        if angle < 0:
            angle += 360
        # Each direction owns a 90 degree wedge centered on its own angle.
        for direction, center_angle in _DIRECTION_ANGLES.items():
            diff = abs((angle - center_angle + 180) % 360 - 180)
            if diff <= 45:
                return direction
        return None

    def mouseMoveEvent(self, event):
        new_hover = self._segment_at(event.position())
        if new_hover != self._hover:
            self._hover = new_hover
            self.update()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            self.close()
            return

        segment = self._segment_at(event.position())
        if segment == "hub":
            self._cycle_page()
            return

        if segment in _DIRECTIONS:
            self._select_direction(segment)
            return

        self.close()

    def _select_direction(self, direction):
        """Activate one of the four directional segments - shared by a
        mouse click on that wedge and its matching arrow key."""
        action_id = self._current_page().get(direction, "none")
        self.close()
        if action_id and action_id != "none":
            self.actionTriggered.emit(action_id)

    def _cycle_page(self):
        if self._pages:
            self._page_index = (self._page_index + 1) % len(self._pages)
            self._hover = None
            self.update()

    _ARROW_KEY_DIRECTIONS = {
        Qt.Key_Up: "top",
        Qt.Key_Right: "right",
        Qt.Key_Down: "bottom",
        Qt.Key_Left: "left",
    }

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        elif event.key() == Qt.Key_M and not event.isAutoRepeat():
            # Pressing M again while the menu is already open cycles pages,
            # the same as clicking the center hub.
            self._cycle_page()
        elif event.key() in self._ARROW_KEY_DIRECTIONS and not event.isAutoRepeat():
            # Arrow keys activate the segment in that direction directly,
            # same as clicking it - a keyboard-only path to each action.
            self._select_direction(self._ARROW_KEY_DIRECTIONS[event.key()])
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        _ = event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        page = self._current_page()

        ring_rect = QRectF(
            center.x() - self.RADIUS, center.y() - self.RADIUS,
            self.RADIUS * 2, self.RADIUS * 2,
        )

        hub_rect = QRectF(
            center.x() - self.HUB_RADIUS, center.y() - self.HUB_RADIUS,
            self.HUB_RADIUS * 2, self.HUB_RADIUS * 2,
        )

        for direction, center_angle in _DIRECTION_ANGLES.items():
            # An annulus wedge (outer arc out, inner arc back), not a full
            # pie slice from the center point - otherwise each wedge's
            # opaque fill would paint straight through the hub area, and
            # the hub's own translucent fill would blend on top of that
            # instead of the popup's actual transparent background.
            start_angle = -(center_angle - 45)
            path = QPainterPath()
            path.arcMoveTo(ring_rect, start_angle)
            path.arcTo(ring_rect, start_angle, -90)
            path.arcTo(hub_rect, start_angle - 90, 90)
            path.closeSubpath()

            is_hover = self._hover == direction
            action_id = page.get(direction, "none")
            enabled = action_id and action_id != "none"

            if is_hover and enabled:
                painter.setBrush(QColor(ACCENT))
            else:
                painter.setBrush(QColor(PANEL_BG))
            painter.setPen(QPen(QColor(BORDER), 1.5))
            painter.drawPath(path)

            label, icon_file, _handler = ACTIONS.get(action_id, ACTIONS["none"])
            icon = _icon(icon_file) if enabled else None
            label_angle_rad = math.radians(center_angle)
            label_dist = (self.HUB_RADIUS + self.RADIUS) / 2.0
            label_pos = center + QPointF(
                math.cos(label_angle_rad) * label_dist,
                math.sin(label_angle_rad) * label_dist,
            )
            icon_color = QColor(TEXT_STRONG if is_hover and enabled else TEXT_COLOR)

            if icon is not None:
                icon_size = 22
                icon_rect = QRect(
                    int(label_pos.x() - icon_size / 2), int(label_pos.y() - icon_size - 2),
                    icon_size, icon_size,
                )
                pixmap = icon.pixmap(QSize(icon_size, icon_size))
                # Tint the icon to match the label's hover/enabled color
                # instead of drawing it in whatever color it was authored
                # in, so it reads consistently with the segment's state.
                tinted = QPixmap(pixmap.size())
                tinted.fill(Qt.transparent)
                tint_painter = QPainter(tinted)
                tint_painter.setCompositionMode(QPainter.CompositionMode_Source)
                tint_painter.drawPixmap(0, 0, pixmap)
                tint_painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
                tint_painter.fillRect(tinted.rect(), icon_color)
                tint_painter.end()
                painter.drawPixmap(icon_rect, tinted)
                text_top = label_pos.y() + 2
            else:
                text_top = label_pos.y() - 12

            painter.setPen(icon_color)
            font = QFont()
            font.setPointSize(10)
            font.setBold(True)
            painter.setFont(font)
            text_rect = QRectF(label_pos.x() - 50, text_top, 100, 24)
            painter.drawText(text_rect, Qt.AlignHCenter | Qt.AlignTop, label if enabled else "")

        hub_hover = self._hover == "hub"
        page_tint = QColor(_page_color(self._page_index % max(len(self._pages), 1)))
        page_tint.setAlpha(245 if hub_hover else 200)
        painter.setBrush(page_tint)
        painter.setPen(QPen(QColor(BORDER), 1.5))
        painter.drawEllipse(center, self.HUB_RADIUS, self.HUB_RADIUS)

        painter.setPen(QColor(ACCENT_TEXT))
        font = QFont()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        hub_text_rect = QRectF(
            center.x() - self.HUB_RADIUS, center.y() - self.HUB_RADIUS,
            self.HUB_RADIUS * 2, self.HUB_RADIUS * 2,
        )
        painter.drawText(hub_text_rect, Qt.AlignCenter | Qt.TextWordWrap, page.get("name", ""))

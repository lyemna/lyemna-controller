# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A square icon+label button whose whole fill color reflects Idle/Active/
Disabled state.

Shared component for fixedside.py's Main section (E-Stop, Reset), its
Spindle REV / STOP / FWD buttons, and any other button that wants the same
"icon, text label, live state" shape instead of a plain QPushButton.
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from ..theme import BORDER, BUTTON_BG, BUTTON_HOVER, DISABLED_BG, TEXT_COLOR
from .icons import icon as _icon


def _lighten(hex_color, amount=24):
    """A lighter version of hex_color, used to derive each state's hover
    shade from its own base fill instead of one flat hover color shared
    by every state - active E-Stop hovers a lighter red, idle hovers a
    lighter neutral, etc."""
    color = QColor(hex_color)
    return color.lighter(100 + amount).name()


class MainActionButton(QPushButton):
    """A fixed-size button: icon on top, text label below. The whole
    button fill reflects one of "idle"/"active"/"disabled" - call
    set_state() to update it - instead of a separate status dot.
    """

    def __init__(
        self,
        text,
        icon_name,
        size=(72, 72),
        icon_size=30,
        parent=None,
        color=BUTTON_BG,
        active_color=BUTTON_HOVER,
        border_color=BORDER,
    ):
        super().__init__(parent)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFixedSize(*size)
        self.setToolTip(text)

        # idle/active/disabled each get their own fill; hovering any of
        # them shows a lighter version of whatever that state's own fill
        # already is, rather than one flat hover color for every state.
        self._state_colors = {
            "idle": color,
            "active": active_color,
            "disabled": DISABLED_BG,
        }
        self._border_color = border_color

        content = QWidget(self)
        content.setAttribute(Qt.WA_TransparentForMouseEvents)
        # Without this, the child QLabels below can paint an opaque
        # background (from the platform style's default QPalette.Window,
        # depending on style) covering the whole button surface - since
        # content is sized to fill the entire button (see setGeometry
        # below), that hides the QPushButton's own stylesheet-drawn
        # background/border right beneath it.
        content.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(3, 4, 3, 4)
        content_layout.setSpacing(3)
        content_layout.setAlignment(Qt.AlignCenter)

        self._icon_label = QLabel()
        self._icon_label.setAlignment(Qt.AlignCenter)
        self._icon_label.setStyleSheet("background: transparent;")
        loaded_icon = _icon(icon_name)
        if loaded_icon is not None:
            self._icon_label.setPixmap(loaded_icon.pixmap(QSize(icon_size, icon_size)))
        content_layout.addWidget(self._icon_label, alignment=Qt.AlignHCenter)

        self._text_label = QLabel(text)
        self._text_label.setAlignment(Qt.AlignCenter)
        self._text_label.setWordWrap(True)
        self._text_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-size: 12px; background: transparent;"
        )
        content_layout.addWidget(self._text_label)

        content.setGeometry(0, 0, *size)

        self._state = None
        self.set_state("idle")

    def set_state(self, state):
        """state: "idle", "active", or "disabled" - anything else is
        treated as "idle". Restyles the whole button fill (not a
        separate status dot) plus a lighter hover shade of that same
        fill, and disables the button while "disabled"."""
        if state not in self._state_colors:
            state = "idle"
        # Callers driven by the bridge's poll repeat the same state often.
        if state == self._state:
            return
        self._state = state
        base = self._state_colors[state]
        hover = _lighten(base)
        self.setStyleSheet(
            "QPushButton {"
            f"background-color: {base}; border: 1px solid {self._border_color}; "
            "border-radius: 8px;"
            "}"
            f"QPushButton:hover {{ background-color: {hover}; }}"
        )
        self.setEnabled(state != "disabled")

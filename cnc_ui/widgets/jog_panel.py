# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QPushButton, QVBoxLayout

from ..theme import PANEL_STYLE, BUTTON_STYLE, TEXT_COLOR

# (axis letter, direction) for each jog button - only X/Y/Z are wired to the
# real machine; A+/A- stay in the layout but inert (no A axis in this build).
_JOG_AXES = {
    "Y+": ("Y", 1),
    "X-": ("X", -1),
    "X+": ("X", 1),
    "Y-": ("Y", -1),
    "Z+": ("Z", 1),
    "Z-": ("Z", -1),
}


class JogPanelWidget(QFrame):
    """Right control area with position readout and jog keys."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(PANEL_STYLE)
        self.bridge = None

        root = QVBoxLayout(self)
        root.setContentsMargins(3, 3, 3, 3)

        self.position_label = QLabel("Current Position   X: 0.000   Y: 0.000   Z: 0.000")
        self.position_label.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(self.position_label)

        grid = QGridLayout()
        buttons = {
            (0, 1): "Y+",
            (1, 0): "X-",
            (1, 1): ".",
            (1, 2): "X+",
            (2, 1): "Y-",
            (0, 4): "Z+",
            (1, 3): "A-",
            (1, 4): ".",
            (1, 5): "A+",
            (2, 4): "Z-",
        }
        self._jog_buttons = {}
        for (r, c), text in buttons.items():
            btn = QPushButton(text)
            btn.setStyleSheet(BUTTON_STYLE)
            grid.addWidget(btn, r, c)
            if text in _JOG_AXES:
                self._jog_buttons[text] = btn

        self.home_btn = QPushButton("Home")
        self.home_btn.setStyleSheet(BUTTON_STYLE)
        grid.addWidget(self.home_btn, 0, 6, 3, 1)

        root.addLayout(grid)

    def bind(self, bridge):
        """Wire the jog/home buttons and position readout to a LinuxCNCBridge."""
        self.bridge = bridge

        for label, (axis, direction) in _JOG_AXES.items():
            btn = self._jog_buttons[label]
            btn.pressed.connect(lambda axis=axis, direction=direction: bridge.jog_start(axis, direction))
            btn.released.connect(lambda axis=axis: bridge.jog_stop(axis))

        self.home_btn.clicked.connect(lambda: bridge.home(-1))
        bridge.positionChanged.connect(self._update_position)

    def _update_position(self, x, y, z):
        self.position_label.setText(f"Current Position   X: {x:.3f}   Y: {y:.3f}   Z: {z:.3f}")

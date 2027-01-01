# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The note shown at the top of the window when Ctrl + / Ctrl - / Ctrl 0
(or Settings > Interface) changes the UI zoom, or a layout change asks for
Desktop's size: the new size comes at the next start (Qt's scale is set
once, at start: ui_density.configure_environment), with a Restart now
button where restarting is safe (no LinuxCNC session). "applied" is for a
zoom back to the size the app already runs at.

It hides itself a few seconds after the last change. Made again for each
change by the main window, so a theme change's module reload gives it the
new colours.
"""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from ..theme import ACCENT, BUTTON_STYLE, PANEL_BG, TEXT_COLOR


class ZoomNote(QFrame):
    """'Zoom 110 %', or 'Zoom 110 % - from the next start [Restart now]'."""

    restartRequested = Signal()

    # Long enough to read it and reach Restart now; each new change starts
    # the time again.
    SHOW_MS = 5000

    def __init__(self, parent, percent, can_restart, applied=False):
        super().__init__(parent)
        self._applied = applied
        self.setObjectName("zoomNote")
        self.setStyleSheet(
            f"QFrame#zoomNote {{ background-color: {PANEL_BG}; border: 1px solid {ACCENT};"
            " border-radius: 8px; }"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 8, 8)
        row.setSpacing(12)
        self.label = QLabel(self._text(percent))
        self.label.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 14px; border: none;")
        row.addWidget(self.label)
        self.restart_btn = QPushButton("Restart now")
        self.restart_btn.setStyleSheet(BUTTON_STYLE + " QPushButton { padding: 4px 14px; }")
        self.restart_btn.setMinimumHeight(34)
        self.restart_btn.setToolTip("Close and start the controller again at this zoom")
        self.restart_btn.clicked.connect(self._on_restart)
        self.restart_btn.setVisible(can_restart)
        row.addWidget(self.restart_btn)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.SHOW_MS)
        self._timer.timeout.connect(self.hide)

    def _on_restart(self):
        self.restartRequested.emit()

    def _text(self, percent):
        if self._applied:
            return f"Zoom {percent} %"
        return f"Zoom {percent} %  -  the new size comes at the next start of the controller"

    def show_percent(self, percent):
        self.label.setText(self._text(percent))
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            self.move(max(0, (parent.width() - self.width()) // 2), 60)
        self.show()
        self.raise_()
        self._timer.start()

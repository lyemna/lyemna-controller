# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Design section's left column: the 2D drawing, or a plugin's 3D view
(Plugin.create_design_view), switched by the 2D | 3D switch of the right
column's panels (set_show_3d). The plugin's tools (create_design_tools,
e.g. Export STEP...) sit in the view's top-right corner. Without a plugin
view it is just the drawing.

The overlay sits over the views like the machine viewport's panels: a
child of this widget, raised above the stacked views.
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from ..theme import PANEL_STYLE

_MARGIN = 6


class DesignArea(QWidget):
    modeChanged = Signal(bool)      # True: the plugin's 3D view, False: the 2D drawing

    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._stack = QStackedWidget()
        self._stack.addWidget(canvas)
        layout.addWidget(self._stack)
        self._views = []
        self._show_3d = False

        self._bar = QFrame(self)
        self._bar.setStyleSheet(PANEL_STYLE)
        row = QHBoxLayout(self._bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._tools = QHBoxLayout()
        self._tools.setSpacing(8)
        row.addLayout(self._tools)
        self._bar.hide()

    # -- plugin widgets -----------------------------------------------------

    def add_view(self, view):
        self._views.append(view)
        self._stack.addWidget(view)
        self._update_bar()

    def remove_view(self, view):
        if view in self._views:
            if self._stack.currentWidget() is view:
                self.set_show_3d(False)
            self._views.remove(view)
            self._stack.removeWidget(view)
        self._update_bar()

    def add_tools(self, widget):
        self._tools.addWidget(widget)
        self._update_bar()

    def remove_tools(self, widget):
        self._tools.removeWidget(widget)
        self._update_bar()

    def view(self):
        return self._views[0] if self._views else None

    def _update_bar(self):
        if not self._views and self._show_3d:
            self.set_show_3d(False)
        self._bar.setVisible(self._tools.count() > 0)
        self._place_bar()

    def has_view(self):
        return bool(self._views)

    # -- 2D | 3D ------------------------------------------------------------

    def show_3d(self):
        return self._show_3d

    def set_show_3d(self, show):
        show = bool(show) and bool(self._views)
        if show == self._show_3d:
            return
        self._show_3d = show
        self._stack.setCurrentWidget(self._views[0] if show else self.canvas)
        self._place_bar()
        self.modeChanged.emit(show)

    # -- overlay ---------------------------------------------------------------

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_bar()

    def _place_bar(self):
        self._bar.adjustSize()
        self._bar.move(self.width() - self._bar.width() - _MARGIN, _MARGIN)
        self._bar.raise_()

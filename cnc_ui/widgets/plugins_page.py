# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Plugins page: one tab per running plugin that has a page (its
create_page). Plugins are installed and enabled in Settings > Plugins."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QStackedWidget, QTabWidget, QVBoxLayout, QWidget

from ..theme import BUTTON_STYLE, DISABLED_TEXT, TAB_STYLE, TEXT_COLOR, WIDE_BUTTON_PADDING


class PluginsPage(QWidget):
    # "Manage Plugins": open Settings > Plugins.
    settingsRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._manager = None
        self._pages = {}  # plugin id -> its tab widget

        root = QVBoxLayout(self)
        root.setContentsMargins(3, 3, 3, 3)
        self._stack = QStackedWidget()
        root.addWidget(self._stack)

        empty = QWidget()
        layout = QVBoxLayout(empty)
        layout.addStretch(1)
        title = QLabel("No active plugins")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        layout.addWidget(title)
        hint = QLabel("Install and enable plugins in Settings > Plugins.")
        hint.setAlignment(Qt.AlignCenter)
        hint.setStyleSheet(f"color: {DISABLED_TEXT};")
        layout.addWidget(hint)
        manage = QPushButton("Manage Plugins")
        manage.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        manage.setMinimumHeight(40)
        manage.clicked.connect(self.settingsRequested.emit)
        layout.addWidget(manage, alignment=Qt.AlignCenter)
        layout.addStretch(2)
        self._stack.addWidget(empty)

        self._tabs = QTabWidget()
        self._tabs.setStyleSheet(TAB_STYLE)
        self._tabs.setIconSize(QSize(18, 18))
        self._stack.addWidget(self._tabs)

    def bind(self, manager):
        self._manager = manager
        manager.activated.connect(self._add)
        manager.deactivated.connect(self._remove)
        for manifest, _plugin in manager.running():
            self._add(manifest.id)
        self._update()

    def _add(self, plugin_id):
        if plugin_id in self._pages:
            return
        # Built inside a hidden holder: if create_page fails halfway, the
        # widgets it already made go away with the holder instead of
        # showing up loose on this page.
        holder = QWidget()
        holder.hide()
        page = self._manager.create_page(plugin_id, holder)
        if page is not None:
            page.setParent(None)
        holder.deleteLater()
        if page is None:
            return
        manifest = next(m for m, _p in self._manager.running() if m.id == plugin_id)
        self._pages[plugin_id] = page
        index = self._tabs.addTab(page, self._manager.icon(plugin_id), manifest.name)
        self._tabs.setTabToolTip(index, f"{manifest.name} {manifest.version}")
        self._update()

    def _remove(self, plugin_id):
        page = self._pages.pop(plugin_id, None)
        if page is not None:
            self._shutdown_page(plugin_id, page)
            self._tabs.removeTab(self._tabs.indexOf(page))
            page.deleteLater()
        self._update()

    def _shutdown_page(self, plugin_id, page):
        # A page with an OpenGL view (a 3D view) releases it here, while its
        # native window still exists, like the app's own 3D views.
        stop = getattr(page, "shutdown", None)
        if not callable(stop):
            return
        try:
            stop()
        except Exception as exc:  # noqa: BLE001 - plugin code
            if self._manager is not None:
                self._manager.problem.emit(f"Plugin {plugin_id} page shutdown failed: {exc}")

    def shutdown(self):
        """Before the page is deleted (theme rebuild, app exit)."""
        for plugin_id, page in list(self._pages.items()):
            self._shutdown_page(plugin_id, page)

    def _update(self):
        self._stack.setCurrentIndex(1 if self._pages else 0)

    def tab_names(self):
        return [self._tabs.tabText(i) for i in range(self._tabs.count())]

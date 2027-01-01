# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
from PySide6.QtCore import Signal, QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
)

from ..sidebar_config import BUILTIN_SECTIONS
from ..theme import PANEL_STYLE, TOGGLE_STYLE, BUTTON_STYLE, SHUTDOWN_BUTTON_STYLE
from .icons import icon


class SideBarWidget(QFrame):
    sectionSelected = Signal(str)
    shutdownRequested = Signal()

    _TEXT_PX = 13
    # Section buttons share the height and shrink down to this on a short
    # window (icon + label still fit) rather than holding the window tall.
    # 48 since the HAL section made 13 of them: the same room as 12 x 52, so
    # the window's minimum height didn't grow.
    _BUTTON_MIN_HEIGHT = 48
    # More buttons (plugin pages, Settings › Sidebar) share the same room:
    # 13 x 48 plus their gaps, so the window's minimum height doesn't grow,
    # down to a touch button's 34 px.
    _BUTTONS_ROOM = 13 * _BUTTON_MIN_HEIGHT + 12 * 6
    _TOUCH_MIN_HEIGHT = 34
    _SHUTDOWN_HEIGHT = 72
    # Horizontal (the portrait kiosk layout's row under Spindle / Feed /
    # Main): every button shares the row's width, down to this, so the 14
    # buttons (Shutdown too) fit a 1080 px wide screen.
    _ROW_BUTTON_MIN_WIDTH = 64
    _ROW_HEIGHT = 58
    # Sections the row leaves to the top bar's small icons on a screen too
    # narrow for every button (set_compact): ones an operator opens now and
    # then, never in the middle of a job.
    COMPACT_SECTIONS = ("Settings", "Help")
    # F1..F12: the first twelve sections, in the buttons' order.
    SHORTCUT_COUNT = 12

    def __init__(self, parent=None, horizontal=False, hal=False, sections=None):
        super().__init__(parent)
        if horizontal:
            self.setFixedHeight(self._ROW_HEIGHT + 6)
        else:
            self.setFixedWidth(84)
        self.setStyleSheet(PANEL_STYLE)

        # Smaller than the app's default text, so long names ("Calculator")
        # fit the narrow buttons instead of being cut short.
        small_text = f" QToolButton {{ font-size: {self._TEXT_PX}px; }}"
        toggle_style = TOGGLE_STYLE.replace("QPushButton", "QToolButton") + small_text
        button_style = BUTTON_STYLE.replace("QPushButton", "QToolButton")
        # Section buttons' padding, so Shutdown comes out the same size.
        shutdown_style = (
            SHUTDOWN_BUTTON_STYLE.replace("QPushButton", "QToolButton") + small_text
            + " QToolButton { padding: 4px; }"
        )

        layout = QHBoxLayout(self) if horizontal else QVBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(4 if horizontal else 6)
        self._layout = layout
        self._horizontal = horizontal
        self._toggle_style = toggle_style
        self._compact = False

        self.section_group = QButtonGroup(self)
        self.section_group.setExclusive(True)
        self._buttons = {}
        self._labels = {}

        # The buttons go before the stretch and Shutdown (set_sections).
        if not horizontal:
            layout.addStretch(1)

        shutdown_btn = QToolButton()
        shutdown_btn.setText("Shutdown")
        if horizontal:
            self._size_button(shutdown_btn, horizontal)
        else:
            shutdown_btn.setFixedWidth(76)
            # As tall as the bottom panel's Dust air button (MainActionButton,
            # 72 px), which it sits level with at the bottom of the window.
            shutdown_btn.setFixedHeight(self._SHUTDOWN_HEIGHT)
        shutdown_btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        shutdown_btn.setStyleSheet(shutdown_style)
        self._set_button_icon(shutdown_btn, "shutdown.svg")
        shutdown_btn.clicked.connect(self.shutdownRequested.emit)
        layout.addWidget(shutdown_btn)

        if sections is None:
            # The built-in sections in their default order; the HAL
            # section only where the ini and Settings allow it
            # (hal_access.py): a production machine has no button for it.
            sections = [(name, name, icon_file) for name, icon_file in BUILTIN_SECTIONS
                        if hal or name != "HAL"]
        self.set_sections(sections)
        self.set_active_section("Machine")

    def set_sections(self, sections):
        """The section buttons, in order: (id, label, icon) each, the icon
        an app icon file name (recoloured per theme) or a QIcon (a
        plugin's). Settings › Sidebar changes them while the app runs;
        the checked button stays checked when it is still there."""
        checked = self.active_section()
        for button in self._buttons.values():
            self.section_group.removeButton(button)
            self._layout.removeWidget(button)
            button.hide()
            button.deleteLater()
        self._buttons = {}
        self._labels = {}
        for index, (section, label, section_icon) in enumerate(sections):
            btn = QToolButton(self)
            btn.setText(label)
            btn.setObjectName(f"sidebar_{section}")
            # F1..F12 open the pages in this order (main_window).
            btn.setToolTip(f"{label} (F{index + 1})" if index < self.SHORTCUT_COUNT else label)
            btn.setCheckable(True)
            self._size_button(btn, self._horizontal)
            if not self._horizontal:
                btn.setMinimumHeight(self._button_min_height(len(sections)))
            btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            btn.setStyleSheet(self._toggle_style)
            if isinstance(section_icon, QIcon):
                if not section_icon.isNull():
                    btn.setIcon(section_icon)
                    btn.setIconSize(QSize(24, 24))
            elif section_icon:
                self._set_button_icon(btn, section_icon)
            btn.clicked.connect(lambda _checked=False, n=section: self.sectionSelected.emit(n))
            self.section_group.addButton(btn)
            self._buttons[section] = btn
            self._labels[section] = label
            self._layout.insertWidget(index, btn)
        if checked is not None:
            self.set_active_section(checked)
        self.set_compact(self._compact)

    def _button_min_height(self, count):
        if count <= 13:
            return self._BUTTON_MIN_HEIGHT
        share = (self._BUTTONS_ROOM - (count - 1) * 6) // count
        return max(self._TOUCH_MIN_HEIGHT, share)

    def active_section(self):
        """The checked button's section, or None."""
        return next((name for name, btn in self._buttons.items() if btn.isChecked()), None)

    def label(self, section):
        return self._labels.get(section, section)

    def set_compact(self, compact):
        """Hide COMPACT_SECTIONS (the top bar shows them instead), so the
        row fits a narrow screen."""
        self._compact = compact
        for name in self.COMPACT_SECTIONS:
            if name in self._buttons:
                self._buttons[name].setVisible(not compact)

    def _size_button(self, btn, horizontal):
        if horizontal:
            btn.setMinimumWidth(self._ROW_BUTTON_MIN_WIDTH)
            btn.setFixedHeight(self._ROW_HEIGHT)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        else:
            btn.setFixedWidth(76)
            btn.setMinimumHeight(self._BUTTON_MIN_HEIGHT)
            btn.setMaximumHeight(60)

    def _set_button_icon(self, button, icon_name):
        themed = icon(icon_name)
        if themed is not None:
            button.setIcon(themed)
            button.setIconSize(QSize(24, 24))

    def section_names(self):
        """The sections in the buttons' order (F1 is the first)."""
        return list(self._buttons)

    def set_active_section(self, name):
        """Check `name`'s button; a section without one (hidden in
        Settings › Sidebar) leaves no button checked."""
        button = self._buttons.get(name)
        if button is not None:
            button.setChecked(True)
            return
        self.section_group.setExclusive(False)
        for other in self._buttons.values():
            other.setChecked(False)
        self.section_group.setExclusive(True)

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The HAL section's graph tabs: one tab per open HAL graph (the machine
HAL, a HAL file, a new file), above the node canvas in the left column.

A tab's text is the file's name, with " *" while it has changes that
aren't saved; its ✕ closes it (HalNodesPage asks first when there are
unsaved changes). The tabs are only the switch: HalNodesPage keeps each
tab's document and view.

At the right end, two toggles: the HAL text panel (left of the graph)
and the pages column (right of it), shown or hidden, for more room.
"""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QTabBar, QToolButton, QWidget

from ..theme import BORDER, BUTTON_HOVER, PANEL_BG, STATUS_HIGH, TEXT_COLOR, TEXT_MUTED, TEXT_STRONG, TOGGLE_STYLE
from .icons import icon

UNSAVED_MARK = " *"
_TAB_H = 38               # touch: the tab and its close button
_CLOSE = 28
_PANEL_BTN = 36           # the two panel toggles (touch)

_STYLE = (
    f"QTabBar {{ background-color: {PANEL_BG}; }}"
    "QTabBar::tab {"
    f"background-color: transparent; color: {TEXT_COLOR}; min-height: {_TAB_H}px; "
    "padding: 0px 6px 0px 14px; border: 1px solid transparent; border-bottom: none;"
    "}"
    "QTabBar::tab:selected {"
    f"background-color: {BUTTON_HOVER}; color: {TEXT_STRONG}; font-weight: 700; "
    f"border: 1px solid {BORDER}; border-bottom: none; "
    "border-top-left-radius: 4px; border-top-right-radius: 4px;"
    "}"
    f"QTabBar::tab:hover:!selected {{ color: {TEXT_STRONG}; }}"
    "QTabBar::scroller { width: 34px; }"
)

_CLOSE_STYLE = (
    "QToolButton {"
    f"background: transparent; color: {TEXT_MUTED}; border: none; border-radius: 4px; "
    "font-size: 15px; font-weight: 700;"
    "}"
    f"QToolButton:hover {{ color: {STATUS_HIGH}; background-color: {PANEL_BG}; }}"
    f"QToolButton:pressed {{ color: {STATUS_HIGH}; }}"
)


class HalGraphTabs(QWidget):
    """A tab bar of the open graphs. currentChanged(index) when one is
    picked, closeRequested(index) from a tab's ✕."""

    currentChanged = Signal(int)
    closeRequested = Signal(int)
    textToggled = Signal(bool)       # the HAL text panel, left of the graph
    pagesToggled = Signal(bool)      # the pages column, right of the graph

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 6, 0)
        row.setSpacing(0)
        self._bar = QTabBar()
        self._bar.setStyleSheet(_STYLE)
        self._bar.setExpanding(False)
        self._bar.setMovable(False)
        self._bar.setUsesScrollButtons(True)
        self._bar.setElideMode(Qt.ElideMiddle)
        self._bar.setDocumentMode(True)
        self._bar.currentChanged.connect(self.currentChanged)
        row.addWidget(self._bar, stretch=1)
        row.addSpacing(8)
        self.text_btn = self._panel_button("panel_left.svg", "Show or hide the HAL text (left of the graph)")
        self.text_btn.toggled.connect(self.textToggled)
        row.addWidget(self.text_btn)
        row.addSpacing(4)
        self.pages_btn = self._panel_button("panel_right.svg", "Show or hide the pages (right of the graph)")
        self.pages_btn.setChecked(True)
        self.pages_btn.toggled.connect(self.pagesToggled)
        row.addWidget(self.pages_btn)
        self.setStyleSheet(f"background-color: {PANEL_BG};")

    @staticmethod
    def _panel_button(name, tip):
        button = QPushButton()
        button.setIcon(icon(name))
        button.setIconSize(QSize(22, 22))
        button.setCheckable(True)
        button.setFixedSize(QSize(_PANEL_BTN + 6, _PANEL_BTN))
        button.setToolTip(tip)
        button.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 0px; }")
        return button

    def set_panels(self, text, pages):
        """The toggles' state, without textToggled / pagesToggled."""
        for button, on in ((self.text_btn, text), (self.pages_btn, pages)):
            button.blockSignals(True)
            button.setChecked(bool(on))
            button.blockSignals(False)

    # -- tabs -------------------------------------------------------------

    def count(self):
        return self._bar.count()

    def current_index(self):
        return self._bar.currentIndex()

    def set_current(self, index):
        """Show tab `index` as the current one, without currentChanged (the
        page already switched to it)."""
        self._bar.blockSignals(True)
        self._bar.setCurrentIndex(index)
        self._bar.blockSignals(False)

    def add_tab(self, name, tooltip="", unsaved=False):
        self._bar.blockSignals(True)
        index = self._bar.addTab(self._label(name, unsaved))
        self._bar.blockSignals(False)
        self._bar.setTabToolTip(index, tooltip)
        self._bar.setTabData(index, name)
        # Parented to the bar: setTabButton doesn't hand the button's
        # ownership to Qt in PySide 6.8, so a parentless one was deleted
        # with its Python wrapper when this returned, and the bar's next
        # size hint read the deleted button (segfault at startup).
        close = QToolButton(self._bar)
        close.setText("✕")
        close.setToolTip("Close this graph")
        close.setStyleSheet(_CLOSE_STYLE)
        close.setFixedSize(QSize(_CLOSE, _CLOSE))
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self._close_clicked)
        self._bar.setTabButton(index, QTabBar.RightSide, close)
        return index

    def remove_tab(self, index):
        self._bar.blockSignals(True)
        self._bar.removeTab(index)
        self._bar.blockSignals(False)

    def set_tab(self, index, name, tooltip="", unsaved=False):
        """The tab's name and unsaved mark (" *")."""
        if not 0 <= index < self._bar.count():
            return
        text = self._label(name, unsaved)
        if self._bar.tabText(index) != text:
            self._bar.setTabText(index, text)
        self._bar.setTabData(index, name)
        self._bar.setTabToolTip(index, tooltip)

    def tab_text(self, index):
        return self._bar.tabText(index)

    @staticmethod
    def _label(name, unsaved):
        return name + (UNSAVED_MARK if unsaved else "")

    def _close_clicked(self):
        # The ✕ that was tapped: tabs move when one closes, so look it up.
        button = self.sender()
        for index in range(self._bar.count()):
            if self._bar.tabButton(index, QTabBar.RightSide) is button:
                self.closeRequested.emit(index)
                return

    def close_button(self, index):
        """Tab `index`'s ✕ (tests)."""
        return self._bar.tabButton(index, QTabBar.RightSide)

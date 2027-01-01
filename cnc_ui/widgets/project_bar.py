# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The project strip in the top bar, shown in the Design and ncCam
sections (TopBarWidget.set_document_bar):

    [File ▾] [Save] [Undo] [Redo] | [Start] [tab] [tab *] ... [+]     [▯]

File opens the menu (New Part, Open…, Import…, Save, Save As…, Close,
Start page). A tab per open project, " *" while it has unsaved changes,
its ✕ closes it; Start shows the Start page; + makes a new part. At
the right end, in Design only (show_pages_toggle): the pages column
(the Browser) shown or hidden, as the HAL graph tabs' toggle.

The strip only asks (actionRequested, tabSelected, tabCloseRequested):
ProjectController does the work and sets what shows (set_tabs,
set_history). Its keys (Ctrl+N / O / S / Shift+S / W) live on the strip,
so they work only while it shows. Ctrl+Z / Ctrl+Y stay with the views
(the 2D page's, the 3D view's sketch history).
"""

from functools import partial

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QFrame, QHBoxLayout, QMenu, QPushButton, QTabBar, QToolButton, QWidget

from ..theme import (
    BORDER,
    BUTTON_HOVER,
    BUTTON_STYLE,
    MENU_STYLE,
    STATUS_HIGH,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
    TOGGLE_STYLE,
)
from .icons import icon

UNSAVED_MARK = " *"
_BUTTON = QSize(40, 34)         # touch: as the top bar's own buttons
_ICON = 20
_CLOSE = 24
_MAX_TAB_TEXT = 26              # characters before a tab's name is cut

# (action, menu text, keys, icon)
MENU = (
    ("new", "New Part", "Ctrl+N", "new_file.svg"),
    ("open", "Open…", "Ctrl+O", "open.svg"),
    ("import", "Import…", "", "import.svg"),
    None,
    ("save", "Save", "Ctrl+S", "save.svg"),
    ("save_as", "Save As…", "Ctrl+Shift+S", ""),
    None,
    ("close", "Close Project", "Ctrl+W", "close.svg"),
    ("start", "Start Page", "", "home.svg"),
)

_TAB_STYLE = (
    "QTabBar { background: transparent; }"
    "QTabBar::tab {"
    f"background-color: transparent; color: {TEXT_COLOR}; min-height: 30px; max-width: 240px; "
    "padding: 0px 4px 0px 12px; margin-right: 2px; border: 1px solid transparent; border-radius: 4px;"
    "}"
    "QTabBar::tab:selected {"
    f"background-color: {BUTTON_HOVER}; color: {TEXT_STRONG}; font-weight: 700; border: 1px solid {BORDER};"
    "}"
    f"QTabBar::tab:hover:!selected {{ color: {TEXT_STRONG}; }}"
    "QTabBar::scroller { width: 30px; }"
)
_CLOSE_STYLE = (
    "QToolButton {"
    f"background: transparent; color: {TEXT_MUTED}; border: none; border-radius: 4px; "
    "font-size: 14px; font-weight: 700;"
    "}"
    f"QToolButton:hover, QToolButton:pressed {{ color: {STATUS_HIGH}; }}"
)
_TOOL_STYLE = BUTTON_STYLE.replace("QPushButton", "QToolButton") + " QToolButton { padding: 2px; }"
_START_STYLE = TOGGLE_STYLE + " QPushButton { padding: 2px 10px; }"


def _elided(text):
    return text if len(text) <= _MAX_TAB_TEXT else text[:_MAX_TAB_TEXT - 1] + "…"


class ProjectBar(QWidget):
    actionRequested = Signal(str)       # an action of MENU, "undo" or "redo"
    tabSelected = Signal(int)           # a project's tab, or -1 for Start
    tabCloseRequested = Signal(int)
    pagesToggled = Signal(bool)         # the pages column (Design's Browser)

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)

        self.file_btn = QPushButton("File")
        self.file_btn.setMinimumHeight(_BUTTON.height())
        self.file_btn.setStyleSheet(BUTTON_STYLE + " QPushButton { padding: 2px 12px; font-weight: 600; }"
                                    " QPushButton::menu-indicator { width: 0px; }")
        self.menu = QMenu(self.file_btn)
        self.menu.setStyleSheet(MENU_STYLE)
        self.actions = {}
        self._keys = []
        for item in MENU:
            if item is None:
                self.menu.addSeparator()
                continue
            name, text, keys, icon_file = item
            action = self.menu.addAction(text)
            themed = icon(icon_file) if icon_file else None
            if themed is not None:
                action.setIcon(themed)
            if keys:
                action.setShortcut(QKeySequence(keys))
                action.setShortcutVisibleInContextMenu(True)
                # The menu's own shortcut works only while it is open: a
                # shortcut on the strip works whenever the strip shows.
                shortcut = QShortcut(QKeySequence(keys), self)
                shortcut.setContext(Qt.WindowShortcut)
                shortcut.activated.connect(partial(self._request, name))
                self._keys.append(shortcut)
            action.triggered.connect(partial(self._request, name))
            self.actions[name] = action
        # Entries a design view adds (Export STEP… from the CAD Kernel
        # plugin): asked each time the menu opens, put after Save As.
        self.extra_actions = None       # callable -> [(text, callback, enabled)]
        self._extra = []
        self.menu.aboutToShow.connect(self._fill_extra)
        self.file_btn.setMenu(self.menu)
        row.addWidget(self.file_btn)

        self.buttons = {}
        for name, icon_file, tip in (("save", "save.svg", "Save (Ctrl+S)"),
                                     ("undo", "undo.svg", "Undo (Ctrl+Z)"),
                                     ("redo", "redo.svg", "Redo (Ctrl+Y)")):
            button = QToolButton()
            button.setToolTip(tip)
            button.setAccessibleName(tip.split(" (")[0])
            button.setFixedSize(_BUTTON)
            button.setStyleSheet(_TOOL_STYLE)
            themed = icon(icon_file)
            if themed is not None:
                button.setIcon(themed)
                button.setIconSize(QSize(_ICON, _ICON))
            else:
                button.setText(button.accessibleName())
            button.clicked.connect(partial(self._request, name))
            row.addWidget(button)
            self.buttons[name] = button

        line = QFrame()
        line.setFixedSize(1, 22)
        line.setStyleSheet(f"background-color: {BORDER};")
        row.addSpacing(4)
        row.addWidget(line)
        row.addSpacing(4)

        # Start (the Start page). The top bar puts it right after the
        # Lyemna brand (TopBar); on its own the strip keeps it here.
        self.start_btn = QPushButton("Start")
        self.start_btn.setCheckable(True)
        self.start_btn.setToolTip("The Start page: new, open, recent projects and samples")
        self.start_btn.setMinimumHeight(_BUTTON.height())
        self.start_btn.setStyleSheet(_START_STYLE)
        themed = icon("home.svg")
        if themed is not None:
            self.start_btn.setIcon(themed)
            self.start_btn.setIconSize(QSize(16, 16))
        self.start_btn.clicked.connect(self._on_start)
        row.addWidget(self.start_btn)

        self.tabs = QTabBar()
        self.tabs.setStyleSheet(_TAB_STYLE)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setMovable(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.ElideRight)
        self.tabs.setDocumentMode(True)
        self.tabs.tabBarClicked.connect(self._on_tab_clicked)
        row.addWidget(self.tabs)

        self.new_btn = QToolButton()
        self.new_btn.setToolTip("New part (Ctrl+N)")
        self.new_btn.setAccessibleName("New part")
        self.new_btn.setFixedSize(_BUTTON)
        self.new_btn.setStyleSheet(_TOOL_STYLE)
        themed = icon("add.svg")
        if themed is not None:
            self.new_btn.setIcon(themed)
            self.new_btn.setIconSize(QSize(_ICON, _ICON))
        else:
            self.new_btn.setText("+")
        self.new_btn.clicked.connect(partial(self._request, "new"))
        # + right after the last tab, as in a browser; the room left goes
        # after it (the tabs scroll when there is none).
        row.addWidget(self.new_btn)
        row.addStretch(1)
        # The pages column right of the 3D view (the Browser), for a wider
        # view: the same icon and place as the HAL graph tabs' toggle.
        self.pages_btn = QPushButton()
        self.pages_btn.setCheckable(True)
        self.pages_btn.setChecked(True)
        self.pages_btn.setFixedSize(_BUTTON)
        self.pages_btn.setToolTip("Show or hide the Browser (right of the 3D view)")
        self.pages_btn.setAccessibleName("Show the Browser")
        self.pages_btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 0px; }")
        themed = icon("panel_right.svg")
        if themed is not None:
            self.pages_btn.setIcon(themed)
            self.pages_btn.setIconSize(QSize(22, 22))
        else:
            self.pages_btn.setText("▯")
        self.pages_btn.toggled.connect(self.pagesToggled)
        self.pages_btn.hide()
        row.addWidget(self.pages_btn)
        self._updating = False
        self.set_tabs([], -1)

    def show_pages_toggle(self, on):
        """The Browser toggle shows in Design only (ncCam's steps are its
        pages: they stay)."""
        self.pages_btn.setVisible(bool(on))

    def set_pages_shown(self, on):
        """The toggle's state, without pagesToggled."""
        self.pages_btn.blockSignals(True)
        self.pages_btn.setChecked(bool(on))
        self.pages_btn.blockSignals(False)

    def _request(self, name, *_args):
        self.actionRequested.emit(name)

    def _fill_extra(self):
        for action in self._extra:
            self.menu.removeAction(action)
            action.deleteLater()
        self._extra = []
        items = list(self.extra_actions() or ()) if callable(self.extra_actions) else []
        if not items:
            return
        before = self.actions["close"]
        separator = self.menu.insertSeparator(before)
        self._extra.append(separator)
        for text, callback, enabled in items:
            action = QAction(str(text), self.menu)
            action.setEnabled(bool(enabled))
            action.triggered.connect(callback)
            self.menu.insertAction(separator, action)
            self._extra.append(action)

    def _on_start(self):
        self.start_btn.setChecked(True)
        self.tabSelected.emit(-1)

    def _on_tab_clicked(self, index):
        if index >= 0 and not self._updating:
            self.tabSelected.emit(index)

    def set_tabs(self, tabs, current):
        """`tabs`: [(title, unsaved)]; `current`: the one shown, or -1 for
        the Start page."""
        self._updating = True
        try:
            while self.tabs.count() > len(tabs):
                self.tabs.removeTab(self.tabs.count() - 1)
            for i, (title, unsaved) in enumerate(tabs):
                text = _elided(title) + (UNSAVED_MARK if unsaved else "")
                if i >= self.tabs.count():
                    self.tabs.addTab(text)
                    self.tabs.setTabButton(i, QTabBar.RightSide, self._close_button())
                elif self.tabs.tabText(i) != text:
                    self.tabs.setTabText(i, text)
                self.tabs.setTabToolTip(i, title + (" (not saved)" if unsaved else ""))
            if 0 <= current < len(tabs):
                self.tabs.setCurrentIndex(current)
            self._show_current(current >= 0)
        finally:
            self._updating = False
        self.start_btn.setChecked(current < 0)
        has_project = 0 <= current < len(tabs)
        for name in ("save", "save_as", "close"):
            self.actions[name].setEnabled(has_project)
        self.buttons["save"].setEnabled(has_project)

    def _show_current(self, shown):
        # No tab looks picked while the Start page shows.
        self.tabs.setStyleSheet(_TAB_STYLE if shown else _TAB_STYLE.replace(
            "QTabBar::tab:selected {", "QTabBar::tab:selected { font-weight: 400; background: transparent; "
            "border-color: transparent; color: " + TEXT_COLOR + ";"))

    def _close_button(self):
        # Parented to the tab bar: a parentless button is owned by Python
        # and deleted when this returns, leaving the tab bar a dangling
        # pointer (segfault at the next tab change).
        button = QToolButton(self.tabs)
        button.setText("✕")
        button.setToolTip("Close this project")
        button.setFixedSize(_CLOSE, _CLOSE)
        button.setStyleSheet(_CLOSE_STYLE)
        button.clicked.connect(self._on_close_clicked)
        return button

    def _on_close_clicked(self):
        sender = self.sender()
        for i in range(self.tabs.count()):
            if self.tabs.tabButton(i, QTabBar.RightSide) is sender:
                self.tabCloseRequested.emit(i)
                return

    def set_history(self, can_undo, can_redo):
        self.buttons["undo"].setEnabled(bool(can_undo))
        self.buttons["redo"].setEnabled(bool(can_redo))

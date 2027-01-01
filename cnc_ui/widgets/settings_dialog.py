# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
from PySide6.QtCore import QPoint, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..radial_menu_config import APP, ORG
from ..theme import (
    ACCENT,
    BORDER,
    BUTTON_STYLE,
    DISABLED_TEXT,
    PANEL_BG,
    PANEL_STYLE,
    STOP_RED,
    TEXT_COLOR,
    ACCENT_TEXT,
)
from .atc_settings_page import AtcSettingsPage
from .design_settings_page import DesignSettingsPage
from .interface_settings_page import InterfaceSettingsPage
from .stackside import VerticalScrollArea
from .plugins_settings_page import PluginsSettingsPage
from .logs_settings_page import LogsSettingsPage
from .machine_settings_page import MachineSettingsPage
from .sidebar_settings_page import SidebarSettingsPage
from .probe_settings_page import ProbeSettingsPage
from .radial_menu_settings_page import RadialMenuSettingsPage
from .theme_settings_page import ThemeSettingsPage
from .manual_page import ManualPage
from .message_dialog import BACKDROP_ALPHA as _BACKDROP_ALPHA
from .message_dialog import ask_confirm, can_be_see_through
from .tls_settings_page import TlsSettingsPage
from .tool_settings_page import ToolSettingsPage
from .viewport3d_settings_page import Viewport3DSettingsPage

_NAV_LIST_STYLE = (
    "QListWidget {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; "
    f"border: none; border-right: 1px solid {BORDER}; outline: none;"
    "}"
    "QListWidget::item {"
    "padding: 4px 10px; border-radius: 4px; margin: 1px 6px; font-size: 13px;"
    "}"
    f"QListWidget::item:selected {{ background-color: {ACCENT}; color: {ACCENT_TEXT}; }}"
    f"QListWidget::item:hover:!selected {{ background-color: {BORDER}; }}"
)


def _placeholder_page(title, description):
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(8)

    heading = QLabel(title)
    heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
    layout.addWidget(heading)

    body = QLabel(description)
    body.setWordWrap(True)
    body.setStyleSheet(f"color: {TEXT_COLOR};")
    layout.addWidget(body)

    layout.addStretch(1)
    return page


# The page the dialog opens on: the last one shown (kept across restarts
# and UI rebuilds), Interface the first time.
_LAST_PAGE_KEY = "settings_dialog/last_page"
DEFAULT_PAGE = "Interface"


def load_last_page():
    value = QSettings(ORG, APP).value(_LAST_PAGE_KEY, DEFAULT_PAGE)
    return value if isinstance(value, str) else DEFAULT_PAGE


def save_last_page(category):
    if isinstance(category, str) and category:
        QSettings(ORG, APP).setValue(_LAST_PAGE_KEY, category)


class SettingsDialog(QWidget):
    """Application settings hub: a left-hand category list next to a
    right-hand stacked page, one page per settings category.

    Shown as a frameless overlay docked to the center of the main window
    instead of a native OS dialog, so it has no title bar to drag - it
    stays fixed in place no matter what, which a native QDialog could not
    reliably guarantee (window-manager drag can't be fully suppressed
    without fighting Qt's geometry engine, which corrupts the frame on
    Windows). Call open_over(main_window) to show it centered and dimmed
    over that window; it re-centers automatically if the window resizes
    while open.
    """

    closed = Signal()
    # Around Save: the main window shows a "please wait" over the UI from
    # saveStarted until the work saveFinished queues (a rebuild) is done.
    saveStarted = Signal()
    saveFinished = Signal()

    # Largest size; smaller when the window is (see reflow).
    PANEL_WIDTH = 1180
    PANEL_HEIGHT = 840
    _PANEL_MARGIN = 24

    def __init__(self, parent=None, initial_category=None):
        super().__init__(parent)

        self._host = None
        self._radial_menu_page = None
        self._viewport_page = None
        self.atc_page = None
        self.probe_page = None

        self._panel = QFrame(self)
        self._panel.resize(self.PANEL_WIDTH, self.PANEL_HEIGHT)
        self._panel.setStyleSheet(PANEL_STYLE + f" QFrame {{ border: 1px solid {BORDER}; }}")

        panel_root = QVBoxLayout(self._panel)
        panel_root.setContentsMargins(0, 0, 0, 0)
        panel_root.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(16, 12, 12, 12)
        title = QLabel("Settings")
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        header.addWidget(title)
        header.addStretch(1)

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(40, 40)
        close_btn.setStyleSheet(
            BUTTON_STYLE
            + f" QPushButton {{ background-color: {STOP_RED}; font-size: 18px; font-weight: 700; }}"
        )
        close_btn.clicked.connect(self.close_overlay)
        header.addWidget(close_btn)
        panel_root.addLayout(header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        panel_root.addLayout(body, stretch=1)

        self._nav_list = QListWidget()
        self._nav_list.setStyleSheet(_NAV_LIST_STYLE)
        self._nav_list.setFixedWidth(170)
        self._nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._nav_list.setIconSize(QSize(18, 18))
        # The list, then Reset to Default for the page picked in it: one
        # place for every page's reset, the same on each.
        nav = QVBoxLayout()
        nav.setContentsMargins(0, 0, 0, 0)
        nav.setSpacing(8)
        nav.addWidget(self._nav_list, stretch=1)
        self.reset_button = QPushButton("Reset to Default")
        self.reset_button.setStyleSheet(
            BUTTON_STYLE + f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}")
        self.reset_button.setMinimumHeight(40)
        self.reset_button.setFixedWidth(170 - 12)
        self.reset_button.clicked.connect(self._reset_page)
        nav.addWidget(self.reset_button, alignment=Qt.AlignHCenter)
        body.addLayout(nav)

        self._stack = QStackedWidget()
        body.addWidget(self._stack, stretch=1)
        # Page -> the scroll area it was built in (_in_area).
        self._areas = {}

        # Category name -> its row in the list; each row holds its page's
        # stack index. Pages are listed group by group, without headings.
        self._category_index = {}

        for _group, categories in self._build_pages():
            for name, page in categories:
                item = QListWidgetItem(name)
                # In a vertical scroll area: the panel is sized to the
                # window, and a page taller than it (Interface on a
                # 1010 px window) would otherwise be squeezed below its
                # minimum, its rows drawn over each other.
                area = self._areas.pop(page, None) or VerticalScrollArea(page, self._stack)
                item.setData(Qt.UserRole, self._stack.addWidget(area))
                self._nav_list.addItem(item)
                self._category_index[name] = self._nav_list.count() - 1

        # Category -> (its reset, applied at once): the pages applied at
        # Save only fill in the defaults, so Close still drops them; the
        # Sidebar page applies everything at once, its reset too. Pages
        # with nothing to reset (placeholders, Plugins, Manual) have none.
        self._resets = {
            "Interface": (self._interface_page._reset_defaults, False),
            "Sidebar": (self.sidebar_page.reset, True),
            "Theme": (self.theme_page.reset_to_defaults, False),
            "3D View": (self._viewport_page.reset_to_defaults, False),
            "Design": (self.design_page.reset_to_defaults, False),
            "Radial Menu": (self._radial_menu_page._on_reset, False),
            "ATC": (self.atc_page._reset, False),
            "Probe": (self.probe_page._reset, False),
            "TLS": (self.tls_page._reset, False),
            "Logs": (self.logs_page.reset_to_defaults, False),
        }
        first = next(iter(self._category_index.values()))
        if initial_category is None:
            initial_category = load_last_page()
        self._nav_list.currentRowChanged.connect(self._show_row)
        self._nav_list.setCurrentRow(
            self._category_index.get(initial_category, self._category_index.get(DEFAULT_PAGE, first)))

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.close_overlay)
        for btn in buttons.buttons():
            btn.setStyleSheet(BUTTON_STYLE + " QPushButton { font-size: 14px; font-weight: 600; }")
            btn.setMinimumSize(110, 40)
        button_row = QHBoxLayout()
        button_row.setContentsMargins(12, 8, 12, 12)
        button_row.addWidget(buttons)
        panel_root.addLayout(button_row)

        self.hide()

    def _in_area(self, page_class):
        """A page built inside its scroll area (VerticalScrollArea.around),
        which the page list then adds to the stack."""
        area, page = VerticalScrollArea.around(page_class, self._stack)
        self._areas[page] = area
        return page

    def _build_pages(self):
        self._radial_menu_page = self._in_area(RadialMenuSettingsPage)
        # Its toolpathColorsChanged rebuilds the UI (main window).
        self._viewport_page = self.viewport_page = self._in_area(Viewport3DSettingsPage)
        # The Design section's 3D view (a plugin's): panels, dimensions, tools.
        self.design_page = self._in_area(DesignSettingsPage)
        # Its mouseButtonsChanged sets the 3D views' mouse (main window).
        self._interface_page = self.interface_page = self._in_area(InterfaceSettingsPage)
        # Its keyboardThemeChanged recolours the keyboard (main window).
        self.theme_page = self._in_area(ThemeSettingsPage)
        # Bound to the plugin manager by the main window.
        self.plugins_page = self._in_area(PluginsSettingsPage)
        # The sidebar's buttons; the main window gives the rows and saves.
        self.sidebar_page = self._in_area(SidebarSettingsPage)
        # The log, the problems found and bug reports (bound by the main window).
        self.logs_page = self._in_area(LogsSettingsPage)
        # Bound to the shared tool library by the main window.
        self.tools_page = ToolSettingsPage(self._viewport_page)
        # The tool drawing settings (default bit and holder, transparency,
        # holder shown) only change what the 3D views look like, so they
        # are a tab of the 3D View page, not a Machine page.
        self._viewport_page.add_tab(self.tools_page, "Tools")
        # Bound to the shared ATC settings by the main window.
        self.atc_page = self._in_area(AtcSettingsPage)
        # Bound to the shared probe settings by the main window.
        self.probe_page = self._in_area(ProbeSettingsPage)
        # Bound to the shared TLS settings by the main window.
        self.tls_page = self._in_area(TlsSettingsPage)
        # Valves and outputs by hand (it was a sidebar section before Zones
        # took its place); bound to the bridge by the main window.
        self.manual_page = self._in_area(ManualPage)
        # The machine's configuration and the setup wizard (bound by the main window).
        self.machine_page = self._in_area(MachineSettingsPage)
        # (group, [(category, page), ...]) in list order.
        return [
            ("General", [
                ("Interface", self._interface_page),
                ("Sidebar", self.sidebar_page),
                ("Theme", self.theme_page),
            ]),
            ("Display", [
                ("3D View", self._viewport_page),
                ("Design", self.design_page),
                ("Radial Menu", self._radial_menu_page),
            ]),
            ("Machine", [
                ("ATC", self.atc_page),
                ("Probe", self.probe_page),
                ("TLS", self.tls_page),
                ("MPG", _placeholder_page(
                    "MPG",
                    "Handwheel (MPG) settings (axis selection, step sizes, "
                    "direction) will live here.",
                )),
                ("Manual", self.manual_page),
                ("Maintenance", _placeholder_page(
                    "Maintenance",
                    "Machine maintenance (lubrication and service intervals, spindle "
                    "hours, maintenance log) will live here.",
                )),
            ]),
            ("System", [
                ("Setup", self.machine_page),
                ("Plugins", self.plugins_page),
                ("Logs", self.logs_page),
            ]),
        ]

    def _show_row(self, row):
        item = self._nav_list.item(row)
        index = item.data(Qt.UserRole) if item is not None else None
        if index is not None:
            self._stack.setCurrentIndex(index)
        if hasattr(self, "reset_button"):
            self.reset_button.setEnabled(self.current_category() in getattr(self, "_resets", {}))
        save_last_page(self.current_category())

    def current_category(self):
        item = self._nav_list.currentItem()
        return item.text() if item is not None else None

    def _reset_page(self):
        """Reset to Default: the page picked in the list, after a question
        (it can undo many choices at once)."""
        category = self.current_category()
        if category not in self._resets:
            return
        reset, at_once = self._resets[category]
        then = ("This applies at once." if at_once else
                "Tap Save to keep the defaults, or Close to keep your settings.")
        if ask_confirm(self, "Reset to Default",
                       f"Put the {category} settings back to their defaults?\n\n{then}",
                       "Reset", "Cancel"):
            reset()

    def open_over(self, host, category=None):
        """Show this overlay covering and centered on `host` (typically the
        main window's central widget); the main window calls reflow() when
        it resizes. `category` opens that page (e.g. "ATC", "Probe")."""
        if category == "Tools":
            # Tools is a tab of the 3D View page.
            self._viewport_page.show_tab(self.tools_page)
            category = "3D View"
        if category in self._category_index:
            self._nav_list.setCurrentRow(self._category_index[category])
        # Edits left unsaved last time are dropped, as Close promises.
        self.tools_page.revert()
        self._viewport_page.revert()
        self.design_page.revert()
        self.atc_page.revert()
        self.probe_page.revert()
        self.tls_page.revert()
        self._interface_page.revert()
        self.theme_page.revert()
        self.plugins_page.revert()
        self.logs_page.revert()
        self._host = host
        if can_be_see_through():
            # Its own see-through window over the host: a child overlay
            # can't blend with the 3D view (a native GL window) and came
            # out solid black there. The host stays the parent, so a UI
            # rebuild still deletes it.
            self.setAttribute(Qt.WA_TranslucentBackground)
            self.setParent(host, Qt.Dialog | Qt.FramelessWindowHint)
            self.setWindowModality(Qt.WindowModal)
        else:
            self.setParent(host)
        self.reflow()
        self.show()
        self.raise_()
        self._panel.setFocus()

    def close_overlay(self):
        self.hide()
        self.closed.emit()

    def _on_save(self):
        self.saveStarted.emit()
        try:
            self._save_pages()
        finally:
            # Also after a refused page or an error: never leave the
            # "please wait" up over a UI that is ready.
            self.saveFinished.emit()

    def _save_pages(self):
        # ATC, Probe and TLS first: their values are checked together, and a
        # rejected set keeps the dialog open on that page with the reason shown.
        if not self.atc_page.save():
            self._nav_list.setCurrentRow(self._category_index["ATC"])
            return
        if not self.probe_page.save():
            self._nav_list.setCurrentRow(self._category_index["Probe"])
            return
        if not self.tls_page.save():
            self._nav_list.setCurrentRow(self._category_index["TLS"])
            return
        if not self.logs_page.save():
            self._nav_list.setCurrentRow(self._category_index["Logs"])
            return
        if not self.tools_page.save():
            self._nav_list.setCurrentRow(self._category_index["3D View"])
            self._viewport_page.show_tab(self.tools_page)
            return
        if self._radial_menu_page is not None:
            self._radial_menu_page.save()
        if self._viewport_page is not None:
            self._viewport_page.save()
        self.design_page.save()
        self._interface_page.save()
        self.theme_page.save()
        self.close_overlay()

    def reflow(self):
        """Resize this overlay to cover its host and re-center the panel;
        call after the host resizes while the overlay may be open."""
        if self._host is None:
            return
        origin = self._host.mapToGlobal(QPoint(0, 0)) if self.isWindow() else QPoint(0, 0)
        self.setGeometry(origin.x(), origin.y(), self._host.width(), self._host.height())
        margin = 2 * self._PANEL_MARGIN
        self._panel.resize(
            max(1, min(self.PANEL_WIDTH, self.width() - margin)),
            max(1, min(self.PANEL_HEIGHT, self.height() - margin)),
        )
        self._panel.move(
            (self.width() - self._panel.width()) // 2,
            (self.height() - self._panel.height()) // 2,
        )

    def paintEvent(self, _event):
        # The dark see-through layer over the window behind. Painted, not a
        # stylesheet background: that one isn't drawn on a translucent
        # top-level window (see open_over).
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, _BACKDROP_ALPHA))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    def mousePressEvent(self, event):
        # Click on the dimmed backdrop (outside the panel) closes the
        # overlay, matching standard modal-popup behavior; clicks on the
        # panel itself are consumed by its own child widgets before they
        # would ever reach here.
        if not self._panel.geometry().contains(event.position().toPoint()):
            self.close_overlay()
        else:
            super().mousePressEvent(event)

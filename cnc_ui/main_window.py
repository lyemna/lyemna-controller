# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
import logging
import os
import time
from functools import partial

import shiboken6
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from pathlib import Path

from .theme import APP_BG, BORDER, BUTTON_STYLE
from .linuxcnc_bridge import LinuxCNCBridge
from .atc_settings_store import AtcSettingsStore
from .plugins import BUILTIN_DIR, PluginManager
from .postgui import PostGuiHalRunner
from .probe_settings_store import ProbeSettingsStore
from .tls_settings_store import TlsSettingsStore
from .zone_guard import ZoneGuard
from .startup_gcode_store import StartupGcodeStore
from .design_feed import DesignFeed
from .project_session import START as PROJECT_START, ProjectSession
from .macro_store import MacroStore
from .zone_settings_store import ZoneSettingsStore
from .tool_library_store import ToolLibraryStore
from .tool_table import ToolTable
from .machine_setup import store as machine_store
from . import (app_log, diagnosis, display_rotation, hal_access, interface_config, keyboard_themes, sidebar_config, sim_position,
               theme_reload, ui_density)
from .widgets.gcode_interp import GcodeParseError
from .widgets.icons import icon
# Each from its own module (not the package): theme_reload orders the
# reload by these imports, and the package imports nothing itself.
from .widgets.fixedside import FixedSideWidget
from .widgets.keyboard import OnScreenKeyboardWidget
from .widgets.sidebar import SideBarWidget
from .widgets.stackside import StackSideWidget
from .widgets.topbar import TopBarWidget
from .widgets.viewport3d import Viewport3DWidget
from .widgets.vtk_gl_widget import FractionalRepaint
from .widgets.keyboard import wants_keyboard
from .widgets.message_dialog import (
    BusyDialog,
    ask_confirm,
    ask_confirm_countdown,
    show_error,
    show_info,
    show_warning,
)
from .widgets.design_area import DesignArea
from .widgets.design_canvas import DesignCanvas
from .widgets.project_controller import ProjectController
from .widgets.start_page import StartPage
from .widgets.nccam_view import NcCamView
from .widgets.zone_map import ZoneMap
from .widgets.settings_dialog import SettingsDialog

# Fixed width of the right column (stack + keyboard) - kept constant
# across window resizes rather than stretching proportionally with the
# left column, so the Program/Machine console and on-screen keyboard
# keep a stable, predictable width. With the keyboard Off, the slider
# between the columns sets it instead (_apply_pages_width).
_RIGHT_COLUMN_WIDTH = interface_config.PAGES_WIDTH_DEFAULT
# Sections whose view takes the left column's full height: the Spindle /
# Feed / Main panel is hidden there (shown again while a program runs, for
# its Pause and Stop).
_FULL_VIEW_SECTIONS = ("Design", "ncCam", "Zones", "HAL")
# The slider's handle: wide enough for a finger.
_SPLIT_HANDLE_WIDTH = 12
# The HAL section's HAL text panel, left of the graph, when first shown.
_HAL_TEXT_WIDTH = 460


# Errors logged in the first seconds after the window shows are the
# start's own: they get the problem dialog (later ones go to Settings ›
# Logs and the Machine page's log).
_START_CHECK_MS = 4000
# Two unexpected errors this close together: the second is only logged,
# so a failing timer can't open dialogs one after another.
_ERROR_DIALOG_GAP_S = 10.0


class CncMainWindow(QMainWindow):
    # An exception nobody caught (any thread): the hook emits it, the
    # signal brings it to the GUI thread (_on_unexpected_error).
    unexpectedError = Signal(str)

    def __init__(self, ini_path=None, spawn_linuxcnc=True):
        super().__init__()
        self.setWindowTitle("Lyemna CNC Control")
        # Sized for the screen layout once the UI is built
        # (_fit_window_to_layout).
        self.setStyleSheet(f"background-color: {APP_BG};")

        # The machine side, built once and kept when the UI is rebuilt for
        # a new interface theme (see apply_ui_theme).
        self.bridge = LinuxCNCBridge(ini_path=ini_path, spawn=spawn_linuxcnc)
        # One tool table, shown by the viewport's tool rack and edited on
        # the Tools page.
        self.tool_table = ToolTable(self)
        self.tool_table.set_path(self.bridge.tool_table_path())
        self.bridge.toolTableUpdated.connect(self.tool_table.load)
        # One tool library (bits, holders, each tool's bit and holder) for
        # the Tools page, the Settings dialog, both 3D views and ncCam.
        self.tool_library = ToolLibraryStore(self)
        # One copy of the ATC settings for the ATC page and the Settings
        # dialog's ATC category (and the M6 routine's settings file).
        self.atc_settings = AtcSettingsStore(self)
        self.atc_settings.set_tool_table(self.tool_table)
        # One copy of the probe settings for the Probe page and the
        # Settings dialog's Probe category.
        self.probe_settings = ProbeSettingsStore(self)
        # One copy of the tool length sensor settings for the TLS button
        # and the Settings dialog's TLS category.
        self.tls_settings = TlsSettingsStore(self)
        # The zones the tool must not enter (Zones section, map, 3D view),
        # and the guard that stops jogs at their edge.
        self.zone_settings = ZoneSettingsStore(self)
        self.zone_guard = ZoneGuard(self.bridge, self.zone_settings, self)
        # Setup lines sent at each machine-on (Help > Startup G-code).
        self.startup_gcode = StartupGcodeStore(self)
        # Macros (Program > Macros): macros.json and their subroutine files.
        self.macros = MacroStore(self)
        # Plugins (plugins/ next to the ini): enabled ones start now and
        # get a tab on the Plugins page.
        # The designer's current design, for plugins with the "design"
        # permission; kept with the machine side across theme rebuilds.
        self.design_feed = DesignFeed(self)
        # The projects open in the Design section (tabs in the top bar);
        # kept with the machine side, so a theme rebuild loses no edit.
        self.project_session = ProjectSession(self)
        self.project_session.currentChanged.connect(self._apply_design_start)
        self.plugins = PluginManager(self.bridge, parent=self, design_feed=self.design_feed, builtin_dir=BUILTIN_DIR)
        # A plugin's Design view and footer tools (create_design_view /
        # create_design_tools): {plugin id: widget}, rebuilt with the UI.
        self._design_views = {}
        self._design_tools = {}
        self._design_panels = {}
        # A plugin's own sidebar section (create_sidebar_page): {plugin id:
        # page}, rebuilt with the UI; and the sidebar's buttons (Settings ›
        # Sidebar: order, shown), kept across rebuilds.
        self._sidebar_pages = {}
        self._sidebar_layout = sidebar_config.load()
        # Once, here (the manager outlives a theme rebuild).
        self.plugins.activated.connect(self._attach_design_plugin)
        self.plugins.activated.connect(self._attach_sidebar_page)
        self.plugins.deactivated.connect(self._detach_sidebar_page)
        self.design_feed.viewRequested.connect(self._on_design_view_requested)
        self.plugins.deactivated.connect(self._detach_design_plugin)
        # ncCam reads STEP files through a plugin's CAD kernel when one runs.
        self.plugins.activated.connect(self._set_nccam_reader)
        self.plugins.deactivated.connect(self._set_nccam_reader)
        self._postgui = None
        # A rebuild waiting for the program to stop: None, or whether it
        # reloads the theme modules (see _request_rebuild).
        self._pending_rebuild = None
        # Set once the operator confirmed closing (see _confirm_close).
        self._closing = False
        # Restart now (zoom note): main.py starts the app again after the
        # window closed; _restarting skips the Shut Down question.
        self.restart_requested = False
        self._restarting = False
        self._zoom_note = None
        # Ctrl + held down: one note after the last step.
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setSingleShot(True)
        self._zoom_timer.setInterval(350)
        self._zoom_timer.timeout.connect(self._apply_zoom)
        # Screen turning (Settings > Interface > Portrait: turn the screen):
        # the screen whose size changes are followed, a turn waiting for
        # the program to stop, one turn (and its Keep question) at a time,
        # and the turn at start done once.
        self._watched_screen = None
        self._turn_pending = False
        self._turning = False
        self._turned_at_start = False

        # The section buttons hidden by the top bar's menu button; at
        # start as Settings > Interface > Page buttons at start says.
        self._sidebar_hidden = interface_config.load_sidebar_at_start() == "hidden"
        # Settings > Interface > On-screen keyboard (see _apply_keyboard_mode):
        # the saved mode, and the one in use (none in the Desktop layout,
        # set by _build_ui).
        self._keyboard_saved = interface_config.load_keyboard_mode()
        self._keyboard_mode = self._keyboard_saved
        # "Saving settings" over the UI while Settings saves (see
        # _on_settings_save_started). On the window: it outlives a rebuild.
        self._busy = None
        # The bottom panel (_update_fixedside): hidden in the full-view
        # sections unless a program runs, and in the 3D view's fullscreen.
        self._program_running = False
        self._viewport_fullscreen = False
        # The pages column (the Browser) in Design: the project strip's
        # toggle, kept across a theme rebuild.
        self._design_pages_shown = True
        self.bridge.interpIdleChanged.connect(self._on_interp_idle)
        # The landscape layout's slider between the 3D view and the pages
        # (None in the kiosk layout); its width is saved a moment after
        # the last drag, not on every pixel.
        self._split = None
        self._pages_width_timer = QTimer(self)
        self._pages_width_timer.setSingleShot(True)
        self._pages_width_timer.setInterval(500)
        self._pages_width_timer.timeout.connect(self._save_pages_width)
        self._keyboard_hide_timer = QTimer(self)
        self._keyboard_hide_timer.setSingleShot(True)
        self._keyboard_hide_timer.setInterval(250)
        self._keyboard_hide_timer.timeout.connect(self._hide_keyboard_after_typing)
        # Once, on the window (it outlives the UI rebuilds): "When typing"
        # follows the focused field.
        QApplication.instance().focusChanged.connect(self._on_focus_changed)

        self._build_ui()
        self._fit_window_to_layout()
        self._apply_keyboard_mode()
        # F1..F12 open the sections in the sidebar's order (also while it
        # is hidden). Once, on the window: it outlives the UI rebuilds.
        self._section_shortcuts = []
        for number in range(1, SideBarWidget.SHORTCUT_COUNT + 1):
            shortcut = QShortcut(QKeySequence(f"F{number}"), self)
            shortcut.activated.connect(partial(self._section_shortcut, number - 1))
            self._section_shortcuts.append(shortcut)

        # Ctrl + / Ctrl - / Ctrl 0: the UI zoom, from the next start (Qt's
        # scale is read when the app starts; ui_density.py). Once, on the
        # window: it outlives the UI rebuilds. ZoomIn covers Ctrl + and
        # Ctrl = (the same key without Shift).
        self._zoom_shortcuts = []
        for keys, step in ((QKeySequence.ZoomIn, 1), (QKeySequence.ZoomOut, -1),
                           (QKeySequence("Ctrl+0"), 0)):
            shortcut = QShortcut(keys, self)
            shortcut.setContext(Qt.ApplicationShortcut)
            shortcut.activated.connect(partial(self._step_zoom, step))
            self._zoom_shortcuts.append(shortcut)

        # After the UI is bound, so the first values (and any problem with
        # a settings file) reach it.
        self.tool_library.bind(self.bridge)
        self.atc_settings.bind(self.bridge)
        self.probe_settings.bind(self.bridge)
        self.tls_settings.bind(self.bridge)
        self.zone_settings.bind(self.bridge)
        # Once, here: the main window outlives a theme rebuild (_build_ui),
        # which would otherwise connect it again each time.
        self.startup_gcode.ran.connect(self._on_startup_gcode_ran)
        self.startup_gcode.bind(self.bridge)
        self.macros.ran.connect(self._on_macro_ran)
        self.macros.bind(self.bridge)
        # Problems: the dialog for uncaught errors, the last session's
        # crash and errors at start (docs/dev/logs-and-reports.md).
        self._machine_on = False
        self.bridge.machineOnChanged.connect(self._on_machine_on)
        self._problem_open = False
        self._last_error_dialog = 0.0
        self._previous_crash = None     # (findings, lines), set by main.py
        self._start_checked = False
        self.unexpectedError.connect(self._on_unexpected_error)
        app_log.install_excepthook(self.unexpectedError.emit)
        self.plugins.start()

    def _build_ui(self):
        """Every widget, wired to the machine side, arranged in the saved
        screen layout (Settings > Interface). Run again (on a fresh central
        widget) when the interface theme or the layout changes."""
        self.setStyleSheet(f"background-color: {APP_BG};")
        central = QWidget()
        self.setCentralWidget(central)
        layout = interface_config.load_layout()
        self._kiosk = layout == "kiosk"
        # Desktop: landscape's arrangement with no on-screen keyboard; its
        # smaller size is Qt's scale for the whole run (ui_density).
        self._keyboard_mode = interface_config.effective_keyboard_mode(layout, self._keyboard_saved)
        # The HAL section (hal_access.py): only when the machine's ini
        # allows it and Settings > Interface turned it on.
        self._hal_allowed = hal_access.ini_allows(
            self.bridge.read_ini_value(hal_access.INI_SECTION, hal_access.INI_KEY))
        self._hal_editor = self._hal_allowed and interface_config.load_hal_editor()

        root = QVBoxLayout(central)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)
        self.topbar = TopBarWidget(central)
        root.addWidget(self.topbar)
        # The two columns stay in this one splitter for the whole run: a
        # layout change turns it (horizontal / vertical) and moves only the
        # sidebar. Moving a column to another parent made Qt visit each of
        # its thousands of widgets (about 1 s per column on the Pi).
        # Built first, empty, so every widget below is made in its place:
        # a built subtree moved under another parent is styled again
        # (0.8 s of each UI build).
        self._body = QWidget(central)
        self._body_row = QHBoxLayout(self._body)
        self._body_row.setContentsMargins(1, 1, 1, 1)
        self._body_row.setSpacing(3)
        self._body_split = QSplitter(Qt.Horizontal, self._body)
        self._body_split.setChildrenCollapsible(False)
        # Both orientations' handles, set once: a stylesheet set on the
        # splitter restyles every widget in it (about 1 s), so a layout
        # change must not set one. Landscape: a grip to slide; portrait:
        # only the gap.
        self._body_split.setObjectName("bodySplit")
        self._body_split.setStyleSheet(
            f"QSplitter#bodySplit::handle:horizontal {{ background: {BORDER}; margin: 40px 4px; "
            "border-radius: 2px; }"
            " QSplitter#bodySplit::handle:vertical { background: transparent; }"
        )
        # left_container: the 3D view (or ncCam / Design / Zones view) and
        # Spindle / Feed / Main. right_container: the pages, the keyboard
        # and its Show button. Both layouts keep these two groups, so the
        # fullscreen modes (_set_viewport_fullscreen, _set_help_fullscreen)
        # work the same in either.
        self.left_container = QWidget()
        self._body_split.addWidget(self.left_container)
        self.left_container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        left_col = QVBoxLayout(self.left_container)
        left_col.setContentsMargins(1, 1, 1, 1)
        left_col.setSpacing(3)
        self.right_container = QWidget()
        self._body_split.addWidget(self.right_container)
        right_col = QVBoxLayout(self.right_container)
        right_col.setContentsMargins(1, 2, 1, 2)
        right_col.setSpacing(3)
        self._body_split.splitterMoved.connect(self._on_split_moved)
        self._body_row.addWidget(self._body_split, stretch=1)
        # Desktop's 0.8: parts of the columns move after a page change and
        # left a band of the old page on the screen (vtk_gl_widget).
        self._fractional_repaint = FractionalRepaint(self._body)
        for column in (self.left_container, self.right_container):
            self._fractional_repaint.watch(column)
        root.addWidget(self._body, stretch=1)

        # The kiosk shows the sections as a row under Spindle / Feed / Main
        # (_arrange puts it in its place).
        self.sidebar = SideBarWidget(self._body, horizontal=self._kiosk, hal=self._hal_editor,
                                     sections=self._sidebar_sections())
        # The width the kiosk needs with every section button in the row
        # and the full top bar; on a narrower screen both go compact (see
        # _fit_window_to_layout).
        self._kiosk_full_width = max(
            self.topbar.minimumSizeHint().width(), self.sidebar.minimumSizeHint().width()
        ) + 4

        self.left_views = QStackedWidget(self.left_container)
        self.viewport = Viewport3DWidget(self.left_views)
        # ncCam's own 3D view takes the viewport's place while its page is
        # open (see _on_section_selected).
        self.nccam_view = NcCamView(self.left_views)
        # The part designer's 2D drawing (the Design section).
        self.design_canvas = DesignCanvas(self.left_views)
        # ...or a plugin's 3D view of it (2D | 3D in the view's corner).
        self.design_area = DesignArea(self.design_canvas, self.left_views)
        self.left_views.addWidget(self.viewport)
        self.left_views.addWidget(self.nccam_view)
        self.left_views.addWidget(self.design_area)
        # The Design section's Start page: before a project is open, and
        # from the top bar's Start (the pages column hides meanwhile).
        self.start_page = StartPage(self.left_views)
        self.left_views.addWidget(self.start_page)
        # The Zones map (the Zones section).
        self.zone_map = ZoneMap(self.left_views)
        self.left_views.addWidget(self.zone_map)
        # The HAL node canvas (the HAL section), only when it is enabled:
        # otherwise its modules are never imported.
        self.hal_canvas = None
        self.hal_view = None
        self._hal_pages_shown = True     # the pages column in the HAL section
        if self._hal_editor:
            from .widgets.hal_node_canvas import HalNodeCanvas
            # The open graphs' tabs (the HAL page's graph_tabs, put in at
            # bind) above the canvas.
            self.hal_view = QWidget(self.left_views)
            hal_column = QVBoxLayout(self.hal_view)
            hal_column.setContentsMargins(0, 0, 0, 0)
            hal_column.setSpacing(0)
            # The HAL text panel goes left of the canvas (bind), in a
            # splitter so its width can be dragged.
            self._hal_split = QSplitter(Qt.Horizontal, self.hal_view)
            self._hal_split.setChildrenCollapsible(False)
            self._hal_split.setHandleWidth(_SPLIT_HANDLE_WIDTH)
            self._hal_split.setStyleSheet(
                f"QSplitter::handle:horizontal {{ background: {BORDER}; margin: 40px 2px; border-radius: 2px; }}"
            )
            self.hal_canvas = HalNodeCanvas(self._hal_split)
            self._hal_split.addWidget(self.hal_canvas)
            hal_column.addWidget(self._hal_split, stretch=1)
            self.left_views.addWidget(self.hal_view)
        left_col.addWidget(self.left_views, stretch=1)
        self.left_views.currentChanged.connect(self._fractional_repaint.poke)
        self._fractional_repaint.watch(self.left_views)

        self.fixedside = FixedSideWidget(self.left_container)
        left_col.addWidget(self.fixedside)
        # A plugin's full page hides it (_apply_full_page); a new UI starts
        # with it shown.
        self._full_page = False

        # When the keyboard is hidden, stackside expands to fill the room
        # (see _hide_keyboard/_show_keyboard).
        self.stackside = StackSideWidget(self.right_container, kiosk=self._kiosk, hal=self._hal_editor)
        right_col.addWidget(self.stackside, stretch=1)
        self.stackside.pageChanged.connect(self._fractional_repaint.poke)

        self.keyboard = OnScreenKeyboardWidget(self.right_container)
        # As tall as the Spindle / Feed / Main sections beside it, so their
        # tops and bottoms line up: the fixed side is 1 px inside the left
        # column's 1 px margin, the keyboard sits in the right column's
        # 2 px margin, so it is 2 px shorter.
        self.keyboard.setFixedHeight(self.fixedside.minimumHeight() - 2)
        right_col.addWidget(self.keyboard)

        # Lives below the keyboard so "bring the keyboard back" stays
        # anchored right where the keyboard itself disappeared from -
        # only one of the two is ever visible at a time (see
        # _hide_keyboard/_show_keyboard).
        self.show_keyboard_btn = QPushButton(self.right_container)
        self.show_keyboard_btn.setIcon(icon("keyboard.svg"))
        self.show_keyboard_btn.setIconSize(QSize(32, 32))
        self.show_keyboard_btn.setFixedHeight(48)
        self.show_keyboard_btn.setToolTip("Show Keyboard")
        self.show_keyboard_btn.setStyleSheet(BUTTON_STYLE)
        self.show_keyboard_btn.setVisible(False)
        self.show_keyboard_btn.clicked.connect(self._show_keyboard)
        right_col.addWidget(self.show_keyboard_btn)

        self._arrange()

        self._central = central
        self.settings_overlay = SettingsDialog(central)

        self._wire_signals()

        # TEMPORARY DEBUG HOOK - remove once the resetBlocked warning
        # (viewport banner + Problems-tab entry) has been visually
        # verified. Reset is normally disabled while E-Stop is tripped,
        # so there's no ordinary click path to exercise the warning -
        # this bypasses the disabled button to call _toggle_power()
        # directly, same as a real (if impossible-in-the-UI) stray click.
        self._debug_reset_blocked_shortcut = QShortcut(QKeySequence("Ctrl+Shift+R"), central)
        self._debug_reset_blocked_shortcut.activated.connect(self.fixedside._toggle_power)

    def _arrange(self):
        """Place the sidebar and turn the body's splitter for the layout."""
        if self._kiosk:
            self._arrange_kiosk()
        else:
            self._arrange_landscape()

    def _arrange_landscape(self):
        """Sidebar | 3D view over Spindle / Feed / Main | pages over the
        keyboard, for a wide screen."""
        split = self._body_split
        self._body_row.insertWidget(0, self.sidebar)
        split.setOrientation(Qt.Horizontal)
        # Fixed width for the pages (not a stretch ratio against
        # left_container) so the stack/keyboard column stays the same
        # width regardless of how the window is resized - only the left
        # column (viewport) grows or shrinks. With the keyboard Off, the
        # handle slides (_apply_pages_width).
        split.setHandleWidth(_SPLIT_HANDLE_WIDTH)
        # The 3D view stretches: it takes all the width the window has
        # beyond the pages' own (_apply_pages_width), on every resize.
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        self._split = split
        self._apply_pages_width()
        # Again once laid out: before, the splitter has no width to share.
        QTimer.singleShot(0, self._apply_pages_width)

    # The kiosk's height split between the 3D view (with Spindle / Feed /
    # Main) and the page (with the keyboard), 5 : 4 as the operator asked:
    # on a 1080 x 1920 screen the 3D view gets about 700 px and the page
    # about 500-520 above the keyboard. The kiosk Machine page (DRO beside
    # the jogging) still shows whole there: its console tabs shrink, and it
    # needs only 431 px. A page taller than its share scrolls (stackside's
    # VerticalScrollArea).
    _KIOSK_VIEW_STRETCH = 5
    _KIOSK_PAGE_STRETCH = 4

    def _arrange_kiosk(self):
        """Everything top to bottom, the full width each, for a screen
        turned upright: 3D view, Spindle / Feed / Main, the section
        buttons in a row, the page, the keyboard."""
        split = self._body_split
        self._split = None
        # The pages' width rules are landscape's: here they take the width.
        self.right_container.setMinimumWidth(0)
        self.right_container.setMaximumWidth(16777215)   # QWIDGETSIZE_MAX
        split.setOrientation(Qt.Vertical)
        split.insertWidget(1, self.sidebar)
        # No handles to drag (the split is fixed), only the gap.
        split.setHandleWidth(3)
        for index in range(split.count()):
            split.handle(index).setEnabled(False)
            split.handle(index).setCursor(Qt.ArrowCursor)
        split.setStretchFactor(0, self._KIOSK_VIEW_STRETCH)
        split.setStretchFactor(1, 0)
        split.setStretchFactor(2, self._KIOSK_PAGE_STRETCH)
        self._apply_kiosk_split()
        QTimer.singleShot(0, self._apply_kiosk_split)

    def _apply_kiosk_split(self):
        """The 5 : 4 heights (the sidebar row keeps its own)."""
        if not self._kiosk:
            return
        split = self._body_split
        row = self.sidebar.height() if self.sidebar.isVisible() else 0
        room = max(0, split.height() - row - 2 * split.handleWidth())
        if room <= 0:
            return
        stretch = self._KIOSK_VIEW_STRETCH + self._KIOSK_PAGE_STRETCH
        view = room * self._KIOSK_VIEW_STRETCH // stretch
        split.setSizes([view, row, room - view])

    # Window size per layout, as on the screens they are made for; the
    # window is kept inside the screen's free area.
    _LANDSCAPE_SIZE = (1910, 1010)
    _KIOSK_SIZE = (1080, 1910)

    def _fit_window_to_layout(self):
        """Size the window for the layout inside the screen's free area.
        The kiosk takes the whole free area (it is made for a screen of its
        own), and goes compact when the screen is narrower than its full
        row of section buttons and top bar."""
        screen = self.screen() or QApplication.primaryScreen()
        free = screen.availableGeometry() if screen is not None else None
        self._set_compact(self._kiosk and free is not None
                          and free.width() < self._kiosk_full_width)
        if self.isMaximized() or self.isFullScreen():
            return
        width, height = self._KIOSK_SIZE if self._kiosk else self._LANDSCAPE_SIZE
        if free is None:
            self.resize(width, height)
            return
        # The window frame (title bar, borders) takes room too.
        frame = self.frameGeometry().size() - self.geometry().size() if self.isVisible() else None
        frame_w = frame.width() if frame is not None else 0
        frame_h = frame.height() if frame is not None else 0
        if self._kiosk:
            width, height = free.width() - frame_w, free.height() - frame_h
        else:
            width = min(width, free.width() - frame_w)
            height = min(height, free.height() - frame_h)
        self.resize(width, height)
        if self._kiosk or not free.contains(self.frameGeometry()):
            self.move(free.topLeft())

    def _set_compact(self, compact):
        """Settings and Help in the top bar instead of the section row."""
        self.sidebar.set_compact(compact)
        self.topbar.set_compact(compact)

    def apply_ui_theme(self):
        """Rebuild the UI in the saved interface theme, without restarting
        (see _rebuild_ui)."""
        self._request_rebuild(
            reload_modules=True,
            title="Interface theme",
            message="The new theme is saved. It is applied as soon as the program stops.",
        )

    def apply_layout(self):
        """The saved screen layout (Settings > Interface), live: the same
        widgets in the other arrangement (_switch_layout), the window sized
        for it, and the screen turned for it when Settings asks to.
        Desktop's size and icons come at the next start (_apply_zoom)."""
        self._switch_layout()
        self._request_screen_turn()
        if ui_density.zoom_locked() and ui_density.active() != interface_config.is_desktop():
            QTimer.singleShot(0, self._tell_size_at_next_start)
        elif self._scale_differs():
            self._show_zoom_note(interface_config.load_zoom(), False)

    def _switch_layout(self):
        """Move the built widgets into the saved layout's arrangement. Was a
        rebuild of the whole UI (every page and both 3D views made again):
        up to 30 s on the Pi. Nothing is deleted but the sidebar, which is
        a column or a row; the 3D view keeps its scene, a program its place
        and a held jog its button."""
        layout = interface_config.load_layout()
        kiosk = layout == "kiosk"
        self._keyboard_mode = interface_config.effective_keyboard_mode(layout, self._keyboard_saved)
        if kiosk != self._kiosk:
            self._kiosk = kiosk
            self.setUpdatesEnabled(False)       # one paint, in the new arrangement
            try:
                self._replace_sidebar()
                self._arrange()
            finally:
                self.setUpdatesEnabled(True)
        self._apply_keyboard_mode()
        self._fit_window_to_layout()
        if not self._kiosk:
            self._apply_pages_width()
            QTimer.singleShot(0, self._apply_pages_width)   # once laid out
        self._full_page = False
        self._apply_full_page()

    def _replace_sidebar(self):
        """The sidebar for the layout: a column (landscape) or a row
        (portrait), with the same buttons and the same one checked."""
        old = self.sidebar
        # Out of its place first: a splitter keeps a hidden child's slot.
        old.hide()
        old.setParent(None)
        old.deleteLater()
        self.sidebar = SideBarWidget(self._body, horizontal=self._kiosk, hal=self._hal_editor,
                                     sections=self._sidebar_sections())
        self.sidebar.sectionSelected.connect(self._on_section_selected)
        self.sidebar.shutdownRequested.connect(self.close)
        self.sidebar.set_active_section(getattr(self, "_last_section", "Machine"))
        self.sidebar.setVisible(not self._sidebar_hidden)
        self._kiosk_full_width = max(
            self.topbar.minimumSizeHint().width(), self.sidebar.minimumSizeHint().width()
        ) + 4

    def _tell_size_at_next_start(self):
        # Only with QT_SCALE_FACTOR set by hand (a launcher or the system):
        # that scale wins, so the layout's size can't change.
        show_info(
            self,
            "Screen layout",
            "The layout is arranged now. Its size stays as it is: this computer sets "
            "the controller's scale itself (QT_SCALE_FACTOR).",
        )

    def _on_developer_mode(self, on):
        # Saved in Settings: the HAL section's Examples button follows now.
        if self.stackside.hal_page is not None:
            self.stackside.hal_page.set_developer_mode(on)

    def _on_hal_editor_changed(self, _on):
        # After the dialog has closed: the rebuild deletes it.
        QTimer.singleShot(0, self.apply_hal_editor)

    def apply_hal_editor(self):
        """Rebuild the UI with or without the HAL section (Settings >
        Interface > HAL editor; hal_access.py)."""
        self._request_rebuild(
            reload_modules=False,
            title="HAL editor",
            message="The HAL editor setting is saved. It is applied as soon as the program stops.",
        )

    # -- turning the screen (display_rotation.py) ------------------------------

    def _request_screen_turn(self):
        """Turn the screen for the saved layout now, or once the program
        stops: a turn resizes everything, and its Keep question must not
        wait on top of a running job."""
        if self.bridge.interp_idle:
            QTimer.singleShot(0, self._turn_screen_confirmed)
        elif not self._turn_pending:
            self._turn_pending = True
            self.bridge.interpIdleChanged.connect(self._apply_pending_turn)

    def _apply_pending_turn(self, idle):
        if idle and self._turn_pending:
            self._turn_pending = False
            self.bridge.interpIdleChanged.disconnect(self._apply_pending_turn)
            QTimer.singleShot(0, self._turn_screen_confirmed)

    def _turn_screen_confirmed(self):
        self._turn_screen(confirm=True)

    def _turn_screen_at_start(self):
        # Already kept by the operator when it was chosen: no question.
        self._turn_screen(confirm=False)

    def _turn_screen(self, confirm):
        """Turn the screen to what the saved layout needs. With `confirm`,
        ask to keep it and turn it back unless the operator taps Keep in
        time. Problems go to the Problems tab (and a window with
        `confirm`): the controller works on in any orientation."""
        target = display_rotation.rotation_for(
            interface_config.load_layout(), interface_config.load_portrait_turn()
        )
        if target is None or self._turning:
            return
        self._turning = True
        try:
            screen = self.screen()
            try:
                connected = display_rotation.outputs()
                output = display_rotation.pick_output(
                    screen.name() if screen is not None else None, connected)
                before = connected[output]
                if before == target:
                    return
                notes = display_rotation.set_rotation(output, target)
            except display_rotation.DisplayError as exc:
                self._screen_problem(f"Screen not turned: {exc}.", confirm)
                return
            for note in notes:
                self._screen_problem(note, confirm)
            if not confirm or before is None:
                return
            kept = ask_confirm_countdown(
                self, "Screen turned",
                "Keep this screen orientation? It turns back in {seconds} s.",
                display_rotation.KEEP_SECONDS, confirm="Keep", cancel="Turn Back",
            )
            if kept:
                return
            try:
                display_rotation.set_rotation(output, before)
            except display_rotation.DisplayError as exc:
                self._screen_problem(f"Screen not turned back: {exc}.", True)
                return
            self.stackside.machine_panel.log_problem(
                "Screen turned back: tap Keep to keep a new orientation "
                "(Settings > Interface > Portrait: turn the screen).")
        finally:
            self._turning = False

    def _screen_problem(self, message, show):
        self.stackside.machine_panel.log_problem(message)
        if show:
            show_warning(self, "Screen", message)

    def _watch_screen(self, screen=None):
        """Follow the size of the screen the window is on: a turned (or
        changed) screen refits the window and the compact row."""
        screen = screen or self.screen()
        if screen is self._watched_screen:
            return
        if self._watched_screen is not None:
            try:
                self._watched_screen.availableGeometryChanged.disconnect(self._on_screen_resized)
            except (RuntimeError, TypeError):
                pass  # the old screen is gone (unplugged)
        self._watched_screen = screen
        if screen is not None:
            screen.availableGeometryChanged.connect(self._on_screen_resized)
        self._fit_window_to_layout()

    def _on_screen_resized(self, _geometry):
        self._fit_window_to_layout()

    def _on_portrait_turn_changed(self, _key):
        self._request_screen_turn()

    # -- "Saving settings" while Settings saves ---------------------------------

    # How long the popup stays after the work: the taps made during the
    # freeze are handled meanwhile, and land on it (modal), not on the UI.
    BUSY_SETTLE_MS = 250

    def _on_settings_save_started(self):
        """Saving can freeze the UI for a moment (settings files, generated
        G-code, the 3D views, a rebuild for a new theme or layout): show a
        modal "please wait" first, so a tap meanwhile does nothing."""
        if self._busy is None:
            self._busy = BusyDialog(
                self, "Saving settings",
                "Please wait: the settings are being saved and applied.",
            )
        self._busy.show_now()

    def _on_settings_save_finished(self):
        # A rebuild or a new theme the save asked for runs from a 0 ms
        # timer queued during the save: queue behind it, so the popup stays
        # up until it is done.
        QTimer.singleShot(0, self._settle_busy)

    def _settle_busy(self):
        QTimer.singleShot(self.BUSY_SETTLE_MS, self._close_busy)

    def _close_busy(self):
        busy, self._busy = self._busy, None
        if busy is not None:
            busy.finish()
            busy.deleteLater()

    def _nccam_stock_size(self):
        # Looked up at each tap: the ncCam page is rebuilt with the UI.
        return self.stackside.nccam_page.stock_size()

    def _on_toolpath_colors_changed(self):
        # After the dialog has closed: the rebuild deletes it.
        QTimer.singleShot(0, self.apply_toolpath_colors)

    def apply_toolpath_colors(self):
        """Settings > 3D View > Colors saved: theme.py reads the path
        colours when it is imported, so the UI is rebuilt with the modules
        reloaded, as for a new theme."""
        self._request_rebuild(
            reload_modules=True,
            title="Path colours",
            message="The new colours are saved. They are applied as soon as the program stops.",
        )

    def _request_rebuild(self, reload_modules, title, message):
        """Rebuild now, or once the program stops: deleting the widgets
        while a job runs could disturb it. Two requests while waiting make
        one rebuild."""
        if not self.bridge.interp_idle:
            pending = self._pending_rebuild
            if pending is None:
                self.bridge.interpIdleChanged.connect(self._apply_pending_rebuild)
                show_info(self, title, message)
            self._pending_rebuild = bool(pending) or reload_modules
            return
        self._rebuild_ui(reload_modules)

    def _apply_pending_rebuild(self, idle):
        if idle and self._pending_rebuild is not None:
            reload_modules = self._pending_rebuild
            self._pending_rebuild = None
            self.bridge.interpIdleChanged.disconnect(self._apply_pending_rebuild)
            QTimer.singleShot(0, lambda: self._rebuild_ui(reload_modules))

    def _rebuild_ui(self, reload_modules):
        """The machine side (LinuxCNC connection, HAL pins, tool table,
        settings, plugins) is kept; the widgets are deleted and built
        again - from re-imported modules for a new theme
        (theme_reload.py) - then get the current state."""
        # A held jog button or arrow key can't send its release once its
        # widget is gone, so stop those jogs first.
        self.stackside.machine_panel.stop_all_jogs()
        # The project shown keeps its edits and Undo (the page is rebuilt).
        self.projects.stash()

        state = {
            "section": self._last_section,
            "keyboard_hidden": self.show_keyboard_btn.isVisibleTo(self),
            "program": self.stackside.current_file_path(),
            "logs": self.stackside.machine_panel.log_snapshot(),
        }
        # Release the 3D views' OpenGL windows before Qt deletes their widgets.
        self.viewport.shutdown()
        self.stackside.nccam_page.shutdown()
        self.nccam_view.shutdown()
        self.stackside.plugins_page.shutdown()
        self._shutdown_design_plugins()
        self._shutdown_sidebar_pages()
        self.topbar.shutdown()
        # Deleted now, not later: a new app stylesheet (below) restyles every
        # widget still alive, the old UI too (about 8 s on the Pi), and
        # takeCentralWidget restyled the whole old tree again as it left the
        # window (1.4 s). Safe here: rebuilds run from a 0 ms timer, never
        # from a slot of the old widgets.
        old = self.centralWidget()
        old.hide()
        shiboken6.delete(old)

        if reload_modules:
            theme_reload.reload_theme_modules()
            # This module was reloaded too: the names below are the new ones.
            interface_config.apply_palette(QApplication.instance())
            interface_config.apply_to_app()
        self._build_ui()
        self._fit_window_to_layout()
        self.viewport.initialize()

        self.stackside.machine_panel.restore_logs(state["logs"])
        # A section that went away with the rebuild (the HAL editor turned
        # off): back to Machine.
        if not self.stackside.has_section(state["section"]):
            state["section"] = "Machine"
        self.sidebar.set_active_section(state["section"])
        self._on_section_selected(state["section"])
        self._apply_keyboard_mode()
        if state["keyboard_hidden"] and self._keyboard_mode == "shown":
            self._hide_keyboard()
        # Stores and the tool table send their state only when it changes.
        for store in (self.atc_settings, self.probe_settings, self.tls_settings, self.zone_settings):
            store.changed.emit(store.settings)
        self.tool_table.changed.emit()
        self.bridge.replay_state()
        program = state["program"]
        if program and Path(program).is_file():
            # The program stays loaded in LinuxCNC; only the views need it.
            QTimer.singleShot(0, lambda: self._show_program(program))

    def _scale_differs(self):
        """The saved layout and zoom ask for another UI scale than the one
        this run started with (and QT_SCALE_FACTOR wasn't set by hand):
        it comes at the next start."""
        if ui_density.zoom_locked():
            return False
        layout = interface_config.load_layout()
        wanted = ui_density.scale_for(layout, interface_config.load_zoom())
        return (abs(wanted - ui_density.scale()) > 1e-6
                or ui_density.active() != (layout == "desktop"))

    def _show_program(self, path):
        try:
            self.viewport.load_gcode_file(path)
        except GcodeParseError as exc:
            self.stackside.machine_panel.log_problem(f"Program not shown again: {exc}")
            return
        text = Path(path).read_text(encoding="ascii", errors="ignore")
        self.stackside.set_program_text(path, text)

    def showEvent(self, event):
        super().showEvent(event)
        self.viewport.initialize()
        self._launch_bridge()
        handle = self.windowHandle()
        if handle is not None and not self._turned_at_start:
            handle.screenChanged.connect(self._watch_screen)
        self._watch_screen()
        if not self._turned_at_start:
            self._turned_at_start = True
            QTimer.singleShot(0, self._turn_screen_at_start)
        if not self._start_checked:
            self._start_checked = True
            app_log.mark_ui_started()
            QTimer.singleShot(_START_CHECK_MS, self._check_start)
        # Deferred past this event: the viewport's VTK render window
        # hasn't been through its first paint/resize yet here, so
        # fit_view()'s ResetCamera() would compute against a stale/
        # degenerate viewport size and zoom in far too tight. Queuing
        # this for right after the event loop's next iteration lets the
        # widget settle to its real on-screen size first.
        QTimer.singleShot(0, self._load_default_reference_model)

    def _hal_ui_actions(self):
        """The UI buttons a graph's halui pins press in the HAL section's
        Run (hal_hints.UI_PINS): the same buttons and checks an operator
        gets, so Play still refuses a program that enters a zone."""
        fixed, bridge = self.fixedside, self.bridge
        return {
            "play": self.viewport.play_btn.click,
            "pause": self.viewport.pause_btn.click,
            "resume": self.viewport.play_btn.click,
            "stop": self.viewport.stop_btn.click,
            "home_all": self.stackside.machine_panel._home_btn.click,
            "machine_on": bridge.machine_on,
            "machine_off": bridge.machine_off,
            "estop": bridge.estop,
            "estop_reset": bridge.estop_reset,
            "spindle_fwd": lambda: fixed._command_spindle(1),
            "spindle_rev": lambda: fixed._command_spindle(-1),
            "spindle_stop": lambda: fixed._command_spindle(0),
            "flood_on": lambda: bridge.set_flood(True),
            "flood_off": lambda: bridge.set_flood(False),
            "mist_on": lambda: bridge.set_mist(True),
            "mist_off": lambda: bridge.set_mist(False),
        }

    def closeEvent(self, event):
        # Shutdown and the window's own close both end here: ask first, as
        # a stray tap would stop LinuxCNC (it exits with its display) and
        # any program it runs.
        hal_page = self.stackside.hal_page
        if not self.stackside.tool_table_page.confirm_leave() \
                or (hal_page is not None and not hal_page.confirm_leave()) \
                or not self.projects.confirm_quit() or not self._confirm_close():
            event.ignore()
            return
        # A slide still waiting for its save (500 ms after the drag): the
        # next start opens at it.
        if self._pages_width_timer.isActive():
            self._pages_width_timer.stop()
            self._save_pages_width()
        # Simulator only (no-op otherwise): remember where the tool is so
        # the next start puts it back there - see sim_position.py.
        position = self.bridge.machine_position()
        if position is not None:
            sim_position.save(self.bridge.ini_path, position)
        # Release both 3D views' OpenGL windows while their native windows
        # still exist; otherwise the renders that still arrive while Qt tears
        # the window down fail ("wglMakeCurrent failed ... handle is invalid").
        self.viewport.shutdown()
        self.stackside.nccam_page.shutdown()
        self.nccam_view.shutdown()
        self.stackside.plugins_page.shutdown()
        self._shutdown_design_plugins()
        self._shutdown_sidebar_pages()
        self.topbar.shutdown()
        self.plugins.shutdown()
        self.bridge.shutdown()
        logging.getLogger("lyemna").info("Controller closed")
        app_log.end_session()
        super().closeEvent(event)

    # -- problems: what happened, why, how to fix it --------------------------------

    def set_previous_crash(self, findings, lines):
        """The last session's crash (found by main.py before this one
        began): explained once the window is up."""
        self._previous_crash = (list(findings), list(lines)) if findings else None

    def _setup_flow(self):
        """The setup wizard / Open / simulator flow (Settings › Setup and
        the welcome), for the configuration running now."""
        from .widgets.machine_settings_page import MachineSetupFlow  # noqa: PLC0415

        return MachineSetupFlow(self, self.bridge.ini_path, self._can_switch_machine, self._switch_machine)

    def _can_switch_machine(self):
        """Another configuration can start at once: in the simulation
        (the app restarts itself), or under main.py's launcher, which
        starts LinuxCNC again when this session closes."""
        return self.bridge.is_simulated or os.environ.get("LYEMNA_LAUNCHER") == "1"

    def _switch_machine(self, ini):
        if self.bridge.is_simulated:
            self._restart_for_zoom()
            return
        machine_store.request_switch(ini)
        if not self.close():
            machine_store.take_switch()     # kept open: no switch later either

    def _show_welcome(self):
        """The first start's welcome (until it is answered)."""
        from .widgets.welcome_dialog import WelcomeDialog  # noqa: PLC0415

        ini = Path(self.bridge.ini_path) if self.bridge.ini_path else None
        current = ini.name if ini is not None and ini.name != "lyemna_sim.ini" else ""
        dialog = WelcomeDialog(self, current)
        if dialog.exec() != QDialog.Accepted:
            return
        flow = self._setup_flow()
        if dialog.choice == "keep":
            machine_store.set_start_ini(ini)
            return
        machine_store.set_chosen()
        if dialog.choice == "setup":
            flow.wizard()
        elif dialog.choice == "open":
            flow.open_ini()
        elif dialog.choice == "sim" and current:
            flow.use_simulator()

    def _check_start(self):
        """After the start: the last session's crash, then any error
        logged while starting, in the problem dialog."""
        if self._previous_crash is not None:
            findings, lines = self._previous_crash
            self._previous_crash = None
            self.report_problems(findings, lines, "The controller closed by itself last time")
        errors = app_log.recent_lines(logging.ERROR)
        if errors:
            lines = app_log.recent_lines()
            findings = diagnosis.diagnose(lines, include_reported=False)
            if findings:
                self.report_problems(findings, lines, "A problem at start")
        if not machine_store.chosen():
            QTimer.singleShot(0, self._show_welcome)

    def _on_unexpected_error(self, _text):
        now = time.monotonic()
        if self._problem_open or now - self._last_error_dialog < _ERROR_DIALOG_GAP_S:
            return      # logged already; one dialog at a time
        self._last_error_dialog = now
        lines = app_log.recent_lines()
        findings = diagnosis.diagnose(lines, include_reported=False)
        # The newest first: the error that just happened.
        self.report_problems(list(reversed(findings)), lines, "Something went wrong")

    def report_problems(self, findings, lines, title=None, startup=False):
        """The problem dialog: each finding's what / why / how to fix,
        the log with its lines marked, Help and the bug report."""
        from .widgets.problem_dialog import ProblemDialog  # noqa: PLC0415 - only when needed

        if self._problem_open:
            return None
        self._problem_open = True
        try:
            dialog = ProblemDialog(self, findings, lines, title=title, startup=startup,
                                   open_help=self._open_help_topic, plugin_contact=self._plugin_contact)
            dialog.exec()
        finally:
            self._problem_open = False
        return dialog

    def _open_help_topic(self, heading):
        """The Help page at the troubleshooting `heading` (a small manual
        window when the Help section is not in the sidebar)."""
        if self.settings_overlay.isVisible():
            self.settings_overlay.close_overlay()
        if self.stackside.has_section("Help"):
            self.sidebar.set_active_section("Help")
            self._on_section_selected("Help")
            self.stackside.help_page.open_topic(diagnosis.TROUBLESHOOTING, heading)
            return
        from .widgets.problem_dialog import show_manual_section  # noqa: PLC0415

        show_manual_section(self, diagnosis.TROUBLESHOOTING, heading)

    def _plugin_contact(self, plugin):
        """(e-mail, name) of the plugin's author from its plugin.json,
        found by id or by name; ("", plugin) when it gives none."""
        for entry in self.plugins.installed():
            manifest = entry.manifest
            if manifest is not None and plugin in (entry.id, manifest.name):
                return getattr(manifest, "contact", "") or "", manifest.name
        return "", plugin

    def _on_machine_on(self, on):
        self._machine_on = bool(on)

    def _crash_allowed(self):
        """Settings › Logs › Simulate a crash: only with the machine off
        and no program running (LinuxCNC goes on without its screen)."""
        if self._machine_on or self._program_running:
            return False, "Switch the machine off (and stop any program) first: the controller's screen " \
                          "is how you stop a job, and LinuxCNC keeps running without it."
        return True, ""

    def _step_zoom(self, step):
        """Ctrl + (1), Ctrl - (-1) or Ctrl 0 (back to 100 %)."""
        zoom = interface_config.load_zoom()
        if step == 0:
            zoom = interface_config.DEFAULT_ZOOM
        else:
            zoom = interface_config.clamp_zoom(zoom + step * interface_config.ZOOM_STEP)
        interface_config.save_zoom(zoom)
        self._zoom_changed(zoom)

    def _zoom_changed(self, _zoom=None):
        """A new saved zoom (Ctrl keys, Settings > Interface): its note a
        moment after the last press, so holding Ctrl + shows one."""
        self._zoom_timer.start()

    def _apply_zoom(self):
        """The saved zoom comes at the next start: Qt's scale is set once,
        at start. Changed live it left old pictures on the screen and took
        up to 30 s (docs/dev/screen-layout.md)."""
        self._show_zoom_note(interface_config.load_zoom(), not self._scale_differs())

    def _show_zoom_note(self, zoom, applied=False):
        """The new zoom at the top of the window: applied now, or from the
        next start with Restart now where that is safe."""
        from .widgets.zoom_note import ZoomNote
        if self._zoom_note is not None:
            self._zoom_note.deleteLater()
        self._zoom_note = ZoomNote(self, zoom, not applied and self._can_restart(), applied)
        self._zoom_note.restartRequested.connect(self._restart_for_zoom)
        self._zoom_note.show_percent(zoom)

    def _can_restart(self):
        """Only without a LinuxCNC session: LinuxCNC exits with its display,
        so on a machine (or the Linux sim) closing the UI stops it all."""
        return self.bridge.is_simulated

    def _restart_for_zoom(self):
        if not self._can_restart():
            return
        self.restart_requested = True
        self._restarting = True
        if not self.close():
            # An unsaved page kept the window open: no restart.
            self.restart_requested = False
            self._restarting = False

    def _confirm_close(self):
        """True when the operator confirms closing the controller. Asked
        once: Qt may send a second close event while the window goes."""
        if self._closing:
            return True
        if getattr(self, "_restarting", False):
            # Asked for with Restart now (simulation only, nothing runs).
            self._closing = True
            return True
        if self.bridge.interp_idle:
            text = "Close the controller? LinuxCNC stops with it."
        else:
            text = ("A program is running. Closing the controller stops LinuxCNC "
                    "and the program. Close anyway?")
        if not ask_confirm(self, "Shut Down", text, confirm="Shut Down", cancel="Cancel",
                           destructive=True):
            return False
        self._closing = True
        return True

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "settings_overlay", None) is not None:
            self.settings_overlay.reflow()
        # The pages' width again once the splitter has its new size (after
        # this event's layout): at start the window is shown small and
        # then maximized, and a width set before that was lost - the
        # splitter gave the pages what they ask for (~730 px) and the 3D
        # view only the growth.
        if getattr(self, "_split", None) is not None:
            QTimer.singleShot(0, self._reapply_pages_width)
        elif getattr(self, "_kiosk", False) and getattr(self, "_body_split", None) is not None:
            QTimer.singleShot(0, self._apply_kiosk_split)

    def _reapply_pages_width(self):
        # Not while a drag's width waits to be saved (it would snap back),
        # nor in a fullscreen (Help's or the 3D view's hides a column).
        if self._split is None or self._pages_width_timer.isActive():
            return
        if self.left_container.isHidden() or self.right_container.isHidden():
            return
        self._apply_pages_width()

    def _launch_bridge(self):
        if getattr(self, "_bridge_launched", False):
            return
        self._bridge_launched = True
        try:
            self.bridge.launch()
        except RuntimeError as exc:
            show_error(self, "LinuxCNC", f"Could not connect to LinuxCNC: {exc}")
            return
        if not self.bridge.is_simulated:
            sim_position.restore(self.bridge.ini_path)
        self._run_postgui_halfiles()

    def _run_postgui_halfiles(self):
        # The GUI, not LinuxCNC, loads POSTGUI_HALFILE (see postgui.py) -
        # after the UI's own HAL pins (lyemna-ui.*, created by the top bar)
        # exist. Only against a real session: the simulation has no HAL.
        if self.bridge.is_simulated:
            return
        self._postgui = PostGuiHalRunner(self.bridge.ini_path, self)
        self._postgui.failed.connect(self.stackside.machine_panel.log_problem)
        self._postgui.start()

    def _wire_signals(self):
        self.stackside.gcodeLoadRequested.connect(self._load_program_file)
        self.stackside.gcodeCloseRequested.connect(self._close_program_file)
        self.stackside.startFromLineChanged.connect(self.viewport.set_start_from_line)
        self.stackside.selectedLineChanged.connect(self.viewport.set_selected_line)
        self.viewport.lineSelected.connect(self.stackside.select_program_line)
        self.viewport.startFromLineRequested.connect(self.stackside.arm_start_from_line)
        self.viewport.startFromLineCancelled.connect(self.stackside.cancel_start_from_line)
        self.viewport.startFromLineConsumed.connect(self.stackside.clear_start_from_line)
        self.stackside.gcodeApplyRequested.connect(self._apply_program_text)
        self.sidebar.sectionSelected.connect(self._on_section_selected)
        self.topbar.sectionSelected.connect(self._go_to_section)
        self.sidebar.shutdownRequested.connect(self.close)
        self.viewport.gcodeLoadRequested.connect(self._load_program_file)
        self.viewport.gcodeCloseRequested.connect(self._close_program_file)
        self.viewport.fullscreenToggled.connect(self._set_viewport_fullscreen)
        self.viewport.currentLineChanged.connect(self.stackside.highlight_current_line)
        self.viewport.pathLimitProblem.connect(self.stackside.machine_panel.log_problem)
        self.viewport.configProblem.connect(self.stackside.machine_panel.log_problem)
        self.keyboard.hideRequested.connect(self._hide_keyboard)
        self.keyboard.jogKeyPressed.connect(self.stackside.machine_panel.start_key_jog)
        self.keyboard.jogKeyReleased.connect(self.stackside.machine_panel.stop_key_jog)
        self.settings_overlay.theme_page.keyboardThemeChanged.connect(
            lambda name: self.keyboard.set_theme(keyboard_themes.theme(name))
        )
        self.settings_overlay.interface_page.mouseButtonsChanged.connect(self._set_mouse_buttons)
        self.settings_overlay.interface_page.keyboardModeChanged.connect(self._on_keyboard_mode)
        # After the dialog has closed: the rebuild deletes it.
        self.settings_overlay.theme_page.panelLookChanged.connect(self.viewport.set_panel_look)
        self.settings_overlay.theme_page.uiThemeChanged.connect(
            lambda _name: QTimer.singleShot(0, self.apply_ui_theme)
        )
        self.settings_overlay.interface_page.layoutChanged.connect(
            lambda _key: QTimer.singleShot(0, self.apply_layout)
        )
        self.settings_overlay.interface_page.portraitTurnChanged.connect(self._on_portrait_turn_changed)
        self.settings_overlay.interface_page.set_hal_editor_allowed(self._hal_allowed)
        self.settings_overlay.interface_page.halEditorChanged.connect(self._on_hal_editor_changed)
        self.settings_overlay.interface_page.sidebarAtStartChanged.connect(self._apply_sidebar_at_start)
        self.settings_overlay.interface_page.zoomChanged.connect(self._zoom_changed)
        self.settings_overlay.interface_page.developerModeChanged.connect(self._on_developer_mode)
        self.settings_overlay.viewport_page.smoothLinesChanged.connect(self._set_smooth_lines)
        self.settings_overlay.viewport_page.stockTransparencyChanged.connect(
            self.viewport.set_stock_transparency)
        self.settings_overlay.viewport_page.toolpathColorsChanged.connect(
            self._on_toolpath_colors_changed
        )
        self.settings_overlay.saveStarted.connect(self._on_settings_save_started)
        self.settings_overlay.saveFinished.connect(self._on_settings_save_finished)

        self.stackside.machine_panel.bind(self.bridge)
        self.stackside.program_dro.bind(self.bridge)
        self.fixedside.bind(self.bridge)
        self.viewport.bind(self.bridge)
        self.viewport.set_tool_table(self.tool_table)
        self.stackside.tool_table_page.bind(self.bridge, self.tool_table)
        # Tool library: its tab and the table's Bit / Holder column, the
        # Settings dialog's defaults, and the tool drawn in the 3D view.
        self.tool_library.problem.connect(self.stackside.machine_panel.log_problem)
        self.stackside.tool_table_page.set_tool_library(self.tool_library)
        self.stackside.tool_library_page.bind(self.tool_library)
        self.stackside.tool_library_page.addToTableRequested.connect(self._add_library_tool)
        self.settings_overlay.tools_page.bind(self.tool_library)
        self.settings_overlay.tools_page.toolTransparencyChanged.connect(self._set_tool_transparency)
        self.settings_overlay.tools_page.toolHolderShownChanged.connect(self._set_show_tool_holder)
        self.viewport.set_tool_library(self.tool_library)
        self.atc_settings.problem.connect(self.stackside.machine_panel.log_problem)
        self.stackside.atc_page.bind(self.bridge, self.tool_table, self.atc_settings)
        # The viewport's rack is the one rack view; its loads use the ATC
        # page's confirmation.
        self.viewport.set_atc_settings(self.atc_settings)
        self.stackside.tool_table_page.set_atc_settings(self.atc_settings)
        self.fixedside.set_atc_settings(self.atc_settings)
        self.viewport.toolLoadRequested.connect(self.stackside.atc_page.request_load)
        self.viewport.toolUnloadRequested.connect(self.stackside.atc_page.request_store)
        self.settings_overlay.atc_page.bind(self.atc_settings)
        self.settings_overlay.manual_page.bind(self.bridge, self.atc_settings)
        self.stackside.atc_page.settingsRequested.connect(
            lambda: self.settings_overlay.open_over(self._central, "ATC")
        )
        self.probe_settings.problem.connect(self.stackside.machine_panel.log_problem)
        self.stackside.probe_page.bind(self.bridge, self.probe_settings)
        self.settings_overlay.probe_page.bind(self.probe_settings)
        self.stackside.probe_page.settingsRequested.connect(
            lambda: self.settings_overlay.open_over(self._central, "Probe")
        )
        self.tls_settings.problem.connect(self.stackside.machine_panel.log_problem)
        self.tls_settings.report.connect(self.stackside.machine_panel.log_output)
        self.settings_overlay.tls_page.bind(self.bridge, self.tls_settings)
        self.fixedside.set_tls_settings(self.tls_settings)
        self.plugins.problem.connect(self.stackside.machine_panel.log_problem)
        self.stackside.plugins_page.bind(self.plugins)
        self.settings_overlay.plugins_page.bind(self.plugins)
        self.settings_overlay.logs_page.bind(self._open_help_topic, self._plugin_contact, self._crash_allowed)
        self.settings_overlay.machine_page.bind(self._setup_flow())
        self.stackside.plugins_page.settingsRequested.connect(
            lambda: self.settings_overlay.open_over(self._central, "Plugins")
        )
        if self._postgui is not None:
            self._postgui.failed.connect(self.stackside.machine_panel.log_problem)
        # ncCam: STEP part -> program; Load hands it to the normal loader.
        nccam = self.stackside.nccam_page
        nccam.set_view(self.nccam_view)
        nccam.bind(self.bridge, self.tool_table)
        nccam.set_tool_library(self.tool_library)
        nccam.loadRequested.connect(self._load_nccam_program)
        # "Simulate the Loaded Program": the Program page's file.
        nccam.set_loaded_program_source(self.stackside.current_file_path)
        nccam.designRequested.connect(lambda: self._go_to_section("Design"))
        # Design: the part designer; Send to ncCam continues there.
        self.stackside.design_page.set_canvas(self.design_canvas)
        self.stackside.design_page.sendRequested.connect(self._send_design_to_nccam)
        self.stackside.design_page.set_feed(self.design_feed)
        self.stackside.design_page.pageSwitched.connect(self._on_design_page_switched)
        self.design_area.modeChanged.connect(self._show_design_view)
        # Projects: the top bar's File, Save, Undo, Redo and tabs, the
        # Start page and the Design page.
        self.projects = ProjectController(
            self.project_session, self.stackside.design_page, self.design_area, self.design_canvas,
            self.start_page, self.topbar.project_bar, self, self.design_feed)
        self.projects.designRequested.connect(self._show_design_section)
        self.topbar.project_bar.set_pages_shown(self._design_pages_shown)
        self.topbar.project_bar.pagesToggled.connect(self._set_design_pages)
        self.projects.stepImportRequested.connect(self._import_step)
        for manifest, _plugin in self.plugins.running():
            self._attach_design_plugin(manifest.id)
            self._attach_sidebar_page(manifest.id)
        # Settings › Sidebar: the buttons to order and show.
        self.settings_overlay.sidebar_page.layoutChanged.connect(self._set_sidebar_layout)
        self._offer_sidebar_sections()
        self._set_nccam_reader()
        # Zones: the page edits them on its map; the 3D view draws them and
        # refuses programs that enter one; jogs stop at their edge.
        zones_page = self.stackside.zones_page
        zones_page.set_map(self.zone_map)
        zones_page.set_stock_source(self._nccam_stock_size)
        zones_page.bind(self.bridge, self.zone_settings, self.zone_guard,
                        self.atc_settings, self.tls_settings)
        self.viewport.zonePathChanged.connect(self.zone_map.set_toolpath)
        self.viewport.set_zone_store(self.zone_settings)
        self.stackside.machine_panel.set_zone_guard(self.zone_guard)
        self.zone_settings.problem.connect(self.stackside.machine_panel.log_problem)
        self.zone_guard.blocked.connect(self.stackside.machine_panel.log_problem)
        self.bridge.mdiRefused.connect(self.stackside.machine_panel.log_problem)
        # Help: the About tab reads the bridge; Startup G-code edits the store.
        self.stackside.help_page.bind(self.bridge, self.startup_gcode)
        self.stackside.help_page.fullscreenToggled.connect(self._set_help_fullscreen)
        self.startup_gcode.problem.connect(self.stackside.machine_panel.log_problem)
        # Program > Macros edits and runs the shared macros.
        self.stackside.macros_page.bind(self.macros)
        if self.stackside.hal_page is not None:
            hal_page = self.stackside.hal_page
            self.hal_view.layout().insertWidget(0, hal_page.graph_tabs)
            self._hal_split.insertWidget(0, hal_page.text_view)
            self._hal_split.setStretchFactor(0, 0)
            self._hal_split.setStretchFactor(1, 1)
            self._hal_split.setSizes([_HAL_TEXT_WIDTH, 10000])
            hal_page.graph_tabs.pagesToggled.connect(self._set_hal_pages)
            hal_page.bind(self.bridge, self.hal_canvas)
            self.stackside.hal_page.set_ui_actions(self._hal_ui_actions())
        self.macros.problem.connect(self.stackside.machine_panel.log_problem)
        self.fixedside.resetBlocked.connect(self._on_reset_blocked)
        self.stackside.machine_panel.problemLogged.connect(self.viewport.show_warning)
        self.bridge.unitsChanged.connect(self.topbar.set_unit)
        # Top bar: the Problems button mirrors the Machine page's tab and
        # opens it; the unit switches G21 / G20; the menu button shows or
        # hides the section buttons.
        machine_panel = self.stackside.machine_panel
        machine_panel.problemsChanged.connect(self.topbar.set_problems)
        self.topbar.set_problems(*machine_panel.problems_state(), False)
        self.topbar.problemsRequested.connect(self._show_problems)
        self.topbar.unitToggleRequested.connect(self._toggle_units)
        self.topbar.sidebarToggled.connect(self._toggle_sidebar)
        self.sidebar.setVisible(not self._sidebar_hidden)
        self.bridge.probeStatusChanged.connect(self.topbar.set_probe_status)
        self.bridge.tlsStatusChanged.connect(self.topbar.set_tls_status)

        self._last_section = "Machine"
        self.sidebar.set_active_section("Machine")

    def _on_section_selected(self, section_name):
        previous = getattr(self, "_last_section", None)
        # Unsaved tool table edits: save or cancel them before leaving (the
        # Settings overlay too, as its Save can rebuild the pages).
        if previous == "Tools" and section_name != "Tools" \
                and not self.stackside.tool_table_page.confirm_leave():
            self.sidebar.set_active_section("Tools")
            return
        if section_name == "Settings":
            self.settings_overlay.open_over(self._central)
            # "Settings" opens an overlay rather than a stack page, so keep
            # the sidebar's checked button on whatever section was active
            # before, and revert it once the overlay closes.
            self.sidebar.set_active_section(getattr(self, "_last_section", "Machine"))
            return
        machine_panel = self.stackside.machine_panel
        if previous == "Zones" and section_name != "Zones":
            self.stackside.zones_page.leave()
            machine_panel.restore_jog_frame()
        elif section_name == "Zones" and previous != "Zones":
            # One jog section: the Machine page's, shown on the Zones page.
            self.stackside.zones_page.host_jog(machine_panel.lend_jog_frame())
        self._last_section = section_name
        self.topbar.set_active_section(section_name)
        self.stackside.set_current_section(section_name)
        self._activate_sidebar_pages(section_name)
        # Design and ncCam: the project strip in the top bar.
        self.topbar.set_document_mode(section_name in ("Design", "ncCam"))
        self.topbar.project_bar.show_pages_toggle(section_name == "Design")
        # ncCam, Design and Zones have their own view in the left column.
        self.left_views.setCurrentWidget({
            "ncCam": self.nccam_view,
            "Design": self._design_left_view(),
            "Zones": self.zone_map,
            "HAL": self.hal_view,
        }.get(section_name) or self.viewport)
        self._update_fixedside()
        self._apply_hal_pages()
        self._apply_full_page()
        if previous != section_name and "Design" in (previous, section_name):
            # Design has a column width of its own (the slider).
            self._apply_pages_width()

    def _set_hal_pages(self, shown):
        """The graph tab bar's pages toggle: the right column hidden in the
        HAL section, for a wider graph (the other sections keep it)."""
        self._hal_pages_shown = bool(shown)
        self._apply_hal_pages()

    def _set_design_pages(self, shown):
        """The project strip's Browser toggle: the right column hidden in
        Design, for a wider 3D view and node graph."""
        self._design_pages_shown = bool(shown)
        self._apply_hal_pages()

    def _apply_hal_pages(self):
        """The pages column hidden in the HAL section when its toggle says
        so, in Design when its own toggle says so, and in Design while the
        Start page shows (its cards get the room; there is no project for
        the Design page)."""
        if self._viewport_fullscreen:
            return
        section = getattr(self, "_last_section", None)
        hidden = (self.hal_view is not None and section == "HAL" and not self._hal_pages_shown) \
            or (section == "Design" and (self.project_session.current == PROJECT_START
                                         or not self._design_pages_shown))
        self.right_container.setVisible(not hidden)

    def _design_left_view(self):
        if self.project_session.current == PROJECT_START:
            return self.start_page
        return self.design_area

    def _apply_design_start(self, _index=None):
        """The Start page or the project shown (a tab picked, the last
        project closed) while the Design section is open."""
        if not hasattr(self, "start_page") or getattr(self, "_last_section", None) != "Design":
            return
        self.left_views.setCurrentWidget(self._design_left_view())
        self._apply_hal_pages()
        self._apply_pages_width()

    def _show_design_section(self):
        """A project opened or picked from the top bar: in Design."""
        if getattr(self, "_last_section", None) == "Design":
            self._apply_design_start()
        elif self.stackside.has_section("Design"):
            self._go_to_section("Design")

    def _import_step(self, path):
        """Import… picked a STEP part: ncCam plans it."""
        self._go_to_section("ncCam")
        self.stackside.nccam_page.open_step(path)

    def _on_interp_idle(self, idle):
        self._program_running = not idle
        self._update_fixedside()
        self._apply_full_page()

    def _full_page_open(self):
        """A plugin page with "page_layout": "full" is open, and no program
        runs: while one runs the usual layout stays, so the 3D view and
        Spindle / Feed / Main's Pause and Stop are at hand."""
        section = getattr(self, "_last_section", None)
        if not sidebar_config.is_plugin_section(section) or self._program_running:
            return False
        manifest = self.plugins.manifest(section[len(sidebar_config.PLUGIN_PREFIX):])
        return manifest is not None and manifest.page_layout == "full"

    def _apply_full_page(self):
        """The 3D view and Spindle / Feed / Main hidden for a full page:
        the pages column takes all the room right of the sidebar (the
        keyboard stays, for its fields)."""
        if not hasattr(self, "left_container") or self._viewport_fullscreen:
            return
        full = self._full_page_open()
        if full == self._full_page:
            return
        self._full_page = full
        self.left_container.setVisible(not full)
        if self._kiosk:
            return      # the pages already have the full width
        if full:
            self.right_container.setMinimumWidth(_RIGHT_COLUMN_WIDTH if self._keyboard_mode != "off"
                                                 else interface_config.PAGES_WIDTH_MIN)
            self.right_container.setMaximumWidth(16777215)  # QWIDGETSIZE_MAX
        else:
            self._apply_pages_width()

    def _update_fixedside(self):
        """Spindle / Feed / Main under the left view: not in Design, ncCam
        and Zones, whose view takes the full height (the Design toolbar sits
        at its bottom), unless a program is running - then its Pause and
        Stop stay at hand. Not in the 3D view's fullscreen either."""
        if not hasattr(self, "fixedside"):
            return
        hidden = self._viewport_fullscreen or (
            getattr(self, "_last_section", None) in _FULL_VIEW_SECTIONS and not self._program_running)
        self.fixedside.setVisible(not hidden)

    # -- the sidebar and plugins' sidebar pages --------------------------------

    def _available_sections(self):
        """(id, label, icon) of every section that can have a button now:
        the built-in ones (HAL where allowed) and the running plugins'
        sidebar pages, in their default order."""
        out = [(name, name, icon_file) for name, icon_file in sidebar_config.BUILTIN_SECTIONS
               if self._hal_editor or name != "HAL"]
        for plugin_id in self._sidebar_pages:
            manifest = self.plugins.manifest(plugin_id)
            if manifest is not None:
                out.append((sidebar_config.plugin_section(plugin_id), manifest.name, self.plugins.icon(plugin_id)))
        return out

    def _sidebar_sections(self):
        """The sidebar's buttons: the saved layout over what is available."""
        available = self._available_sections()
        layout = sidebar_config.merge(self._sidebar_layout, [s[0] for s in available])
        shown = sidebar_config.shown_sections(layout, [s[0] for s in available])
        by_id = {s[0]: s for s in available}
        return [by_id[section] for section in shown]

    def _refresh_sidebar(self):
        if not hasattr(self, "sidebar"):
            return
        self.sidebar.set_sections(self._sidebar_sections())
        self.sidebar.set_active_section(getattr(self, "_last_section", "Machine"))
        self._offer_sidebar_sections()

    def _offer_sidebar_sections(self):
        """Settings › Sidebar lists what is available, in the saved order."""
        overlay = getattr(self, "settings_overlay", None)
        if overlay is None:
            return
        available = self._available_sections()
        layout = sidebar_config.merge(self._sidebar_layout, [s[0] for s in available])
        overlay.sidebar_page.set_sections(layout, available)

    def _set_sidebar_layout(self, layout):
        """Settings › Sidebar changed: saved and applied at once."""
        try:
            self._sidebar_layout = sidebar_config.save(layout)
        except ValueError as exc:
            self.stackside.machine_panel.log_problem(f"Sidebar: {exc}")
            return
        self._refresh_sidebar()

    def _attach_sidebar_page(self, plugin_id):
        if not hasattr(self, "stackside") or plugin_id in self._sidebar_pages:
            return
        # Built inside a hidden holder: a create_sidebar_page that fails
        # halfway leaves nothing loose in the window.
        holder = QWidget()
        holder.hide()
        page = self.plugins.create_sidebar_page(plugin_id, holder)
        if page is not None:
            page.setParent(None)
        holder.deleteLater()
        if page is None:
            return
        self._sidebar_pages[plugin_id] = page
        self.stackside.add_section_page(sidebar_config.plugin_section(plugin_id), page)
        self._refresh_sidebar()

    def _detach_sidebar_page(self, plugin_id):
        page = self._sidebar_pages.pop(plugin_id, None)
        if page is None:
            return
        section = sidebar_config.plugin_section(plugin_id)
        self._stop_plugin_widget(page)
        if getattr(self, "_last_section", None) == section:
            self._go_to_section("Machine")
        self.stackside.remove_section_page(section)
        page.hide()
        page.deleteLater()
        self._refresh_sidebar()

    def _activate_sidebar_pages(self, section_name):
        """A plugin page's set_active(bool): its section opened or left."""
        for plugin_id, page in self._sidebar_pages.items():
            set_active = getattr(page, "set_active", None)
            if callable(set_active):
                try:
                    set_active(section_name == sidebar_config.plugin_section(plugin_id))
                except Exception as exc:  # noqa: BLE001 - plugin code
                    self.stackside.machine_panel.log_problem(f"Plugin {plugin_id} page: {exc}")

    def _shutdown_sidebar_pages(self):
        """Before the UI is deleted (theme rebuild, exit); a rebuild makes
        them again in _build_ui."""
        for page in self._sidebar_pages.values():
            self._stop_plugin_widget(page)
        self._sidebar_pages.clear()

    # -- plugins in the Design section ------------------------------------

    def _set_nccam_reader(self, _plugin_id=None):
        # deactivated fires before the plugin leaves the running list:
        # let it go first, so a stopped kernel is never offered.
        QTimer.singleShot(0, self._apply_nccam_reader)

    def _apply_nccam_reader(self):
        page = getattr(getattr(self, "stackside", None), "nccam_page", None)
        if page is not None:
            page.set_step_reader(self.plugins.cam_step_reader())

    def _attach_design_plugin(self, plugin_id):
        if not hasattr(self, "design_area") or plugin_id in self._design_views \
                or plugin_id in self._design_tools or plugin_id in self._design_panels:
            return
        page = self.stackside.design_page
        # Without its engine a CAD plugin has no 3D to show: the 2D designer
        # stays, with the plugin's tools (how to get 3D) in its corner.
        ready = self.plugins.design_ready(plugin_id)
        view = self.plugins.create_design_view(plugin_id, self.design_area) if ready else None
        if view is not None:
            self._design_views[plugin_id] = view
            self.design_area.add_view(view)
            page.set_3d_available(True)
            # A view's own fullscreen (the CAD Kernel's node graph): the
            # same as the machine 3D view's button.
            signal = getattr(view, "fullscreenToggled", None)
            if signal is not None and hasattr(signal, "connect"):
                signal.connect(self._set_viewport_fullscreen)
        tools = self.plugins.create_design_tools(plugin_id, self.design_area)
        if tools is not None:
            self._design_tools[plugin_id] = tools
            self.design_area.add_tools(tools)
        panel = self.plugins.create_design_panel(plugin_id, page) if ready else None
        if panel is not None:
            self._design_panels[plugin_id] = panel
            page.add_panel(panel)
        if view is not None:
            # A CAD plugin: Design is its 3D modeller (no 2D | 3D to pick).
            self.design_area.set_show_3d(True)

    def _detach_design_plugin(self, plugin_id):
        page = self.stackside.design_page if hasattr(self, "stackside") else None
        view = self._design_views.pop(plugin_id, None)
        if view is not None:
            self._stop_plugin_widget(view)
            self.design_area.remove_view(view)
            if page is not None:
                page.set_3d_available(self.design_area.has_view())
            view.deleteLater()
        tools = self._design_tools.pop(plugin_id, None)
        if tools is not None:
            self._stop_plugin_widget(tools)
            self.design_area.remove_tools(tools)
            tools.hide()
            tools.deleteLater()
        panel = self._design_panels.pop(plugin_id, None)
        if panel is not None:
            self._stop_plugin_widget(panel)
            if page is not None:
                page.remove_panel(panel)
            panel.hide()
            panel.deleteLater()

    def _stop_plugin_widget(self, widget):
        # A plugin's widget with an OpenGL view releases it here, while its
        # native window still exists (like the app's own 3D views).
        stop = getattr(widget, "shutdown", None)
        if callable(stop):
            try:
                stop()
            except Exception as exc:  # noqa: BLE001 - plugin code
                self.stackside.machine_panel.log_problem(f"Plugin widget shutdown failed: {exc}")

    def _shutdown_design_plugins(self):
        """Before the UI is deleted (theme rebuild, exit); a rebuild makes
        them again in _build_ui."""
        widgets = (list(self._design_views.values()) + list(self._design_tools.values())
                   + list(self._design_panels.values()))
        for widget in widgets:
            self._stop_plugin_widget(widget)
        self._design_views.clear()
        self._design_tools.clear()
        self._design_panels.clear()

    def _on_design_view_requested(self, show_3d):
        """A panel's 2D | 3D (the feed outlives the UI, hence the check)."""
        if hasattr(self, "design_area"):
            self.design_area.set_show_3d(show_3d)

    def _show_design_view(self, show_3d):
        """2D | 3D: the plugin's view (left) and its panel (right), or the
        drawing and the designer's values."""
        view = self.design_area.view() if show_3d else None
        for other in self._design_views.values():
            if other is not view and callable(getattr(other, "set_active", None)):
                other.set_active(False)
        self.stackside.design_page.show_panel(show_3d)
        if view is not None and callable(getattr(view, "set_active", None)):
            view.set_active(True)

    def _go_to_section(self, name):
        self.sidebar.set_active_section(name)
        self._on_section_selected(name)

    def _show_problems(self):
        """The top bar's Problems button: the Machine page, Problems tab."""
        self._go_to_section("Machine")
        self.stackside.machine_panel.show_problems()

    def _toggle_units(self):
        """The top bar's unit tapped: G21 (mm) <-> G20 (inch). Not while a
        program runs: it would change how the rest of the program reads.
        G20 / G21 move nothing, so no confirmation."""
        if not self.bridge.interp_idle:
            self.stackside.machine_panel.log_problem("Units can't change while a program runs.")
            return
        self.bridge.mdi("G21" if self.topbar.unit == "in" else "G20")

    def _section_shortcut(self, index):
        """F1..F12: the index-th section of the sidebar. Not while the
        Settings window is open over the pages."""
        names = self.sidebar.section_names()
        if index >= len(names) or self.settings_overlay.isVisible():
            return
        self._go_to_section(names[index])

    def _apply_sidebar_at_start(self, key):
        """Settings saved a new "page buttons at start": show it now too."""
        self._sidebar_hidden = key == "hidden"
        self.sidebar.setVisible(not self._sidebar_hidden)

    def _toggle_sidebar(self):
        """The menu button left of the logo: hide the section buttons for
        more room, or bring them back. Kept through a UI rebuild."""
        self._sidebar_hidden = not self._sidebar_hidden
        self.sidebar.setVisible(not self._sidebar_hidden)

    def _send_design_to_nccam(self, design):
        self._go_to_section("ncCam")
        self.stackside.nccam_page.use_design(design)

    def _add_library_tool(self, cutter_id):
        # The new row shows on the Tool Table tab, where Save writes it.
        self.stackside.tools_tabs.setCurrentWidget(self.stackside.tool_table_page)
        self.stackside.tool_table_page.add_from_library(cutter_id)

    def _set_tool_transparency(self, percent):
        self.viewport.set_tool_transparency(percent)
        self.nccam_view.set_tool_transparency(percent)

    def _set_smooth_lines(self, on):
        self.viewport.set_smooth_lines(on)
        self.nccam_view.set_smooth_lines(on)

    def _set_show_tool_holder(self, shown):
        self.viewport.set_show_tool_holder(shown)
        self.nccam_view.set_show_tool_holder(shown)

    def _set_mouse_buttons(self, preset):
        buttons = interface_config.mouse_buttons(preset)
        self.viewport.set_mouse_buttons(buttons)
        self.nccam_view.set_mouse_buttons(buttons)

    def _load_nccam_program(self, path):
        """ncCam's Load: the program goes through the usual loader, then
        the Program page shows it (and the machine's 3D view its path)."""
        self._load_program_file(path)
        if self.stackside.current_file_path() == path:
            self._go_to_section("Program")

    def _set_viewport_fullscreen(self, fullscreen):
        self._viewport_fullscreen = bool(fullscreen)
        for widget in (
            self.topbar,
            self.sidebar,
            self.right_container,
        ):
            widget.setVisible(not fullscreen)
        self._update_fixedside()
        self._apply_hal_pages()        # back from fullscreen: the HAL toggle's choice

    def _set_help_fullscreen(self, fullscreen):
        """Help in the whole window (its Fullscreen button): the manual and
        drawings get the width the 3D view had. The keyboard stays, for
        the search box; the button puts the usual layout back."""
        for widget in (self.topbar, self.sidebar, self.left_container):
            widget.setVisible(not fullscreen)
        if self._kiosk:
            return  # the pages already have the full width
        if fullscreen:
            self.right_container.setMinimumWidth(_RIGHT_COLUMN_WIDTH)
            self.right_container.setMaximumWidth(16777215)  # QWIDGETSIZE_MAX
        else:
            self._apply_pages_width()

    def _apply_pages_width(self):
        """The pages column: the keyboard's fixed width, or - keyboard Off,
        landscape - the saved width, with the slider free to change it."""
        if self._split is None or getattr(self, "_full_page", False):
            return      # a full plugin page keeps the whole width (_apply_full_page)
        handle = self._split.handle(1)
        if self._keyboard_mode != "off":
            self.right_container.setFixedWidth(_RIGHT_COLUMN_WIDTH)
            handle.setEnabled(False)
            handle.setCursor(Qt.ArrowCursor)
            return
        section = self._width_section()
        minimum = self._pages_min_width(section)
        width = max(minimum, interface_config.load_pages_width(section))
        self.right_container.setMinimumWidth(minimum)
        self.right_container.setMaximumWidth(interface_config.PAGES_WIDTH_MAX)
        handle.setEnabled(True)
        handle.setCursor(Qt.SplitHCursor)
        total = sum(self._split.sizes())
        if total > width:
            self._split.setSizes([total - width, width])
        else:  # not laid out yet: the splitter shares it out at show
            self.right_container.resize(width, self.right_container.height())

    def _on_split_moved(self, _pos, _index):
        self._pages_width_timer.start()

    def _save_pages_width(self):
        if self._split is not None and self._keyboard_mode == "off":
            interface_config.save_pages_width(self.right_container.width(), self._width_section())

    def _width_section(self):
        """The section with a width of its own (Design), or None."""
        section = getattr(self, "_last_section", None)
        return section if section == "Design" else None

    # Room around a Design panel in the column (margins, scrollbar).
    _DESIGN_PANEL_MARGIN = 24

    def _pages_min_width(self, section):
        """How narrow the pages column may slide: a plugin's 3D panel in
        Design down to what it needs (at least DESIGN_PAGES_WIDTH_MIN);
        everything else, the 2D values included, PAGES_WIDTH_MIN."""
        if section != "Design":
            return interface_config.PAGES_WIDTH_MIN
        page = getattr(self.stackside, "design_page", None)
        if page is None or not page.panel_shown():
            return interface_config.PAGES_WIDTH_MIN
        return min(interface_config.PAGES_WIDTH_MIN,
                   max(interface_config.DESIGN_PAGES_WIDTH_MIN,
                       page.current_min_width() + self._DESIGN_PANEL_MARGIN))

    def _on_design_page_switched(self, _index):
        # (Also while the UI is built, before a section is chosen.)
        if getattr(self, "_last_section", None) == "Design":
            self._apply_pages_width()

    def _on_reset_blocked(self, message):
        self.viewport.show_warning(message)
        self.stackside.machine_panel.log_problem(message)

    def _hide_keyboard(self):
        self.keyboard.setVisible(False)
        # The Show button only in "Always shown": "When typing" brings the
        # keyboard back with the next field, "Off" has none.
        self.show_keyboard_btn.setVisible(self._keyboard_mode == "shown")

    def _show_keyboard(self):
        if self._keyboard_mode == "off":
            return
        self.keyboard.setVisible(True)
        self.show_keyboard_btn.setVisible(False)

    def _typing_in(self, widget):
        """A field to write in, in this window (a dialog on top has its
        own focus; the keyboard under it can't be reached anyway)."""
        return wants_keyboard(widget) and widget.window() is self

    def _apply_keyboard_mode(self):
        self._keyboard_hide_timer.stop()
        # Portrait: the Machine page's DRO sits beside the jog to leave
        # room for the on-screen keyboard; with no on-screen keyboard
        # ("off", a real one plugged in) that room is free, so the DRO
        # goes above the jog as in landscape.
        self.stackside.machine_panel.set_dro_beside(self._kiosk and self._keyboard_mode != "off")
        if self._keyboard_mode == "shown":
            self._show_keyboard()
        elif self._keyboard_mode == "typing" and self._typing_in(QApplication.focusWidget()):
            self._show_keyboard()
        else:
            self._hide_keyboard()

    def _on_keyboard_mode(self, mode):
        self._keyboard_saved = mode
        self._keyboard_mode = interface_config.effective_keyboard_mode(
            interface_config.load_layout(), mode)
        self._apply_keyboard_mode()
        self._apply_pages_width()

    def _on_focus_changed(self, _old, new):
        """When typing: up when a field to write in takes the focus, down
        a moment after the focus leaves the fields."""
        if self._keyboard_mode != "typing" or not hasattr(self, "keyboard"):
            return
        if self._typing_in(new):
            self._keyboard_hide_timer.stop()
            if not self.keyboard.isVisible():
                self._show_keyboard()
                # The pages just got shorter: keep the field in sight.
                QTimer.singleShot(0, lambda w=new: self._scroll_to_field(w))
        elif new is None or new.window() is self:
            # Not at once: the focus may only be passing to another field,
            # and the pages must not move under a finger still pressing.
            self._keyboard_hide_timer.start()

    def _hide_keyboard_after_typing(self):
        if self._keyboard_mode != "typing" or self._typing_in(QApplication.focusWidget()):
            return
        if QApplication.mouseButtons() != Qt.NoButton:
            self._keyboard_hide_timer.start()  # once the finger is up
            return
        self._hide_keyboard()

    def _scroll_to_field(self, widget):
        try:
            parent = widget.parentWidget()
        except RuntimeError:  # deleted meanwhile
            return
        while parent is not None:
            if isinstance(parent, QScrollArea) and parent.widget() is not None \
                    and parent.widget().isAncestorOf(widget):
                parent.ensureWidgetVisible(widget, 20, 20)
                return
            parent = parent.parentWidget()

    def _on_macro_ran(self, macro):
        self.stackside.machine_panel.log_output(
            f"Macro {macro.label} {macro.name}: {macro.call_line}"
        )

    def _on_startup_gcode_ran(self, lines):
        self.stackside.machine_panel.log_output("Startup G-code: " + " | ".join(lines))

    def _load_program_file(self, file_path):
        path = Path(file_path)
        if not path.exists():
            show_error(self, "Load G-Code", f"File not found: {path}")
            return

        text = path.read_text(encoding="ascii", errors="ignore")
        try:
            loaded_points = self.viewport.load_gcode_file(str(path))
        except GcodeParseError as exc:
            show_error(self, "Load G-Code", f"Failed to parse G-Code: {exc}")
            return

        if loaded_points < 2:
            show_warning(self, "Load G-Code", "No valid motion points found in file.")
            return

        self.bridge.load_program(str(path))
        self.stackside.set_program_text(str(path), text)

    def _load_default_reference_model(self):
        default_file = Path.cwd() / "nc_files" / "lyemna.nc"
        if default_file.exists() and getattr(self, "_default_loaded", False) is False:
            self._default_loaded = True
            self._load_program_file(str(default_file))

    def _close_program_file(self):
        self.viewport.close_gcode()
        self.stackside.clear_program()

    def _apply_program_text(self, text):
        """Apply-from-editor: write the edited text back to the currently
        loaded file's path and reload it through the normal load path, so
        the viewport/bridge pick up the edits exactly as if the file had
        been loaded fresh."""
        path = self.stackside.current_file_path()
        if not path:
            show_warning(
                self, "Apply G-Code",
                "Save the edited program to a file first (Save), then Apply.",
            )
            return
        Path(path).write_text(text, encoding="ascii", errors="ignore")
        self._load_program_file(path)

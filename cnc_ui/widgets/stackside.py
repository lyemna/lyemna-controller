# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
from PySide6.QtWidgets import (
    QSizePolicy,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt, Signal
from pathlib import Path

from ..file_manager import DEFAULT_EXTENSION, default_nc_root, is_gcode, validate_name
from ..theme import (
    ACCENT,
    APP_BG,
    BORDER,
    BUTTON_STYLE,
    START_LINE_ORANGE,
    PANEL_STYLE,
    START_LINE_TOGGLE_STYLE,
    STOP_BUTTON_STYLE,
    TAB_STYLE,
    TEXT_COLOR,
    WIDE_BUTTON_PADDING,
)
from .atc_page import AtcPage
from .calculator_page import CalculatorPage
from .gcode_editor import GcodeEditor, GcodeZoomBar
from .help_page import HelpPage
from .machine_panel import MachinePanel
from .macros_page import MacrosPage
from .zones_page import ZonesPage
from .file_browser_dialog import FileBrowserDialog
from .message_dialog import ask_confirm, ask_text, show_info
from .design_page import DesignPanel
from .nccam_page import NcCamPage
from .position_dro import PositionDRO
from .plugins_page import PluginsPage
from .probe_page import ProbePage
from .tool_library_page import ToolLibraryPage
from .tool_table_page import ToolTablePage


# Program tabs' search field and Find button, and the gap under them.
_SEARCH_HEIGHT = 28
# Start from line: a small side padding, the button as wide as its text.
_START_LINE_SIDE = 8
_START_LINE_PADDING = f" QPushButton {{ padding: 4px {_START_LINE_SIDE}px; }}"
_SEARCH_BOTTOM_GAP = 6


class VerticalScrollArea(QScrollArea):
    """A page taller than the room left above the keyboard scrolls, instead
    of its minimum height setting the main window's (which then can't be
    made shorter than the tallest page). Vertical only: the page always
    gets exactly the column's width, as without the scroll area. Also
    used by the Settings panel (settings_dialog) for its pages.

    Build the page in its place when you can (`around`): a page built on
    its own and then moved in is styled again under its new parents
    (about 1 s for the 37 pages of a UI build on the Pi)."""

    def __init__(self, page=None, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        if page is not None:
            self.setWidget(page)

    @classmethod
    def around(cls, make_page, parent=None):
        """(area, page): `make_page(holder)` builds the page as a child of
        the area's viewport, where setWidget puts it."""
        area = cls(None, parent)
        page = make_page(area.viewport())
        area.setWidget(page)
        return area, page

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.widget().setFixedWidth(self.viewport().width())


class StackSideWidget(QFrame):
    """Stacked pages controlled by the external left sidebar."""

    gcodeLoadRequested = Signal(str)
    gcodeCloseRequested = Signal()
    gcodeApplyRequested = Signal(str)  # edited text to send straight to the interpreter
    # Armed start line (1-based) of the loaded program, or 0 when disarmed.
    startFromLineChanged = Signal(int)
    # Line (1-based) the Program page's cursor is on, 0 with no program:
    # the 3D view draws its moves purple.
    selectedLineChanged = Signal(int)
    # The page shown changed (its index in the stack).
    pageChanged = Signal(int)

    def __init__(self, parent=None, kiosk=False, hal=False):
        super().__init__(parent)
        self.setStyleSheet(PANEL_STYLE)

        root = QHBoxLayout(self)
        root.setContentsMargins(3, 3, 3, 3)
        root.setSpacing(3)

        # In its place before the pages go in: Qt styles a subtree again
        # each time it is moved under a styled parent, so pages added to a
        # stack that isn't in the window yet were styled twice (part of the
        # UI rebuild's time, at a theme or layout change).
        self._stack = QStackedWidget(self)
        root.addWidget(self._stack, stretch=1)
        self._stack.currentChanged.connect(self.pageChanged)
        self.section_names = [
            "Machine",
            "Program",
            "Tools",
            "ATC",
            "Probe",
            "Zones",
            "Settings",
            "Calculator",
            "Plugins",
            "Design",
            "ncCam",
            "HAL",
            "Help",
        ]
        # The HAL section only where the ini and Settings allow it
        # (hal_access.py); without it its modules are never imported.
        self.hal_page = None
        if not hal:
            self.section_names.remove("HAL")
        # Section name -> its scroll area in the stack (plugin pages come
        # and go, so not an index).
        self._section_index = {}

        for name in self.section_names:
            # Each page is built inside its scroll area (VerticalScrollArea.around).
            area, _page = VerticalScrollArea.around(
                lambda holder, name=name: self._build_section(name, holder, kiosk), self._stack)
            self._stack.addWidget(area)
            self._section_index[name] = area

        self.set_current_section("Machine")

    def _build_section(self, name, holder, kiosk):
        """The page of section `name`, a child of `holder`."""
        if name == "Program":
            return self._build_program_page(holder)
        if name == "Machine":
            self.machine_panel = MachinePanel(holder, kiosk=kiosk)
            return self.machine_panel
        if name == "Tools":
            # The machine's tool table, and the tool library of bits
            # and holders the table's tools carry.
            self.tools_tabs = QTabWidget(holder)
            self.tools_tabs.setStyleSheet(TAB_STYLE)
            self.tool_table_page = ToolTablePage(self.tools_tabs)
            self.tool_library_page = ToolLibraryPage(self.tools_tabs)
            self.tools_tabs.addTab(self.tool_table_page, "Tool Table")
            self.tools_tabs.addTab(self.tool_library_page, "Library")
            return self.tools_tabs
        if name == "ATC":
            self.atc_page = AtcPage(holder)
            return self.atc_page
        if name == "Probe":
            self.probe_page = ProbePage(holder)
            return self.probe_page
        if name == "Plugins":
            self.plugins_page = PluginsPage(holder)
            return self.plugins_page
        if name == "Calculator":
            self.calculator_page = CalculatorPage(holder)
            return self.calculator_page
        if name == "Zones":
            # Its map is the main window's left column while open.
            self.zones_page = ZonesPage(holder)
            return self.zones_page
        if name == "ncCam":
            self.nccam_page = NcCamPage(holder)
            return self.nccam_page
        if name == "Help":
            # Manual, G-code reference, drawings, startup G-code, about;
            # bound to the bridge and the startup G-code by the main window.
            self.help_page = HelpPage(holder)
            return self.help_page
        if name == "HAL":
            # HAL wiring as nodes (experimental); its canvas is the
            # main window's left column while this section is open.
            from .hal_nodes_page import HalNodesPage
            self.hal_page = HalNodesPage(holder)
            return self.hal_page
        if name == "Design":
            # The part designer; its 2D drawing is the main window's
            # left column while this section is open.
            self.design_page = DesignPanel(holder)
            return self.design_page
        return self._build_page(name, holder)

    def _build_page(self, title, holder=None):
        page = QWidget(holder)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(3, 3, 3, 3)

        label = QLabel(f"{title} panel")
        label.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        hint = QLabel("Add your custom qtpyvcp-like widgets here.")
        hint.setStyleSheet(f"color: {TEXT_COLOR};")

        layout.addWidget(label)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    # -- Program page: Load File / Editor tabs --------------------------

    def _build_program_page(self, holder=None):
        page = QWidget(holder)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(3)

        self._current_file_path = None

        self.program_dro = PositionDRO()
        layout.addWidget(self.program_dro)
        layout.addSpacing(8)

        self.program_tabs = QTabWidget()
        self.program_tabs.setStyleSheet(TAB_STYLE)
        self.program_tabs.addTab(self._build_load_file_tab(), "Load File")
        self.program_tabs.addTab(self._build_editor_tab(), "Editor")
        # Bound to the shared MacroStore by the main window.
        self.macros_page = MacrosPage()
        self.program_tabs.addTab(self.macros_page, "Macros")
        self.program_tabs.setCornerWidget(self._build_program_search(), Qt.TopRightCorner)
        layout.addWidget(self.program_tabs, stretch=1)

        return page

    def _build_program_search(self):
        """Search in the tab bar's free space: a line number goes to that
        line, text to the next line holding it, in the open tab."""
        box = QWidget()
        row = QHBoxLayout(box)
        # 2 px above and 6 px below the 28 px fields: 36 px, inside the tab
        # bar's height, so the fields clear the line under the tabs. (With
        # 30 px fields the box was taller than the bar and Qt dropped the
        # bottom margin.)
        row.setContentsMargins(0, 2, 4, _SEARCH_BOTTOM_GAP)
        row.setSpacing(4)
        row.setAlignment(Qt.AlignTop)
        box.setFixedHeight(2 + _SEARCH_HEIGHT + _SEARCH_BOTTOM_GAP)
        self.program_search = QLineEdit()
        self.program_search.setPlaceholderText("Line number or text")
        self.program_search.setMaxLength(GcodeEditor.SEARCH_MAX_LENGTH)
        self.program_search.setClearButtonEnabled(True)
        self.program_search.setFixedSize(220, _SEARCH_HEIGHT)
        self.program_search.returnPressed.connect(self._search_program)
        self.program_search.textChanged.connect(self._clear_search_miss)
        self._clear_search_miss()
        row.addWidget(self.program_search)
        find_btn = QPushButton("Find")
        find_btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        find_btn.setFixedHeight(_SEARCH_HEIGHT)
        find_btn.clicked.connect(self._search_program)
        row.addWidget(find_btn)
        return box

    def _search_program(self):
        index = self.program_tabs.currentIndex()
        editor = {0: self.program_viewer, 1: self.program_editor}.get(index, self.macros_page.code_edit)
        found = editor.search(self.program_search.text())
        # Not found: the field's border turns orange (no dialog to close).
        self._search_style(START_LINE_ORANGE if not found and self.program_search.text().strip() else None)

    def _clear_search_miss(self, _text=""):
        self._search_style(None)

    def _search_style(self, miss_color):
        border = miss_color or BORDER
        self.program_search.setStyleSheet(
            f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; "
            f"border: 1px solid {border}; border-radius: 4px; padding: 2px 8px; }}"
            f"QLineEdit:focus {{ border: 1px solid {miss_color or ACCENT}; }}"
        )

    def _build_load_file_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # Two rows, so a long file name isn't cut by the buttons: the name
        # (and its line count) on its own, then the text size and the
        # buttons.
        self.program_title_label = QLabel("G-Code (0 lines)")
        self.program_title_label.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 700;")
        # A very long name is cut at the page's edge, never widens the page.
        self.program_title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.program_title_label)

        header = QHBoxLayout()
        # Text size first, then the buttons; created before the viewer
        # exists, so it is bound to it below.
        self._viewer_zoom_slot = header.count()
        header.addStretch(1)

        # Arms start-from-line (turns orange); the next Play then runs from
        # the line selected below. Click again to disarm.
        self.start_from_line_btn = QPushButton("Start from line")
        self.start_from_line_btn.setStyleSheet(START_LINE_TOGGLE_STYLE + _START_LINE_PADDING)
        self.start_from_line_btn.setCheckable(True)
        self.start_from_line_btn.setEnabled(False)
        self.start_from_line_btn.setToolTip(
            "Arm: the next Play runs the program from the line selected below"
        )
        self.start_from_line_btn.toggled.connect(self._emit_start_line)
        self._fit_start_from_line()
        header.addWidget(self.start_from_line_btn)

        clear_btn = QPushButton("Clear")
        clear_btn.setStyleSheet(STOP_BUTTON_STYLE + WIDE_BUTTON_PADDING)
        clear_btn.clicked.connect(self._clear_program)
        header.addWidget(clear_btn)

        load_btn = QPushButton("Load File")
        load_btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        load_btn.clicked.connect(self._select_gcode_file)
        header.addWidget(load_btn)
        layout.addLayout(header)

        self.program_viewer = GcodeEditor(read_only=True)
        self.program_viewer.cursorPositionChanged.connect(self._on_selected_line_changed)
        self.program_viewer_zoom = GcodeZoomBar(self.program_viewer, "viewer")
        header.insertWidget(self._viewer_zoom_slot, self.program_viewer_zoom)
        layout.addWidget(self.program_viewer, stretch=1)
        self._update_start_from_line_label()
        return tab

    def _build_editor_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # Two rows, as the Load File tab: the line count, then the text
        # size and the buttons.
        self.editor_title_label = QLabel("0 lines")
        self.editor_title_label.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 700;")
        layout.addWidget(self.editor_title_label)

        header = QHBoxLayout()
        self._editor_zoom_slot = header.count()
        header.addStretch(1)

        copy_btn = QPushButton("Copy")
        copy_btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        copy_btn.clicked.connect(lambda: self.program_editor.copy())
        header.addWidget(copy_btn)

        paste_btn = QPushButton("Paste")
        paste_btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        paste_btn.clicked.connect(lambda: self.program_editor.paste())
        header.addWidget(paste_btn)

        clear_btn = QPushButton("Clear")
        clear_btn.setStyleSheet(STOP_BUTTON_STYLE + WIDE_BUTTON_PADDING)
        clear_btn.clicked.connect(lambda: self.program_editor.clear())
        header.addWidget(clear_btn)

        save_btn = QPushButton("Save")
        save_btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        save_btn.clicked.connect(self._save_edited_file)
        header.addWidget(save_btn)

        apply_btn = QPushButton("Apply")
        apply_btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        apply_btn.clicked.connect(self._apply_edited_text)
        header.addWidget(apply_btn)
        layout.addLayout(header)

        self.program_editor = GcodeEditor(read_only=False)
        self.program_editor.textChanged.connect(self._update_editor_line_count)
        self.program_editor_zoom = GcodeZoomBar(self.program_editor, "editor")
        header.insertWidget(self._editor_zoom_slot, self.program_editor_zoom)
        layout.addWidget(self.program_editor, stretch=1)
        return tab

    def _update_editor_line_count(self):
        count = self.program_editor.blockCount()
        self.editor_title_label.setText(f"{count} line{'s' if count != 1 else ''}")

    def _select_gcode_file(self):
        path = FileBrowserDialog.get_open_path(self)
        if path is not None:
            self.gcodeLoadRequested.emit(str(path))

    def _clear_program(self):
        self.gcodeCloseRequested.emit()

    def _selected_line(self):
        return self.program_viewer.textCursor().blockNumber() + 1

    def _update_start_from_line_label(self):
        self.start_from_line_btn.setText(f"Start from line {self._selected_line()}")
        self._fit_start_from_line()

    def _fit_start_from_line(self):
        # As wide as its text (no empty room around it, the operator's
        # choice): Qt's size hint leaves out the stylesheet's padding, so
        # the width is set from the text, the padding and the border.
        button = self.start_from_line_btn
        button.setFixedWidth(
            button.fontMetrics().horizontalAdvance(button.text()) + 2 * _START_LINE_SIDE + 2
        )

    def _on_selected_line_changed(self):
        self._update_start_from_line_label()
        has_program = bool(self.program_viewer.document().characterCount() > 1)
        self.selectedLineChanged.emit(self._selected_line() if has_program else 0)
        if self.start_from_line_btn.isChecked():
            self._emit_start_line(True)

    def _emit_start_line(self, armed):
        self.startFromLineChanged.emit(self._selected_line() if armed else 0)

    def arm_start_from_line(self, line_no):
        """Select `line_no` and arm Start from line there (a double tap on
        the 3D path); the toggle emits startFromLineChanged as a tap would."""
        if not self.start_from_line_btn.isEnabled():
            return
        self.select_program_line(line_no)
        if self.start_from_line_btn.isChecked():
            self._emit_start_line(True)  # already armed: follow the new line
        else:
            self.start_from_line_btn.setChecked(True)

    def cancel_start_from_line(self):
        """The review was cancelled: disarm, and no line is selected any
        more (no green number or row in the text, nothing in the 3D view)
        until the operator picks one again."""
        self.clear_start_from_line()
        self.program_viewer.clear_cursor_mark()
        self.selectedLineChanged.emit(0)

    def clear_start_from_line(self):
        self.start_from_line_btn.setChecked(False)

    def _save_edited_file(self):
        if not self._current_file_path:
            name = ask_text(
                self, "Save G-Code", "File name in nc_files (.ngc is added if no extension):",
                "program.ngc", "Save", validate_name,
            )
            if name is None:
                return
            if not is_gcode(name):
                name += DEFAULT_EXTENSION
            path = default_nc_root() / name
            if path.exists() and not ask_confirm(
                self, "Save G-Code", f"“{name}” already exists. Replace it?",
                confirm="Replace", cancel="Cancel", destructive=True,
            ):
                return
            self._current_file_path = str(path)
        Path(self._current_file_path).write_text(
            self.program_editor.toPlainText(), encoding="ascii", errors="ignore"
        )
        show_info(self, "Save G-Code", f"Saved: {self._current_file_path}")

    def _apply_edited_text(self):
        self.gcodeApplyRequested.emit(self.program_editor.toPlainText())

    def set_program_text(self, file_path, text):
        self._current_file_path = str(file_path)
        name = Path(file_path).name
        line_count = text.count("\n") + (1 if text and not text.endswith("\n") else 0)

        self.program_title_label.setText(f"{name} ({line_count} lines)")
        self.program_viewer.setPlainText(text)
        # Nothing picked yet: the cursor landing on line 1 isn't a choice.
        self.selectedLineChanged.emit(0)
        self.clear_start_from_line()
        self.start_from_line_btn.setEnabled(bool(text))

        self.program_editor.setPlainText(text)
        self._update_editor_line_count()

    def clear_program(self):
        self._current_file_path = None
        self.program_title_label.setText("G-Code (0 lines)")
        self.program_viewer.setPlainText("")
        self.selectedLineChanged.emit(0)
        self.clear_start_from_line()
        self.start_from_line_btn.setEnabled(False)
        self.program_editor.setPlainText("")
        self._update_editor_line_count()

    def select_program_line(self, line_no):
        """Put the Load File cursor on `line_no` (a tap on the 3D path):
        it becomes the selected line, and Start from line's line."""
        block = self.program_viewer.document().findBlockByNumber(line_no - 1)
        if line_no < 1 or not block.isValid():
            return
        cursor = self.program_viewer.textCursor()
        unchanged = cursor.position() == block.position()
        cursor.setPosition(block.position())
        self.program_viewer.setTextCursor(cursor)
        self.program_viewer.centerCursor()
        if unchanged:
            # Same place (e.g. the line picked again after a Cancel): no
            # cursorPositionChanged of its own, so mark and announce it.
            self.program_viewer.cursorPositionChanged.emit()

    def highlight_current_line(self, line_no):
        self.program_viewer.highlight_line(line_no)

    def current_file_path(self):
        return self._current_file_path

    def set_current_section(self, section_name):
        area = self._section_index.get(section_name)
        if area is not None:
            self._stack.setCurrentWidget(area)

    def has_section(self, section_name):
        return section_name in self._section_index

    def current_section(self):
        current = self._stack.currentWidget()
        return next((name for name, area in self._section_index.items() if area is current), None)

    def add_section_page(self, section_name, page):
        """A page of its own for `section_name` (a plugin's sidebar page),
        scrolling like the others."""
        if section_name in self._section_index:
            raise ValueError(f"There is already a {section_name} page.")
        area = VerticalScrollArea(page, self._stack)
        self._stack.addWidget(area)
        self._section_index[section_name] = area

    def remove_section_page(self, section_name):
        """Take a page added with add_section_page out; the page itself
        (returned) is the caller's to delete. Machine shows when it was
        the current one."""
        area = self._section_index.get(section_name)
        if area is None or section_name in self.section_names:
            return None
        if self._stack.currentWidget() is area:
            self.set_current_section("Machine")
        del self._section_index[section_name]
        page = area.takeWidget()
        self._stack.removeWidget(area)
        area.deleteLater()
        return page

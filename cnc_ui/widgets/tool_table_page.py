# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tools page: edit the machine's tool table (add, remove, rename, sizes,
load into the spindle). Edits stay local until Save, which writes the
[EMCIO] TOOL_TABLE file and makes LinuxCNC reload it."""

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStyledItemDelegate,
    QStyleFactory,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..qt_util import connect_while
from .. import atc
from ..theme import (
    ACCENT,
    BORDER,
    BUTTON_HOVER,
    BUTTON_STYLE,
    COLORED_TEXT,
    DISABLED_TEXT,
    PANEL_BG,
    PLAY_BUTTON_STYLE,
    START_LINE_ORANGE,
    STOP_BUTTON_STYLE,
    TEXT_COLOR,
    WIDE_BUTTON_PADDING,
    ACCENT_SELECTION,
    ALTERNATE_ROW_BG,
    TEXT_STRONG,
)
from .. import tool_library as tl
from ..tool_table import Tool
from . import tool_graphics as tg
from .icons import icon as _icon
from .icons import tinted_icon
from .message_dialog import ask_choice, ask_confirm, show_error
from .tool_library_dialogs import ToolSetupDialog

# Icon size on the Add / Remove / Save buttons.
_ACTION_ICON = 18

_COL_NUMBER, _COL_POCKET, _COL_DIAMETER, _COL_LENGTH, _COL_BIT, _COL_NAME = range(6)
_HEADERS = ("Tool", "Pocket", "Diameter", "Length", "Bit / Holder", "Name")
_BIT_ICON = 30

_ALTERNATE_ROW_BG = ALTERNATE_ROW_BG
# Translucent ACCENT, so the in-spindle row's orange text still reads.
_SELECTED_ROW_BG = ACCENT_SELECTION

_TABLE_STYLE = (
    "QTableWidget {"
    f"background-color: {PANEL_BG}; alternate-background-color: {_ALTERNATE_ROW_BG}; "
    f"color: {TEXT_COLOR}; gridline-color: {BORDER}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; "
    f"selection-background-color: {_SELECTED_ROW_BG}; selection-color: {TEXT_STRONG};"
    "}"
    # Plain cells, so a selected row is one solid band rather than the
    # platform style's separate rounded cells with focus bars.
    "QTableWidget::item { border: none; padding: 0 6px; }"
    f"QTableWidget::item:selected {{ background-color: {_SELECTED_ROW_BG}; color: {TEXT_STRONG}; }}"
    "QHeaderView::section {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; font-weight: 700; "
    f"border: none; border-bottom: 2px solid {BORDER}; padding: 6px;"
    "}"
    # Cell editors while typing.
    "QLineEdit, QSpinBox, QDoubleSpinBox {"
    f"background-color: {BUTTON_HOVER}; color: {TEXT_STRONG}; border: 1px solid {BORDER}; padding: 2px;"
    "}"
)


# Tool-number cell data: True when the tool lives in the rack - drawn as a
# blue bar down the cell's left edge (see _CellDelegate.paint).
_RACK_ROLE = Qt.UserRole + 1
_RACK_BAR_WIDTH = 4


class _CellDelegate(QStyledItemDelegate):
    """Number editors for the number columns, 4 decimals for sizes, no
    ';' in names (it starts a comment in the table file), and the in-rack
    bar on the tool number."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if index.column() == _COL_NUMBER and index.data(_RACK_ROLE):
            rect = option.rect
            painter.fillRect(
                QRect(rect.left(), rect.top(), _RACK_BAR_WIDTH, rect.height()), QColor(ACCENT)
            )

    def createEditor(self, parent, option, index):
        column = index.column()
        if column in (_COL_NUMBER, _COL_POCKET):
            editor = QSpinBox(parent)
            editor.setRange(1 if column == _COL_NUMBER else 0, 99999)
        elif column in (_COL_DIAMETER, _COL_LENGTH):
            editor = QDoubleSpinBox(parent)
            editor.setDecimals(4)
            editor.setRange(0.0 if column == _COL_DIAMETER else -9999.0, 9999.0)
        else:
            editor = QLineEdit(parent)
            editor.setValidator(QRegularExpressionValidator(r"[^;\n]*", editor))
        return editor

    def displayText(self, value, locale):
        if isinstance(value, float):
            return f"{value:.4f}"
        return super().displayText(value, locale)


class ToolTablePage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.bridge = None
        self._table_model = None
        self._dirty = False
        self._loading = False
        self._saving = False
        self._loaded_tool = None
        # Shared AtcSettingsStore: the rack's pocket count - a tool whose
        # pocket is 1..pockets lives in the rack. See set_atc_settings.
        self._atc_store = None
        # Shared ToolLibraryStore: each tool's bit and holder (Bit / Holder
        # column). Saved at once, apart from the table's own Save.
        self._library_store = None

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel("Tool Table")
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 700; font-size: 14px;")
        header.addWidget(title)
        # The file's path only in the title's tooltip: on the page it took
        # the room the buttons need.
        self._title = title
        header.addStretch(1)
        # Legend: the same blue bar the in-rack tools carry.
        self._rack_legend = QWidget()
        legend_row = QHBoxLayout(self._rack_legend)
        legend_row.setContentsMargins(0, 0, 0, 0)
        legend_row.setSpacing(5)
        legend_bar = QFrame()
        legend_bar.setFixedSize(_RACK_BAR_WIDTH, 14)
        legend_bar.setStyleSheet(f"background-color: {ACCENT}; border: none;")
        legend_row.addWidget(legend_bar)
        legend_text = QLabel("In the rack")
        legend_text.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        legend_row.addWidget(legend_text)
        self._rack_legend.setToolTip("Tools with a blue bar live in the rack, in their pocket")
        self._rack_legend.hide()
        header.addWidget(self._rack_legend)
        self._status = QLabel("")
        self._status.setStyleSheet(f"color: {START_LINE_ORANGE}; font-weight: 700;")
        header.addWidget(self._status)
        root.addLayout(header)

        # Two rows: the everyday edits first (Add, Remove, Rename with
        # icons, Save at the right end), then the rest, so no label is
        # squeezed on a narrow page.
        main_actions = QHBoxLayout()
        main_actions.setSpacing(6)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        self._add_btn = self._button("Add", BUTTON_STYLE, self._add_tool)
        self._set_icon(self._add_btn, _icon("add.svg"))
        self._remove_btn = self._button("Remove", STOP_BUTTON_STYLE, self._remove_tools)
        # White on the red / green buttons, as their text, in every theme.
        self._set_icon(self._remove_btn, tinted_icon("trash.svg", COLORED_TEXT, _ACTION_ICON))
        self._rename_btn = self._button("Rename", BUTTON_STYLE, self._rename_tool)
        self._set_icon(self._rename_btn, _icon("edit.svg"))
        # "&&": a single "&" would mark a keyboard shortcut and vanish.
        self._bit_btn = self._button("Bit && Holder…", BUTTON_STYLE, self._edit_bit)
        self._bit_btn.setToolTip("Choose the tool's bit and holder from the tool library")
        # Takes the selected tools off the rack, or puts them in the first
        # empty pockets - the label follows the selection (_update_buttons).
        self._rack_btn = self._button("Remove from rack", BUTTON_STYLE, self._toggle_rack)
        self._load_btn = self._button("Load", BUTTON_STYLE, self._load_tool)
        self._load_btn.setToolTip("Load the selected tool into the spindle (M6)")
        self._store_btn = self._button("Store", BUTTON_STYLE, self._store_tool)
        self._store_btn.setToolTip("Tool change back to the rack (T0 M6)")
        self._unload_btn = self._button("Unload", BUTTON_STYLE, self._unload_tool)
        self._unload_btn.setToolTip(
            "Mark the spindle empty without a tool change, for a tool removed by hand (M61 Q0)"
        )
        self._revert_btn = self._button("Revert", BUTTON_STYLE, self._revert)
        self._save_btn = self._button("Save", PLAY_BUTTON_STYLE, self._save)
        self._set_icon(self._save_btn, tinted_icon("save.svg", COLORED_TEXT, _ACTION_ICON))
        for btn in (self._add_btn, self._remove_btn, self._rename_btn):
            main_actions.addWidget(btn)
        main_actions.addStretch(1)
        main_actions.addWidget(self._save_btn)
        for btn in (
            self._bit_btn, self._rack_btn,
            self._load_btn, self._store_btn, self._unload_btn, self._revert_btn,
        ):
            actions.addWidget(btn)
        actions.addStretch(1)
        root.addLayout(main_actions)
        root.addLayout(actions)

        self._table = QTableWidget(0, len(_HEADERS))
        self._table.setHorizontalHeaderLabels(_HEADERS)
        self._table.setStyleSheet(_TABLE_STYLE)
        self._table.setItemDelegate(_CellDelegate(self._table))
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setAlternatingRowColors(True)
        # Fusion: the Windows 11 style draws its own accent bar on every
        # selected cell, which the stylesheet can't remove.
        self._table_style = QStyleFactory.create("Fusion")
        self._table.setStyle(self._table_style)
        self._table.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
            | QAbstractItemView.SelectedClicked
        )
        self._table.verticalHeader().hide()
        self._table.verticalHeader().setDefaultSectionSize(_BIT_ICON + 6)
        self._table.setIconSize(QSize(_BIT_ICON, _BIT_ICON))
        heading = self._table.horizontalHeader()
        for column in range(_COL_NAME):
            heading.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        heading.setSectionResizeMode(_COL_NAME, QHeaderView.Stretch)
        self._table.itemChanged.connect(self._on_item_changed)
        self._table.cellDoubleClicked.connect(self._on_double_click)
        self._table.itemSelectionChanged.connect(self._update_buttons)
        root.addWidget(self._table, stretch=1)

        self._update_buttons()

    @staticmethod
    def _set_icon(button, themed):
        if themed is not None and not themed.isNull():
            button.setIcon(themed)
            button.setIconSize(QSize(_ACTION_ICON, _ACTION_ICON))

    def _button(self, text, style, slot):
        btn = QPushButton(text)
        btn.setStyleSheet(
            style + WIDE_BUTTON_PADDING + f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}"
        )
        btn.setMinimumHeight(34)
        btn.clicked.connect(slot)
        return btn

    def bind(self, bridge, table):
        self.bridge = bridge
        self._table_model = table
        table.changed.connect(self._on_table_changed)
        connect_while(
            bridge.toolChanged, self, lambda number, _d, _z: self._set_loaded_tool(number)
        )
        self._on_table_changed()

    def set_atc_settings(self, store):
        """Show and edit which tools live in the rack (`store`: the shared
        AtcSettingsStore)."""
        self._atc_store = store
        connect_while(store.changed, self, lambda _settings: self._on_rack_changed())
        self._on_rack_changed()

    def _on_rack_changed(self):
        self._rack_legend.setVisible(self._atc_store is not None)
        self._paint_loaded_row()
        self._update_buttons()

    # -- model <-> rows ----------------------------------------------------

    def _on_table_changed(self):
        if self._saving:
            return
        path = self._table_model.path
        self._title.setToolTip(str(path) if path else "No [EMCIO] TOOL_TABLE in the ini")
        if self._dirty:
            # Keep the user's unsaved edits; say the saved table moved on.
            self._status.setText("Machine table changed - Revert to see it")
            return
        self._show_tools(self._table_model.tools())

    def _show_tools(self, tools):
        self._loading = True
        self._table.setRowCount(0)
        for tool in tools:
            self._append_row(tool)
        self._loading = False
        self._set_dirty(False)
        self._paint_loaded_row()

    def _append_row(self, tool):
        row = self._table.rowCount()
        self._table.insertRow(row)
        for column, value in (
            (_COL_NUMBER, tool.number),
            (_COL_POCKET, tool.pocket),
            (_COL_DIAMETER, float(tool.diameter)),
            (_COL_LENGTH, float(tool.z_offset)),
            (_COL_NAME, tool.comment),
        ):
            item = QTableWidgetItem()
            item.setData(Qt.EditRole, value)
            if column != _COL_NAME:
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self._table.setItem(row, column, item)
        # From the tool library, not the table file: set with Bit & Holder.
        bit = QTableWidgetItem()
        bit.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
        self._table.setItem(row, _COL_BIT, bit)
        # Fields this page doesn't edit, written back unchanged on Save.
        self._table.item(row, _COL_NUMBER).setData(Qt.UserRole, dict(tool.extra))
        self._show_bit(row)
        return row

    def _row_tool(self, row):
        value = lambda column: self._table.item(row, column).data(Qt.EditRole)
        return Tool(
            number=int(value(_COL_NUMBER)),
            pocket=int(value(_COL_POCKET)),
            diameter=float(value(_COL_DIAMETER)),
            z_offset=float(value(_COL_LENGTH)),
            comment=str(value(_COL_NAME) or "").strip(),
            extra=dict(self._table.item(row, _COL_NUMBER).data(Qt.UserRole) or {}),
        )

    def _rows_tools(self):
        return [self._row_tool(row) for row in range(self._table.rowCount())]

    def _selected_rows(self):
        return sorted({index.row() for index in self._table.selectionModel().selectedRows()})

    # -- edits -------------------------------------------------------------

    def _on_item_changed(self, item):
        if not self._loading:
            self._set_dirty(True)
            if item.column() in (_COL_NUMBER, _COL_DIAMETER):
                # A tool with the default bit is drawn at its own diameter.
                self._loading = True
                self._show_bit(item.row())
                self._loading = False
            self._paint_loaded_row()

    def _set_dirty(self, dirty):
        self._dirty = dirty
        self._status.setText("Unsaved changes" if dirty else "")
        self._update_buttons()

    def _update_buttons(self):
        has_table = self._table_model is not None and self._table_model.path is not None
        selected = self._selected_rows()
        self._add_btn.setEnabled(has_table)
        self._remove_btn.setEnabled(bool(selected))
        self._rename_btn.setEnabled(len(selected) == 1)
        self._bit_btn.setVisible(self._library_store is not None)
        self._bit_btn.setEnabled(self._library_store is not None and len(selected) == 1)
        self._rack_btn.setVisible(self._atc_store is not None)
        self._rack_btn.setEnabled(self._atc_store is not None and bool(selected))
        if selected and not self._rows_in_rack(selected):
            self._rack_btn.setText("Put in rack")
            self._rack_btn.setToolTip(
                "Put the tool in the first empty rack pocket - M6 uses the rack for it"
            )
        else:
            self._rack_btn.setText("Remove from rack")
            self._rack_btn.setToolTip(
                "Take the tool off the rack: its pocket becomes empty and M6 changes it by hand"
            )
        self._load_btn.setEnabled(len(selected) == 1 and self.bridge is not None)
        tool_in_spindle = self.bridge is not None and bool(
            self._loaded_tool and self._loaded_tool > 0
        )
        self._store_btn.setEnabled(tool_in_spindle)
        self._unload_btn.setEnabled(tool_in_spindle)
        self._save_btn.setEnabled(self._dirty)
        self._revert_btn.setEnabled(self._dirty)

    def _add_tool(self, edit_name=True):
        tools = self._rows_tools()
        used_numbers = {t.number for t in tools}
        used_pockets = {t.pocket for t in tools}
        number = next(n for n in range(1, 100000) if n not in used_numbers)
        if self._atc_store is not None:
            # The first empty rack pocket; a full rack: a pocket above it,
            # i.e. a tool changed by hand - the rack never grows.
            pockets = self._rack_pocket_count()
            pocket = atc.first_free_pocket(tools, pockets) or atc.first_hand_pocket(tools, pockets)
        else:
            pocket = next(p for p in range(1, 100000) if p not in used_pockets)
        self._loading = True
        row = self._append_row(Tool(number, pocket, comment=f"Tool {number}"))
        self._loading = False
        self._set_dirty(True)
        self._table.selectRow(row)
        if edit_name:
            self._table.editItem(self._table.item(row, _COL_NAME))

    def _remove_tools(self):
        rows = self._selected_rows()
        if not rows:
            return
        names = ", ".join(f"T{self._row_tool(r).number}" for r in rows)
        if not ask_confirm(
            self, "Remove Tool", f"Remove {names} from the tool table?\n(Takes effect on Save.)",
            confirm="Remove", cancel="Cancel", destructive=True,
        ):
            return
        for row in reversed(rows):
            self._table.removeRow(row)
        self._set_dirty(True)

    def _rack_pocket_count(self):
        return self._atc_store.settings.pockets if self._atc_store is not None else 0

    def _row_pocket(self, row):
        return int(self._table.item(row, _COL_POCKET).data(Qt.EditRole))

    def _rows_in_rack(self, rows):
        pockets = self._rack_pocket_count()
        return [row for row in rows if 1 <= self._row_pocket(row) <= pockets]

    def _toggle_rack(self):
        """Selected tools in the rack: move each to a pocket above the rack
        (changed by hand). Otherwise: into the first empty rack pockets.
        A table edit like any other - Save applies it."""
        rows = self._selected_rows()
        if self._atc_store is None or not rows:
            return
        pockets = self._rack_pocket_count()
        in_rack = self._rows_in_rack(rows)
        for row in in_rack or rows:
            tools = self._rows_tools()
            if in_rack:
                pocket = atc.first_hand_pocket(tools, pockets)
            else:
                pocket = atc.first_free_pocket(tools, pockets)
                if pocket is None:
                    show_error(
                        self, "Put in Rack",
                        f"The rack is full ({pockets} pockets) - remove a tool from the rack first.",
                    )
                    return
            self._table.item(row, _COL_POCKET).setData(Qt.EditRole, pocket)

    def _rename_tool(self):
        rows = self._selected_rows()
        if len(rows) == 1:
            self._table.editItem(self._table.item(rows[0], _COL_NAME))

    # -- bit and holder (tool library) --------------------------------------

    def set_tool_library(self, store):
        """Show and set each tool's bit and holder (`store`: the shared
        ToolLibraryStore)."""
        self._library_store = store
        store.changed.connect(self._on_library_changed)
        self._on_library_changed(store.library)

    def _on_library_changed(self, _library):
        self._loading = True
        for row in range(self._table.rowCount()):
            self._show_bit(row)
        self._loading = False
        self._update_buttons()

    def _show_bit(self, row):
        item = self._table.item(row, _COL_BIT)
        if item is None:
            return
        if self._library_store is None:
            item.setText("")
            return
        library = self._library_store.library
        tool = self._row_tool(row)
        cutter, holder, _stickout = library.resolve(tool.number, tool.diameter)
        setup = library.setup(tool.number)
        own = library.cutter(setup.cutter)
        text = own.label if own is not None else "Default"
        if holder is not None:
            text += f" · {holder.label}"
        # The bit's own icon: in a row this small a holder would hide it.
        item.setIcon(tg.cutter_icon(cutter, _BIT_ICON))
        item.setText(text)
        item.setToolTip("Bit and holder from the tool library. Double-tap or Bit & Holder… to change.")

    def _on_double_click(self, row, column):
        if column == _COL_BIT:
            self._table.selectRow(row)
            self._edit_bit()

    def _edit_bit(self):
        rows = self._selected_rows()
        if len(rows) != 1 or self._library_store is None:
            return
        row = rows[0]
        tool = self._row_tool(row)
        dialog = ToolSetupDialog(self, self._library_store.library, tool.number, tool.diameter)
        if dialog.exec() != ToolSetupDialog.Accepted or dialog.setup is None:
            return
        try:
            self._library_store.set_tool(tool.number, dialog.setup)
        except tl.LibraryError as exc:
            show_error(self, "Bit & Holder", str(exc))
            return
        if dialog.use_bit_size:
            self._use_bit(row, self._library_store.library.cutter(dialog.setup.cutter))

    def _use_bit(self, row, cutter):
        """The bit's diameter and name in the row (a table edit: Save)."""
        if cutter is None:
            return
        name = cutter.label.replace(";", ",")
        if (abs(float(self._table.item(row, _COL_DIAMETER).data(Qt.EditRole)) - cutter.diameter) < 1e-9
                and self._table.item(row, _COL_NAME).data(Qt.EditRole) == name):
            return
        self._table.item(row, _COL_DIAMETER).setData(Qt.EditRole, float(cutter.diameter))
        self._table.item(row, _COL_NAME).setData(Qt.EditRole, name)
        self._loading = True
        self._show_bit(row)
        self._loading = False

    def add_from_library(self, cutter_id):
        """A new tool carrying the library bit `cutter_id`, its diameter and
        name filled in (Save writes it to the table)."""
        if self._library_store is None or self._table_model is None or self._table_model.path is None:
            return
        cutter = self._library_store.library.cutter(cutter_id)
        if cutter is None:
            return
        self._add_tool(edit_name=False)
        row = self._selected_rows()[0]
        number = self._row_tool(row).number
        try:
            self._library_store.set_tool(number, tl.ToolSetup(cutter_id))
        except tl.LibraryError as exc:
            show_error(self, "Add to Tool Table", str(exc))
            return
        self._use_bit(row, cutter)
        self._status.setText(f"T{number} added - Save to write the tool table")

    def _load_tool(self):
        rows = self._selected_rows()
        if len(rows) != 1 or self.bridge is None:
            return
        if self._dirty:
            confirmed = ask_confirm(
                self, "Load Tool",
                "The tool table has unsaved changes. Save them before loading the tool?",
                confirm="Save", cancel="Cancel",
            )
            if not confirmed or not self._save():
                return
            rows = self._selected_rows()
            if len(rows) != 1:
                return
        self.bridge.load_tool(self._row_tool(rows[0]).number)

    def _store_tool(self):
        if self.bridge is not None:
            self.bridge.unload_tool()

    def _unload_tool(self):
        if self.bridge is not None:
            self.bridge.clear_spindle_tool()

    def _revert(self):
        self._set_dirty(False)
        self._on_table_changed()

    def has_unsaved_changes(self):
        return self._dirty

    def confirm_leave(self):
        """True when the page may be left: nothing unsaved, or the user
        saved or cancelled the edits. False keeps them on the page.

        Edits only live in this page until Save; leaving with them would
        let the user believe the machine's table (and M6) already has them.
        """
        # A cell still open in its editor isn't in the row yet: commit it.
        editor = self._table.focusWidget() if self._table.state() == QAbstractItemView.EditingState else None
        if editor is not None and editor is not self._table:
            self._table.commitData(editor)
        if not self._dirty:
            return True
        choice = ask_choice(
            self, "Unsaved Tool Table",
            "The tool table has unsaved changes.\n"
            "Please save the table or cancel the modifications.",
            ("Cancel modifications", "Save"), default="Save", cancel="Back",
        )
        if choice == "Save":
            return self._save()
        if choice == "Cancel modifications":
            self._revert()
            return True
        return False

    def _save(self):
        self._saving = True
        try:
            self._table_model.replace(self._rows_tools())
        except (ValueError, OSError) as exc:
            show_error(self, "Save Tool Table", str(exc))
            return False
        finally:
            self._saving = False
        self._set_dirty(False)
        self._on_table_changed()
        if self.bridge is not None:
            self.bridge.reload_tool_table()
        return True

    # -- tool in spindle ---------------------------------------------------

    def _set_loaded_tool(self, number):
        if number == self._loaded_tool:
            return
        self._loaded_tool = number
        self._paint_loaded_row()
        self._update_buttons()

    def _rack_note(self, pocket):
        """(in the rack, tooltip) for a tool with table pocket `pocket`."""
        if self._atc_store is None:
            return False, ""
        if self._atc_store.settings.is_rack_pocket(pocket):
            return True, f"In the rack, pocket {pocket}"
        return False, "Not in the rack - changed by hand"

    def _paint_loaded_row(self):
        # The tool in the spindle: whole row orange and bold. A tool that
        # lives in the rack: blue tool number with a blue bar beside it.
        self._loading = True
        bold = QFont()
        bold.setBold(True)
        for row in range(self._table.rowCount()):
            number = self._table.item(row, _COL_NUMBER).data(Qt.EditRole)
            is_loaded = number == self._loaded_tool
            in_rack, rack_tip = self._rack_note(self._row_pocket(row))
            for column in range(self._table.columnCount()):
                item = self._table.item(row, column)
                color = START_LINE_ORANGE if is_loaded else TEXT_COLOR
                if column == _COL_NUMBER and in_rack and not is_loaded:
                    color = ACCENT
                item.setForeground(QColor(color))
                item.setFont(bold if is_loaded or (column == _COL_NUMBER and in_rack) else QFont())
                if column == _COL_NUMBER:
                    item.setData(_RACK_ROLE, in_rack)
                    item.setToolTip("\n".join(t for t in ("In the spindle" if is_loaded else "",
                                                            rack_tip) if t))
        self._loading = False

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tools page > Library tab: the bits and holders of the tool library
(tool_library.py), with their icons. New, edit, duplicate, delete, import
a Fusion 360 library, set the defaults, and add a bit to the tool table.

Every change is saved at once through the shared ToolLibraryStore; the
tool table itself is only changed on the Tool Table tab (Save)."""

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QStyleFactory,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import tool_library as tl
from ..theme import (
    ACCENT,
    ALTERNATE_ROW_BG,
    ACCENT_SELECTION,
    BORDER,
    BUTTON_HOVER,
    BUTTON_STYLE,
    COLORED_TEXT,
    DISABLED_TEXT,
    PANEL_BG,
    START_LINE_ORANGE,
    STOP_BUTTON_STYLE,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
    TOGGLE_STYLE,
    WIDE_BUTTON_PADDING,
)
from . import tool_graphics as tg
from .icons import icon as _icon
from .icons import tinted_icon
from .file_browser_dialog import FileBrowserDialog
from .message_dialog import ask_confirm, show_error, show_info
from .tool_library_dialogs import CutterDialog, HolderDialog, TypePickerDialog, fmt

HOLDERS = "holders"
_FILTERS = (("all", "All"),) + tl.CATEGORIES + ((HOLDERS, "Holders"),)
_ICON = 32
_MAX_SKIP_LINES = 6

_TABLE_STYLE = (
    "QTableWidget {"
    f"background-color: {PANEL_BG}; alternate-background-color: {ALTERNATE_ROW_BG}; "
    f"color: {TEXT_COLOR}; gridline-color: {BORDER}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; "
    f"selection-background-color: {ACCENT_SELECTION}; selection-color: {TEXT_STRONG};"
    "}"
    "QTableWidget::item { border: none; padding: 0 6px; }"
    f"QTableWidget::item:selected {{ background-color: {ACCENT_SELECTION}; color: {TEXT_STRONG}; }}"
    "QHeaderView::section {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; font-weight: 700; "
    f"border: none; border-bottom: 2px solid {BORDER}; padding: 6px;"
    "}"
)
_SEARCH_STYLE = (
    f"QLineEdit {{ background-color: {PANEL_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER}; "
    "border-radius: 4px; padding: 4px 8px; }"
    f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}"
)

_CUTTER_HEADERS = ("Bit", "Type", "Ø", "Flutes", "Flute L", "Length", "Vendor")
_HOLDER_HEADERS = ("Holder", "Segments", "Height", "Max Ø", "", "", "Vendor")
_MM = tl.NumberField("mm", "", "mm", 0, 1, 3)


# Icon size on the New / Edit / Delete buttons (as on the Tool Table tab).
_ACTION_ICON = 18

def default_import_root():
    """Where Fusion 360 libraries are picked (tool_libraries next to the
    ini), next to a USB stick."""
    return Path.cwd() / "tool_libraries"


class ToolLibraryPage(QWidget):
    # A bit id to add to the tool table as a new tool.
    addToTableRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = None
        self._filter = "all"

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel("Tool Library")
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 700; font-size: 14px;")
        header.addWidget(title)
        self._count = QLabel("")
        self._count.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        header.addWidget(self._count)
        header.addStretch(1)
        self._status = QLabel("")
        self._status.setStyleSheet(f"color: {START_LINE_ORANGE}; font-weight: 700;")
        header.addWidget(self._status)
        root.addLayout(header)

        filters = QHBoxLayout()
        filters.setSpacing(4)
        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        for key, name in _FILTERS:
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setChecked(key == self._filter)
            btn.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
            btn.setMinimumHeight(34)
            btn.clicked.connect(lambda _c=False, k=key: self._set_filter(k))
            self._filter_group.addButton(btn)
            filters.addWidget(btn)
        filters.addStretch(1)
        root.addLayout(filters)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search name, vendor, product id or Ø")
        self._search.setClearButtonEnabled(True)
        self._search.setStyleSheet(_SEARCH_STYLE)
        self._search.setMinimumHeight(34)
        self._search.textChanged.connect(lambda _t: self._show_rows())
        root.addWidget(self._search)

        # Two rows, as on the Tool Table tab: New, Edit, Delete with icons
        # and Import at the right end, then the rest.
        main_actions = QHBoxLayout()
        main_actions.setSpacing(6)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        self._new_btn = self._button("New…", BUTTON_STYLE, self._new)
        self._set_icon(self._new_btn, _icon("add.svg"))
        self._edit_btn = self._button("Edit…", BUTTON_STYLE, self._edit)
        self._set_icon(self._edit_btn, _icon("edit.svg"))
        self._copy_btn = self._button("Duplicate", BUTTON_STYLE, self._duplicate)
        self._delete_btn = self._button("Delete", STOP_BUTTON_STYLE, self._delete)
        # White on the red button, as its text, in every theme.
        self._set_icon(self._delete_btn, tinted_icon("trash.svg", COLORED_TEXT, _ACTION_ICON))
        self._default_btn = self._button("Set as Default", BUTTON_STYLE, self._set_default)
        self._default_btn.setToolTip("Used for every tool that has no bit or holder of its own")
        self._add_btn = self._button("Add to Tool Table", BUTTON_STYLE, self._add_to_table)
        self._import_btn = self._button("Import…", BUTTON_STYLE, self._import)
        self._import_btn.setToolTip("Add the bits and holders of a Fusion 360 tool library (.json or .tools)")
        for btn in (self._new_btn, self._edit_btn, self._delete_btn):
            main_actions.addWidget(btn)
        main_actions.addStretch(1)
        main_actions.addWidget(self._import_btn)
        for btn in (self._copy_btn, self._default_btn, self._add_btn):
            actions.addWidget(btn)
        actions.addStretch(1)
        root.addLayout(main_actions)
        root.addLayout(actions)

        body = QHBoxLayout()
        body.setSpacing(6)
        self._table = QTableWidget(0, len(_CUTTER_HEADERS))
        self._table.setStyleSheet(_TABLE_STYLE)
        self._table_style = QStyleFactory.create("Fusion")
        self._table.setStyle(self._table_style)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.setIconSize(QSize(_ICON, _ICON))
        self._table.verticalHeader().hide()
        self._table.verticalHeader().setDefaultSectionSize(_ICON + 8)
        heading = self._table.horizontalHeader()
        heading.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, len(_CUTTER_HEADERS)):
            heading.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self._table.itemSelectionChanged.connect(self._on_selection)
        self._table.cellDoubleClicked.connect(self._on_double_click)
        self._table.setMinimumHeight(420)
        body.addWidget(self._table, stretch=1)

        side = QVBoxLayout()
        side.setSpacing(6)
        self._preview = tg.ToolPreview()
        self._preview.setFixedWidth(200)
        self._preview.setMinimumHeight(300)
        side.addWidget(self._preview, stretch=1)
        self._details = QLabel("")
        self._details.setWordWrap(True)
        self._details.setTextFormat(Qt.PlainText)
        self._details.setFixedWidth(200)
        self._details.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        side.addWidget(self._details)
        body.addLayout(side)
        root.addLayout(body, stretch=1)

        self._update_buttons()

    @staticmethod
    def _set_icon(button, themed):
        if themed is not None and not themed.isNull():
            button.setIcon(themed)
            button.setIconSize(QSize(_ACTION_ICON, _ACTION_ICON))

    def _button(self, text, style, slot):
        btn = QPushButton(text)
        btn.setStyleSheet(style + WIDE_BUTTON_PADDING + f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}")
        btn.setMinimumHeight(34)
        btn.clicked.connect(slot)
        return btn

    def bind(self, store):
        self._store = store
        store.changed.connect(self._on_library_changed)
        self._show_rows()

    @property
    def _library(self):
        return self._store.library if self._store is not None else tl.default_library()

    def _on_library_changed(self, _library):
        self._show_rows()

    # -- rows --------------------------------------------------------------

    def _set_filter(self, key):
        self._filter = key
        self._show_rows()

    def _matches(self, item):
        words = self._search.text().strip().lower().split()
        if not words:
            return True
        size = f"ø{item.diameter:g}" if isinstance(item, tl.Cutter) else f"ø{item.max_diameter:g}"
        text = " ".join((item.label, item.vendor, item.product_id, size,
                         size[1:])).lower()
        return all(w.lstrip("øØ") in text for w in words)

    def _items(self):
        library = self._library
        if self._filter == HOLDERS:
            return [h for h in library.holders if self._matches(h)]
        return [c for c in library.cutters
                if (self._filter == "all" or c.kind.category == self._filter) and self._matches(c)]

    def _show_rows(self):
        selected = self._selected()
        holders = self._filter == HOLDERS
        library = self._library
        defaults = library.defaults
        self._table.setHorizontalHeaderLabels(_HOLDER_HEADERS if holders else _CUTTER_HEADERS)
        items = self._items()
        self._table.setRowCount(0)
        self._table.setRowCount(len(items))
        bold = QFont()
        bold.setBold(True)
        for row, item in enumerate(items):
            if holders:
                is_default = item.id == defaults.holder
                cells = (item.label, str(len(item.segments)), fmt(_MM, item.height),
                         fmt(_MM, item.max_diameter), "", "", item.vendor)
                icon = tg.holder_icon(item, _ICON)
            else:
                is_default = item.id == defaults.cutter
                kind = item.kind
                cells = (item.label, kind.name, fmt(_MM, item.diameter),
                         str(item.flutes) if kind.has_flutes else "",
                         fmt(_MM, item.flute_length), fmt(_MM, item.overall_length), item.vendor)
                icon = tg.cutter_icon(item, _ICON)
            for column, text in enumerate(cells):
                if column == 0 and is_default:
                    text = f"{text}   · default"
                cell = QTableWidgetItem(text)
                if column == 0:
                    cell.setIcon(icon)
                    cell.setData(Qt.UserRole, item.id)
                    if is_default:
                        cell.setFont(bold)
                elif column in (2, 3, 4, 5):
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self._table.setItem(row, column, cell)
        for column in (4, 5):
            self._table.setColumnHidden(column, holders)
        if selected is not None:
            self._select(selected.id)
        cutters, holder_count = len(library.cutters), len(library.holders)
        self._count.setText(f"{cutters} bits · {holder_count} holders")
        self._on_selection()

    def _select(self, item_id):
        for row in range(self._table.rowCount()):
            if self._table.item(row, 0).data(Qt.UserRole) == item_id:
                self._table.selectRow(row)
                self._table.scrollToItem(self._table.item(row, 0))
                return

    def _selected(self):
        rows = self._table.selectionModel().selectedRows() if self._table.selectionModel() else []
        if not rows:
            return None
        item_id = self._table.item(rows[0].row(), 0).data(Qt.UserRole)
        library = self._library
        return library.holder(item_id) if self._filter == HOLDERS else library.cutter(item_id)

    def _on_selection(self):
        item = self._selected()
        if isinstance(item, tl.Holder):
            self._preview.set_parts(tg.holder_parts(item))
            self._details.setText(self._holder_details(item))
        elif isinstance(item, tl.Cutter):
            self._preview.set_parts(tg.cutter_parts(item))
            self._details.setText(self._cutter_details(item))
        else:
            self._preview.set_parts([])
            self._details.setText("")
        self._update_buttons()

    def _users(self, item):
        library = self._library
        if isinstance(item, tl.Holder):
            return library.users_of(holder_id=item.id)
        return library.users_of(cutter_id=item.id)

    def _cutter_details(self, c):
        lines = [c.label, c.kind.name, tl.MATERIAL_NAMES.get(c.material, c.material)]
        if c.type == "vbit":
            lines.append(f"{c.tip_angle:g}° · tip Ø{c.tip_diameter:g} mm")
        if c.type == "bull":
            lines.append(f"Corner radius {c.corner_radius:g} mm")
        lines.append(f"Shank Ø{c.shank_diameter:g} mm")
        if c.product_id:
            lines.append(c.product_id)
        users = self._users(c)
        if users:
            lines.append("Used by " + ", ".join(f"T{n}" for n in users))
        return "\n".join(lines)

    def _holder_details(self, h):
        lines = [h.label, f"{h.height:g} mm tall · max Ø{h.max_diameter:g} mm"]
        if h.product_id:
            lines.append(h.product_id)
        users = self._users(h)
        if users:
            lines.append("Used by " + ", ".join(f"T{n}" for n in users))
        return "\n".join(lines)

    def _update_buttons(self):
        item = self._selected()
        has = item is not None and self._store is not None
        self._new_btn.setEnabled(self._store is not None)
        self._import_btn.setEnabled(self._store is not None)
        for btn in (self._edit_btn, self._copy_btn, self._delete_btn, self._default_btn):
            btn.setEnabled(has)
        self._add_btn.setEnabled(has and isinstance(item, tl.Cutter))
        self._add_btn.setVisible(self._filter != HOLDERS)

    # -- edits -------------------------------------------------------------

    def _apply(self, library, title):
        try:
            self._store.update(library)
        except tl.LibraryError as exc:
            show_error(self, title, str(exc))
            return False
        return True

    def _new(self):
        picker = TypePickerDialog(self)
        if picker.exec() != TypePickerDialog.Accepted or picker.choice is None:
            return
        what, type_key = picker.choice
        if what == "holder":
            dialog = HolderDialog(self, tl.new_holder(), "New Holder")
            if dialog.exec() == HolderDialog.Accepted and dialog.holder is not None:
                if self._apply(self._library.with_holder(dialog.holder), "New Holder"):
                    self._show_filter(HOLDERS, dialog.holder.id)
            return
        dialog = CutterDialog(self, tl.new_cutter(type_key), "New Bit")
        if dialog.exec() == CutterDialog.Accepted and dialog.cutter is not None:
            if self._apply(self._library.with_cutter(dialog.cutter), "New Bit"):
                self._show_filter(dialog.cutter.kind.category, dialog.cutter.id)

    def _on_double_click(self, _row, _column):
        self._edit()

    def _show_filter(self, key, item_id):
        """Show `key`'s list with `item_id` selected (after a new item)."""
        if self._filter not in ("all", key):
            self._filter = key
            for btn, (k, _n) in zip(self._filter_group.buttons(), _FILTERS):
                btn.setChecked(k == key)
        self._search.clear()
        self._show_rows()
        self._select(item_id)

    def _edit(self):
        item = self._selected()
        if isinstance(item, tl.Holder):
            dialog = HolderDialog(self, item, "Edit Holder")
            if dialog.exec() == HolderDialog.Accepted and dialog.holder is not None:
                self._apply(self._library.with_holder(dialog.holder), "Edit Holder")
        elif isinstance(item, tl.Cutter):
            dialog = CutterDialog(self, item, "Edit Bit")
            if dialog.exec() == CutterDialog.Accepted and dialog.cutter is not None:
                self._apply(self._library.with_cutter(dialog.cutter), "Edit Bit")

    def _duplicate(self):
        item = self._selected()
        if item is None:
            return
        name = f"{item.label} (copy)"[:tl.MAX_TEXT]
        if isinstance(item, tl.Holder):
            copy = replace(item, id=tl.new_id("h"), name=name)
            if self._apply(self._library.with_holder(copy), "Duplicate"):
                self._select(copy.id)
        else:
            copy = replace(item, id=tl.new_id("c"), name=name)
            if self._apply(self._library.with_cutter(copy), "Duplicate"):
                self._select(copy.id)

    def _delete(self):
        item = self._selected()
        if item is None:
            return
        users = self._users(item)
        what = "holder" if isinstance(item, tl.Holder) else "bit"
        note = ""
        if users:
            note = (f"\n{', '.join(f'T{n}' for n in users)} use it: they go back to the "
                    f"default {what}.")
        if not ask_confirm(self, f"Delete {what.title()}", f"Delete {item.label}?{note}",
                           confirm="Delete", cancel="Cancel", destructive=True):
            return
        library = self._library
        library = library.without_holder(item.id) if what == "holder" else library.without_cutter(item.id)
        self._apply(library, f"Delete {what.title()}")

    def _set_default(self):
        item = self._selected()
        if item is None:
            return
        library = self._library
        if isinstance(item, tl.Holder):
            defaults = replace(library.defaults, holder=item.id)
        else:
            defaults = replace(library.defaults, cutter=item.id)
        self._apply(replace(library, defaults=defaults), "Set as Default")

    def _add_to_table(self):
        item = self._selected()
        if isinstance(item, tl.Cutter):
            self.addToTableRequested.emit(item.id)

    def _import(self):
        root = default_import_root()
        path = FileBrowserDialog.get_open_path(
            self, root, title="Import Tool Library", extensions=tl.IMPORT_EXTENSIONS,
            confirm="Import", copy_from_usb=False, root_label="Tool Libraries", new_files=False,
        )
        if path is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = tl.import_fusion(path)
            library = tl.merged(self._library, result)
        except (tl.LibraryError, OSError, ValueError) as exc:
            QApplication.restoreOverrideCursor()
            show_error(self, "Import Tool Library", f"{Path(path).name}: {exc}")
            return
        QApplication.restoreOverrideCursor()
        added_holders = len(library.holders) - len(self._library.holders)
        lines = [f"{len(result.cutters)} bits and {added_holders} holders from {Path(path).name}."]
        if result.skipped:
            lines.append(f"{result.skipped_count} skipped:")
            reasons = sorted(result.skipped.items(), key=lambda kv: -kv[1])
            lines += [f"  {count} × {reason}" for reason, count in reasons[:_MAX_SKIP_LINES]]
        if not result.cutters and not added_holders:
            show_info(self, "Import Tool Library", "Nothing to add.\n" + "\n".join(lines))
            return
        if not ask_confirm(self, "Import Tool Library", "Add to the library?\n" + "\n".join(lines),
                           confirm="Add", cancel="Cancel"):
            return
        if self._apply(library, "Import Tool Library"):
            self._status.setText(f"Imported {len(result.cutters)} bits")
            self._show_rows()

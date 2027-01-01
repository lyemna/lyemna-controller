# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Program page > Macros: write, save, run and delete macros (macros.py,
macro_store.py).

Left: a search box, + New, and the macros (P-number, name, description);
a tap opens one. Right: the open macro's ID (given, shown only), name,
description and G-code, with Save, Run and Delete. A macro runs only from
the open macro's Run (its code in view), after a confirmation, and only as
saved: unsaved edits must be saved (or dropped) first.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import macros as mc
from ..theme import (
    ACCENT,
    APP_BG,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    BUTTON_STYLE,
    DISABLED_TEXT,
    PLAY_BUTTON_STYLE,
    START_LINE_ORANGE,
    STOP_BUTTON_STYLE,
    TEXT_COLOR,
    TEXT_STRONG,
    WIDE_BUTTON_PADDING,
)
from .gcode_editor import GcodeEditor
from .icons import icon
from .message_dialog import ask_confirm

_LIST_WIDTH = 270
_BUTTON_HEIGHT = 36
_FIELD_STYLE = (
    f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 8px; font-size: 14px; }}"
    f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}"
)
# The ID: shown, not edited - the panel colour, no focus frame.
_ID_STYLE = (
    f"QLabel {{ background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 8px; font-size: 14px; }}"
)
_CARD_STYLE = (
    "QFrame#macroCard {{ background-color: {bg}; border: 2px solid {border}; "
    "border-radius: 6px; }}"
)


class _ElidedLabel(QLabel):
    """One line of plain text cut with "…" to the room it gets, so a long
    name or description never widens the card past the list."""

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self._full = text
        self.setTextFormat(Qt.PlainText)
        self.setToolTip(text)
        self.setMinimumWidth(1)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, self.width()))


class _MacroCard(QFrame):
    """One macro in the list: P-number, name and description. A tap opens
    it; it runs only from the open macro's Run, with its code in view."""

    def __init__(self, macro, on_open, parent=None):
        super().__init__(parent)
        self.setObjectName("macroCard")
        self.macro_id = macro.id
        self._on_open = on_open
        self.setCursor(Qt.PointingHandCursor)
        # As tall as the run button it had, so a card stays easy to tap.
        self.setMinimumHeight(_BUTTON_HEIGHT + 14)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(8)

        text = QVBoxLayout()
        text.setSpacing(2)
        title = QHBoxLayout()
        title.setSpacing(8)
        label = QLabel(macro.label)
        label.setStyleSheet(f"color: {ACCENT}; font-weight: 700; background: transparent;")
        title.addWidget(label)
        name = _ElidedLabel(macro.name)
        name.setStyleSheet(f"color: {TEXT_STRONG}; font-weight: 700; background: transparent;")
        title.addWidget(name, stretch=1)
        text.addLayout(title)
        description = _ElidedLabel(macro.description or "No description")
        description.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 12px; background: transparent;")
        text.addWidget(description)
        row.addLayout(text, stretch=1)
        self.set_selected(False)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self._on_open(self.macro_id)

    def set_selected(self, selected):
        self.setStyleSheet(_CARD_STYLE.format(
            # On the list's dark area; the open one lighter.
            bg=BUTTON_HOVER if selected else BUTTON_BG, border=ACCENT if selected else BORDER,
        ))


class MacrosPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = None
        self._open_id = None        # the saved macro being edited (None: a new one)
        self._editing = False       # the editor shows a macro (new or saved)
        self._loading = False       # filling the editor: not an edit
        self.current_id = None      # the open macro's ID (given, not edited)

        root = QHBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(10)
        root.addWidget(self._build_list_side())
        root.addWidget(self._build_editor_side(), stretch=1)
        self._show_editor(False)

    # -- building -------------------------------------------------------------

    def _build_list_side(self):
        side = QWidget()
        side.setFixedWidth(_LIST_WIDTH)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search macros…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumHeight(_BUTTON_HEIGHT)
        self.search.setMaxLength(60)
        self.search.setStyleSheet(_FIELD_STYLE)
        self.search.textChanged.connect(self._refresh_list)
        top.addWidget(self.search, stretch=1)
        self.new_btn = QPushButton("+ New")
        self.new_btn.setMinimumHeight(_BUTTON_HEIGHT)
        self.new_btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        self.new_btn.clicked.connect(self.new_macro)
        top.addWidget(self.new_btn)
        layout.addLayout(top)
        # The cards stacked in a scroll area: each one gets exactly the
        # list's width (a QListWidget sizes items by their own hint).
        # The list's area is the dark app blue (like the fields), the cards
        # sit on it in the normal button colour.
        self.list = QScrollArea()
        self.list.setObjectName("macroList")
        self.list.setWidgetResizable(True)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setStyleSheet(
            f"QScrollArea#macroList {{ background-color: {APP_BG}; border: 1px solid {BORDER}; "
            "border-radius: 6px; }"
        )
        holder = QWidget()
        holder.setObjectName("macroListArea")
        holder.setStyleSheet(f"QWidget#macroListArea {{ background-color: {APP_BG}; }}")
        self._cards_layout = QVBoxLayout(holder)
        self._cards_layout.setContentsMargins(6, 6, 6, 6)
        self._cards_layout.setSpacing(6)
        self._cards_layout.addStretch(1)
        self.list.setWidget(holder)
        self._cards = []
        layout.addWidget(self.list, stretch=1)
        self.empty_label = QLabel("No macros yet. Tap + New.")
        self.empty_label.setStyleSheet(f"color: {DISABLED_TEXT};")
        self.empty_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.empty_label)
        return side

    def _build_editor_side(self):
        side = QWidget()
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.placeholder = QLabel("Pick a macro on the left, or tap + New.")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setStyleSheet(f"color: {DISABLED_TEXT};")
        layout.addWidget(self.placeholder, stretch=1)

        self.editor_box = QWidget()
        box = QVBoxLayout(self.editor_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)

        buttons = QHBoxLayout()
        # A character, not close.svg: that icon is drawn for the light
        # close buttons and vanishes on a normal one.
        self.close_btn = QPushButton("✕")
        self.close_btn.setFixedSize(_BUTTON_HEIGHT, _BUTTON_HEIGHT)
        self.close_btn.setStyleSheet(BUTTON_STYLE)
        self.close_btn.setToolTip("Close the macro")
        self.close_btn.clicked.connect(self.close_editor)
        buttons.addWidget(self.close_btn)
        buttons.addStretch(1)
        self.save_btn = self._button("Save", BUTTON_STYLE, self.save)
        self.run_btn = self._button("Run", PLAY_BUTTON_STYLE, self._run_open)
        self.run_btn.setIcon(icon("play.svg"))
        self.delete_btn = self._button("Delete", STOP_BUTTON_STYLE, self.delete)
        for btn in (self.save_btn, self.run_btn, self.delete_btn):
            buttons.addWidget(btn)
        box.addLayout(buttons)

        fields = QHBoxLayout()
        fields.setSpacing(8)
        fields.addWidget(self._caption("ID"))
        # The ID is given (the next free number at + New) and only shown:
        # it is the macro's subroutine name, which programs may call.
        self.id_label = QLabel("")
        self.id_label.setFixedWidth(100)
        self.id_label.setMinimumHeight(_BUTTON_HEIGHT)
        self.id_label.setToolTip("Given automatically")
        self.id_label.setStyleSheet(_ID_STYLE)
        fields.addWidget(self.id_label)
        fields.addWidget(self._caption("Name"))
        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(mc.MAX_NAME)
        self.name_edit.setMinimumHeight(_BUTTON_HEIGHT)
        self.name_edit.setStyleSheet(_FIELD_STYLE)
        self.name_edit.textChanged.connect(self._on_edited)
        fields.addWidget(self.name_edit, stretch=1)
        box.addLayout(fields)

        description = QHBoxLayout()
        description.addWidget(self._caption("Description"))
        self.description_edit = QLineEdit()
        self.description_edit.setMaxLength(mc.MAX_DESCRIPTION)
        self.description_edit.setMinimumHeight(_BUTTON_HEIGHT)
        self.description_edit.setStyleSheet(_FIELD_STYLE)
        self.description_edit.textChanged.connect(self._on_edited)
        description.addWidget(self.description_edit, stretch=1)
        box.addLayout(description)

        box.addWidget(self._caption("G-code"))
        self.code_edit = GcodeEditor(read_only=False)
        self.code_edit.textChanged.connect(self._on_edited)
        box.addWidget(self.code_edit, stretch=1)

        self.call_label = QLabel("")
        self.call_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.call_label.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 12px;")
        box.addWidget(self.call_label)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        box.addWidget(self.message)

        layout.addWidget(self.editor_box, stretch=1)
        return side

    @staticmethod
    def _caption(text):
        label = QLabel(text)
        label.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 700;")
        return label

    @staticmethod
    def _button(text, style, slot):
        btn = QPushButton(text)
        btn.setMinimumHeight(_BUTTON_HEIGHT)
        btn.setStyleSheet(style + WIDE_BUTTON_PADDING)
        btn.clicked.connect(slot)
        return btn

    # -- store ----------------------------------------------------------------

    def bind(self, store):
        """The shared MacroStore (main window)."""
        self._store = store
        store.changed.connect(self._on_store_changed)
        self._on_store_changed(store.macros)

    def _on_store_changed(self, _macros):
        self._refresh_list()

    def _refresh_list(self, *_args):
        for card in self._cards:
            # Hidden now, deleted on the next event loop turn (it may be the
            # card whose run button is being handled).
            self._cards_layout.removeWidget(card)
            card.hide()
            card.deleteLater()
        self._cards = []
        macros = self._store.macros if self._store is not None else []
        query = self.search.text().strip().lower()
        shown = [m for m in macros if not query or query in
                 f"{m.label} {m.name} {m.description}".lower()]
        for macro in shown:
            card = _MacroCard(macro, self.open_macro)
            card.set_selected(macro.id == self._open_id)
            self._cards_layout.insertWidget(self._cards_layout.count() - 1, card)
            self._cards.append(card)
        self.empty_label.setVisible(not macros)

    def shown_ids(self):
        """The macro IDs listed now (after the search)."""
        return [card.macro_id for card in self._cards]

    # -- editor ---------------------------------------------------------------

    def _show_editor(self, shown):
        self._editing = shown
        self.editor_box.setVisible(shown)
        self.placeholder.setVisible(not shown)

    def _fill(self, macro_id, name, description, code):
        self._loading = True
        self.current_id = macro_id
        self.id_label.setText(f"P{macro_id}")
        self.name_edit.setText(name)
        self.description_edit.setText(description)
        self.code_edit.setPlainText(code)
        self._loading = False
        self._dirty = False
        self._update_buttons()

    def _on_edited(self, *_args):
        if not self._loading:
            self._dirty = True
            self._say("", True)
            self._update_buttons()

    def _update_buttons(self):
        saved = self._open_id is not None
        self.delete_btn.setEnabled(saved)
        self.run_btn.setEnabled(saved)
        self.save_btn.setText("Save*" if getattr(self, "_dirty", False) else "Save")
        macro_id = self.current_id
        self.call_label.setText(f"Call from a program or MDI:  o<{mc.FILE_PREFIX}{macro_id}> call")

    def _say(self, text, ok):
        self.message.setText(text)
        self.message.setStyleSheet(
            f"color: {ACCENT if ok else START_LINE_ORANGE}; font-weight: 600;"
        )

    def _drop_unsaved(self):
        """True when it's fine to leave the open macro (nothing unsaved, or
        the operator drops the changes)."""
        if not self._editing or not getattr(self, "_dirty", False):
            return True
        return ask_confirm(self, "Unsaved Macro", "Drop the changes to this macro?",
                           confirm="Drop", cancel="Keep editing", destructive=True)

    def new_macro(self):
        if self._store is None or not self._drop_unsaved():
            return
        macro_id = self._store.next_id()
        if macro_id is None:
            self._say("Every macro ID is used.", False)
            return
        self._open_id = None
        self._show_editor(True)
        self._fill(macro_id, "", "", "")
        self._dirty = True
        self._update_buttons()
        self._refresh_list()
        self.name_edit.setFocus()

    def open_macro(self, macro_id):
        if self._store is None:
            return
        macro = self._store.get(macro_id)
        if macro is None or (macro_id != self._open_id and not self._drop_unsaved()):
            return
        self._open_id = macro.id
        self._show_editor(True)
        self._fill(macro.id, macro.name, macro.description, macro.code)
        self._say("", True)
        self._refresh_list()

    def close_editor(self):
        if not self._drop_unsaved():
            return
        self._open_id = None
        self._dirty = False
        self._show_editor(False)
        self._refresh_list()

    def save(self):
        if self._store is None or not self._editing:
            return False
        macro = mc.Macro(self.current_id, self.name_edit.text(),
                         self.description_edit.text(), self.code_edit.toPlainText())
        try:
            saved = self._store.save_macro(macro, old_id=self._open_id)
        except ValueError as exc:
            self._say(f"Not saved: {exc}.", False)
            return False
        self._open_id = saved.id
        self._dirty = False
        self._update_buttons()
        self._refresh_list()
        self._say(f"Saved {saved.label}.", True)
        return True

    def delete(self):
        if self._store is None or self._open_id is None:
            return
        macro = self._store.get(self._open_id)
        if macro is None or not ask_confirm(
            self, "Delete Macro", f"Delete {macro.label} {macro.name}?",
            confirm="Delete", cancel="Cancel", destructive=True,
        ):
            return
        try:
            self._store.delete_macro(macro.id)
        except ValueError as exc:
            self._say(str(exc), False)
            return
        self._open_id = None
        self._dirty = False
        self._show_editor(False)
        self._refresh_list()

    # -- running --------------------------------------------------------------

    def _run_open(self):
        if self._open_id is None:
            return
        if getattr(self, "_dirty", False):
            self._say("Save the macro first: Run sends the saved one.", False)
            return
        self.run_macro(self._open_id)

    def run_macro(self, macro_id):
        """Confirm, then send the macro (the machine may move)."""
        if self._store is None:
            return
        macro = self._store.get(macro_id)
        if macro is None:
            return
        problem = self._store.run_problem(macro_id)
        if problem:
            self._report(macro_id, f"{macro.label} not run: {problem}", False)
            return
        preview = "\n".join(macro.code.splitlines()[:12])
        more = "\n…" if len(macro.code.splitlines()) > 12 else ""
        if not ask_confirm(
            self, "Run Macro",
            f"Run {macro.label} {macro.name}? The machine may move.\n\n{preview}{more}",
            confirm="Run", cancel="Cancel",
        ):
            return
        problem = self._store.run(macro_id)
        if problem:
            self._report(macro_id, f"{macro.label} not run: {problem}", False)
        else:
            self._report(macro_id, f"{macro.label} sent to the machine.", True)

    def _report(self, macro_id, text, ok):
        # Shown under the editor when that macro is open; the store's ran /
        # the MDI log carry it otherwise.
        if self._editing and self._open_id == macro_id:
            self._say(text, ok)

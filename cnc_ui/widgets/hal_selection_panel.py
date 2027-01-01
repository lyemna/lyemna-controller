# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The HAL section's selection panel: floating over the node graph, in its
top-right corner (HalNodeCanvas.add_overlay), as the Design 3D view's
panel shows a feature's options over the model.

What is selected (a node, a pin, a signal, a rerouter, a Monitor...), what
it is, its VALUES (a node's pins: a field for each input that isn't wired,
the signal for a wired one; Enter sets it, through the page, so the usual
checks and Undo apply) and its buttons (Press / Set 1 / Set 0 in Run,
Disconnect, Remove node...). The ^ button folds it to its title; ✕ clears
the selection. The page hides it when nothing is selected.
"""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..theme import ACCENT, APP_BG, BORDER, PANEL_BG, STATUS_HIGH, TEXT_COLOR, TEXT_MUTED, scrollbar_style

WIDTH = 320
MAX_VALUE_ROWS = 64          # a node with more pins lists the first ones
_ROW_H = 34                  # touch: each value field
_FRAME = (
    "QFrame#halSelectionPanel {"
    f"background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 8px;"
    "}"
)
_SECTION = f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px; background: transparent;"
_FIELD = (
    f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER};"
    " border-radius: 4px; padding: 2px 6px; font-size: 13px; }"
    f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}"
)
_FIELD_BAD = f"QLineEdit {{ border: 1px solid {STATUS_HIGH}; }}"
_HEAD_BUTTON = (
    "QToolButton {"
    f"background: transparent; color: {TEXT_MUTED}; border: none; border-radius: 4px;"
    " font-size: 15px; font-weight: 700; }"
    f"QToolButton:pressed {{ color: {TEXT_COLOR}; }}"
)


def _label(text, style):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(f"background: transparent; {style}")
    return label


def _show_now(widget):
    """Added to the panel while it is on screen, Qt shows a widget only at
    the next event loop turn; until then the layout leaves it out, and
    relayout() sized the panel without the new rows (another node's VALUES
    were cut off). Show it now (it still appears only with the panel)."""
    widget.show()


class HalSelectionPanel(QFrame):
    closeRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("halSelectionPanel")
        self.setStyleSheet(_FRAME)
        self.setFixedWidth(WIDTH)
        self._folded = False
        self._value_fields = {}      # pin -> its QLineEdit
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 8, 10)
        outer.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(4)
        self.title = _label("Nothing selected", f"color: {TEXT_COLOR}; font-size: 14px; font-weight: 700;")
        head.addWidget(self.title, stretch=1)
        self._fold_btn = self._head_button("▴", "Fold to the title", self._toggle_fold)
        head.addWidget(self._fold_btn, alignment=Qt.AlignTop)
        head.addWidget(self._head_button("✕", "Clear the selection", self.closeRequested.emit),
                       alignment=Qt.AlignTop)
        outer.addLayout(head)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }" + scrollbar_style())
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        self._body = QVBoxLayout(body)
        self._body.setContentsMargins(0, 0, 4, 0)
        self._body.setSpacing(6)
        self.text = _label("", f"color: {TEXT_MUTED}; font-size: 12px;")
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._body.addWidget(self.text)
        self._values_title = _label("VALUES", _SECTION)
        self._body.addWidget(self._values_title)
        self.values = QGridLayout()
        self.values.setHorizontalSpacing(8)
        self.values.setVerticalSpacing(4)
        self.values.setColumnStretch(1, 1)
        self._body.addLayout(self.values)
        self.buttons = QGridLayout()
        self.buttons.setSpacing(6)
        self._body.addLayout(self.buttons)
        self._scroll.setWidget(body)
        outer.addWidget(self._scroll)
        self._values_title.hide()

    def _head_button(self, text, tip, slot):
        button = QToolButton()
        button.setText(text)
        button.setToolTip(tip)
        button.setFixedSize(QSize(30, 30))
        button.setStyleSheet(_HEAD_BUTTON)
        button.clicked.connect(slot)
        return button

    # -- content --------------------------------------------------------------

    def set_content(self, title, text):
        self.title.setText(title)
        self.text.setText(text)

    def clear(self):
        """No values, no buttons (before a new selection is shown)."""
        for grid in (self.values, self.buttons):
            while grid.count():
                item = grid.takeAt(0)
                if item.widget() is not None:
                    item.widget().deleteLater()
        self._value_fields = {}
        self._values_title.hide()

    def add_button(self, button):
        """Buttons two to a row (the panel is narrow)."""
        index = self.buttons.count()
        button.setMinimumHeight(_ROW_H + 2)
        self.buttons.addWidget(button, index // 2, index % 2)
        _show_now(button)
        return button

    def add_value(self, pin, label, value, editable, commit, tooltip=""):
        """A row of VALUES: the pin's short name, then a field (editable:
        Enter calls commit(pin, text)) or its signal / value as text."""
        row = self.values.count() // 2
        if row >= MAX_VALUE_ROWS:
            return
        name = _label(label, f"color: {TEXT_COLOR}; font-size: 12px;")
        name.setWordWrap(False)
        name.setToolTip(pin)
        self.values.addWidget(name, row, 0)
        if editable:
            field = QLineEdit(value or "")
            field.setMinimumHeight(_ROW_H)
            field.setStyleSheet(_FIELD)
            field.setPlaceholderText("not set")
            field.setToolTip(tooltip or f"setp {pin} <value>: type it, then Enter")
            field.returnPressed.connect(lambda p=pin, f=field: commit(p, f.text().strip()))
            self._value_fields[pin] = field
            self.values.addWidget(field, row, 1)
            _show_now(field)
        else:
            shown = _label(value or "—", f"color: {TEXT_MUTED}; font-size: 12px;")
            shown.setMinimumHeight(_ROW_H)
            shown.setToolTip(tooltip)
            self.values.addWidget(shown, row, 1)
            _show_now(shown)
        _show_now(name)
        self._values_title.show()

    def editing(self):
        """A value field has the focus (something is being typed)."""
        return any(field.hasFocus() for field in self._value_fields.values())

    def value_field(self, pin):
        return self._value_fields.get(pin)

    def mark_bad(self, pin, why):
        field = self._value_fields.get(pin)
        if field is not None:
            field.setStyleSheet(_FIELD + _FIELD_BAD)
            field.setToolTip(why)

    # -- fold -----------------------------------------------------------------

    def _toggle_fold(self):
        self._folded = not self._folded
        self._scroll.setVisible(not self._folded)
        self._fold_btn.setText("▾" if self._folded else "▴")
        self._fold_btn.setToolTip("Unfold" if self._folded else "Fold to the title")
        self.relayout()

    def folded(self):
        return self._folded

    def relayout(self):
        """Its content changed: fit it, and ask the canvas to place it."""
        self._scroll.widget().adjustSize()
        hint = self._scroll.widget().sizeHint().height()
        # A few px over the content's own height, or the scroll area shows
        # a bar for nothing (and the fields lose that width).
        self._scroll.setMinimumHeight(0 if self._folded else min(hint + 6, 520))
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if hint + 6 > 520 else Qt.ScrollBarAlwaysOff)
        parent = self.parentWidget()
        if parent is not None and hasattr(parent, "place_overlay"):
            parent.place_overlay()
        else:
            self.adjustSize()

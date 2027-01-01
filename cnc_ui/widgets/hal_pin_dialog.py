# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A node's Pins… list on the HAL page (the ≡ button in a node's title,
or its menu): every pin the node has or can have, ticked when shown.
Untick an unused pin to hide it, tick one to add it to the node; a wired
pin (on a signal or given a value) can't be hidden."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem

from ..theme import ACCENT, APP_BG, BORDER, TEXT_COLOR, TEXT_MUTED, scrollbar_style
from .hal_node_canvas import type_icon
from .message_dialog import FramelessDialog, dialog_button, title_label

_LIST_STYLE = (
    f"QListWidget {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER};"
    " border-radius: 4px; font-size: 13px; outline: 0; }"
    "QListWidget::item { min-height: 34px; padding: 0 4px; }"
    f"QListWidget::item:selected {{ background-color: transparent; color: {TEXT_COLOR}; }}"
) + scrollbar_style()
_EDIT_STYLE = (
    f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER};"
    " border-radius: 4px; padding: 4px 8px; font-size: 14px; }"
    f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}"
)


class PinChooserDialog(FramelessDialog):
    """`choices`: hal_graph.node_pin_choices; `shown`: the pins drawn now.
    After exec(), `chosen` is the set of pins to show."""

    def __init__(self, parent, node, choices, shown, hint=None):
        super().__init__(parent, f"Pins of {node}")
        self.chosen = set(shown)
        layout = self.panel_layout
        layout.addWidget(title_label(f"Pins of {node}"))
        hint = QLabel(hint or "Tick a pin to show it on the node, untick an unused one to hide it. "
                              "Wired pins always show.")
        hint.setWordWrap(True)
        hint.setFixedWidth(460)
        hint.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent;")
        layout.addWidget(hint)
        self._filter = QLineEdit()
        self._filter.setPlaceholderText("Filter pins")
        self._filter.setMinimumHeight(36)
        self._filter.setStyleSheet(_EDIT_STYLE)
        self._filter.textChanged.connect(self._apply_filter)
        layout.addWidget(self._filter)
        self._list = QListWidget()
        self._list.setStyleSheet(_LIST_STYLE)
        self._list.setIconSize(QSize(16, 16))
        self._list.setFixedSize(460, 380)
        self._list.itemClicked.connect(self._toggle)
        for name, short, kind, direction, used in choices:
            item = QListWidgetItem(type_icon(kind), f"{short}    {direction} {kind}" + ("   (wired)" if used else ""))
            item.setData(Qt.UserRole, (name, used))
            flags = Qt.ItemIsEnabled
            if not used:
                flags |= Qt.ItemIsUserCheckable
            item.setFlags(flags)
            item.setCheckState(Qt.Checked if used or name in shown else Qt.Unchecked)
            self._list.addItem(item)
        layout.addWidget(self._list)

        row = QHBoxLayout()
        row.setSpacing(8)
        for label, on in (("Show all", True), ("Hide unused", False)):
            button = dialog_button(label, "reject")
            button.clicked.connect(lambda _c=False, v=on: self._set_all(v))
            row.addWidget(button)
        row.addStretch(1)
        cancel = dialog_button("Cancel", "reject")
        cancel.clicked.connect(self.reject)
        ok = dialog_button("OK", "accept")
        ok.clicked.connect(self._done)
        row.addWidget(cancel)
        row.addWidget(ok)
        layout.addLayout(row)

    def _toggle(self, item):
        # A tap anywhere on the row ticks it (the box alone is small for a finger).
        _name, used = item.data(Qt.UserRole)
        if not used:
            item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)

    def _set_all(self, on):
        for i in range(self._list.count()):
            item = self._list.item(i)
            if not item.isHidden() and not item.data(Qt.UserRole)[1]:
                item.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def _apply_filter(self, text):
        words = text.lower().split()
        for i in range(self._list.count()):
            item = self._list.item(i)
            item.setHidden(not all(w in item.data(Qt.UserRole)[0].lower() for w in words))

    def _done(self):
        self.chosen = {self._list.item(i).data(Qt.UserRole)[0] for i in range(self._list.count())
                       if self._list.item(i).checkState() == Qt.Checked}
        self.accept()

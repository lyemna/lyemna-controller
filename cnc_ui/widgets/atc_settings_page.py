# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings dialog > ATC: Automatic / Manual tool change, the rack's
position and pockets, the moves, waits, the manual change position and
the valve outputs (cnc_ui/atc.py). Edits are pending until the dialog's
Save, which checks them together and against the machine's travel -
save() returns False and shows why when they don't fit.

The dialog covers the on-screen keyboard, so each value is a button that
asks for the new number in a prompt with its own keyboard."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..qt_util import connect_while
from .. import atc
from ..theme import (
    BUTTON_STYLE,
    DISABLED_TEXT,
    START_LINE_ORANGE,
    STATUS_HIGH,
    TEXT_COLOR,
    TOGGLE_STYLE,
)
from .message_dialog import ask_text

_VALUE_BUTTON_STYLE = BUTTON_STYLE + (
    " QPushButton { text-align: right; padding: 2px 10px; font-size: 13px; }"
)
_EDITED = f" QPushButton {{ color: {START_LINE_ORANGE}; }}"


def _format(spec, value):
    text = f"{value:.{spec.decimals}f}" if spec.decimals else str(value)
    return f"{text} {spec.unit}".strip()


class AtcSettingsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = None
        self._values = {}
        self._buttons = {}
        self._switches = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        heading = QLabel("ATC (tool changer)")
        heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(heading)
        intro = QLabel(
            "Used by M6. Positions are machine coordinates (jog over a pocket and "
            "read the Machine DRO). Tap a value to change it."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        root.addWidget(intro)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; }")
        root.addWidget(scroll, stretch=1)

        container = QWidget()
        grid = QGridLayout(container)
        grid.setContentsMargins(2, 6, 2, 2)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        row = 0

        for key, label, help_text in atc.SWITCHES:
            name = QLabel(label)
            name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
            grid.addWidget(name, row, 0)
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 2px 10px; font-size: 13px; }")
            btn.setMinimumSize(130, 30)
            btn.toggled.connect(lambda on, k=key: self._set(k, on))
            grid.addWidget(btn, row, 1, 2, 1, Qt.AlignTop | Qt.AlignRight)
            hint = QLabel(help_text)
            hint.setWordWrap(True)
            hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
            grid.addWidget(hint, row + 1, 0)
            self._switches[key] = btn
            row += 2

        group = None
        for spec in atc.FIELDS:
            if spec.group != group:
                group = spec.group
                title = QLabel(group)
                title.setStyleSheet(
                    f"color: {TEXT_COLOR}; font-weight: 700; padding-top: 10px;"
                )
                grid.addWidget(title, row, 0, 1, 2)
                row += 1
            name = QLabel(spec.label)
            name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
            grid.addWidget(name, row, 0)
            btn = QPushButton()
            btn.setStyleSheet(_VALUE_BUTTON_STYLE)
            btn.setMinimumSize(130, 30)
            btn.clicked.connect(lambda _checked=False, k=spec.key: self._edit(k))
            grid.addWidget(btn, row, 1, 2, 1, Qt.AlignTop | Qt.AlignRight)
            hint = QLabel(spec.help)
            hint.setWordWrap(True)
            hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
            grid.addWidget(hint, row + 1, 0)
            self._buttons[spec.key] = btn
            row += 2
        grid.setColumnStretch(0, 1)
        grid.setRowStretch(row, 1)
        scroll.setWidget(container)

        self._message = QLabel("")
        self._message.setWordWrap(True)
        root.addWidget(self._message)

        # Reset to Default: under Settings' list of pages (settings_dialog).

    def bind(self, store):
        self._store = store
        connect_while(store.changed, self, lambda _settings: self.revert())
        self.revert()

    def _saved(self):
        return self._store.settings if self._store is not None else atc.AtcSettings()

    def revert(self):
        """Drop pending edits and show the saved settings."""
        saved = self._saved()
        self._values = {spec.key: getattr(saved, spec.key) for spec in atc.FIELDS}
        self._values.update({key: getattr(saved, key) for key, _l, _h in atc.SWITCHES})
        self._show_message("")
        self._refresh()

    def _refresh(self):
        saved = self._saved()
        for spec in atc.FIELDS:
            btn = self._buttons[spec.key]
            btn.setText(_format(spec, self._values[spec.key]))
            edited = self._values[spec.key] != getattr(saved, spec.key)
            btn.setStyleSheet(_VALUE_BUTTON_STYLE + (_EDITED if edited else ""))
        for key, btn in self._switches.items():
            btn.blockSignals(True)
            btn.setChecked(self._values[key])
            btn.blockSignals(False)
            btn.setText("On" if self._values[key] else "Off")

    def _set(self, key, value):
        self._values[key] = value
        self._show_message("Changes are saved with Save.", START_LINE_ORANGE)
        self._refresh()

    def _edit(self, key):
        spec = atc.field_spec(key)
        value = ask_text(
            self, spec.label,
            f"{spec.label}{' (' + spec.unit + ')' if spec.unit else ''}:",
            _format(spec, self._values[key]).removesuffix(spec.unit).strip(),
            "OK", lambda text: atc.parse_number(spec, text),
        )
        if value is not None:
            self._set(key, value)

    def _reset(self):
        defaults = atc.AtcSettings()
        self._values = {spec.key: getattr(defaults, spec.key) for spec in atc.FIELDS}
        self._values.update({key: getattr(defaults, key) for key, _l, _h in atc.SWITCHES})
        self._show_message("Defaults (Manual mode) are applied with Save.", START_LINE_ORANGE)
        self._refresh()

    def save(self):
        """Apply the pending edits; False (with the reason shown) when
        they don't fit together or can't be written."""
        if self._store is None:
            return True
        try:
            self._store.update(**self._values)
        except ValueError as exc:
            self._show_message(str(exc), STATUS_HIGH)
            return False
        self.revert()
        return True

    def _show_message(self, text, color=TEXT_COLOR):
        self._message.setText(text)
        self._message.setStyleSheet(f"color: {color}; font-weight: 600;")

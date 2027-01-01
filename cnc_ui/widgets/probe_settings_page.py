# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings dialog > Probe: the touch probe's tip diameter, feeds,
distances and clearances (cnc_ui/probing.py). Edits are pending until
the dialog's Save, which checks them together (e.g. slow feed below fast
feed) - save() returns False and shows why when they don't fit.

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
from .. import probing
from ..theme import BUTTON_STYLE, DISABLED_TEXT, START_LINE_ORANGE, STATUS_HIGH, TEXT_COLOR
from .message_dialog import ask_text

# Set on the Probe page itself, per job.
PAGE_FIELDS = ("x_size", "y_size", "ring_diameter", "cal_offset")
DIALOG_FIELDS = tuple(f.key for f in probing.NUMBER_FIELDS if f.key not in PAGE_FIELDS)

_VALUE_BUTTON_STYLE = BUTTON_STYLE + (
    " QPushButton { text-align: right; padding: 2px 10px; font-size: 13px; }"
)


class ProbeSettingsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = None
        self._values = {}
        self._buttons = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        heading = QLabel("Probe")
        heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(heading)
        intro = QLabel(
            "Touch probe settings used by the Probe page and the pendant's Probe Z. "
            "Tap a value to change it. The probe calibration offset is on the Probe "
            "page's Calibrate tab."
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
        for row, key in enumerate(DIALOG_FIELDS):
            spec = probing.field_spec(key)
            name = QLabel(spec.label)
            name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
            grid.addWidget(name, row * 2, 0)
            btn = QPushButton()
            btn.setStyleSheet(_VALUE_BUTTON_STYLE)
            btn.setMinimumSize(130, 30)
            btn.clicked.connect(lambda _checked=False, k=key: self._edit(k))
            grid.addWidget(btn, row * 2, 1, 2, 1, Qt.AlignTop)
            self._buttons[key] = btn
            hint = QLabel(f"{spec.help} ({spec.minimum:g} - {spec.maximum:g} {spec.unit})")
            hint.setWordWrap(True)
            hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
            grid.addWidget(hint, row * 2 + 1, 0)
        grid.setColumnStretch(0, 1)
        grid.setRowStretch(len(DIALOG_FIELDS) * 2, 1)
        scroll.setWidget(container)

        self._message = QLabel("")
        self._message.setWordWrap(True)
        root.addWidget(self._message)

        # Reset to Default: under Settings' list of pages (settings_dialog).

    def bind(self, store):
        self._store = store
        connect_while(store.changed, self, lambda _settings: self.revert())
        self.revert()

    def revert(self):
        """Drop pending edits and show the saved settings."""
        settings = self._store.settings if self._store is not None else probing.ProbeSettings()
        self._values = {key: getattr(settings, key) for key in DIALOG_FIELDS}
        self._show_message("")
        self._refresh()

    def _refresh(self):
        saved = self._store.settings if self._store is not None else probing.ProbeSettings()
        for key, btn in self._buttons.items():
            spec = probing.field_spec(key)
            btn.setText(f"{self._values[key]:.{spec.decimals}f} {spec.unit}")
            edited = self._values[key] != getattr(saved, key)
            btn.setStyleSheet(
                _VALUE_BUTTON_STYLE
                + (f" QPushButton {{ color: {START_LINE_ORANGE}; }}" if edited else "")
            )

    def _edit(self, key):
        spec = probing.field_spec(key)

        def validate(text):
            value = probing.parse_number(spec, text)
            if not spec.minimum <= value <= spec.maximum:
                raise ValueError(
                    f"Between {spec.minimum:g} and {spec.maximum:g} {spec.unit}."
                )
            return value

        value = ask_text(
            self, spec.label, f"{spec.label} ({spec.unit}):",
            f"{self._values[key]:.{spec.decimals}f}", "OK", validate,
        )
        if value is not None:
            self._values[key] = value
            self._show_message("Changed values are saved with Save.", START_LINE_ORANGE)
            self._refresh()

    def _reset(self):
        defaults = probing.ProbeSettings()
        self._values = {key: getattr(defaults, key) for key in DIALOG_FIELDS}
        self._show_message("Defaults are applied with Save.", START_LINE_ORANGE)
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

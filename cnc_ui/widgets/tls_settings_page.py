# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings dialog > TLS: the tool length sensor's position, search moves
and calibration (cnc_ui/tls.py). Edits are pending until the dialog's
Save, which checks them together and against the machine's travel -
save() returns False and shows why when they don't fit.

Teach position fills Sensor X/Y from where the spindle is. Calibrate runs
the routine with a tool of known length in the spindle; the reference Z it
finds is saved by the store when the routine reports it.

The dialog covers the on-screen keyboard, so each value is a button that
asks for the new number in a prompt with its own keyboard."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..qt_util import connect_while
from .. import tls
from ..theme import (
    BUTTON_STYLE,
    DISABLED_TEXT,
    START_LINE_ORANGE,
    STATUS_HIGH,
    TEXT_COLOR,
    TOGGLE_STYLE,
)
from .message_dialog import ask_confirm, ask_text, show_warning

_VALUE_BUTTON_STYLE = BUTTON_STYLE + (
    " QPushButton { text-align: right; padding: 2px 10px; font-size: 13px; }"
)
_EDITED = f" QPushButton {{ color: {START_LINE_ORANGE}; }}"
# Pending values: the fields, the switches and the calibrated flag.
_KEYS = tuple(spec.key for spec in tls.FIELDS) + tuple(k for k, _l, _h in tls.SWITCHES) + (
    "calibrated",
)


def _format(spec, value):
    return f"{value:.{spec.decimals}f} {spec.unit}".strip()


class TlsSettingsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = None
        self._bridge = None
        self._values = {}
        self._buttons = {}
        self._switches = {}
        self._machine_position = None
        self._homed = False

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        heading = QLabel("TLS (tool length sensor)")
        heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(heading)
        intro = QLabel(
            "Used by the TLS button and, when on, after each M6. Positions are machine "
            "coordinates. Set the sensor position and Start Z, Save, then Calibrate "
            "with a tool of known length in the spindle. Tap a value to change it."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        root.addWidget(intro)

        self._status = QLabel("")
        self._status.setWordWrap(True)
        root.addWidget(self._status)

        actions = QHBoxLayout()
        self._teach_btn = QPushButton("Teach position")
        self._teach_btn.setToolTip("Sensor X/Y = where the spindle is now")
        self._teach_btn.clicked.connect(self._teach)
        self._calibrate_btn = QPushButton("Calibrate…")
        self._calibrate_btn.setToolTip("Touch the sensor with a tool of known length")
        self._calibrate_btn.clicked.connect(self._calibrate)
        for btn in (self._teach_btn, self._calibrate_btn):
            btn.setStyleSheet(BUTTON_STYLE)
            btn.setMinimumHeight(32)
            actions.addWidget(btn)
        root.addLayout(actions)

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

        for key, label, help_text in tls.SWITCHES:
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
        for spec in tls.FIELDS:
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
            hint = QLabel(f"{spec.help} ({spec.minimum:g} - {spec.maximum:g} {spec.unit})")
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

    def bind(self, bridge, store):
        self._bridge = bridge
        self._store = store
        connect_while(store.changed, self, lambda _settings: self.revert())
        bridge.machinePositionChanged.connect(self._on_machine_position)
        bridge.homedChanged.connect(self._on_homed)
        self.revert()

    def _on_machine_position(self, x, y, z):
        self._machine_position = (x, y, z)

    def _on_homed(self, x, y, z):
        self._homed = bool(x and y and z)

    def _saved(self):
        return self._store.settings if self._store is not None else tls.TlsSettings()

    def _pending(self):
        saved = self._saved()
        return any(self._values[key] != getattr(saved, key) for key in _KEYS)

    def revert(self):
        """Drop pending edits and show the saved settings."""
        saved = self._saved()
        self._values = {key: getattr(saved, key) for key in _KEYS}
        self._show_message("")
        self._refresh()

    def _refresh(self):
        saved = self._saved()
        for spec in tls.FIELDS:
            btn = self._buttons[spec.key]
            btn.setText(_format(spec, self._values[spec.key]))
            edited = self._values[spec.key] != getattr(saved, spec.key)
            btn.setStyleSheet(_VALUE_BUTTON_STYLE + (_EDITED if edited else ""))
        for key, btn in self._switches.items():
            btn.blockSignals(True)
            btn.setChecked(self._values[key])
            btn.blockSignals(False)
            btn.setText("On" if self._values[key] else "Off")
        if self._values["calibrated"]:
            self._status.setText(
                f"Calibrated - reference Z {self._values['sensor_z']:.4f} mm (machine)."
            )
            self._status.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        else:
            self._status.setText("Not calibrated - the TLS button won't measure until it is.")
            self._status.setStyleSheet(f"color: {START_LINE_ORANGE}; font-weight: 600;")

    def _set(self, key, value):
        self._values[key] = value
        if key == "sensor_z":
            # A typed reference Z (e.g. from an earlier setup) counts as a
            # calibration.
            self._values["calibrated"] = True
        self._show_message("Changes are saved with Save.", START_LINE_ORANGE)
        self._refresh()

    def _edit(self, key):
        spec = tls.field_spec(key)
        value = ask_text(
            self, spec.label, f"{spec.label} ({spec.unit}):",
            f"{self._values[key]:.{spec.decimals}f}",
            "OK", lambda text: tls.parse_typed(key, text),
        )
        if value is not None:
            self._set(key, float(value))

    def _teach(self):
        if self._machine_position is None or not self._homed:
            show_warning(self, "Teach Sensor",
                         "Home the machine first - positions are machine coordinates.")
            return
        x, y, _z = self._machine_position
        if not ask_confirm(self, "Teach Sensor",
                           f"Sensor at X {x:.3f}  Y {y:.3f} (machine)?",
                           confirm="Set", cancel="Cancel"):
            return
        self._values["sensor_x"] = round(x, 3)
        self._values["sensor_y"] = round(y, 3)
        self._show_message("Changes are saved with Save.", START_LINE_ORANGE)
        self._refresh()

    def _calibrate(self):
        if self._store is None or self._bridge is None:
            return
        if self._pending():
            # The routine reads the saved settings.
            show_warning(self, "Calibrate TLS", "Save the changed settings first.")
            return
        settings = self._store.settings
        length = ask_text(
            self, "Calibrate TLS",
            "Known length of the tool in the spindle, gauge line (spindle nose) "
            "to tip (mm):", "", "Next",
            lambda text: tls.parse_known_length(settings, text),
        )
        if length is None:
            return
        if not ask_confirm(
            self, "Calibrate TLS",
            f"Touch the sensor with the tool in the spindle ({length:.4f} mm)?\n\n"
            "The spindle and coolant stop, and the machine moves to the sensor. "
            "That tool's length is set to this value too.",
            confirm="Calibrate", cancel="Cancel",
        ):
            return
        self._bridge.mdi(tls.calibrate_call(settings, length))
        self._show_message("Calibrating - the new reference Z is saved when the "
                           "routine reports it.", START_LINE_ORANGE)

    def _reset(self):
        defaults = tls.TlsSettings()
        self._values = {key: getattr(defaults, key) for key in _KEYS}
        self._show_message("Defaults (not calibrated) are applied with Save.", START_LINE_ORANGE)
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
